#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""callee → caller 的 VCTP 类型重编号映射器（纯离线，不启动 LabVIEW）。

背景（M3-a 后半程的一部分）
--------------------------
`gen\\scripts\\subvi_gen.py` 把被调 VI（callee）的类型子图深拷贝进调用方 VI
（caller）的 VCTP 时，需要：

1. 一份按 FlatTypeID 索引的**原始类型定义**列表，喂给
   `subvi_gen.collect_import_order(defs, root)` 求"叶子先、连接器后"的导入顺序；
2. 一个把 callee 的 FlatTypeID **重编号**到 caller 命名空间的决定：能复用
   caller 已有类型就复用，不能复用就追加新类型，并给出子类型映射。

本模块就是这两件事的离线半程：

* `defs_from_types(doc)`       —— 把 `vi_ir --types` 输出适配成
                                  `collect_import_order` 要的 `defs` list（不改 subvi_gen.py）；
* `plan_remap(callee, caller)` —— 纯函数、确定性，返回 assignments / cross_refs /
                                  violations；`caller_ftid` 可直接用于写回阶段的重编号。

和 `tools\\vi_ir.py` 一样，本文件只读输入、不写 .vi、不起 COM。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
GEN_SCRIPTS = REPO_ROOT / "gen" / "scripts"


def _ensure_import_paths() -> None:
    for p in (str(TOOLS_DIR), str(GEN_SCRIPTS)):
        if p not in sys.path:
            sys.path.insert(0, p)


_ensure_import_paths()
import vi_ir  # noqa: E402


# ------------------------------------------------------------------ 基础工具
def hex_ft(x: int) -> str:
    """FlatTypeID → 稳定的十六进制字符串（与 vi_ir --types 输出同格式）。"""
    return ("0x%02X" % x) if x < 256 else ("0x%X" % x)


def ft_of(x) -> int | None:
    """接受 int / "0x03" / "3" 三种写法。"""
    if x is None:
        return None
    if isinstance(x, int):
        return x
    s = str(x).strip()
    return int(s, 16) if s.lower().startswith("0x") else int(s)


def type_index(doc: dict) -> dict[int, dict]:
    """types 列表 → {FlatTypeID(int): 类型条目}。"""
    out: dict[int, dict] = {}
    for t in doc.get("types") or []:
        ft = ft_of(t.get("flat_type_id"))
        if ft is not None:
            out[ft] = t
    return out


def defs_from_types(doc: dict) -> list:
    """把 `vi_ir --types` 输出适配成 `subvi_gen.collect_import_order(defs, root)` 的 defs。

    subvi_gen 期望：`defs[fid]` 是 FlatTypeID=fid 的类型定义 XML 文本，列表按
    fid 连续索引；缺号位置填 None（正常 VI 的 VCTP 是连续的 0..N-1）。
    """
    idx = type_index(doc)
    if not idx:
        return []
    defs = [None] * (max(idx) + 1)
    for ft, t in idx.items():
        raw = (t.get("raw_def") or {}).get("text")
        if raw:
            defs[ft] = raw
    return defs


def load_subvi_gen():
    """按仓库路径导入 gen\\scripts\\subvi_gen.py（只读；无 COM 副作用）。"""
    _ensure_import_paths()
    import subvi_gen  # noqa: F401  延迟导入，避免与 vi_ir 的依赖顺序耦合
    return subvi_gen


def import_order_via_subvi_gen(doc: dict, root=None) -> list[int]:
    """用 subvi_gen.collect_import_order 独立复算导入顺序（交叉验证用）。"""
    sg = load_subvi_gen()
    defs = defs_from_types(doc)
    if root is None:
        root = doc.get("connector_flat_type_id")
    root = ft_of(root)
    if root is None or root >= len(defs) or defs[root] is None:
        return []
    return list(sg.collect_import_order(defs, root))


# --------------------------------------------------------------- 结构等价签名
def _signature(ft: int, idx: dict[int, dict], match_labels: bool,
               memo: dict, stack: list) -> tuple:
    """递归结构签名（可哈希）。环 → ("cycle", ft)；缺号 → ("missing", ft)。

    签名包含：Type、子类型签名元组、除 Type/Format/Label 外的全部属性
    （Prop1/MaxSize/Pattern/FuncFlags…）、Dimension 属性；Label 仅当
    match_labels=True 时参与（默认不参与：Label 是 UI 元数据，不影响类型同一性）。
    """
    if ft in memo:
        return memo[ft]
    if ft in stack:
        return ("cycle", ft)
    entry = idx.get(ft)
    if entry is None:
        return ("missing", ft)
    stack.append(ft)
    try:
        kids = tuple(
            (int(ch.get("index", k)),
             _signature(ft_of(ch.get("flat_type_id")), idx, match_labels, memo, stack))
            for k, ch in enumerate(entry.get("children") or [])
            if ch.get("flat_type_id") is not None
        )
    finally:
        stack.pop()
    attrs = entry.get("attrs") or {}
    extras = tuple(sorted((k, str(v)) for k, v in attrs.items()
                          if k not in ("Type", "Format", "Label")))
    dim = entry.get("dimension") or {}
    dim_sig = tuple(sorted((k, str(v)) for k, v in dim.items()))
    label = entry.get("label") if match_labels else None
    sig = (entry.get("type"), label, extras, dim_sig, kids)
    memo[ft] = sig
    return sig


# ----------------------------------------------------------------- 重编号计划
def plan_remap(callee_types: dict, caller_types: dict,
               roots=None, match_labels: bool = False) -> dict:
    """计算 callee→caller 的类型重编号计划（纯函数、确定性）。

    Parameters
    ----------
    callee_types, caller_types
        均为 `python -X utf8 tools\\vi_ir.py <vi> --types --json` 里 `types` 那份 dict。
    roots
        需要导入的 callee 根类型（FlatTypeID）；默认取 callee 的连接器端子类型
        （`roots` 字段，已剔除 Void 占位）。连接器 Function 节点本身**不作为根**：
        caller 有自己的连接器，复用它会把 caller 连接器改坏。
    match_labels
        默认 False：只按结构判定同一类型；True 时 Label 也参与（严格模式）。

    Returns
    -------
    dict
        ``{"roots", "signature_mode", "import_order", "assignments", "cross_refs",
        "violations", "stats", "next_ftid"}``

        * ``assignments``：按**导入顺序（后序，子类型先于父类型）**排列，可直接
          用于写回；每条含 ``order / callee_ftid / caller_ftid / action / action_source /
          callee_type / callee_label / children_map``。``action`` ∈ reuse|append；
          ``action_source`` ∈ caller_existing|appended_this_plan|new（后两者说明是
          本次计划新增的 id，写回时要真正插入 VCTP）。
        * ``cross_refs``：被复用的 caller 类型在 caller 图里已有的父引用（只读信息）。
        * ``violations``：cycle / unresolved_child / ambiguous_reuse。
    """
    callee_idx = type_index(callee_types)
    caller_idx = type_index(caller_types)
    violations: list[dict] = []

    if roots is None:
        roots = callee_types.get("roots_int")
        if roots is None:
            roots = [ft_of(r) for r in callee_types.get("roots") or []]
    roots = [ft_of(r) for r in (roots or [])]

    # 1) 后序 DFS（子先父后）；遇环/缺号记 violation 并剪枝
    order: list[int] = []
    state: dict[int, int] = {}

    def visit(ft: int, path: list[int], parent: int | None) -> None:
        st = state.get(ft)
        if st == 2:
            return
        if st == 1:  # 回边 → 循环引用
            violations.append({"code": "cycle",
                               "path": [hex_ft(x) for x in path[path.index(ft):] + [ft]],
                               "detail": "callee 类型图存在循环引用（递归结构），"
                                         "写回阶段需手动处理"})
            return
        entry = callee_idx.get(ft)
        if entry is None:
            violations.append({"code": "unresolved_child",
                               "callee_ftid": hex_ft(parent) if parent is not None else None,
                               "child_ftid": hex_ft(ft),
                               "detail": "子类型 TypeID 不在 callee 类型表里"})
            return
        state[ft] = 1
        for ch in entry.get("children") or []:
            cid = ch.get("flat_type_id")
            if cid is not None:
                visit(ft_of(cid), path + [ft], ft)
        state[ft] = 2
        order.append(ft)

    for r in roots:
        visit(r, [], None)

    # 2) caller 侧签名索引（同一签名可能有多个候选 → 取最小 ftid，记 ambiguous）
    caller_sigs: dict[tuple, list[int]] = {}
    cmemo: dict = {}
    for ft in sorted(caller_idx):
        sig = _signature(ft, caller_idx, match_labels, cmemo, [])
        caller_sigs.setdefault(sig, []).append(ft)
    for sig, fts in caller_sigs.items():
        if len(fts) > 1:
            violations.append({"code": "ambiguous_reuse",
                               "caller_ftids": [hex_ft(x) for x in fts],
                               "signature": repr(sig)[:160],
                               "detail": "caller 里多个结构等价类型，取最小 FlatTypeID"})

    # 3) 逐节点决定 reuse / append
    mapping: dict[int, int] = {}
    assignments: list[dict] = []
    appended_by_sig: dict[tuple, int] = {}
    next_ft = (max(caller_idx) + 1) if caller_idx else 0
    memo: dict = {}
    for pos, ft in enumerate(order):
        entry = callee_idx[ft]
        sig = _signature(ft, callee_idx, match_labels, memo, [])
        if sig in caller_sigs:
            cft, action, source = caller_sigs[sig][0], "reuse", "caller_existing"
        elif sig in appended_by_sig:
            cft, action, source = appended_by_sig[sig], "reuse", "appended_this_plan"
        else:
            cft, action, source = next_ft, "append", "new"
            next_ft += 1
            appended_by_sig[sig] = cft
        mapping[ft] = cft
        children_map: dict[str, str] = {}
        for ch in entry.get("children") or []:
            cid = ch.get("flat_type_id")
            if cid is None:
                continue
            c = ft_of(cid)
            if c in mapping:
                children_map[hex_ft(c)] = hex_ft(mapping[c])
        assignments.append({
            "order": pos,
            "callee_ftid": hex_ft(ft),
            "caller_ftid": hex_ft(cft),
            "action": action,
            "action_source": source,
            "callee_type": entry.get("type"),
            "callee_label": entry.get("label"),
            "children_map": children_map,
        })

    # 4) 被复用 caller 类型的已有父引用
    caller_rev: dict[int, set[int]] = {}
    for ft, entry in caller_idx.items():
        for ch in entry.get("children") or []:
            cid = ch.get("flat_type_id")
            if cid is not None:
                caller_rev.setdefault(ft_of(cid), set()).add(ft)
    reused = sorted({ft_of(a["caller_ftid"]) for a in assignments
                     if a["action"] == "reuse" and a["action_source"] == "caller_existing"})
    cross_refs = [{"caller_ftid": hex_ft(ft),
                   "referenced_by": [hex_ft(x) for x in sorted(caller_rev.get(ft, []))],
                   "referenced_by_count": len(caller_rev.get(ft, []))}
                  for ft in reused]

    n_reuse = sum(1 for a in assignments if a["action"] == "reuse")
    n_append = sum(1 for a in assignments if a["action"] == "append")
    stats = {
        "callee_types": len(callee_idx),
        "caller_types": len(caller_idx),
        "order_len": len(order),
        "reuse": n_reuse,
        "append": n_append,
        "new_types_append": len(appended_by_sig),
        "max_caller_ftid_before": hex_ft(max(caller_idx)) if caller_idx else None,
        "next_ftid_after": hex_ft(next_ft),
        "roots": [hex_ft(r) for r in roots],
    }
    return {
        "roots": [hex_ft(r) for r in roots],
        "signature_mode": "strict_labels" if match_labels else "structural",
        "import_order": [hex_ft(f) for f in order],
        "assignments": assignments,
        "cross_refs": cross_refs,
        "violations": violations,
        "stats": stats,
        "next_ftid": hex_ft(next_ft),
    }


def plan_remap_from_vis(callee_vi: str, caller_vi: str,
                        match_labels: bool = False) -> dict:
    """便捷入口：两个 .vi 路径 → 各自 --types 闭包 → plan_remap。"""
    docs = {}
    for tag, vi in (("callee", callee_vi), ("caller", caller_vi)):
        ir = vi_ir.analyze(vi, with_types=True)
        docs[tag] = ir["types"]
    out = plan_remap(docs["callee"], docs["caller"], match_labels=match_labels)
    out["callee_vi"] = str(Path(callee_vi).resolve())
    out["caller_vi"] = str(Path(caller_vi).resolve())
    return out


# -------------------------------------------------------------------- 渲染/CLI
def render_plan(plan: dict) -> str:
    st = plan["stats"]
    lines = ["签名模式: %s  roots=%s  新类型起点=%s"
             % (plan["signature_mode"], ",".join(plan["roots"]) or "(无)", plan["next_ftid"]),
             "callee 类型 %d / caller 类型 %d → 复用 %d、追加 %d（实际新增 %d 个类型）"
             % (st["callee_types"], st["caller_types"], st["reuse"], st["append"],
                st["new_types_append"])]
    if plan.get("callee_vi"):
        lines.append("callee: %s" % plan["callee_vi"])
        lines.append("caller: %s" % plan["caller_vi"])
    lines.append("  #   callee  caller  action  source                type")
    for a in plan["assignments"]:
        lines.append("  %-3d %-7s %-7s %-7s %-21s %s%s"
                     % (a["order"], a["callee_ftid"], a["caller_ftid"], a["action"],
                        a["action_source"], a["callee_type"],
                        "" if not a["children_map"] else "  " + json.dumps(
                            a["children_map"], ensure_ascii=False, sort_keys=True)))
    if plan["cross_refs"]:
        lines.append("cross_refs（复用的 caller 类型已有父引用）：")
        for r in plan["cross_refs"]:
            lines.append("  %s ← %s" % (r["caller_ftid"],
                                        ",".join(r["referenced_by"]) or "(无)"))
    if plan["violations"]:
        lines.append("violations %d 条：" % len(plan["violations"]))
        for v in plan["violations"]:
            lines.append("  - %s: %s" % (v["code"], v.get("detail", "")))
    return "\n".join(lines)


def _ensure_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:  # pragma: no cover
            pass


# ------------------------------------------------------------------ 自检
class _Check:
    def __init__(self):
        self.results: list[tuple[bool, str, str]] = []

    def __call__(self, name: str, cond: bool, detail: str = "") -> None:
        self.results.append((bool(cond), name, detail))

    def report(self) -> int:
        n_pass = sum(1 for ok, _, _ in self.results if ok)
        for ok, name, detail in self.results:
            if not ok:
                print("FAIL %-34s %s" % (name, detail))
        print("VI_TYPE_REMAP_SELFTEST=%s %d/%d"
              % ("PASS" if n_pass == len(self.results) else "FAIL", n_pass, len(self.results)))
        return 0 if n_pass == len(self.results) else 1


def _synth_doc(type_name: str, label: str | None = None) -> dict:
    """合成一个最小 callee/caller 类型图：ft0=叶子数值类型，ft1=Function 连接器。"""
    leaf_attrs = {"Type": type_name}
    if label is not None:
        leaf_attrs["Label"] = label
    leaf = {
        "flat_type_id": "0x00", "flat_type_id_int": 0, "type": type_name,
        "label": label, "label_raw": label, "attrs": leaf_attrs,
        "pattern": None, "func_flags": None, "children": [], "children_count": 0,
        "dimension": None,
        "raw_def": {"text": '<TypeDesc Type="%s" />' % type_name, "line_count": 1},
    }
    conn_attrs = {"Type": "Function", "Pattern": "0x28"}
    conn = {
        "flat_type_id": "0x01", "flat_type_id_int": 1, "type": "Function",
        "label": None, "label_raw": None, "attrs": conn_attrs,
        "pattern": "0x28", "func_flags": "0x200",
        "children": [{"index": 0, "flat_type_id": "0x00", "flags": "0x0900",
                      "type": type_name}],
        "children_count": 1, "dimension": None,
        "raw_def": {"text": '<TypeDesc Type="Function" Pattern="0x28">'
                            '<TypeDesc TypeID="0" Flags="0x0900" /></TypeDesc>',
                    "line_count": 1},
    }
    return {"toplevel_index": 1, "connector_flat_type_id": "0x01",
            "connector_pattern": "0x28", "roots": ["0x00"], "roots_int": [0],
            "import_order": ["0x00", "0x01"], "import_order_int": [0, 1],
            "count": 2, "types": [leaf, conn]}


def _synth_cycle_doc() -> dict:
    """合成循环类型图：ft0 Cluster → ft1 Cluster → ft0（不可写回，须报 violation）。"""
    def cluster(ft: int, child: int) -> dict:
        return {"flat_type_id": hex_ft(ft), "flat_type_id_int": ft, "type": "Cluster",
                "label": None, "label_raw": None, "attrs": {"Type": "Cluster"},
                "pattern": None, "func_flags": None,
                "children": [{"index": 0, "flat_type_id": hex_ft(child),
                              "flags": "0x0", "type": "Cluster"}],
                "children_count": 1, "dimension": None,
                "raw_def": {"text": '<TypeDesc Type="Cluster"><TypeDesc TypeID="%d" />'
                                    '</TypeDesc>' % child, "line_count": 1}}
    return {"toplevel_index": 1, "connector_flat_type_id": "0x00", "roots": ["0x00"],
            "roots_int": [0], "count": 2, "types": [cluster(0, 1), cluster(1, 0)]}


def run_selftest(verbose: bool = False) -> int:
    c = _Check()
    callee_vi = str(REPO_ROOT / "gen" / "templates" / "sub_add_template.vi")
    int16_vi = str(REPO_ROOT / "gen" / "out" / "Point to Distance on Board.vi")
    dbl_vi = str(REPO_ROOT / "gen" / "out" / "batch_prim_add.vi")
    arr_vi = str(REPO_ROOT / "gen" / "templates" / "file_read_template.vi")

    # ---- A) 真实 reuse：sub_add_template(3×DBL 端子) × batch_prim_add(有 DBL)
    doc_callee = vi_ir.analyze(callee_vi, with_types=True)["types"]
    doc_dbl = vi_ir.analyze(dbl_vi, with_types=True)["types"]
    plan_a = plan_remap(doc_callee, doc_dbl)
    print("--- A) sub_add_template.vi × batch_prim_add.vi（期望全 reuse）")
    print(render_plan(plan_a))
    c("A_types_nonempty", plan_a["stats"]["callee_types"] >= 3,
      "callee_types=%d" % plan_a["stats"]["callee_types"])
    c("A_assignments_3", len(plan_a["assignments"]) == 3,
      "n=%d" % len(plan_a["assignments"]))
    c("A_all_reuse", all(a["action"] == "reuse" for a in plan_a["assignments"]),
      str([a["action"] for a in plan_a["assignments"]]))
    c("A_no_append", plan_a["stats"]["append"] == 0, "append=%d" % plan_a["stats"]["append"])
    c("A_same_caller_ftid",
      len({a["caller_ftid"] for a in plan_a["assignments"]}) == 1,
      str({a["caller_ftid"] for a in plan_a["assignments"]}))
    c("A_no_cycle_or_unresolved",
      not [v for v in plan_a["violations"] if v["code"] in ("cycle", "unresolved_child")],
      repr(plan_a["violations"])[:120])

    # ---- B) 合成 append：callee 只有 I32，caller 只有 DBL → 追加 1 个 I32
    doc_i32 = _synth_doc("NumInt32", "计数")
    doc_dbl_only = _synth_doc("NumFloat64")
    plan_b = plan_remap(doc_i32, doc_dbl_only)
    print("--- B) 合成 NumInt32 × 合成 仅有 NumFloat64（期望追加 1 个）")
    print(render_plan(plan_b))
    c("B_append_1", plan_b["stats"]["append"] == 1, "append=%d" % plan_b["stats"]["append"])
    c("B_reuse_0", plan_b["stats"]["reuse"] == 0, "reuse=%d" % plan_b["stats"]["reuse"])
    c("B_new_ftid_0x02", plan_b["assignments"][0]["caller_ftid"] == "0x02",
      plan_b["assignments"][0]["caller_ftid"])
    c("B_no_violation", not plan_b["violations"], repr(plan_b["violations"])[:120])

    # ---- C) 真实 append：ptd(NumInt16 端子) × batch_prim_add(无 Int16) → 追加 1 个
    doc_i16 = vi_ir.analyze(int16_vi, with_types=True)["types"]
    plan_c = plan_remap(doc_i16, doc_dbl)
    print("--- C) Point to Distance on Board.vi(NumInt16) × batch_prim_add.vi")
    print(render_plan(plan_c))
    c("C_append_1", plan_c["stats"]["append"] == 1, "append=%d" % plan_c["stats"]["append"])
    c("C_reuse_rest", plan_c["stats"]["reuse"] == 3, "reuse=%d" % plan_c["stats"]["reuse"])
    c("C_shared_new_ftid",
      len({a["caller_ftid"] for a in plan_c["assignments"]}) == 1,
      str({a["caller_ftid"] for a in plan_c["assignments"]}))
    c("C_new_types_append_1", plan_c["stats"]["new_types_append"] == 1,
      "new_types_append=%d" % plan_c["stats"]["new_types_append"])

    # ---- D) 与 subvi_gen.collect_import_order 独立复算一致（两个真实 VI）
    for tag, doc in (("subadd", doc_callee), ("file_read", vi_ir.analyze(arr_vi, with_types=True)["types"])):
        mine = list(doc["import_order_int"])
        theirs = import_order_via_subvi_gen(doc)
        c("D_import_order_%s" % tag, mine == theirs, "mine=%s theirs=%s" % (mine, theirs))

    # ---- E) defs_from_types 适配层：连续索引 + 每条都能被 nested_typeids 读
    defs = defs_from_types(doc_callee)
    sg = load_subvi_gen()
    c("E_defs_len", len(defs) == max(type_index(doc_callee)) + 1, str(len(defs)))
    c("E_defs_all_present", all(d is not None for d in defs), repr([i for i, d in enumerate(defs) if d is None]))
    c("E_defs_nested_ok",
      all(isinstance(sg.nested_typeids(d), list) for d in defs if d),
      "nested_typeids 可解析全部定义")

    # ---- F) 确定性：同一输入两次计划逐字节相同
    plan_a2 = plan_remap(vi_ir.analyze(callee_vi, with_types=True)["types"], doc_dbl)
    c("F_deterministic",
      json.dumps(plan_a, ensure_ascii=False, sort_keys=True)
      == json.dumps(plan_a2, ensure_ascii=False, sort_keys=True),
      "两次 plan_remap 输出不一致")

    # ---- G) violations：循环引用必须被报出且不挂死
    plan_g = plan_remap(_synth_cycle_doc(), doc_dbl_only)
    c("G_cycle_reported",
      any(v["code"] == "cycle" for v in plan_g["violations"]),
      repr(plan_g["violations"])[:200])
    c("G_cycle_no_hang", isinstance(plan_g["assignments"], list),
      "assignments=%r" % (plan_g["assignments"],)[:80])

    # ---- H) 严格模式：Label 不同 → 追加（合成对，确定性）
    plan_h = plan_remap(_synth_doc("NumFloat64", "结果"), _synth_doc("NumFloat64", "输出"),
                        match_labels=True)
    c("H_strict_label_append", plan_h["stats"]["append"] == 1,
      "append=%d" % plan_h["stats"]["append"])
    c("H_strict_mode_tag", plan_h["signature_mode"] == "strict_labels", plan_h["signature_mode"])

    return c.report()


def main(argv=None) -> int:
    _ensure_utf8_stdout()
    ap = argparse.ArgumentParser(
        description="callee→caller 的 VCTP 类型重编号映射器（离线，无需 LabVIEW）")
    ap.add_argument("--callee", help="被调 .vi 路径（类型子图来源）")
    ap.add_argument("--caller", help="调用方 .vi 路径（复用/追加的目标命名空间）")
    ap.add_argument("--selftest", action="store_true", help="跑映射规则自检（不需要 LabVIEW）")
    ap.add_argument("--match-labels", action="store_true",
                    help="严格模式：Label 也参与同一类型判定（默认只比结构）")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON 计划")
    args = ap.parse_args(argv)
    if args.selftest:
        return run_selftest()
    if not (args.callee and args.caller):
        ap.print_help()
        return 2
    try:
        plan = plan_remap_from_vis(args.callee, args.caller, match_labels=args.match_labels)
    except vi_ir.Unsupported as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except vi_ir.ViIrError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(plan, ensure_ascii=False, indent=2) if args.json else render_plan(plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
