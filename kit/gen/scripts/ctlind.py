#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""判断前面板控件/指示器：在 FPHb.xml 中查 uid 出现在 <control> 还是 <indicator> 下。
用法: python ctlind.py <fphb.xml> [uid...]
"""
import sys
import re
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
t = Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace')
want = sys.argv[2:]
for u in want:
    hits = []
    for m in re.finditer(r'uid="%s"' % u, t):
        i = m.start()
        seg = t[max(0, i - 6000):i]
        c = seg.rfind('<control ')
        n = seg.rfind('<indicator ')
        d = seg.rfind('<decor ')
        best = max(c, n, d)
        kind = 'control' if best == c else ('indicator' if best == n else ('decor' if best == d else '?'))
        hits.append('%s@%d' % (kind, i))
    print('uid %-6s %s' % (u, ', '.join(hits) if hits else 'not found'))
