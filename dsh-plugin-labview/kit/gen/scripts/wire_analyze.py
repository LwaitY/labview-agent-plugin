#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wireTable 数据集分析：打印 case / 几何 / 原始字节 / 解码假设"""
import json
import re
import sys
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent
WIRE = GEN / "scan" / "wire"


def parse_bounds(s):
    if not s:
        return None
    m = re.match(r"\(([-\d\s,]+)\)", s)
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split(","))


def main():
    data = json.loads((WIRE / "oracle_dataset.json").read_text(encoding="utf-8"))
    print("%-12s %-7s %6s %6s  %-34s %s" % ("case", "kind", "px", "py", "table", "endpoints"))
    for e in data:
        eps = []
        if e.get("sigs"):
            for ep in e["sigs"][0]["endpoints"]:
                cb = parse_bounds(ep.get("bounds"))
                tb = parse_bounds(ep.get("term_bounds"))
                eps.append("%s:%s%s" % (ep.get("container") or ep.get("kind"),
                                        cb, ("+" + str(tb) if tb else "")))
        print("%-12s %-7s %6s %6s  %-34s %s" % (
            e["case"], e["kind"], e["px"], e["py"], e.get("table", "?"),
            " | ".join(eps)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
