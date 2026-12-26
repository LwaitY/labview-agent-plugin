#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""列出某 diag 子树内所有常量（字符串/数值）。
用法: python frameconst.py <bdbh.xml> <diag_uid>
"""
import sys
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')


def dec(b):
    if len(b) >= 6:
        n = int.from_bytes(b[:4], 'big')
        if n == len(b) - 4:
            return 'STR ' + b[4:].decode('gbk', errors='replace')
    if len(b) == 8:
        return 'DBL %.8g' % struct.unpack('>d', b)[0]
    if len(b) == 16:
        return 'EXT %.8g' % struct.unpack('>d', b[6:] + b[:6])[0] if False else 'EXT(80bit)'
    if len(b) == 4:
        return 'I32 %d' % int.from_bytes(b, 'big', signed=True)
    if len(b) == 2:
        return 'BOOL %d' % int.from_bytes(b, 'big')
    return repr(b)


root = ET.fromstring(Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace'))
targets = set(sys.argv[2:])
for el in root.iter():
    if el.get('uid') in targets and el.get('class') == 'diag':
        print('=== diag#%s' % el.get('uid'))
        for d in el.iter('dco'):
            cv = d.findtext('ConstValue')
            if not cv:
                continue
            print('   %-12s %s' % (d.get('class') or '-', dec(bytes.fromhex(cv.strip()))))
