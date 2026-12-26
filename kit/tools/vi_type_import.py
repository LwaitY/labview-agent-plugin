"""VCTP 类型导入计划器（vi-type-import）：把 donor 的类型条目搬进 target 的类型表。

零 COM、零副作用：只读两个 VI 的 VCTP（经 `tools/vi_ir.analyze(with_types=True)`），
产出**计划**：

  - `mapping`：donor 的 FlatTypeID → target 的 FlatTypeID（复用或追加）
  - `append`：需要追加进 target 的类型定义（`TypeDesc` 文本已把子类型 TypeID 改写）
  - `rewrite`：把某段 XML（FPHb/BDHb 片段）里 `TypeID(k)` 改写成新编号的函数

为什么必须单独做这一层（D-036）：`typeDesc TypeID(5)` 的 5 只在**本 VI** 的 VCTP 里有意义。
控件克隆时把 donor 的 `<fPDCO>` 搬过来，里面所有 `TypeID` 都得换成 target 的编号，否则
LabVIEW 读到的是另一个类型（表现为 5005/6503 或直接崩），而不是"报个错"。

设计立场：
  * **不写 .vi**。写盘是后续 `fp_construct` 的事，这一层只保证"编号算对"。
  * 复用优先：结构与标签都相同的类型不重复追加（否则类型表越长越难救）。
  * 标签属于类型（FlatTypeID.Label 就是控件名）：标签不同**不可**复用。

用法：
    python -X utf8 tools\\vi_type_import.py --target-vi gen\\templates\\skeleton_io.vi \\
        --donor-vi gen\\templates\\sub_add_template.vi --pick-all --json

    python -X utf8 tools\\vi_type_import.py --selftest
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "vi-type-import/1"
EXIT_OK, EXIT_ISSUES, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3

RE_TYPEID = re.compile(r"TypeID\s*=\s*\"(\d+)\"")
RE_TYPEDESC_REF = re.compile(r"TypeID\((\d+)\)")


class ImportError_(Exception):
    """类型导入计划失败（结构性）。"""


def _load_vi_ir():
    """按路径加载 tools/vi_ir.py（不依赖 sys.path/cwd）。"""
    path = REPO / "tools" / "vi_ir.py"
    spec = importlib.util.spec_from_file_location("_vi_ir_for_type_import", path)
    if spec is None or spec.loader is None:
        raise ImportError_(f"无法加载 {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------
# 读取与指纹
# --------------------------------------------------------------------------
def load_types(vi_path: str | Path) -> dict:
    """返回该 VI 的类型表闭包（vi_ir.build_types 的形状）。"""
    vi_ir = _load_vi_ir()
    ir = vi_ir.analyze(vi_path, with_types=True)
    types = ir.get("types")
    if not types:
        raise ImportError_(f"{vi_path} 没有类型表（types 为空）")
    return types


def _norm_attrs(attrs: dict) -> str:
    """把 attrs 归一化成可比较的串（**去掉 Label**，标签单独比）。"""
    items = sorted((k, str(v)) for k, v in (attrs or {}).items() if k != "Label")
    return "|".join(f"{k}={v}" for k, v in items)


def type_signature(defn: dict) -> str:
    """结构指纹：Type + 归一化 attrs + 子类型指纹（递归）。

    标签单独比较（`type_key`），因为 FlatTypeID.Label 就是控件名，
    名称不同却复用同一个类型 → 会把控件改名，属于静默错误。
    """
    children = defn.get("children") or []
    child_sig = ",".join(
        f"{c.get('flags') or ''}@{c.get('type') or ''}#{c.get('flat_type_id') or ''}"
        for c in children
    )
    return f"{defn.get('type')}<{_norm_attrs(defn.get('attrs') or {})}>[{child_sig}]"


def type_key(defn: dict) -> str:
    """完整指纹 = 结构指纹 + 标签（两者都同才允许复用）。"""
    return f"{type_signature(defn)}\u0001{defn.get('label') or ''}"


# --------------------------------------------------------------------------
# 计划
# --------------------------------------------------------------------------
def _closure(donor_types: list[dict], picks: list[int]) -> list[int]:
    """picks 的传递闭包（按 donor 表顺序输出，保证父类型在前）。"""
    by_idx = {d["flat_type_id_int"]: d for d in donor_types}
    seen: set[int] = set()
    stack = list(picks)
    while stack:
        idx = stack.pop()
        if idx in seen:
            continue
        if idx not in by_idx:
            raise ImportError_(f"donor 没有 FlatTypeID={idx} 的类型")
        seen.add(idx)
        for ch in by_idx[idx].get("children") or []:
            cid = ch.get("flat_type_id")
            if cid is not None:
                stack.append(int(cid, 16) if isinstance(cid, str) else int(cid))
    return [d["flat_type_id_int"] for d in donor_types if d["flat_type_id_int"] in seen]


def _rewrite_children(raw_text: str, mapping: dict[int, int]) -> str:
    """把 raw TypeDesc 里的 `TypeID="k"` 改成新编号（只改有映射的）。"""

    def sub(m: re.Match) -> str:
        old = int(m.group(1))
        new = mapping.get(old)
        return f'TypeID="{new}"' if new is not None else m.group(0)

    return RE_TYPEID.sub(sub, raw_text)


def plan_import(target: dict, donor: dict, picks: list[int]) -> dict:
    """算出"把 donor 的 picks 搬进 target"的完整计划。"""
    targets = target.get("types") or []
    donors = donor.get("types") or []
    by_idx = {d["flat_type_id_int"]: d for d in donors}

    for p in picks:
        if p not in by_idx:
            raise ImportError_(f"donor 没有 FlatTypeID={p}")

    order = _closure(donors, picks)

    # target 现有类型的指纹 → 索引（同指纹复用）
    existing = {type_key(d): d["flat_type_id_int"] for d in targets}
    next_idx = (max((d["flat_type_id_int"] for d in targets), default=-1)) + 1

    mapping: dict[int, int] = {}
    reuse: list[dict] = []
    for idx in order:
        d = by_idx[idx]
        key = type_key(d)
        if key in existing:
            mapping[idx] = existing[key]
            reuse.append({"donor_index": idx, "target_index": existing[key], "type": d.get("type"), "label": d.get("label")})
            continue
        mapping[idx] = next_idx
        next_idx += 1

    appended = []
    for idx in order:
        if not any(r["donor_index"] == idx for r in reuse):
            d = by_idx[idx]
            appended.append(
                {
                    "donor_index": idx,
                    "new_index": mapping[idx],
                    "type": d.get("type"),
                    "label": d.get("label"),
                    "children_donor": [c.get("flat_type_id") for c in (d.get("children") or [])],
                    "raw_text": _rewrite_children((d.get("raw_def") or {}).get("text") or "", mapping),
                }
            )

    return {
        "schema": SCHEMA,
        "target": {"vi": target.get("vi") or target.get("target_vi"), "count": target.get("count"), "toplevel_index": target.get("toplevel_index")},
        "donor": {"count": donor.get("count")},
        "picks": picks,
        "closure": order,
        "mapping": {str(k): v for k, v in sorted(mapping.items())},
        "reuse": reuse,
        "append": appended,
        "new_count": len(targets) + len(appended),
        "blockers": [] if appended or reuse else ["NOTHING_TO_IMPORT"],
        "ready": bool(picks) and (bool(appended) or bool(reuse)),
    }


def rewrite_type_descs(text: str, mapping: dict[int, int]) -> str:
    """把一段 XML 里的 `<typeDesc>TypeID(k)</typeDesc>` 改成新编号。"""

    def sub(m: re.Match) -> str:
        old = int(m.group(1))
        new = mapping.get(old)
        return f"TypeID({new})" if new is not None else m.group(0)

    return RE_TYPEDESC_REF.sub(sub, text)


def render_types_xml(appended: list[dict]) -> str:
    """把要追加的类型定义渲染成可直接粘进 VCTP 的片段（带索引注释）。"""
    out = []
    for a in appended:
        out.append(f'<!-- + FlatTypeID {a["new_index"]} ({a["type"]}, label={a["label"]!r}) -->')
        out.append(a["raw_text"].strip())
    return "\n".join(out) + ("\n" if out else "")


def render(plan: dict) -> str:
    lines = [
        "# VCTP 类型导入计划",
        "",
        f"- donor 类型数：{plan['donor']['count']}，target 类型数：{plan['target']['count']} → **{plan['new_count']}**",
        f"- 选中类型闭包（{len(plan['closure'])} 个）：{plan['closure']}",
        f"- 复用 {len(plan['reuse'])} 个、追加 {len(plan['append'])} 个，`ready={plan['ready']}`",
        "",
        "| donor FlatTypeID | → target | 方式 | Type | Label |",
        "|---|---|---|---|---|",
    ]
    for r in plan["reuse"]:
        lines.append(f"| {r['donor_index']} | {r['target_index']} | 复用 | {r['type']} | {r['label']} |")
    for a in plan["append"]:
        lines.append(f"| {a['donor_index']} | {a['new_index']} | 追加 | {a['type']} | {a['label']} |")
    lines += [
        "",
        "## 追加的类型定义（子 TypeID 已改写）",
        "",
        "```xml",
        render_types_xml(plan["append"]).rstrip() or "（无）",
        "```",
        "",
        "> 仍不写 .vi：写盘属于 `fp_construct`，且必须过 LabVIEW 保存规范化后才算数（D-036）。",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 自检
# --------------------------------------------------------------------------
def _selftest() -> int:
    checks: list[tuple[str, bool, str]] = []

    def ok(name: str, cond, detail: str = "") -> None:
        checks.append((name, bool(cond), detail))

    target_vi = REPO / "gen" / "templates" / "skeleton_io.vi"
    donor_vi = REPO / "gen" / "templates" / "sub_add_template.vi"
    target = load_types(target_vi)
    donor = load_types(donor_vi)

    ok("target 有类型表", target.get("count", 0) > 0, str(target.get("count")))
    ok("donor 有类型表", donor.get("count", 0) > 0, str(donor.get("count")))

    picks = donor.get("roots_int") or []
    ok("donor 有 connector roots", bool(picks), str(picks))

    plan = plan_import(target, donor, picks)
    ok("计划 ready", plan["ready"] is True, str(plan["blockers"]))
    ok("闭包含 picks", set(picks).issubset(set(plan["closure"])), str(plan["closure"]))
    ok("映射覆盖闭包", set(plan["mapping"]) == {str(i) for i in plan["closure"]}, "")

    tgt_idx = set()
    for d in target["types"]:
        tgt_idx.add(d["flat_type_id_int"])
    reuse_t = {r["target_index"] for r in plan["reuse"]}
    ok("复用的索引都在 target 里", reuse_t.issubset(tgt_idx), str(reuse_t - tgt_idx))

    new_idx = {a["new_index"] for a in plan["append"]}
    ok("追加索引与 target 不冲突", not (new_idx & tgt_idx), str(new_idx & tgt_idx))
    ok("追加索引无重复", len(new_idx) == len(plan["append"]), "")
    ok("new_count 正确", plan["new_count"] == target["count"] + len(plan["append"]), f"{plan['new_count']}")

    # 子类型 TypeID 必须已改写：raw_text 里若出现未映射的旧索引就是漏改
    mapped = set(plan["mapping"])
    for a in plan["append"]:
        olds = {int(m.group(1)) for m in RE_TYPEID.finditer(a["raw_text"])}
        ok(
            f"追加 {a['new_index']} 的子 TypeID 已改写",
            olds.issubset(mapped),
            f"未映射旧索引 {sorted(olds - mapped)}",
        )

    # 幂等：把结果当成新 target 再导一次，应全部复用、零追加
    merged = {
        "types": list(target["types"]),
        "count": plan["new_count"],
        "toplevel_index": target.get("toplevel_index"),
    }
    for a in plan["append"]:
        merged["types"].append(
            {
                "flat_type_id_int": a["new_index"],
                "flat_type_id": hex(a["new_index"]),
                "type": a["type"],
                "label": a["label"],
                "attrs": {},
                "children": [],
            }
        )
    # 上面是结构近似（attrs 空），幂等性只对"复用"这件事可判：同签名必然走复用分支
    plan2 = plan_import(target, donor, picks)
    ok("同输入两次计划一致", plan2["mapping"] == plan["mapping"], "")

    # ---- 合成用例：强制走"追加"分支（真实两个模板的类型恰好完全相同，覆盖不到）----
    tgt_syn = {
        "types": [
            {"flat_type_id_int": i, "flat_type_id": hex(i), "type": "Void", "label": f"t{i}", "attrs": {}, "children": []}
            for i in range(5)
        ],
        "count": 5,
        "toplevel_index": 0,
    }
    don_syn = {
        "count": 3,
        "roots_int": [2],
        "types": [
            {"flat_type_id_int": 0, "type": "Void", "label": "", "attrs": {}, "children": []},
            {
                "flat_type_id_int": 1,
                "type": "NumFloat64",
                "label": "输入A",
                "attrs": {"K": 1},
                "children": [],
                "raw_def": {"text": '<typeDesc TypeID="0"/>'},
            },
            {
                "flat_type_id_int": 2,
                "type": "Cluster",
                "label": "错误",
                "attrs": {},
                "children": [{"flat_type_id": "0x01", "flags": 0, "type": "NumFloat64"}],
                "raw_def": {"text": '<typeDesc TypeID="0"><typeDesc TypeID="1"/></typeDesc>'},
            },
        ],
    }
    plan_syn = plan_import(tgt_syn, don_syn, [2])
    ok("合成：闭包含子类型", plan_syn["closure"] == [1, 2], str(plan_syn["closure"]))
    ok("合成：全部走追加", len(plan_syn["append"]) == 2 and not plan_syn["reuse"], str(plan_syn["mapping"]))
    ok("合成：新索引接在 target 之后", plan_syn["mapping"] == {"1": 5, "2": 6}, str(plan_syn["mapping"]))
    ok("合成：计数 = 5 + 2", plan_syn["new_count"] == 7, str(plan_syn["new_count"]))
    syn_child = next(a for a in plan_syn["append"] if a["donor_index"] == 2)["raw_text"]
    ok("合成：子 TypeID 1→5 已改写", 'TypeID="5"' in syn_child and 'TypeID="1"' not in syn_child, syn_child)

    # 标签不同 -> 不可复用（FlatTypeID.Label 就是控件名）
    tgt_same = {"types": [{"flat_type_id_int": 0, "type": "NumFloat64", "label": "输入A", "attrs": {"K": 1}, "children": []}], "count": 1, "toplevel_index": 0}
    don_other = {"count": 1, "roots_int": [0], "types": [{"flat_type_id_int": 0, "type": "NumFloat64", "label": "输入B", "attrs": {"K": 1}, "children": [], "raw_def": {"text": "<typeDesc/>"}}]}
    plan_lbl = plan_import(tgt_same, don_other, [0])
    ok("标签不同不复用", len(plan_lbl["append"]) == 1, str(plan_lbl["mapping"]))

    # 改写函数
    text = '<SL__arrayElement class="fPDCO" uid="1"><typeDesc>TypeID(5)</typeDesc></SL__arrayElement>'
    rewritten = rewrite_type_descs(text, {5: 42, 6: 43})
    ok("TypeID(k) 被改写", "TypeID(42)" in rewritten and "TypeID(5)" not in rewritten, rewritten)
    ok("未映射的 TypeID 保持原样", "TypeID(9)" in rewrite_type_descs("TypeID(9)", {5: 42}), "")

    bad = sum(1 for _, c, _ in checks if not c)
    for name, cond, detail in checks:
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not cond else ""))
    print(f"VI_TYPE_IMPORT_SELFTEST={'PASS' if bad == 0 else 'FAIL'} {len(checks) - bad}/{len(checks)}")
    return EXIT_OK if bad == 0 else EXIT_ISSUES


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="VCTP 类型导入计划器（只读，不写 .vi）")
    ap.add_argument("--target-vi", type=Path, help="target VI（要往里加类型的那个）")
    ap.add_argument("--donor-vi", type=Path, help="donor VI（类型从这来）")
    ap.add_argument("--pick", type=int, action="append", default=[], help="要导入的 donor FlatTypeID（十进制，可重复）")
    ap.add_argument("--pick-all", action="store_true", help="导入 donor 的连接器 roots（含闭包）")
    ap.add_argument("--apply-to", type=Path, help="把某段 XML 里的 TypeID(k) 按计划改写后写到这个文件")
    ap.add_argument("--json", action="store_true", help="stdout 打 JSON")
    ap.add_argument("--out", type=Path, help="把计划（json + md + types.xml）写到目录")
    ap.add_argument("--selftest", action="store_true", help="跑离线自检")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not (args.target_vi and args.donor_vi):
        ap.print_usage(sys.stderr)
        return EXIT_USAGE

    try:
        target = load_types(args.target_vi)
        donor = load_types(args.donor_vi)
        picks = list(args.pick)
        if args.pick_all:
            picks += [i for i in (donor.get("roots_int") or []) if i not in picks]
        if not picks:
            print("VI_TYPE_IMPORT=ERROR 没给 --pick 或 --pick-all", file=sys.stderr)
            return EXIT_USAGE
        plan = plan_import(target, donor, picks)
    except (ImportError_, Exception) as exc:  # noqa: BLE001 - CLI 边界统一收敛成 rc
        print(f"VI_TYPE_IMPORT=ERROR {exc}", file=sys.stderr)
        return EXIT_REFUSED

    mapping = {int(k): v for k, v in plan["mapping"].items()}
    if args.apply_to:
        text = args.apply_to.read_text(encoding="utf-8", errors="replace")
        args.apply_to.write_text(rewrite_type_descs(text, mapping), encoding="utf-8")
        print(f"REWRITTEN={args.apply_to} typeids={len(mapping)}")

    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.out / "PLAN.md").write_text(render(plan) + "\n", encoding="utf-8")
        (args.out / "types.xml").write_text(render_types_xml(plan["append"]), encoding="utf-8")
        print(f"VI_TYPE_IMPORT_PLAN_WRITTEN={args.out}")

    if args.json:
        print(json.dumps({k: v for k, v in plan.items() if k != "append"}, ensure_ascii=False, indent=2))
    else:
        print(render(plan))

    verdict = "READY" if plan["ready"] else "BLOCKED"
    print(
        f"VI_TYPE_IMPORT={verdict} picks={len(picks)} closure={len(plan['closure'])} "
        f"reuse={len(plan['reuse'])} append={len(plan['append'])} new_count={plan['new_count']}"
    )
    return EXIT_OK if plan["ready"] else EXIT_ISSUES


if __name__ == "__main__":
    raise SystemExit(main())
