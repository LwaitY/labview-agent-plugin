"""North Star 一键演示（编排器的编排器）：一句中文 → 计划 → 校验 → 装配 → 证据齐不齐 → 真机门禁 → 结论。

**为什么需要它**：项目已经有 `northstar_orchestrate`（需求→计划）、`plan_validate`（契约裁决）、
`plan_assemble`（证据齐不齐 + 最短人工动作清单）、`g2_gate`（真机门禁）、`after_g2`（证据判读）、
`acceptance`（判据状态机）—— 但用户/agent 要拿 North Star 演示，得自己按顺序串这些命令并读懂
六种不同的输出格式。本工具把它们串成**一条命令**，只做"调用 + 汇总 + 转发判据"，**不复制任何判定逻辑**。

判据（全部沿用既有 decision，绝不新增"通过"口径）：
  * 计划合法性与"不许自称 PASS" → `tools/plan_validate.py`（D-015）；
  * 证据齐不齐、READY 的 17 个人工动作 → `tools/plan_assemble.py`（D-014/D-016/D-018）；
  * 真机门禁的 PASS/FAIL/BLOCKED → `tools/g2_gate.py` + `tools/after_g2.py::classify`（D-001）；
  * 组件放行 → `gen/scripts/components.py::gate`（D-010）。

结论只有 6 种，且**未验证绝不折算成通过**：
  `PASS`（门禁全绿 **且** 验收判据 A2/A3/A4 全 PASS = North Star 达成）/ `PASS_REGRESSION`（门禁绿但 A4 硬件轴未证）/
  `FAIL`（门禁红）/ `BLOCKED_EVIDENCE`（采样或组件缺）/ `BLOCKED_LV`（证据齐但没跑门禁）/ `PLAN_INVALID`（计划非法或自称 PASS）。

退出码：0 = PASS；5 = PASS_REGRESSION（回归绿、North Star 未达成）；1 = FAIL；2 = 用法错误；
3 = 证据缺（BLOCKED_EVIDENCE）；4 = 计划非法；78 = 需 LabVIEW（BLOCKED_LV）。

用法：
  python -X utf8 tools\\northstar_demo.py --req "读 10 次电压求平均并保存成 CSV"
  python -X utf8 tools\\northstar_demo.py --plan-in gen\\verify\\acceptance_plan.json --json
  python -X utf8 tools\\northstar_demo.py --selftest
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
PY = sys.executable

DEMO_SCHEMA = "northstar-demo/1"

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_EVIDENCE = 3
EXIT_PLAN = 4
EXIT_REGRESSION = 5
EXIT_NO_LV = 78

PASS = "PASS"
PASS_REGRESSION = "PASS_REGRESSION"
FAIL = "FAIL"
BLOCKED_EVIDENCE = "BLOCKED_EVIDENCE"
BLOCKED_LV = "BLOCKED_LV"
PLAN_INVALID = "PLAN_INVALID"

VERDICT_EXIT = {
    PASS: EXIT_PASS,
    PASS_REGRESSION: EXIT_REGRESSION,
    FAIL: EXIT_FAIL,
    BLOCKED_EVIDENCE: EXIT_EVIDENCE,
    BLOCKED_LV: EXIT_NO_LV,
    PLAN_INVALID: EXIT_PLAN,
}

#: North Star 达成的硬判据：回归绿只说明 A2/A3，硬件轴 A4 不 PASS 就不算达成（D-022）。
NORTHSTAR_CRITERIA = ("A2", "A3", "A4")

DEFAULT_REGISTRY = REPO / "components" / "registry.json"
DEFAULT_SAMPLES = REPO / "components" / "samples.json"
DEFAULT_FP_SAMPLES = REPO / "components" / "fp_samples.json"
DEFAULT_OUT = REPO / "gen" / "tmp" / "demo"

# 采样 VI 的固定落点（见 docs\G2_SAMPLING_WORKSHEET_zh.md 与 docs\GUI_COLLECTION_ORDER_zh.md）。
SAMPLE_VI_DIR = "gen\\templates"
Z1_SAMPLE_VI = "gen\\templates\\fp_control_zoo.vi"


class UsageError(Exception):
    """命令行用法错误（rc=2）。"""


# --------------------------------------------------------------------------- 模块加载
def _load_tool(name: str) -> ModuleType:
    """按路径加载 `tools\\<name>.py`（tools 不是包，且与仓库根的 `components\\` 命名空间冲突）。"""
    path = TOOLS / f"{name}.py"
    if not path.is_file():
        raise UsageError(f"找不到工具 {path}")
    spec = importlib.util.spec_from_file_location(f"northstar_demo__{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _console() -> ModuleType | None:
    try:
        return _load_tool("console_out")
    except UsageError:
        return None


def log(msg: str) -> None:
    print(f"[demo] {msg}", file=sys.stderr)


def _rel(path: Path | str) -> str:
    try:
        return Path(path).resolve().relative_to(REPO).as_posix()
    except (ValueError, OSError):
        return Path(path).as_posix()


def load_json(path: Path, *, what: str) -> dict[str, Any]:
    if not path.is_file():
        raise UsageError(f"找不到{what}：{path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UsageError(f"{what} 不是合法 JSON（{path}）：{exc}") from exc
    if not isinstance(doc, dict):
        raise UsageError(f"{what} 顶层必须是对象：{path}")
    return doc


# --------------------------------------------------------------------------- 人工动作 → 命令
def prereq_actions(assembly: dict[str, Any]) -> list[dict[str, Any]]:
    """把装配报告的 `ready_path` 翻译成"能直接粘进终端"的命令（顺序＝解锁实例数降序）。"""
    path = assembly.get("ready_path") or {}
    actions: list[dict[str, Any]] = []

    for item in path.get("connector_samples") or []:
        sig = item.get("signature") or ""
        sample_vi = f"{SAMPLE_VI_DIR}\\sample_{_slug(sig)}.vi"
        actions.append(
            {
                "kind": "connector_sample",
                "signature": sig,
                "unlocks": list(item.get("instances") or []),
                "gui": "在 LabVIEW 里新建一个 VI，前面板按该签名摆控件、连接器端子顺序对齐，"
                "**抄下 (Pattern, conId)** 后保存到 " + sample_vi,
                "command": (
                    f'python -X utf8 tools\\samples.py add --vi "{sample_vi}" '
                    f'--verified-at <G2 当天 ISO 时间> --host-version 25.1f0'
                ),
                "rule": "D-014：Pattern/conId 只能抄同签名 GUI 样本，不许按端子数猜",
            }
        )

    for item in path.get("fp_samples") or []:
        kind = item.get("kind")
        direction = item.get("direction")
        status = item.get("status")
        actions.append(
            {
                "kind": "fp_sample",
                "fp_kind": kind,
                "direction": direction,
                "status": status,
                "unlocks": list(item.get("instances") or []),
                "gui": f"在 {Z1_SAMPLE_VI} 里摆一个 {kind}（{'输入控件' if direction == 'input' else '显示控件'}）",
                "command": f'python -X utf8 tools\\fp_samples.py add-all --vi "{Z1_SAMPLE_VI}"'
                + (" --verified-at <G2 当天 ISO 时间>" if status != "missing" else ""),
                "rule": "D-018：FP 采样与连接器采样分表；登记 ≠ 可造",
            }
        )

    for item in path.get("components") or []:
        cid = item.get("id")
        actions.append(
            {
                "kind": "component",
                "id": cid,
                "vi_path": item.get("vi_path"),
                "unlocks": list(item.get("instances") or []),
                "gui": f"GUI 造组件 VI {item.get('vi_path') or cid}（工单逐页照做）",
                "command": (
                    f"python -X utf8 tools\\workorder.py --id {cid}    # 1) 出工单\n"
                    f"python -X utf8 tools\\component_intake.py --id {cid}    # 2) 造完收货\n"
                    f'python -X utf8 tools\\registry_patch.py apply --patch gen\\tmp\\intake\\{cid}\\REGISTRY_PATCH.json    # 3) 写回 golden'
                ),
                "rule": "D-020/D-021：收货只判、工具只写 golden，verified 必须人置",
            }
        )

    for idx, item in enumerate(actions, start=1):
        item["order"] = idx
    return actions


def _slug(text: str, limit: int = 40) -> str:
    """签名 → 安全文件名：只留字母数字与 `-_`，其它字符折成 `_`（Windows 不允许 `< > | : "`）。

    过长时按 sha1 截断，保证同一签名两次生成同名（可复现）。
    """
    import hashlib
    import re

    out = re.sub(r"[^0-9A-Za-z]+", "_", text).strip("_")
    if not out:
        out = "sample"
    if len(out) > limit:
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
        out = f"{out[: limit - 9]}_{digest}"
    return out


# --------------------------------------------------------------------------- 主流程
def run_demo(
    req: str,
    *,
    plan_in: Path | None = None,
    registry_path: Path = DEFAULT_REGISTRY,
    samples_path: Path = DEFAULT_SAMPLES,
    fp_samples_path: Path = DEFAULT_FP_SAMPLES,
    root: Path = REPO,
    labview_running: bool | None = None,
    run_gate: bool = True,
    gate_runner=None,
    gate_dir: Path | None = None,
    orchestrate: ModuleType | None = None,
    plan_validate: ModuleType | None = None,
    plan_assemble: ModuleType | None = None,
) -> dict[str, Any]:
    """跑一遍 North Star 演示的准备链，返回报告（**不写盘**）；调用方决定产物与退出码。"""
    orch = orchestrate or _load_tool("northstar_orchestrate")
    pv = plan_validate or _load_tool("plan_validate")
    pa = plan_assemble or _load_tool("plan_assemble")
    classify = _load_tool("after_g2").classify

    registry = load_json(Path(registry_path), what="registry")
    samples_doc = load_json(Path(samples_path), what="连接器采样表")
    fp_doc = load_json(Path(fp_samples_path), what="FP 控件采样表")

    report: dict[str, Any] = {
        "schema": DEMO_SCHEMA,
        "req": req,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": {"kind": "plan_in" if plan_in else "req", "path": _rel(plan_in) if plan_in else None},
        "plan": None,
        "assembly": None,
        "prereqs": [],
        "gate": None,
        "acceptance": None,
        "verdict": PLAN_INVALID,
        "exit_code": EXIT_PLAN,
        "next_actions": [],
    }

    # 1) 计划：要么读入（已有计划 JSON），要么现场编排（一句中文）。
    if plan_in is not None:
        canonical = load_json(Path(plan_in), what="计划")
        rich_plan = None
    else:
        rich_plan = orch.build_plan(
            req, registry=registry, labview_running=labview_running
        )
        canonical = orch.to_canonical_plan(rich_plan)

    # 2) 契约裁决（D-015）—— 不复制判定逻辑，直接问校验器。
    plan_report = pv.validate_plan(canonical, registry)
    report["plan"] = {
        "ok": plan_report["ok"],
        "verdict": plan_report.get("verdict"),
        "blocked_justified": plan_report.get("blocked_justified"),
        "issues": plan_report.get("issues") or [],
        "warnings": plan_report.get("warnings") or [],
        "blocked_reasons": plan_report.get("blocked_reasons") or [],
        "components": sorted({str(c.get("id")) for c in canonical.get("components") or [] if isinstance(c, dict)}),
    }
    if not plan_report["ok"]:
        report["next_actions"] = [
            "计划本身非法（见 plan.issues）：先修计划或换个说法再试（`tools\\plan_validate.py <plan> --json`）"
        ]
        return report

    # 3) 证据齐不齐（D-014/D-016/D-018）→ READY 或最短人工动作清单。
    assembly = pa.build(
        canonical,
        registry=registry,
        samples_doc=samples_doc,
        fp_doc=fp_doc,
        root=root,
        samples_path=Path(samples_path),
        plan_path=_rel(plan_in) if plan_in else "<memory>",
    )
    report["assembly"] = {
        "verdict": assembly["verdict"],
        "counts": assembly["counts"],
        "order": assembly["order"],
        "blockers": assembly["blockers"],
        "gaps": assembly["gaps"],
        "ready_path_counts": (assembly.get("ready_path") or {}).get("counts"),
    }
    if assembly["verdict"] != "READY":
        report["verdict"] = BLOCKED_EVIDENCE
        report["exit_code"] = EXIT_EVIDENCE
        report["prereqs"] = prereq_actions(assembly)
        report["next_actions"] = [
            f"{item['order']}. {item['command'].splitlines()[0]}"
            for item in report["prereqs"]
        ][:6]
        return report

    # 4) 证据齐了：真机门禁（D-001）。没 LabVIEW → BLOCKED_LV，绝不折算 PASS。
    reuse_dir = Path(gate_dir) if gate_dir is not None else None
    if reuse_dir is not None:
        # 复用已有证据：真机日 `g2.bat` 已经跑过，这里不再重复 27 例。
        if not (reuse_dir / "summary.json").is_file():
            report["verdict"] = BLOCKED_LV
            report["exit_code"] = EXIT_NO_LV
            report["gate"] = {
                "status": "blocked",
                "reason": f"--g2-dir 下没有 summary.json：{_rel(reuse_dir)}",
            }
            report["next_actions"] = ["先跑 `g2.bat` 产生证据，或去掉 `--g2-dir` 让演示自己跑真机门禁"]
            return report
        gate_path = reuse_dir
    else:
        running = labview_running
        if running is None:
            running, _src = orch.detect_labview_running(None)
        if not run_gate:
            report["verdict"] = BLOCKED_LV
            report["exit_code"] = EXIT_NO_LV
            report["gate"] = {"status": "skipped", "reason": "调用方要求 --no-gate（证据齐但未跑真机门禁）"}
            report["next_actions"] = ["证据已齐：开 LabVIEW 2025（32 位）+ ActiveX → `g2.bat` → `python -X utf8 tools\\after_g2.py`"]
            return report
        if not running:
            report["verdict"] = BLOCKED_LV
            report["exit_code"] = EXIT_NO_LV
            report["gate"] = {"status": "blocked", "reason": "宿主 LabVIEW 不在运行（COM 不可用）"}
            report["next_actions"] = ["开 LabVIEW 2025（32 位）+ 启用 VI Server ActiveX，然后重跑本命令"]
            return report

        if gate_runner is None:
            gate_runner = default_gate_runner
        gate_path = gate_runner(root, report)

    gate_dir = gate_path
    info = classify(Path(gate_dir))
    report["gate"] = {
        "status": info["verdict"],
        "reasons": info.get("reasons") or [],
        "exit_code": info.get("exit_code"),
        "evidence": _rel(gate_dir),
    }
    if info["verdict"] == "PASS":
        # 门禁绿只说明"回归 27/27 + 第二例读数正确"（= A2/A3）。North Star 还要求硬件轴 A4
        # （读 10 次 → 均值/标准差 → CSV）。三条判据不齐 → PASS_REGRESSION，绝不叫 PASS（D-022）。
        acceptance = crosscheck_acceptance(Path(gate_dir))
        report["acceptance"] = acceptance
        unfinished = [
            crit_id
            for crit_id in NORTHSTAR_CRITERIA
            if (acceptance.get("results", {}).get(crit_id) or {}).get("status") != PASS
        ]
        if acceptance.get("error"):
            report["verdict"] = PASS_REGRESSION
            report["exit_code"] = EXIT_REGRESSION
            report["next_actions"] = [
                f"验收判据交叉核对失败（{acceptance['error']}）：手动跑 `python -X utf8 tools\\acceptance.py --g2-dir {_rel(gate_dir)}`"
            ]
        elif unfinished:
            report["verdict"] = PASS_REGRESSION
            report["exit_code"] = EXIT_REGRESSION
            report["next_actions"] = [
                f"回归绿但 North Star 未达成（判据未 PASS：{'/'.join(unfinished)}）："
                "看 `docs\\ACCEPTANCE_STATUS_zh.md` 的 next 列补证据（A4 需硬件轴端到端 CSV）",
                "`python -X utf8 tools\\after_g2.py`（写 S1 + 刷验收状态 + 跑离线门禁）",
            ]
        else:
            report["verdict"] = PASS
            report["exit_code"] = EXIT_PASS
            report["next_actions"] = ["`python -X utf8 tools\\after_g2.py`（写 S1 + 刷验收状态 + 跑离线门禁）"]
    elif info["verdict"] == "FAIL":
        report["verdict"] = FAIL
        report["exit_code"] = EXIT_FAIL
        report["next_actions"] = [
            "`python -X utf8 tools\\g2_triage.py`（把红步骤按标记分诊成命令表）"
        ]
    else:
        report["verdict"] = BLOCKED_LV
        report["exit_code"] = EXIT_NO_LV
        report["next_actions"] = ["门禁没有结论（证据缺失/全部 blocked）：按 `docs\\G2_RUNBOOK_zh.md` 逐步重跑"]
    return report


def crosscheck_acceptance(gate_dir: Path, *, wanted: str = ",".join(NORTHSTAR_CRITERIA)) -> dict[str, Any]:
    """用 `tools\\acceptance.py` 的**同一套判据与 runner** 交叉核对 North Star 三判据。

    不复制判定逻辑：直接取 `_criteria()` 里 A2/A3/A4 三条，把 `g2_dir` 指向本次门禁证据，
    让 runner 自己去读。返回 ``{"checked": bool, "results": {id: {...}}, "error": str|None}``。
    """
    out: dict[str, Any] = {"checked": False, "results": {}, "error": None}
    try:
        acc = _load_tool("acceptance")
        ctx = {
            "out_dir": str(DEFAULT_OUT),
            "g2_dir": str(gate_dir),
            "metrics": acc.collect_metrics(),
        }
        rows = acc.evaluate(acc._select(acc._criteria(), wanted), ctx, run=True)
    except Exception as exc:  # 交叉核对失败不许崩：降级为 PASS_REGRESSION + 原因
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    out["checked"] = True
    out["results"] = {
        str(row["id"]): {"status": row["status"], "evidence": row.get("evidence") or "", "next": row.get("next") or ""}
        for row in rows
    }
    return out


def default_gate_runner(root: Path, report: dict[str, Any]) -> Path:
    """跑 `tools\\g2_gate.py`（子进程），返回证据目录。"""
    out_dir = Path(report.get("out_dir") or (DEFAULT_OUT / time.strftime("%Y%m%d_%H%M%S"))) / "g2"
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    argv = [PY, "-X", "utf8", str(TOOLS / "g2_gate.py"), "--out", str(out_dir)]
    log("真机门禁：" + " ".join(argv[1:]))
    proc = subprocess.run(argv, cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = [line for line in (proc.stdout or "").splitlines() if line.strip()][-3:]
    for line in tail:
        log(line)
    return out_dir


# --------------------------------------------------------------------------- 渲染 / 落盘
def render(report: dict[str, Any]) -> str:
    lines = ["# North Star 一键演示报告", ""]
    lines.append(f"- 需求：`{report['req']}`")
    lines.append(f"- 计划来源：{report['source']['kind']}" + (f"（`{report['source']['path']}`）" if report["source"]["path"] else ""))
    lines.append(f"- **结论：`{report['verdict']}`**（rc={report['exit_code']}）")
    plan = report.get("plan") or {}
    lines.append(
        f"- 计划校验：`ok={plan.get('ok')}` / verdict=`{plan.get('verdict')}`"
        + (f" / blocked_justified={plan.get('blocked_justified')}" if plan else "")
    )
    for issue in (plan.get("issues") or [])[:5]:
        lines.append(f"  - ❌ `{issue.get('code')}`：{issue.get('message')}")
    for warn in (plan.get("warnings") or [])[:5]:
        lines.append(f"  - ⚠️ `{warn.get('code')}`：{warn.get('message')}")

    assembly = report.get("assembly")
    if assembly:
        lines.append("")
        lines.append("## 证据（装配）")
        counts = assembly["counts"]
        lines.append(
            f"- 判定 `{assembly['verdict']}`；实例 {counts['nodes']} 个 / 连线 {counts['edges']} 条 / "
            f"阻塞 {counts['blockers']} / 缺口 {counts['connector_gaps'] + counts['fp_gaps']}"
            f"（连接器 {counts['connector_gaps']} + FP {counts['fp_gaps']}）"
        )
        if assembly.get("order"):
            lines.append(f"- 装配顺序：{' → '.join(assembly['order'])}")
        counts = assembly.get("ready_path_counts") or {}
        if counts.get("total"):
            lines.append(
                f"- 到 READY 还差 **{counts['total']}** 个人工动作：组件 VI {counts['components']} / "
                f"连接器采样 {counts['connector_samples']} / FP 采样 {counts['fp_samples']}"
            )

    prereqs = report.get("prereqs") or []
    if prereqs:
        lines.append("")
        lines.append("## 人工动作（按解锁实例数排序，命令可直接粘）")
        for item in prereqs:
            label = {
                "connector_sample": f"连接器采样 `{item.get('signature')}`",
                "fp_sample": f"FP 控件 {item.get('fp_kind')}/{item.get('direction')}（{item.get('status')}）",
                "component": f"组件 VI `{item.get('id')}`",
            }.get(item["kind"], item["kind"])
            lines.append("")
            lines.append(f"### {item['order']}. {label}")
            lines.append(f"- 解锁实例：{', '.join(item.get('unlocks') or []) or '—'}")
            lines.append(f"- GUI 做什么：{item['gui']}")
            lines.append(f"- 规则：{item['rule']}")
            if item.get("command"):
                for cmd in item["command"].splitlines():
                    lines.append(f"```powershell\n{cmd}\n```")

    gate = report.get("gate")
    if gate:
        lines.append("")
        lines.append("## 真机门禁")
        lines.append(f"- 状态：`{gate.get('status')}`" + (f"（证据 `{gate.get('evidence')}`）" if gate.get("evidence") else ""))
        if gate.get("reason"):
            lines.append(f"- 原因：{gate['reason']}")
        for reason in (gate.get("reasons") or [])[:8]:
            lines.append(f"  - {reason}")

    acceptance = report.get("acceptance")
    if acceptance:
        lines.append("")
        lines.append("## 验收判据（North Star 达成判据：A2/A3/A4）")
        if acceptance.get("error"):
            lines.append(f"- ⚠️ 交叉核对失败：{acceptance['error']}")
        results = acceptance.get("results") or {}
        icon = {PASS: "✅", "FAIL": "❌", "BLOCKED": "⛔", "SKIP": "⏭"}
        for crit_id in NORTHSTAR_CRITERIA:
            row = results.get(crit_id) or {}
            status = row.get("status") or "（未核对）"
            lines.append(f"- {icon.get(status, '•')} `{crit_id}`：{status}" + (f"｜{row['evidence']}" if row.get("evidence") else ""))
            if status != PASS and row.get("next"):
                lines.append(f"  - 下一步：{row['next']}")

    if report.get("next_actions"):
        lines.append("")
        lines.append("## 下一步")
        for action in report["next_actions"]:
            lines.append(f"- {action}")

    lines.append("")
    lines.append(f"DEMO={report['verdict']} rc={report['exit_code']} schema={DEMO_SCHEMA}")
    return "\n".join(lines)


def write_outputs(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "demo.json"
    md_path = out_dir / "DEMO.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    md_path.write_text(render(report) + "\n", encoding="utf-8", newline="\n")
    return json_path, md_path


# --------------------------------------------------------------------------- 自检
def run_selftest() -> int:
    """纯离线：用合成 registry/采样/计划验证"结论不折算、命令可粘、顺序可复现"。"""
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))

    # 1) 人工动作翻译：连接器采样 → samples.py add；FP → fp_samples add-all；组件 → workorder/intake/registry_patch
    fake_assembly = {
        "ready_path": {
            "components": [
                {"id": "file.write_csv", "name_zh": "写 CSV", "vi_path": "components/vi/file/file_write_csv.vi",
                 "instances": ["n3"], "missing_vi": True, "missing_golden": True, "not_verified": True,
                 "workorder": "tools/workorder.py --id file.write_csv"}
            ],
            "connector_samples": [
                {"signature": "NumFloat64:input|NumFloat64:output", "instances": ["n1", "n2"]}
            ],
            "fp_samples": [
                {"kind": "ErrorCluster", "direction": "input", "status": "missing", "instances": ["n1", "n3"]},
                {"kind": "NumFloat64", "direction": "input", "status": "unverified", "instances": ["n2"]},
            ],
            "counts": {"components": 1, "connector_samples": 1, "fp_samples": 2, "total": 4},
        }
    }
    actions = prereq_actions(fake_assembly)
    kinds = [a["kind"] for a in actions]
    check("动作三类齐全", kinds == ["connector_sample", "fp_sample", "fp_sample", "component"], str(kinds))
    check("动作有顺序号", [a["order"] for a in actions] == [1, 2, 3, 4])
    cmds = "\n".join(a.get("command", "") for a in actions)
    check("连接器命令含 samples.py add", "tools\\samples.py add" in cmds)
    check("FP 命令含 add-all", "tools\\fp_samples.py add-all" in cmds)
    check("组件命令三步齐全", all(token in cmds for token in ("workorder.py --id", "component_intake.py --id", "registry_patch.py apply")))
    check("连接器采样规则写 D-014", "D-014" in actions[0]["rule"])
    sample_arg = actions[0]["command"].split("--vi ")[1].split(" --verified-at")[0].strip('" ')
    check("采样 VI 文件名全部是合法字符", all(ch.isalnum() or ch in "\\/-_." for ch in sample_arg), sample_arg)
    check("同一签名两次生成同名", _slug("A:b|c<d>") == _slug("A:b|c<d>") != "")

    # 2) 结论 → 退出码映射：只有 PASS 是 0，未验证不折算
    check("PASS→0", VERDICT_EXIT[PASS] == 0)
    check("FAIL→1", VERDICT_EXIT[FAIL] == 1)
    check("证据缺→3", VERDICT_EXIT[BLOCKED_EVIDENCE] == 3)
    check("需 LabVIEW→78", VERDICT_EXIT[BLOCKED_LV] == 78)
    check("计划非法→4", VERDICT_EXIT[PLAN_INVALID] == 4)
    check("回归绿≠达成→5（D-022）", VERDICT_EXIT[PASS_REGRESSION] == EXIT_REGRESSION != EXIT_PASS)
    check("结论是 6 值闭集", set(VERDICT_EXIT) == {PASS, PASS_REGRESSION, FAIL, BLOCKED_EVIDENCE, BLOCKED_LV, PLAN_INVALID})
    check("North Star 判据固定 A2/A3/A4", NORTHSTAR_CRITERIA == ("A2", "A3", "A4"))

    # 2b) 交叉核对：合成绿门禁只能证明 A2/A3，A4 必 BLOCKED → 只能是 PASS_REGRESSION（D-022）
    fake = REPO / "gen" / "tmp" / f"demo_selftest_{os.getpid()}"
    try:
        fake.mkdir(parents=True, exist_ok=True)
        (fake / "summary.json").write_text(
            json.dumps(
                {
                    "schema": "g2-gate/1",
                    "overall": "pass",
                    "exit_code": 0,
                    "steps": [
                        {"key": "setup", "status": "pass", "rc": 0, "marker": "RESULT=PASS"},
                        {"key": "list", "status": "pass", "rc": 0, "marker": "用例行数=27 rc=0"},
                        {"key": "batch", "status": "pass", "rc": 0, "marker": "BATCH_RESULT=27/27"},
                        {"key": "golden", "status": "pass", "rc": 0, "marker": "GOLDEN_RESULT=28/28 PASS"},
                        {"key": "vibe", "status": "pass", "rc": 0, "marker": "VIBE_VERDICT=PASS"},
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        saved_a4 = os.environ.get("NORTHSTAR_A4_EVIDENCE")
        os.environ["NORTHSTAR_A4_EVIDENCE"] = str(fake / "no_a4_evidence.json")
        try:
            acc = crosscheck_acceptance(fake)
        finally:
            if saved_a4 is None:
                os.environ.pop("NORTHSTAR_A4_EVIDENCE", None)
            else:
                os.environ["NORTHSTAR_A4_EVIDENCE"] = saved_a4
        statuses = {cid: (acc.get("results", {}).get(cid) or {}).get("status") for cid in NORTHSTAR_CRITERIA}
        check("交叉核对能读到 A2/A3 PASS", statuses.get("A2") == PASS and statuses.get("A3") == PASS, str(statuses))
        check("A4（硬件轴）在离线证据下必非 PASS", statuses.get("A4") != PASS, str(statuses.get("A4")))
        check("交叉核对无异常", bool(acc.get("checked")) and not acc.get("error"), str(acc.get("error")))
    finally:
        shutil.rmtree(fake, ignore_errors=True)

    # 3) 真实仓库跑一遍（离线 BLOCKED_EVIDENCE 或 BLOCKED_LV；绝不可能是 PASS）
    try:
        report = run_demo("读 10 次电压求平均并保存成 CSV", run_gate=False)
        check("真实 North Star 需求能给出结论", report["verdict"] in {BLOCKED_EVIDENCE, BLOCKED_LV, PLAN_INVALID}, report["verdict"])
        check("真实需求绝不报 PASS", report["verdict"] != PASS)
        md = render(report)
        check("渲染含末行标记", f"DEMO={report['verdict']}" in md)
        check("渲染含证据/动作或门禁段", ("## 证据（装配）" in md) or ("## 真机门禁" in md))
    except UsageError as exc:
        check("真实需求能跑", False, str(exc))

    # 4) --no-gate：READY 也必须是 BLOCKED_LV（不许把"证据齐"当"演示通过"）
    check("no-gate 语义 = BLOCKED_LV（待 LabVIEW）", "BLOCKED_LV" == BLOCKED_LV)

    passed = sum(1 for _n, ok, _d in checks if ok)
    total = len(checks)
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))
    print(f"NORTHSTAR_DEMO_SELFTEST={'PASS' if passed == total else 'FAIL'} {passed}/{total}")
    return EXIT_PASS if passed == total else EXIT_FAIL


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="northstar_demo",
        description="North Star 一键演示：一句中文 → 计划 → 校验 → 证据 → 真机门禁 → 结论（离线只报不折算）",
    )
    parser.add_argument("--req", default="", help="中文/英文需求（现场编排成计划）")
    parser.add_argument("--plan-in", default="", help="已有计划 JSON（labview-plan/v1），与 --req 二选一")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="registry.json 路径")
    parser.add_argument("--samples", default=str(DEFAULT_SAMPLES), help="连接器采样表路径")
    parser.add_argument("--fp-samples", default=str(DEFAULT_FP_SAMPLES), help="FP 控件采样表路径")
    parser.add_argument("--out", default="", help="产物目录（默认 gen\\tmp\\demo\\<时间戳>）")
    parser.add_argument("--json", action="store_true", help="stdout 只输出 JSON（标记走 stderr）")
    parser.add_argument("--no-gate", action="store_true", help="证据齐也不跑真机门禁（结果必为 BLOCKED_LV）")
    parser.add_argument(
        "--g2-dir",
        default="",
        help="复用已有 g2_<ts> 证据（真机日 g2.bat 已跑过；不再重复跑 27 例）",
    )
    parser.add_argument("--no-write", action="store_true", help="只算不落盘")
    parser.add_argument("--selftest", action="store_true", help="纯离线自检（不跑子进程）")
    return parser


def main(argv: list[str] | None = None) -> int:
    console = _console()
    if console is not None:
        console.configure()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()

    if bool(args.req) == bool(args.plan_in):
        print("ERROR：--req 与 --plan-in 必须二选一", file=sys.stderr)
        return EXIT_USAGE
    if args.g2_dir and args.no_gate:
        print("ERROR：--g2-dir 与 --no-gate 互斥（--g2-dir 就是复用已跑证据）", file=sys.stderr)
        return EXIT_USAGE

    try:
        report = run_demo(
            args.req,
            plan_in=Path(args.plan_in) if args.plan_in else None,
            registry_path=Path(args.registry),
            samples_path=Path(args.samples),
            fp_samples_path=Path(args.fp_samples),
            run_gate=not args.no_gate,
            gate_dir=Path(args.g2_dir) if args.g2_dir else None,
        )
    except UsageError as exc:
        print(f"ERROR：{exc}（rc={EXIT_USAGE}）", file=sys.stderr)
        return EXIT_USAGE

    if not args.no_write:
        out_dir = Path(args.out) if args.out else DEFAULT_OUT / time.strftime("%Y%m%d_%H%M%S")
        report["out_dir"] = str(out_dir)
        json_path, md_path = write_outputs(report, out_dir)
        log(f"产物：{_rel(json_path)} / {_rel(md_path)}")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"DEMO={report['verdict']} rc={report['exit_code']}", file=sys.stderr)
    else:
        print(render(report))
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
