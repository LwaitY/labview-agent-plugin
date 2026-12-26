#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 BDHb 里的 fPTerm（前面板端子）映射到 FPHb 里的控件名/标签。
用法: python fpname.py <extract_dir> [fPTermUid ...]
不给 uid 就列全部。
"""
import sys
import re
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding='utf-8')
from fixtext import decode_lv


def texts(el):
    out = []
    for t in el.iter('text'):
        s = (t.text or '').strip()
        if s.startswith('"') and s.endswith('"'):
            s = s[1:-1]
        if s:
            v = decode_lv(s)
            if v not in out:
                out.append(v)
    return out


def main():
    d = Path(sys.argv[1])
    want = set(sys.argv[2:])
    fp = {}
    fproot = ET.parse(d / 'main_FPHb.xml').getroot()
    for el in fproot.iter():
        uid = el.get('uid')
        if uid and el.get('class') and el.get('class') in ('fPDCO', 'fPPane'):
            fp.setdefault(uid, el)
    # 也允许 uid 指向 ddo 内部对象
    ddo = {}
    for el in fproot.iter():
        uid = el.get('uid')
        if uid and el.get('class') and el.get('class').startswith('std'):
            ddo.setdefault(uid, el)

    root = ET.parse(d / 'main_BDHb.xml').getroot()
    for el in root.iter():
        cls = el.get('class')
        if not cls or not cls.lower().endswith('fpterm'):
            continue
        uid = el.get('uid')
        if want and uid not in want:
            continue
        dco = el.find('dco')
        tgt = dco.get('uid') if dco is not None else None
        lab = []
        obj = fp.get(tgt) or ddo.get(tgt)
        if obj is not None:
            lab = texts(obj)
        print('fPTerm#%-8s -> FPHb#%-8s  %s' % (uid, tgt, ' | '.join(lab)))


main()
