#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验 1：克隆加法节点（add_clone_BDHb.xml 中的 prim uid=70）

背景结构（forLoop 的 diagram uid=53）：
  zPlaneList elements=2 : [prim(70) 完整定义, uid=62 引用]
  nodeList  elements=2 : [sRN(57) 完整定义, uid=70 引用]
  signalList elements=3 : 三条连线（保持不动）

克隆操作：
  1) 复制 prim(uid=70) 文本块（含 3 term + 3 dco，共 7 对象）
  2) 新 uid 从 MUID+1 起分配、bounds 偏移
  3) zPlaneList 内插入克隆定义；nodeList 内插入对新 prim 的引用
  4) 两个 elements 计数各 +1；主 XML 的 MUID 更新

用法:
  python clip_add_prim.py --analyze    # 只分析打印，不改文件
  python clip_add_prim.py --apply      # 执行克隆编辑（自动备份 .bak）
"""
import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent
BDH = GEN / "extract" / "add_clone" / "add_clone_BDHb.xml"
MAIN = GEN / "extract" / "add_clone" / "add_clone.xml"
SRC_UID = 70
OFFSET = (70, 70)  # x, y 平移量

SE_ARRAY_OPEN = re.compile(r"<SL__arrayElement\b")
SE_SELFCLOSE = re.compile(r"<SL__arrayElement\b[^>]*/>")
SE_CLOSE = re.compile(r"</SL__arrayElement>")
UID_ATTR = re.compile(r'uid="(\d+)"')
INDENT_OF = lambda ln: len(ln) - len(ln.lstrip(" "))


def find_block(lines, uid):
    """按缩进配对法找 class=.. uid=<uid> 元素的文本块 [start, end]"""
    pat = re.compile(r'class="[^"]+" uid="%d"' % uid)
    start = None
    for i, ln in enumerate(lines):
        if pat.search(ln):
            start = i
            break
    if start is None:
        return None
    depth = 0
    for j in range(start, len(lines)):
        opens = len(SE_ARRAY_OPEN.findall(lines[j])) - len(SE_SELFCLOSE.findall(lines[j]))
        closes = len(SE_CLOSE.findall(lines[j]))
        depth += opens - closes
        if depth == 0:
            return start, j
    return None


def find_container_line(lines, from_line, ind, name):
    """从 from_line 向上找缩进=ind 且含 name 的容器行"""
    for i in range(from_line - 1, -1, -1):
        if INDENT_OF(lines[i]) == ind and name in lines[i]:
            return i
    return None


def ordered_uids(text):
    seen = []
    for m in UID_ATTR.finditer(text):
        v = int(m.group(1))
        if v not in seen:
            seen.append(v)
    return seen


def remap_uids(text, mapping):
    unresolved = []

    def repl(m):
        old = int(m.group(1))
        if old in mapping:
            return 'uid="%d"' % mapping[old]
        unresolved.append(old)
        return m.group(0)

    return UID_ATTR.sub(repl, text), unresolved


def locate_all():
    text = BDH.read_text(encoding="utf-8")
    lines = text.split("\n")
    loc = find_block(lines, SRC_UID)
    if not loc:
        return None
    start, end = loc
    ind = INDENT_OF(lines[start])
    block = "\n".join(lines[start:end + 1])

    # 父 zPlaneList（缩进 -2）
    pz_line = find_container_line(lines, start, ind - 2, "zPlaneList")
    # nodeList 中的引用行：块结束之后第一个 <SL__arrayElement uid="70" />
    ref_pat = re.compile(r'^\s*<SL__arrayElement uid="%d" />\s*$' % SRC_UID)
    ref_line = None
    for i in range(end + 1, len(lines)):
        if ref_pat.match(lines[i]):
            ref_line = i
            break
    nl_line = find_container_line(lines, ref_line, INDENT_OF(lines[ref_line]) - 2, "nodeList") if ref_line is not None else None

    main_text = MAIN.read_text(encoding="utf-8")
    muid_m = re.search(r"(<MUID>\s*<!--[^>]*-->\s*<Section Index=\"0\" Value=\")(\d+)(\")", main_text)

    return {
        "text": text, "lines": lines, "start": start, "end": end, "ind": ind, "block": block,
        "pz_line": pz_line, "ref_line": ref_line, "nl_line": nl_line,
        "main_text": main_text, "muid_m": muid_m,
    }


def analyze():
    info = locate_all()
    if not info:
        print("失败：找不到 prim uid=%d" % SRC_UID)
        return 2
    lines = info["lines"]
    print("prim 块: 第 %d~%d 行（%d 行），缩进 %d" % (
        info["start"] + 1, info["end"] + 1, info["end"] - info["start"] + 1, info["ind"]))
    print("块内 uid: %s" % ordered_uids(info["block"]))
    bm = re.search(r"<bounds>\(([^)]*)\)</bounds>", info["block"])
    print("块内 bounds: %s" % (bm.group(1) if bm else "未找到"))

    pz = info["pz_line"]
    print("父 zPlaneList 行: %s  -> %s" % (pz + 1 if pz is not None else "?",
                                          lines[pz].strip() if pz is not None else ""))
    rf = info["ref_line"]
    print("nodeList 引用行: %s  -> %s" % (rf + 1 if rf is not None else "?",
                                          lines[rf].strip() if rf is not None else ""))
    nl = info["nl_line"]
    print("nodeList 容器行: %s  -> %s" % (nl + 1 if nl is not None else "?",
                                          lines[nl].strip() if nl is not None else ""))
    print("主 XML MUID: %s" % (info["muid_m"].group(2) if info["muid_m"] else "未找到"))

    # ET 校验（确认两个容器存在对应结构）
    root = ET.parse(BDH).getroot()
    parents = {c: p for p in root.iter() for c in p}
    prim = None
    for e in root.iter():
        if e.get("class") == "prim" and e.get("uid") == str(SRC_UID):
            prim = e
    ok_pz = prim is not None and parents.get(prim) is not None and parents[prim].tag == "zPlaneList"
    print("ET: prim 的父是 zPlaneList: %s" % ok_pz)
    refs = [e for e in root.iter() if e.get("uid") == str(SRC_UID) and "class" not in e.attrib]
    print("ET: uid=%d 引用型元素数: %d" % (SRC_UID, len(refs)))
    return 0


def apply_clone():
    info = locate_all()
    if not info:
        print("失败：找不到 prim uid=%d" % SRC_UID)
        return 2
    if info["pz_line"] is None or info["ref_line"] is None or info["nl_line"] is None or info["muid_m"] is None:
        print("失败：关键位置缺失 pz=%s ref=%s nl=%s muid=%s" % (
            info["pz_line"], info["ref_line"], info["nl_line"], bool(info["muid_m"])))
        return 2

    for p in (BDH, MAIN):
        bak = p.with_suffix(p.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(p, bak)
            print("已备份: %s" % bak.name)

    lines = info["lines"]
    start, end = info["start"], info["end"]
    block = info["block"]
    uids = ordered_uids(block)
    muid = int(info["muid_m"].group(2))
    mapping = {u: muid + 1 + i for i, u in enumerate(uids)}
    new_max = muid + len(uids)
    print("uid 映射: %s" % ", ".join("%d->%d" % (k, v) for k, v in mapping.items()))

    new_block, unresolved = remap_uids(block, mapping)
    if unresolved:
        print("失败：块内存在未映射的外部引用 uid: %s" % sorted(set(unresolved)))
        return 2

    bm = re.search(r"<bounds>\(([^)]*)\)</bounds>", new_block)
    vals = [int(x.strip()) for x in bm.group(1).split(",")]
    new_bounds = "%d, %d, %d, %d" % (vals[0] + OFFSET[0], vals[1] + OFFSET[1],
                                     vals[2] + OFFSET[0], vals[3] + OFFSET[1])
    new_block = new_block[:bm.start(1)] + new_bounds + new_block[bm.end(1):]
    print("bounds: (%s) -> (%s)" % (bm.group(1), new_bounds))

    new_prim_uid = mapping[SRC_UID]

    # 1) 两个 elements 计数 +1（先行内替换，不影响行号）
    for line_no, name in ((info["pz_line"], "zPlaneList"), (info["nl_line"], "nodeList")):
        pm = re.search(r'elements="(\d+)"', lines[line_no])
        if not pm:
            print("失败：%s 行无 elements: %s" % (name, lines[line_no].strip()))
            return 3
        old = int(pm.group(1))
        lines[line_no] = lines[line_no][:pm.start(1)] + str(old + 1) + lines[line_no][pm.end(1):]
        print("%s elements: %d -> %d（第 %d 行）" % (name, old, old + 1, line_no + 1))

    # 2) 插入：从后往前（先 nodeList 引用，再 prim 块）
    ref_ind = INDENT_OF(lines[info["ref_line"]])
    ref_new_line = " " * ref_ind + '<SL__arrayElement uid="%d" />' % new_prim_uid
    lines.insert(info["ref_line"] + 1, ref_new_line)
    print("已在 nodeList 插入引用: %s" % ref_new_line.strip())

    ins_lines = new_block.split("\n")
    lines[end + 1:end + 1] = ins_lines
    print("已在 zPlaneList 插入克隆块（%d 行）" % len(ins_lines))

    new_text = "\n".join(lines)

    # 3) ET 全面校验
    try:
        root2 = ET.fromstring(new_text)
    except ET.ParseError as e:
        print("失败：编辑后 XML 解析错误: %s" % e)
        return 4
    parents2 = {c: p for p in root2.iter() for c in p}
    prim_new = prim_old = None
    for e in root2.iter():
        if e.get("class") == "prim":
            if e.get("uid") == str(SRC_UID):
                prim_old = e
            elif e.get("uid") == str(new_prim_uid):
                prim_new = e
    if prim_old is None or prim_new is None:
        print("失败：新/旧 prim 在树中缺失 old=%s new=%s" % (prim_old is not None, prim_new is not None))
        return 4
    pz2 = parents2[prim_new]
    nl2 = parents2[[e for e in root2.iter()
                    if e.get("uid") == str(new_prim_uid) and "class" not in e.attrib][0]] \
        if any(e.get("uid") == str(new_prim_uid) and "class" not in e.attrib for e in root2.iter()) else None
    print("校验: 克隆 prim 的父=%s elements=%s 实际子数=%d" % (
        pz2.tag, pz2.get("elements"), len(pz2)))
    # nodeList 引用
    refs_new = [e for e in root2.iter() if e.get("uid") == str(new_prim_uid) and "class" not in e.attrib]
    if not refs_new:
        print("失败：nodeList 中未找到新 prim 引用")
        return 4
    nl_parent = parents2[refs_new[0]]
    print("校验: 新 prim 引用在 %s 中（elements=%s，实际=%d）" % (
        nl_parent.tag, nl_parent.get("elements"), len(nl_parent)))

    BDH.write_text(new_text, encoding="utf-8", newline="\n")
    main_new = info["main_text"][:info["muid_m"].start(2)] + str(new_max) + info["main_text"][info["muid_m"].end(2):]
    MAIN.write_text(main_new, encoding="utf-8", newline="\n")
    print("MUID: %d -> %d" % (muid, new_max))
    print("APPLY_OK")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.apply:
        return apply_clone()
    return analyze()


if __name__ == "__main__":
    sys.exit(main())
