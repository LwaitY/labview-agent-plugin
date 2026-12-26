#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LIvi/VIVI 与 iUse 调用节点打印工具
用法:
  python liuse_dump.py vivi <main.xml>
  python liuse_dump.py node <BDHb.xml> <uid>
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtext import decode_lv  # noqa: E402

VIVI_RE = re.compile(r"<VIVI[^>]*>(.*?)</VIVI>", re.S)
TID_RE = re.compile(r'TypeDesc TypeID="(\d+)"')


def vivi(main_xml):
    t = Path(main_xml).read_text(encoding="utf-8", errors="replace")
    for m in VIVI_RE.finditer(t):
        blk = m.group(1)
        strs = [decode_lv(s) for s in re.findall(r"<String>([^<]*)</String>", blk)]
        td = TID_RE.search(blk)
        print("VIVI TypeID=%s" % (td.group(1) if td else "?"))
        for s in strs:
            print("    %s" % s)
    return 0


def node(bdh, uid):
    root = ET.parse(bdh).getroot()
    for el in root.iter():
        if el.get("class") == "iUse" and el.get("uid") == uid:
            print("iUse uid=%s bounds=%s" % (uid, el.findtext("bounds")))
            print("  connectorTM=%s" % el.findtext("connectorTM"))
            lab = el.find("label")
            if lab is not None:
                print("  label=%s" % decode_lv((lab.findtext('.//text') or '').strip('"')))
            for t in el.find("termList"):
                dco = t.find("dco")
                print("  term uid=%-8s objFlags=%-8s type=%s bounds=%s paramIdx=%s dcoFlags=%s" % (
                    t.get("uid"), t.findtext("objFlags"),
                    dco.findtext("typeDesc") if dco is not None else "?",
                    dco.findtext("termBounds") if dco is not None else "?",
                    dco.findtext("paramIdx") if dco is not None else "?",
                    dco.findtext("objFlags") if dco is not None else "?"))
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "vivi":
        raise SystemExit(vivi(sys.argv[2]))
    if sys.argv[1] == "node":
        raise SystemExit(node(sys.argv[2], sys.argv[3]))
    raise SystemExit(2)
