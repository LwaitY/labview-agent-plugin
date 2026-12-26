# -*- coding: utf-8 -*-
"""Dump front-panel control/indicator labels of a LabVIEW VI from pylabview FPHb XML.
Usage: python gen\scripts\conpane.py <FPHb.xml> [more FPHb.xml ...]
Prints: uid, class(stdNum/str/etc), conNum, direction hint, label text (mac_roman->gb18030 fixed).
"""
import sys, io, re
import xml.etree.ElementTree as ET

def fix(s):
    if s is None:
        return ''
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1]
    try:
        return s.encode('mac_roman').decode('gb18030')
    except Exception:
        return s

def tag(el):
    t = el.tag
    return t.split('}')[-1]

def walk(el, out):
    out.append(el)
    for c in el:
        walk(c, out)

def dump(path):
    data = open(path, 'rb').read()
    root = ET.fromstring(data)
    flat = []
    walk(root, flat)
    # index every element by uid for parent-ish lookups
    print('=' * 78)
    print('FILE:', path)
    rows = []
    for el in flat:
        if tag(el) != 'SL__arrayElement':
            continue
        cls = el.get('class') or ''
        if cls.startswith('fP') or cls in ('fPDCO', 'fPControl', 'fPIndicator'):
            uid = el.get('uid')
            # find ddo class (widget kind) and conNum
            ddo_cls = None
            con = None
            label = None
            for sub in el.iter():
                if sub is el:
                    continue
                if tag(sub) == 'ddo' and sub.get('class'):
                    ddo_cls = sub.get('class')
                if tag(sub) == 'conNum':
                    con = (sub.text or '').strip()
                if label is None and tag(sub) == 'SL__arrayElement' and (sub.get('class') or '') in ('label', 'bdLabel', 'captionLabel'):
                    tx = sub.find('.//text')
                    if tx is not None:
                        label = fix(tx.text)
            if label is not None or con is not None:
                rows.append((uid, cls, ddo_cls, con, label))
    # print in uid order
    def keyf(r):
        try:
            return int(r[0])
        except Exception:
            return 10 ** 9
    rows.sort(key=keyf)
    print('%-7s %-8s %-10s %-7s %s' % ('uid', 'class', 'ddo', 'conNum', 'label'))
    for r in rows:
        print('%-7s %-8s %-10s %-7s %s' % (r[0], r[1], r[2] or '', r[3] or '', r[4] or ''))

if __name__ == '__main__':
    for p in sys.argv[1:]:
        try:
            dump(p)
        except Exception as e:
            print('ERR', p, repr(e))
