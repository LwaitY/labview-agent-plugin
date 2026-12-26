#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T6c 子 VI 调用生成器（subvi_gen）

流程（骨架 + 调用者样本 + 被调 VI）：
  1) type_import：从被调 VI 提取连接器 Function 类型（CONP->Index->TopLevel->FlatTypeID），
     深拷贝类型定义子图（Leaf TypeDesc 先、Function 后），嵌套引用重编号，追加到骨架 VCTP
  2) 调用节点克隆：从调用者样本（donor：squares）切出 iUse 节点整块，uid/TypeID 重映射，
     端子类型 -> 目标堆槽（每调用点 4 端子 + 1 连接器），TopLevel 行 / IndexShift 顺延
  3) 链接表：LIvi 插入 VIVI（相对路径）、LIbd 插入 IUVI（LinkOffsetList=调用节点 uid 十六进制）
  4) 接线：const 模式=两个常量 -> 输入端子，输出端子 -> 结果；param 模式=输入A/输入B -> 端子
  5) 重建 -> 被调 VI 同目录 -> 规范化 -> 运行对照基线（verify/t6c_baseline.json）

用法:
  python subvi_gen.py build --name t6c_subvi_const --mode const --consts 4,2
  python subvi_gen.py build --name t6c_subvi_param --mode param
  python subvi_gen.py build --name x --no-verify --no-normalize
"""
import argparse
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import INDENT_OF, find_block  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import (Allocator, log, make_signal_lines, normalize_vi,  # noqa: E402
                      plan_const, reindent, run_read)

SCRIPTS = Path(__file__).resolve().parent
SKL_DIR = GEN_DIR / "extract" / "skeleton"
DONOR_DIR = GEN_DIR / "scan" / "refs" / "squares"
CALLEE_DIR = GEN_DIR / "scan" / "refs" / "distcallee"
CALLEE_NAME = "Point to Distance on Board.vi"
BASELINE_JSON = GEN_DIR / "verify" / "t6c_baseline.json"
FLAT_NUMFLOAT64 = 3
UID_TAG = re.compile(r'uid="(\d+)"')
TID_RE = re.compile(r"TypeID\((\d+)\)")
TD_TOKEN = re.compile(r'<TypeDesc\b[^>]*?(/?)>|</TypeDesc>')
SLICE_RE = re.compile(r'<TypeDescSlice IndexShift="(\d+)" Count="(\d+)" />')
ROW_RE = re.compile(r'<TypeDesc Index="(\d+)" FlatTypeID="(\d+)" />')
CONP_RE = re.compile(
    r"<CONP>\s*<!--[^>]*-->\s*<Section Index=\"0\" Format=\"inline\">\s*"
    r'<TypeDesc TypeID="(\d+)" />')


def split_type_descs(text):
    """平衡扫描顶层 <TypeDesc> 元素，返回 [(start, end)]（相对 text）"""
    blocks = []
    i = 0
    while True:
        m = TD_TOKEN.search(text, i)
        if not m:
            break
        s = m.start()
        depth = 0
        j = s
        while True:
            m2 = TD_TOKEN.search(text, j)
            if not m2:
                raise ValueError("TypeDesc 不平衡")
            tok = m2.group(0)
            j = m2.end()
            if tok.startswith("</"):
                depth -= 1
                if depth == 0:
                    blocks.append((s, j))
                    break
            elif tok.endswith("/>"):
                if depth == 0:
                    blocks.append((s, j))
                    break
            else:
                depth += 1
        i = j
    return blocks


def vctp_def_spans(main_text):
    """VCTP 内顶层类型定义（FlatTypeID 顺序）的绝对区间（含首行缩进）"""
    i = main_text.index("<VCTP>")
    tl = main_text.index("<TopLevel>", i)
    spans = split_type_descs(main_text[i:tl])
    out = []
    for a, b in spans:
        a_abs, b_abs = i + a, i + b
        ls = main_text.rfind("\n", 0, a_abs) + 1
        if main_text[ls:a_abs].strip() == "":
            a_abs = ls
        out.append((a_abs, b_abs))
    return out


def parse_toplevel(main_text):
    i = main_text.index("<TopLevel>")
    j = main_text.index("</TopLevel>", i)
    return {int(a): int(b) for a, b in ROW_RE.findall(main_text[i:j])}


def nested_typeids(raw):
    return [int(x) for x in re.findall(r'<TypeDesc TypeID="(\d+)"', raw)]


def collect_import_order(defs, root):
    """后序收集（叶子先、连接器后），去重"""
    order = []

    def visit(fid):
        if fid in order:
            return
        for r in nested_typeids(defs[fid]):
            visit(r)
        order.append(fid)

    visit(root)
    return order


def type_name(raw):
    m = re.search(r'Type="(\w+)"', raw)
    return m.group(1) if m else "?"


def ensure_callee(callee_dir=None, callee_name=None):
    """确保被调 VI 位于 out/（与生成物同目录，相对链接可解析）"""
    callee_dir = Path(callee_dir) if callee_dir else CALLEE_DIR
    callee_name = callee_name or CALLEE_NAME
    dst = GEN_DIR / "out" / callee_name
    if dst.exists():
        return True
    log("被调 VI 缺失，重建: %s" % dst)
    rc, _ = run_pylabview(["-c", "-m", str(callee_dir / "main.xml"), "-i", str(dst)],
                          GEN_DIR / "verify" / "t6c_callee_rebuild.log")
    return dst.exists()


def build(name, mode="const", consts=(4, 2), position=(430, 300),
          donor_uid=247, normalize=True, donor_dir=None, callee_dir=None,
          callee_name=None, link_name=None, term_map=None,
          link_mode="relative", vilib_path=None, donor_link_name=None, poly=False):
    donor_dir = Path(donor_dir) if donor_dir else DONOR_DIR
    callee_dir = Path(callee_dir) if callee_dir else CALLEE_DIR
    callee_name = callee_name or CALLEE_NAME
    donor_link_name = donor_link_name or callee_name
    link_name = link_name or callee_name
    term_map = term_map or {"out": 0, "in_a": 2, "in_b": 3}
    if not (SKL_DIR / "skl.xml").exists():
        log("失败：骨架提取不存在: %s" % SKL_DIR)
        return None
    out_dir = GEN_DIR / "extract" / name
    out_vi = GEN_DIR / "out" / (name + ".vi")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for p in SKL_DIR.iterdir():
        if p.is_file() and not p.name.endswith(".bak"):
            shutil.copy2(p, out_dir / p.name)

    skl = (out_dir / "skl.xml").read_text(encoding="utf-8")
    muid_m = re.search(r'(<MUID>\s*<!--[^>]*-->\s*<Section Index="0" Value=")(\d+)(")', skl)
    uid_alloc = Allocator(int(muid_m.group(2)) + 1)

    # ---------- 1) type_import：被调连接器类型 ----------
    callee_text = (callee_dir / "main.xml").read_text(encoding="utf-8")
    callee_defs = [callee_text[a:b] for a, b in vctp_def_spans(callee_text)]
    callee_tl = parse_toplevel(callee_text)
    conn_index = int(CONP_RE.search(callee_text).group(1))
    f_conn = callee_tl[conn_index]
    conn_raw = callee_defs[f_conn]
    if 'Type="Function"' not in conn_raw:
        log("失败：被调连接器类型不是 Function（CONP Index=%d -> FlatTypeID=%d）" % (conn_index, f_conn))
        return None
    conn_children = re.findall(r'<TypeDesc TypeID="(\d+)" Flags="([0-9xA-Fa-f]+)" />', conn_raw)
    import_order = collect_import_order(callee_defs, f_conn)

    skl_spans = vctp_def_spans(skl)
    fid_map = {old: len(skl_spans) + i for i, old in enumerate(import_order)}
    new_defs = []
    for old in import_order:
        raw = callee_defs[old]
        raw = re.sub(r'<TypeDesc TypeID="(\d+)"',
                     lambda m: '<TypeDesc TypeID="%d"' % fid_map[int(m.group(1))], raw)
        new_defs.append(raw.rstrip())
    log("type_import: 被调连接器 FlatTypeID %d（%d 端子）-> 导入 %d 个定义 %s"
        % (f_conn, len(conn_children), len(import_order),
           ", ".join("%d->%d" % (o, fid_map[o]) for o in import_order)))

    # ---------- 2) donor iUse 节点 ----------
    donor_main = (donor_dir / "main.xml").read_text(encoding="utf-8")
    donor_bdh = (donor_dir / "main_BDHb.xml").read_text(encoding="utf-8")
    d_lines = donor_bdh.split("\n")
    loc = find_block(d_lines, donor_uid)
    if not loc:
        log("失败：donor BDHb 找不到 uid=%d" % donor_uid)
        return None
    block = "\n".join(d_lines[loc[0]:loc[1] + 1])
    if callee_name not in block:
        log("失败：donor 节点标签不含 %s" % callee_name)
        return None

    term_info = []
    for m in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',
                         block, re.S):
        t_uid = int(m.group(1))
        body = m.group(2)
        tid = int(re.search(r'TypeID\((\d+)\)', body).group(1))
        pid = re.search(r'<paramIdx>(\d+)</paramIdx>', body)
        term_info.append({"uid": t_uid, "tid": tid,
                          "paramIdx": int(pid.group(1)) if pid else 0})
    conn_tm = int(re.search(r'<connectorTM>TypeID\((\d+)\)</connectorTM>', block).group(1))
    if len(term_info) != len(conn_children):
        log("失败：端点数不一致 term=%d conn=%d" % (len(term_info), len(conn_children)))
        return None

    # polyIUse：导入 donor 的多态连接器类型子图（含 16 端子类型），
    # 端子类型按多态子项映射（而非 (DBL) 实例连接器的 Void 槽）。
    poly_fid_map = {}
    poly_children = []
    f_poly = None
    if poly:
        donor_spans = vctp_def_spans(donor_main)
        donor_defs = [donor_main[a:b] for a, b in donor_spans]
        donor_tl = parse_toplevel(donor_main)
        f_poly = next((flat for flat in donor_tl.values()
                       if type_name(donor_defs[flat]) == "PolyVI"), None)
        if f_poly is None:
            log("失败：donor 未找到 PolyVI 类型定义")
            return None
        poly_order = collect_import_order(donor_defs, f_poly)
        base = len(skl_spans) + len(import_order)
        poly_fid_map = {old: base + i for i, old in enumerate(poly_order)}
        for old in poly_order:
            raw = donor_defs[old]
            raw = re.sub(r'<TypeDesc TypeID="(\d+)"',
                         lambda m: '<TypeDesc TypeID="%d"' % poly_fid_map[int(m.group(1))],
                         raw)
            new_defs.append(raw.rstrip())
        log("poly 类型导入: PolyVI flat %d（追加 %d 定义）；connectorTM 指向 PolyVI"
            % (f_poly, len(poly_order)))

    skl_slice = SLICE_RE.search(skl)
    skl_ishift, skl_count = int(skl_slice.group(1)), int(skl_slice.group(2))
    slot_base = skl_count + 1
    system_new_index = skl_ishift
    ishift_new = skl_ishift + 1
    offset_new = ishift_new - 1

    slot_rows = []
    old_tid_map = {}
    for k, t in enumerate(term_info):
        idx = t["paramIdx"]
        if idx >= len(conn_children):
            log("失败：端子 paramIdx=%d 超出连接器端子数 %d" % (idx, len(conn_children)))
            return None
        child_flat = fid_map[int(conn_children[idx][0])]
        slot_rows.append((slot_base + k, child_flat))
        old_tid_map[t["tid"]] = slot_base + k
    slot_rows.append((slot_base + len(term_info),
                      poly_fid_map[f_poly] if poly else fid_map[f_conn]))
    old_tid_map[conn_tm] = slot_base + len(term_info)

    leftovers = [int(x) for x in TID_RE.findall(block) if int(x) not in old_tid_map]
    if leftovers:
        log("失败：donor 块存在未映射 TypeID: %s" % leftovers)
        return None
    block = TID_RE.sub(lambda m: "TypeID(%d)" % old_tid_map[int(m.group(1))], block)

    old_uids = []
    for m in UID_TAG.finditer(block):
        v = int(m.group(1))
        if v not in old_uids:
            old_uids.append(v)
    uid_map = {u: uid_alloc() for u in old_uids}
    node_new_uid = uid_map[donor_uid]
    block = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % uid_map[int(m.group(1))], block)

    x, y = position
    bm = list(re.finditer(r"<bounds>\(([^)]*)\)</bounds>", block))
    if bm:
        m = bm[-1]
        block = (block[:m.start(1)] + "%d, %d, %d, %d" % (x, y, x + 32, y + 32)
                 + block[m.end(1):])
    if link_name != callee_name:
        block, n_lab = re.subn(r'(<text>)"[^"]*"(</text>)',
                               lambda mm: mm.group(1) + '"%s"' % link_name + mm.group(2),
                               block, count=1)
        log("调用节点标签: %s（%d 处）" % (link_name, n_lab))
    block = reindent(block, INDENT_OF(block.split("\n")[0]), 6)
    log("调用节点: donor uid=%d -> %d（端子新 uid %s）"
        % (donor_uid, node_new_uid,
           "/".join(str(uid_map[t["uid"]]) for t in term_info)))

    # ---------- 3) 常量（const 模式） ----------
    const_plans = []
    if mode == "const":
        n_slots = len(slot_rows)

        def const_slot_alloc(tname):
            slot = (slot_base + n_slots + len(const_plans_slots[0]), tname)
            const_plans_slots[0].append(slot)
            return slot

        const_plans_slots = [[]]
        for i, cv in enumerate(consts):
            spec = {"id": "c%d" % (i + 1), "const": float(cv),
                    "position": [x - 170, y - 20 + i * 110]}
            const_plans.append(plan_const(spec, uid_alloc, const_slot_alloc))

    # ---------- 3b) 顶层连线（先分配 uid，确保 MUID 覆盖全部对象） ----------
    sig_defs = []
    def tterm(key):
        return uid_map[term_info[term_map[key]]["uid"]]
    if mode == "none":
        pass
    elif mode == "out":
        sig_defs.append((tterm("out"), 203))
    elif mode == "const":
        sig_defs.append((const_plans[0]["outputs"][0], tterm("in_a")))
        sig_defs.append((const_plans[1]["outputs"][0], tterm("in_b")))
        sig_defs.append((tterm("out"), 203))
    else:
        sig_defs.append((62, tterm("in_a")))
        sig_defs.append((89, tterm("in_b")))
        sig_defs.append((tterm("out"), 203))
    sig_uids = [uid_alloc() for _ in sig_defs]

    # ---------- 4) 主 XML 编辑 ----------
    # 4a) DTHP 注释 + TypeDescSlice
    dthp_i = skl.index("<DTHP>")
    dthp_j = skl.index("</DTHP>")
    old_comments = re.findall(r'<!-- Heap TypeID\s+(\d+) = Consolidated TypeID\s+\d+:\s*([\w ]+?)\s*-->',
                              skl[dthp_i:dthp_j])
    comment_lines = "".join('      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->\n'
                            % (int(h), int(h) + offset_new, nm) for h, nm in old_comments)
    for k, t in enumerate(term_info):
        nm = type_name(callee_defs[int(conn_children[t["paramIdx"]][0])])
        comment_lines += ('      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->\n'
                          % (slot_base + k, slot_base + k + offset_new, nm))
    comment_lines += ('      <!-- Heap TypeID %2d = Consolidated TypeID %2d: Function -->\n'
                      % (slot_base + len(term_info), slot_base + len(term_info) + offset_new))
    for pl in const_plans:
        for s, _t in pl["slots"]:
            comment_lines += ('      <!-- Heap TypeID %2d = Consolidated TypeID %2d: NumFloat64 -->\n'
                              % (s, s + offset_new))
    cs = skl.index("      <!-- Heap TypeID", dthp_i)
    ce = skl.index("<TypeDescSlice", dthp_i)
    skl = skl[:cs] + comment_lines + "      " + skl[ce:]
    skl = SLICE_RE.sub('<TypeDescSlice IndexShift="%d" Count="%d" />'
                       % (ishift_new, skl_count + len(slot_rows) + sum(len(p["slots"]) for p in const_plans)),
                       skl, count=1)

    # 4b) VCTP 新定义（追加在 <TopLevel> 行前）
    tl_abs = skl.index("<TopLevel>")
    tl_line = skl.rindex("\n", 0, tl_abs) + 1
    skl = skl[:tl_line] + "".join(d + "\n" for d in new_defs) + skl[tl_line:]

    # 4c) TopLevel：现有堆行 +1；新增 VIVI 行（系统索引 3）+ 新堆行
    tl_i = skl.index("<TopLevel>")
    tl_line = skl.rindex("\n", 0, tl_i) + 1
    tl_j = skl.index("</TopLevel>", tl_i) + len("</TopLevel>")
    rows = [(int(a), int(b)) for a, b in ROW_RE.findall(skl[tl_i:tl_j])]
    new_rows = [(i + 1, f) if i >= skl_ishift else (i, f) for i, f in rows]
    new_rows.append((system_new_index, fid_map[f_conn]))
    new_rows += [(s + offset_new, flat) for s, flat in slot_rows]
    for pl in const_plans:
        for s, _t in pl["slots"]:
            new_rows.append((s + offset_new, FLAT_NUMFLOAT64))
    rows_text = "".join('        <TypeDesc Index="%d" FlatTypeID="%d" />\n' % (i, f)
                        for i, f in sorted(new_rows))
    skl = skl[:tl_line] + "      <TopLevel>\n" + rows_text + "      </TopLevel>" + skl[tl_j:]

    # 4d) LIvi：<LVIN /> -> VIVI 条目（TypeID=新系统索引）
    def _relink(blk):
        """改写链接：relative=同目录；vilib=<vilib>/路径/文件名"""
        blk = re.sub(r'<LinkSaveQualName>\s*<String>[^<]*</String>',
                     '<LinkSaveQualName>\n            <String>%s</String>' % link_name,
                     blk, count=1)
        if link_mode == "vilib":
            segs = ["&lt;vilib&gt;"] + list(vilib_path or ["Utility"]) + [link_name]
            body = "\n".join("            <String>%s</String>" % s for s in segs)
            blk = re.sub(r'<LinkSavePathRef[^>]*>[\s\S]*?</LinkSavePathRef>',
                         '<LinkSavePathRef Ident="PTH0" TpVal="0">\n'
                         + body + '\n            </LinkSavePathRef>',
                         blk, count=1)
        else:
            blk = re.sub(r'<LinkSavePathRef[^>]*>[\s\S]*?</LinkSavePathRef>',
                         '<LinkSavePathRef Ident="PTH0" TpVal="1">\n'
                         '            <String />\n'
                         '            <String>%s</String>\n'
                         '            </LinkSavePathRef>' % link_name,
                         blk, count=1)
        return blk

    vblocks = re.findall(r'<VIVI\b[^>]*>.*?</VIVI>', donor_main, re.S)
    vivi = next((b for b in vblocks if "<String>%s</String>" % donor_link_name in b), None)
    if vivi is None:
        if link_name != callee_name:
            # donor 只有 IUVI（vi.lib 调用）时，按相同结构新建 VIVI（相对链接）
            vivi = (
                '<VIVI LinkSaveFlag="0" VILinkLibVersion="1" VILinkFieldA="0" '
                'VILinkField4="1" VILinkFieldB="" VILinkFieldC="" VILinkFieldD="0" '
                'TypedLinkFlags="0">\n'
                '          <LinkSaveQualName>\n'
                '            <String>%s</String>\n'
                '            </LinkSaveQualName>\n'
                '          <LinkSavePathRef Ident="PTH0" TpVal="1">\n'
                '            <String />\n'
                '            <String>%s</String>\n'
                '            </LinkSavePathRef>\n'
                '          <TypeDesc TypeID="0" />\n'
                '          </VIVI>' % (link_name, link_name))
            log("VIVI: donor 无条目，已构造相对链接 %s" % link_name)
        else:
            log("失败：donor main.xml 未找到 %s 的 VIVI 条目" % callee_name)
            return None
    if link_name != callee_name or link_mode != "relative":
        vivi = _relink(vivi)
        log("VIVI 链接: %s（%s）" % (link_name, link_mode))
    vivi = re.sub(r'<TypeDesc TypeID="\d+" />',
                  '<TypeDesc TypeID="%d" />' % system_new_index, vivi, count=1)
    vivi_lines = vivi.split("\n")
    vivi_lines[0] = "        " + vivi_lines[0]
    vivi_text = "\n".join(vivi_lines)
    lvin_m = re.search(r'([ \t]*)<LVIN\s*/>', skl)
    if not lvin_m:
        log("失败：骨架 LIvi 无空 <LVIN />")
        return None
    ind_lv = lvin_m.group(1)
    skl = (skl[:lvin_m.start()] + ind_lv + "<LVIN>\n" + vivi_text + "\n"
           + ind_lv + "</LVIN>" + skl[lvin_m.end():])

    # 4e) LIbd：<BDHP /> -> IUVI 条目（LinkOffsetList=新节点 uid）
    iblocks = re.findall(r'<IUVI\b[^>]*>.*?</IUVI>', donor_main, re.S)
    iuvi = next((b for b in iblocks if "<String>%s</String>" % donor_link_name in b), None)
    if iuvi is None:
        log("失败：donor main.xml 未找到 %s 的 IUVI 条目" % callee_name)
        return None
    if link_name != callee_name or link_mode != "relative":
        iuvi = _relink(iuvi)
        log("IUVI 链接: %s（%s）" % (link_name, link_mode))
    iuvi = re.sub(r'<LinkOffsetList>.*?</LinkOffsetList>',
                  '<LinkOffsetList>\n            <Offset>0x%04X</Offset>\n            </LinkOffsetList>'
                  % node_new_uid, iuvi, flags=re.S)
    iuvi_lines = iuvi.split("\n")
    iuvi_lines[0] = "        " + iuvi_lines[0]
    iuvi_text = "\n".join(iuvi_lines)
    bdhp_m = re.search(r'([ \t]*)<BDHP\s*/>', skl)
    if not bdhp_m:
        log("失败：骨架 LIbd 无空 <BDHP />")
        return None
    ind_bd = bdhp_m.group(1)
    skl = (skl[:bdhp_m.start()] + ind_bd + "<BDHP>\n" + iuvi_text + "\n"
           + ind_bd + "</BDHP>" + skl[bdhp_m.end():])

    # 4f) MUID / 名称（MUID 需重定位：前面编辑改变了偏移）
    new_muid = uid_alloc.next - 1
    muid_m2 = re.search(r'(<MUID>\s*<!--[^>]*-->\s*<Section Index="0" Value=")(\d+)(")', skl)
    skl = skl[:muid_m2.start(2)] + str(new_muid) + skl[muid_m2.end(2):]
    skl = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
                 lambda m: m.group(1) + name + ".vi" + m.group(2), skl, count=1)
    (out_dir / "skl.xml").write_text(skl, encoding="utf-8", newline="\n")

    # ---------- 5) BDHb 编辑 ----------
    bdh_path = out_dir / "skl_BDHb.xml"
    lines = bdh_path.read_text(encoding="utf-8").split("\n")
    base_zl = int(re.search(r'<zPlaneList elements="(\d+)"',
                            next(l for l in lines if "<zPlaneList elements=" in l)).group(1))

    def bump(ix, delta):
        m = re.search(r'elements="(\d+)"', lines[ix])
        lines[ix] = lines[ix][:m.start(1)] + str(int(m.group(1)) + delta) + lines[ix][m.end(1):]

    # iUse 块 + 常量引用 -> zPlaneList
    i_zl = next(i for i, l in enumerate(lines) if "<zPlaneList elements=" in l)
    bump(i_zl, 1 + len(const_plans))
    i_zl_end = next(i for i in range(i_zl + 1, len(lines)) if "</zPlaneList>" in lines[i])
    ins = block.split("\n")
    for pl in const_plans:
        ins.append('      <SL__arrayElement uid="%d" />' % pl["new_prim_uid"])
    lines[i_zl_end:i_zl_end] = ins

    # 常量定义 -> sRN(7) termList
    if const_plans:
        loc7 = find_block(lines, 7)
        if not loc7:
            log("失败：骨架 sRN(7) 未找到")
            return None
        tl_close = None
        for i2 in range(loc7[1] - 1, loc7[0], -1):
            if lines[i2].strip() == "</termList>":
                tl_close = i2
                break
        for i2 in range(loc7[0], loc7[1] + 1):
            if "<termList elements=" in lines[i2]:
                bump(i2, len(const_plans))
                break
        cins = []
        for pl in const_plans:
            cins.extend(pl["block"].split("\n"))
        lines[tl_close:tl_close] = cins

    # iUse 引用 -> nodeList
    i_nl = next(i for i, l in enumerate(lines) if "<nodeList elements=" in l)
    bump(i_nl, 1)
    i_nl_end = next(i for i in range(i_nl + 1, len(lines)) if "</nodeList>" in lines[i])
    ind = " " * (INDENT_OF(lines[i_nl]) + 2)
    lines.insert(i_nl_end, ind + '<SL__arrayElement uid="%d" />' % node_new_uid)

    # signalList
    i_sl = next(i for i, l in enumerate(lines) if '<signalList elements="0" />' in l)
    sl_lines = ['    <signalList elements="%d">' % len(sig_defs)]
    for su, (u1, u2) in zip(sig_uids, sig_defs):
        sl_lines += make_signal_lines(su, [u1, u2])
    sl_lines.append("      </signalList>")
    lines[i_sl:i_sl + 1] = sl_lines

    new_text = "\n".join(lines)
    try:
        root2 = ET.fromstring(new_text)
    except ET.ParseError as ex:
        dbg = GEN_DIR / "scan" / "tmp" / ("%s_bdhb_dbg.xml" % name)
        dbg.parent.mkdir(parents=True, exist_ok=True)
        dbg.write_text(new_text, encoding="utf-8", newline="\n")
        log("失败：BDHb XML 解析错误: %s（调试: %s）" % (ex, dbg))
        return None
    zl2 = root2.find("./root/zPlaneList")
    nl2 = root2.find("./root/nodeList")
    sl2 = root2.find("./root/signalList")
    exp_zl = base_zl + 1 + len(const_plans)
    if len(zl2) != exp_zl or len(nl2) != 2 or len(sl2) != len(sig_defs):
        log("失败：结构校验不符 zl=%d(期望%d) nl=%d sl=%d" % (len(zl2), exp_zl, len(nl2), len(sl2)))
        return None
    bdh_path.write_text(new_text, encoding="utf-8", newline="\n")
    log("BDHb: zPlaneList %d->%d, nodeList=2, signal=%d" % (base_zl, len(zl2), len(sig_defs)))

    # ---------- 6) 重建 ----------
    rc, _ = run_pylabview(["-c", "-m", str(out_dir / "skl.xml"), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return None
    if link_mode == "relative" and not ensure_callee(callee_dir, link_name):
        log("失败：被调 VI 不可用（%s）" % (GEN_DIR / "out" / link_name))
        return None
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-200:]))
    log("生成成功: %s（模式 %s，类型槽 %d+%d，调用节点 uid=%d）"
        % (out_vi, mode, len(slot_rows), sum(len(p["slots"]) for p in const_plans),
           node_new_uid))
    return out_vi


def verify(name, mode, consts):
    vi = GEN_DIR / "out" / (name + ".vi")
    base = json.loads(BASELINE_JSON.read_text(encoding="utf-8"))
    vecs = base["vectors"]
    if mode == "const":
        vecs = [v for v in vecs if (int(v["in1"]), int(v["in2"])) == tuple(consts)]
    ok_all = True
    for v in vecs:
        r = run_read(vi, v["in1"], v["in2"])
        exp = float(v["out_end"])
        got = r["result"]
        ok = (r["run_ok"] and got is not None and not isinstance(got, str)
              and abs(float(got) - exp) < 1e-6)
        ok_all = ok_all and ok
        print("  (%s,%s) -> %s（期望结束像素 %s）run_ok=%s -> %s"
              % (v["in1"], v["in2"], got, exp, r["run_ok"], "PASS" if ok else "FAIL"))
        if not ok:
            print(r["raw"][-900:])
    print("VERDICT=%s" % ("PASS" if ok_all else "FAIL"))
    return ok_all


def main():
    ap = argparse.ArgumentParser(description="T6c 子 VI 调用生成器")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", required=True)
    p.add_argument("--mode", default="const", choices=["const", "param"])
    p.add_argument("--consts", default="4,2")
    p.add_argument("--position", default="430,300")
    p.add_argument("--donor-uid", type=int, default=247)
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--no-verify", action="store_true")
    args = ap.parse_args()
    if args.cmd != "build":
        ap.print_help()
        return 2
    consts = tuple(int(float(x)) for x in args.consts.split(","))
    pos = tuple(int(x) for x in args.position.split(","))
    vi = build(args.name, mode=args.mode, consts=consts, position=pos,
               donor_uid=args.donor_uid, normalize=not args.no_normalize)
    if vi is None:
        return 2
    print("VI=%s" % vi)
    if not args.no_verify and BASELINE_JSON.exists():
        return 0 if verify(args.name, args.mode, consts) else 5
    return 0


if __name__ == "__main__":
    sys.exit(main())
