#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""连线标签反查：给定 BDHb 与原语 uid，沿信号追踪对端对象及其标签文本

用法:
  python trace_label.py <BDHb.xml> <prim uid>
  python trace_label.py <BDHb.xml> --term <term uid> ...
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtext import decode_lv  # noqa: E402


def label_of(el, parents):
    """向上找最近含 label 子元素的祖先，返回解码后的文本"""
    cur = el
    while cur is not None:
        lab = cur.find("label")
        if lab is not None:
            txt = lab.findtext("text")
            if txt:
                return decode_lv(txt.strip('"'))
        cur = parents.get(cur)
    return ""


def obj_class(el, parents):
    cur = el
    while cur is not None:
        if cur.get("class"):
            return cur.get("class")
        cur = parents.get(cur)
    return "?"


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    bdh = Path(sys.argv[1])
    prim_uid = sys.argv[2]
    root = ET.parse(bdh).getroot()
    parents = {c: p for p in root.iter() for c in p}
    uid_el = {}
    for e in root.iter():
        u = e.get("uid")
        if u is not None and (e.get("class") or "termList" not in e.tag):
            uid_el.setdefault(u, e)

    signals = []
    for e in root.iter():
        if e.get("class") == "signal":
            tl = e.find("termList")
            if tl is not None:
                signals.append((e.get("uid"), [c.get("uid") for c in tl]))

    if prim_uid.startswith("--"):
        term_uids = sys.argv[3:]
        prim_desc = "(指定端子)"
    else:
        prim = None
        for e in root.iter():
            if e.get("class") == "prim" and e.get("uid") == prim_uid:
                prim = e
        if prim is None:
            print("找不到 prim uid=%s" % prim_uid)
            return 2
        rid = prim.findtext("primResID")
        pidx = prim.findtext("primIndex")
        term_uids = [c.get("uid") for c in prim.find("termList")]
        prim_desc = "prim %s resID=%s primIndex=%s" % (prim_uid, rid, pidx)
        print("%s bounds=%s" % (prim_desc, prim.findtext("bounds")))

    for tu in term_uids:
        el = uid_el.get(tu)
        elc = obj_class(el, parents) if el is not None else "?"
        found = []
        for suid, terms in signals:
            if tu in terms:
                others = [t for t in terms if t != tu]
                found.append((suid, others))
        print("term %s (%s):" % (tu, elc))
        for suid, others in found:
            for ou in others:
                oel = uid_el.get(ou)
                oc = obj_class(oel, parents) if oel is not None else "?"
                lab = label_of(oel, parents) if oel is not None else ""
                print("   signal %-6s -> term %-6s [%s] label=%s" % (suid, ou, oc, lab))
        if not found:
            print("   (无连线)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
