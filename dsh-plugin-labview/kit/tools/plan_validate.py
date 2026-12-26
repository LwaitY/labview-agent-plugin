"""计划 JSON 校验器：LLM 编排契约的本地裁决器（M4；零 COM / 零网络）。

职责：只判断「计划是否合法」，不生成 VI、不调用 LabVIEW、不改 registry。
LLM 只能输出受 `PLAN_SCHEMA` 约束的计划 JSON，本工具按 registry 做语义校验。

退出码：
  0  合法（非 strict；或 strict 且 D-010 门禁全过）
  2  用法 / IO / JSON 解析错误
  3  schema 非法（结构问题）
  4  语义问题（UNKNOWN_COMPONENT / UNWIRED_TERMINAL / TYPE_MISMATCH /
     CYCLIC_DEPENDENCY / SELF_CLAIMED_PASS 及扩展码；strict 下含门禁问题）

用法：
  python -X utf8 tools/plan_validate.py gen/tmp/plan.json
  python -X utf8 tools/plan_validate.py gen/tmp/plan.json --json --strict
  python -X utf8 tools/plan_validate.py --print-schema
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import jsonschema

REPO = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = REPO / "components" / "registry.json"

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_SCHEMA = 3
EXIT_SEMANTIC = 4

#: 数值类型之间允许 LV 隐式强转（I32/U32/U16/DBL）；其它类型必须精确匹配。
NUMERIC_TYPES = frozenset({"I32", "U32", "U16", "DBL"})
#: 计划里不得自称「已通过/已验证」的 verdict 值。
PASS_VERDICTS = frozenset({"PASS", "VERIFIED", "OK", "DONE", "SUCCESS", "RUNNABLE", "GREEN"})
#: 唯一允许的 verdict 值（其余 → UNKNOWN_VERDICT；PASS/VERIFIED 类 → SELF_CLAIMED_PASS）。
#: 大写四个值来自 northstar_orchestrate（task-25）：它永远不输出 PASS，只能到 NEEDS_G2_VERIFY。
ALLOWED_VERDICTS = frozenset(
    {
        "plan_only",
        "blocked",
        "needs_human",
        "draft",
        "BLOCKED_LV",
        "BLOCKED_COMPONENTS",
        "NEEDS_G2_VERIFY",
        "NOT_UNDERSTOOD",
    }
)

#: 扩展码（任务要求的 5 个核心码之外的补充，报告里有说明）。
CODE_UNWIRED_TERMINAL = "UNWIRED_TERMINAL"
CODE_TYPE_MISMATCH = "TYPE_MISMATCH"
CODE_UNKNOWN_TERMINAL = "UNKNOWN_TERMINAL"
CODE_DUPLICATE_INSTANCE = "DUPLICATE_INSTANCE"
CODE_INVALID_WIRING = "INVALID_WIRING"
CODE_UNKNOWN_VERDICT = "UNKNOWN_VERDICT"
CODE_GATE_BLOCKED = "GATE_BLOCKED"
CODE_BLOCKED_COMPONENT = "BLOCKED_COMPONENT"
CODE_SELF_CLAIMED_BLOCK = "SELF_CLAIMED_BLOCK"

#: 可降级码（D-015 §2）：`verdict=blocked` 且阻塞理由被 registry 证明时降为 warning。
DOWNGRADABLE_CODES = frozenset(
    {CODE_UNWIRED_TERMINAL, CODE_TYPE_MISMATCH, CODE_INVALID_WIRING}
)

#: 码表（`--catalog` / `--list-codes` 输出；severity=error 的码默认阻断生成）。
CODE_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("UNKNOWN_COMPONENT", "error", "组件 id 不在 components/registry.json（禁止编造）"),
    ("UNWIRED_TERMINAL", "error", "必连输入（required 且无 default）没有 args/values/连线"),
    ("TYPE_MISMATCH", "error", "字面量类型不符、连线方向错或类型不兼容"),
    ("CYCLIC_DEPENDENCY", "error", "wiring 数据流有环"),
    ("SELF_CLAIMED_PASS", "error", "计划自称通过（PASS 类 verdict / verified=true / 自带 golden）"),
    (
        "SELF_CLAIMED_BLOCK",
        "error",
        "计划自称 blocked，但 registry 证明所有被引用组件都已 verified + 有 golden（自证阻塞）",
    ),
    ("UNKNOWN_TERMINAL", "error", "引用/连线了组件上不存在的端子名"),
    ("DUPLICATE_INSTANCE", "error", "多实例未显式命名或命名重复"),
    ("INVALID_WIRING", "error", "端点缺 '.'、实例未声明、北星 node 无法映射、terminal=null"),
    ("UNKNOWN_VERDICT", "error", "verdict 不在允许词表"),
    ("GATE_BLOCKED", "error", "仅 --strict：D-010 双门禁未过（NOT_VERIFIED/NO_GOLDEN/GOLDEN_MISSING/MISSING_RUNTIME）"),
    ("BLOCKED_COMPONENT", "error", "仅 --strict：计划 missing 非空（缺口未补不许生成）"),
)
#: 可在 blocked 合法计划里降级为 warning 的码（同一码在其它计划里仍是 error）。
CODE_CATALOG_DOWNGRADABLE = (
    ("UNWIRED_TERMINAL", "blocked 计划且该组件未验证/无 golden 时可降为 warning"),
    ("TYPE_MISMATCH", "blocked 计划且组件未验证/无 golden 时可降为 warning"),
    ("INVALID_WIRING", "blocked 计划且缺口可被 registry/missing 证明时可降为 warning"),
)

COMPONENT_ITEM_SCHEMA: dict[str, Any] = {
    "oneOf": [
        {"type": "string", "minLength": 1, "description": "单实例简写：直接写组件 id"},
        {
            "type": "object",
            "required": ["id"],
            "additionalProperties": False,
            "properties": {
                "id": {"type": "string", "minLength": 1},
                "instance": {"type": "string", "minLength": 1},
                "args": {"type": "object"},
                "depends_on": {"type": "array", "items": {"type": "string"}},
                "verified": {"type": ["boolean", "null"]},
                "golden": {"type": ["string", "null"]},
                # --- northstar_orchestrate（task-25）兼容字段：只做展示/审计，不改变校验结论 ---
                "role": {"type": "string"},
                "category": {"type": "string"},
                "order": {"type": "integer"},
                "gate_status": {"type": "string"},
                "blockers": {"type": "array", "items": {"type": "string"}},
            },
        },
    ]
}

WIRING_ITEM_SCHEMA: dict[str, Any] = {
    "oneOf": [
        {
            "type": "object",
            "required": ["from", "to"],
            "additionalProperties": False,
            "properties": {
                "from": {"type": "string", "minLength": 3},
                "to": {"type": "string", "minLength": 3},
            },
        },
        {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
        {
            # northstar 形式：{from:{node,terminal}, to:{node,terminal}, kind, status, note}
            "type": "object",
            "required": ["from", "to"],
            "additionalProperties": False,
            "properties": {
                "from": {
                    "type": "object",
                    "required": ["node"],
                    "additionalProperties": False,
                    "properties": {
                        "node": {"type": "string"},
                        "terminal": {"type": ["string", "null"]},
                        "type": {"type": ["string", "null"]},
                    },
                },
                "to": {
                    "type": "object",
                    "required": ["node"],
                    "additionalProperties": False,
                    "properties": {
                        "node": {"type": "string"},
                        "terminal": {"type": ["string", "null"]},
                        "type": {"type": ["string", "null"]},
                    },
                },
                "kind": {"type": "string"},
                "status": {"type": "string"},
                "note": {"type": "string"},
            },
        },
    ]
}

MISSING_ITEM_SCHEMA: dict[str, Any] = {
    "oneOf": [
        {"type": "string", "minLength": 1},
        {
            "type": "object",
            "required": ["component"],
            "additionalProperties": False,
            "properties": {
                "component": {"type": "string", "minLength": 1},
                "reason": {"type": "string"},
                "blocked_by": {"type": "string"},
            },
        },
        {
            # northstar 形式：{id, in_registry, kind, reason}
            "type": "object",
            "required": ["id"],
            "additionalProperties": False,
            "properties": {
                "id": {"type": "string", "minLength": 1},
                "in_registry": {"type": "boolean"},
                "kind": {"type": "string"},
                "reason": {"type": "string"},
            },
        },
    ]
}

PLAN_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "labview-plan/v1",
    "type": "object",
    "required": ["req", "components", "verdict"],
    "additionalProperties": False,
    "properties": {
        "schema_version": {"type": "integer", "minimum": 1},
        "req": {"type": "string", "minLength": 1},
        "goal": {"type": "string"},
        "intent": {"type": ["string", "object"]},
        "components": {"type": "array", "minItems": 1, "items": COMPONENT_ITEM_SCHEMA},
        "wiring": {"type": "array", "items": WIRING_ITEM_SCHEMA},
        "values": {"type": "object"},
        "tests": {"type": "array", "items": {"type": "object"}},
        "missing": {"type": "array", "items": MISSING_ITEM_SCHEMA},
        "verdict": {"type": "string", "minLength": 1},
        "next_actions": {"type": "array", "items": {"type": "string"}},
        "verified": {"type": ["boolean", "null"]},
        "golden": {"type": ["string", "null"]},
        "pass": {"type": ["boolean", "null"]},
        "source": {"type": "string"},
        # --- northstar_orchestrate（task-25）兼容字段 ---
        "req_normalized": {"type": "string"},
        "lv_required": {"type": ["boolean", "null"]},
        "labview": {"type": "object"},
        "gates": {"type": "object"},
        "exit_code": {"type": ["integer", "null"]},
        "notes": {"type": ["string", "array"], "items": {"type": "string"}},
    },
}


class PlanError(ValueError):
    """输入/用法错误（映射到 rc=2）。"""


def _issue(
    code: str,
    message: str,
    *,
    component: str | None = None,
    instance: str | None = None,
    terminal: str | None = None,
    severity: str = "error",
) -> dict[str, Any]:
    item: dict[str, Any] = {"code": code, "message": message, "severity": severity}
    if component is not None:
        item["component"] = component
    if instance is not None:
        item["instance"] = instance
    if terminal is not None:
        item["terminal"] = terminal
    return item


def load_json(path: str | Path) -> Any:
    """读 JSON 文件；缺失/非法 → PlanError（rc=2）。"""
    target = Path(path)
    if not target.is_file():
        raise PlanError(f"文件不存在：{target}")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise PlanError(f"读取失败：{target}（{exc}）") from exc
    except json.JSONDecodeError as exc:
        raise PlanError(f"JSON 解析失败：{target} 第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}") from exc


def load_registry(path: str | Path = DEFAULT_REGISTRY) -> dict[str, Any]:
    """读 components/registry.json；结构缺失 → PlanError。"""
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("components"), list):
        raise PlanError(f"registry 结构非法（缺 components 数组）：{path}")
    return data


def registry_index(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        comp["id"]: comp
        for comp in registry.get("components", [])
        if isinstance(comp, dict) and isinstance(comp.get("id"), str)
    }


def terminal_map(component: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for term in component.get("terminals", []):
        if isinstance(term, dict) and isinstance(term.get("name"), str):
            result[term["name"]] = term
    return result


def python_value_matches(value: Any, lv_type: str) -> bool:
    """字面量是否匹配 registry 的 LabVIEW 类型（保守规则，见 references/plan-schema.md）。"""
    if isinstance(value, bool):
        return lv_type == "Bool"
    if lv_type in {"String", "Path", "VISA Refnum"}:
        return isinstance(value, str)
    if lv_type == "I32":
        return isinstance(value, int) and -(2**31) <= value < 2**31
    if lv_type == "U32":
        return isinstance(value, int) and 0 <= value < 2**32
    if lv_type == "U16":
        return isinstance(value, int) and 0 <= value < 2**16
    if lv_type == "DBL":
        return isinstance(value, (int, float))
    if lv_type == "Bool":
        return isinstance(value, bool)
    if lv_type == "Timestamp":
        return isinstance(value, (int, float, str))
    if lv_type == "Error Cluster":
        return isinstance(value, dict)
    if lv_type == "String Array":
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    if lv_type == "I32 Array":
        return (
            isinstance(value, list)
            and all(isinstance(item, int) and not isinstance(item, bool) for item in value)
        )
    if lv_type == "Dbl Array":
        return isinstance(value, list)
    if lv_type == "Cluster":
        return isinstance(value, dict)
    return False


def type_compatible(source_type: str, sink_type: str) -> bool:
    """端子到端子的类型兼容（sender → receiver）。"""
    if source_type == sink_type:
        return True
    if source_type in NUMERIC_TYPES and sink_type in NUMERIC_TYPES:
        return True
    # 字符串可以喂给 Path 输入（GUI 里路径控件接受字符串常量），反向不行。
    return sink_type == "Path" and source_type == "String"


def split_endpoint(endpoint: str) -> tuple[str, str]:
    """拆分 `instance.terminal`：instance 不允许含点，terminal 可含空格。"""
    head, sep, tail = endpoint.rpartition(".")
    if not sep or not head or not tail:
        raise PlanError(f"连线端点格式非法（应为 instance.terminal）：{endpoint!r}")
    return head, tail


def _occurrences(entries: list[Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in entries:
        ident = entry if isinstance(entry, str) else entry.get("id")
        if isinstance(ident, str):
            counts[ident] = counts.get(ident, 0) + 1
    return counts


def normalize_components(
    entries: list[Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """把 components[] 归一化为实例列表；返回 (instances, issues)。"""
    issues: list[dict[str, Any]] = []
    counts = _occurrences(entries)
    seen_instances: set[str] = set()
    instances: list[dict[str, Any]] = []
    for index, entry in enumerate(entries):
        if isinstance(entry, str):
            ident, explicit, args = entry, None, {}
            if counts.get(ident, 0) > 1:
                issues.append(
                    _issue(
                        CODE_DUPLICATE_INSTANCE,
                        f"组件 {ident!r} 出现 {counts[ident]} 次：多实例必须写对象并给 instance",
                        component=ident,
                    )
                )
                continue
        else:
            ident = entry.get("id")
            explicit = entry.get("instance")
            args = entry.get("args") or {}
        if not isinstance(ident, str) or not ident:
            issues.append(_issue("UNKNOWN_COMPONENT", f"components[{index}] 缺少合法 id"))
            continue
        if explicit is not None:
            instance = explicit
        elif counts.get(ident, 0) > 1:
            instance = f"{ident}#{index + 1}"
        else:
            instance = ident
        if instance in seen_instances:
            issues.append(
                _issue(
                    CODE_DUPLICATE_INSTANCE,
                    f"实例名重复：{instance!r}（多实例必须显式给 instance）",
                    component=ident,
                    instance=instance,
                )
            )
            continue
        seen_instances.add(instance)
        if isinstance(entry, dict) and explicit is None and counts.get(ident, 0) > 1:
            issues.append(
                _issue(
                    CODE_DUPLICATE_INSTANCE,
                    f"组件 {ident!r} 出现 {counts[ident]} 次但未给 instance，无法唯一定位连线",
                    component=ident,
                )
            )
        instances.append({"instance": instance, "component": ident, "args": args})
    return instances, issues


def _node_instance(node: Any, instances: list[dict[str, Any]]) -> str:
    """北星 wiring.node（n1..nN）→ 实例名：同号 order 的实例；无法映射则原样返回（交给未声明实例检查）。"""
    if not isinstance(node, str) or not node:
        raise PlanError(f"连线 node 必须是字符串：{node!r}")
    if node in {item["instance"] for item in instances}:
        return node
    if node[:1] == "n" and node[1:].isdigit():
        position = int(node[1:])
        if 1 <= position <= len(instances):
            return instances[position - 1]["instance"]
    return node


def _wiring_endpoints(
    edge: Any, instances: list[dict[str, Any]], index: int
) -> tuple[str, str]:
    if isinstance(edge, dict) and isinstance(edge.get("from"), dict) and isinstance(
        edge.get("to"), dict
    ):
        src, dst = edge["from"], edge["to"]
        src_terminal, dst_terminal = src.get("terminal"), dst.get("terminal")
        status = edge.get("status") or "unknown"
        note = edge.get("note") or ""
        if src_terminal is None or dst_terminal is None:
            raise PlanError(
                f"wiring[{index}] 端点未解析（status={status}）：{note or 'from/to.terminal 为空'}"
            )
        if not isinstance(src_terminal, str) or not isinstance(dst_terminal, str):
            raise PlanError(f"wiring[{index}] 北星端点 terminal 必须是字符串：{edge!r}")
        return (
            f"{_node_instance(src.get('node'), instances)}.{src_terminal}",
            f"{_node_instance(dst.get('node'), instances)}.{dst_terminal}",
        )
    if isinstance(edge, dict):
        src, dst = edge.get("from"), edge.get("to")
    elif isinstance(edge, list) and len(edge) == 2:
        src, dst = edge
    else:
        raise PlanError(f"wiring[{index}] 结构非法：{edge!r}")
    if not isinstance(src, str) or not isinstance(dst, str):
        raise PlanError(f"wiring[{index}] 端点必须是字符串：{edge!r}")
    return src, dst


def normalize_wiring(
    wiring: list[Any], instances: list[dict[str, Any]]
) -> tuple[list[tuple[str, str]], list[dict[str, Any]]]:
    """归一化 wiring[]：字符串端点 / [src, dst] / northstar 的 {from:{node,terminal}}。

    返回 (edges, issues)；结构非法的条目记 INVALID_WIRING 而不是抛异常（保证 CLI 退出码契约）。
    """
    edges: list[tuple[str, str]] = []
    issues: list[dict[str, Any]] = []
    for index, edge in enumerate(wiring or []):
        try:
            edges.append(_wiring_endpoints(edge, instances, index))
        except PlanError as exc:
            issues.append(_issue(CODE_INVALID_WIRING, str(exc)))
    return edges, issues


def _cycle_path(adjacency: dict[str, list[str]]) -> list[str] | None:
    """DFS 找环，返回首尾相同的路径（无环 → None）。"""
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in adjacency.get(node, []):
            if state.get(nxt, 0) == 0:
                found = visit(nxt)
                if found:
                    return found
            elif state.get(nxt) == 1:
                start = stack.index(nxt)
                return [*stack[start:], nxt]
        stack.pop()
        state[node] = 2
        return None

    for node in list(adjacency):
        if state.get(node, 0) == 0:
            found = visit(node)
            if found:
                return found
    return None


def _check_literal(
    instance: str,
    component_id: str,
    terminal_name: str,
    value: Any,
    terms: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    term = terms.get(terminal_name)
    if term is None:
        issues.append(
            _issue(
                CODE_UNKNOWN_TERMINAL,
                f"组件 {component_id!r} 没有端子 {terminal_name!r}",
                component=component_id,
                instance=instance,
                terminal=terminal_name,
            )
        )
        return issues
    if term.get("dir") != "in":
        issues.append(
            _issue(
                "TYPE_MISMATCH",
                f"端子 {terminal_name!r} 是输出端子，不能写字面量",
                component=component_id,
                instance=instance,
                terminal=terminal_name,
            )
        )
        return issues
    if not python_value_matches(value, str(term.get("type"))):
        issues.append(
            _issue(
                "TYPE_MISMATCH",
                f"字面量类型不符：terminal={terminal_name!r} type={term.get('type')!r} "
                f"value={value!r}",
                component=component_id,
                instance=instance,
                terminal=terminal_name,
            )
        )
    return issues


def _strict_gate_issues(
    registry: dict[str, Any], components: list[str]
) -> list[dict[str, Any]]:
    """strict 模式：镜像 D-010 双门禁（verified is True + golden 非空文件 + VI 存在）。"""
    index = registry_index(registry)
    issues: list[dict[str, Any]] = []
    for component_id in components:
        comp = index.get(component_id)
        if comp is None:
            continue  # UNKNOWN_COMPONENT 已在语义阶段报告
        problems: list[str] = []
        if comp.get("verified") is not True:
            problems.append(f"NOT_VERIFIED（verified={comp.get('verified')!r}）")
        golden = comp.get("golden")
        if not (isinstance(golden, str) and golden.strip()):
            problems.append(f"NO_GOLDEN（golden={golden!r}）")
        elif not (REPO / golden).is_file():
            problems.append(f"GOLDEN_MISSING（{golden}）")
        vi_path = comp.get("vi_path")
        if not isinstance(vi_path, str) or not (REPO / vi_path).is_file():
            problems.append(f"MISSING_RUNTIME（{vi_path}）")
        if problems:
            issues.append(
                _issue(
                    CODE_GATE_BLOCKED,
                    f"strict 门禁未过：{component_id} → " + "；".join(problems),
                    component=component_id,
                )
            )
    return issues


def _registry_gap(comp: dict[str, Any] | None) -> str | None:
    """registry 能否证明某组件「不可生成」：返回缺口说明；None = 已就绪（verified+golden+VI 齐）。"""
    if comp is None:
        return None
    component_id = str(comp.get("id"))
    if comp.get("verified") is not True:
        return f"NOT_VERIFIED: {component_id}（registry verified={comp.get('verified')!r}）"
    golden = comp.get("golden")
    if not (isinstance(golden, str) and golden.strip()):
        return f"NO_GOLDEN: {component_id}（registry golden=null）"
    if not (REPO / golden).is_file():
        return f"GOLDEN_MISSING: {component_id}（{golden}）"
    vi_path = comp.get("vi_path")
    if not isinstance(vi_path, str) or not (REPO / vi_path).is_file():
        return f"MISSING_RUNTIME: {component_id}（VI 不在：{vi_path}）"
    return None


def _missing_ids(plan: dict[str, Any]) -> list[str]:
    """计划声明的缺口 id；跳过 `kind=args`（那是"参数待填"，走 UNWIRED_TERMINAL，不是组件缺口）。"""
    ids: list[str] = []
    for entry in plan.get("missing") or []:
        if isinstance(entry, str):
            ids.append(entry)
        elif isinstance(entry, dict):
            if str(entry.get("kind") or "").strip().lower() == "args":
                continue
            ident = entry.get("component") or entry.get("id")
            if isinstance(ident, str) and ident:
                ids.append(ident)
    return ids


def _apply_blocked_legalization(
    plan: dict[str, Any],
    registry: dict[str, Any],
    instances: list[dict[str, Any]],
    issues: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool, list[str]]:
    """D-015 §2/§3：`verdict=blocked` 的计划，若缺口能被 registry 证明则合法（降级 + rc=0）。

    返回 (errors, warnings, blocked_justified, blocked_reasons)。
    """
    index = registry_index(registry)
    referenced: list[str] = []
    reasons: list[str] = []
    for item in instances:
        comp = index.get(item["component"])
        if comp is None:
            continue  # 未知组件走 UNKNOWN_COMPONENT（error，不因 blocked 豁免）
        referenced.append(item["component"])
        gap = _registry_gap(comp)
        if gap:
            reasons.append(gap)
    for component_id in _missing_ids(plan):
        comp = index.get(component_id)
        if comp is None:
            reasons.append(f"MISSING_COMPONENT: {component_id}（registry 无此 id，计划已声明缺口）")
            continue
        gap = _registry_gap(comp)
        if gap:
            reasons.append(gap)
    reasons = list(dict.fromkeys(reasons))

    verdict = str(plan.get("verdict") or "").strip()
    blocked_justified = verdict == "blocked" and bool(reasons)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for issue in issues:
        if blocked_justified and issue["code"] in DOWNGRADABLE_CODES:
            warnings.append({**issue, "severity": "warning"})
        else:
            errors.append(issue)

    if verdict == "blocked" and referenced and not reasons:
        errors.append(
            _issue(
                CODE_SELF_CLAIMED_BLOCK,
                "计划自称 blocked，但 registry 显示被引用组件全部 verified=true 且 golden 非空"
                f"（{', '.join(sorted(set(referenced)))}）：自证阻塞被拒绝",
            )
        )
    return errors, warnings, blocked_justified, reasons


def validate_semantics(
    plan: dict[str, Any],
    registry: dict[str, Any],
    *,
    strict: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """按 registry 做语义校验；返回 (issues, info)。"""
    index = registry_index(registry)
    issues: list[dict[str, Any]] = []
    info: dict[str, Any] = {"blocked_components": [], "external_deps": [], "instances": []}
    info["plan_format"] = (
        "northstar"
        if "gates" in plan
        or any(
            isinstance(entry, dict) and "role" in entry
            for entry in plan.get("components") or []
        )
        else "canonical"
    )

    instances, instance_issues = normalize_components(plan.get("components") or [])
    issues.extend(instance_issues)
    by_instance = {item["instance"]: item for item in instances}
    info["instances"] = sorted(by_instance)

    terms_by_instance: dict[str, dict[str, dict[str, Any]]] = {}
    for item in instances:
        comp = index.get(item["component"])
        if comp is None:
            issues.append(
                _issue(
                    "UNKNOWN_COMPONENT",
                    f"组件 {item['component']!r} 不在 registry（禁止编造组件 id）",
                    component=item["component"],
                    instance=item["instance"],
                )
            )
            continue
        info["external_deps"].extend(str(dep) for dep in comp.get("depends_on") or [])
        terms = terminal_map(comp)
        terms_by_instance[item["instance"]] = terms
        for terminal_name, value in sorted((item["args"] or {}).items()):
            if value is None:
                # None = 还没给参（northstar 用 args:{...: null} 占位）→ 交给必连检查
                continue
            issues.extend(
                _check_literal(item["instance"], item["component"], str(terminal_name), value, terms)
            )

    provided: dict[str, set[str]] = {name: set() for name in terms_by_instance}
    for item in instances:
        for terminal_name, value in (item["args"] or {}).items():
            if value is None:
                continue
            provided.setdefault(item["instance"], set()).add(str(terminal_name))
    adjacency: dict[str, list[str]] = {name: [] for name in terms_by_instance}
    edges, wiring_issues = normalize_wiring(plan.get("wiring") or [], instances)
    issues.extend(wiring_issues)
    for src_endpoint, dst_endpoint in edges:
        try:
            src_instance, src_terminal = split_endpoint(src_endpoint)
            dst_instance, dst_terminal = split_endpoint(dst_endpoint)
        except PlanError as exc:
            issues.append(_issue(CODE_INVALID_WIRING, str(exc)))
            continue
        for instance in (src_instance, dst_instance):
            if instance not in by_instance:
                issues.append(
                    _issue(
                        CODE_INVALID_WIRING,
                        f"连线引用了未声明的实例 {instance!r}：{src_endpoint} → {dst_endpoint}",
                        instance=instance,
                    )
                )
                break
        else:
            src_terms = terms_by_instance.get(src_instance, {})
            dst_terms = terms_by_instance.get(dst_instance, {})
            if src_terminal not in src_terms:
                issues.append(
                    _issue(
                        CODE_UNKNOWN_TERMINAL,
                        f"源端子不存在：{src_endpoint}",
                        instance=src_instance,
                        terminal=src_terminal,
                    )
                )
                continue
            if dst_terminal not in dst_terms:
                issues.append(
                    _issue(
                        CODE_UNKNOWN_TERMINAL,
                        f"目标端子不存在：{dst_endpoint}",
                        instance=dst_instance,
                        terminal=dst_terminal,
                    )
                )
                continue
            if src_terms[src_terminal].get("dir") != "out":
                issues.append(
                    _issue(
                        "TYPE_MISMATCH",
                        f"连线源必须是输出端子：{src_endpoint}",
                        instance=src_instance,
                        terminal=src_terminal,
                    )
                )
            if dst_terms[dst_terminal].get("dir") != "in":
                issues.append(
                    _issue(
                        "TYPE_MISMATCH",
                        f"连线目标必须是输入端子：{dst_endpoint}",
                        instance=dst_instance,
                        terminal=dst_terminal,
                    )
                )
            if not type_compatible(
                str(src_terms[src_terminal].get("type")),
                str(dst_terms[dst_terminal].get("type")),
            ):
                issues.append(
                    _issue(
                        "TYPE_MISMATCH",
                        f"类型不兼容：{src_endpoint}（{src_terms[src_terminal].get('type')}）→ "
                        f"{dst_endpoint}（{dst_terms[dst_terminal].get('type')}）",
                        instance=dst_instance,
                        terminal=dst_terminal,
                    )
                )
            provided.setdefault(dst_instance, set()).add(dst_terminal)
            adjacency.setdefault(src_instance, []).append(dst_instance)

    # values：{instance.terminal: literal} 的全局写法（MASTER_PLAN §5 的 values 字段）。
    values = plan.get("values") or {}
    if isinstance(values, dict):
        for endpoint, value in sorted(values.items()):
            try:
                instance, terminal = split_endpoint(str(endpoint))
            except PlanError as exc:
                issues.append(_issue(CODE_INVALID_WIRING, str(exc)))
                continue
            item = by_instance.get(instance)
            if item is None:
                issues.append(
                    _issue(CODE_INVALID_WIRING, f"values 引用了未声明的实例 {instance!r}")
                )
                continue
            issues.extend(
                _check_literal(
                    instance, item["component"], terminal, value, terms_by_instance.get(instance, {})
                )
            )
            provided.setdefault(instance, set()).add(terminal)

    # 必连端子：required 且无 default，且既没给字面量也没被连线。
    for instance, terms in terms_by_instance.items():
        component_id = by_instance[instance]["component"]
        for name, term in sorted(terms.items()):
            if term.get("dir") != "in":
                continue
            if not term.get("required"):
                continue
            if "default" in term:
                continue
            if name in provided.get(instance, set()):
                continue
            issues.append(
                _issue(
                    "UNWIRED_TERMINAL",
                    f"必连端子没有输入：{instance}.{name}（type={term.get('type')}）",
                    component=component_id,
                    instance=instance,
                    terminal=name,
                )
            )

    cycle = _cycle_path(adjacency)
    if cycle:
        issues.append(
            _issue(
                "CYCLIC_DEPENDENCY",
                "连线数据流存在环：" + " → ".join(cycle),
                instance=cycle[0],
            )
        )

    verdict = plan.get("verdict")
    if isinstance(verdict, str):
        upper = verdict.strip().upper()
        if upper in PASS_VERDICTS:
            issues.append(
                _issue(
                    "SELF_CLAIMED_PASS",
                    f"计划不得自称通过（verdict={verdict!r}）；通过与否由 gate/L2-L4 决定",
                )
            )
        elif verdict not in ALLOWED_VERDICTS:
            issues.append(
                _issue(
                    CODE_UNKNOWN_VERDICT,
                    f"未知 verdict={verdict!r}；允许：{', '.join(sorted(ALLOWED_VERDICTS))}",
                )
            )

    for key, truthy in (("verified", True), ("pass", True)):
        claimed = plan.get(key)
        if claimed is truthy:
            issues.append(_issue("SELF_CLAIMED_PASS", f"计划不得自带 {key}=true（由 gate 决定）"))
    if plan.get("golden") is not None:
        issues.append(_issue("SELF_CLAIMED_PASS", "计划不得自带 golden（golden 由真机测试产出）"))
    for item in instances:
        entry = next(
            (entry for entry in plan.get("components") or [] if isinstance(entry, dict)
             and entry.get("id") == item["component"]),
            None,
        )
        if not isinstance(entry, dict):
            continue
        comp = index.get(item["component"]) or {}
        # 组件级 verified/golden：只有「与 registry 不一致」才算自称通过。
        # northstar 会如实回显 registry 的 verified（G2 之后可为 true），不应被误杀。
        claimed_verified = entry.get("verified")
        if claimed_verified is not None and claimed_verified != comp.get("verified"):
            issues.append(
                _issue(
                    "SELF_CLAIMED_PASS",
                    f"组件 {item['component']!r} 的 verified={claimed_verified!r} 与 registry "
                    f"({comp.get('verified')!r}) 不一致；通过与否由 gate 决定",
                    component=item["component"],
                )
            )
        claimed_golden = entry.get("golden")
        if claimed_golden is not None and claimed_golden != comp.get("golden"):
            issues.append(
                _issue(
                    "SELF_CLAIMED_PASS",
                    f"组件 {item['component']!r} 的 golden 与 registry 不一致（golden 由真机测试产出）",
                    component=item["component"],
                )
            )

    missing = plan.get("missing") or []
    for entry in missing:
        if isinstance(entry, str):
            component_id = entry
        else:  # 兼容我方 {component} 与 northstar 的 {id, in_registry, kind, reason}
            if str(entry.get("kind") or "").strip().lower() == "args":
                continue  # 参数待填不是组件缺口（UNWIRED_TERMINAL 已覆盖）
            component_id = entry.get("component") or entry.get("id")
        if isinstance(component_id, str):
            info["blocked_components"].append(component_id)
    info["blocked_components"] = sorted(set(info["blocked_components"]))
    info["external_deps"] = sorted(set(info["external_deps"]))

    # D-015 §2/§3：blocked 计划 + registry 可证明缺口 → 降级为 warning，exit 0；
    # 反滥用：自称 blocked 却所有被引用组件都已就绪 → SELF_CLAIMED_BLOCK（error）。
    errors, warnings, blocked_justified, blocked_reasons = _apply_blocked_legalization(
        plan, registry, instances, issues
    )
    info["warnings"] = warnings
    info["blocked_justified"] = blocked_justified
    info["blocked_reasons"] = blocked_reasons

    if strict:
        component_ids = sorted({by_instance[name]["component"] for name in terms_by_instance})
        errors.extend(_strict_gate_issues(registry, component_ids))
        for component_id in info["blocked_components"]:
            errors.append(
                _issue(
                    CODE_BLOCKED_COMPONENT,
                    f"strict 下不允许计划带 missing：{component_id}",
                    component=component_id,
                )
            )
    return errors, info


def schema_errors_of(plan: Any) -> list[str]:
    validator = jsonschema.Draft202012Validator(PLAN_SCHEMA)
    errors = sorted(validator.iter_errors(plan), key=lambda err: list(err.absolute_path))
    return [f"{'/'.join(str(part) for part in err.absolute_path) or '<root>'}：{err.message}"
            for err in errors]


def validate_plan(
    plan: Any,
    registry: dict[str, Any],
    *,
    strict: bool = False,
) -> dict[str, Any]:
    """完整校验：schema → 语义 →（strict）门禁。返回报告 dict。"""
    schema_errors = schema_errors_of(plan)
    issues: list[dict[str, Any]] = []
    info: dict[str, Any] = {
        "blocked_components": [],
        "external_deps": [],
        "instances": [],
    }
    if not schema_errors:
        issues, info = validate_semantics(plan, registry, strict=strict)
    if schema_errors:
        exit_code = EXIT_SCHEMA
    elif issues:
        exit_code = EXIT_SEMANTIC
    else:
        exit_code = EXIT_OK
    info.setdefault("warnings", [])
    info.setdefault("blocked_justified", False)
    info.setdefault("blocked_reasons", [])
    return {
        "ok": exit_code == EXIT_OK,
        "exit_code": exit_code,
        "strict": strict,
        "verdict": plan.get("verdict") if isinstance(plan, dict) else None,
        "blocked_justified": info["blocked_justified"],
        "schema_errors": schema_errors,
        "issues": issues,
        "warnings": info["warnings"],
        "blocked_reasons": info["blocked_reasons"],
        "stats": {
            "components": len(plan.get("components") or []) if isinstance(plan, dict) else 0,
            "wiring": len(plan.get("wiring") or []) if isinstance(plan, dict) else 0,
            "issues": len(issues) + len(schema_errors),
            "warnings": len(info["warnings"]),
        },
        **info,
    }


def render_text(report: dict[str, Any], plan_path: str) -> str:
    """人读渲染（UTF-8；控制台建议 -X utf8）。"""
    lines = [
        f"[plan] 计划：{plan_path}",
        f"[plan] verdict_ok={report['ok']} strict={report['strict']} "
        f"components={report['stats']['components']} wiring={report['stats']['wiring']}",
        f"[plan] 格式：{report.get('plan_format', 'canonical')}",
    ]
    if report["schema_errors"]:
        lines.append(f"[plan] schema 错误 {len(report['schema_errors'])} 处（rc={EXIT_SCHEMA}）：")
        lines.extend(f"  - {item}" for item in report["schema_errors"])
    if report["issues"]:
        lines.append(f"[plan] 语义问题 {len(report['issues'])} 处（rc={EXIT_SEMANTIC}）：")
        for issue in report["issues"]:
            where = ".".join(
                part for part in (issue.get("instance"), issue.get("terminal")) if part
            )
            suffix = f" [{where}]" if where else ""
            lines.append(f"  - {issue['code']}：{issue['message']}{suffix}")
    warnings = report.get("warnings") or []
    if warnings:
        lines.append(
            f"[plan] 降级为 warning {len(warnings)} 处（blocked 计划 + registry 可证明缺口，不阻断）："
        )
        for issue in warnings:
            where = ".".join(
                part for part in (issue.get("instance"), issue.get("terminal")) if part
            )
            suffix = f" [{where}]" if where else ""
            lines.append(f"  - {issue['code']}（warning）：{issue['message']}{suffix}")
    if report.get("blocked_justified"):
        reasons = report.get("blocked_reasons") or []
        lines.append(f"[plan] blocked_justified=true：{len(reasons)} 条阻塞理由由 registry 证明：")
        lines.extend(f"  - {reason}" for reason in reasons)
    if report["blocked_components"]:
        lines.append("[plan] 计划内标记 blocked：" + ", ".join(report["blocked_components"]))
    if report["external_deps"]:
        lines.append("[plan] 外部运行时依赖（离线不校验）：" + ", ".join(report["external_deps"]))
    lines.append(f"[plan] 结果：{'OK' if report['ok'] else 'INVALID'}（rc={report['exit_code']}）")
    return "\n".join(lines)


def catalog_payload() -> dict[str, Any]:
    """错误码表（`--catalog` / `--list-codes`；D-015 §3 要求码表可机器读）。"""
    return {
        "schema": PLAN_SCHEMA["title"],
        "codes": [
            {"code": code, "severity": severity, "meaning": meaning}
            for code, severity, meaning in CODE_CATALOG
        ],
        "downgradable": [
            {"code": code, "note": note} for code, note in CODE_CATALOG_DOWNGRADABLE
        ],
        "exit_codes": {
            "0": "OK（含 blocked_justified=true 的合法 blocked 计划）",
            "2": "用法/文件错误",
            "3": "schema 错误",
            "4": "语义错误",
        },
    }


def render_catalog() -> str:
    payload = catalog_payload()
    lines = ["[plan] labview-plan/v1 错误码表（error 阻断生成；warning 仅提示，不阻断）："]
    lines.extend(
        f"  {item['code']:<22} {item['severity']:<7} {item['meaning']}"
        for item in payload["codes"]
    )
    lines.append("[plan] blocked 计划里可降级为 warning 的码：")
    lines.extend(f"  {item['code']:<22} {item['note']}" for item in payload["downgradable"])
    lines.append("[plan] 退出码：")
    lines.extend(f"  {code}: {meaning}" for code, meaning in payload["exit_codes"].items())
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="plan_validate",
        description="校验 LLM 输出的计划 JSON（schema + registry 语义；零 COM）",
    )
    parser.add_argument("plan", nargs="?", help="计划 JSON 路径")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="registry 路径")
    parser.add_argument("--json", action="store_true", help="机器可读输出（纯 JSON）")
    parser.add_argument("--strict", action="store_true", help="严格模式：D-010 门禁必须全过")
    parser.add_argument("--print-schema", action="store_true", help="打印 PLAN_SCHEMA 后退出")
    parser.add_argument(
        "--catalog",
        "--list-codes",
        dest="catalog",
        action="store_true",
        help="打印错误码表（severity / 可降级 / 退出码）后退出",
    )
    args = parser.parse_args(argv)

    if args.print_schema:
        print(json.dumps(PLAN_SCHEMA, ensure_ascii=False, indent=2, sort_keys=True))
        return EXIT_OK

    if args.catalog:
        if args.json:
            print(json.dumps(catalog_payload(), ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(render_catalog())
        return EXIT_OK

    if not args.plan:
        print(
            "[plan] 用法：plan_validate.py <plan.json> [--json] [--strict] | --print-schema | --catalog",
            file=sys.stderr,
        )
        return EXIT_USAGE
    try:
        plan = load_json(args.plan)
        registry = load_registry(args.registry)
    except PlanError as exc:
        print(f"[plan] {exc}", file=sys.stderr)
        return EXIT_USAGE

    report = validate_plan(plan, registry, strict=args.strict)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(render_text(report, args.plan))
    return int(report["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
