#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""列出所有 selLabel（CASE 分支名 / 事件名）及其祖先链。
用法: python sellabels.py <xml> [过滤关键字]
"""
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding='utf-8')
from fixtext import decode_lv


def main():
    path = sys.argv[1]
    kw = sys.argv[2] if len(sys.argv) > 2 else ''
    root = ET.parse(path).getroot()
    parent = {}
    for p in root.iter():
        for c in p:
            parent[c] = p
    for el in root.iter():
        if el.get('class') != 'selLabel':
            continue
        txt = ''.join(decode_lv((t.text or '')) for t in el.iter('text')).strip()
        if kw and kw not in txt:
            continue
        chain = []
        cur = el
        while cur in parent:
            cur = parent[cur]
            c = cur.get('class') or cur.tag
            if c in ('diag', 'select', 'eventStruct', 'whileLoop', 'forLoop',
                     'flatSequence', 'sequenceFrame', 'caseStruct'):
                chain.append('%s#%s' % (c, cur.get('uid')))
        print('%-28s #%-7s %s' % (txt, el.get('uid'), ' < '.join(chain)))


main()
