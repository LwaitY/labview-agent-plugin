#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印某 uid 元素在原文中的整块（深度配对），并解出所有 <text> 文本。
用法: python blk.py <xml> <uid> [maxchars]
"""
import sys
import re
import xml.etree.ElementTree as ET
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')


def decode_lv(s):
    try:
        return s.encode('mac_roman', errors='replace').decode('gbk', errors='replace')
    except Exception:
        return s


path, uid = sys.argv[1], sys.argv[2]
maxc = int(sys.argv[3]) if len(sys.argv) > 3 else 4000
raw = Path(path).read_text(encoding='utf-8', errors='replace')
root = ET.fromstring(raw)

target = None
for el in root.iter():
    if el.get('uid') == uid and el.get('class'):
        target = el
        break
if target is None:
    print('uid not found with class')
    sys.exit(1)

print('class =', target.get('class'))
for k, v in target.attrib.items():
    if k != 'uid':
        print('  @%s = %s' % (k, v))
for ch in target:
    print('  <%s> n=%d' % (ch.tag, len(ch)))
print('--- texts ---')
for t in target.iter('text'):
    v = (t.text or '').strip()
    if v:
        print('   %r' % decode_lv(v))
print('--- linkInfo/others ---')
for tagname in ('linkInfo', 'viPath', 'path', 'qualifiedName', 'lvlib'):
    for e in target.iter(tagname):
        s = decode_lv((e.text or '').strip())
        if s:
            print('   <%s> %s' % (tagname, s[:300]))
