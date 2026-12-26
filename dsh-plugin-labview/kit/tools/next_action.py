"""`tools/next_action.py` —— 从"当前证据状态"推出**下一件该由人做的事**（离线，零 COM）。

## 为什么需要它

离线工具已经有 22 步门禁、`plan_assemble` 的 `ready_path`、`northstar_demo` 的
`prereq_actions`、`preflight` 的阻塞清单……但它们各自回答一个问题，而用户在每次
开机的第一句话总是 **"我现在先做哪一件？"**

本工具把"证据状态"翻译成**有序的人工作业队列**，并且只做三件事：

1. **判定每个阶段的完成状态**（只看证据文件与标记，不看谁说了什么）；
2. **指出当前阶段与第一件动作**（含可直接粘贴的命令、完成判据、粗估工时）；
3. **不假装完成**：证据缺 → 该阶段未完成；`blocked` 不折算完成。

## 阶段顺序（人工作业，前一个没完不跳）

| 阶段 | 完成判据（机器可核对） |
|---|---|
| `g2` 真机门禁 | `gen/verify/g2_*/summary.json` 存在且 `after_g2.classify` 判 `PASS` |
| `sampling` 采样 VI | `plan_assemble` 的 `ready_path.connector_samples` / `fp_samples` 都为空 |
| `components` 组件 VI | `ready_path.components` 为空（每组件：工单→造 VI→收货→写回 golden→人手置 verified） |
| `a4` 硬件轴证据 | `acceptance` 的 A4 判据 = `PASS`（证据 `gen/verify/northstar/a4.json`） |
| `demo` North Star | 前四项完成后的最后一条命令：`northstar_demo --g2-dir …` 期望 `DEMO=PASS` |

## 设计纪律

- **不复制判定逻辑**：复用 `after_g2.classify`、`plan_assemble.build`、
  `northstar_demo.prereq_actions`、`acceptance.evaluate`；
- 只读：本工具**不写任何仓库文件**（`--selftest` 只写 `gen/tmp/…` 临时目录）；
- 估时只给"数量 × 单价"的量级，不承诺具体分钟。

用法：
    python -X utf8 tools\\next_action.py                 # 人读：当前阶段 + 队列
    python -X utf8 tools\\next_action.py --json          # 机读（stdout 纯 JSON）
    python -X utf8 tools\\next_action.py --phase sampling --max 3
    python -X utf8 tools\\next_action.py --selftest

退出码：0 = 队列产出成功（无论是否还有活）；2 = 用法错误。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:  # 复用同目录工具（不复制判定逻辑）
    sys.path.insert(0, str(TOOLS))

import acceptance as acc  # noqa: E402
import after_g2 as ag  # noqa: E402
import northstar_demo as demo  # noqa: E402
import plan_assemble as pa  # noqa: E402

SCHEMA = "next-action/1"

DEFAULT_PLAN = REPO / "gen" / "verify" / "acceptance_plan.json"
DEFAULT_REGISTRY = REPO / "components" / "registry.json"
DEFAULT_SAMPLES = REPO / "components" / "samples.json"
DEFAULT_FP = REPO / "components" / "fp_samples.json"
DEFAULT_VI_INDEX = REPO / "components" / "vi_index.json"
DEFAULT_A4 = REPO / "gen" / "verify" / "northstar" / "a4.json"
G2_ROOT = REPO / "gen" / "verify"

# 粗估工时（量级，不承诺；来源见 docs/GUI_COLLECTION_ORDER_zh.md 与 workorder INDEX）
MIN_PER_CONNECTOR_SAMPLE = 6
MIN_PER_FP_SAMPLE = 2
MIN_PER_COMPONENT = 20

PHASE_ORDER = ("g2", "sampling", "components", "a4", "demo")
PHASE_TITLE = {
    "g2": "开 LabVIEW 跑 G2 真机门禁",
    "sampling": "采集样 VI（连接器 + FP 控件）",
    "components": "造 P0 组件 VI 并收货入库",
    "a4": "记录 A4 硬件轴证据（10 次读数 → 均值/标准差 → CSV）",
    "demo": "跑 North Star 一条命令演示",
}


# --------------------------------------------------------------------------- 小工具
def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


def _action(kind: str, title: str, *, cmd: str = "", evidence: str = "", minutes: int = 0) -> dict[str, Any]:
    return {"kind": kind, "title": title, "cmd": cmd, "evidence": evidence, "minutes": minutes}


# --------------------------------------------------------------------------- 各阶段判定
def g2_status(g2_dir: Path | None = None) -> dict[str, Any]:
    """G2 证据状态：latest 目录 + `after_g2.classify` 的判定（复用，不重写）。"""
    gate = g2_dir if g2_dir is not None else ag.latest_gate_dir(str(G2_ROOT))
    if gate is None or not (Path(gate) / "summary.json").is_file():
        return {"done": False, "state": "missing", "dir": None, "reasons": ["还没有 gen/verify/g2_*/summary.json"]}
    gate = Path(gate)
    info = ag.classify(gate)
    return {
        "done": info["verdict"] == ag.PASS,
        "state": info["verdict"],
        "dir": _rel(gate),
        "reasons": info.get("reasons", []),
    }


def a4_status(a4_path: Path) -> dict[str, Any]:
    """A4 判据（复用 `acceptance.evaluate`，不复制判定）。"""
    ctx: dict[str, Any] = {"out_dir": "", "g2_dir": None, "a4_path": a4_path, "metrics": {}}
    try:
        results = acc.evaluate(acc._select(acc._criteria(), "A4"), ctx, run=True)
    except Exception as exc:  # noqa: BLE001 - 判据异常不该让队列崩
        return {"done": False, "status": "ERROR", "evidence": f"A4 判据异常：{exc}"}
    row = results[0] if results else {}
    return {
        "done": row.get("status") == acc.PASS,
        "status": row.get("status", "ERROR"),
        "evidence": row.get("evidence", ""),
        "next": row.get("next", ""),
    }


def _sampling_evidence(
    connector_gaps: list[dict[str, Any]],
    fp_gaps: list[dict[str, Any]],
    samples_path: Path,
    fp_path: Path,
    registry_path: Path,
) -> str:
    """把"缺"讲清楚：缺登记 ≠ 已登记未验证。两者 GUI 代价完全不同。

    ready_path 的 items 只代表"还没有**已验证**证据"，所以数量常比
    `samples.py validate` 的"缺登记"大；两个数字都要给，否则读队列的人会以为
    登记过的证据白登记了（D-035/D-018：登记≠验证）。
    """
    parts: list[str] = []
    try:
        import samples as samples_tool  # 同目录导入，避免重复实现口径

        doc = samples_tool.load_samples(samples_path)
        registry = samples_tool.load_registry(registry_path)
        report = samples_tool.validate_samples(doc, registry)
        registered = len(doc["samples"])
        unregistered = report["samples_needed"]
        parts.append(
            "连接器：registry 缺登记 %d/%d（已登记 %d 条，verified %d 条）；本计划待确认 %d"
            % (
                unregistered,
                len(registry["components"]),
                registered,
                report["samples_verified"],
                len(connector_gaps),
            )
        )
    except Exception:  # noqa: BLE001 - 数字拿不到就退回旧口径
        parts.append("连接器未验证项 %d" % len(connector_gaps))
    try:
        import fp_samples as fp_tool

        fp_doc = fp_tool.load_doc(fp_path)
        fp_total = len(fp_doc["samples"])
        fp_verified = sum(1 for s in fp_doc["samples"] if s.get("verified_at"))
        parts.append(
            "FP：已登记 %d 个对象（verified %d 个），未验证项 %d"
            % (fp_total, fp_verified, len(fp_gaps))
        )
    except Exception:  # noqa: BLE001
        parts.append("FP 未验证项 %d" % len(fp_gaps))
    return " / ".join(parts)


def _connector_registered_signatures(samples_path: Path) -> set[str]:
    """已登记的连接器签名集合（区分"没做过"和"做过但没真机确认"）。"""
    try:
        import samples as samples_tool

        doc = samples_tool.load_samples(samples_path)
        return {str(s.get("signature")) for s in doc.get("samples") or [] if s.get("signature")}
    except Exception:  # noqa: BLE001
        return set()


def _fp_registered_pairs(fp_path: Path) -> set[tuple[str, str]]:
    """已登记的 (kind, direction) 集合——用来区分"没做过"和"做过但没验证"。"""
    try:
        import fp_samples as fp_tool

        doc = fp_tool.load_doc(fp_path)
        return {
            (str(s.get("kind")), str(s.get("direction")))
            for s in doc.get("samples") or []
            if s.get("kind") and s.get("direction")
        }
    except Exception:  # noqa: BLE001 - 拿不到就当作"都没登记"
        return set()


def assembly_snapshot(
    plan_path: Path, registry_path: Path, samples_path: Path, fp_path: Path
) -> dict[str, Any]:
    """复用 `plan_assemble.build`：拿到 ready_path（缺口/动作/顺序）。"""
    plan = pa.load_plan(plan_path)
    registry = pa.load_json(registry_path, what="组件 registry")
    samples_doc = (
        pa.load_json(samples_path, what="连接器采样表")
        if samples_path.is_file()
        else {"schema": "labview-samples/v1", "samples": []}
    )
    fp_doc = (
        pa.load_json(fp_path, what="FP 采样表")
        if fp_path.is_file()
        else {"schema": "labview-fp-samples/v1", "samples": []}
    )
    return pa.build(
        plan,
        registry=registry,
        samples_doc=samples_doc,
        fp_doc=fp_doc,
        root=REPO,
        plan_path=_rel(plan_path),
    )


# --------------------------------------------------------------------------- 主报告
def vi_index_status(path: Path | None = None) -> dict[str, Any]:
    """组件 VI 登记现状（D-055）。没有 vi_index.json 时返回 present=False，不猜。"""
    path = path or DEFAULT_VI_INDEX
    empty = {"present": False, "total": 0, "match": 0, "missing": 0, "mismatch": 0, "actions": []}
    if not path.is_file():
        return empty
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - 坏 JSON 当"没有"
        return empty
    rows = doc.get("rows") or []
    match = sum(1 for r in rows if r.get("status") == "MATCH")
    missing = sum(1 for r in rows if r.get("status") == "MISSING")
    mismatch = sum(1 for r in rows if r.get("status") in ("MISMATCH", "PARSE_ERROR"))
    actions = []
    for r in rows:
        if r.get("status") != "MISSING":
            continue
        cid = r.get("id", "")
        actions.append(
            _action(
                "command",
                f"按工单另存组件 VI：{cid} → {r.get('expected_path', '')}，再跑 comp_register --id {cid}",
                cmd=(
                    f'python -X utf8 tools/comp_register.py --id {cid}'
                    if cid
                    else "python -X utf8 tools/comp_register.py --all"
                ),
                evidence="docs/COMPONENT_GUI_ORDER_zh.md（工单）+ components/vi_index.json（登记结果）",
                minutes=3,
            )
        )
    return {
        "present": True,
        "total": len(rows),
        "match": match,
        "missing": missing,
        "mismatch": mismatch,
        "actions": actions,
    }


def report(
    *,
    g2_dir: Path | None = None,
    plan_path: Path = DEFAULT_PLAN,
    vi_index_path: Path | None = None,
    registry_path: Path = DEFAULT_REGISTRY,
    samples_path: Path = DEFAULT_SAMPLES,
    fp_path: Path = DEFAULT_FP,
    a4_path: Path = DEFAULT_A4,
) -> dict[str, Any]:
    """产出 `next-action/1` 报告：每阶段状态 + 当前阶段的人工作业队列。"""
    # 输入缺失属于用法错误（rc=2），不能被下面装配快照的容错吞成 UNKNOWN。
    for label, path in (("计划", plan_path), ("组件 registry", registry_path)):
        if not Path(path).is_file():
            raise FileNotFoundError(2, f"找不到{label}", str(path))

    g2 = g2_status(g2_dir)
    out: dict[str, Any] = {"schema": SCHEMA, "phases": {}, "current": "", "actions": [], "total_minutes": 0}

    # --- g2
    g2_actions: list[dict[str, Any]] = []
    if g2["state"] == "missing":
        g2_actions = [
            _action("human", "打开 LabVIEW 2025（32 位）并勾选 工具→选项→VI 服务器→启用 ActiveX", minutes=1),
            _action("command", "双击仓库根 `g2.bat`（或 `python -X utf8 tools\\g2_gate.py`）", cmd="g2.bat", evidence="gen/verify/g2_<ts>/PASSBACK.md", minutes=10),
            _action("command", "跑完收尾（判绿会自动写 S1 + 刷验收 + 跑门禁 + 给 North Star 结论）", cmd="python -X utf8 tools\\after_g2.py", evidence="AFTER_G2=PASS", minutes=1),
        ]
    elif not g2["done"]:
        g2_actions = [
            _action("command", "先看失败分诊（把红步骤翻成诊断 + 下一步命令）", cmd=f"python -X utf8 tools\\g2_triage.py --dir {g2['dir']}", evidence="TRIAGE.md", minutes=2),
            _action("command", "按分诊修完后重跑门禁", cmd="g2.bat", evidence="gen/verify/g2_<ts>/summary.json", minutes=10),
        ]
    out["phases"]["g2"] = {
        "done": g2["done"],
        "state": g2["state"],
        "evidence": g2["dir"] or "gen/verify/g2_*/summary.json",
        "reasons": g2["reasons"],
        "actions": g2_actions,
        "minutes": sum(a["minutes"] for a in g2_actions),
    }

    # --- sampling / components（同一个装配快照）
    try:
        assembly = assembly_snapshot(plan_path, registry_path, samples_path, fp_path)
        ready = assembly.get("ready_path") or {}
        prereq = demo.prereq_actions(assembly)
    except Exception as exc:  # noqa: BLE001 - 装配失败要给可读原因，而不是崩
        ready = {"components": [], "connector_samples": [], "fp_samples": [], "counts": {}}
        prereq = []
        assembly = {"verdict": "UNKNOWN", "error": f"{type(exc).__name__}: {exc}"}

    connector_gaps = ready.get("connector_samples") or []
    fp_gaps = ready.get("fp_samples") or []
    comp_gaps = ready.get("components") or []

    # 动作命令来自 northstar_demo.prereq_actions（同一份 ready_path 的另一种排列）
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for act in prereq:
        by_kind.setdefault(str(act.get("kind")), []).append(act)

    sampling_actions: list[dict[str, Any]] = []
    # D-033：先看有多少采样件能直接用现成 vi.lib VI（零 GUI、零 COM）
    sampling_actions.append(
        _action(
            "command",
            "先查能免 GUI 采样的组件（复制现成 vi.lib VI 当采样件）",
            cmd="python -X utf8 tools\\donor_stage.py",
            evidence="DONOR_STAGE_PLAN=OK stageable=<n>（gen/tmp 下复制 + samples.py add）",
            minutes=0,
        )
    )
    conn_actions = by_kind.get("connector_sample", [])
    conn_registered = _connector_registered_signatures(samples_path)
    for index, item in enumerate(connector_gaps):
        cmd = conn_actions[index].get("command", "") if index < len(conn_actions) else ""
        if str(item.get("signature")) in conn_registered:
            # 已登记、只差真机确认：GUI 采样这步不用再做了（D-033 之后大量属于此列）。
            sampling_actions.append(
                _action(
                    "command",
                    f"真机确认后标记连接器采样 verified：{item['signature']}",
                    cmd="python -X utf8 tools\\samples.py validate",
                    evidence="components/samples.json（该签名 verified_at 非空）",
                    minutes=1,
                )
            )
            continue
        sampling_actions.append(
            _action(
                "command",
                f"登记连接器采样：{item['signature']}",
                cmd=cmd,
                evidence="components/samples.json（该签名 verified_at 非空）",
                minutes=MIN_PER_CONNECTOR_SAMPLE,
            )
        )
    fp_registered = _fp_registered_pairs(fp_path)
    for item in fp_gaps:
        pair = (str(item.get("kind")), str(item.get("direction")))
        if pair in fp_registered:
            # 已登记但没 verified_at：GUI 造控件这步已经不用做了，只等真机确认（D-018/D-035）。
            sampling_actions.append(
                _action(
                    "command",
                    f"真机确认后标记 FP 采样 verified：{item['kind']}({item['direction']})",
                    cmd="python -X utf8 tools\\fp_samples.py validate",
                    evidence="components/fp_samples.json（该 kind+direction verified_at 非空）",
                    minutes=1,
                )
            )
            continue
        sampling_actions.append(
            _action(
                "command",
                f"造控件并登记 FP 采样：{item['kind']}({item['direction']})",
                cmd="python -X utf8 tools\\fp_samples.py add-all --vi \"gen\\templates\\fp_control_zoo.vi\"",
                evidence="components/fp_samples.json（该 kind+direction verified_at 非空）",
                minutes=MIN_PER_FP_SAMPLE,
            )
        )
    out["phases"]["sampling"] = {
        "done": not connector_gaps and not fp_gaps,
        "state": "done" if (not connector_gaps and not fp_gaps) else "pending",
        "evidence": _sampling_evidence(connector_gaps, fp_gaps, samples_path, fp_path, registry_path),
        "actions": sampling_actions,
        "minutes": sum(a["minutes"] for a in sampling_actions),
    }

    comp_actions: list[dict[str, Any]] = []
    comp_acts = by_kind.get("component", [])
    for index, item in enumerate(comp_gaps):
        cmd = comp_acts[index].get("command", "") if index < len(comp_acts) else ""
        comp_actions.append(
            _action(
                "command",
                f"造组件 VI + 收货入库：{item.get('id')}",
                cmd=cmd,
                evidence=f"registry 该组件 verified=true；{item.get('id')} 工单与 intake 报告",
                minutes=MIN_PER_COMPONENT,
            )
        )
    # D-055：组件 VI 走 GUI 工单 + 登记器。若 comp_register 已产出 vi_index.json，
    # 就以"文件是否真的存在且端子对得上"为准，而不是只看 registry 的 verified。
    # 默认跟随 registry 所在目录：测试用临时 registry 时不会误读真实仓库的 vi_index.json
    vi_index = vi_index_status(
        vi_index_path or (Path(registry_path).parent / "vi_index.json")
    )
    if vi_index["present"]:
        comp_actions = list(comp_actions) + vi_index["actions"]
        evidence = (
            f"组件 VI：已登记 {vi_index['match']}/{vi_index['total']}（MISSING {vi_index['missing']}、"
            f"MISMATCH {vi_index['mismatch']}）；工单 docs/COMPONENT_GUI_ORDER_zh.md"
        )
        done = vi_index["missing"] == 0 and vi_index["mismatch"] == 0 and not comp_gaps
    else:
        evidence = f"组件缺 {len(comp_gaps)}（尚无 components/vi_index.json）"
        done = not comp_gaps
    out["phases"]["components"] = {
        "done": done,
        "state": "done" if done else "pending",
        "evidence": evidence,
        "actions": comp_actions,
        "minutes": sum(a["minutes"] for a in comp_actions),
    }

    # --- a4
    a4 = a4_status(a4_path)
    a4_actions: list[dict[str, Any]] = []
    if not a4["done"]:
        a4_actions = [
            _action(
                "command",
                "记录一次 A4 硬件轴证据（North Star VI 跑 10 次读数 → CSV；已知值必须来自仪器记录，不得从 CSV 反推）",
                cmd=(
                    "python -X utf8 tools\\northstar_a4.py --record "
                    "--vi <NorthStar VI> --csv <10 行 reading,value> "
                    "--instrument-values <仪器记录的 10 个值，逗号分隔>"
                ),
                evidence="gen/verify/northstar/a4.json（schema northstar-a4/1）",
                minutes=10,
            ),
            _action("command", "让 A4 判据自己复核", cmd="python -X utf8 tools\\northstar_a4.py --check", evidence="A4 判据：PASS", minutes=1),
        ]
    out["phases"]["a4"] = {
        "done": a4["done"],
        "state": a4["status"],
        "evidence": a4["evidence"] or _rel(a4_path),
        "actions": a4_actions,
        "minutes": sum(a["minutes"] for a in a4_actions),
    }

    # --- demo（终态动作：前四项完成后跑一次；判据 DEMO=PASS）
    prereq_done = all(out["phases"][key]["done"] for key in ("g2", "sampling", "components", "a4"))
    g2_arg = f" --g2-dir {g2['dir']}" if g2["dir"] else ""
    demo_actions = [
        _action(
            "command",
            "跑 North Star 一条命令（期望 DEMO=PASS；PASS_REGRESSION 说明 A4 仍未证）",
            cmd=f"python -X utf8 tools\\northstar_demo.py{g2_arg}",
            evidence="DEMO=PASS rc=0",
            minutes=2,
        )
    ]
    out["phases"]["demo"] = {
        "done": False,
        "state": "ready" if prereq_done else "waiting",
        "evidence": "DEMO=PASS（North Star 达成判据）",
        "actions": demo_actions if prereq_done else [],
        "minutes": 2 if prereq_done else 0,
    }

    for key in PHASE_ORDER:
        phase = out["phases"][key]
        phase["title"] = PHASE_TITLE[key]
        phase["count"] = len(phase["actions"])

    current = next((key for key in PHASE_ORDER if not out["phases"][key]["done"]), "")
    # 前四项都完成 → 当前阶段就是终态动作 demo
    if not current and prereq_done:
        current = "demo"
    out["current"] = current
    out["actions"] = out["phases"][current]["actions"] if current else []
    out["total_minutes"] = sum(out["phases"][key]["minutes"] for key in PHASE_ORDER)
    out["pipeline"] = f"plan_validate → plan_assemble → {assembly.get('verdict')}"
    return out


# --------------------------------------------------------------------------- 渲染
def render(rep: dict[str, Any], *, max_actions: int = 0) -> str:
    lines: list[str] = ["# 下一步该做什么（机器从证据推出的队列）", ""]
    current = rep["current"]
    if not current:
        lines.append("✅ 全部阶段已完成（DEMO=PASS 已在证据里）。")
    else:
        lines.append(f"**当前阶段**：`{current}` — {PHASE_TITLE[current]}（还剩 {len(rep['actions'])} 件动作）")
    lines.append("")
    lines.append("| 阶段 | 状态 | 证据 | 动作数 | 粗估 |")
    lines.append("|---|---|---|---|---|")
    for key in PHASE_ORDER:
        phase = rep["phases"][key]
        flag = "✅" if phase["done"] else ("▶" if key == current else "⏳")
        lines.append(
            f"| `{key}` {flag} | {phase['state']} | {phase['evidence']} | {phase['count']} | {phase['minutes']} 分钟 |"
        )
    lines.append("")
    if current:
        actions = rep["actions"] if not max_actions else rep["actions"][:max_actions]
        lines.append(f"## 现在做（{current}）")
        lines.append("")
        for index, act in enumerate(actions, start=1):
            lines.append(f"{index}. **{act['title']}**" + (f"（约 {act['minutes']} 分钟）" if act["minutes"] else ""))
            if act["cmd"]:
                lines.append("")
                lines.append("   ```powershell")
                lines.append(f"   {act['cmd']}")
                lines.append("   ```")
                lines.append("")
            if act["evidence"]:
                lines.append(f"   完成判据：`{act['evidence']}`")
                lines.append("")
        if max_actions and len(rep["actions"]) > max_actions:
            lines.append(f"… 还有 {len(rep['actions']) - max_actions} 件（去掉 `--max` 看全量）")
    pending = sum(1 for key in PHASE_ORDER if not rep["phases"][key]["done"])
    lines.append("")
    lines.append(
        f"合计粗估 **{rep['total_minutes']} 分钟**（{pending} 个阶段未完成）；"
        "估时只是量级，真实耗时以你手上的机器为准。"
    )
    marker = f"NEXT_ACTION={current or 'done'} pending={len(rep['actions'])} rc=0"
    lines.append("")
    lines.append(marker)
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- 自检
def run_selftest() -> int:
    root = REPO / "gen" / "tmp" / f"next_action_selftest_{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True, exist_ok=True)
    checks: list[tuple[bool, str]] = []
    try:
        # 合成：一个 2 端子的组件，未 verified（→ 组件阶段有待办）
        vi = root / "comp.vi"
        vi.write_bytes(b"VI")
        registry = {
            "schema": "labview-registry/1",
            "components": [
                {
                    "id": "demo.comp",
                    "name_zh": "演示组件",
                    "category": "test",
                    "vi_path": str(vi),
                    "connector": "3x2x2x2",
                    "terminals": [
                        {"name": "出", "dir": "out", "type": "NumFloat64"},
                        {"name": "入", "dir": "in", "type": "NumFloat64"},
                    ],
                    "depends_on": [],
                    "lv_version": "25.0.0",
                    "golden": None,
                    "examples": [],
                    "risks": [],
                    "verified": False,
                }
            ],
        }
        plan = {
            "req": "自检",
            "components": [{"id": "demo.comp", "instance": "n1"}],
            "verdict": "blocked",
        }
        (root / "registry.json").write_text(json.dumps(registry, ensure_ascii=False), encoding="utf-8")
        (root / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        rep = report(
            g2_dir=root / "no_such_gate",
            plan_path=root / "plan.json",
            registry_path=root / "registry.json",
            samples_path=root / "samples.json",
            fp_path=root / "fp.json",
            a4_path=root / "a4.json",
        )
        checks.append((rep["schema"] == SCHEMA, "schema"))
        checks.append((rep["current"] == "g2", "无 G2 证据 → 当前阶段是 g2"))
        checks.append(([key for key in PHASE_ORDER] == list(PHASE_ORDER), "阶段顺序固定"))
        checks.append((any("g2.bat" in a["cmd"] for a in rep["actions"]), "g2 动作含 g2.bat"))
        checks.append((rep["phases"]["sampling"]["done"] is False, "缺采样 → sampling 未完成"))
        checks.append((rep["phases"]["components"]["done"] is False, "组件未 verified → components 未完成"))
        checks.append((rep["phases"]["demo"]["state"] == "waiting", "前四项未完成 → demo 等待"))
        checks.append((rep["total_minutes"] > 0, "粗估分钟 > 0"))
        md = render(rep)
        checks.append(("NEXT_ACTION=g2" in md, "渲染含 NEXT_ACTION 标记"))
        checks.append(("现在做（g2）" in md, "渲染含当前阶段小节"))
        # 合成绿 G2 证据 → 当前阶段推进到 sampling
        gate = root / "g2_20261024_000000"
        gate.mkdir()
        steps = [
            {"key": "setup", "status": "pass", "marker": "RESULT=PASS"},
            {"key": "list", "status": "pass", "marker": "用例行数=27"},
            {"key": "batch", "status": "pass", "marker": "BATCH_RESULT=27/27"},
            {"key": "golden", "status": "pass", "marker": "GOLDEN_RESULT=28/28 PASS"},
            {"key": "vibe", "status": "pass", "marker": "VIBE_VERDICT=PASS"},
        ]
        (gate / "summary.json").write_text(json.dumps({"steps": steps, "exit_code": 0}), encoding="utf-8")
        rep2 = report(
            g2_dir=gate,
            plan_path=root / "plan.json",
            registry_path=root / "registry.json",
            samples_path=root / "samples.json",
            fp_path=root / "fp.json",
            a4_path=root / "a4.json",
        )
        checks.append((rep2["phases"]["g2"]["done"] is True, "绿 G2 证据 → g2 完成"))
        checks.append((rep2["current"] == "sampling", "g2 完成后当前阶段 → sampling"))
        checks.append((len(rep2["phases"]["sampling"]["actions"]) >= 1, "sampling 有具体动作（命令可粘）"))
        # 红 G2 证据 → 给分诊命令
        red = root / "g2_red"
        red.mkdir()
        bad = [dict(s) for s in steps]
        bad[2] = {"key": "batch", "status": "fail", "marker": "BATCH_RESULT=25/27"}
        (red / "summary.json").write_text(json.dumps({"steps": bad, "exit_code": 0}), encoding="utf-8")
        rep3 = report(
            g2_dir=red,
            plan_path=root / "plan.json",
            registry_path=root / "registry.json",
            samples_path=root / "samples.json",
            fp_path=root / "fp.json",
            a4_path=root / "a4.json",
        )
        checks.append((rep3["current"] == "g2", "红 G2 → 仍停在 g2"))
        checks.append((any("g2_triage" in a["cmd"] for a in rep3["actions"]), "红 G2 → 给分诊命令"))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    passed = sum(1 for ok, _name in checks if ok)
    for ok, name in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    print(f"NEXT_ACTION_SELFTEST={'PASS' if passed == len(checks) else 'FAIL'} {passed}/{len(checks)}")
    return 0 if passed == len(checks) else 1


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="next_action.py", description="从证据状态推出下一步人工作业")
    ap.add_argument("--g2-dir", default="", help="指定 G2 证据目录（默认取 gen/verify/g2_* 最新）")
    ap.add_argument("--plan", default=str(DEFAULT_PLAN), help="计划 JSON（默认 gen/verify/acceptance_plan.json）")
    ap.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="组件 registry")
    ap.add_argument("--samples", default=str(DEFAULT_SAMPLES), help="连接器采样表")
    ap.add_argument("--fp-samples", default=str(DEFAULT_FP), help="FP 控件采样表")
    ap.add_argument("--a4-path", default=str(DEFAULT_A4), help="A4 证据 JSON")
    ap.add_argument("--max", type=int, default=0, help="人读模式最多显示几件动作（0=全部）")
    ap.add_argument("--phase", default="", help="只看某个阶段（g2/sampling/components/a4/demo）")
    ap.add_argument("--json", action="store_true", help="stdout 打 JSON（标记走 stderr）")
    ap.add_argument("--selftest", action="store_true", help="离线自检（不读真实证据）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.selftest:
        return run_selftest()
    if args.phase and args.phase not in PHASE_ORDER:
        print(f"ERROR：--phase 只能是 {'/'.join(PHASE_ORDER)}", file=sys.stderr)
        return 2
    if args.max < 0:
        print("ERROR：--max 不能为负", file=sys.stderr)
        return 2
    try:
        rep = report(
            g2_dir=Path(args.g2_dir) if args.g2_dir else None,
            plan_path=Path(args.plan),
            registry_path=Path(args.registry),
            samples_path=Path(args.samples),
            fp_path=Path(args.fp_samples),
            a4_path=Path(args.a4_path),
        )
    except FileNotFoundError as exc:
        print(f"ERROR：找不到输入文件：{exc.filename}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"ERROR：JSON 解析失败：{exc}", file=sys.stderr)
        return 2

    if args.phase:
        rep = dict(rep)
        rep["current"] = args.phase if not rep["phases"][args.phase]["done"] else "done"
        rep["actions"] = rep["phases"][args.phase]["actions"]

    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        print(
            f"NEXT_ACTION={rep['current'] or 'done'} pending={len(rep['actions'])} rc=0",
            file=sys.stderr,
        )
        return 0

    sys.stdout.write(render(rep, max_actions=args.max))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
