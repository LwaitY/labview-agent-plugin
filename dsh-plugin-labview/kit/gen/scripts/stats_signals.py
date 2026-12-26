#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统计 BDHb 中所有 signal 的端点与路径，检测"扇出"（端子被多条线使用）

用法: python stats_signals.py <BDHb.xml> [other.xml ...]
"""
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def main():
    for arg in sys.argv[1:]:
        p = Path(arg)
        root = ET.parse(p).getroot()
        sigs = []
        for e in root.iter():
            if e.get("class") == "signal":
                uid = e.get("uid")
                tl = e.find("termList")
                terms = [c.get("uid") for c in tl] if tl is not None else []
                wt = e.findtext("compressedWireTable", default="")
                sigs.append((uid, terms, wt))
        print("=== %s : %d 条 signal ===" % (p.name, len(sigs)))
        term_use = defaultdict(list)
        for uid, terms, wt in sigs:
            for t in terms:
                term_use[t].append(uid)
        fanout = {t: us for t, us in term_use.items() if len(us) > 1}
        if fanout:
            print("  扇出端子（被多条线使用）:")
            for t, us in sorted(fanout.items(), key=lambda x: -len(x[1])):
                print("    端子 %s <- 线 %s" % (t, us))
        else:
            print("  无扇出（所有端子最多1条线）")
        print("  明细:")
        for uid, terms, wt in sigs:
            print("    signal %-5s [%s, %s]  path=%s" % (uid or "?", terms[0] if terms else "?", terms[1] if len(terms) > 1 else "?", wt))
        print("")


if __name__ == "__main__":
    main()
