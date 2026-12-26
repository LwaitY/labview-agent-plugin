#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印 CASE 结构的分支名（SelectStringArray / SelectRangeArray32 / SelectDefaultCase）。
用法: python selarr.py <xml> <selectUid> [selectUid...]
"""
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding='utf-8')
from fixtext import decode_lv


def main():
    root = ET.parse(sys.argv[1]).getroot()
    defs = {}
    for el in root.iter():
        u = el.get('uid')
        if u:
            defs.setdefault(u, el)
    for uid in sys.argv[2:]:
        el = defs.get(uid)
        print('=== select#%s  %s' % (uid, el.get('class') if el is not None else '?'))
        if el is None:
            continue
        for tag in ('SelectDefaultCase', 'SelectNRightType'):
            v = el.findtext(tag)
            if v:
                print('  %s = %s' % (tag, v.strip()))
        sa = el.find('SelectStringArray')
        if sa is not None:
            print('  分支名:')
            for i, s in enumerate(sa):
                txt = ''.join(decode_lv((t.text or '')) for t in s.iter('text')).strip()
                print('    [%d] %s' % (i, txt))
        ra = el.find('SelectRangeArray32')
        if ra is not None:
            vals = []
            for s in ra:
                rng = ''.join((t.text or '') for t in s.iter())
                vals.append(rng.strip())
            print('  数值范围: %s' % ' | '.join(vals))
        dl = el.find('diagramList')
        if dl is not None:
            print('  帧数: %d' % len(dl))


main()
