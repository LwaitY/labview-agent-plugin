#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验 2-D1：把克隆节点剩余悬空输入接上（补全接线）

在 add_wire2 工作副本上：
  克隆 signal 272 [188→82] -> uid 329，端点 [188→326]（克隆节点输入2）
  signalList elements 4→5；MUID 328→329

用法:
  python clip_wire2.py --analyze
  python clip_wire2.py --apply
"""
import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block, find_container_line, INDENT_OF  # noqa: E402

GEN = Path(__file__).resolve().parent.parent
BDH = GEN / "extract" / "add_wire2" / "add_clone_BDHb.xml"
MAIN = GEN / "extract" / "add_wire2" / "add_clone.xml"

SIG_SRC = 272
NEW_UID = 329
KEEP_TERM = 188   # 保持
NEW_TERM = 326    # 82 -> 326


def locate():
    text = BDH.read_text(encoding="utf-8")
    lines = text.split("\n")
    loc = find_block(lines, SIG_SRC)
    if not loc:
        return None
    s, e = loc
    ind = INDENT_OF(lines[s])
    sl = find_container_line(lines, s, ind - 2, "signalList")
    main_text = MAIN.read_text(encoding="utf-8")
    muid_m = re.search(r"(<MUID>\s*<!--[^>]*-->\s*<Section Index=\"0\" Value=\")(\d+)(\")", main_text)
    return {"lines": lines, "s": s, "e": e, "sl": sl, "main_text": main_text, "muid_m": muid_m}


def analyze():
    info = locate()
    if not info:
        print("失败：找不到 signal %d" % SIG_SRC)
        return 2
    print("signal %d 块: 第 %d~%d 行" % (SIG_SRC, info["s"] + 1, info["e"] + 1))
    print("signalList 行: %s" % (info["sl"] + 1 if info["sl"] is not None else "?"))
    print("MUID: %s" % (info["muid_m"].group(2) if info["muid_m"] else "?"))
    for i in range(info["s"], info["e"] + 1):
        print("  %s" % info["lines"][i])
    return 0


def apply():
    info = locate()
    if not info or info["sl"] is None or info["muid_m"] is None:
        print("失败：定位不完整")
        return 2
    for p in (BDH, MAIN):
        bak = p.with_suffix(p.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(p, bak)
            print("已备份: %s" % bak.name)

    lines = info["lines"]
    s, e = info["s"], info["e"]
    muid = int(info["muid_m"].group(2))
    if NEW_UID <= muid:
        print("失败：NEW_UID(%d) <= MUID(%d)" % (NEW_UID, muid))
        return 2

    block = "\n".join(lines[s:e + 1])
    if block.count('uid="%d"' % SIG_SRC) != 1 or block.count('uid="82"') != 1:
        print("失败：块内 uid 出现次数不符 src=%d,82" % SIG_SRC)
        return 3
    new_block = block.replace('uid="%d"' % SIG_SRC, 'uid="%d"' % NEW_UID)
    new_block = new_block.replace('uid="82"', 'uid="%d"' % NEW_TERM)
    print("克隆 signal %d -> %d，端点 [%d, 82] -> [%d, %d]" % (SIG_SRC, NEW_UID, KEEP_TERM, KEEP_TERM, NEW_TERM))

    pm = re.search(r'elements="(\d+)"', lines[info["sl"]])
    old_cnt = int(pm.group(1))
    lines[info["sl"]] = lines[info["sl"]][:pm.start(1)] + str(old_cnt + 1) + lines[info["sl"]][pm.end(1):]
    print("signalList elements: %d -> %d" % (old_cnt, old_cnt + 1))

    ins = new_block.split("\n")
    lines[e + 1:e + 1] = ins
    print("插入新 signal 块 %d 行" % len(ins))

    new_text = "\n".join(lines)
    try:
        root = ET.fromstring(new_text)
    except ET.ParseError as ex:
        print("失败：XML 解析错误: %s" % ex)
        return 4
    def termlist_of(sig_uid):
        for el in root.iter():
            if el.get("class") == "signal" and el.get("uid") == str(sig_uid):
                return [c.get("uid") for c in el.find("termList")]
        return None
    tl = termlist_of(NEW_UID)
    print("校验: signal %d 端点=%s" % (NEW_UID, tl))
    if tl != [str(KEEP_TERM), str(NEW_TERM)]:
        print("失败：端点不符")
        return 4

    BDH.write_text(new_text, encoding="utf-8", newline="\n")
    main_new = info["main_text"][:info["muid_m"].start(2)] + str(NEW_UID) + info["main_text"][info["muid_m"].end(2):]
    MAIN.write_text(main_new, encoding="utf-8", newline="\n")
    print("MUID: %d -> %d" % (muid, NEW_UID))
    print("APPLY_OK")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.apply:
        return apply()
    return analyze()


if __name__ == "__main__":
    sys.exit(main())
