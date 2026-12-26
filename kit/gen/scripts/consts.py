#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""列出 XML 里所有内联常量（bDConstDCO / ConstValue），带 owner uid 与解码。
用法: python consts.py <xml> [过滤 uid...]
"""
import sys
import re
import struct
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding='utf-8')
from fixtext import decode_lv


def dec(cv, tn=''):
    try:
        b = bytes.fromhex(cv)
    except ValueError:
        return cv
    out = []
    if len(b) == 8:
        d = struct.unpack('>d', b)[0]
        out.append('dbl=%r' % d)
        out.append('i64=%d' % int.from_bytes(b, 'big', signed=True))
    elif len(b) == 4:
        out.append('i32=%d' % int.from_bytes(b, 'big', signed=True))
        d = struct.unpack('>f', b)[0]
        out.append('sgl=%r' % d)
    elif len(b) == 2:
        out.append('i16=%d' % int.from_bytes(b, 'big', signed=True))
    elif len(b) == 1:
        out.append('u8=%d' % b[0])
    else:
        try:
            out.append('str=%r' % decode_lv(b.decode('latin-1')))
        except Exception:
            out.append('n=%d' % len(b))
    return ' '.join(out)


def main():
    path = sys.argv[1]
    want = set(sys.argv[2:])
    t = Path(path).read_text(encoding='utf-8', errors='replace')
    root = ET.fromstring(t)
    for el in root.iter():
        if el.tag != 'dco':
            continue
        cv = (el.findtext('ConstValue') or '').strip()
        if not cv:
            continue
        # 找 owner：向上不可能（ElementTree 无 parent），改成分两遍
    # 两遍：建 uid->元素，扫描 term → dco → const
    defs = {}
    for el in root.iter():
        u = el.get('uid')
        if u:
            defs.setdefault(u, el)
    for el in root.iter():
        tl = el.find('termList')
        if tl is None:
            continue
        for t2 in tl:
            dco = t2.find('dco')
            if dco is None:
                continue
            cv = (dco.findtext('ConstValue') or '').strip()
            if not cv:
                continue
            tuid = t2.get('uid')
            if want:
                owners = [o for o in want]
            else:
                owners = None
            if owners and not any(o in (el.get('uid') or '') for o in owners):
                continue
            lbl = ' '.join(decode_lv((x.text or '').strip().strip('"'))
                           for x in dco.iter('text') if (x.text or '').strip())
            print('owner=%-8s(%s) term=%-8s %-40s %s' %
                  (el.get('uid'), el.get('class') or el.tag, tuid, dec(cv), lbl))


main()
