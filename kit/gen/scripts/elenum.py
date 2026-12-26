#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印某 uid 元素的直接子标签与文本，用于摸清某类对象的字段。"""
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.stdout.reconfigure(encoding='utf-8')
xml, uid = sys.argv[1], sys.argv[2]
root = ET.parse(xml).getroot()
hit = None
for el in root.iter():
    if el.get('uid') == uid and el.get('class'):
        hit = el
        break
if hit is None:
    print('no def for', uid)
    raise SystemExit
print('class =', hit.get('class'))
for ch in hit:
    if not isinstance(ch.tag, str):
        continue
    n = len(ch)
    txt = (ch.text or '').strip()[:120]
    sub = ''
    if n:
        sub = ' -> ' + ','.join((c.tag + (':' + (c.get('class') or '') if c.get('class') else '')) for c in list(ch)[:12])
    print('  <%s> n=%d %s%s' % (ch.tag, n, txt, sub))
