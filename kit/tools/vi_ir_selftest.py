#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vi_ir_selftest.py --- `tools/vi_ir.py` 的自检 / 验收（M3-a 静态半程）

不需要 LabVIEW、不调用 COM/VBS、不改任何输入文件：只读 `.vi` 并用纯 Python 解析。
覆盖 4 组断言（外加产物一致性、.llb 降级、只读性、JSON schema）：

  G1  vi.lib 复杂连接器：`Add or Remove File Extension.vi`
      —— 12 槽满槽位数组但只有 4 个已接端子（index=1/3/9/11，不是 0..3）
  G2  vi.lib 简单连接器：`Degrees to Radians (Scalar DBL).vi`（4 槽 2 端子）
  G3  项目模板：`gen/templates/sub_add_template.vi`（3 端子）
      —— 与 `gen/scripts/subvi_gen.py` 的类型图纯函数
      （`CONP_RE` / `vctp_def_spans` / `parse_toplevel` / `nested_typeids`）
      独立复算交叉验证（同一份真相，两条独立代码路径）；
      并与 docs 记录的 `pattern=0x10 / conId=4802 / cons=[164,124,72]` 逐项比对
  G4  生成物：`gen/out/batch_subvi_call3.vi`（12 槽但 0 端子 + 调用依赖表）、
      `batch_subvi_call3_callee.vi`（模板拷贝 → 端子表应与模板一致）、
      `Point to Distance on Board.vi`（LV **23**.0.0 旧版本文件）

用法
----
    python -X utf8 tools/vi_ir_selftest.py            # 全部断言
    python -X utf8 tools/vi_ir_selftest.py -v         # 每项都打印明细

退出码：0 = 全部通过；1 = 有失败；2 = 前置条件缺失（找不到 pylabview / 无任何样例）

设计约束
--------
* 样例路径全部相对仓库根定位；vi.lib 样例允许用环境变量 `LABVIEW_DIR` 覆盖
  （默认 `C:\\Program Files (x86)\\National Instruments\\LabVIEW 2025`），
  非本机/无 LabVIEW 时这些断言记 SKIP 而不是 FAIL。
* 只调用 `vi_ir.analyze()`（只读）；解包目录用 vi_ir 自己的 `_make_tmpdir()`
  （避开 `tempfile.mkdtemp()` 在受限沙箱下不可写的问题），退出前删除。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(REPO / "gen" / "scripts"))

import subvi_gen as sg  # noqa: E402  (纯函数交叉验证用；实测 import 无 COM 副作用)
import vi_ir  # noqa: E402  (同目录)
import vi_type_remap  # noqa: E402  (同目录；--types 适配层 + plan_remap)

DEFAULT_LV = r"C:\Program Files (x86)\National Instruments\LabVIEW 2025"
LV_ROOT = Path(os.environ.get("LABVIEW_DIR") or DEFAULT_LV)
VILIB = LV_ROOT / "vi.lib"

G = {"addrem": VILIB / "Utility" / "Add or Remove File Extension.vi",
     "degrad": VILIB / "Utility" / "AngleManip" / "Degrees to Radians (Scalar DBL).vi",
     "ltball": VILIB / "Utility" / "File.llb",
     "subadd": REPO / "gen" / "templates" / "sub_add_template.vi",
     "call3": REPO / "gen" / "out" / "batch_subvi_call3.vi",
     "callee": REPO / "gen" / "out" / "batch_subvi_call3_callee.vi",
     "ptd": REPO / "gen" / "out" / "Point to Distance on Board.vi"}

# --------------------------------------------------------------- 断言收集器
RESULTS: list[tuple[str, str, str, str]] = []  # (status, group, name, detail)
VERBOSE = "-v" in sys.argv[1:] or "--verbose" in sys.argv[1:]


def check(group: str, name: str, cond, detail: str = "") -> bool:
    ok = bool(cond)
    RESULTS.append(("PASS" if ok else "FAIL", group, name, detail))
    if VERBOSE or not ok:
        print("  %-4s %-8s %-34s %s" % (RESULTS[-1][0], group, name, detail))
    return ok


def skip(group: str, name: str, why: str) -> None:
    RESULTS.append(("SKIP", group, name, why))
    print("  SKIP %-8s %-34s %s" % (group, name, why))


def eq(group: str, name: str, got, want) -> bool:
    return check(group, name, got == want, "got=%r want=%r" % (got, want))


# ------------------------------------------------ subvi_gen 独立复算交叉验证
def sg_connector_children(main_text: str) -> dict:
    """用 subvi_gen 的纯函数从同一份 main.xml 复算连接器子槽位。

    返回 {"conp_tid", "conn_ft", "slots": [(flat_type_id, name, type)...]}；
    CONP_RE 不匹配（XML 形状变化）时返回 {"error": ...}。
    """
    m = sg.CONP_RE.search(main_text)
    if not m:
        return {"error": "subvi_gen.CONP_RE 未匹配到 CONP 段"}
    spans = sg.vctp_def_spans(main_text)
    defs = [main_text[a:b] for a, b in spans]
    tl = sg.parse_toplevel(main_text)
    conp_tid = int(m.group(1))
    conn_ft = tl.get(conp_tid)
    if conn_ft is None:
        return {"error": "CONP TypeID=%d 不在 TopLevel" % conp_tid}
    slots = []
    for c in sg.nested_typeids(defs[conn_ft]):
        raw = defs[c] if c < len(defs) else ""
        mm = re.search(r'Label="([^"]*)"', raw)
        name = vi_ir.decode_label(mm.group(1))[0] if mm else None
        slots.append((c, name, sg.type_name(raw)))
    return {"conp_tid": conp_tid, "conn_ft": conn_ft, "slots": slots}


def collect(vi: Path, outdir: Path) -> tuple[dict, str]:
    """一次解包 + 解析，返回 (IR, main.xml 文本)。"""
    ir = vi_ir.analyze(vi, outdir=outdir)
    text = (outdir / "main.xml").read_text(encoding="utf-8", errors="replace")
    return ir, text


# ------------------------------------------------------------------- 各组断言
def g1_addrem(ir: dict, sg_info: dict) -> None:
    c = ir["connector"]
    terms = c["terminals"]
    names = [t["name"] for t in terms]
    eq("g1", "terminal_count", c["terminal_count"], 4)
    eq("g1", "slot_count/cons_total", (c["slot_count"], c["cons_total"]), (12, 12))
    eq("g1", "indices(按槽位)", [t["index"] for t in terms], [1, 3, 9, 11])
    eq("g1", "names", names,
       ["Without extension", "With extension",
        "File extension with period", "File name with or without extension"])
    eq("g1", "directions", [t["direction"] for t in terms],
       ["output", "output", "input", "input"])
    eq("g1", "types", sorted({t["type"] for t in terms}), ["String"])
    eq("g1", "conId", c["con_id"], 4815)
    eq("g1", "pattern", c["pattern"], "0x78")
    check("g1", "转2方向双信号一致(Flags vs objFlags)",
          all(t["direction_crosscheck"] is True for t in terms),
          "crosscheck=%r" % [t["direction_crosscheck"] for t in terms])
    # 交叉验证：subvi_gen 复算出的 12 个槽位里，非 Void 槽位应与 IR 端子逐一对应
    if "error" in sg_info:
        check("g1", "subvi_gen 交叉验证", False, sg_info["error"])
    else:
        non_void = [(i, s) for i, s in enumerate(sg_info["slots"]) if s[1]]
        eq("g1", "subvi_gen 槽位数", len(sg_info["slots"]), 12)
        eq("g1", "subvi_gen 非Void槽位", [i for i, _ in non_void], [1, 3, 9, 11])
        eq("g1", "subvi_gen 名称与IR一致", [s[1] for _, s in non_void], names)
        eq("g1", "subvi_gen 类型与IR一致", [s[2] for _, s in non_void],
           [t["type"] for t in terms])


def g2_degrad(ir: dict, sg_info: dict) -> None:
    c = ir["connector"]
    terms = c["terminals"]
    eq("g2", "terminal_count", c["terminal_count"], 2)
    eq("g2", "slot_count", c["slot_count"], 4)
    eq("g2", "indices", [t["index"] for t in terms], [1, 3])
    eq("g2", "names", [t["name"] for t in terms], ["angle (rad)", "angle (deg)"])
    eq("g2", "directions", [t["direction"] for t in terms], ["output", "input"])
    eq("g2", "types", sorted({t["type"] for t in terms}), ["NumFloat64"])
    eq("g2", "conId", c["con_id"], 4805)
    if "error" in sg_info:
        check("g2", "subvi_gen 交叉验证", False, sg_info["error"])
    else:
        non_void = [(i, s) for i, s in enumerate(sg_info["slots"]) if s[1]]
        eq("g2", "subvi_gen 非Void槽位", [i for i, _ in non_void], [1, 3])
        eq("g2", "subvi_gen 名称与IR一致", [s[1] for _, s in non_void],
           [t["name"] for t in terms])


def g3_subadd(ir: dict, sg_info: dict) -> None:
    c = ir["connector"]
    terms = c["terminals"]
    eq("g3", "terminal_count", c["terminal_count"], 3)
    eq("g3", "indices", [t["index"] for t in terms], [0, 1, 2])
    eq("g3", "names", [t["name"] for t in terms], ["结果", "输入B", "输入A"])
    eq("g3", "directions", [t["direction"] for t in terms],
       ["output", "input", "input"])
    eq("g3", "pattern(文档=0x10)", c["pattern"], "0x10")
    eq("g3", "conId(文档=4802)", c["con_id"], 4802)
    eq("g3", "cons uid 顺序(文档=[164,124,72])",
       [t["dco_uid"] for t in terms], [164, 124, 72])
    ctrl = {r["name"]: r["uid"] for r in ir["controls"]}
    ind = {r["name"]: r["uid"] for r in ir["indicators"]}
    eq("g3", "控件 uid(输入A/输入B)", (ctrl.get("输入A"), ctrl.get("输入B")), (72, 124))
    eq("g3", "指示器 uid(结果)", ind.get("结果"), 164)
    check("g3", "控件/指示器均标注 on_connector",
          all(r["on_connector"] for r in ir["controls"] + ir["indicators"]),
          "on_connector=%r" % [r["on_connector"]
                               for r in ir["controls"] + ir["indicators"]])
    if "error" in sg_info:
        check("g3", "subvi_gen 交叉验证", False, sg_info["error"])
    else:
        eq("g3", "subvi_gen 子槽位数", len(sg_info["slots"]), 3)
        eq("g3", "subvi_gen FlatTypeID 顺序",
           [s[0] for s in sg_info["slots"]], [t["flat_type_id"] for t in terms])
        eq("g3", "subvi_gen 名称与IR一致",
           [s[1] for s in sg_info["slots"]], [t["name"] for t in terms])
        eq("g3", "subvi_gen 类型与IR一致",
           [s[2] for s in sg_info["slots"]], [t["type"] for t in terms])
    # docs 三处记录（独立于解析器的"人写真相"，用于发现回归）
    handoff = (REPO / "docs" / "HANDOFF_SUBVI_NEXT.md").read_text(
        encoding="utf-8", errors="replace")
    check("g3", "docs/HANDOFF_SUBVI_NEXT 0=结果出、1=输入B、2=输入A",
          bool(re.search(r"0=结果出?、1=输入B、2=输入A", handoff)),
          "")
    report = (REPO / "docs" / "REPORT.md").read_text(
        encoding="utf-8", errors="replace")
    check("g3", "docs/REPORT Pattern=0x10 且 conId=4802 且 0=结果(输出)",
          ("Pattern=0x10" in report and "conId=4802" in report
           and "0=结果(输出)" in report), "")
    tpl_md = (REPO / "docs" / "skills" / "labview-template-extract" /
              "references" / "templates.md").read_text(
        encoding="utf-8", errors="replace")
    check("g3", "docs/templates.md conId=4802、cons=[164,124,72]",
          "conId=4802" in tpl_md and "cons=[164,124,72]" in tpl_md, "")


def g4_call3(ir: dict, sg_info: dict) -> None:
    c = ir["connector"]
    eq("g4", "terminal_count(未接连接器)", c["terminal_count"], 0)
    eq("g4", "slot_count/cons_total", (c["slot_count"], c["cons_total"]), (12, 12))
    codes = {d["code"] for d in ir["degradations"]}
    check("g4", "降级含 conpane_no_assignments",
          "conpane_no_assignments" in codes, "codes=%r" % sorted(codes))
    check("g4", "降级含 vits_raw（已知 LV 段退化）", "vits_raw" in codes,
          "codes=%r" % sorted(codes))
    refs = ir["subvi_refs"]
    eq("g4", "依赖条数(LIvi+LIbd 合并为 1)", len(refs), 1)
    if refs:
        r = refs[0]
        # 依赖名不是硬编码常量：`subvi_gen` 的 `link_name` 由**调用方模板**决定
        # （`sub_add_template_caller.vi` → `sub_add_template_caller_callee.vi`），
        # 早期构建曾按用例名命名（`batch_subvi_call3_callee.vi`）。这里只钉住
        # 真正重要的事：名字指向 `gen/out` 里**确实存在**的那个 callee，且路径是相对链接。
        check("g4", "依赖名形如 *_callee.vi", r["name"].endswith("_callee.vi"), r["name"])
        check("g4", "依赖名指向 gen/out 里真实存在的文件",
              (REPO / "gen" / "out" / r["name"]).is_file(), r["name"])
        check("g4", "依赖 kinds 同时含 IUVI+VIVI",
              {"IUVI", "VIVI"} <= set(r["kinds"]), "kinds=%r" % r["kinds"])
        eq("g4", "依赖 path_kind", r["path_kind"], "relative")
        eq("g4", "依赖 call_sites(LinkOffsetList)", r["call_sites"], ["0x00CD"])
        eq("g4", "依赖 path(空串=根 + 文件名)", r["path"], ["", r["name"]])
    ctrl = {r["name"] for r in ir["controls"]}
    ind = {r["name"] for r in ir["indicators"]}
    check("g4", "前面板控件名(接口 L-B)", {"输入A", "输入B"} <= ctrl, "ctrl=%r" % sorted(ctrl))
    check("g4", "前面板指示器名(接口 L-B)", "结果" in ind, "ind=%r" % sorted(ind))


def g5_consistency(ir_callee: dict, ir_ptd: dict, sg_ptd: dict) -> None:
    # 模板拷贝 = 同一份真相：3 端子且顺序/名称一致
    c = ir_callee["connector"]
    eq("g5", "callee(=subadd 模板拷贝) terminal_count", c["terminal_count"], 3)
    eq("g5", "callee 端子名", [t["name"] for t in c["terminals"]],
       ["结果", "输入B", "输入A"])
    eq("g5", "ptd terminal_count", ir_ptd["connector"]["terminal_count"], 4)
    eq("g5", "ptd 端子名", [t["name"] for t in ir_ptd["connector"]["terminals"]],
       ["结束像素", "开始像素", "方块大小", "缩放后的值"])
    eq("g5", "ptd 保存版本(LV 23 旧文件)", ir_ptd["lv_version"], "23.0.0")
    check("g5", "ptd 方向全部交叉一致",
          all(t["direction_crosscheck"] is True
              for t in ir_ptd["connector"]["terminals"]), "")
    if "error" in sg_ptd:
        check("g5", "ptd subvi_gen 交叉验证", False, sg_ptd["error"])
    else:
        eq("g5", "ptd subvi_gen 名称与IR一致",
           [s[1] for s in sg_ptd["slots"]],
           [t["name"] for t in ir_ptd["connector"]["terminals"]])


def g6_llb_and_readonly() -> None:
    try:
        vi_ir.analyze(G["ltball"])
    except vi_ir.Unsupported as exc:
        check("g6", ".llb 目录 → Unsupported", True, str(exc)[:100])
    else:
        check("g6", ".llb 目录 → Unsupported", False, "未抛 Unsupported")
    rc = vi_ir.main([str(G["ltball"])])
    eq("g6", "CLI 退出码 3", rc, 3)


def g7_schema(irs: dict[str, dict]) -> None:
    required = {"vi", "vi_name", "source_sha256", "lv_version", "rsrc", "connector",
                "controls", "indicators", "subvi_refs", "degradations", "status"}
    ok = all(required <= set(ir) for ir in irs.values())
    check("g7", "顶层字段齐备", ok, "missing=%r" % [sorted(required - set(ir))
                                                   for ir in irs.values()])
    check("g7", "JSON 往返一致",
          all(json.loads(json.dumps(ir)) == ir for ir in irs.values()), "")
    tkeys = {"index", "child", "name", "type", "direction", "flags",
             "dco_uid", "direction_crosscheck"}
    bad = [(name, t) for name, ir in irs.items()
           for t in ir["connector"]["terminals"] if not tkeys <= set(t)]
    check("g7", "端子字段齐备", not bad, "bad=%r" % bad[:2])
    check("g7", "只读：输入文件提取前后哈希不变",
          all(ir["source_changed_after_extract"] is False for ir in irs.values()),
          "changed=%r" % [n for n, ir in irs.items()
                          if ir.get("source_changed_after_extract")])
    check("g7", "只读：source_sha256 == 当前文件哈希",
          all(vi_ir.sha256_of(Path(ir["vi"])) == ir["source_sha256"]
              for ir in irs.values()), "")


def g8_types(main_texts: dict[str, str], irs: dict[str, dict]) -> None:
    """VCTP 类型表闭包（`vi_ir --types`）+ 与 subvi_gen 类型图函数交叉验证。"""
    docs: dict[str, dict] = {}
    counts: dict[str, int] = {}
    for key, text in main_texts.items():
        main = vi_ir.MainXml(text)
        docs[key] = vi_ir.build_types(main)
        counts[key] = len(main.defs)
    check("g8", "types 表非空且 count==VCTP 定义数",
          all(d["count"] > 0 and d["count"] == counts[k] for k, d in docs.items()),
          "counts=%r" % {k: (d["count"], counts[k]) for k, d in docs.items()})
    tkeys = {"flat_type_id", "flat_type_id_int", "type", "label", "pattern",
             "children", "children_count", "dimension", "raw_def", "attrs"}
    bad = [(k, i) for k, d in docs.items() for i, t in enumerate(d["types"])
           if not tkeys <= set(t)]
    check("g8", "类型条目字段齐备", not bad, "bad=%r" % bad[:2])
    by_ft = {k: {int(t["flat_type_id"], 16): t for t in d["types"]}
             for k, d in docs.items()}
    bad_ref = [(k, t["flat_type_id"], ch["flat_type_id"])
               for k, d in docs.items() for t in d["types"] for ch in t["children"]
               if ch["flat_type_id"] is not None
               and int(ch["flat_type_id"], 16) not in by_ft[k]]
    check("g8", "children 引用均在类型表内", not bad_ref, "bad=%r" % bad_ref[:3])
    bad_raw = [k for k, d in docs.items() for t in d["types"]
               if not (t["raw_def"]["text"].startswith("<TypeDesc")
                       and 'Type="' in t["raw_def"]["text"])]
    check("g8", "raw_def 是可深拷贝的 TypeDesc 文本", not bad_raw, str(bad_raw[:3]))
    bad_term = []
    for k, ir in irs.items():
        if k not in docs:
            continue
        for term in ir["connector"]["terminals"]:
            ft = term.get("flat_type_id")
            if ft is None:
                continue
            entry = by_ft[k].get(ft)
            if entry is None:
                bad_term.append((k, ft, "missing"))
            elif entry["type"] != term["type"]:
                bad_term.append((k, ft, entry["type"], term["type"]))
    check("g8", "types 与 terminals 的 FlatTypeID/类型一致", not bad_term,
          "bad=%r" % bad_term[:3])
    bad_top = [(k, d["toplevel_index"], irs[k]["connector"]["conp_index"])
               for k, d in docs.items() if k in irs
               and d["toplevel_index"] != irs[k]["connector"]["conp_index"]]
    check("g8", "toplevel_index == CONP 的 TopLevel Index", not bad_top,
          "bad=%r" % bad_top[:3])
    bad_void = [(k, ft) for k, d in docs.items() for ft in d["roots_int"]
                if by_ft[k][ft]["type"] == "Void"]
    check("g8", "roots 已剔除 Void 占位", not bad_void, "bad=%r" % bad_void[:3])
    check("g8", "roots ⊆ import_order",
          all(set(d["roots_int"]) <= set(d["import_order_int"]) for d in docs.values()),
          repr({k: (d["roots_int"], d["import_order_int"])
                for k, d in docs.items()
                if not set(d["roots_int"]) <= set(d["import_order_int"])})[:200])
    bad_order = {}
    for k, d in docs.items():
        if not d["import_order_int"]:
            continue
        theirs = vi_type_remap.import_order_via_subvi_gen(d)
        if list(d["import_order_int"]) != theirs:
            bad_order[k] = (d["import_order_int"], theirs)
    check("g8", "import_order == subvi_gen.collect_import_order（独立复算）",
          not bad_order, repr(bad_order)[:200])
    bad_defs = {}
    for k, d in docs.items():
        defs = vi_type_remap.defs_from_types(d)
        if len(defs) != max(by_ft[k]) + 1 or any(x is None for x in defs):
            bad_defs[k] = (len(defs), max(by_ft[k]))
    check("g8", "defs_from_types 适配层：连续索引且无缺号", not bad_defs,
          repr(bad_defs)[:200])


def g9_array_kind() -> None:
    """D-017：端子级/控件级数组 kind = `Array<元素>`；types 段仍是结构名 `Array`。"""
    tsa = REPO / "gen" / "templates" / "Test-SubVI-Add.vi"
    if not tsa.is_file():
        skip("g9", "tsa", "缺少样例 gen/templates/Test-SubVI-Add.vi")
        return
    tmp = vi_ir._make_tmpdir()
    try:
        ir, text = collect(tsa, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    terms = ir["connector"]["terminals"]
    kinds = {t["name"]: t["type"] for t in terms}
    check("g9", "数组端子 kind == Array<NumFloat64>",
          kinds.get("数组") == "Array<NumFloat64>", "kind=%r" % kinds.get("数组"))
    check("g9", "数值端子 kind 保持 NumFloat64",
          kinds.get("数值") == "NumFloat64", "kind=%r" % kinds.get("数值"))
    doc = vi_ir.MainXml(text)
    structs = sorted({doc.type_name(t["flat_type_id"]) for t in terms
                      if t.get("flat_type_id") is not None})
    check("g9", "types 段结构视图仍为裸 Array（D-017）",
          "Array" in structs, "struct=%r" % structs)
    fps = {r["name"]: r["type"] for r in (ir["controls"] + ir["indicators"])}
    check("g9", "FP 控件/指示器 kind 同样带元素类型",
          fps.get("数组") == "Array<NumFloat64>", "fp=%r" % fps.get("数组"))
    # 合成 VCTP：元素类型不同的数组要展开；空元素数组退回裸 Array
    synthetic = (
        '<VCTP>\n<Section Index="0" Format="inline">\n'
        '<!-- FlatTypeID 0: TypeDesc -->\n'
        '<TypeDesc Type="NumInt32" Format="inline" />\n'
        '<!-- FlatTypeID 1: TypeDesc -->\n'
        '<TypeDesc Type="Array" Format="inline">\n'
        '<TypeDesc TypeID="0" />\n</TypeDesc>\n'
        '<!-- FlatTypeID 2: TypeDesc -->\n'
        '<TypeDesc Type="Array" Format="inline" />\n'
        '</Section>\n</VCTP>\n'
    )
    fake = vi_ir.MainXml(synthetic)
    check("g9", "合成 VCTP：Array<NumInt32> 展开、空元素退回 Array",
          fake.kind_name(1) == "Array<NumInt32>" and fake.kind_name(2) == "Array",
          "kind1=%r kind2=%r" % (fake.kind_name(1), fake.kind_name(2)))


# ------------------------------------------------------------------- 主流程
def main() -> int:
    vi_ir._ensure_utf8_stdout()
    t0 = time.time()
    print("vi_ir_selftest: repo=%s" % REPO)
    print("  vi_ir   = %s" % vi_ir.__file__)
    print("  subvi_gen = %s" % sg.__file__)
    print("  LabVIEW = %s" % LV_ROOT)

    missing = [k for k, p in G.items() if not p.exists()]
    if missing:
        print("WARN: 缺少样例 %s（将被跳过）" % ", ".join(missing))
    if not G["subadd"].exists():
        print("ERROR: 找不到必需样例 %s" % G["subadd"], file=sys.stderr)
        return 2

    irs: dict[str, dict] = {}
    texts: dict[str, str] = {}
    sg_infos: dict[str, dict] = {}
    tmpdirs: list[Path] = []
    try:
        for key in ("addrem", "degrad", "subadd", "call3", "callee", "ptd"):
            if key in ("addrem", "degrad") and not G[key].exists():
                skip("g1/g2", key, "样例不存在（未安装对应 LabVIEW/vi.lib）")
                continue
            if not G[key].exists():
                skip("g4/g5", key, "样例不存在")
                continue
            tmp = vi_ir._make_tmpdir()
            tmpdirs.append(tmp)
            ir, text = collect(G[key], tmp)
            irs[key] = ir
            texts[key] = text
            sg_infos[key] = sg_connector_children(text)
            print("  [ok] %-8s %-40s 端子=%d 槽位=%d 依赖=%d"
                  % (key, Path(ir["vi"]).name,
                     ir["connector"]["terminal_count"],
                     ir["connector"]["slot_count"], len(ir["subvi_refs"])))

        print("\nG1  vi.lib 复杂连接器（12 槽 4 端子，index 非 0..3）")
        if "addrem" in irs:
            g1_addrem(irs["addrem"], sg_infos["addrem"])
        print("G2  vi.lib 简单连接器（4 槽 2 端子）")
        if "degrad" in irs:
            g2_degrad(irs["degrad"], sg_infos["degrad"])
        print("G3  项目模板 3 端子 + subvi_gen 交叉验证 + docs 对照")
        g3_subadd(irs["subadd"], sg_infos["subadd"])
        print("G4  生成物：0 端子（未接连接器）+ 调用依赖表")
        if "call3" in irs:
            g4_call3(irs["call3"], sg_infos["call3"])
        else:
            skip("g4", "call3", "样例不存在")
        print("G5  产物一致性（模板拷贝 / LV23 旧文件）")
        if "callee" in irs and "ptd" in irs:
            g5_consistency(irs["callee"], irs["ptd"], sg_infos["ptd"])
        else:
            skip("g5", "callee/ptd", "样例不存在")
        print("G6  .llb 目录降级")
        if G["ltball"].exists():
            g6_llb_and_readonly()
        else:
            skip("g6", "ltb", "vi.lib/Utility/File.llb 不存在")
        print("G7  JSON schema + 只读性")
        g7_schema(irs)
        print("G8  VCTP 类型表闭包（--types）+ subvi_gen 交叉验证")
        g8_types(texts, irs)
        print("G9  D-017 数组 kind：端子级 Array<元素>，types 段仍为结构名 Array")
        g9_array_kind()
    finally:
        for d in tmpdirs:
            shutil.rmtree(d, ignore_errors=True)

    n_pass = sum(1 for r in RESULTS if r[0] == "PASS")
    n_fail = sum(1 for r in RESULTS if r[0] == "FAIL")
    n_skip = sum(1 for r in RESULTS if r[0] == "SKIP")
    dt = time.time() - t0
    print("\n" + "-" * 72)
    if n_fail:
        print("失败项：")
        for st, grp, name, detail in RESULTS:
            if st == "FAIL":
                print("  FAIL %-8s %-34s %s" % (grp, name, detail))
        print("VI_IR_SELFTEST=FAIL %d/%d  (skipped %d, %.1fs)"
              % (n_pass, n_pass + n_fail, n_skip, dt))
        return 1
    print("VI_IR_SELFTEST=PASS %d/%d  (skipped %d, %.1fs)"
          % (n_pass, n_pass, n_skip, dt))
    return 0


if __name__ == "__main__":
    sys.exit(main())
