#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""找到某 uid 的定义原文（优先带 class 的定义）并打印上下文。
用法: python uidctx.py <xml> <uid> [before] [after] [outfile]
"""
import sys
from pathlib import Path

xml = Path(sys.argv[1])
uid = sys.argv[2]
before = int(sys.argv[3]) if len(sys.argv) > 3 else 300
after = int(sys.argv[4]) if len(sys.argv) > 4 else 2000
t = xml.read_text(encoding='utf-8', errors='replace')
sys.stdout.reconfigure(encoding='utf-8')

i = -1
for cand in ('"%s"' % uid,):
    pass
# 1) 带 class 的完整定义
j = 0
while True:
    j = t.find('uid="%s"' % uid, j)
    if j < 0:
        break
    head = t[max(0, j - 400):j]
    if 'class="' in head.split('<')[-1] if False else True:
        pass
    # 判断该 uid 前面最近的 '<SL__arrayElement' 是否带 class
    k = head.rfind('<SL__arrayElement')
    if k >= 0 and 'class=' in head[k:] and j - (max(0, j - 400) + k) < 200:
        i = j
        break
    j += 1
if i < 0:
    i = t.find('uid="%s"' % uid)
if i < 0:
    print('not found')
    raise SystemExit
out = t[max(0, i - before):i + after]
if len(sys.argv) > 5:
    Path(sys.argv[5]).write_text(out, encoding='utf-8')
    print('wrote', sys.argv[5], len(out))
else:
    print(out)
