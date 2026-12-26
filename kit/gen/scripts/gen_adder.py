#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验 3 生成器 v0：在骨架 VI 上生成"输入A + 输入B -> 加法 -> 结果"

生成流程（全部程序化）：
  1) 复制骨架提取 -> extract/addgen/
  2) 从 add 的提取中克隆加法 prim(uid=70) -> 骨架 BDHb（uid 205..211）
     - TypeID 重映射：12/13/14 -> 7/8/9（骨架堆类型槽追加）
     - bounds 移到 (400, 430, 432, 462)
  3) 插入 zPlaneList（定义）/ nodeList（引用）
  4) 生成 3 条连线（uid 212..214）：
     212: 输入A(62) -> in1(208)   213: 输入B(89) -> in2(210)   214: out(206) -> 结果(203)
  5) 主 XML：MUID 204->211；DTHP Count 6->9；VCTP TopLevel 追加 3 行

用法:
  python gen_adder.py --analyze
  python gen_adder.py --apply
"""
import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block, INDENT_OF  # noqa: E402

GEN = Path(__file__).resolve().parent.parent
SKL_DIR = GEN / "extract" / "skeleton"
ADD_BDH = GEN / "extract" / "add" / "add_BDHb.xml"

SRC_UID = 70
UID_MAP = {70: 205, 76: 206, 77: 207, 79: 208, 80: 209, 82: 210, 83: 211}
TID_MAP = {12: 7, 13: 8, 14: 9}

VARIANTS = {
    "v1": {"dir": "addgen", "bounds": "(400, 430, 432, 462)", "op": "add"},
    "v2": {"dir": "addgen_v2", "bounds": "(450, 300, 482, 332)", "op": "add"},
    "v3": {"dir": "addgen_v3", "bounds": "(400, 430, 432, 462)", "op": "mul"},
}

TERM_IN_A = 62   # 输入A 的 BD 端子
TERM_IN_B = 89   # 输入B
TERM_RES = 203   # 结果
T_IN1 = UID_MAP[79]
T_IN2 = UID_MAP[82]
T_OUT = UID_MAP[76]

SIGS = [
    (212, TERM_IN_A, T_IN1),
    (213, TERM_IN_B, T_IN2),
    (214, T_OUT, TERM_RES),
]
MUID_NEW = max(UID_MAP.values())  # 211


def reindent(text, old_ind, new_ind):
    out = []
    for ln in text.split("\n"):
        if ln.strip() == "":
            out.append(ln)
        else:
            out.append(" " * new_ind + ln[old_ind:])
    return "\n".join(out)


def build_block(new_bounds, op):
    """从 add 提取中构建重映射后的 prim 块（返回行列表）"""
    lines = ADD_BDH.read_text(encoding="utf-8").split("\n")
    loc = find_block(lines, SRC_UID)
    if not loc:
        print("失败：add 中找不到 prim")
        return None
    s, e = loc
    ind = INDENT_OF(lines[s])
    block = "\n".join(lines[s:e + 1])
    # uid 重映射
    def uid_repl(m):
        old = int(m.group(1))
        return 'uid="%d"' % UID_MAP[old] if old in UID_MAP else m.group(0)
    block = re.sub(r'uid="(\d+)"', uid_repl, block)
    # TypeID 重映射
    def tid_repl(m):
        old = int(m.group(1))
        return "TypeID(%d)" % TID_MAP[old] if old in TID_MAP else m.group(0)
    block = re.sub(r"TypeID\((\d+)\)", tid_repl, block)
    # primResID / primIndex（乘法变体：1050/103 -> 1052/105）
    if op == "mul":
        block = block.replace("<primResID>1050</primResID>", "<primResID>1052</primResID>")
        block = block.replace("<primIndex>103</primIndex>", "<primIndex>105</primIndex>")
    # bounds 替换（prim 顶层 bounds）
    bm = re.search(r"<bounds>\(([^)]*)\)</bounds>", block)
    if not bm:
        print("失败：prim 块无 bounds")
        return None
    block = block[:bm.start(1)] + new_bounds.strip("()") + block[bm.end(1):]
    # 重缩进 14 -> 6
    block = reindent(block, ind, 6)
    return block.split("\n")


def make_signal_lines(sig_uid, t1, t2):
    return [
        "      <SL__arrayElement class=\"signal\" uid=\"%d\">" % sig_uid,
        "        <termList elements=\"2\">",
        "          <SL__arrayElement uid=\"%d\" />" % t1,
        "          <SL__arrayElement uid=\"%d\" />" % t2,
        "          </termList>",
        "        <state>1</state>",
        "        <compressedWireTable>0208</compressedWireTable>",
        "        <lastSignalKind>266</lastSignalKind>",
        "        </SL__arrayElement>",
    ]


def analyze():
    src = SKL_DIR / "skl_BDHb.xml"
    root = ET.parse(src).getroot()
    zl = root.find("./root/zPlaneList")
    nl = root.find("./root/nodeList")
    sl = root.find("./root/signalList")
    print("骨架: zPlaneList=%d nodeList=%d signalList=%s" % (
        len(zl), len(nl), sl.get("elements") if sl is not None else "?"))
    print("prim 块可构建:", build_block(VARIANTS["v1"]["bounds"], VARIANTS["v1"]["op"]) is not None)
    return 0


def apply(variant):
    cfg = VARIANTS[variant]
    out_dir = GEN / "extract" / cfg["dir"]
    # 1) 复制骨架
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for p in SKL_DIR.iterdir():
        if p.is_file() and not p.name.endswith(".bak"):
            shutil.copy2(p, out_dir / p.name)

    bdh = out_dir / "skl_BDHb.xml"
    main = out_dir / "skl.xml"
    lines = bdh.read_text(encoding="utf-8").split("\n")

    block_lines = build_block(cfg["bounds"], cfg["op"])
    if block_lines is None:
        return 2

    # 2) zPlaneList：elements 3->4，块插入 </zPlaneList> 前
    i_zl = next(i for i, l in enumerate(lines) if "<zPlaneList elements=" in l)
    m = re.search(r'elements="(\d+)"', lines[i_zl])
    lines[i_zl] = lines[i_zl][:m.start(1)] + "4" + lines[i_zl][m.end(1):]
    i_zl_end = next(i for i in range(i_zl + 1, len(lines)) if "</zPlaneList>" in lines[i])
    lines[i_zl_end:i_zl_end] = block_lines
    print("zPlaneList: elements 3->4，插入 prim 块 %d 行" % len(block_lines))

    # 3) nodeList：elements 1->2，引用插入 </nodeList> 前
    i_nl = next(i for i, l in enumerate(lines) if "<nodeList elements=" in l)
    m = re.search(r'elements="(\d+)"', lines[i_nl])
    lines[i_nl] = lines[i_nl][:m.start(1)] + "2" + lines[i_nl][m.end(1):]
    i_nl_end = next(i for i in range(i_nl + 1, len(lines)) if "</nodeList>" in lines[i])
    ind = " " * (INDENT_OF(lines[i_nl]) + 2)
    lines.insert(i_nl_end, ind + '<SL__arrayElement uid="%d" />' % UID_MAP[SRC_UID])
    print("nodeList: elements 1->2，插入引用 uid=%d" % UID_MAP[SRC_UID])

    # 4) signalList：自闭合 -> 3 条线
    i_sl = next(i for i, l in enumerate(lines) if '<signalList elements="0" />' in l)
    sig_lines = ['    <signalList elements="3">']
    for sig_uid, t1, t2 in SIGS:
        sig_lines += make_signal_lines(sig_uid, t1, t2)
    sig_lines.append("      </signalList>")
    lines[i_sl:i_sl + 1] = sig_lines
    print("signalList: 0 -> 3 条连线")

    new_text = "\n".join(lines)
    try:
        root = ET.fromstring(new_text)
    except ET.ParseError as ex:
        print("失败：BDHb XML 解析错误: %s" % ex)
        return 4
    # 校验
    zl = root.find("./root/zPlaneList")
    nl = root.find("./root/nodeList")
    sl = root.find("./root/signalList")
    print("校验: zPlaneList=%s/%d nodeList=%s/%d signalList=%s/%d" % (
        zl.get("elements"), len(zl), nl.get("elements"), len(nl),
        sl.get("elements"), len(sl)))
    prims = [e for e in root.iter() if e.get("class") == "prim"]
    print("校验: prim 数=%d（uid=%s）" % (len(prims), [p.get("uid") for p in prims]))
    if len(prims) != 1 or len(sl) != 3 or len(zl) != 4 or len(nl) != 2:
        print("失败：结构校验不符")
        return 4
    bdh.write_text(new_text, encoding="utf-8", newline="\n")

    # 5) 主 XML 编辑
    main_text = main.read_text(encoding="utf-8")
    muid_m = re.search(r"(<MUID>\s*<!--[^>]*-->\s*<Section Index=\"0\" Value=\")(\d+)(\")", main_text)
    if not muid_m:
        print("失败：主 XML 无 MUID")
        return 5
    main_text = main_text[:muid_m.start(2)] + str(MUID_NEW) + main_text[muid_m.end(2):]
    print("MUID: %s -> %d" % (muid_m.group(2), MUID_NEW))

    slice_m = re.search(r'<TypeDescSlice IndexShift="3" Count="(\d+)" />', main_text)
    if not slice_m:
        print("失败：找不到 TypeDescSlice")
        return 5
    old_cnt = int(slice_m.group(1))
    notes = ("      <!-- Heap TypeID  7 = Consolidated TypeID  9: NumFloat64 -->\n"
             "      <!-- Heap TypeID  8 = Consolidated TypeID 10: NumFloat64 -->\n"
             "      <!-- Heap TypeID  9 = Consolidated TypeID 11: NumFloat64 -->\n")
    main_text = main_text[:slice_m.start()] + notes + \
        '<TypeDescSlice IndexShift="3" Count="9" />' + main_text[slice_m.end():]
    print("DTHP: Count %d -> 9" % old_cnt)

    tl_m = re.search(r'([ \t]*)<TypeDesc Index="8" FlatTypeID="5" />', main_text)
    if not tl_m:
        print("失败：找不到 TopLevel 结尾行")
        return 5
    ind = tl_m.group(1)
    add_rows = "".join('%s<TypeDesc Index="%d" FlatTypeID="3" />\n' % (ind, i) for i in (9, 10, 11))
    main_text = main_text[:tl_m.end()] + "\n" + add_rows.rstrip("\n") + main_text[tl_m.end():]
    print("VCTP TopLevel: 追加 Index 9/10/11 -> FlatTypeID 3")

    main.write_text(main_text, encoding="utf-8", newline="\n")
    print("APPLY_OK -> %s" % out_dir)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--variant", default="v1", choices=["v1", "v2", "v3"])
    args = ap.parse_args()
    if args.apply:
        return apply(args.variant)
    return analyze()


if __name__ == "__main__":
    sys.exit(main())
