#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印 main.xml 里 LIvi 区的原始内容（子VI/库链接表）。
用法: python livi.py <main.xml>
"""
import sys
import re
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')


def decode_lv(s):
    try:
        return s.encode('mac_roman', errors='replace').decode('gbk', errors='replace')
    except Exception:
        return s


t = Path(sys.argv[1]).read_text(encoding='utf-8', errors='replace')
i = t.find('<LIvi')
j = t.find('</LIvi>')
seg = t[i:j + 7] if i >= 0 else ''
print('LIvi len =', len(seg))
# 抽出所有 text / 路径样字符串
for m in re.finditer(r'>([^<>]{2,200})<', seg):
    v = decode_lv(m.group(1).strip())
    if v:
        print('  ', v)
