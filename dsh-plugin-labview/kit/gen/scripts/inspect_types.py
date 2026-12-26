#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""类型表检查：heap TypeID -> Consolidated -> FlatTypeID -> 定义（可过滤）

用法:
  python inspect_types.py <main.xml> --tid 50,51,60,64
  python inspect_types.py <main.xml> --range 50-66
  python inspect_types.py <main.xml> --all --limit 200
  python inspect_types.py <main.xml> --flat 55          # 直接看 FlatTypeID 定义
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_nodes import MainTypes  # noqa: E402


def show_def(mt, flat, indent="    "):
    if flat is None or flat < 0 or flat >= len(mt.defs):
        print("%s(FlatTypeID %s 无定义)" % (indent, flat))
        return
    raw = mt.defs[flat].strip()
    for ln in raw.split("\n"):
        print(indent + ln)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("main_xml")
    ap.add_argument("--tid", default="")
    ap.add_argument("--range", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--flat", type=int, default=None)
    args = ap.parse_args()

    mt = MainTypes(args.main_xml)
    print("IndexShift=%d  Heap 槽=%d  VCTP 定义=%d" % (
        mt.ishift, len(mt.heap), len(mt.defs)))
    if args.flat is not None:
        print("FlatTypeID %d:" % args.flat)
        show_def(mt, args.flat)
        return 0

    tids = []
    if args.tid:
        tids = [int(x) for x in args.tid.split(",")]
    if args.range:
        a, b = args.range.split("-")
        tids += list(range(int(a), int(b) + 1))
    if args.all:
        tids = sorted(mt.heap.keys())
    for t in tids:
        info = mt.resolve(t)
        print("Heap %d -> Cons %s -> Flat %s | %s | type=%s label=%s" % (
            t, info["consolidated"], info["flat"], info["name"],
            info["type"], info["label"]))
        show_def(mt, info["flat"])
        print("")
    return 0


if __name__ == "__main__":
    sys.exit(main())
