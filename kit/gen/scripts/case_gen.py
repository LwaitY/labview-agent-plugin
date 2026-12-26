#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T6b 布尔 Case 结构生成器（case_gen）

组成：
  1) Case 结构：克隆 `Case Structure - Selector Data Types.vi` 的布尔结构（uid=162，2 帧 假/真）
  2) 隧道：克隆 `Wait_on_Event_Sync.vi` 的输出 selTun（uid=401/term=411）模板，
     2 帧各建内层隧道端子；结构侧 1 个输出端子 -> 结果
  3) 帧内容：假分支=常量1、真分支=常量2（plan_const），帧内常量 -> 隧道内层端子
  4) 选择器：Greater 原语（A>B -> 布尔）接结构选择器端子
  5) 顶层连线：IN_A/IN_B -> Greater；Greater.out -> 选择器；隧道输出 -> 结果

验收：A>B -> 常量2，否则 -> 常量1
用法:
  python case_gen.py build --name t6b_case --consts 1,2
"""
import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import INDENT_OF, find_block  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import (Allocator, load_samples, log, make_signal_lines,  # noqa: E402
                      normalize_vi, plan_const, plan_prim, reindent, run_read)

SKL_DIR = GEN_DIR / "extract" / "skeleton"
CASE_BDH = GEN_DIR / "scan" / "refs" / "case1" / "main_BDHb.xml"
CASE_UID = 162          # 布尔 Case 结构（case1）
CASE_SEL_TID = 19       # 选择器堆类型（case1 -> Boolean）
PRIM_KEY = "1110_113"   # Greater?（in2 > in1）
FLATTYPE = {"NumFloat64": 3, "Boolean": 6}
SENT = 900001           # 哨兵 uid 起点
SENT_TID = 900001       # 哨兵 TypeID（隧道描述）
UID_TAG = re.compile(r'uid="(\d+)"')
TID_RE = re.compile(r"TypeID\((\d+)\)")
SLICE_RE = re.compile(r'<TypeDescSlice IndexShift="(\d+)" Count="(\d+)" />')
ROW_RE = re.compile(r'<TypeDesc Index="(\d+)" FlatTypeID="(\d+)" />')


def matching_close(lines, open_line, tag="termList"):
    """返回 [open_line, close_line]：按 <tag>/</tag> 深度配对"""
    depth = 0
    for j in range(open_line, len(lines)):
        depth += len(re.findall(r"<%s\b" % tag, lines[j]))
        depth -= len(re.findall(r"</%s>" % tag, lines[j]))
        if depth == 0:
            return j
    raise KeyError("未配对 %s @line %d" % (tag, open_line))


def find_line(lines, rng, pat):
    for i in range(rng[0], rng[1] + 1):
        if pat in lines[i]:
            return i
    return None


def bump_elements(lines, ix, delta):
    m = re.search(r'elements="(\d+)"', lines[ix])
    lines[ix] = lines[ix][:m.start(1)] + str(int(m.group(1)) + delta) + lines[ix][m.end(1):]


def build(name, consts=(1, 2), position=(430, 240), normalize=True):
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
    slice_m = SLICE_RE.search(skl)
    skl_ishift, skl_count = int(slice_m.group(1)), int(slice_m.group(2))
    offset = skl_ishift - 1
    slots = []

    def slot_alloc(tname):
        s = (skl_count + 1 + len(slots), tname)
        slots.append(s)
        return s

    case_slot = slot_alloc("Boolean")
    tun_slot = slot_alloc("NumFloat64")

    # ---------- 1) Case 结构克隆（含隧道插入，哨兵 uid） ----------
    case_lines = CASE_BDH.read_text(encoding="utf-8").split("\n")
    loc = find_block(case_lines, CASE_UID)
    if not loc:
        log("失败：case1 中找不到结构 uid=%d" % CASE_UID)
        return None
    lines = case_lines[loc[0]:loc[1] + 1]
    tids = TID_RE.findall("\n".join(lines))
    if tids != [str(CASE_SEL_TID)]:
        log("警告：Case 结构 TypeID 列表异常: %s" % tids)

    sent = {"tun": SENT, "f0": SENT + 1, "f1": SENT + 2, "self": SENT + 3}
    self_term = [
        '          <SL__arrayElement class="term" uid="%d">' % sent["self"],
        '            <objFlags>4194368</objFlags>',
        '            <dco class="selTun" uid="%d">' % sent["tun"],
        '              <objFlags>2049</objFlags>',
        '              <termList elements="3">',
        '                <SL__arrayElement uid="%d" />' % sent["f0"],
        '                <SL__arrayElement uid="%d" />' % sent["f1"],
        '                <SL__arrayElement uid="%d" />' % sent["self"],
        '                </termList>',
        '              <typeDesc>TypeID(%d)</typeDesc>' % SENT_TID,
        '              <termBounds>(68, 107, 77, 116)</termBounds>',
        '              </dco>',
        '            </SL__arrayElement>',
    ]

    def frame_term(sent_uid):
        return [
            '                  <SL__arrayElement class="term" uid="%d">' % sent_uid,
            '                    <objFlags>4358144</objFlags>',
            '                    <dco uid="%d" />' % sent["tun"],
            '                    </SL__arrayElement>',
        ]

    ins = []
    for fkey, skey, s_uid in ((170, 174, sent["f0"]), (176, 180, sent["f1"])):
        srng = find_block(lines, skey)
        i = find_line(lines, srng, "<termList elements=")
        ins.append((i, "bump", 1))
        ins.append((matching_close(lines, i), "insert", frame_term(s_uid)))
    st_tl = find_line(lines, (0, len(lines) - 1), "<termList elements=")
    ins.append((st_tl, "bump", 1))
    ins.append((matching_close(lines, st_tl), "insert", self_term))
    tl_i = find_line(lines, (0, len(lines) - 1), '<tunnelList elements="0" />')
    ins.append((tl_i, "replace", ['        <tunnelList elements="1">',
                                  '          <SL__arrayElement uid="%d" />' % sent["tun"],
                                  '          </tunnelList>']))
    for idx, kind, payload in sorted(ins, key=lambda x: -x[0]):
        if kind == "bump":
            bump_elements(lines, idx, payload)
        elif kind == "insert":
            lines[idx:idx] = payload
        elif kind == "replace":
            lines[idx:idx + 1] = payload

    # ---------- 2) 常量与 Greater 计划 ----------
    const_plans = []
    for i2, cv in enumerate(consts):
        spec = {"id": "c%d" % (i2 + 1), "const": float(cv), "position": [90, 90]}
        const_plans.append(plan_const(spec, uid_alloc, slot_alloc))
    samples = load_samples()
    prim_plan = plan_prim({"id": "g", "key": PRIM_KEY,
                           "position": [position[0] - 60, position[1] + 330]},
                          samples, uid_alloc, slot_alloc)

    # ---------- 3) uid/TypeID 重映射（含哨兵） ----------
    uids = []
    for m in UID_TAG.finditer("\n".join(lines)):
        v = int(m.group(1))
        if v not in uids:
            uids.append(v)
    uid_map = {u: uid_alloc() for u in uids}
    for k in ("tun", "f0", "f1", "self"):
        uid_map[sent[k]] = uid_alloc()
    tid_map = {CASE_SEL_TID: case_slot[0], SENT_TID: tun_slot[0]}
    text = "\n".join(lines)
    text = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % uid_map[int(m.group(1))], text)
    text = TID_RE.sub(lambda m: "TypeID(%d)" % tid_map[int(m.group(1))], text)
    lines = text.split("\n")

    # ---------- 4) 帧内常量插入（uid 已定） ----------
    for fkey, skey, cplan, f_uid in ((170, 174, const_plans[0], sent["f0"]),
                                     (176, 180, const_plans[1], sent["f1"])):
        frng = find_block(lines, uid_map[fkey])
        i_zl = find_line(lines, frng, "<zPlaneList elements=")
        bump_elements(lines, i_zl, 1)
        zl_close = matching_close(lines, i_zl, "zPlaneList")
        lines[zl_close:zl_close] = ['              <SL__arrayElement uid="%d" />' % cplan["new_prim_uid"]]

        srng = find_block(lines, uid_map[skey])
        i_tl = find_line(lines, srng, "<termList elements=")
        bump_elements(lines, i_tl, 1)
        tl_close = matching_close(lines, i_tl)
        lines[tl_close:tl_close] = cplan["block"].split("\n")

        frng = find_block(lines, uid_map[fkey])
        i_sl = find_line(lines, frng, '<signalList elements="0" />')
        su = uid_alloc()
        sl = ['            <signalList elements="1">']
        sl += make_signal_lines(su, [cplan["outputs"][0], uid_map[f_uid]])
        sl.append("            </signalList>")
        lines[i_sl:i_sl + 1] = sl

    case_text = "\n".join(lines)
    case_uid_final = uid_map[CASE_UID]
    sel_term_final = uid_map[186]
    self_term_final = uid_map[sent["self"]]

    # 平移：根 bounds（shortCount 前最后一个 <bounds>）与 contRect
    sc = case_text.index("<shortCount>")
    mroot = None
    for m in re.finditer(r"<bounds>\(([^)]*)\)</bounds>", case_text[:sc]):
        mroot = m
    if mroot:
        old = [int(x) for x in mroot.group(1).split(",")]
        dx, dy = position[0] - old[0], position[1] - old[1]
        case_text = (case_text[:mroot.start(1)]
                     + "%d, %d, %d, %d" % (position[0], position[1],
                                           old[2] + dx, old[3] + dy)
                     + case_text[mroot.end(1):])
    else:
        dx = dy = 0
    mr = re.search(r"<contRect>\(([^)]*)\)</contRect>", case_text)
    if mr:
        rr = [int(x) for x in mr.group(1).split(",")]
        case_text = (case_text[:mr.start(1)]
                     + "%d, %d, %d, %d" % (rr[0] + dx, rr[1] + dy, rr[2] + dx, rr[3] + dy)
                     + case_text[mr.end(1):])
    case_text = reindent(case_text, INDENT_OF(case_text.split("\n")[0]), 6)

    # ---------- 5) 主 XML 类型表 ----------
    if '"Boolean"' not in skl:
        tl_i = skl.index("<TopLevel>")
        tl_line = skl.rindex("\n", 0, tl_i) + 1
        skl = (skl[:tl_line]
               + '      <!-- FlatTypeID 6: Type Descriptor with Boolean data -->\n'
               + '      <TypeDesc Type="Boolean" Format="inline" />\n'
               + skl[tl_line:])
    comments = "".join('      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->\n'
                       % (s, s + offset, t) for s, t in slots)
    cs = skl.index("      <!-- Heap TypeID", skl.index("<DTHP>"))
    ce = skl.index("<TypeDescSlice", skl.index("<DTHP>"))
    skl = skl[:cs] + comments + "      " + skl[ce:]
    skl = SLICE_RE.sub('<TypeDescSlice IndexShift="%d" Count="%d" />'
                       % (skl_ishift, skl_count + len(slots)), skl, count=1)
    tl_i = skl.index("<TopLevel>")
    tl_line = skl.rindex("\n", 0, tl_i) + 1
    tl_j = skl.index("</TopLevel>", tl_i) + len("</TopLevel>")
    rows = [(int(a), int(b)) for a, b in ROW_RE.findall(skl[tl_i:tl_j])]
    rows += [(s + offset, FLATTYPE[t]) for s, t in slots]
    rows_text = "".join('        <TypeDesc Index="%d" FlatTypeID="%d" />\n' % (a, b)
                        for a, b in sorted(rows))
    skl = (skl[:tl_line] + "      <TopLevel>\n" + rows_text + "      </TopLevel>"
           + skl[tl_j:])
    new_muid = uid_alloc.next - 1
    muid_m2 = re.search(r'(<MUID>\s*<!--[^>]*-->\s*<Section Index="0" Value=")(\d+)(")', skl)
    skl = skl[:muid_m2.start(2)] + str(new_muid) + skl[muid_m2.end(2):]
    skl = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
                 lambda m: m.group(1) + name + ".vi" + m.group(2), skl, count=1)
    (out_dir / "skl.xml").write_text(skl, encoding="utf-8", newline="\n")

    # ---------- 6) BDHb 组装 ----------
    bdh_path = out_dir / "skl_BDHb.xml"
    lines = bdh_path.read_text(encoding="utf-8").split("\n")
    base_zl = int(re.search(r'<zPlaneList elements="(\d+)"',
                            next(l for l in lines if "<zPlaneList elements=" in l)).group(1))
    i_zl = next(i for i, l in enumerate(lines)
                if INDENT_OF(l) == 4 and "<zPlaneList elements=" in l)
    bump_elements(lines, i_zl, 2)
    i_zl_end = next(i for i in range(i_zl + 1, len(lines)) if "</zPlaneList>" in lines[i])
    lines[i_zl_end:i_zl_end] = case_text.split("\n") + prim_plan["block"].split("\n")

    i_nl = next(i for i, l in enumerate(lines)
                if INDENT_OF(l) == 4 and "<nodeList elements=" in l)
    bump_elements(lines, i_nl, 2)
    i_nl_end = next(i for i in range(i_nl + 1, len(lines)) if "</nodeList>" in lines[i])
    ind = " " * (INDENT_OF(lines[i_nl]) + 2)
    lines[i_nl_end:i_nl_end] = [ind + '<SL__arrayElement uid="%d" />' % case_uid_final,
                                ind + '<SL__arrayElement uid="%d" />' % prim_plan["new_prim_uid"]]

    top_sigs = [(62, prim_plan["inputs"][1]), (89, prim_plan["inputs"][0]),
                (prim_plan["outputs"][0], sel_term_final),
                (self_term_final, 203)]
    i_sl = next(i for i, l in enumerate(lines)
                if INDENT_OF(l) == 4 and '<signalList elements="0" />' in l)
    sl_lines = ['    <signalList elements="%d">' % len(top_sigs)]
    for u1, u2 in top_sigs:
        sl_lines += make_signal_lines(uid_alloc(), [u1, u2])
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
    if len(zl2) != base_zl + 2 or len(nl2) != 3 or len(sl2) != len(top_sigs):
        log("失败：结构校验不符 zl=%d nl=%d sl=%d" % (len(zl2), len(nl2), len(sl2)))
        return None
    bdh_path.write_text(new_text, encoding="utf-8", newline="\n")
    log("BDHb: zPlaneList %d->%d, nodeList=3, 顶层信号=%d；结构 uid=%d，类型槽 %d 个"
        % (base_zl, len(zl2), len(top_sigs), case_uid_final, len(slots)))

    # ---------- 7) 重建 ----------
    rc, _ = run_pylabview(["-c", "-m", str(out_dir / "skl.xml"), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return None
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-200:]))
    log("生成成功: %s（True 分支常量=%s，False 分支常量=%s）"
        % (out_vi, consts[1], consts[0]))
    return out_vi


def verify(vi, consts):
    ok_all = True
    vectors = [(5, 3, consts[1]), (3, 5, consts[0]), (2, 2, consts[0])]
    for a, b, exp in vectors:
        r = run_read(vi, a, b)
        got = r["result"]
        ok = (r["run_ok"] and got is not None and not isinstance(got, str)
              and abs(float(got) - float(exp)) < 1e-6)
        ok_all = ok_all and ok
        print("  A=%s B=%s -> %s（A>B? %s 期望 %s）run_ok=%s -> %s"
              % (a, b, got, a > b, exp, r["run_ok"], "PASS" if ok else "FAIL"))
        if not ok:
            print(r["raw"][-900:])
    print("VERDICT=%s" % ("PASS" if ok_all else "FAIL"))
    return ok_all


def main():
    ap = argparse.ArgumentParser(description="T6b Case 结构生成器")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", default="t6b_case")
    p.add_argument("--consts", default="1,2")
    p.add_argument("--position", default="430,240")
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--no-verify", action="store_true")
    args = ap.parse_args()
    if args.cmd != "build":
        ap.print_help()
        return 2
    consts = tuple(float(x) for x in args.consts.split(","))
    pos = tuple(int(x) for x in args.position.split(","))
    vi = build(args.name, consts=consts, position=pos, normalize=not args.no_normalize)
    if vi is None:
        return 2
    print("VI=%s" % vi)
    if not args.no_verify:
        return 0 if verify(vi, consts) else 5
    return 0


if __name__ == "__main__":
    sys.exit(main())
