#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T5 骨架生成器：FP 控件三件套（FPHb fPDCO + BD fPTerm + 引用）参数化克隆

能力：
  - rename: 重命名既有控件标签（如 输入A=温度）
  - add-num: 新增数值输入控件（克隆既有输入控件三件套，带自定义标签/位置）
输出：
  - extract/<name>/（可直接给 prim_gen 当 skeleton 用）
  - extract/<name>/fp_terms.json（FP 端点名→uid，含新增控件）
  - templates/<name>.vi（新骨架 VI，COM 加载验证）

用法:
  python skeleton_gen.py build --name t5_custom --rename "输入A=温度;输入B=湿度;结果=露点" --add-num "输入C" --pos 520,300
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import INDENT_OF, find_block  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from fixtext import encode_lv  # noqa: E402
from prim_gen import Allocator, log  # noqa: E402

SKL_DIR = GEN_DIR / "extract" / "skeleton"
TEMPLATES = GEN_DIR / "templates"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
OPEN_VBS = Path(__file__).resolve().parent / "open_vi.vbs"

# 既有控件（标签 → FPHb fPDCO uid / BD fPTerm uid）
CTRL_MAP = {
    "输入A": {"fp": 60, "bd": 62},
    "输入B": {"fp": 87, "bd": 89},
    "结果": {"fp": 201, "bd": 203},
}
TEXT_RE = re.compile(r'<text>"[^"]*"</text>')
UID_TAG = re.compile(r'uid="(\d+)"')


def replace_first_text(block, new_label):
    enc = encode_lv(new_label)
    return TEXT_RE.sub('<text>"%s"</text>' % enc, block, count=1)


def shift_first_bounds(block, new_xy):
    m = re.search(r"<bounds>\(([^)]*)\)</bounds>", block)
    if not m:
        raise ValueError("块内无 bounds")
    nums = [int(x) for x in m.group(1).split(",")]
    w, h = nums[2] - nums[0], nums[3] - nums[1]
    x, y = new_xy
    new = "%d, %d, %d, %d" % (x, y, x + w, y + h)
    return block[:m.start(1)] + new + block[m.end(1):]


def remap_uids(text, mapping):
    return UID_TAG.sub(lambda m: 'uid="%d"' % mapping[int(m.group(1))], text)


def load_blocks(path, uid):
    lines = path.read_text(encoding="utf-8").split("\n")
    loc = find_block(lines, uid)
    if not loc:
        raise KeyError("%s 中找不到 uid=%d" % (path.name, uid))
    return lines, loc[0], loc[1], "\n".join(lines[loc[0]:loc[1] + 1])


def bump_elements(lines, idx, delta):
    m = re.search(r'elements="(\d+)"', lines[idx])
    lines[idx] = lines[idx][:m.start(1)] + str(int(m.group(1)) + delta) + lines[idx][m.end(1):]


def build(name, renames=None, add_nums=None, source=None):
    skl = Path(source) if source else SKL_DIR
    if not (skl / "skl.xml").exists():
        log("失败：骨架不存在 %s" % skl)
        return False, None, None
    out_dir = GEN_DIR / "extract" / name
    out_vi = TEMPLATES / (name + ".vi")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for p in skl.iterdir():
        if p.is_file() and not p.name.endswith(".bak"):
            shutil.copy2(p, out_dir / p.name)

    main_f = out_dir / "skl.xml"
    fphb_f = out_dir / "skl_FPHb.xml"
    bdhb_f = out_dir / "skl_BDHb.xml"
    main_text = main_f.read_text(encoding="utf-8")
    muid_m = re.search(r'(<MUID>\s*<!--[^>]*-->\s*<Section Index="0" Value=")(\d+)(")', main_text)
    if not muid_m:
        log("失败：主 XML 无 MUID")
        return False, None, None
    uid_alloc = Allocator(int(muid_m.group(2)) + 1)

    # ---- FPHb：重命名 ----
    flines = fphb_f.read_text(encoding="utf-8").split("\n")
    for old, new in (renames or {}).items():
        if old not in CTRL_MAP:
            log("失败：未知控件名 %s（可用：%s）" % (old, list(CTRL_MAP)))
            return False, None, None
        uid = CTRL_MAP[old]["fp"]
        loc = find_block(flines, uid)
        block = "\n".join(flines[loc[0]:loc[1] + 1])
        block2 = replace_first_text(block, new)
        if block2 == block:
            log("失败：控件 %s(fPDCO %d) 未找到标签文本" % (old, uid))
            return False, None, None
        flines[loc[0]:loc[1] + 1] = block2.split("\n")
        # 关键：VI Server 名称来自主 XML 中该类型槽的 Label（FlatTypeID 的 Label）
        main_text = main_text.replace('Label="%s"' % encode_lv(old),
                                      'Label="%s"' % encode_lv(new))
        log("重命名: %s -> %s（FPHb + 类型标签）" % (old, new))

    # ---- 新控件类型槽准备（堆 TypeID / TopLevel 行 / FlatTypeID 定义）----
    slice_m0 = re.search(r'<TypeDescSlice IndexShift="3" Count="(\d+)" />', main_text)
    heap_cnt0 = int(slice_m0.group(1))
    heap_new = heap_cnt0 + 1
    flat_new = 6

    # ---- FPHb：新增数值输入控件（克隆 输入A 的 fPDCO）----
    fp_terms = {"IN_A": 62, "IN_B": 89, "RESULT": 203}
    bd_adds = []
    if add_nums:
        src_lines, s, e, src_block = load_blocks(fphb_f, CTRL_MAP["输入A"]["fp"])
        for i, spec in enumerate(add_nums):
            label = spec["label"]
            pos = spec.get("pos", (520, 300))
            old_uids = []
            for m in UID_TAG.finditer(src_block):
                v = int(m.group(1))
                if v not in old_uids:
                    old_uids.append(v)
            mapping = {u: uid_alloc() for u in old_uids}
            blk = remap_uids(src_block, mapping)
            blk = replace_first_text(blk, label)
            blk = shift_first_bounds(blk, pos)
            # 新控件独立类型槽：fPDCO 与 ddo 各占一个 heap，但都映射到同一个新 FlatTypeID
            # （原控件即如此：fPDCO/ddo 两个 heap -> 同一 FT，FT 的 Label = VI Server 名）
            fp_heap = heap_new + 2 * i
            ddo_heap = fp_heap + 1
            flat_id = flat_new + i
            _vals = iter([fp_heap, ddo_heap])
            blk = re.sub(r"<typeDesc>TypeID\(\d+\)</typeDesc>",
                         lambda mm: "<typeDesc>TypeID(%d)</typeDesc>" % next(_vals, fp_heap), blk)
            spec["heap_slot"] = fp_heap
            spec["ddo_heap"] = ddo_heap
            spec["flat_id"] = flat_id
            new_fp_uid = mapping[CTRL_MAP["输入A"]["fp"]]
            # 插入 pane.zPlaneList
            i_zl = next(i2 for i2, l in enumerate(flines) if "<zPlaneList elements=" in l)
            bump_elements(flines, i_zl, 1)
            i_zl_end = next(i2 for i2 in range(i_zl + 1, len(flines)) if "</zPlaneList>" in flines[i2])
            flines[i_zl_end:i_zl_end] = blk.split("\n")
            # 插入 supC.ddoList
            i_dl = next(i2 for i2, l in enumerate(flines) if "<ddoList elements=" in l)
            bump_elements(flines, i_dl, 1)
            i_dl_end = next(i2 for i2 in range(i_dl + 1, len(flines)) if "</ddoList>" in flines[i2])
            ind = " " * INDENT_OF(flines[i_dl_end - 1])
            flines.insert(i_dl_end, ind + '<SL__arrayElement uid="%d" />' % new_fp_uid)
            bd_adds.append({"label": label, "fp_uid": new_fp_uid, "pos": pos,
                            "heap_slot": fp_heap, "ddo_heap": ddo_heap, "flat_id": flat_id,
                            "term_key": "IN_%s" % chr(ord("C") + i)})
            log("新增控件: %s（fPDCO uid=%d，位置 %s）" % (label, new_fp_uid, pos))
    fphb_f.write_text("\n".join(flines), encoding="utf-8", newline="\n")

    # ---- BDHb：新增控件对应的 fPTerm（克隆 输入A 的 BD 端子）----
    if bd_adds:
        blines = bdhb_f.read_text(encoding="utf-8").split("\n")
        src_lines, s, e, src_term = load_blocks(bdhb_f, CTRL_MAP["输入A"]["bd"])
        for spec in bd_adds:
            old_uids = []
            for m in UID_TAG.finditer(src_term):
                v = int(m.group(1))
                if v not in old_uids:
                    old_uids.append(v)
            mapping = {u: uid_alloc() for u in old_uids}
            blk = remap_uids(src_term, mapping)
            blk = re.sub(r'<dco uid="\d+" />', '<dco uid="%d" />' % spec["fp_uid"], blk)
            blk = shift_first_bounds(blk, spec["pos"])
            new_term_uid = mapping[CTRL_MAP["输入A"]["bd"]]
            spec["term_uid"] = new_term_uid
            fp_terms[spec["term_key"]] = new_term_uid
            # sRN 7 termList：计数 +1 并插入
            loc = find_block(blines, 7)
            tl_close = None
            for i2 in range(loc[1] - 1, loc[0], -1):
                if blines[i2].strip() == "</termList>":
                    tl_close = i2
                    break
            for i2 in range(loc[0], loc[1] + 1):
                if "<termList elements=" in blines[i2]:
                    bump_elements(blines, i2, 1)
                    break
            blines[tl_close:tl_close] = blk.split("\n")
            # zPlaneList 引用
            i_zl = next(i2 for i2, l in enumerate(blines) if "<zPlaneList elements=" in l)
            bump_elements(blines, i_zl, 1)
            i_zl_end = next(i2 for i2 in range(i_zl + 1, len(blines)) if "</zPlaneList>" in blines[i2])
            blines.insert(i_zl_end, '      <SL__arrayElement uid="%d" />' % new_term_uid)
            log("新增 BD 端子: %s（fPTerm uid=%d）" % (spec["label"], new_term_uid))
        new_text = "\n".join(blines)
        try:
            ET.fromstring(new_text)
        except ET.ParseError as ex:
            log("失败：BDHb 解析错误 %s" % ex)
            return False, None, None
        bdhb_f.write_text(new_text, encoding="utf-8", newline="\n")
        try:
            ET.fromstring("\n".join(flines))
        except ET.ParseError as ex:
            log("失败：FPHb 解析错误 %s" % ex)
            return False, None, None

    # ---- 主 XML：新增控件的类型槽（堆计数/注释/FlatTypeID 定义/TopLevel 行）----
    if bd_adds:
        slice_m = re.search(r'<TypeDescSlice IndexShift="3" Count="(\d+)" />', main_text)
        old_cnt = int(slice_m.group(1))
        comments = "".join(
            '      <!-- Heap TypeID %2d = Consolidated TypeID %2d: NumFloat64 (fPDCO) -->\n'
            '      <!-- Heap TypeID %2d = Consolidated TypeID %2d: NumFloat64 (ddo) -->\n'
            % (spec["heap_slot"], spec["heap_slot"] + 2,
               spec["ddo_heap"], spec["ddo_heap"] + 2) for spec in bd_adds)
        main_text = (main_text[:slice_m.start()] + comments +
                     '<TypeDescSlice IndexShift="3" Count="%d" />' % (old_cnt + 2 * len(bd_adds)) +
                     main_text[slice_m.end():])
        tl_i = main_text.index("      <TopLevel>")
        defs = "".join(
            '      <!-- FlatTypeID %d: Type Descriptor with single number as data -->\n'
            '      <TypeDesc Type="NumFloat64" Prop1="0" Format="inline" Label="%s" />\n'
            % (spec["flat_id"], encode_lv(spec["label"])) for spec in bd_adds)
        main_text = main_text[:tl_i] + defs + main_text[tl_i:]
        tl_end = main_text.index("        </TopLevel>")
        rows = "".join(
            '        <TypeDesc Index="%d" FlatTypeID="%d" />\n'
            '        <TypeDesc Index="%d" FlatTypeID="%d" />\n'
            % (spec["heap_slot"] + 2, spec["flat_id"], spec["ddo_heap"] + 2, spec["flat_id"])
            for spec in bd_adds)
        main_text = main_text[:tl_end] + rows + main_text[tl_end:]

    # ---- 主 XML：MUID / 名称 ----
    new_muid = uid_alloc.next - 1
    muid_m2 = re.search(r'(<MUID>\s*<!--[^>]*-->\s*<Section Index="0" Value=")(\d+)(")', main_text)
    if not muid_m2:
        log("失败：主 XML 无 MUID（编辑后）")
        return False, None, None
    main_text = main_text[:muid_m2.start(2)] + str(new_muid) + main_text[muid_m2.end(2):]
    main_text = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
                       lambda m: m.group(1) + name + ".vi" + m.group(2), main_text)
    main_f.write_text(main_text, encoding="utf-8", newline="\n")

    # ---- 重建 + 加载验证 ----
    rc, _ = run_pylabview(["-c", "-m", str(out_dir / "skl.xml"), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    r = subprocess.run([CSCRIPT, "//Nologo", str(OPEN_VBS), str(out_vi)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=120)
    opened = "OPEN_OK" in ((r.stdout or "") + (r.stderr or ""))
    log("加载验证: %s" % ("OPEN_OK" if opened else "OPEN_FAIL"))
    (out_dir / "fp_terms.json").write_text(
        json.dumps(fp_terms, ensure_ascii=False, indent=1), encoding="utf-8")
    log("新骨架: %s（fp_terms: %s）" % (out_vi, fp_terms))
    return opened, out_vi, out_dir


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", required=True)
    p.add_argument("--rename", default="", help='如 "输入A=温度;输入B=湿度;结果=露点"')
    p.add_argument("--add-num", default="", help='如 "输入C"（可多个用 ; 分隔）')
    p.add_argument("--pos", default="520,300")
    p.add_argument("--source", default="")
    args = ap.parse_args()
    if args.cmd != "build":
        ap.print_help()
        return 2
    renames = {}
    if args.rename:
        for pair in args.rename.split(";"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                renames[k.strip()] = v.strip()
    adds = []
    pos = tuple(int(x) for x in args.pos.split(","))
    if args.add_num:
        for i, lb in enumerate(args.add_num.split(";")):
            adds.append({"label": lb.strip(), "pos": (pos[0] + i * 90, pos[1])})
    ok, vi, _ = build(args.name, renames, adds, source=args.source or None)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
