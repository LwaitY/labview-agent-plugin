#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把文件的 CRLF 行尾规范化为 LF（保持 utf-8 无 BOM）

用法: python normalize_lf.py <文件1> [文件2 ...]
"""
import sys
from pathlib import Path


def main():
    for arg in sys.argv[1:]:
        p = Path(arg)
        if not p.exists():
            print("不存在: %s" % p)
            continue
        raw = p.read_bytes()
        had_crlf = b"\r\n" in raw
        t = raw.decode("utf-8").replace("\r\n", "\n")
        p.write_text(t, encoding="utf-8", newline="\n")
        print("%s: CRLF=%s -> LF，%d bytes" % (p.name, had_crlf, p.stat().st_size))


if __name__ == "__main__":
    main()
