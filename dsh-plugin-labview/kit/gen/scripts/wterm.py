#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印某 term 所在整根导线（signal 并集）上的全部端点。
用法: python wterm.py <bdbh.xml> <term_uid...>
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


root = ET.fromstring(Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace'))
defs, owner = {}, {}
for el in root.iter():
    u = el.get('uid')
    if u and el.get('class'):
        defs.setdefault(u, el)
for el in root.iter():
    tl = el.find('termList')
    if tl is None:
        continue
    ou = el.get('uid')
    for t in tl:
        tu = t.get('uid')
        if tu and tu not in owner:
            owner[tu] = ou

p = {}


def find(x):
    p.setdefault(x, x)
    while p[x] != x:
        p[x] = p[p[x]]
        x = p[x]
    return x


def uni(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
        p[rb] = ra


for el in root.iter():
    cls = el.get('class')
    if cls not in ('signal', 'lpTun', 'rTun', 'seqTun', 'iTun', 'caseTun',
                   'frTun', 'chTun', 'tunnel'):
        continue
    tl = el.find('termList')
    if tl is None:
        continue
    ids = [t.get('uid') for t in tl if t.get('uid')]
    for t in ids[1:]:
        uni(ids[0], t)


def nm(u):
    o = owner.get(u)
    if o is None:
        return 't%s?' % u
    el = defs.get(o)
    if el is None:
        return 't%s(owner=%s)' % (u, o)
    s = '%s#%s' % (el.get('class'), o)
    for t in el.iter('text'):
        v = (t.text or '').strip()
        if v:
            s += '[%s]' % decode_lv(v.strip('"'))[:20]
            break
    return s + '.t' + u


for tu in sys.argv[2:]:
    r = find(tu)
    members = [k for k in p if find(k) == r]
    print('=== wire of %s (%d ends)' % (nm(tu), len(members)))
    for m in members:
        print('   ', nm(m))
