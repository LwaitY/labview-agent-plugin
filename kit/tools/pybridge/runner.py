"""Runner：在本机（或 LabVIEW System Exec 调起的子进程）里执行 Python 脚本并返回契约响应。

要点（task-16）：
- **超时 + kill**：`Popen.communicate(timeout=...)` 超时后 `kill()`（Windows 只能杀直接子进程，见报告"未验证项"）；
- **UTF-8 强制**：子进程环境注入 `PYTHONIOENCODING=utf-8`、`PYTHONUTF8=1`，stdout/stderr 按 UTF-8 解码；
- **CREATE_NO_WINDOW**：LabVIEW 调起时不弹黑窗；
- **错误分类**：`TIMEOUT` / `BAD_JSON` / `NONZERO_EXIT` / `MISSING_ARG` / `EXCEPTION`，直接可贴组件 `error_code` 端子。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

try:
    from . import contract
except ImportError:  # 允许以脚本方式直接跑 tools/pybridge/runner.py（不推荐）
    import contract  # type: ignore[no-redef]

DEFAULT_TIMEOUT_MS = 30_000

#: Windows 下不弹控制台窗口；其它平台为 0（子进程正常继承）。
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def python_executable(explicit: str | None = None) -> str:
    """解析解释器：显式参数 > 环境变量 PYBRIDGE_PYTHON > 当前解释器（`python.exe` 在 PATH 时的等价物）。"""
    if explicit:
        return str(explicit)
    env = os.environ.get("PYBRIDGE_PYTHON", "").strip()
    if env:
        return env
    return sys.executable or "python"


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """子进程环境：复制当前环境 + 强制 UTF-8 管道 + 不缓冲。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    return env


def _resp_error(
    code: str,
    message: str,
    *,
    elapsed_ms: int,
    stdout: str = "",
    stderr: str = "",
    path: str | None = None,
    traceback: str | None = None,
) -> dict:
    return contract.error_response(
        code,
        message,
        path=path,
        traceback=traceback,
        stdout=stdout,
        stderr=stderr,
        elapsed_ms=elapsed_ms,
    )


def run_request(
    request: dict,
    *,
    script: str | Path,
    python_exe: str | None = None,
    cwd: str | Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> dict:
    """按契约执行一个**已构造好的请求**（不校验 op 业务语义，交给目标脚本）。"""
    try:
        request_text = contract.encode_request(request)
    except contract.ContractError as exc:
        return _resp_error(exc.code, exc.message, elapsed_ms=0, path=exc.path)

    script_path = Path(script).resolve()
    if not script_path.is_file():
        return _resp_error(
            "EXCEPTION",
            f"脚本不存在：{script_path}",
            elapsed_ms=0,
            path="script",
        )
    exe = python_executable(python_exe)
    argv = [exe, "-X", "utf8", str(script_path)]
    timeout_ms = int(
        request.get("timeout_ms") or os.environ.get("PYBRIDGE_TIMEOUT_MS") or DEFAULT_TIMEOUT_MS
    )
    timeout_s = timeout_ms / 1000.0
    started = time.monotonic()

    try:
        proc = subprocess.Popen(  # noqa: S603 - 参数由本模块构造，不经 shell
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(Path(cwd).resolve()) if cwd else None,
            env=child_env(extra_env),
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError as exc:
        return _resp_error(
            "EXCEPTION",
            f"无法启动 {exe}：{exc}（检查 python.exe 是否在 PATH / PYBRIDGE_PYTHON）",
            elapsed_ms=0,
            path="python_exe",
        )

    timed_out = False
    try:
        out_bytes, err_bytes = proc.communicate(
            input=request_text.encode("utf-8") + b"\n", timeout=timeout_s
        )
    except subprocess.TimeoutExpired:
        timed_out = True
        # 必须 kill：否则 LabVIEW 侧会一直等 System Exec 返回。
        proc.kill()
        try:
            out_bytes, err_bytes = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:  # 极少见：kill 也不返回
            out_bytes, err_bytes = b"", b""
    elapsed_ms = int((time.monotonic() - started) * 1000)

    stdout = (out_bytes or b"").decode("utf-8", errors="replace")
    stderr = (err_bytes or b"").decode("utf-8", errors="replace")
    return_code = proc.returncode

    if timed_out:
        return _resp_error(
            "TIMEOUT",
            f"脚本执行超过 {timeout_ms} ms，已 kill（pid={proc.pid}）",
            elapsed_ms=elapsed_ms,
            stdout=stdout,
            stderr=stderr,
            path="timeout_ms",
        )

    # 1) 解析 stdout 上的契约响应
    try:
        response = contract.decode_response(stdout)
    except contract.ContractError as exc:
        hint = ""
        if return_code != 0:
            hint = f"；进程退出码 {return_code}，stderr 尾部：{contract.truncate_middle(stderr)[-800:]}"
        return _resp_error(
            "BAD_JSON",
            f"stdout 不是合法契约响应：{exc.message}{hint}",
            elapsed_ms=elapsed_ms,
            stdout=stdout,
            stderr=stderr,
        )

    # 2) 响应合法但进程非 0 退出：契约层面矛盾，按 NONZERO_EXIT 上报（保留子进程结果供排查）
    if return_code != 0 and response.get("ok") is True:
        return _resp_error(
            "NONZERO_EXIT",
            f"进程退出码 {return_code}，但 stdout 声明 ok=true（疑似 finally/atexit 后失败）",
            elapsed_ms=elapsed_ms,
            stdout=stdout,
            stderr=stderr,
        )

    # 3) 正常：把 runner 观测到的耗时/退出码并入 meta（不破坏 ok=false 的情况）
    meta = dict(response.get("meta") or {})
    meta.setdefault("returncode", return_code)
    meta.setdefault("python", exe)
    response["meta"] = meta
    response["elapsed_ms"] = max(int(response.get("elapsed_ms", 0)), elapsed_ms)
    return contract.validate_response(response)


def run_python(
    script: str | Path,
    args: dict | None = None,
    *,
    op: str = "main",
    timeout_ms: int | None = None,
    python_exe: str | None = None,
    cwd: str | Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> dict:
    """执行 `python -X utf8 <script>`，请求走 stdin，返回契约响应。"""
    request: dict = {
        "v": contract.CONTRACT_VERSION,
        "op": op,
        "args": args or {},
    }
    if timeout_ms is not None:
        request["timeout_ms"] = int(timeout_ms)
    return run_request(
        request, script=script, python_exe=python_exe, cwd=cwd, extra_env=extra_env
    )


def describe_device() -> dict:
    """本机 runner 能力快照（报告/selftest 用，不启动任何子进程）。"""
    return {
        "platform": sys.platform,
        "python": python_executable(),
        "default_timeout_ms": DEFAULT_TIMEOUT_MS,
        "create_no_window": bool(CREATE_NO_WINDOW),
        "utf8_forced": True,
    }
