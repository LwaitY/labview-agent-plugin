#!/usr/bin/env python3
"""preflight.py —— G2 当天预检 + 六步演练（**零 COM、绝不启动 LabVIEW**）。

回答三个问题（一条命令）：

1. **现在能不能跑 G2**：环境/仓库前置检查，能跑就 `PREFLIGHT=PASS`，否则 `PREFLIGHT=BLOCKED`
   并逐条列阻塞项 + 可执行建议；
2. **跑了会得到什么**：把 `tools/g2_gate.py` 的六步定义（import 复用，不复制判定逻辑）
   原样列出——命令、期望契约标记、日志路径、无 LabVIEW 时预期哪一步红；
3. **红了先看哪一条**：每个可能红的步骤给出"先看哪一行/哪个字段"。

纪律：
  * 只读探测：`tasklist` / Toolhelp32 读进程列表，不启动、不关闭、不连接 LabVIEW；
  * **不把"没检查"算通过**：无法判定的项标 `unknown`，单独进 `unknowns[]`，并计入 BLOCKED；
  * 32 位 VISA 缺失是**已知缺口**（`known_gaps[]` + warn），不是本次 G2 的阻塞项
    （G2 六步不依赖 VISA；A 轴请先用 TCP 直连假仪器）。

用法：
  python -X utf8 tools\\preflight.py                # 人读
  python -X utf8 tools\\preflight.py --json         # 机读（含 checks[]/steps[]/blockers[]/unknowns[]）
  python -X utf8 tools\\preflight.py --json --out gen\\verify\\preflight.json
  python -X utf8 tools\\preflight.py --no-steps     # 只看前置检查

退出码：0=全绿可跑；3=有阻塞（含 unknown）；2=用法错误。
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
PY = sys.executable
VENV_DIR = ROOT / "gen" / "tmp" / ".venv"
VENV_PY = VENV_DIR / "Scripts" / "python.exe"
VENV_RUFF = VENV_DIR / "Scripts" / "ruff.exe"
LABVIEW_DIR = Path(r"C:\Program Files (x86)\National Instruments\LabVIEW 2025")
LABVIEW_EXE = LABVIEW_DIR / "LabVIEW.exe"
VISA32_WOW = Path(r"C:\Windows\SysWOW64\visa32.dll")
VISA32_SYS = Path(r"C:\Windows\System32\visa32.dll")
IVI_BIN32 = Path(r"C:\Program Files (x86)\IVI Foundation\VISA\WinNT\Bin")
CSCRIPT_WOW = Path(r"C:\Windows\SysWOW64\cscript.exe")
SAMPLES_JSON = ROOT / "components" / "samples.json"
REGISTRY_JSON = ROOT / "components" / "registry.json"
GEN_VERIFY = ROOT / "gen" / "verify"
GOLDEN_DIR = GEN_VERIFY / "golden"
EXPECTED_GOLDEN = 28
SCHEMA = "preflight/1"

EXIT_PASS = 0
EXIT_BLOCKED = 3
EXIT_USAGE = 2

STATUS_PASS = "pass"
STATUS_WARN = "warn"
STATUS_BLOCK = "block"
STATUS_UNKNOWN = "unknown"

#: 六步里哪些离线就能跑、哪些必须有 LabVIEW 进程在场（基于 g2_gate 的步骤语义）。
STEP_NEEDS_LV = {
    "setup": True,  # setup_check.py 会 subprocess 调 32 位 cscript 做 COM 探测
    "list": False,  # batch_run.py list：纯清洗单打印
    "batch": True,  # 生成阶段要走 cscript/normalize（COM）
    "golden": False,  # golden.py check：只比 sha256 快照
    "vibe": True,  # 端到端链路要调生成器（COM）
    "skeleton": True,  # --with-lv 的 E2/E3 需要真机
}


# --------------------------------------------------------------------------- #
# 数据模型
# --------------------------------------------------------------------------- #
@dataclass
class Check:
    """一条预检项。status ∈ pass / warn / block / unknown。"""

    cid: str
    group: str
    title: str
    status: str
    detail: str
    advice: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.cid,
            "group": self.group,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "advice": self.advice,
            "evidence": self.evidence,
        }


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def _run(argv: list[str], timeout: int = 60) -> dict[str, Any]:
    """跑一个只读子进程，返回 rc/stdout/stderr（失败也返回，不抛）。"""
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return {"rc": proc.returncode, "out": proc.stdout or "", "err": proc.stderr or ""}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"rc": None, "out": "", "err": f"{type(exc).__name__}: {exc}"}


def _pe_machine(path: Path) -> str | None:
    """读 PE 头里 Machine 字段：0x14C=x86 / 0x8664=x64；读不到返回 None。"""
    try:
        with path.open("rb") as fh:
            if fh.read(2) != b"MZ":
                return None
            fh.seek(0x3C)
            raw = fh.read(4)
            if len(raw) != 4:
                return None
            offset = int.from_bytes(raw, "little")
            fh.seek(offset)
            if fh.read(4) != b"PE\0\0":
                return None
            machine = fh.read(2)
            if len(machine) != 2:
                return None
            value = int.from_bytes(machine, "little")
    except OSError:
        return None
    return {0x014C: "x86", 0x8664: "x64", 0xAA64: "arm64"}.get(value, "0x%04X" % value)


def _file_version(path: Path) -> str | None:
    """用 pywin32 读 exe 的 FileVersion（不可用/读不到返回 None；不启动程序）。"""
    try:
        import win32api  # noqa: PLC0415  (可选依赖，缺失时降级)
    except ImportError:
        return None
    try:
        info = win32api.GetFileVersionInfo(str(path), "\\")
        ms, ls = info["FileVersionMS"], info["FileVersionLS"]
        return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except (OSError, KeyError, TypeError):
        return None


def _count_sha256(directory: Path) -> int:
    try:
        return sum(1 for p in directory.iterdir() if p.is_file() and p.suffix == ".sha256")
    except OSError:
        return 0


# --------------------------------------------------------------------------- #
# 探测函数（都可注入：collect_checks(probes=...) 或 monkeypatch）
# --------------------------------------------------------------------------- #
def probe_python(root: Path = ROOT) -> dict[str, Any]:
    version = platform.python_version()
    parts = tuple(int(x) for x in version.split(".")[:3] if x.isdigit())
    return {
        "version": version,
        "version_tuple": parts,
        "bitness": 64 if sys.maxsize > 2**32 else 32,
        "executable": sys.executable,
        "implementation": platform.python_implementation(),
        "root": str(root),
    }


def probe_venv(root: Path = ROOT) -> dict[str, Any]:
    py = root / "gen" / "tmp" / ".venv" / "Scripts" / "python.exe"
    ruff = root / "gen" / "tmp" / ".venv" / "Scripts" / "ruff.exe"
    result: dict[str, Any] = {
        "path": str(py),
        "exists": py.is_file(),
        "ruff_exe": ruff.is_file(),
        "pytest": False,
        "python_version": None,
        "error": None,
    }
    if not py.is_file():
        return result
    probe = _run(
        [str(py), "-c", "import sys, pytest; print(sys.version.split()[0]); print(pytest.__version__)"],
        timeout=120,
    )
    if probe["rc"] == 0:
        lines = [line.strip() for line in probe["out"].splitlines() if line.strip()]
        result["python_version"] = lines[0] if lines else None
        result["pytest"] = len(lines) > 1
    else:
        result["error"] = probe["err"].strip()[:200] or "venv python 无法启动"
    return result


def probe_labview_install(root: Path = ROOT) -> dict[str, Any]:
    exe = LABVIEW_EXE
    return {
        "dir": str(LABVIEW_DIR),
        "dir_exists": LABVIEW_DIR.is_dir(),
        "exe": str(exe),
        "exe_exists": exe.is_file(),
        "size": exe.stat().st_size if exe.is_file() else None,
        "file_version": _file_version(exe) if exe.is_file() else None,
        "pe_machine": _pe_machine(exe) if exe.is_file() else None,
    }


def _labview_via_tasklist() -> dict[str, Any]:
    probe = _run(["tasklist", "/FI", "IMAGENAME eq LabVIEW.exe", "/NH"], timeout=30)
    text = (probe["out"] + "\n" + probe["err"]).strip()
    found = "labview.exe" in text.lower()
    return {"running": found, "method": "tasklist", "rc": probe["rc"], "evidence": text[:300]}


def _labview_via_toolhelp() -> dict[str, Any]:
    """用 Toolhelp32 快照读进程名（不启动、不打开目标进程句柄）。"""
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except (OSError, AttributeError) as exc:
        return {"running": None, "method": "toolhelp32", "error": f"{type(exc).__name__}: {exc}"}

    class ProcessEntry32(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.c_ulong),
            ("cntUsage", ctypes.c_ulong),
            ("th32ProcessID", ctypes.c_ulong),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", ctypes.c_ulong),
            ("cntThreads", ctypes.c_ulong),
            ("th32ParentProcessID", ctypes.c_ulong),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", ctypes.c_ulong),
            ("szExeFile", ctypes.c_char * 260),
        ]

    handle = kernel32.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if handle == ctypes.c_void_p(-1).value:
        return {
            "running": None,
            "method": "toolhelp32",
            "error": "CreateToolhelp32Snapshot 失败（errno=%s）" % ctypes.get_last_error(),
        }
    entry = ProcessEntry32()
    entry.dwSize = ctypes.sizeof(ProcessEntry32)
    names: list[str] = []
    try:
        ok = kernel32.Process32First(handle, ctypes.byref(entry))
        while ok:
            names.append(entry.szExeFile.decode("mbcs", "replace"))
            ok = kernel32.Process32Next(handle, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(handle)
    hit = [name for name in names if name.lower() == "labview.exe"]
    return {
        "running": bool(hit),
        "method": "toolhelp32",
        "process_count": len(names),
        "matches": hit,
    }


def probe_labview_running(root: Path = ROOT) -> dict[str, Any]:
    """三级探测：tasklist → Toolhelp32 → unknown（unknown 绝不算"没开"）。"""
    first = _labview_via_tasklist()
    if first["running"]:
        return first
    second = _labview_via_toolhelp()
    if second.get("running") is not None:
        second["tasklist"] = {
            "rc": first["rc"],
            "evidence": first["evidence"],
            "reason": "tasklist 未命中或权限不足，改用进程快照复核",
        }
        return second
    return {
        "running": None,
        "method": "none",
        "error": "tasklist 与 Toolhelp32 都无法判定",
        "tasklist": first,
        "toolhelp32": second,
    }


def probe_visa(root: Path = ROOT) -> dict[str, Any]:
    return {
        "syswow64": {
            "path": str(VISA32_WOW),
            "exists": VISA32_WOW.is_file(),
            "pe": _pe_machine(VISA32_WOW) if VISA32_WOW.is_file() else None,
        },
        "system32": {
            "path": str(VISA32_SYS),
            "exists": VISA32_SYS.is_file(),
            "pe": _pe_machine(VISA32_SYS) if VISA32_SYS.is_file() else None,
        },
        "ivi_bin32": str(IVI_BIN32),
        "ivi_bin32_exists": IVI_BIN32.is_dir(),
        "ivi_bin32_visa32": (IVI_BIN32 / "visa32.dll").is_file(),
    }


def probe_cscript(root: Path = ROOT) -> dict[str, Any]:
    found = shutil.which("cscript")
    return {
        "syswow64": {"path": str(CSCRIPT_WOW), "exists": CSCRIPT_WOW.is_file()},
        "on_path": found,
        "size": CSCRIPT_WOW.stat().st_size if CSCRIPT_WOW.is_file() else None,
    }


def probe_console(root: Path = ROOT) -> dict[str, Any]:
    code_page: int | None = None
    source = "none"
    try:
        code_page = int(ctypes.windll.kernel32.GetConsoleOutputCP())
        source = "GetConsoleOutputCP"
    except (OSError, AttributeError):
        code_page = None
    if not code_page:
        probe = _run(["cmd", "/c", "chcp"], timeout=20)
        match = re.search(r"(\d{3,5})", probe["out"] + probe["err"])
        if match:
            code_page = int(match.group(1))
            source = "chcp"
    return {
        "code_page": code_page,
        "source": source,
        "stdout_encoding": getattr(sys.stdout, "encoding", None),
        "utf8_env": os.environ.get("PYTHONUTF8", ""),
    }


def probe_git(root: Path = ROOT) -> dict[str, Any]:
    head = _run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], timeout=30)
    status = _run(["git", "-C", str(root), "status", "--porcelain=v1"], timeout=60)
    tracked: list[str] = []
    untracked: list[str] = []
    if status["rc"] == 0:
        for line in status["out"].splitlines():
            if not line.strip():
                continue
            if line.startswith("??"):
                untracked.append(line[3:].strip())
            else:
                tracked.append(line.strip())
    return {
        "head": head["out"].strip() if head["rc"] == 0 else None,
        "git_ok": status["rc"] == 0,
        "tracked_dirty": tracked,
        "untracked": untracked,
        "error": None if status["rc"] == 0 else status["err"].strip()[:200],
    }


def probe_samples(root: Path = ROOT) -> dict[str, Any]:
    path = root / "components" / "samples.json"
    result: dict[str, Any] = {
        "path": str(path),
        "exists": path.is_file(),
        "total": None,
        "verified_at_nonempty": None,
        "error": None,
    }
    if not path.is_file():
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    samples = data.get("samples", data) if isinstance(data, dict) else data
    if isinstance(samples, list):
        result["total"] = len(samples)
        result["verified_at_nonempty"] = sum(
            1
            for item in samples
            if isinstance(item, dict) and str(item.get("verified_at") or "").strip()
        )
    return result


def probe_registry(root: Path = ROOT) -> dict[str, Any]:
    path = root / "components" / "registry.json"
    result: dict[str, Any] = {
        "path": str(path),
        "exists": path.is_file(),
        "total": None,
        "verified": None,
        "error": None,
    }
    if not path.is_file():
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    components = data.get("components") if isinstance(data, dict) else data
    if isinstance(components, list):
        result["total"] = len(components)
        result["verified"] = sum(
            1 for item in components if isinstance(item, dict) and item.get("verified") is True
        )
    return result


def probe_artifacts(root: Path = ROOT) -> dict[str, Any]:
    verify = root / "gen" / "verify"
    golden = verify / "golden"
    old_dirs: list[str] = []
    try:
        old_dirs = sorted(p.name for p in verify.iterdir() if p.is_dir() and re.match(r"g2_", p.name))
    except OSError:
        old_dirs = []
    return {
        "golden_dir": str(golden),
        "golden_files": _count_sha256(golden),
        "expected_golden": EXPECTED_GOLDEN,
        "g2_old_dirs": old_dirs,
    }


DEFAULT_PROBES: dict[str, Any] = {
    "python": probe_python,
    "venv": probe_venv,
    "labview_install": probe_labview_install,
    "labview_running": probe_labview_running,
    "visa": probe_visa,
    "cscript": probe_cscript,
    "console": probe_console,
    "git": probe_git,
    "samples": probe_samples,
    "registry": probe_registry,
    "artifacts": probe_artifacts,
}


# --------------------------------------------------------------------------- #
# 把探测结果翻译成检查项
# --------------------------------------------------------------------------- #
def _check_python(info: dict[str, Any]) -> Check:
    version = str(info.get("version") or "?")
    parts = tuple(info.get("version_tuple") or ())
    bitness = info.get("bitness")
    ok = bool(parts) and parts >= (3, 10)
    status = STATUS_PASS if ok else STATUS_BLOCK
    return Check(
        cid="python",
        group="env",
        title="Python 版本/位宽",
        status=status,
        detail="Python %s（%s 位）%s" % (version, bitness, info.get("executable") or ""),
        advice="" if ok else "需要 Python ≥ 3.10；本仓库脚本按 3.12 验证",
        evidence={
            "version": version,
            "bitness": bitness,
            "executable": info.get("executable"),
            "implementation": info.get("implementation"),
        },
    )


def _check_venv(info: dict[str, Any]) -> Check:
    exists = bool(info.get("exists"))
    pytest_ok = bool(info.get("pytest"))
    ruff_ok = bool(info.get("ruff_exe"))
    if exists and pytest_ok and ruff_ok:
        status, advice = STATUS_PASS, ""
    elif exists:
        status = STATUS_BLOCK
        missing = []
        if not pytest_ok:
            missing.append("pytest")
        if not ruff_ok:
            missing.append("ruff")
        advice = "venv 缺 %s：按 docs 的离线依赖方式补装（不联网可先在系统 Python 跑，但门禁要求 venv）" % (
            "、".join(missing)
        )
    else:
        status, advice = STATUS_BLOCK, "创建/恢复 gen\\tmp\\.venv（门禁与测试都按它验证）"
    return Check(
        cid="venv",
        group="env",
        title="离线工具链 venv（pytest/ruff）",
        status=status,
        detail="venv python=%s pytest=%s ruff=%s 版本=%s%s"
        % (
            "有" if exists else "缺",
            "有" if pytest_ok else "缺",
            "有" if ruff_ok else "缺",
            info.get("python_version") or "?",
            ("（%s）" % info["error"]) if info.get("error") else "",
        ),
        advice=advice,
        evidence={
            "path": info.get("path"),
            "ruff_exe": info.get("ruff_exe"),
            "python_version": info.get("python_version"),
        },
    )


def _check_labview_install(info: dict[str, Any]) -> Check:
    ok = bool(info.get("exe_exists"))
    return Check(
        cid="labview_install",
        group="env",
        title="LabVIEW 2025（32 位）安装",
        status=STATUS_PASS if ok else STATUS_BLOCK,
        detail="exe=%s 版本=%s 位宽=%s size=%s"
        % (
            "存在" if ok else "缺",
            info.get("file_version") or "?",
            info.get("pe_machine") or "?",
            info.get("size"),
        ),
        advice=""
        if ok
        else "安装 LabVIEW 2025 32 位到默认目录（%s）" % info.get("dir"),
        evidence={
            "dir": info.get("dir"),
            "exe": info.get("exe"),
            "file_version": info.get("file_version"),
            "pe_machine": info.get("pe_machine"),
        },
    )


def _check_labview_running(info: dict[str, Any]) -> Check:
    running = info.get("running")
    if running is True:
        status = STATUS_PASS
        detail = "LabVIEW.exe 在运行（探测方式：%s）" % info.get("method")
        advice = ""
    elif running is False:
        status = STATUS_BLOCK
        detail = "LabVIEW.exe 未运行（探测方式：%s）" % info.get("method")
        advice = (
            "打开 LabVIEW 2025（32 位）→ Tools > Options > VI Server → 勾选 "
            "ActiveX 与 TCP/IP（端口 3363）→ 再跑 preflight 复查"
        )
    else:
        status = STATUS_UNKNOWN
        detail = "进程探测失败：%s" % (info.get("error") or "未知原因")
        advice = "用任务管理器确认 LabVIEW.exe 是否在跑；无法确认时不要当真机门禁已就绪"
    return Check(
        cid="labview_running",
        group="env",
        title="LabVIEW 进程（决定 setup/batch/vibe/skeleton 能否跑）",
        status=status,
        detail=detail,
        advice=advice,
        evidence={
            "method": info.get("method"),
            "error": info.get("error"),
            "matches": info.get("matches"),
        },
    )


def _check_visa(info: dict[str, Any]) -> Check:
    wow = info.get("syswow64") or {}
    sys32 = info.get("system32") or {}
    if wow.get("exists"):
        status = STATUS_PASS
        detail = "32 位 VISA 在（SysWOW64\\visa32.dll，PE=%s）" % wow.get("pe")
        advice = ""
    else:
        status = STATUS_WARN
        detail = "32 位 VISA 缺失（SysWOW64\\visa32.dll 不存在）；System32 的 pe=%s；IVI WinNT\\Bin 空=%s" % (
            sys32.get("pe"),
            not info.get("ivi_bin32_visa32"),
        )
        advice = (
            "visa.* 组件暂不可用（已知缺口，不阻塞本次 G2 六步）；A 轴先用 TCP 直连 Python 假仪器；"
            "要跑 VISA 再装 NI-VISA 2024+ 32 位 Runtime（只需 Runtime，装完重启复跑 preflight）"
        )
    return Check(
        cid="visa32",
        group="env",
        title="32 位 VISA 运行时（visa.* 组件依赖）",
        status=status,
        detail=detail,
        advice=advice,
        evidence={
            "syswow64": wow,
            "system32": sys32,
            "ivi_bin32_exists": info.get("ivi_bin32_exists"),
        },
    )


def _check_cscript(info: dict[str, Any]) -> Check:
    wow = info.get("syswow64") or {}
    ok = bool(wow.get("exists"))
    return Check(
        cid="cscript",
        group="env",
        title="32 位 cscript（COM 桥）",
        status=STATUS_PASS if ok else STATUS_BLOCK,
        detail="SysWOW64\\cscript.exe=%s size=%s on_path=%s"
        % ("存在" if ok else "缺", info.get("size"), info.get("on_path")),
        advice="" if ok else "检查 C:\\Windows\\SysWOW64\\cscript.exe 是否存在（32 位组件缺失）",
        evidence={"path": wow.get("path"), "on_path": info.get("on_path")},
    )


def _check_console(info: dict[str, Any]) -> Check:
    cp = info.get("code_page")
    if cp == 65001:
        status, advice = STATUS_PASS, ""
    elif cp == 936:
        status = STATUS_WARN
        advice = (
            "当前控制台是 GBK(936)：直接跑 python 生成器可能因 ²/¬ 等字符 UnicodeEncodeError；"
            "G2 请用 g2.bat（它已设 PYTHONUTF8=1/PYTHONIOENCODING=utf-8），或先 chcp 65001"
        )
    else:
        status, advice = STATUS_PASS, ""
    return Check(
        cid="console_cp",
        group="env",
        title="控制台代码页（GBK 编码风险）",
        status=status,
        detail="code_page=%s（%s），stdout=%s，PYTHONUTF8=%s"
        % (cp, info.get("source"), info.get("stdout_encoding"), info.get("utf8_env") or "未设"),
        advice=advice,
        evidence={"code_page": cp, "source": info.get("source"), "utf8_env": info.get("utf8_env")},
    )


def _check_git(info: dict[str, Any]) -> Check:
    if not info.get("git_ok"):
        return Check(
            cid="git",
            group="repo",
            title="git 工作树（dirty 会污染 golden 归因）",
            status=STATUS_UNKNOWN,
            detail="git status 失败：%s" % (info.get("error") or "未知原因"),
            advice="在仓库根执行 git status 确认；无法判定时不要用本次结果做基线",
            evidence={"head": info.get("head")},
        )
    tracked = info.get("tracked_dirty") or []
    untracked = info.get("untracked") or []
    if tracked:
        status = STATUS_BLOCK
        detail = "有 %d 处已跟踪改动（HEAD=%s）" % (len(tracked), info.get("head"))
        advice = "先 git stash / commit（Lead 统一提交）再跑 G2：dirty 树会让 27/27 与 golden 无法归因到某个 commit"
    elif untracked:
        status = STATUS_WARN
        detail = "%d 个未跟踪文件（HEAD=%s），已跟踪文件干净" % (len(untracked), info.get("head"))
        advice = "未跟踪文件不影响 golden 比对；但请在 G2 前确认没有半成品脚本在 PATH/目录里抢名"
    else:
        status = STATUS_PASS
        detail = "工作树干净（HEAD=%s）" % info.get("head")
        advice = ""
    return Check(
        cid="git",
        group="repo",
        title="git 工作树（dirty 会污染 golden 归因）",
        status=status,
        detail=detail,
        advice=advice,
        evidence={
            "head": info.get("head"),
            "tracked_dirty": tracked[:20],
            "untracked": untracked[:20],
        },
    )


def _check_samples(info: dict[str, Any]) -> Check:
    if not info.get("exists"):
        return Check(
            cid="samples",
            group="repo",
            title="采样登记 components\\samples.json",
            status=STATUS_UNKNOWN,
            detail="文件不存在（%s）" % info.get("path"),
            advice=(
                "采样登记尚未落地：G2 当天若要做连接器采样，先把 6 张采样 VI 的证据登记到 "
                "components\\samples.json（samples 工具未合并则手工登记）；本项未检查 ≠ 通过"
            ),
            evidence={"path": info.get("path")},
        )
    if info.get("error"):
        return Check(
            cid="samples",
            group="repo",
            title="采样登记 components\\samples.json",
            status=STATUS_UNKNOWN,
            detail="文件存在但无法解析：%s" % info["error"],
            advice="修好 JSON 或重新生成 samples.json",
            evidence={"path": info.get("path")},
        )
    total = info.get("total")
    filled = info.get("verified_at_nonempty")
    if not total:
        status, advice = STATUS_WARN, "samples.json 为空：G2 后采样登记会没有可比对基线"
    elif not filled:
        status = STATUS_WARN
        advice = "有 %d 条采样但都没有 verified_at：G2 后请逐条回填采样时间" % total
    else:
        status, advice = STATUS_PASS, ""
    return Check(
        cid="samples",
        group="repo",
        title="采样登记 components\\samples.json",
        status=status,
        detail="samples=%s，verified_at 非空=%s" % (total, filled),
        advice=advice,
        evidence={"path": info.get("path"), "total": total, "verified_at_nonempty": filled},
    )


def _check_registry(info: dict[str, Any]) -> Check:
    if not info.get("exists"):
        return Check(
            cid="registry",
            group="repo",
            title="组件 registry（verified 数）",
            status=STATUS_BLOCK,
            detail="components\\registry.json 不存在",
            advice="恢复 registry 或先跑 components 脚手架工具",
            evidence={"path": info.get("path")},
        )
    total = info.get("total")
    verified = info.get("verified")
    if info.get("error"):
        status, advice = STATUS_UNKNOWN, "registry 无法解析：%s" % info["error"]
    elif not verified:
        status = STATUS_WARN
        advice = (
            "0/%s 已验证：G2 的 27/27 不受影响，但编排器会判 BLOCKED_COMPONENTS；"
            "G2 后按 SOP 回填 verified/golden" % (total,)
        )
    else:
        status, advice = STATUS_PASS, ""
    return Check(
        cid="registry",
        group="repo",
        title="组件 registry（verified 数）",
        status=status,
        detail="组件=%s，verified=%s/%s" % (total, verified, total),
        advice=advice,
        evidence={"path": info.get("path"), "total": total, "verified": verified},
    )


def _check_artifacts(info: dict[str, Any]) -> Check:
    golden = info.get("golden_files")
    expected = info.get("expected_golden") or EXPECTED_GOLDEN
    if golden is None:
        return Check(
            cid="artifacts",
            group="repo",
            title="golden 快照与旧 G2 产物",
            status=STATUS_UNKNOWN,
            detail="无法读取 gen\\verify\\golden",
            advice="确认目录存在且可读",
            evidence={"golden_dir": info.get("golden_dir")},
        )
    if golden == 0:
        status = STATUS_BLOCK
        detail = "golden 快照 0 份"
        advice = "先跑 goldengen/golden.py 生成快照（否则 G2 的 golden 步必红）"
    elif golden < expected:
        status = STATUS_BLOCK
        detail = "golden 快照 %d 份，少于期望 %d 份" % (golden, expected)
        advice = "补齐快照：%d 份缺失会让 golden 步红" % (expected - golden)
    else:
        status = STATUS_PASS
        detail = "golden 快照 %d 份（期望 %d）；历史 g2 产物 %d 个" % (
            golden,
            expected,
            len(info.get("g2_old_dirs") or []),
        )
        advice = ""
    old = info.get("g2_old_dirs") or []
    return Check(
        cid="artifacts",
        group="repo",
        title="golden 快照与旧 G2 产物",
        status=status,
        detail=detail if status == STATUS_BLOCK else "%s（旧目录：%s）" % (detail, ", ".join(old) or "无"),
        advice=advice,
        evidence={
            "golden_dir": info.get("golden_dir"),
            "golden_files": golden,
            "expected_golden": expected,
            "g2_old_dirs": old[-5:],
        },
    )


CHECK_BUILDERS: tuple[tuple[str, Any], ...] = (
    ("python", _check_python),
    ("venv", _check_venv),
    ("labview_install", _check_labview_install),
    ("labview_running", _check_labview_running),
    ("visa", _check_visa),
    ("cscript", _check_cscript),
    ("console", _check_console),
    ("git", _check_git),
    ("samples", _check_samples),
    ("registry", _check_registry),
    ("artifacts", _check_artifacts),
)


# --------------------------------------------------------------------------- #
# 六步预演（复用 g2_gate 的步骤定义）
# --------------------------------------------------------------------------- #
def load_g2_steps(include_skeleton: bool = True) -> list[dict[str, Any]]:
    """import `tools/g2_gate.py` 并取其步骤定义（不复制判定逻辑、不执行）。"""
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    try:
        import g2_gate  # noqa: PLC0415  (延迟 import，避免测试/独立运行时的路径问题)
    except ImportError as exc:  # pragma: no cover - 只有当 g2_gate 被删/改名
        raise RuntimeError("无法 import tools/g2_gate.py：%s" % exc) from exc
    steps = []
    for step in g2_gate._steps(include_skeleton):
        marker = step.ok_re
        if step.marker_fn is not None and not marker:
            marker = step.note or "marker_fn（运行时计算）"
        steps.append(
            {
                "key": step.key,
                "title": step.title,
                "argv": list(step.argv),
                "command": " ".join(step.argv),
                "ok_re": step.ok_re,
                "expect_rc": list(step.expect_rc),
                "required": step.required,
                "timeout_s": step.timeout_s,
                "expected_marker": marker,
                "note": step.note,
                "needs_labview": STEP_NEEDS_LV.get(step.key, True),
                "log_path": "gen\\verify\\g2_<时间戳>\\%s.log" % step.key,
                "out_dir": "gen\\verify\\g2_<时间戳>\\",
            }
        )
    return steps


def annotate_steps(steps: list[dict[str, Any]], labview_running: bool | None) -> list[dict[str, Any]]:
    """给每步标注"无 LabVIEW 时的预期结果"与"红了先看哪一条"。"""
    for step in steps:
        needs = bool(step.get("needs_labview"))
        if labview_running is True:
            expectation = "预期 pass（宿主在场）" if needs else "预期 pass（离线步）"
        elif labview_running is False:
            if needs:
                expectation = "预期 fail/blocked（LabVIEW 未运行）"
            else:
                expectation = "预期 pass（离线步，不需要 LabVIEW）"
        else:
            expectation = "未知（进程探测失败）"
        step["expectation"] = expectation
        step["first_look"] = _first_look(step)
    return steps


def _first_look(step: dict[str, Any]) -> str:
    key = step.get("key")
    marker = step.get("expected_marker") or "契约标记"
    if key == "list":
        return "先数用例行数：期望 27 行、rc=0（marker_fn「用例行数=27 rc=0」）"
    if key == "batch":
        return "先看 `BATCH_RESULT=x/y` 与第一行 GEN/RDX/UID 红；红了不要重跑刷绿"
    if key == "golden":
        return "先看 `GOLDEN_RESULT=x/y PASS` 与第一份 sha256 不匹配的快照名"
    if key == "setup":
        return "先看 `RESULT=FAIL` 上面是哪一项：LabVIEW COM / VI Server 最常见"
    if key == "vibe":
        return "先看 `VIBE_VERDICT=` 与最后一段 rc；6503 多为 COM 会话被占"
    if key == "skeleton":
        return "先看 `EXP_SKELETON_CONNECTOR=`；rc=78 表示 blocked（宿主不在场），不是失败"
    return "先看 `%s` 是否出现，再看 rc 与日志尾部 40 行" % marker


# --------------------------------------------------------------------------- #
# 汇总
# --------------------------------------------------------------------------- #
def _collect_infos(root: Path = ROOT, probes: dict[str, Any] | None = None) -> dict[str, Any]:
    """跑全部探测一次，返回 {probe_name: info}（测试可注入 probes 覆盖）。"""
    merged = dict(DEFAULT_PROBES)
    if probes:
        merged.update(probes)
    return {name: merged[name](root) for name in DEFAULT_PROBES if name in merged}


def collect_checks(
    root: Path = ROOT,
    probes: dict[str, Any] | None = None,
    infos: dict[str, Any] | None = None,
) -> list[Check]:
    """把探测结果翻译成检查项（probes/infos 可注入，便于离线测试）。"""
    data = infos if infos is not None else _collect_infos(root, probes)
    return [builder(data[name]) for name, builder in CHECK_BUILDERS]


def build_result(
    *,
    root: Path = ROOT,
    probes: dict[str, Any] | None = None,
    include_steps: bool = True,
) -> dict[str, Any]:
    infos = _collect_infos(root, probes)
    checks = collect_checks(root=root, infos=infos)
    running_info = infos.get("labview_running") or {}
    running = running_info.get("running")
    steps: list[dict[str, Any]] = []
    if include_steps:
        try:
            steps = annotate_steps(load_g2_steps(True), running)
        except RuntimeError as exc:
            steps = [{"key": "unavailable", "title": "无法读取 g2_gate 步骤定义", "error": str(exc)}]

    blockers = [c.to_dict() for c in checks if c.status == STATUS_BLOCK]
    unknowns = [c.to_dict() for c in checks if c.status == STATUS_UNKNOWN]
    warnings = [c.to_dict() for c in checks if c.status == STATUS_WARN]
    known_gaps = [c.to_dict() for c in checks if c.cid == "visa32" and c.status == STATUS_WARN]
    verdict = "PASS" if not blockers and not unknowns else "BLOCKED"
    exit_code = EXIT_PASS if verdict == "PASS" else EXIT_BLOCKED
    counters = {
        STATUS_PASS: sum(1 for c in checks if c.status == STATUS_PASS),
        STATUS_WARN: len(warnings),
        STATUS_BLOCK: len(blockers),
        STATUS_UNKNOWN: len(unknowns),
    }
    return {
        "tool": "preflight",
        "schema": SCHEMA,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "repo": str(root),
        "python": sys.executable,
        "git_head": next((c.evidence.get("head") for c in checks if c.cid == "git"), None),
        "labview_running": running,
        "labview_probe": {
            k: v for k, v in running_info.items() if k in ("method", "error", "matches", "process_count")
        },
        "summary": counters,
        "checks": [c.to_dict() for c in checks],
        "blockers": blockers,
        "warnings": warnings,
        "unknowns": unknowns,
        "known_gaps": known_gaps,
        "steps": steps,
        "verdict": verdict,
        "exit_code": exit_code,
        "next_actions": _next_actions(blockers, unknowns, warnings),
    }


def _next_actions(
    blockers: list[dict[str, Any]],
    unknowns: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> list[str]:
    actions: list[str] = []
    for item in blockers:
        if item.get("advice"):
            actions.append("[必须] %s：%s" % (item["title"], item["advice"]))
    for item in unknowns:
        if item.get("advice"):
            actions.append("[待确认] %s：%s" % (item["title"], item["advice"]))
    for item in warnings:
        if item.get("advice"):
            actions.append("[已知缺口] %s：%s" % (item["title"], item["advice"]))
    if not actions:
        actions.append("全部前置通过：用 g2.bat 跑六步；红了先看 summary.json 的 steps[].reason")
    return actions


# --------------------------------------------------------------------------- #
# 渲染
# --------------------------------------------------------------------------- #
_SYMBOL = {
    STATUS_PASS: "[PASS]",
    STATUS_WARN: "[WARN]",
    STATUS_BLOCK: "[BLOCK]",
    STATUS_UNKNOWN: "[UNKNOWN]",
}


def render_text(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(
        "PREFLIGHT %s  repo=%s  head=%s  labview=%s"
        % (
            result.get("generated_at"),
            result.get("repo"),
            result.get("git_head") or "?",
            result.get("labview_running"),
        )
    )
    counts = result.get("summary") or {}
    lines.append(
        "汇总: pass=%s warn=%s block=%s unknown=%s"
        % (counts.get("pass", 0), counts.get("warn", 0), counts.get("block", 0), counts.get("unknown", 0))
    )
    lines.append("")
    lines.append("== 前置检查 ==")
    for item in result.get("checks") or []:
        symbol = _SYMBOL.get(item.get("status"), "[?]")
        lines.append("%s %-16s %s" % (symbol, item.get("id"), item.get("detail")))
        if item.get("advice"):
            lines.append("        → %s" % item["advice"])
    steps = result.get("steps") or []
    if steps:
        lines.append("")
        lines.append("== G2 六步预演（不执行；命令来自 tools/g2_gate.py）==")
        for index, step in enumerate(steps, start=1):
            lines.append(
                "%d. [%s] %s" % (index, step.get("key"), step.get("title"))
            )
            lines.append("   命令: %s" % step.get("command"))
            lines.append(
                "   期望: rc=%s 标记=%s 超时=%ss 必跑=%s"
                % (
                    step.get("expect_rc"),
                    step.get("ok_re") or "（见 note/marker_fn）",
                    step.get("timeout_s"),
                    step.get("required"),
                )
            )
            lines.append("   预期结果: %s" % step.get("expectation"))
            lines.append("   日志: %s" % step.get("log_path"))
            lines.append("   红了先看: %s" % step.get("first_look"))
    actions = result.get("next_actions") or []
    if actions:
        lines.append("")
        lines.append("== 下一步 ==")
        for action in actions:
            lines.append(" - %s" % action)
    lines.append("")
    lines.append("PREFLIGHT=%s (exit=%s)" % (result.get("verdict"), result.get("exit_code")))
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="preflight.py",
        description="G2 当天预检（零 COM、不启动 LabVIEW）：能不能跑 / 会得到什么 / 红了先看哪",
    )
    parser.add_argument("--json", action="store_true", help="输出机读 JSON")
    parser.add_argument("--out", default="", help="把 JSON 结果写到指定文件（UTF-8 无 BOM、LF）")
    parser.add_argument("--no-steps", action="store_true", help="不打印六步预演")
    parser.add_argument("--root", default="", help="仓库根（默认脚本上两级，仅测试/CI 用）")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve() if args.root else ROOT
    if args.root and not root.is_dir():
        parser.error("--root 不是目录：%s" % root)
        return EXIT_USAGE
    result = build_result(root=root, include_steps=not args.no_steps)
    if args.out:
        target = Path(args.out)
        if not target.is_absolute():
            target = root / target
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        result["out"] = str(target)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render_text(result))
        if args.out and result.get("out"):
            print("PREFLIGHT_JSON=%s" % result["out"])
    return int(result["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
