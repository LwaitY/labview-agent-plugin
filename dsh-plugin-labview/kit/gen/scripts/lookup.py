#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 gen/scan 的 catalog 里查若干 prim key 的条目。用法: python lookup.py <key> [key...]"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
SCAN = Path(r'D:\labviewAI\gen\scan')
keys = sys.argv[1:]
for f in sorted(SCAN.glob('*.json')):
    try:
        d = json.loads(f.read_text(encoding='utf-8'))
    except Exception:
        continue
    s = json.dumps(d, ensure_ascii=False)
    for k in keys:
        i = s.find('"%s"' % k)
        if i >= 0:
            print('== %s [%s] %s' % (f.name, k, s[i:i + 500].replace('\\n', ' ')))
