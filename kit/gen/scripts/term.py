#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印若干对象的端子明细：paramIdx / dco class / 类型 / ConstValue 十六进制与解码。
用法: python term.py <bdbh.xml> <uid> [uid...]
"""
import sys
import re
from pathlib import Path
import xml.etree.ElementTree as ET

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


def main():
    path = sys.argv[1]
    uids = sys.argv[2:]
    types = {}
    txt = Path(path).read_text(encoding='utf-8', errors='replace')
    for m in re.finditer(r'Heap TypeID\s+(\d+) = Consolidated TypeID\s+(\d+):\s*([\w ]+?) -->', txt):
        types[int(m.group(1))] = m.group(3).strip()
    root = ET.fromstring(txt)
    defs = {}
    for el in root.iter():
        u = el.get('uid')
        if u and el.get('class'):
            defs.setdefault(u, el)
    for uid in uids:
        el = defs.get(uid)
        print('=== uid %s class=%s %s' % (uid, el.get('class') if el is not None else '?',
                                          ' | '.join(texts(el)) if el is not None else ''))
        if el is None:
            continue
        tl = el.find('termList')
        if tl is None:
            print('  (no termList)')
            continue
        for t in tl:
            tuid = t.get('uid')
            dco = t.find('dco')
            if dco is None:
                print('  t%-8s ref' % tuid)
                continue
            pi = dco.findtext('paramIdx') or dco.findtext('parmIndex') or ''
            td = dco.findtext('typeDesc') or ''
            m = re.search(r'TypeID\((\d+)\)', td)
            tn = types.get(int(m.group(1)), '') if m else ''
            cv = (dco.findtext('ConstValue') or '').strip()
            dc = dco.get('class') or ''
            extra = ''
            if cv:
                extra = ' const=%s' % cv
                b = bytes.fromhex(cv)
                if len(b) == 4:
                    extra += ' i32=%d u32=%d' % (int.from_bytes(b, 'big', signed=True),
                                                 int.from_bytes(b, 'big'))
                elif len(b) == 8:
                    import struct
                    extra += ' i64=%d dbl=%r' % (int.from_bytes(b, 'big', signed=True),
                                                 struct.unpack('>d', b)[0])
                elif len(b) == 1:
                    extra += ' bool=%d' % b[0]
                else:
                    s2 = b.decode('gbk', errors='replace') if len(b) > 2 else ''
                    extra += ' n=%d str=%r' % (len(b), s2)
            lbl = ' | '.join(texts(dco))
            print('  t%-8s p%-3s dco=%-10s type=%-16s%s %s' %
                  (tuid, pi, dc, tn, extra, lbl))


main()
