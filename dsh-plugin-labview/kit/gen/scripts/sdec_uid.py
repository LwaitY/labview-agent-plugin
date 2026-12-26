#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给若干 uid，打印其定义块的 ConstValue 并解码为字符串（LV 字符串 4字节长度前缀 + GBK）。
用法: python sdec_uid.py <bdbh.xml> <uid...>
"""
import sys
import re
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')


def dec(b):
    if len(b) >= 6:
        n = int.from_bytes(b[:4], 'big')
        if n == len(b) - 4:
            return b[4:].decode('gbk', errors='replace')
    return ''


txt = Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace')
for uid in sys.argv[2:]:
    for m in re.finditer(r'class="(\w+)" uid="%s">' % uid, txt):
        start = m.start()
        seg = txt[start:start + 4000]
        cvs = re.findall(r'<ConstValue>([0-9A-Fa-f]+)</ConstValue>', seg)
        outs = []
        for cv in cvs:
            b = bytes.fromhex(cv)
            s = dec(b)
            if s:
                outs.append('%s=%r/%s' % (cv, b, s))
            elif len(b) == 8:
                import struct
                outs.append('%s=%.6g' % (cv, struct.unpack('>d', b)[0]))
        print('%s#%s -> %s' % (m.group(1), uid, ' ; '.join(outs) if outs else '(no const)'))
