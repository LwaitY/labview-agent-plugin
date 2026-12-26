#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""列出某结构对象的 tunnelList 成员，并给出每个隧道两端 term 的所属对象。
用法: python tun.py <bdbh.xml> <uid>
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


def texts(el):
    out = []
    for t in el.iter('text'):
        v = (t.text or '').strip()
        if v:
            out.append(decode_lv(v.strip('"')))
    return out


path = sys.argv[1]
uids = sys.argv[2:]
root = ET.fromstring(Path(path).read_text(encoding='utf-8', errors='replace'))
defs = {}
owner = {}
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


def nm(u):
    el = defs.get(u)
    if el is None:
        return u
    s = '%s#%s' % (el.get('class'), u)
    t = texts(el)
    if t:
        s += '[%s]' % t[0][:24]
    return s


# signal 线
sig = {}
for el in root.iter():
    if el.get('class') != 'signal':
        continue
    tl = el.find('termList')
    if tl is None:
        continue
    ids = [t.get('uid') for t in tl if t.get('uid')]
    for i in ids:
        sig[i] = [o for o in ids if o != i]

for uid in uids:
    el = defs.get(uid)
    print('=== %s' % nm(uid))
    tl = el.find('tunnelList')
    if tl is None:
        print('  no tunnelList')
        continue
    for t in tl:
        tu = t.get('uid')
        tele = defs.get(tu)
        if tele is None:
            print('  tunnel %s (no def)' % tu)
            continue
        inner = []
        otl = tele.find('termList')
        if otl is not None:
            for x in otl:
                xu = x.get('uid')
                inner.append('%s(owner=%s)' % (xu, owner.get(xu)))
        print('  tunnel %s cls=%s terms=%s' % (tu, tele.get('class'), ', '.join(inner)))
        for xu in [x.get('uid') for x in (otl if otl is not None else [])]:
            peers = sig.get(xu, [])
            if peers:
                print('      %s 同线-> %s' % (xu, ', '.join('%s(owner=%s)' % (p, owner.get(p)) for p in peers)))
