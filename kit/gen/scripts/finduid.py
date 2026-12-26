#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印若干 uid 在原文里每次出现的前后文。用法: python finduid.py <xml> <uid> [uid...]"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
t = Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace')
for u in sys.argv[2:]:
    needle = 'uid="%s"' % u
    i = 0
    while True:
        i = t.find(needle, i)
        if i < 0:
            break
        print('== %s @%d' % (u, i))
        print(t[max(0, i - 120):i + 220].replace('\n', ' '))
        i += 1
