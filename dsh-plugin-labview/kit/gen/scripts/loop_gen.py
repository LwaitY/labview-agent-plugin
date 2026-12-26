#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T3 循环结构生成器：克隆 add 样本的 For 循环（含内部图/移位寄存器/常量）到骨架，
重接线为 sum(0..N-1)：输入A -> 循环 N；内部 Add(累加器, i)；移位寄存器输出 -> 结果。

生成：extract/t3_sum_loop/ -> out/t3_sum_loop.vi（默认规范化 wireTable）

用法:
  python loop_gen.py build [--name NAME] [--no-normalize]
"""
import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import INDENT_OF, find_block, find_container_line  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import Allocator, log, normalize_vi, reindent, run_read, make_signal_lines  # noqa: E402

SRC_BDH = GEN_DIR / "extract" / "add" / "add_BDHb.xml"
SRC_MAIN = GEN_DIR / "extract" / "add" / "add.xml"
SKL_DIR = GEN_DIR / "extract" / "skeleton"
OFFSET = (350, 60)          # 循环块整体平移（含常量）
FLATTYPE = {"NumFloat64": 3, "Boolean": 6, "NumInt32": 7, "NumUInt32": 8}
DEF_XML = {
    "Boolean": ('      <!-- FlatTypeID 6: Type Descriptor with Boolean data -->\n'
                '      <TypeDesc Type="Boolean" Format="inline" />\n'),
    "NumInt32": ('      <!-- FlatTypeID 7: Type Descriptor with single number as data -->\n'
                 '      <TypeDesc Type="NumInt32" Prop1="0" Format="inline" />\n'),
    "NumUInt32": ('      <!-- FlatTypeID 8: Type Descriptor with single number as data -->\n'
                  '      <TypeDesc Type="NumUInt32" Prop1="0" Format="inline" />\n'),
}
TYPE_COMMENT = re.compile(
    r"Heap TypeID\s+(\d+)\s*=\s*Consolidated TypeID\s+\d+:\s*([\w ]+?)\s*-->")
TYPEID_RE = re.compile(r"TypeID\((\d+)\)")


def sample_types():
    txt = SRC_MAIN.read_text(encoding="utf-8", errors="replace")
    return {int(m.group(1)): m.group(2) for m in TYPE_COMMENT.finditer(txt)}


def slice_block(lines, uid):
    loc = find_block(lines, uid)
    if not loc:
        raise KeyError("样本中找不到 uid=%d" % uid)
    return "\n".join(lines[loc[0]:loc[1] + 1])


def shift_bounds(text, old_bounds, delta):
    """替换第一个 <bounds>(old)</bounds> 为平移后的值"""
    nums = [int(x) for x in old_bounds.split(",")]
    new = ", ".join(str(v + d) for v, d in zip(nums, tuple(delta) * 2))
    return text.replace("<bounds>(%s)</bounds>" % old_bounds,
                        "<bounds>(%s)</bounds>" % new, 1)


def shift_rect(text, old_rect, delta):
    nums = [int(x) for x in old_rect.split(",")]
    new = ", ".join(str(v + d) for v, d in zip(nums, tuple(delta) * 2))
    return text.replace("<contRect>(%s)</contRect>" % old_rect,
                        "<contRect>(%s)</contRect>" % new, 1)


def remove_block(llines, uid, container):
    """从行列表中删除指定 uid 的块，并把容器 elements 计数 -1"""
    loc = find_block(llines, uid)
    if not loc:
        raise KeyError("删除目标不存在 uid=%d" % uid)
    s, e = loc
    ind = INDENT_OF(llines[s])
    cl = find_container_line(llines, s, ind - 2, container)
    if cl is None:
        raise KeyError("uid=%d 的容器 %s 未找到" % (uid, container))
    m = re.search(r'elements="(\d+)"', llines[cl])
    llines[cl] = llines[cl][:m.start(1)] + str(int(m.group(1)) - 1) + llines[cl][m.end(1):]
    del llines[s:e + 1]


def build(name="t3_sum_loop", normalize=True, variant="ni"):
    """variant: asis=原样克隆（N 悬空）; n=加 输入A->N; ni=再加入 i->Add 重接（sum）"""
    if not (SKL_DIR / "skl.xml").exists():
        log("失败：骨架不存在")
        return False, None, None
    src_lines = SRC_BDH.read_text(encoding="utf-8").split("\n")
    loop_block = slice_block(src_lines, 43)
    const_block = slice_block(src_lines, 228)

    # 1) 内层信号 272 的首端点由隧道(188)改为迭代端子(62)：Add 第二输入接 i
    if variant == "ni":
        llines = loop_block.split("\n")
        s, e = find_block(llines, 272)
        blk = "\n".join(llines[s:e + 1])
        if '<SL__arrayElement uid="188" />' not in blk:
            log("失败：内层信号 272 结构异常")
            return False, None, None
        blk = blk.replace('<SL__arrayElement uid="188" />', '<SL__arrayElement uid="62" />', 1)
        llines[s:e + 1] = blk.split("\n")
        loop_block = "\n".join(llines)

    # 1b) 删除自动索引隧道（样本为 Array 型；本项目不使用，避免类型不一致导致 broken）
    llines = loop_block.split("\n")
    if variant != "ni":
        remove_block(llines, 272, "signalList")
    remove_block(llines, 188, "termList")
    remove_block(llines, 192, "termList")
    loop_block = "\n".join(llines)
    loop_block = re.sub(
        r'<tunnelList elements="1">\s*<SL__arrayElement uid="186" />\s*</tunnelList>',
        '<tunnelList elements="0" />', loop_block)

    # 2) 平移
    loop_block = shift_bounds(loop_block, "161, 204, 454, 526", OFFSET)
    loop_block = shift_rect(loop_block, "162, 205, 449, 521", OFFSET)
    const_block = shift_bounds(const_block, "274, 139, 291, 152", OFFSET)

    # 3) uid 重映射
    out_dir = GEN_DIR / "extract" / name
    out_vi = GEN_DIR / "out" / (name + ".vi")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for p in SKL_DIR.iterdir():
        if p.is_file() and not p.name.endswith(".bak"):
            shutil.copy2(p, out_dir / p.name)
    main_text0 = (out_dir / "skl.xml").read_text(encoding="utf-8")
    muid_m = re.search(r'(<MUID>\s*<!--[^>]*-->\s*<Section Index="0" Value=")(\d+)(")', main_text0)
    uid_alloc = Allocator(int(muid_m.group(2)) + 1)

    uids = []
    for m in re.finditer(r'uid="(\d+)"', loop_block + "\n" + const_block):
        v = int(m.group(1))
        if v not in uids:
            uids.append(v)
    uid_map = {u: uid_alloc() for u in uids}

    def remap_uids(t):
        return re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % uid_map[int(m.group(1))], t)

    loop_block = remap_uids(loop_block)
    const_block = remap_uids(const_block)

    # 4) TypeID 重映射（按样本类型名保留 Int32；其余数值归一为 Float64）
    tmap = sample_types()
    tid_map = {}
    slots = []   # (heapSlot, 类型名)
    for m in TYPEID_RE.finditer(loop_block + "\n" + const_block):
        old = int(m.group(1))
        if old in tid_map:
            continue
        nm = tmap.get(old, "NumFloat64")
        if "Int32" in nm and "UInt" not in nm:
            target = "NumInt32"
        elif "UInt32" in nm:
            target = "NumUInt32"
        elif "Boolean" in nm:
            target = "Boolean"
        else:
            target = "NumFloat64"
        slot = (7 + len(slots), target)
        slots.append(slot)
        tid_map[old] = slot[0]

    def remap_tids(t):
        return TYPEID_RE.sub(lambda m: "TypeID(%d)" % tid_map[int(m.group(1))], t)

    loop_block = remap_tids(loop_block)
    const_block = remap_tids(const_block)
    loop_block = reindent(loop_block, INDENT_OF(loop_block.split("\n")[0]), 6)
    const_block = reindent(const_block, INDENT_OF(const_block.split("\n")[0]), 10)

    # 5) 编辑骨架 BDHb
    bdh = out_dir / "skl_BDHb.xml"
    lines = bdh.read_text(encoding="utf-8").split("\n")

    def bump(idx, delta):
        m = re.search(r'elements="(\d+)"', lines[idx])
        lines[idx] = lines[idx][:m.start(1)] + str(int(m.group(1)) + delta) + lines[idx][m.end(1):]

    i_zl = next(i for i, l in enumerate(lines) if "<zPlaneList elements=" in l)
    bump(i_zl, 2)
    i_zl_end = next(i for i in range(i_zl + 1, len(lines)) if "</zPlaneList>" in lines[i])
    ins = loop_block.split("\n") + ["      <SL__arrayElement uid=\"%d\" />" % uid_map[228]]
    lines[i_zl_end:i_zl_end] = ins

    i_nl = next(i for i, l in enumerate(lines) if '<nodeList elements="1">' in l)
    bump(i_nl, 1)
    i_nl_end = next(i for i in range(i_nl + 1, len(lines)) if "</nodeList>" in lines[i])
    lines.insert(i_nl_end, '      <SL__arrayElement uid="%d" />' % uid_map[43])

    # sRN 7 的 termList 追加常量（定义）
    loc = find_block(lines, 7)
    tl_close = None
    for i in range(loc[1] - 1, loc[0], -1):
        if lines[i].strip() == "</termList>":
            tl_close = i
            break
    # 更新 sRN 的 termList 计数（从 sRN 块内找 elements 行）
    for i in range(loc[0], loc[1] + 1):
        if "<termList elements=" in lines[i]:
            m = re.search(r'elements="(\d+)"', lines[i])
            lines[i] = lines[i][:m.start(1)] + str(int(m.group(1)) + 1) + lines[i][m.end(1):]
            break
    lines[tl_close:tl_close] = const_block.split("\n")

    # signalList：3 条顶层连线（注意：循环块内部也有 signalList，须精确匹配骨架的空信号表）
    i_sl = next(i for i, l in enumerate(lines) if '<signalList elements="0" />' in l)
    sig_defs = []
    if variant in ("n", "ni"):
        sig_defs.append((62, uid_map[66]))          # 输入A -> 循环 N
    sig_defs.append((uid_map[228], uid_map[220]))   # 常量 0 -> 左移位寄存器
    sig_defs.append((uid_map[217], 203))            # 右移位寄存器 -> 结果
    sig_lines = ['    <signalList elements="%d">' % len(sig_defs)]
    for u1, u2 in sig_defs:
        sig_lines += make_signal_lines(uid_alloc(), [u1, u2])
    sig_lines.append("      </signalList>")
    lines[i_sl:i_sl + 1] = sig_lines

    new_text = "\n".join(lines)
    try:
        root2 = ET.fromstring(new_text)
    except ET.ParseError as ex:
        dbg = GEN_DIR / "scan" / "wire" / "dbg_bdhb.xml"
        dbg.parent.mkdir(parents=True, exist_ok=True)
        dbg.write_text(new_text, encoding="utf-8", newline="\n")
        log("失败：BDHb XML 解析错误: %s（调试文件: %s）" % (ex, dbg))
        return False, None, out_dir
    zl2 = root2.find("./root/zPlaneList")
    nl2 = root2.find("./root/nodeList")
    sl2 = root2.find("./root/signalList")
    if len(zl2) != 5 or len(nl2) != 2 or len(sl2) != len(sig_defs):
        log("失败：结构校验不符 zl=%d nl=%d sl=%d" % (len(zl2), len(nl2), len(sl2)))
        return False, None, out_dir
    bdh.write_text(new_text, encoding="utf-8", newline="\n")

    # 6) 主 XML
    new_muid = uid_alloc.next - 1
    main_text = main_text0
    main_text = main_text[:muid_m.start(2)] + str(new_muid) + main_text[muid_m.end(2):]
    slice_m = re.search(r'<TypeDescSlice IndexShift="3" Count="(\d+)" />', main_text)
    old_cnt = int(slice_m.group(1))
    comments = "".join('      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->\n'
                       % (s, s + 2, t) for s, t in slots)
    main_text = (main_text[:slice_m.start()] + comments +
                 '<TypeDescSlice IndexShift="3" Count="%d" />' % (old_cnt + len(slots)) +
                 main_text[slice_m.end():])
    need_defs = []
    for _, t in slots:
        if t in DEF_XML and ('"Type="%s"' % t) not in main_text and ('Type="%s"' % t) not in main_text:
            need_defs.append(t)
    if need_defs:
        tl_i = main_text.index("      <TopLevel>")
        main_text = main_text[:tl_i] + "".join(DEF_XML[t] for t in need_defs) + main_text[tl_i:]
    tl_end = main_text.index("        </TopLevel>")
    rows = "".join('        <TypeDesc Index="%d" FlatTypeID="%d" />\n'
                   % (s + 2, FLATTYPE[t]) for s, t in slots)
    main_text = main_text[:tl_end] + rows + main_text[tl_end:]
    main_text = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
                       lambda m: m.group(1) + name + ".vi" + m.group(2), main_text)
    (out_dir / "skl.xml").write_text(main_text, encoding="utf-8", newline="\n")

    rc, _ = run_pylabview(["-c", "-m", str(out_dir / "skl.xml"), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-160:]))
    log("生成成功: %s（类型槽 %d 个: %s）" % (
        out_vi, len(slots), ", ".join("%d=%s" % (s, t) for s, t in slots)))
    return True, out_vi, out_dir


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", default="t3_sum_loop")
    p.add_argument("--variant", default="ni", choices=["asis", "n", "ni"])
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--test", default="5,10,7,1")
    args = ap.parse_args()
    if args.cmd != "build":
        ap.print_help()
        return 2
    ok, vi, _ = build(args.name, normalize=not args.no_normalize, variant=args.variant)
    if not ok:
        return 2
    print("VI=%s" % vi)
    for ns in args.test.split(","):
        n = float(ns)
        exp = n * (n - 1) / 2.0
        r = run_read(vi, n, 0)
        got = r["result"]
        verdict = "PASS" if (got is not None and not isinstance(got, str)
                             and abs(float(got) - exp) < 1e-6) else "FAIL"
        print("  N=%-4s sum(0..N-1)=%-10s 期望=%-8s run_ok=%s -> %s" % (
            ns, got, exp, r["run_ok"], verdict))
        if verdict == "FAIL":
            print(r["raw"][-600:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
