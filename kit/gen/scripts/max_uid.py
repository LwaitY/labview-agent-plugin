#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描 XML 中的 uid 使用情况（验证 MUID 语义）

用法: python max_uid.py <xml1> [xml2 ...]
"""
import re
import sys
from pathlib import Path

UID_RE = re.compile(r'uid="(\d+)"')


def scan(paths):
    for p in paths:
        t = Path(p).read_text(encoding="utf-8", errors="replace")
        uids = [int(x) for x in UID_RE.findall(t)]
        if uids:
            print("%s: max uid = %d, 唯一 uid 数 = %d" % (Path(p).name, max(uids), len(set(uids))))
        else:
            print("%s: 无 uid 属性" % Path(p).name)


if __name__ == "__main__":
    scan(sys.argv[1:])
