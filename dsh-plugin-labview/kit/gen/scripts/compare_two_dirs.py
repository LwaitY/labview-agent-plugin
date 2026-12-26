#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对比两个提取目录（前缀剥离配对，输出差异详情）

用法: python compare_two_dirs.py <dir1> <prefix1> <dir2> <prefix2> [--full]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import compare_dirs  # noqa: E402


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    full = "--full" in sys.argv
    d1, p1, d2, p2 = args[0], args[1], args[2], args[3]
    rows = compare_dirs(Path(d1), p1, Path(d2), p2)
    ident = sum(1 for r in rows if r["status"] == "identical")
    diffn = sum(1 for r in rows if r["status"] == "different")
    miss = sum(1 for r in rows if r["status"] == "missing")
    print("相同 %d / 不同 %d / 缺失 %d" % (ident, diffn, miss))
    for r in rows:
        print("")
        print("=== %s [%s]" % (r["key"], r["status"]))
        if r["status"] == "identical":
            print("  %d bytes" % r["size"])
        elif r["status"] == "missing":
            print("  仅存在于 %s" % r["only_in"])
        else:
            if "changed_lines" in r:
                print("  大小 %d -> %d，%d 行差异" % (r["size1"], r["size2"], r["changed_lines"]))
                sample = r["sample"] if full else r["sample"][:80]
                for s in sample:
                    print("  %s" % s)
            else:
                print("  二进制不同 %d -> %d bytes" % (r["size1"], r["size2"]))


if __name__ == "__main__":
    main()
