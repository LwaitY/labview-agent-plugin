"""g2_gate.py —— G2 真机门禁一键执行器（按 docs/G2_RUNBOOK_zh.md 的顺序跑全部命令并收集证据）。

它做的事只有四件：
  1) 按固定顺序跑 5 条主命令 + 1 条附加实验（可选），逐步落盘日志；
  2) 用每步的**契约标记**判定 pass / fail / blocked（不靠"看起来像成功"）；
  3) 写 `gen/verify/g2_<ts>/summary.json` 与 `PASSBACK.md`（就是需要回贴给 Lead 的那一块）；
  4) 给出明确退出码，方便人工/CI 判断"真绿 / 真红 / 未验证"。

关键纪律（与 runbook 一致）：
  * 一步红就停（`--keep-going` 可改），避免"坏 VI 再喂一遍"导致 COM 长时间假死；
  * `BLOCKED_LV` / rc=78 一律记 `blocked`（未验证），绝不折算成 PASS；
  * 全程不启动、不关闭 LabVIEW —— 宿主必须由用户自己开好。

用法：
  python -X utf8 tools\\g2_gate.py                  # 全跑（含骨架实验）
  python -X utf8 tools\\g2_gate.py --no-skeleton    # 只跑 5 条主命令
  python -X utf8 tools\\g2_gate.py --only setup,batch
  python -X utf8 tools\\g2_gate.py --keep-going --json
  python -X utf8 tools\\g2_gate.py --selftest       # 纯离线自检（不碰 COM/子进程）

退出码：0=全 PASS；1=有红（fail/error）；2=用法错误；78=全部 blocked（宿主不在场）；
        3=混合（有 pass 也有 blocked，但没有红）；4=内部错误。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GEN_VERIFY = ROOT / "gen" / "verify"
PY = sys.executable
VIBE_REQ = "算一下 (7+3)*(7-3)"
# batch_run.CASES 的条数（2026-12-20 增补 20 条单原语覆盖后 27 → 47）
EXPECTED_BATCH_CASES = 47

EXIT_PASS = 0
EXIT_RED = 1
EXIT_USAGE = 2
EXIT_MIXED = 3
EXIT_INTERNAL = 4
EXIT_BLOCKED = 78

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_BLOCKED = "blocked"
STATUS_SKIP = "skip"
STATUS_ERROR = "error"

BLOCKED_RE = re.compile(r"BLOCKED_LV|EXIT_BLOCKED|blocked:no_labview", re.IGNORECASE)


# --------------------------------------------------------------------------- #
# 步骤定义
# --------------------------------------------------------------------------- #
@dataclass
class Step:
    """一个门禁步骤：命令 + 判定规则 + 超时。"""

    key: str
    title: str
    argv: list[str]
    ok_re: str | None = None
    timeout_s: int = 600
    required: bool = True
    extra_ok: Callable[[str, int], bool] | None = None
    marker_fn: Callable[[str], str] | None = None
    expect_rc: tuple[int, ...] = (0,)
    note: str = ""
    needs_labview: bool = False


def _steps(include_skeleton: bool) -> list[Step]:
    py = PY
    steps = [
        Step(
            key="setup",
            title="环境自检（COM / VI Server）",
            argv=[py, "-X", "utf8", str(ROOT / "setup_check.py")],
            ok_re=r"^RESULT=PASS$",
            timeout_s=180,
            note="失败最常见原因：ActiveX 没勾 / 只有 2023 实例",
            needs_labview=True,
        ),
        Step(
            key="list",
            title="用例清单冒烟（纯离线）",
            argv=[py, "-X", "utf8", str(ROOT / "gen" / "scripts" / "batch_run.py"), "list"],
            timeout_s=180,
            extra_ok=lambda text, rc: rc == 0 and _count_case_lines(text) == EXPECTED_BATCH_CASES,
            marker_fn=lambda text: "用例行数=%d rc=0" % _count_case_lines(text),
            note="期望 %d 行用例、rc=0" % EXPECTED_BATCH_CASES,
        ),
        Step(
            key="batch",
            title="全量回归 %d/%d（核心）" % (EXPECTED_BATCH_CASES, EXPECTED_BATCH_CASES),
            argv=[py, "-X", "utf8", str(ROOT / "gen" / "scripts" / "batch_run.py"), "run"],
            ok_re=r"BATCH_RESULT=(\d+)/\1$",
            timeout_s=1800,
            note="这一步才产生'可信绿'；红了不要重跑刷绿",
        ),
        Step(
            key="golden",
            title="golden 快照比对（28 份语义块 sha256）",
            argv=[py, "-X", "utf8", str(ROOT / "gen" / "scripts" / "golden.py"), "check"],
            ok_re=r"GOLDEN_RESULT=(\d+)/\1 PASS",
            timeout_s=300,
        ),
        Step(
            key="vibe",
            title="端到端一句话链路",
            argv=[
                py,
                "-X",
                "utf8",
                str(ROOT / "gen" / "scripts" / "vibe.py"),
                "run",
                "--req",
                VIBE_REQ,
            ],
            ok_re=r"VIBE_VERDICT=PASS",
            timeout_s=600,
        ),
    ]
    if include_skeleton:
        steps.append(
            Step(
                key="skeleton",
                title="M3-a1 骨架连接器实验（E2/E3 需 LabVIEW）",
                argv=[
                    py,
                    "-X",
                    "utf8",
                    str(ROOT / "tools" / "exp_skeleton_connector.py"),
                    "--with-lv",
                    "--json",
                ],
                ok_re=r"EXP_SKELETON_CONNECTOR=(?!BLOCKED)\w+",
                timeout_s=900,
                required=False,
                note="E1 离线已 PASS；这里要的是 E2/E3 真机证据",
            )
        )
    return steps


CASE_LINE_RE = re.compile(r"^\s*[\w@.]+\s+")


def _count_case_lines(text: str) -> int:
    """统计 `batch_run.py list` 的用例行数（形如 `prim_add 单原语加法 3+5`）。"""
    return sum(1 for line in text.splitlines() if CASE_LINE_RE.match(line))


# --------------------------------------------------------------------------- #
# 判定
# --------------------------------------------------------------------------- #
@dataclass
class StepResult:
    key: str
    title: str
    status: str
    rc: int | None = None
    duration_s: float = 0.0
    marker: str = ""
    reason: str = ""
    log_path: str = ""
    artifacts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "status": self.status,
            "rc": self.rc,
            "duration_s": round(self.duration_s, 3),
            "marker": self.marker,
            "reason": self.reason,
            "log_path": self.log_path,
            "artifacts": self.artifacts,
        }


def judge(step: Step, text: str, rc: int, timed_out: bool = False) -> tuple[str, str, str]:
    """纯函数：根据输出文本 + 退出码判定 (status, marker, reason)。"""
    if timed_out:
        return STATUS_ERROR, "", "超时（%ds）：见日志尾部" % step.timeout_s
    marker = ""
    if step.ok_re:
        for line in reversed(text.splitlines()):
            if re.search(step.ok_re, line.strip()):
                marker = line.strip()
                break
    elif step.marker_fn is not None:
        marker = step.marker_fn(text)
    else:
        for line in reversed(text.splitlines()):
            if line.strip():
                marker = line.strip()
                break

    blocked_line = ""
    for line in text.splitlines():
        if BLOCKED_RE.search(line):
            blocked_line = line.strip()
            break
    if rc == EXIT_BLOCKED or blocked_line:
        return STATUS_BLOCKED, blocked_line or marker, "宿主不在场或门禁主动阻断（未验证，不是失败）"

    if step.extra_ok is not None:
        if step.extra_ok(text, rc):
            return STATUS_PASS, marker, ""
        return STATUS_FAIL, marker, "输出未满足该步契约（rc=%s）" % rc

    if step.ok_re:
        if marker and rc in step.expect_rc:
            return STATUS_PASS, marker, ""
        if rc != 0:
            return STATUS_FAIL, marker, "rc=%s（期望 %s）%s" % (rc, list(step.expect_rc), _first_fail_line(text))
        return STATUS_FAIL, marker, "未出现契约标记（期望匹配 %s）%s" % (step.ok_re, _first_fail_line(text))

    return STATUS_FAIL, marker, "该步没有可判定契约（配置错误）"


def _first_fail_line(text: str) -> str:
    """把 setup_check 之类工具的第一条 FAIL 行摘出来，便于回贴时定位。"""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("FAIL") or stripped.startswith("Traceback"):
            return "｜证据：`%s`" % stripped[:160]
    return ""


def labview_step_blocked(step: Step, host: dict[str, Any], *, force: bool = False) -> bool:
    """LabVIEW 在场性不可信时，依赖宿主的步骤**不执行**，直接判 blocked（未验证 ≠ 失败）。

    为什么需要这道闸：`setup_check.py` 在 COM 不可用时只能报 `RESULT=FAIL`/rc=1（它分不清
    "环境坏了"与"LabVIEW 根本不在"），于是"用户忘了开 LabVIEW"会被 after_g2 判成 `FAIL`，
    让人误以为回归真的坏了。改成先看宿主快照：没有 LabVIEW.exe（且没给 `--force-lv-steps`）
    就记 `blocked` + rc=78（与 `BLOCKED_LV` 约定一致，D-001/D-024）。

    两种情况都要闸（都不能产出可信证据，D-028）：
    - `labview_probe == "ok"` 且进程数 0 → 确实没开；
    - `labview_probe != "ok"`（`tasklist` 被拒/不可用）→ **无法判定**，宁可判未验证也不误判红。
    """
    if force or not step.needs_labview:
        return False
    probe = str(host.get("labview_probe") or "ok")
    if probe != "ok":
        return True
    return int(host.get("labview_processes") or 0) == 0


def blocked_reason(step: Step, host: dict[str, Any]) -> str:
    """被闸时的标记：区分"没开"与"问不出"，后者给出可执行建议。"""
    probe = str(host.get("labview_probe") or "ok")
    if probe != "ok":
        detail = str(host.get("labview_probe_detail") or probe)
        return (
            "BLOCKED_UNKNOWN=无法判定 LabVIEW 是否在场（进程探测：%s）；"
            "若确认已打开且已启用 VI 服务器 ActiveX，加 --force-lv-steps 强制跑本步" % detail
        )
    return "BLOCKED_LV=LabVIEW.exe 不在场（未启动）"



# --------------------------------------------------------------------------- #
# 执行
# --------------------------------------------------------------------------- #
def run_step(step: Step, out_dir: Path, keep_going: bool) -> StepResult:
    log_path = out_dir / (step.key + ".log")
    env = dict(os.environ)
    env.setdefault("PYTHONPYCACHEPREFIX", str(Path(os.environ.get("TEMP", ".")) / "pyc"))
    env.setdefault("PYTHONIOENCODING", "utf-8")
    started = time.monotonic()
    timed_out = False
    rc: int | None = None
    try:
        proc = subprocess.run(
            step.argv,
            cwd=str(ROOT),
            capture_output=True,
            env=env,
            timeout=step.timeout_s,
        )
        rc = proc.returncode
        text = _decode(proc.stdout) + _decode(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = None
        text = _decode(exc.stdout or b"") + _decode(exc.stderr or b"")
        text += "\n[g2_gate] TIMEOUT after %ss\n" % step.timeout_s
    except OSError as exc:  # 解释器/脚本不存在等
        text = "[g2_gate] 无法执行：%s\n" % exc
        rc = None
    duration = time.monotonic() - started

    header = "# %s | %s\n# argv: %s\n# rc=%s\n\n" % (
        step.key,
        step.title,
        " ".join(step.argv),
        rc,
    )
    _write_text(log_path, header + text)

    if rc is None and not timed_out:
        status, marker, reason = STATUS_ERROR, "", "命令无法启动（见日志）"
    else:
        status, marker, reason = judge(step, text, -1 if rc is None else rc, timed_out=timed_out)

    artifacts = _scan_artifacts(text)
    try:
        displayed = str(log_path.relative_to(ROOT))
    except ValueError:  # --out 指到仓库外
        displayed = str(log_path)
    return StepResult(
        key=step.key,
        title=step.title,
        status=status,
        rc=rc,
        duration_s=duration,
        marker=marker,
        reason=reason,
        log_path=displayed,
        artifacts=artifacts,
    )


def _decode(raw: bytes | str) -> str:
    if isinstance(raw, str):
        return raw
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="backslashreplace")


def _scan_artifacts(text: str) -> list[str]:
    """从输出里扒出"回贴时要给路径"的产物（batch JSON / golden 目录）。"""
    found: list[str] = []
    for match in re.finditer(r"([A-Za-z]:)?[\\/][^\s\"']*batch_\d{8}_\d{6}\.json", text):
        raw = match.group(0)
        if raw not in found:
            found.append(raw)
    return found


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def host_snapshot() -> dict[str, Any]:
    """只读宿主快照：Python、git 提交、LabVIEW 进程（不通过 COM）。

    `labview_probe` 区分三种情况（D-028）：`ok`（探测可信，进程数有意义）、
    `denied`（被沙箱/权限拒绝）、`unavailable`（tasklist 不可用）——
    后两种不能把"问不出"当成"没开"，否则会误判 blocked/FAIL。
    """
    snapshot: dict[str, Any] = {
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "python_bits": 64 if sys.maxsize > 2**32 else 32,
        "python_exe": sys.executable,
        "cwd": str(ROOT),
    }
    snapshot["git_commit"] = _run_quiet(["git", "rev-parse", "--short", "HEAD"])
    snapshot["git_dirty"] = _run_quiet(["git", "status", "--porcelain"]) != ""

    rc, out, err = _run_capture(
        ["tasklist", "/FI", "IMAGENAME eq LabVIEW.exe", "/FO", "CSV", "/NH"]
    )
    probe, probe_detail, count = _classify_labview_probe(rc, out, err)
    snapshot["labview_probe"] = probe
    snapshot["labview_probe_detail"] = probe_detail
    snapshot["labview_processes"] = count
    snapshot["labview_exe"] = _run_quiet(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-Process LabVIEW -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Path)",
        ]
    )
    return snapshot


_ACCESS_DENIED_HINTS = ("access denied", "拒绝访问", "permission", "权限")
_NO_TASK_HINTS = ("no tasks", "没有运行的任务", "信息: 没有运行的任务")


def _classify_labview_probe(rc: int, out: str, err: str) -> tuple[str, str, int | None]:
    """把 tasklist 的输出归类成 (probe, detail, count)。"""
    combined = (out or "") + "\n" + (err or "")
    lowered = combined.lower()
    if any(hint in lowered for hint in _ACCESS_DENIED_HINTS):
        return "denied", "Access denied（当前令牌无法枚举进程）", None
    if rc != 0:
        return "unavailable", "tasklist rc=%s" % rc, None
    names = [line for line in (out or "").splitlines() if "LabVIEW.exe" in line]
    if names:
        return "ok", "tasklist 可见 %d 个 LabVIEW.exe" % len(names), len(names)
    if any(hint in lowered for hint in _NO_TASK_HINTS) or not (out or "").strip():
        return "ok", "tasklist 正常：没有 LabVIEW.exe", 0
    return "ok", "tasklist 正常：没有 LabVIEW.exe", 0


def _run_capture(argv: list[str], timeout_s: int = 30) -> tuple[int, str, str]:
    """跑一条命令并拿到 (rc, stdout, stderr)；异常记 rc=-1（不抛）。"""
    try:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True, timeout=timeout_s)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", "%s: %s" % (type(exc).__name__, exc)
    return proc.returncode, _decode(proc.stdout), _decode(proc.stderr)


def _run_quiet(argv: list[str]) -> str:
    try:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return _decode(proc.stdout).strip()


# --------------------------------------------------------------------------- #
# 汇总与回贴材料
# --------------------------------------------------------------------------- #
def overall_status(results: list[StepResult]) -> int:
    statuses = [item.status for item in results if item.status != STATUS_SKIP]
    if any(status in (STATUS_FAIL, STATUS_ERROR) for status in statuses):
        return EXIT_RED
    if statuses and all(status == STATUS_BLOCKED for status in statuses):
        return EXIT_BLOCKED
    if any(status == STATUS_BLOCKED for status in statuses):
        return EXIT_MIXED
    if statuses and all(status == STATUS_PASS for status in statuses):
        return EXIT_PASS
    return EXIT_INTERNAL


def render_passback(host: dict[str, Any], results: list[StepResult], rc: int) -> str:
    """生成需要回贴给 Lead 的文本（对应 runbook §3 的 6 项）。"""
    lines = [
        "# G2 回贴材料（自动生成）",
        "",
        "- 时间：%s" % host.get("timestamp", ""),
        "- 宿主：Python %s（%s 位）｜git `%s`%s"
        % (
            host.get("python", "?"),
            host.get("python_bits", "?"),
            host.get("git_commit") or "无",
            "（工作树有未提交改动）" if host.get("git_dirty") else "",
        ),
        "- LabVIEW 进程数：%s（探测：`%s`%s）"
        % (
            "?" if host.get("labview_processes") is None else host.get("labview_processes", "?"),
            host.get("labview_probe", "?"),
            "｜%s" % host["labview_probe_detail"] if host.get("labview_probe_detail") else "",
        ),
        "- 总体退出码：`%s`%s" % (rc, _rc_meaning(rc)),
        "",
        "| 步骤 | 状态 | rc | 契约标记 | 日志 |",
        "|---|---|---|---|---|",
    ]
    for item in results:
        lines.append(
            "| %s | `%s` | %s | %s | [%s](%s) |"
            % (
                item.title,
                item.status,
                "-" if item.rc is None else item.rc,
                _short(item.marker) or "-",
                item.log_path,
                item.log_path,
            )
        )
    artifacts: list[str] = []
    for item in results:
        artifacts.extend(item.artifacts)
    if artifacts:
        lines += ["", "**产物路径**：", ""]
        lines += ["- `%s`" % path for path in dict.fromkeys(artifacts)]
    blocked = [item.key for item in results if item.status == STATUS_BLOCKED]
    if blocked:
        lines += ["", "**未验证（blocked）**：%s —— 检查宿主顺序见 runbook §0/§4。" % ", ".join(blocked)]
    lines += ["", "## 失败明细", ""]
    detail_rows = [item for item in results if item.status in (STATUS_FAIL, STATUS_ERROR)]
    if not detail_rows:
        lines.append("（无）")
    for item in detail_rows:
        lines.append("- `%s`：%s" % (item.key, item.reason))
        if item.marker:
            lines.append("  - 标记行：`%s`" % item.marker)
        lines.append("  - 日志：`%s`" % item.log_path)
    lines += ["", "_本文件由 `tools/g2_gate.py` 生成，可直接整段粘给 Lead。_", ""]
    return "\n".join(lines)


def _rc_meaning(rc: int) -> str:
    return {
        EXIT_PASS: "全 PASS",
        EXIT_RED: "有红",
        EXIT_USAGE: "用法错误",
        EXIT_MIXED: "部分未验证（有 blocked，无红）",
        EXIT_BLOCKED: "全部未验证（宿主不在场）",
        EXIT_INTERNAL: "内部错误",
    }.get(rc, "")


def _short(text: str, limit: int = 90) -> str:
    text = text.replace("|", "\\|").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def parse_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="g2_gate.py",
        description="G2 真机门禁一键执行器（按 docs/G2_RUNBOOK_zh.md 顺序）",
    )
    parser.add_argument("--only", default="", help="只跑指定步骤，逗号分隔（setup,list,batch,golden,vibe,skeleton）")
    parser.add_argument("--skip", default="", help="跳过指定步骤，逗号分隔")
    parser.add_argument("--no-skeleton", action="store_true", help="不跑骨架连接器实验")
    parser.add_argument("--keep-going", action="store_true", help="红了也继续（默认红则停，避免 COM 假死）")
    parser.add_argument(
        "--force-lv-steps",
        action="store_true",
        help="即使没检测到 LabVIEW.exe 也照常执行依赖宿主的步骤（默认直接判 blocked，省掉 COM 等待）",
    )
    parser.add_argument("--json", action="store_true", help="额外把 summary JSON 打到 stdout")
    parser.add_argument("--out", default="", help="产物目录（默认 gen/verify/g2_<时间戳>）")
    parser.add_argument("--selftest", action="store_true", help="纯离线自检验证判定逻辑（不跑任何子进程）")
    parser.add_argument("--list-steps", action="store_true", help="只打印步骤清单")
    args = parser.parse_args(argv)

    steps = _steps(include_skeleton=not args.no_skeleton)
    only = set(parse_csv(args.only))
    skip = set(parse_csv(args.skip))
    if only:
        unknown = only - {step.key for step in steps}
        if unknown:
            parser.error("未知步骤：%s（可选：%s）" % (sorted(unknown), [s.key for s in steps]))
        steps = [step for step in steps if step.key in only]
    if skip:
        steps = [step for step in steps if step.key not in skip]
    if not steps:
        parser.error("没有可执行的步骤（检查 --only/--skip/--no-skeleton 组合）")

    if args.list_steps:
        for step in steps:
            print("%-9s %-46s timeout=%ss required=%s" % (step.key, step.title, step.timeout_s, step.required))
        return EXIT_PASS

    if args.selftest:
        return _selftest()

    out_dir = (
        Path(args.out).expanduser()
        if args.out
        else GEN_VERIFY / ("g2_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    )
    if not out_dir.is_absolute():
        out_dir = (ROOT / out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    host = host_snapshot()
    print("[g2] 产物目录：%s" % out_dir)
    print(
        "[g2] 宿主：Python %s（%s 位）｜LabVIEW 进程 %s（探测：%s）"
        % (
            host["python"],
            host["python_bits"],
            "?" if host["labview_processes"] is None else host["labview_processes"],
            host["labview_probe"],
        )
    )
    if host["labview_probe"] != "ok":
        print(
            "[g2][warn] 进程探测不可信（%s）—— 依赖宿主的第一步会被判 blocked；"
            "若确认 LabVIEW 已打开，加 --force-lv-steps" % host.get("labview_probe_detail")
        )
    elif not host["labview_processes"]:
        print("[g2][warn] 没检测到 LabVIEW.exe —— 依赖宿主的步骤都会 blocked（未验证）")

    results: list[StepResult] = []
    aborted = ""
    for step in steps:
        print("[g2] => %s：%s" % (step.key, step.title), flush=True)
        if labview_step_blocked(step, host, force=args.force_lv_steps):
            reason_marker = blocked_reason(step, host)
            print(
                "[g2][guard] %s：宿主在场性不可确认 —— 本步不执行，判 blocked（未验证，不是失败）"
                % step.key
            )
            result = StepResult(
                key=step.key,
                title=step.title,
                status=STATUS_BLOCKED,
                rc=EXIT_BLOCKED,
                duration_s=0.0,
                marker=reason_marker,
                reason=(
                    "宿主在场性不可确认：本步未执行（未验证，不是失败）；"
                    "先开 LabVIEW 2025（32 位）并勾 VI 服务器 ActiveX"
                ),
            )
        else:
            result = run_step(step, out_dir, args.keep_going)
        results.append(result)
        print(
            "[g2]    %-8s rc=%-4s %6.1fs %s"
            % (result.status, "-" if result.rc is None else result.rc, result.duration_s, result.marker)
        )
        hard_red = result.status in (STATUS_FAIL, STATUS_ERROR) and step.required
        if hard_red and not args.keep_going:
            aborted = "步骤 %s 判定为 %s，按纪律停止后续步骤（--keep-going 可覆盖）" % (
                step.key,
                result.status,
            )
            print("[g2][abort] " + aborted)
            break

    rc = overall_status(results)
    if aborted and rc == EXIT_PASS:
        rc = EXIT_RED
    summary = {
        "host": host,
        "steps": [item.to_dict() for item in results],
        "exit_code": rc,
        "exit_meaning": _rc_meaning(rc),
        "aborted": aborted,
        "skipped_steps": [step.key for step in steps if step.key not in {r.key for r in results}],
    }
    summary_path = out_dir / "summary.json"
    _write_text(summary_path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    passback_path = out_dir / "PASSBACK.md"
    _write_text(passback_path, render_passback(host, results, rc))

    print("[g2] 汇总：%s（exit=%s %s）" % (summary_path, rc, _rc_meaning(rc)))
    print("[g2] 回贴材料：%s" % passback_path)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    return rc


# --------------------------------------------------------------------------- #
# 离线自检（判定逻辑 regression）
# --------------------------------------------------------------------------- #
def _selftest() -> int:
    steps = {step.key: step for step in _steps(include_skeleton=True)}
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        checks.append((name, bool(cond), detail))

    status, marker, _ = judge(steps["setup"], "PASS x\nRESULT=PASS\n", 0)
    check("setup PASS", status == STATUS_PASS and marker == "RESULT=PASS", status)
    status, _, _ = judge(steps["setup"], "FAIL labview\nRESULT=FAIL\n", 0)
    check("setup FAIL", status == STATUS_FAIL, status)
    status, _, _ = judge(steps["setup"], "BLOCKED_LV=LabVIEW 不在场\n", 78)
    check("blocked rc=78", status == STATUS_BLOCKED, status)

    status, marker, _ = judge(steps["batch"], "GEN=ok RUN=ok\nBATCH_RESULT=27/27\n", 0)
    check("batch 27/27 PASS", status == STATUS_PASS and marker == "BATCH_RESULT=27/27", status)
    status, _, _ = judge(steps["batch"], "BATCH_RESULT=25/27\n", 0)
    check("batch 25/27 FAIL", status == STATUS_FAIL, status)
    status, _, _ = judge(steps["batch"], "BATCH_RESULT=27/27\n", 78)
    check("batch 27/27 但 rc=78 → blocked", status == STATUS_BLOCKED, status)

    status, _, _ = judge(steps["golden"], "GOLDEN_RESULT=28/28 PASS（跳过无快照 0）\n", 0)
    check("golden 28/28 PASS", status == STATUS_PASS, status)
    status, _, _ = judge(steps["golden"], "GOLDEN_RESULT=26/28 PASS（跳过无快照 0）\n", 0)
    check("golden 26/28 FAIL", status == STATUS_FAIL, status)

    status, _, _ = judge(steps["vibe"], "VIBE_VERDICT=PASS ROUTE=expr VI=D:/x.vi\n", 0)
    check("vibe PASS", status == STATUS_PASS, status)
    status, _, _ = judge(steps["vibe"], "VIBE_VERDICT=FAIL ROUTE=none\n", 0)
    check("vibe FAIL", status == STATUS_FAIL, status)

    list_ok = "\n".join("case_%02d 描述 1+2" % i for i in range(EXPECTED_BATCH_CASES)) + "\n"
    status, _, _ = judge(steps["list"], list_ok, 0)
    check("list %d 行 PASS" % EXPECTED_BATCH_CASES, status == STATUS_PASS, status)
    status, _, _ = judge(steps["list"], "\n".join("case_%02d 描述" % i for i in range(EXPECTED_BATCH_CASES - 1)) + "\n", 0)
    check("list %d 行 FAIL" % (EXPECTED_BATCH_CASES - 1), status == STATUS_FAIL, status)

    status, _, _ = judge(steps["skeleton"], "E2 ok\nEXP_SKELETON_CONNECTOR=PASS E1,E2,E3\n", 0)
    check("skeleton PASS", status == STATUS_PASS, status)
    status, _, _ = judge(steps["skeleton"], "EXP_SKELETON_CONNECTOR=BLOCKED_LV E2,E3\n", 0)
    check("skeleton blocked", status == STATUS_BLOCKED, status)

    fake_pass = [StepResult(key="a", title="a", status=STATUS_PASS)]
    fake_blocked = [StepResult(key="a", title="a", status=STATUS_BLOCKED)]
    fake_red = [StepResult(key="a", title="a", status=STATUS_FAIL)]
    check("overall 全 pass → 0", overall_status(fake_pass) == EXIT_PASS)
    check("overall 全 blocked → 78", overall_status(fake_blocked) == EXIT_BLOCKED)
    check("overall 有红 → 1", overall_status(fake_red) == EXIT_RED)
    check(
        "overall 混合 → 3",
        overall_status(fake_pass + fake_blocked) == EXIT_MIXED,
    )

    text = render_passback(
        {"timestamp": "t", "python": "3.12", "python_bits": 64, "git_commit": "abc", "labview_processes": 1},
        fake_pass,
        EXIT_PASS,
    )
    check("passback 含表头", "| 步骤 | 状态 | rc | 契约标记 | 日志 |" in text)
    check("passback 含失败明细", "## 失败明细" in text)
    check("count_case_lines", _count_case_lines(list_ok) == EXPECTED_BATCH_CASES, str(_count_case_lines(list_ok)))

    # LabVIEW 不在场时，依赖宿主的步骤要被"闸"成 blocked（而不是跑出 FAIL）
    host_off = {"labview_processes": 0, "labview_probe": "ok"}
    host_on = {"labview_processes": 1, "labview_probe": "ok"}
    host_denied = {"labview_processes": None, "labview_probe": "denied", "labview_probe_detail": "Access denied"}
    check("宿主不在场时 setup 被闸", labview_step_blocked(steps["setup"], host_off))
    check("宿主在场时 setup 照跑", not labview_step_blocked(steps["setup"], host_on))
    check("离线步骤不受闸（list）", not labview_step_blocked(steps["list"], host_off))
    check("--force-lv-steps 覆盖闸", not labview_step_blocked(steps["setup"], host_off, force=True))
    # 探测被拒时必须判 blocked（不能把"问不出"当成"在场"或"不在场"）
    check("探测被拒 → 闸住（不误判红）", labview_step_blocked(steps["setup"], host_denied))
    check("探测被拒 + force → 放开", not labview_step_blocked(steps["setup"], host_denied, force=True))
    check("不在场标记含 BLOCKED_LV", blocked_reason(steps["setup"], host_off).startswith("BLOCKED_LV="))
    check("探测被拒标记含 BLOCKED_UNKNOWN", blocked_reason(steps["setup"], host_denied).startswith("BLOCKED_UNKNOWN="))
    check("探测被拒标记带建议", "--force-lv-steps" in blocked_reason(steps["setup"], host_denied))

    # tasklist 输出归类（D-028）：三种探测结果必须分得开
    check("probe ok（有进程）", _classify_labview_probe(0, '"LabVIEW.exe","1234","Console","1","1,000 K"\n', "")[0] == "ok")
    check("probe ok（无进程）", _classify_labview_probe(0, "信息: 没有运行的任务匹配指定标准。\n", "")[2] == 0)
    check("probe denied", _classify_labview_probe(1, "", "ERROR: Access denied.")[0] == "denied")
    check("probe unavailable", _classify_labview_probe(5, "", "boom")[0] == "unavailable")

    passed = sum(1 for _, ok, _ in checks if ok)
    for name, ok, detail in checks:
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" <- " + detail) if not ok and detail else ""))
    total = len(checks)
    print("G2_GATE_SELFTEST=%s %d/%d" % ("PASS" if passed == total else "FAIL", passed, total))
    return EXIT_PASS if passed == total else EXIT_RED


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("[g2] 用户中断")
        sys.exit(EXIT_USAGE)
