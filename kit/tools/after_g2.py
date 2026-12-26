"""G2 之后的"一条命令收尾"（把 5 步人工操作压成 1 步）。

用户跑完 `g2.bat` 之后，原本要依次做：
  1) 看 `gen/verify/g2_<ts>/PASSBACK.md` 贴回 6 行；
  2) `python tools\\s1_record.py --latest` 把 S1 写进 BASELINES；
  3) `python tools\\acceptance.py` 让 A2/A3 从 BLOCKED 变 PASS；
  4) `python tools\\offline_gate.py` 复跑全量门禁；
  5) 汇报。
本工具把 2)–4) 串起来，并在**任何一步不满足契约时立即停**（不假绿）：
  * 判绿（PASS）：2) → 3) → 4) → 再用 `--g2-dir` 复用本次证据跑 `northstar_demo`，
    直接给出 North Star 结论（`PASS` 或 `PASS_REGRESSION`）；
  * 判红（FAIL/BLOCKED）：**不写任何文件**，自动跑 `g2_triage` 把红步骤翻成诊断 + 下一步命令
    （`--no-triage` 可关）。

设计纪律（与 g2_gate / s1_record / acceptance 一致）：
  * 只认标记与数值：`BATCH_RESULT=n/n`、`VIBE_VERDICT=PASS`、`exit_code==0`；
  * `blocked` 不折算 `pass`；缺失证据 → BLOCKED，不当成失败也不当成通过；
  * `--dry-run` 不落盘（s1_record/acceptance/gate 都只在 dry 模式里校验或跳过）。

用法：
    python -X utf8 tools\\after_g2.py                  # 自动取最新 g2 证据 → 串起 2)3)4)+演示
    python -X utf8 tools\\after_g2.py --dry-run        # 只校验与打印计划，不写任何文件
    python -X utf8 tools\\after_g2.py --g2-dir gen\\verify\\g2_20261024_101500 --no-gate
    python -X utf8 tools\\after_g2.py --json

退出码：0 = 收尾成功；1 = 证据红（FAIL）；3 = 无证据/被阻塞；2 = 用法错误。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
PY = sys.executable
GEN_VERIFY = ROOT / "gen" / "verify"
TRIAGE_TOOL = TOOLS / "g2_triage.py"
DEMO_TOOL = TOOLS / "northstar_demo.py"
DEFAULT_PLAN = GEN_VERIFY / "acceptance_plan.json"
NORTHSTAR_REQ = "读 10 次电压求平均并保存成 CSV"

EXIT_OK = 0
EXIT_RED = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3

# g2_gate 自己的退出码（见 tools/g2_gate.py 的 EXIT_* 常量）：0 全 PASS / 1 有红 /
# 3 部分未验证（有 blocked、无红）/ 78 全部未验证（宿主不在场）。
_G2_EXIT_PASS = 0
_G2_EXIT_RED = 1
_G2_EXIT_MIXED = 3
_G2_EXIT_BLOCKED = 78

PASS, FAIL, BLOCKED = "PASS", "FAIL", "BLOCKED"

_G2_PASS = "pass"
_G2_BLOCKED = "blocked"
_BATCH_RE = re.compile(r"BATCH_RESULT=(\d+)/(\d+)")
_VIBE_RE = re.compile(r"VIBE_VERDICT=(PASS|FAIL)")


class UsageError(Exception):
    """命令行用法错误。"""


# --------------------------------------------------------------------------- 证据
def latest_gate_dir(explicit: str | None) -> Path | None:
    """最新 `gen/verify/g2_<ts>`（或 `--g2-dir` 指定的目录/summary.json/父目录）。"""
    if explicit:
        path = Path(explicit)
        if path.is_file():
            path = path.parent
        if not path.is_dir():
            return None
        if (path / "summary.json").is_file():
            return path
        nested = [p for p in path.glob("g2_*") if (p / "summary.json").is_file()]
        if nested:
            return max(nested, key=lambda p: (p / "summary.json").stat().st_mtime)
        return None
    if not GEN_VERIFY.is_dir():
        return None
    dirs = [p for p in GEN_VERIFY.glob("g2_*") if (p / "summary.json").is_file()]
    if not dirs:
        return None
    return max(dirs, key=lambda p: (p / "summary.json").stat().st_mtime)


def classify(gate_dir: Path) -> dict:
    """纯函数：读 summary.json 判 PASS / FAIL / BLOCKED，并给出人话理由。

    `gate_dir` 接受 `Path` 或字符串路径（CLI/其他工具传字符串很常见，避免 `str / "summary.json"` 炸）。
    """
    gate_dir = Path(gate_dir)
    summary_path = gate_dir / "summary.json"
    if not summary_path.is_file():
        return {
            "verdict": BLOCKED,
            "reasons": [f"缺 summary.json：{summary_path}"],
            "steps": {},
            "exit_code": None,
        }
    try:
        doc = json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {
            "verdict": BLOCKED,
            "reasons": [f"summary.json 不是合法 JSON：{exc}"],
            "steps": {},
            "exit_code": None,
        }
    steps = {
        str(s.get("key")): s for s in (doc.get("steps") or []) if isinstance(s, dict) and s.get("key")
    }
    exit_code = doc.get("exit_code")
    reasons: list[str] = []
    verdict = PASS

    required = ["setup", "list", "batch", "golden", "vibe"]
    for key in required:
        step = steps.get(key)
        if step is None:
            reasons.append(f"缺步骤：{key}")
            verdict = BLOCKED
            continue
        status = step.get("status")
        if status == _G2_BLOCKED:
            reasons.append(f"{key}=blocked（{step.get('reason') or step.get('marker') or '—'}）")
            verdict = BLOCKED if verdict == PASS else verdict
        elif status != _G2_PASS:
            reasons.append(f"{key}={status}（{step.get('marker') or '—'}）")
            verdict = FAIL

    batch = steps.get("batch") or {}
    match = _BATCH_RE.search(str(batch.get("marker") or ""))
    if batch.get("status") == _G2_PASS and match:
        passed, total = int(match.group(1)), int(match.group(2))
        if total == 0 or passed != total:
            reasons.append(f"batch 未全绿：{passed}/{total}")
            verdict = FAIL
    vibe = steps.get("vibe") or {}
    vibe_match = _VIBE_RE.search(str(vibe.get("marker") or ""))
    if vibe.get("status") == _G2_PASS and (not vibe_match or vibe_match.group(1) != "PASS"):
        reasons.append("vibe 标记不是 VIBE_VERDICT=PASS")
        verdict = FAIL
    if exit_code not in (_G2_EXIT_PASS, None):
        if exit_code == _G2_EXIT_BLOCKED:
            # 宿主不在场：整场 blocked，**不许**折算成 FAIL 或 PASS（D-001 语义）。
            if verdict == PASS:
                verdict = BLOCKED
            reasons.append(f"g2 exit_code={exit_code}（全部未验证：宿主不在场）")
        elif exit_code == _G2_EXIT_MIXED:
            # 有 blocked 但无红：仍是"未验证"，不是失败。
            if verdict == PASS:
                verdict = BLOCKED
            reasons.append(f"g2 exit_code={exit_code}（部分步骤未验证，无红）")
        else:
            # D-024 修订（wave-66）：exit_code 非 0 但五个必需步骤都 pass 时，
            # 红点来自可选实验步骤（skeleton），不算 North Star 失败——记 reason 但保持 PASS。
            if verdict == PASS:
                reasons.append(
                    f"g2 exit_code={exit_code}（非 0，来自可选实验步骤；必需步骤全 pass）"
                )
            else:
                reasons.append(f"g2 exit_code={exit_code}（非 0）")
                verdict = FAIL

    skeleton = steps.get("skeleton") or {}
    if skeleton and skeleton.get("status") == _G2_BLOCKED:
        reasons.append("skeleton 步骤 blocked（E1 连接器迁移未验证，不阻塞 North Star 但记一笔）")
    elif skeleton and skeleton.get("status") in ("fail", "error"):
        reasons.append(
            f"skeleton 步骤 {skeleton.get('status')}（实验项，不阻塞 North Star；"
            "E3 需真机复验连接器补齐是否够）"
        )

    return {"verdict": verdict, "reasons": reasons, "steps": steps, "exit_code": exit_code}


# --------------------------------------------------------------------------- 子进程
def run_step(name: str, argv: list[str], *, dry_run: bool) -> dict:
    printable = " ".join(_quote(a) for a in argv)
    if dry_run and name != "s1_record":
        return {"name": name, "rc": None, "skipped": True, "cmd": printable, "tail": "dry-run 跳过"}
    proc = subprocess.run(
        argv,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
    )
    tail = _tail(proc.stdout + "\n" + proc.stderr)
    return {
        "name": name,
        "rc": proc.returncode,
        "skipped": False,
        "cmd": printable,
        "tail": tail,
    }


def _quote(arg: str) -> str:
    return f'"{arg}"' if " " in arg else arg


def _tail(text: str, limit: int = 1200) -> str:
    body = (text or "").strip()
    return body if len(body) <= limit else "…" + body[-limit:]


def _marker_line(tail: str, prefix: str) -> str:
    for line in reversed((tail or "").splitlines()):
        if line.strip().startswith(prefix):
            return line.strip()
    return ""


def run_triage(gate_dir: Path, *, dry_run: bool) -> dict:
    """判红时自动分诊：跑 `tools/g2_triage.py`，把红步骤翻成诊断 + 下一步命令。"""
    if dry_run:
        return {"ran": False, "rc": None, "marker": "", "tail": "dry-run 跳过分诊", "doc": None}
    step = run_step("g2_triage", [PY, "-X", "utf8", str(TRIAGE_TOOL), "--dir", str(gate_dir)], dry_run=False)
    doc = gate_dir / "TRIAGE.md"
    return {
        "ran": True,
        "rc": step["rc"],
        "marker": _marker_line(step["tail"], "TRIAGE="),
        "tail": step["tail"],
        "doc": _rel(doc) if doc.is_file() else None,
    }


def run_demo(gate_dir: Path, *, dry_run: bool) -> dict:
    """判绿后自动跑 North Star 演示（复用本次门禁证据，不重复跑 27 例）。"""
    if dry_run:
        return {"ran": False, "rc": None, "verdict": "", "marker": "", "tail": "dry-run 跳过演示"}
    argv = [PY, "-X", "utf8", str(DEMO_TOOL), "--g2-dir", str(gate_dir), "--no-write", "--json"]
    if DEFAULT_PLAN.is_file():
        argv += ["--plan-in", str(DEFAULT_PLAN)]
    else:
        argv += ["--req", NORTHSTAR_REQ]
    step = run_step("northstar_demo", argv, dry_run=False)
    marker = _marker_line(step["tail"], "DEMO=")
    match = re.search(r"DEMO=([A-Z_]+)", marker)
    return {
        "ran": True,
        "rc": step["rc"],
        "verdict": match.group(1) if match else "",
        "marker": marker,
        "tail": step["tail"],
    }


# --------------------------------------------------------------------------- 主流程
def run(gate_dir: Path | None, *, dry_run: bool, no_gate: bool, no_triage: bool = False, no_demo: bool = False) -> int:
    if gate_dir is None:
        print(
            "AFTER_G2=BLOCKED 原因：找不到 G2 证据（gen/verify/g2_<ts>/summary.json）"
            "；先跑 `g2.bat`（见 docs\\G2_RUNBOOK_zh.md）",
            file=sys.stderr,
        )
        return EXIT_BLOCKED

    info = classify(gate_dir)
    verdict = info["verdict"]
    print(f"[after_g2] 证据目录：{gate_dir}")
    print(f"[after_g2] 判定：{verdict}")
    for reason in info["reasons"]:
        print(f"[after_g2]   - {reason}")
    plan = [
        ("s1_record", [PY, "-X", "utf8", str(TOOLS / "s1_record.py"), "--gate-dir", str(gate_dir)]),
        (
            "acceptance",
            [PY, "-X", "utf8", str(TOOLS / "acceptance.py"), "--g2-dir", str(gate_dir)],
        ),
        ("offline_gate", [PY, "-X", "utf8", str(TOOLS / "offline_gate.py")]),
    ]
    print("[after_g2] 计划：" + " → ".join(name for name, _ in plan)
          + " → northstar_demo（判绿）/ g2_triage（判红）")

    if verdict != PASS:
        triage = {"ran": False, "marker": "", "doc": None, "tail": ""}
        if not no_triage:
            triage = run_triage(gate_dir, dry_run=dry_run)
            if triage["ran"]:
                if triage["marker"]:
                    print(f"[after_g2] 自动分诊：{triage['marker']}")
                if triage["doc"]:
                    print(f"[after_g2] 分诊报告：{triage['doc']}")
                elif triage["rc"] not in (0, None):
                    print(f"[after_g2] 自动分诊未成功（rc={triage['rc']}）", file=sys.stderr)
        print(
            "[after_g2] 下一步：按分诊报告里的命令修；修完重跑 `g2.bat`",
            file=sys.stderr,
        )
        extra = f" triage={triage['doc']}" if triage.get("doc") else ""
        print(
            "AFTER_G2=%s %s%s" % (verdict, "（未写 S1 / 未改验收状态 / 未跑门禁）", extra),
            file=sys.stderr,
        )
        return EXIT_RED if verdict == FAIL else EXIT_BLOCKED

    results: list[dict] = []
    s1_argv = list(plan[0][1])
    if dry_run:
        s1_argv.append("--dry-run")
    results.append(run_step("s1_record", s1_argv, dry_run=dry_run))
    s1 = results[-1]
    if s1["rc"] not in (0, None):
        print(f"[after_g2] s1_record 失败（rc={s1['rc']}）：\n{s1['tail']}", file=sys.stderr)
        print("AFTER_G2=FAIL 原因：S1 契约校验未通过（BASELINES 未写）", file=sys.stderr)
        return EXIT_RED
    if dry_run:
        print(f"[after_g2] s1_record（dry-run）输出：\n{s1['tail']}")
    else:
        print("[after_g2] S1 已写入 docs/BASELINES.md")

    results.append(run_step("acceptance", plan[1][1], dry_run=dry_run))
    acc = results[-1]
    if not dry_run and acc["rc"] not in (0, None):
        print(f"[after_g2] acceptance 红（rc={acc['rc']}）：\n{acc['tail']}", file=sys.stderr)
        print("AFTER_G2=FAIL 原因：验收状态机 FAIL（见上）", file=sys.stderr)
        return EXIT_RED
    if not dry_run and "ACCEPTANCE=" in acc["tail"]:
        print("[after_g2] " + [ln for ln in acc["tail"].splitlines() if ln.startswith("ACCEPTANCE=")][-1])

    if no_gate:
        print("[after_g2] 跳过全量离线门禁（--no-gate）")
    else:
        results.append(run_step("offline_gate", plan[2][1], dry_run=dry_run))
        gate = results[-1]
        if not dry_run and gate["rc"] not in (0, None):
            print(f"[after_g2] 离线门禁红（rc={gate['rc']}）：\n{gate['tail']}", file=sys.stderr)
            print("AFTER_G2=FAIL 原因：离线门禁未通过", file=sys.stderr)
            return EXIT_RED
        if not dry_run:
            marker = [ln for ln in gate["tail"].splitlines() if ln.startswith("OFFLINE_GATE=")]
            print("[after_g2] " + (marker[-1] if marker else "离线门禁已跑（未见标记）"))

    demo = {"ran": False, "verdict": "", "marker": "", "tail": ""}
    if not no_demo:
        demo = run_demo(gate_dir, dry_run=dry_run)
        if demo["ran"] and demo["marker"]:
            print(f"[after_g2] North Star 演示：{demo['marker']}")

    suffix = f" demo={demo['verdict']}" if demo["verdict"] else ""
    print(
        "AFTER_G2=PASS dry_run=%s gate_dir=%s%s"
        % ("true" if dry_run else "false", _rel(gate_dir), suffix),
    )
    return EXIT_OK


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT)).replace("\\", "/")
    except (ValueError, OSError):
        return str(path)


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="G2 之后的收尾（S1 + 验收状态 + 门禁）")
    parser.add_argument("--g2-dir", default=None, help="g2_<ts> 目录或 summary.json（默认最新）")
    parser.add_argument("--dry-run", action="store_true", help="只校验与打印计划，不写文件、不跑门禁")
    parser.add_argument("--no-gate", action="store_true", help="跳过全量离线门禁（本地快跑时用）")
    parser.add_argument("--no-triage", action="store_true", help="判定非 PASS 时不自动跑 g2_triage")
    parser.add_argument("--no-demo", action="store_true", help="判定 PASS 时不自动跑 northstar_demo")
    parser.add_argument("--json", action="store_true", help="把判定结果打到 stdout 末尾")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        gate_dir = latest_gate_dir(args.g2_dir)
        if args.g2_dir and gate_dir is None:
            explicit = Path(args.g2_dir)
            if not explicit.exists():
                raise UsageError(f"--g2-dir 指向的目录不存在：{args.g2_dir}")
            # 目录存在但没有 summary.json：算"无证据"，不是用法错误
            print(
                f"AFTER_G2=BLOCKED 原因：{_rel(explicit)} 下没有 g2_*/summary.json"
                "（先跑 `g2.bat`，见 docs\\G2_RUNBOOK_zh.md）",
                file=sys.stderr,
            )
            return EXIT_BLOCKED
        rc = run(
            gate_dir,
            dry_run=args.dry_run,
            no_gate=args.no_gate,
            no_triage=args.no_triage,
            no_demo=args.no_demo,
        )
        if args.json:
            payload = {
                "schema": "after_g2/1",
                "gate_dir": _rel(gate_dir) if gate_dir else None,
                "verdict": classify(gate_dir)["verdict"] if gate_dir else BLOCKED,
                "rc": rc,
            }
            print(json.dumps(payload, ensure_ascii=False))
        return rc
    except UsageError as exc:
        print(f"ERROR: {exc}（rc={EXIT_USAGE}）", file=sys.stderr)
        return EXIT_USAGE
    except subprocess.TimeoutExpired as exc:
        print(f"ERROR: 子命令超时：{exc}（rc={EXIT_RED}）", file=sys.stderr)
        return EXIT_RED


if __name__ == "__main__":
    sys.exit(main())
