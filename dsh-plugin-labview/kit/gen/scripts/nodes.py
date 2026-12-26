#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""列出 BDHb 里所有 iUse/extFunc/结构/核心节点的 class 统计与标签，判断有没有
计时、读位置、写文件、数组构建等节点。
用法: python nodes.py <bdbh.xml>
"""
import sys
import re
from collections import Counter
import xml.etree.ElementTree as ET
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')


def decode_lv(s):
    try:
        return s.encode('mac_roman', errors='replace').decode('gbk', errors='replace')
    except Exception:
        return s


root = ET.fromstring(Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace'))
cls = Counter()
labels = []
for el in root.iter():
    c = el.get('class')
    if not c:
        continue
    cls[c] += 1
    if c in ('iUse', 'extFunc', 'prim', 'invoke', 'property', 'propNode', 'ringText'):
        txt = ''
        for t in el.iter('text'):
            v = (t.text or '').strip().strip('"')
            if v:
                txt = decode_lv(v)
                break
        if c == 'prim':
            rid = el.findtext('primResID')
            pidx = el.findtext('primIndex')
            txt = '%s/%s' % (rid, pidx)
        labels.append((c, txt))

print('=== class 统计（前 40） ===')
for c, n in cls.most_common(40):
    print('  %-22s %d' % (c, n))

print('\n=== iUse / prim / 调用类标签 ===')
seen = Counter(labels)
for (c, t), n in sorted(seen.items()):
    print('  %-8s %-4s %s' % (c, 'x%d' % n, t))
