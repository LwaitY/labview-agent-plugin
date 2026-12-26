#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解码 sRN/节点里的字符串常量（LV 字符串 = 4字节大端长度 + GBK/mac_roman 字节）。
用法: python sdecode.py <bdbh.xml> [uid...]  不给 uid 则全部常量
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
owner = {}
for el in root.iter():
    tl = el.find('termList')
    if tl is None:
        continue
    ou = el.get('uid')
    for t in tl:
        tu = t.get('uid')
        if tu and tu not in owner:
            owner[tu] = ou

want = set(sys.argv[2:])
for el in root.iter():
    dco = el
    if dco.tag != 'dco':
        continue
    cv = dco.findtext('ConstValue')
    if not cv:
        continue
    ou = owner.get(el.get('uid'), '?')
    if want and ou not in want:
        continue
    b = bytes.fromhex(cv.strip())
    info = ''
    if len(b) >= 6:
        n = int.from_bytes(b[:4], 'big')
        if n == len(b) - 4:
            raw = b[4:]
            info = repr(raw) + ' -> ' + decode_lv(raw.decode('latin-1'))
    print('owner=%-8s len=%-3d hex=%-40s %s' % (ou, len(b), cv.strip()[:40], info))
