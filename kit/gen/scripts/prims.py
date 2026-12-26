#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统计某 VI 里所有 prim 的 (primResID, primIndex) 与端子数，并尝试用 primmap 命名。
用法: python prims.py <bdbh.xml> [primmap.txt]
"""
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtext import decode_lv  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
xml = sys.argv[1]
pm = sys.argv[2] if len(sys.argv) > 2 else r'D:\labviewAI\gen\tmp\primmap.txt'
names = {}
for line in Path(pm).read_text(encoding='utf-8', errors='replace').splitlines():
    if '->' in line:
        k, v = line.split('->', 1)
        names[k.strip()] = v.strip()

root = ET.parse(xml).getroot()
stat = {}
for el in root.iter():
    if el.get('class') != 'prim':
        continue
    rid = (el.findtext('primResID') or '').strip()
    idx = (el.findtext('primIndex') or '').strip()
    tl = el.find('termList')
    n = len(tl) if tl is not None else 0
    key = (rid, idx)
    stat.setdefault(key, [])
    stat[key].append((el.get('uid'), n))

print('%-10s %-6s %-2s %-5s %s' % ('primResID', 'Index', 'N', 'count', 'name'))
for (rid, idx), lst in sorted(stat.items(), key=lambda kv: (int(kv[0][0] or 0), int(kv[0][1] or 0))):
    n = lst[0][1]
    nm = names.get('%s/%s' % (rid, idx), '')
    print('%-10s %-6s %-2s %-5s %s' % (rid, idx, n, len(lst), nm))
