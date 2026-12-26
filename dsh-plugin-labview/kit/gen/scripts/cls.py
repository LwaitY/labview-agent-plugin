#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""class 直方图 + 指定 class 的 uid 列表。用法: python cls.py <xml> [class...]"""
import re
import sys
import collections
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
t = Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace')
c = collections.Counter(re.findall(r'class="(\w+)"', t))
print(' | '.join('%s:%d' % (k, v) for k, v in c.most_common(50)))
for cls in sys.argv[2:]:
    us = re.findall(r'class="%s" uid="(\d+)"' % cls, t)
    print('%s -> %s' % (cls, ', '.join(us)))
