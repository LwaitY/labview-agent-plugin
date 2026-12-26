#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印若干 term uid 所在的 signal（对端）。用法: python tpeers.py <bdbh.xml> <tuid> [tuid...]"""
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtext import decode_lv  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
root = ET.parse(sys.argv[1]).getroot()
wanted = set(sys.argv[2:])

parent = {}
for p in root.iter():
    for c in p:
        parent[c] = p

defs = {}
for el in root.iter():
    u, c = el.get('uid'), el.get('class')
    if u and c and c not in ('term', 'signal'):
        defs.setdefault(u, el)

def owner_of_term(tuid):
    for el in root.iter():
        if el.get('uid') == tuid and el.get('class') == 'term':
            p = parent.get(parent.get(el)) or parent.get(el)
            return p
    return None

def label(el):
    if el is None:
        return ''
    out = []
    for t in el.iter('text'):
        s = decode_lv((t.text or '').strip())
        s = s.strip('"')
        if s:
            out.append(s)
    return '|'.join(out[:2])

for sig in root.iter():
    if sig.get('class') != 'signal':
        continue
    tl = sig.find('termList')
    if tl is None:
        continue
    ids = [t.get('uid') for t in tl if t.get('uid')]
    if not wanted & set(ids):
        continue
    print('signal', sig.get('uid'))
    for t in ids:
        o = owner_of_term(t)
        ou = o.get('uid') if o is not None else '?'
        oc = o.get('class') if o is not None else '?'
        print('   term %-7s owner %-14s #%-7s %s' % (t, oc, ou, label(o)))
