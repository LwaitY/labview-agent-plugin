#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 BDHb XML 里搜解码后的中文文本，打印其最近带 class 的祖先对象。
用法: python findtext.py <bdbh.xml> <关键字>
"""
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtext import decode_lv  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
xml, kw = sys.argv[1], sys.argv[2]
root = ET.parse(xml).getroot()
parent = {}
for p in root.iter():
    for c in p:
        parent[c] = p


def resolve(el):
    """向上找到最近的、带 class 的图对象"""
    cur = el
    while cur is not None:
        if cur.get('class') and cur.get('uid'):
            return cur
        cur = parent.get(cur)
    return None


seen = set()
for t in root.iter('text'):
    s = decode_lv((t.text or '').strip())
    if kw not in s:
        continue
    o = resolve(parent.get(t))
    key = (o.get('uid') if o is not None else None)
    if key in seen:
        continue
    seen.add(key)
    oid = o.get('uid') if o is not None else '?'
    ocl = o.get('class') if o is not None else '?'
    print('%-14s #%-7s text=%r' % (ocl, oid, s))
    # 打印该对象前 3 层结构
    cur = o
    chain = []
    while cur is not None:
        if cur.get('class') and cur.get('uid'):
            chain.append('%s#%s' % (cur.get('class'), cur.get('uid')))
        cur = parent.get(cur)
        if len(chain) > 6:
            break
    print('    chain:', ' < '.join(chain))
