#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T10 While 循环生成器：克隆 while_template 的 whileLoop 子树到 skeleton 骨架，
新增 输入N 隧道 + 官方式移位寄存器（lSR/rSR）输出（srDCOList 注册）：
  输入A=N -> 隧道N -> 内部 Less(i, N) 驱动条件
  内部 Add = lSR(上轮) + i -> rSR 写；rSR 输出 -> 结果
  语义（实测）：结果 = (N+1)(N+2)/2（N=0 时后测仍执行一轮 -> 1）

变体：sr=正式（默认）；a=仅克隆；b=仅输入隧道；e/n/full=输出隧道实验（已放弃，见 REPORT）

生成：extract/<name>/ -> out/<name>.vi（默认规范化）

用法:
  python while_gen.py build [--name while_count] [--no-normalize] [--test "0,1,5,10,100"]
"""
import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import INDENT_OF, find_block, ordered_uids  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import Allocator, log, make_signal_lines, normalize_vi, run_read  # noqa: E402

SRC_BDH = GEN_DIR / "extract" / "while_template" / "while_template_BDHb.xml"
SRC_MAIN = GEN_DIR / "extract" / "while_template" / "while_template.xml"
SRC_ADD_BDH = GEN_DIR / "extract" / "add" / "add_BDHb.xml"
SKL_DIR = GEN_DIR / "extract" / "skeleton"
OFFSET = (330, -80)
FLATTYPE = {"NumFloat64": 3}
DEF_COMMENT = {"Boolean": "Type Descriptor with Boolean data",
               "NumInt32": "Type Descriptor with single number as data"}
DEF_EXTRA = {"Boolean": "", "NumInt32": ' Prop1="0"'}
TYPE_COMMENT = re.compile(
    r"Heap TypeID\s+(\d+)\s*=\s*Consolidated TypeID\s+\d+:\s*([\w ]+?)\s*-->")
TYPEID_RE = re.compile(r"TypeID\((\d+)\)")
WIRE3 = "0400080603114925"

LOOP_UID = 49
SRN_UID = 61
CONST5_TERM = 150
SIG_IN = 213
SIG_BRANCH = 202
SIG_IADD = 183
SIG_C1 = 172
CONST1_TERM = 104
SENT = {"tunA": 900001, "innerA": 900002, "termA": 900003, "inA": 900004,
        "tunB": 900005, "termB": 900006, "inB": 900007, "sigI": 900008,
        "lsrS": 900010, "lsrD": 900011, "rsrD": 900012, "rsrS": 900013,
        "lsrIn": 900014, "rsrIn": 900015}
TID_INT32 = (900020, 900021, 900022)
TID_DBL = (900023,)
TID_SR = (900024, 900025)
TID_CONST = (900026, 900027)

LSR_BLOCK = """          <SL__arrayElement class="term" uid="%(lsrS)d">
            <objFlags>64</objFlags>
            <dco class="lSR" uid="%(lsrD)d">
              <termList elements="2">
                <SL__arrayElement uid="%(lsrIn)d" />
                <SL__arrayElement uid="%(lsrS)d" />
                </termList>
              <typeDesc>TypeID(%(tidL)d)</typeDesc>
              <termBounds>(0, 40, 12, 56)</termBounds>
              <termHotPoint>(4, 0)</termHotPoint>
              <termBMPs>3</termBMPs>
              <rsrDCO class="rSR" uid="%(rsrD)d">
                <objFlags>2424833</objFlags>
                <termList elements="2">
                  <SL__arrayElement uid="%(rsrIn)d" />
                  <SL__arrayElement uid="%(rsrS)d" />
                  </termList>
                <typeDesc>TypeID(%(tidR)d)</typeDesc>
                <termBounds>(0, 80, 12, 96)</termBounds>
                <termHotPoint>(-4, 0)</termHotPoint>
                <termBMPs>4</termBMPs>
                <lsrDCOList elements="1">
                  <SL__arrayElement uid="%(lsrD)d" />
                  </lsrDCOList>
                </rsrDCO>
              </dco>
            </SL__arrayElement>
          <SL__arrayElement class="term" uid="%(rsrS)d">
            <objFlags>64</objFlags>
            <dco uid="%(rsrD)d" />
            </SL__arrayElement>""" % {"lsrS": SENT["lsrS"], "lsrD": SENT["lsrD"], "rsrD": SENT["rsrD"],
                                      "rsrS": SENT["rsrS"], "lsrIn": SENT["lsrIn"], "rsrIn": SENT["rsrIn"],
                                      "tidL": TID_SR[0], "tidR": TID_SR[1]}

TERM_IN = """          <SL__arrayElement class="term" uid="%(termA)d">
            <objFlags>2134080</objFlags>
            <dco class="lpTun" uid="%(tunA)d">
              <objFlags>2048</objFlags>
              <termList elements="2">
                <SL__arrayElement uid="%(inA)d" />
                <SL__arrayElement uid="%(termA)d" />
                </termList>
              <typeDesc>TypeID(%(tidA)d)</typeDesc>
              <termBounds>(60, 0, 69, 9)</termBounds>
              <innerLpTunDCO class="innerLpTun" uid="%(innerA)d">
                <termList elements="2">
                  <SL__arrayElement uid="%(inA)d" />
                  <SL__arrayElement uid="%(termA)d" />
                  </termList>
                <typeDesc>TypeID(%(tidB)d)</typeDesc>
                <lpTunDCO uid="%(tunA)d" />
                </innerLpTunDCO>
              <TunnelType>01</TunnelType>
              <DefaultTunnelType>01</DefaultTunnelType>
              </dco>
            </SL__arrayElement>""" % {"termA": SENT["termA"], "tunA": SENT["tunA"], "inA": SENT["inA"],
                                      "innerA": SENT["innerA"], "tidA": TID_INT32[0], "tidB": TID_INT32[1]}

TERM_OUT = """          <SL__arrayElement class="term" uid="%(termB)d">
            <objFlags>2101312</objFlags>
            <dco class="lpTun" uid="%(tunB)d">
              <objFlags>2049</objFlags>
              <termList elements="2">
                <SL__arrayElement uid="%(inB)d" />
                <SL__arrayElement uid="%(termB)d" />
                </termList>
              <typeDesc>TypeID(%(tidD)d)</typeDesc>
              <termBounds>(120, 0, 129, 9)</termBounds>
              <TunnelType>02</TunnelType>
              <DefaultTunnelType>02</DefaultTunnelType>
              </dco>
            </SL__arrayElement>""" % {"termB": SENT["termB"], "tunB": SENT["tunB"], "inB": SENT["inB"],
                                      "tidD": TID_DBL[0]}


def make_termlist(parts):
    n = sum(p.count('<SL__arrayElement class="term"') for p in parts)
    return ("        <termList elements=\"%d\">\n" % n) + "\n".join(parts) + "\n          </termList>"


def make_tunnellist(parts):
    body = "\n".join("          <SL__arrayElement uid=\"%d\" />" % u for u in parts)
    return ("        <tunnelList elements=\"%d\">\n" % len(parts)) + body + "\n          </tunnelList>"


def sample_types():
    txt = SRC_MAIN.read_text(encoding="utf-8", errors="replace")
    return {int(m.group(1)): m.group(2) for m in TYPE_COMMENT.finditer(txt)}


def slice_block(lines, uid):
    loc = find_block(lines, uid)
    if not loc:
        raise KeyError("样本中找不到 uid=%d" % uid)
    return "\n".join(lines[loc[0]:loc[1] + 1])


def shift_bounds(text, old_bounds, delta):
    nums = [int(x) for x in old_bounds.split(",")]
    new = ", ".join(str(v + d) for v, d in zip(nums, tuple(delta) * 2))
    return text.replace("<bounds>(%s)</bounds>" % old_bounds,
                        "<bounds>(%s)</bounds>" % new, 1)


def shift_rect(text, old_rect, delta):
    nums = [int(x) for x in old_rect.split(",")]
    new = ", ".join(str(v + d) for v, d in zip(nums, tuple(delta) * 2))
    return text.replace("<contRect>(%s)</contRect>" % old_rect,
                        "<contRect>(%s)</contRect>" % new, 1)


def bump_line(bl, i, delta):
    m = re.search(r'elements="(\d+)"', bl[i])
    bl[i] = bl[i][:m.start(1)] + str(int(m.group(1)) + delta) + bl[i][m.end(1):]


def build(name="while_count", normalize=True, variant="sr"):
    if not (SKL_DIR / "skl.xml").exists():
        log("失败：骨架不存在")
        return False, None, None
    src_lines = SRC_BDH.read_text(encoding="utf-8").split("\n")
    loop_block = slice_block(src_lines, LOOP_UID)
    bl = loop_block.split("\n")

    has_in = variant in ("b", "full", "e", "n", "sr")
    has_out = variant in ("full", "e", "n")
    branch_out = variant == "full"
    connect_out = variant in ("full", "e")
    use_sr = variant == "sr"

    if has_in:
        # 1) 内部 zPlaneList 删除 term150 引用，计数 -1
        i_zl = next(i for i, l in enumerate(bl) if "<zPlaneList elements=" in l)
        bump_line(bl, i_zl, -1)
        i_zl_end = next(i for i in range(i_zl + 1, len(bl)) if "</zPlaneList>" in bl[i])
        ref150 = None
        for i in range(i_zl + 1, i_zl_end):
            if bl[i].strip() == '<SL__arrayElement uid="%d" />' % CONST5_TERM:
                ref150 = i
                break
        if ref150 is None:
            log("失败：内部 zPlaneList 未找到 term150 引用")
            return False, None, None
        del bl[ref150]

        # 2) sRN61 termList 计数 -1（将删除常量 term）
        loc = find_block(bl, SRN_UID)
        if not loc:
            log("失败：未找到内部 sRN")
            return False, None, None
        for i in range(loc[0], loc[1] + 1):
            if "<termList elements=" in bl[i]:
                bump_line(bl, i, -1)
                break

        # 3) 删除常量5 term 定义块
        loc = find_block(bl, CONST5_TERM)
        if not loc:
            log("失败：未找到常量 term150")
            return False, None, None
        del bl[loc[0]:loc[1] + 1]

        # 4) signal 213：源 150 -> 输入隧道内层端子
        loc = find_block(bl, SIG_IN)
        if not loc:
            log("失败：未找到 signal 213")
            return False, None, None
        for i in range(loc[0], loc[1] + 1):
            if 'uid="%d"' % CONST5_TERM in bl[i]:
                bl[i] = bl[i].replace('uid="%d"' % CONST5_TERM, 'uid="%d"' % SENT["inA"], 1)

    if has_out and connect_out:
        if branch_out:
            # 5) signal 202：termList 2->3，135 后追加输出隧道内层端子（分支）
            loc = find_block(bl, SIG_BRANCH)
            if not loc:
                log("失败：未找到 signal 202")
                return False, None, None
            seg = bl[loc[0]:loc[1] + 1]
            ref135 = None
            for i, ln in enumerate(seg):
                if '<termList elements="2">' in ln:
                    seg[i] = ln.replace('elements="2"', 'elements="3"', 1)
                if "<compressedWireTable>" in ln:
                    seg[i] = (" " * INDENT_OF(ln)
                              + "<compressedWireTable>%s</compressedWireTable>" % WIRE3)
                if ln.strip() == '<SL__arrayElement uid="135" />':
                    ref135 = i
            if ref135 is None:
                log("失败：signal 202 未找到 135 引用")
                return False, None, None
            seg.insert(ref135 + 1, " " * INDENT_OF(seg[ref135]) + '<SL__arrayElement uid="%d" />' % SENT["inB"])
            bl[loc[0]:loc[1] + 1] = seg
        else:
            # 5b) 输出内层端子并入 i 端子信号（signal 183: [67, 89] -> [67, 89, inB]）
            loc = find_block(bl, SIG_IADD)
            if not loc:
                log("失败：未找到 signal 183")
                return False, None, None
            seg = bl[loc[0]:loc[1] + 1]
            ref89 = None
            for i, ln in enumerate(seg):
                if '<termList elements="2">' in ln:
                    seg[i] = ln.replace('elements="2"', 'elements="3"', 1)
                if "<compressedWireTable>" in ln:
                    seg[i] = (" " * INDENT_OF(ln)
                              + "<compressedWireTable>%s</compressedWireTable>" % WIRE3)
                if ln.strip() == '<SL__arrayElement uid="89" />':
                    ref89 = i
            if ref89 is None:
                log("失败：signal 183 未找到 89 引用")
                return False, None, None
            seg.insert(ref89 + 1, " " * INDENT_OF(seg[ref89]) + '<SL__arrayElement uid="%d" />' % SENT["inB"])
            bl[loc[0]:loc[1] + 1] = seg

    if use_sr:
        # 5s) sr 输出路线：Add 输出写 rSR（signal 202: 135 -> rsrIn）；
        #     lSR 读值接回 Add.in2（signal 172: 104 -> lsrIn）；
        #     i 分支到 Less.in1（signal 183: [67, 89] -> [67, 89, 135]）
        loc = find_block(bl, SIG_BRANCH)
        if not loc:
            log("失败：未找到 signal 202")
            return False, None, None
        seg = bl[loc[0]:loc[1] + 1]
        for i, ln in enumerate(seg):
            if ln.strip() == '<SL__arrayElement uid="135" />':
                seg[i] = " " * INDENT_OF(ln) + '<SL__arrayElement uid="%d" />' % SENT["rsrIn"]
        bl[loc[0]:loc[1] + 1] = seg

        loc = find_block(bl, SIG_C1)
        if not loc:
            log("失败：未找到 signal 172")
            return False, None, None
        seg = bl[loc[0]:loc[1] + 1]
        for i, ln in enumerate(seg):
            if ln.strip() == '<SL__arrayElement uid="%d" />' % CONST1_TERM:
                seg[i] = " " * INDENT_OF(ln) + '<SL__arrayElement uid="%d" />' % SENT["lsrIn"]
        bl[loc[0]:loc[1] + 1] = seg

        loc = find_block(bl, SIG_IADD)
        if not loc:
            log("失败：未找到 signal 183")
            return False, None, None
        seg = bl[loc[0]:loc[1] + 1]
        ref89 = None
        for i, ln in enumerate(seg):
            if '<termList elements="2">' in ln:
                seg[i] = ln.replace('elements="2"', 'elements="3"', 1)
            if "<compressedWireTable>" in ln:
                seg[i] = (" " * INDENT_OF(ln)
                          + "<compressedWireTable>%s</compressedWireTable>" % WIRE3)
            if ln.strip() == '<SL__arrayElement uid="89" />':
                ref89 = i
        if ref89 is None:
            log("失败：signal 183 未找到 89 引用")
            return False, None, None
        seg.insert(ref89 + 1, " " * INDENT_OF(seg[ref89]) + '<SL__arrayElement uid="135" />')
        bl[loc[0]:loc[1] + 1] = seg

        # 删除常量1：内部 zPlaneList 引用 + 计数 -1；sRN termList 计数 -1；定义块
        i_zl = next(i for i, l in enumerate(bl) if "<zPlaneList elements=" in l)
        bump_line(bl, i_zl, -1)
        i_zl_end = next(i for i in range(i_zl + 1, len(bl)) if "</zPlaneList>" in bl[i])
        for i in range(i_zl + 1, i_zl_end):
            if bl[i].strip() == '<SL__arrayElement uid="%d" />' % CONST1_TERM:
                del bl[i]
                break
        loc = find_block(bl, SRN_UID)
        for i in range(loc[0], loc[1] + 1):
            if "<termList elements=" in bl[i]:
                bump_line(bl, i, -1)
                break
        loc = find_block(bl, CONST1_TERM)
        if not loc:
            log("失败：未找到常量 term104")
            return False, None, None
        del bl[loc[0]:loc[1] + 1]

    if has_in:
        # 6) sRN61 termList 追加内层端子（输入/移位寄存器），计数 +N
        if use_sr:
            new_inner = [(SENT["inA"], 2228224, SENT["tunA"]),
                         (SENT["lsrIn"], 131072, SENT["lsrD"]),
                         (SENT["rsrIn"], 163840, SENT["rsrD"])]
        else:
            new_inner = [(SENT["inA"], 2228224, SENT["tunA"])]
            if has_out:
                new_inner.append((SENT["inB"], 2260992, SENT["tunB"]))
        loc = find_block(bl, SRN_UID)
        tl_close = None
        for i in range(loc[1], loc[0], -1):
            if bl[i].strip() == "</termList>":
                tl_close = i
                break
        for i in range(loc[0], loc[1] + 1):
            if "<termList elements=" in bl[i]:
                bump_line(bl, i, len(new_inner))
                break
        ind = INDENT_OF(bl[tl_close]) + 2
        new_terms = []
        for uid, flags, dco in new_inner:
            new_terms += [
                " " * ind + '<SL__arrayElement class="term" uid="%d">' % uid,
                " " * (ind + 2) + "<objFlags>%d</objFlags>" % flags,
                " " * (ind + 2) + '<dco uid="%d" />' % dco,
                " " * ind + "</SL__arrayElement>",
            ]
        bl[tl_close:tl_close] = new_terms

        # 7) 内部 zPlaneList 追加引用，计数 +N
        i_zl = next(i for i, l in enumerate(bl) if "<zPlaneList elements=" in l)
        bump_line(bl, i_zl, len(new_inner))
        i_zl_end = next(i for i in range(i_zl + 1, len(bl)) if "</zPlaneList>" in bl[i])
        ind = INDENT_OF(bl[i_zl + 1])
        bl[i_zl_end:i_zl_end] = [" " * ind + '<SL__arrayElement uid="%d" />' % u
                                 for u, _, _ in new_inner]

    # 8) whileLoop termList / tunnelList 展开（按 variant）
    text = "\n".join(bl)
    if has_in:
        parts = [TERM_IN]
        tun_uids = [SENT["tunA"]]
        if use_sr:
            parts.append(LSR_BLOCK)
        elif has_out:
            parts.append(TERM_OUT)
            tun_uids.append(SENT["tunB"])
        if '        <termList elements="0" />' not in text or '        <tunnelList elements="0" />' not in text:
            log("失败：模板 termList/tunnelList 非预期")
            return False, None, None
        text = text.replace('        <termList elements="0" />', make_termlist(parts), 1)
        text = text.replace('        <tunnelList elements="0" />', make_tunnellist(tun_uids), 1)
        if use_sr:
            if '        <srDCOList elements="0" />' not in text:
                log("失败：模板 srDCOList 非预期")
                return False, None, None
            text = text.replace(
                '        <srDCOList elements="0" />',
                ('        <srDCOList elements="1">\n'
                 '          <SL__arrayElement uid="%d" />\n'
                 '          </srDCOList>' % SENT["rsrD"]), 1)

    # 9) 平移
    text = shift_bounds(text, "146, 167, 554, 653", OFFSET)
    text = shift_rect(text, "152, 173, 548, 647", OFFSET)

    # 9b) 常量 0（sr 用）：克隆 add 样本 uid=228，uid 偏移防冲突，TypeID 哨兵化
    const_block = None
    if use_sr:
        cl = SRC_ADD_BDH.read_text(encoding="utf-8").split("\n")
        const_block = slice_block(cl, 228)
        const_block = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % (int(m.group(1)) + 500000), const_block)
        const_block = const_block.replace("TypeID(16)", "TypeID(900026)").replace("TypeID(17)", "TypeID(900027)")
        const_block = shift_bounds(const_block, "274, 139, 291, 152", OFFSET)

    # 10) uid 重映射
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

    uids = ordered_uids(text + ("\n" + const_block if const_block else ""))
    uid_map = {u: uid_alloc() for u in uids}
    text = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % uid_map[int(m.group(1))], text)
    if const_block:
        const_block = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % uid_map[int(m.group(1))], const_block)
    loop_uid = uid_map[LOOP_UID]
    termA_uid = uid_map[SENT["termA"]] if has_in else None
    termB_uid = uid_map[SENT["termB"]] if has_out else None
    const0_uid = uid_map[500228] if use_sr else None
    lsrS_uid = uid_map[SENT["lsrS"]] if use_sr else None
    rsrS_uid = uid_map[SENT["rsrS"]] if use_sr else None

    # 11) TypeID 重映射（模板槽保留 Int32/Boolean；隧道/常量哨兵 -> 对应类型槽）
    tmap = sample_types()
    tid_map = {}
    slots = []
    for m in TYPEID_RE.finditer(text + ("\n" + const_block if const_block else "")):
        old = int(m.group(1))
        if old in tid_map:
            continue
        if old in TID_DBL or old in TID_CONST:
            target = "NumFloat64"
        elif old in TID_INT32 or old in TID_SR:
            target = "NumInt32"
        else:
            nm = tmap.get(old, "NumFloat64")
            if "Int32" in nm and "UInt" not in nm:
                target = "NumInt32"
            elif "Boolean" in nm:
                target = "Boolean"
            else:
                target = "NumFloat64"
        slot = (7 + len(slots), target)
        slots.append(slot)
        tid_map[old] = slot[0]

    text = TYPEID_RE.sub(lambda m: "TypeID(%d)" % tid_map[int(m.group(1))], text)
    if const_block:
        const_block = TYPEID_RE.sub(lambda m: "TypeID(%d)" % tid_map[int(m.group(1))], const_block)

    # 12) 骨架 BDHb 编辑
    bdh = out_dir / "skl_BDHb.xml"
    lines = bdh.read_text(encoding="utf-8").split("\n")

    def bump(ix, delta):
        m = re.search(r'elements="(\d+)"', lines[ix])
        lines[ix] = lines[ix][:m.start(1)] + str(int(m.group(1)) + delta) + lines[ix][m.end(1):]

    i_zl = next(i for i, l in enumerate(lines) if "<zPlaneList elements=" in l)
    bump(i_zl, 2 if use_sr else 1)
    i_zl_end = next(i for i in range(i_zl + 1, len(lines)) if "</zPlaneList>" in lines[i])
    zl_ins = text.split("\n")
    if use_sr:
        zl_ins = zl_ins + ['      <SL__arrayElement uid="%d" />' % const0_uid]
    lines[i_zl_end:i_zl_end] = zl_ins

    if use_sr:
        loc = find_block(lines, 7)
        tl_close = None
        for i in range(loc[1], loc[0], -1):
            if lines[i].strip() == "</termList>":
                tl_close = i
                break
        for i in range(loc[0], loc[1] + 1):
            if "<termList elements=" in lines[i]:
                bump(i, 1)
                break
        lines[tl_close:tl_close] = const_block.split("\n")

    i_nl = next(i for i, l in enumerate(lines) if l.strip() == '<nodeList elements="1">')
    bump(i_nl, 1)
    i_nl_end = next(i for i in range(i_nl + 1, len(lines)) if "</nodeList>" in lines[i])
    lines.insert(i_nl_end, '      <SL__arrayElement uid="%d" />' % loop_uid)

    i_sl = next(i for i, l in enumerate(lines) if '<signalList elements="0" />' in l)
    sig_defs = []
    if has_in:
        sig_defs.append((62, termA_uid))
    if has_out:
        sig_defs.append((termB_uid, 203))
    if use_sr:
        sig_defs.append((const0_uid, lsrS_uid))
        sig_defs.append((rsrS_uid, 203))
    if sig_defs:
        sig_lines = ['    <signalList elements="%d">' % len(sig_defs)]
        for u1, u2 in sig_defs:
            sig_lines += make_signal_lines(uid_alloc(), [u1, u2])
        sig_lines.append("      </signalList>")
        lines[i_sl:i_sl + 1] = sig_lines

    new_text = "\n".join(lines)
    try:
        root2 = ET.fromstring(new_text)
    except ET.ParseError as ex:
        dbg = GEN_DIR / "scan" / "wire" / "dbg_while_bdhb.xml"
        dbg.parent.mkdir(parents=True, exist_ok=True)
        dbg.write_text(new_text, encoding="utf-8", newline="\n")
        log("失败：BDHb XML 解析错误: %s（调试文件: %s）" % (ex, dbg))
        return False, None, out_dir
    zl2 = root2.find("./root/zPlaneList")
    nl2 = root2.find("./root/nodeList")
    sl2 = root2.find("./root/signalList")
    exp_zl = 5 if use_sr else 4
    if len(zl2) != exp_zl or len(nl2) != 2 or len(sl2) != len(sig_defs):
        log("失败：结构校验不符 zl=%d nl=%d sl=%d" % (len(zl2), len(nl2), len(sl2)))
        return False, None, out_dir
    bdh.write_text(new_text, encoding="utf-8", newline="\n")

    # 13) 主 XML：类型槽扩展 + 名称 + MUID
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
        if t in DEF_COMMENT and ('Type="%s"' % t) not in main_text and t not in need_defs:
            need_defs.append(t)
    flat_map = dict(FLATTYPE)
    for k, t in enumerate(need_defs):
        flat_map[t] = 6 + k
    if need_defs:
        tl_i = main_text.index("      <TopLevel>")
        defs_xml = "".join(
            '      <!-- FlatTypeID %d: %s -->\n'
            '      <TypeDesc Type="%s"%s Format="inline" />\n'
            % (6 + k, DEF_COMMENT[t], t, DEF_EXTRA[t]) for k, t in enumerate(need_defs))
        main_text = main_text[:tl_i] + defs_xml + main_text[tl_i:]
    tl_end = main_text.index("        </TopLevel>")
    rows = "".join('        <TypeDesc Index="%d" FlatTypeID="%d" />\n'
                   % (s + 2, flat_map[t]) for s, t in slots)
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
    p.add_argument("--name", default="while_count")
    p.add_argument("--variant", default="sr", choices=["a", "b", "e", "n", "sr", "full"])
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--test", default="0,1,5,10,100")
    args = ap.parse_args()
    if args.cmd != "build":
        ap.print_help()
        return 2
    ok, vi, _ = build(args.name, normalize=not args.no_normalize, variant=args.variant)
    if not ok:
        return 2
    print("VI=%s variant=%s" % (vi, args.variant))
    if args.variant in ("a", "b", "n"):
        print("（变体 %s：加载测试见规范化日志；跳过运行向量）" % args.variant)
        return 0
    for ns in args.test.split(","):
        n = float(ns)
        if args.variant == "full":
            exp = max(1.0, n)
        elif args.variant == "e":
            exp = max(n - 1.0, 0.0)
        else:
            exp = (n + 1.0) * (n + 2.0) / 2.0
        r = run_read(vi, n, 0)
        got = r["result"]
        verdict = "PASS" if (got is not None and not isinstance(got, str)
                             and abs(float(got) - exp) < 1e-6) else "FAIL"
        print("  N=%-4s 输出=%-10s 期望=%-8s run_ok=%s -> %s" % (
            ns, got, exp, r["run_ok"], verdict))
        if verdict == "FAIL":
            print(r["raw"][-600:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
