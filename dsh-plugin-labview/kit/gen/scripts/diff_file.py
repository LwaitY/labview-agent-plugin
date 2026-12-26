#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""输出两个文本文件的完整 unified diff

用法: python diff_file.py <file1> <file2> [上下文行数]
"""
import difflib
import sys

def main():
    f1, f2 = sys.argv[1], sys.argv[2]
    ctx = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    a = open(f1, encoding="utf-8", errors="replace").read().splitlines()
    b = open(f2, encoding="utf-8", errors="replace").read().splitlines()
    print("\n".join(difflib.unified_diff(a, b, lineterm="", n=ctx)))

if __name__ == "__main__":
    main()
