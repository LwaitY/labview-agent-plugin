"""plan_assemble —— 把 `labview-plan/v1` 编译成「装配配方」（离线，零 COM）。

它**不生成 VI**，也**不宣布通过**；它回答三个问题：

1. 这份计划要装哪些组件实例、每个实例的组件 VI 在哪、连接器签名是什么；
2. 每个实例还缺什么证据（D-010 门禁 / D-016 连接器采样 / D-018 FP 控件采样）；
3. 按数据流该以什么顺序装、每条线接哪两个端子；缺口按"能解锁几个实例"排序。

判定只有两种：`READY`（所有实例门禁通过且连线可解析）或 `BLOCKED`（缺证据/连线非法）。
`READY` 也不等于"VI 跑通了"——真机验证仍归 G2（`docs/G2_RUNBOOK_zh.md`）。

用法：
    python -X utf8 tools/plan_assemble.py gen/verify/acceptance_plan.json
    python -X utf8 tools/plan_assemble.py plan.json --json --out gen/tmp/asm
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
SCRIPTS = REPO / "gen" / "scripts"
for _p in (str(TOOLS), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import console_out  # noqa: E402 - 统一控制台编码（GBK 下不崩）
import plan_validate  # noqa: E402
import samples as samples_mod  # noqa: E402

ASSEMBLY_SCHEMA = "assembly/1"
EXIT_READY = 0
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_PLAN = 4

REGISTRY_PATH = REPO / "components" / "registry.json"
SAMPLES_PATH = REPO / "components" / "samples.json"
FP_SAMPLES_PATH = REPO / "components" / "fp_samples.json"
DEFAULT_OUT = REPO / "gen" / "tmp" / "assembly"

_ERROR_TERM = "error"


class UsageError(Exception):
    """参数/文件层面的错误（rc=2）。"""


class PlanInvalid(Exception):
    """计划本身不合法（schema/语义，rc=4）：不该进入装配。"""

    def __init__(self, report: dict[str, Any]) -> None:
        super().__init__("计划不合法，先修 plan_validate 报告")
        self.report = report


def _load_components() -> Any:
    """按路径加载 `gen/scripts/components.py`（避免与仓库根 `components/` 命名空间包冲突）。"""
    path = SCRIPTS / "components.py"
    spec = importlib.util.spec_from_file_location("_lv_components", path)
    if spec is None or spec.loader is None:  # pragma: no cover - 环境异常
        raise UsageError(f"无法加载 {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_fp_samples() -> Any:
    if str(TOOLS) not in sys.path:  # pragma: no cover - 已在模块顶部插入
        sys.path.insert(0, str(TOOLS))
    import fp_samples  # noqa: PLC0415 - 延迟导入，避免测试期强依赖

    return fp_samples


def log(msg: str) -> None:
    print(f"[assembly] {msg}")


def _rel(path: Path | str) -> str:
    try:
        return Path(path).resolve().relative_to(REPO).as_posix()
    except Exception:  # noqa: BLE001 - 仅用于展示
        return str(path)


# --------------------------------------------------------------------------- 输入
def load_plan(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise UsageError(f"计划文件不存在：{path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise UsageError(f"计划不是合法 JSON：{exc}") from exc
    if not isinstance(doc, dict):
        raise UsageError("计划顶层必须是 JSON 对象")
    return doc


def load_json(path: Path, *, what: str) -> dict[str, Any]:
    if not path.is_file():
        raise UsageError(f"{what}不存在：{path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise UsageError(f"{what}不是合法 JSON：{exc}") from exc
    return doc if isinstance(doc, dict) else {}


def registry_entries(registry: dict[str, Any]) -> list[dict[str, Any]]:
    comps = registry.get("components")
    if isinstance(comps, list):
        return [c for c in comps if isinstance(c, dict)]
    if isinstance(comps, dict):
        return [c for c in comps.values() if isinstance(c, dict)]
    return []


def find_entry(registry: dict[str, Any], component_id: str) -> dict[str, Any] | None:
    for entry in registry_entries(registry):
        if entry.get("id") == component_id:
            return entry
    return None


# --------------------------------------------------------------------------- 端子/连线
def terminal_map(entry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for term in entry.get("terminals") or []:
        if isinstance(term, dict) and isinstance(term.get("name"), str):
            out[term["name"]] = term
    return out


def is_error_terminal(name: str) -> bool:
    return _ERROR_TERM in name.lower()


def parse_endpoint(text: Any) -> tuple[str, str] | None:
    """`"n1.error out"` → `("n1", "error out")`；解析不了返回 None。"""
    if not isinstance(text, str) or "." not in text:
        return None
    inst, _, term = text.partition(".")
    inst, term = inst.strip(), term.strip()
    if not inst or not term:
        return None
    return inst, term


def plan_nodes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """把 `components[]` 映射成实例节点（北星形态自带 instance；否则按数组顺序 n1..nN）。"""
    entries = [c for c in (plan.get("components") or []) if isinstance(c, dict)]
    nodes: list[dict[str, Any]] = []
    for index, comp in enumerate(entries, start=1):
        instance = comp.get("instance")
        if not isinstance(instance, str) or not instance.strip():
            instance = f"n{index}"
        nodes.append({"instance": instance, "component": comp})
    return nodes


# --------------------------------------------------------------------------- 证据检查
def connector_sample(samples_doc: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    """D-016：同签名且 `verified_at` 非空的连接器采样。"""
    signature = samples_mod.component_signature(entry)
    hits = samples_mod.find_exact(samples_doc, signature) if signature else []
    verified = [h for h in hits if h.get("verified_at")]
    sample = (verified or hits or [None])[0]
    return {
        "signature": signature,
        "status": "verified" if verified else ("unverified" if hits else "missing"),
        "sample": sample,
        "candidates": len(hits),
    }


def fp_requirements(entry: dict[str, Any]) -> list[tuple[str, str]]:
    """组件端子 ⇒ 需要的前面板对象：(canonical_kind, direction)。

    入端子是控件（input），出端子是指示器（output）；kind 必须先过 `samples.TYPE_MAP`
    归一（registry 写 `I32`/`VISA Refnum`，FP 采样表里是 `NumInt32`/`Refnum`）。
    """
    need: list[tuple[str, str]] = []
    for term in entry.get("terminals") or []:
        if not isinstance(term, dict):
            continue
        raw = term.get("type")
        if not isinstance(raw, str) or not raw.strip():
            continue
        kind = samples_mod.TYPE_MAP.get(raw.strip(), raw.strip())
        direction = "input" if term.get("dir") == "in" else "output"
        pair = (kind, direction)
        if pair not in need:
            need.append(pair)
    return need


def fp_status(fp_doc: dict[str, Any], kind: str, direction: str) -> dict[str, Any]:
    fp_samples = _load_fp_samples()
    entries = fp_samples.lookup(fp_doc, kind, direction)
    verified = [e for e in entries if e.get("verified_at")]
    return {
        "kind": kind,
        "direction": direction,
        "status": "verified" if verified else ("unverified" if entries else "missing"),
        "sample": (verified or entries or [None])[0],
    }


def default_gate(
    registry: dict[str, Any], component_id: str, samples_path: Path | None = None
) -> dict[str, Any]:
    """D-010 门禁（复用 `gen/scripts/components.py::gate`，不复制判定）。

    `samples_path` 必须与装配层读到的采样表一致：CLI 传合成采样表时，
    门禁若仍读仓库默认表，会给出与实际证据矛盾的结论。
    """
    if samples_path is None:
        return _load_components().gate(registry, component_id)
    return _load_components().gate(registry, component_id, samples_path=samples_path)


# --------------------------------------------------------------------------- 拓扑排序
def check_edge(
    registry: dict[str, Any], nodes: list[dict[str, Any]], raw: dict[str, Any]
) -> dict[str, Any]:
    """校验一条计划连线：端点可解析、实例存在、端子存在、方向正确。"""
    src = parse_endpoint(raw.get("from"))
    dst = parse_endpoint(raw.get("to"))
    base: dict[str, Any] = {"from": raw.get("from"), "to": raw.get("to")}
    if src is None or dst is None:
        return {**base, "kind": "unknown", "ok": False, "issue": "ENDPOINT_UNPARSABLE"}
    from_inst, from_term = src
    to_inst, to_term = dst
    kind = "error" if is_error_terminal(from_term) or is_error_terminal(to_term) else "data"
    base["kind"] = kind
    from_entry = _entry_of(registry, nodes, from_inst)
    to_entry = _entry_of(registry, nodes, to_inst)
    issue: str | None = None
    if from_entry is None:
        issue = f"UNKNOWN_INSTANCE:{from_inst}"
    elif to_entry is None:
        issue = f"UNKNOWN_INSTANCE:{to_inst}"
    elif from_term not in terminal_map(from_entry):
        issue = f"UNKNOWN_TERMINAL:{from_inst}.{from_term}"
    elif terminal_map(from_entry)[from_term].get("dir") != "out":
        issue = f"NOT_OUTPUT:{from_inst}.{from_term}"
    elif to_term not in terminal_map(to_entry):
        issue = f"UNKNOWN_TERMINAL:{to_inst}.{to_term}"
    elif terminal_map(to_entry)[to_term].get("dir") != "in":
        issue = f"NOT_INPUT:{to_inst}.{to_term}"
    return {
        **base,
        "from_instance": from_inst,
        "to_instance": to_inst,
        "kind": kind,
        "ok": issue is None,
        "issue": issue,
    }


def topological_order(
    instances: list[str], edges: list[dict[str, Any]], declared: list[str]
) -> tuple[list[str], bool]:
    """按数据边排序（错误线只作约束、不引入环）；返回 (order, has_cycle)。"""
    deps: dict[str, set[str]] = {inst: set() for inst in instances}
    for edge in edges:
        if edge["kind"] != "data" or not edge["ok"]:
            continue
        src, dst = edge["from_instance"], edge["to_instance"]
        if src in deps and dst in deps and src != dst:
            deps[dst].add(src)
    rank = {inst: i for i, inst in enumerate(declared)}
    order: list[str] = []
    pending = list(deps)
    while pending:
        ready = [inst for inst in pending if not (deps[inst] - set(order))]
        if not ready:
            return [], True
        ready.sort(key=lambda inst: (rank.get(inst, 0), inst))
        chosen = ready[0]
        order.append(chosen)
        pending.remove(chosen)
    return order, False


# --------------------------------------------------------------------------- 主算法
def build(
    plan: dict[str, Any],
    *,
    registry: dict[str, Any],
    samples_doc: dict[str, Any],
    fp_doc: dict[str, Any],
    root: Path = REPO,
    gate_fn: Any = None,
    plan_path: str = "<memory>",
    samples_path: Path | None = None,
) -> dict[str, Any]:
    if gate_fn is None or gate_fn is default_gate:
        # 显式传 default_gate 时也要绑定本次的采样表，否则会静默读仓库默认
        # components/samples.json（"传了 samples_path 却不生效"是真实踩过的坑）。
        def gate_fn(reg: dict[str, Any], cid: str) -> dict[str, Any]:  # noqa: F811
            return default_gate(reg, cid, samples_path)

    report = plan_validate.validate_plan(plan, registry)
    if not report["ok"]:
        raise PlanInvalid(report)

    nodes = plan_nodes(plan)
    if not nodes:
        raise PlanInvalid({**report, "issues": [{"code": "EMPTY_PLAN", "message": "components[] 为空"}]})

    node_reports: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    connector_gaps: dict[str, list[str]] = {}
    fp_gaps: dict[tuple[str, str], list[str]] = {}

    for node in nodes:
        instance = node["instance"]
        component_id = node["component"].get("id")
        entry = find_entry(registry, component_id) if isinstance(component_id, str) else None
        base = {
            "instance": instance,
            "id": component_id,
            "declared_order": node["component"].get("order"),
            "role": node["component"].get("role"),
        }
        if entry is None:
            problems = [f"UNKNOWN_COMPONENT：registry 里没有 id={component_id!r}"]
            node_reports.append(
                {**base, "gate": {"ok": False, "problems": problems}, "blockers": problems}
            )
            blockers.append({"instance": instance, "code": "UNKNOWN_COMPONENT", "message": problems[0]})
            continue

        gate = gate_fn(registry, entry["id"])
        sample = connector_sample(samples_doc, entry)
        fps = [fp_status(fp_doc, kind, direction) for (kind, direction) in fp_requirements(entry)]
        node_blockers: list[str] = list(gate.get("problems") or [])

        if sample["status"] != "verified":
            node_blockers.append(
                "SAMPLE_MISSING：连接器签名 {} 无 verified 采样（{}）".format(
                    sample["signature"], sample["status"]
                )
            )
            connector_gaps.setdefault(sample["signature"], []).append(instance)
        for fp in fps:
            if fp["status"] != "verified":
                if fp["status"] == "missing":
                    node_blockers.append(
                        f"FP_SAMPLE_MISSING：{fp['kind']}（{fp['direction']}）无 FP 控件采样"
                    )
                    fp_gaps.setdefault((fp["kind"], fp["direction"]), []).append(instance)
                else:
                    node_blockers.append(
                        f"FP_SAMPLE_UNVERIFIED：{fp['kind']}（{fp['direction']}）采样未 verified"
                    )

        node_reports.append(
            {
                **base,
                "name_zh": entry.get("name_zh"),
                "category": entry.get("category"),
                "vi_path": entry.get("vi_path"),
                "connector": entry.get("connector"),
                "verified": entry.get("verified"),
                "golden": entry.get("golden"),
                "signature": sample["signature"],
                "connector_sample": {k: v for k, v in sample.items() if k != "sample"},
                "fp": fps,
                "gate": gate,
                "blockers": node_blockers,
            }
        )
        for problem in gate.get("problems") or []:
            blockers.append(
                {
                    "instance": instance,
                    "code": problem.split("：")[0],
                    "message": problem,
                }
            )

    # 连线
    edges: list[dict[str, Any]] = []
    for raw in plan.get("wiring") or []:
        if not isinstance(raw, dict):
            continue
        edge = check_edge(registry, nodes, raw)
        edges.append(edge)
        if not edge["ok"]:
            blockers.append(
                {"instance": edge.get("from_instance"), "code": "INVALID_WIRING", "message": edge["issue"]}
            )

    instances = [node["instance"] for node in nodes]
    order, has_cycle = topological_order(instances, edges, instances)
    if has_cycle:
        blockers.append(
            {"instance": None, "code": "CYCLIC_DEPENDENCY", "message": "数据流有环，无法确定装配顺序"}
        )
        order = []

    step_of = {inst: index for index, inst in enumerate(order or instances, start=1)}
    for node_report in node_reports:
        node_report["step"] = step_of.get(node_report["instance"])

    next_actions = _next_actions(node_reports, connector_gaps, fp_gaps, order)
    path = ready_path(node_reports, connector_gaps, fp_gaps)
    verdict = "READY" if not blockers and not connector_gaps and not fp_gaps else "BLOCKED"

    return {
        "schema": ASSEMBLY_SCHEMA,
        "verdict": verdict,
        "plan_path": plan_path,
        "goal": plan.get("goal"),
        "intent": plan.get("intent"),
        "plan_format": report.get("plan_format"),
        "counts": {
            "nodes": len(node_reports),
            "ready_nodes": sum(1 for n in node_reports if not n["blockers"]),
            "edges": len(edges),
            "data_edges": sum(1 for e in edges if e["kind"] == "data"),
            "error_edges": sum(1 for e in edges if e["kind"] == "error"),
            "blockers": len(blockers),
            "connector_gaps": len(connector_gaps),
            "fp_gaps": len(fp_gaps),
        },
        "nodes": node_reports,
        "edges": edges,
        "order": order,
        "blockers": blockers,
        "gaps": {
            "connector": [
                {"signature": sig, "instances": sorted(set(insts))}
                for sig, insts in sorted(connector_gaps.items())
            ],
            "fp": [
                {"kind": kind, "direction": direction, "instances": sorted(set(insts))}
                for (kind, direction), insts in sorted(fp_gaps.items())
            ],
        },
        "next_actions": next_actions,
        "ready_path": path,
        "plan_report": {
            "warnings": len(report.get("warnings") or []),
            "blocked_justified": bool(report.get("blocked_justified")),
            "blocked_reasons": report.get("blocked_reasons") or [],
        },
    }


def _entry_of(
    registry: dict[str, Any], nodes: list[dict[str, Any]], instance: str
) -> dict[str, Any] | None:
    for node in nodes:
        if node["instance"] == instance:
            component_id = node["component"].get("id")
            return find_entry(registry, component_id) if isinstance(component_id, str) else None
    return None


def _next_actions(
    node_reports: list[dict[str, Any]],
    connector_gaps: dict[str, list[str]],
    fp_gaps: dict[tuple[str, str], list[str]],
    order: list[str],
) -> list[str]:
    actions: list[str] = []
    # 组件制作（按 id 聚合，一个组件一行）
    seen_components: set[str] = set()
    for node in node_reports:
        component_id = node["id"]
        if component_id in seen_components:
            continue
        codes = {problem.split("：")[0] for problem in node["blockers"]}
        if codes & {"NOT_VERIFIED", "NO_GOLDEN", "GOLDEN_MISSING", "MISSING_VI"}:
            seen_components.add(component_id)
            actions.append(
                f"组件 {component_id}：需在 LabVIEW 里做成 VI 并回填 golden/verified"
                f"（工单：tools/workorder.py --id {component_id}）"
            )
    # 证据缺口（聚合，按解锁实例数降序）
    for sig, insts in sorted(connector_gaps.items(), key=lambda kv: -len(kv[1])):
        actions.append(f"采连接器样本 {sig} → 解锁 {len(set(insts))} 个实例：{', '.join(sorted(set(insts)))}")
    for (kind, direction), insts in sorted(fp_gaps.items(), key=lambda kv: -len(kv[1])):
        actions.append(
            f"采 FP 控件样本 {kind}/{direction} → 解锁 {len(set(insts))} 个实例：{', '.join(sorted(set(insts)))}"
        )
    if order:
        actions.append("装配顺序：" + " → ".join(order))
    # 去重保序
    seen: set[str] = set()
    unique: list[str] = []
    for action in actions:
        if action not in seen:
            seen.add(action)
            unique.append(action)
    return unique


def ready_path(
    node_reports: list[dict[str, Any]],
    connector_gaps: dict[str, list[str]],
    fp_gaps: dict[tuple[str, str], list[str]],
) -> dict[str, Any]:
    """要 READY 的最短人工动作清单：去重后的最小动作集（只列事实，不宣布通过）。"""
    components: list[dict[str, Any]] = []
    seen_components: set[str] = set()
    unknown_instances: list[str] = []
    for node in node_reports:
        codes = {problem.split("：")[0] for problem in node["blockers"]}
        if "UNKNOWN_COMPONENT" in codes:
            if node["instance"] not in unknown_instances:
                unknown_instances.append(node["instance"])
    for node in node_reports:
        component_id = node["id"]
        if not isinstance(component_id, str) or component_id in seen_components:
            continue
        codes = {problem.split("：")[0] for problem in node["blockers"]}
        if not codes & {"NOT_VERIFIED", "NO_GOLDEN", "GOLDEN_MISSING", "MISSING_VI"}:
            continue
        seen_components.add(component_id)
        components.append(
            {
                "id": component_id,
                "name_zh": node.get("name_zh"),
                "vi_path": node.get("vi_path"),
                "instances": sorted(
                    {n["instance"] for n in node_reports if n.get("id") == component_id}
                ),
                "missing_vi": "MISSING_VI" in codes,
                "missing_golden": bool(codes & {"NO_GOLDEN", "GOLDEN_MISSING"}),
                "not_verified": "NOT_VERIFIED" in codes,
                "workorder": f"tools/workorder.py --id {component_id}",
            }
        )

    fp_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for node in node_reports:
        for fp in node.get("fp") or []:
            if fp["status"] == "verified":
                continue
            key = (fp["kind"], fp["direction"])
            bucket = fp_by_key.setdefault(
                key,
                {"kind": fp["kind"], "direction": fp["direction"], "status": fp["status"], "instances": set()},
            )
            if fp["status"] == "missing":
                bucket["status"] = "missing"
            bucket["instances"].add(node["instance"])
    for (kind, direction), insts in fp_gaps.items():
        bucket = fp_by_key.setdefault(
            (kind, direction),
            {"kind": kind, "direction": direction, "status": "missing", "instances": set()},
        )
        bucket["instances"].update(insts)
    fp_samples = [
        {**bucket, "instances": sorted(bucket["instances"])}
        for _, bucket in sorted(fp_by_key.items(), key=lambda kv: (-len(kv[1]["instances"]), kv[0]))
    ]
    connector_samples = [
        {"signature": sig, "instances": sorted(set(insts))}
        for sig, insts in sorted(connector_gaps.items(), key=lambda kv: (-len(set(kv[1])), kv[0]))
    ]

    steps: list[str] = []
    for item in connector_samples:
        steps.append(
            f"采连接器样本 {item['signature']}（解锁 {len(item['instances'])} 实例："
            f"{', '.join(item['instances'])}）"
        )
    for item in fp_samples:
        label = "缺样本" if item["status"] == "missing" else "样本未 verified"
        steps.append(
            f"FP 控件 {item['kind']}/{item['direction']}：{label}（解锁 {len(item['instances'])} 实例："
            f"{', '.join(item['instances'])}）"
        )
    for item in components:
        steps.append(f"造组件 VI {item['id']}（{item['workorder']}）")

    counts = {
        "components": len(components),
        "connector_samples": len(connector_samples),
        "fp_samples": len(fp_samples),
        "unknown_instances": len(unknown_instances),
        "total": len(components) + len(connector_samples) + len(fp_samples),
    }
    return {
        "counts": counts,
        "components": components,
        "connector_samples": connector_samples,
        "fp_samples": fp_samples,
        "unknown_instances": unknown_instances,
        "steps": steps,
    }


# --------------------------------------------------------------------------- 渲染
def render(report: dict[str, Any]) -> str:
    counts = report["counts"]
    lines = [
        f"[assembly] 计划：{report['plan_path']}（格式 {report.get('plan_format') or 'unknown'}）",
        f"[assembly] 目标：{report.get('goal') or '—'}",
        f"[assembly] 节点 {counts['nodes']}（门禁就绪 {counts['ready_nodes']}）"
        f"｜连线 {counts['edges']}（数据 {counts['data_edges']} / 错误 {counts['error_edges']}）"
        f"｜阻塞 {counts['blockers']}",
    ]
    if report["order"]:
        lines.append("[assembly] 装配顺序：" + " → ".join(report["order"]))
    lines.append("[assembly] 实例：")
    for node in report["nodes"]:
        head = f"  {node.get('step')}. {node['instance']} = {node['id']}（{node.get('name_zh') or '—'}）"
        lines.append(head)
        if node.get("vi_path"):
            lines.append(f"     组件 VI：{node['vi_path']}｜连接器 {node.get('connector')}")
        if node.get("signature"):
            lines.append(
                f"     连接器采样：{node['connector_sample']['status']}｜签名 {node['signature']}"
            )
        for fp in node.get("fp") or []:
            lines.append(f"     FP 采样：{fp['kind']}/{fp['direction']} → {fp['status']}")
        for problem in node.get("blockers") or []:
            lines.append(f"     ⛔ {problem}")
    bad_edges = [e for e in report["edges"] if not e["ok"]]
    if bad_edges:
        lines.append("[assembly] 连线问题：")
        for edge in bad_edges:
            lines.append(f"  - {edge['from']} → {edge['to']}：{edge['issue']}")
    if report["gaps"]["connector"] or report["gaps"]["fp"]:
        lines.append("[assembly] 证据缺口（按解锁实例数排序）：")
        for gap in report["gaps"]["connector"]:
            lines.append(
                f"  - 连接器 {gap['signature']}（{len(gap['instances'])} 个实例：{', '.join(gap['instances'])}）"
            )
        for gap in report["gaps"]["fp"]:
            lines.append(
                f"  - FP 控件 {gap['kind']}/{gap['direction']}"
                f"（{len(gap['instances'])} 个实例：{', '.join(gap['instances'])}）"
            )
    if report["plan_report"]["blocked_reasons"]:
        lines.append(
            f"[assembly] 计划侧阻塞理由 {len(report['plan_report']['blocked_reasons'])} 条"
            "（由 plan_validate 给出，见 --json）"
        )
    path = report.get("ready_path") or {}
    path_counts = path.get("counts") or {}
    if path_counts.get("total"):
        lines.append(
            "[assembly] 到 READY 还差 {total} 个人工动作：组件 VI {components}"
            " / 连接器采样 {connector_samples} / FP 采样 {fp_samples}（明细见 --json ready_path）".format(
                **path_counts
            )
        )
    if path_counts.get("unknown_instances"):
        lines.append(
            f"[assembly] 另有 {path_counts['unknown_instances']} 个实例引用了 registry 里不存在的组件"
            "（先修计划，不进动作清单）"
        )
    if report["next_actions"]:
        lines.append("[assembly] 下一步：")
        lines.extend(f"  - {action}" for action in report["next_actions"])
    lines.append(
        f"[assembly] 结果：{report['verdict']}（READY 只表示配方齐全，真机验证仍归 G2）"
    )
    lines.append(
        f"ASSEMBLY={report['verdict']} nodes={counts['nodes']} edges={counts['edges']} "
        f"blockers={counts['blockers']} gaps={counts['connector_gaps'] + counts['fp_gaps']}"
    )
    return "\n".join(lines)


def write_outputs(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "assembly.json"
    md_path = out_dir / "ASSEMBLY.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text("# 装配配方（由 `tools/plan_assemble.py` 生成）\n\n```text\n" + render(report) + "\n```\n", encoding="utf-8")
    return json_path, md_path


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plan_assemble",
        description="把 labview-plan/v1 编译成装配配方（离线；只判证据齐不齐，不宣布通过）",
    )
    parser.add_argument("plan", nargs="?", help="计划 JSON 路径（labview-plan/v1）")
    parser.add_argument("--registry", default=str(REGISTRY_PATH), help="registry.json 路径")
    parser.add_argument("--samples", default=str(SAMPLES_PATH), help="连接器采样表路径")
    parser.add_argument("--fp-samples", default=str(FP_SAMPLES_PATH), help="FP 控件采样表路径")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出目录（assembly.json/ASSEMBLY.md）")
    parser.add_argument("--json", action="store_true", help="stdout 只输出 JSON")
    parser.add_argument("--quiet", action="store_true", help="不打印人读报告")
    parser.add_argument("--no-write", action="store_true", help="只算不落盘")
    return parser


def main(argv: list[str] | None = None) -> int:
    console_out.configure()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.plan:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        plan = load_plan(Path(args.plan))
        registry = load_json(Path(args.registry), what="registry")
        samples_doc = load_json(Path(args.samples), what="连接器采样表")
        fp_doc = load_json(Path(args.fp_samples), what="FP 控件采样表")
        report = build(
            plan,
            registry=registry,
            samples_doc=samples_doc,
            fp_doc=fp_doc,
            root=Path(args.registry).resolve().parents[1],
            plan_path=_rel(Path(args.plan)),
            samples_path=Path(args.samples),
        )
    except PlanInvalid as exc:
        detail = exc.report
        if args.json:
            print(json.dumps({"schema": ASSEMBLY_SCHEMA, "verdict": "PLAN_INVALID", "plan_report": detail}, ensure_ascii=False, indent=2))
        else:
            print(plan_validate.render_text(detail, args.plan), file=sys.stderr)
            print("ASSEMBLY=PLAN_INVALID", file=sys.stderr)
        return EXIT_PLAN
    except UsageError as exc:
        print(f"ERROR: {exc}（rc={EXIT_USAGE}）", file=sys.stderr)
        return EXIT_USAGE

    if not args.no_write:
        json_path, md_path = write_outputs(report, Path(args.out))
        log(f"产物：{_rel(json_path)} / {_rel(md_path)}")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif not args.quiet:
        print(render(report))
    return EXIT_READY if report["verdict"] == "READY" else EXIT_BLOCKED


if __name__ == "__main__":
    raise SystemExit(main())
