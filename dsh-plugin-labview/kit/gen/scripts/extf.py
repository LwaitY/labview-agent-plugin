#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印所有 extFunc / library function node 的完整参数信息。
用法: python extf.py <bdbh.xml>
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')


def decode_lv(s):
    try:
        return s.encode('mac_roman', errors='replace').decode('gbk', errors='replace')
    except Exception:
        return s


root = ET.fromstring(Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace'))
for el in root.iter():
    if el.get('class') not in ('extFunc', 'callLib', 'libFuncNode', 'extCall'):
        continue
    print('=== uid', el.get('uid'), el.get('class'))
    for ch in el:
        txt = ''.join(ch.itertext()).strip()
        txt = decode_lv(txt) if txt else ''
        print('  <%s> %s' % (ch.tag, txt[:300].replace('\n', ' | ')))
    for t in el.iter('text'):
        v = (t.text or '').strip()
        if v:
            print('   text:', decode_lv(v)[:200])
