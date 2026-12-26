#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分析 板卡处位置返回值.xlsx（实为 TSV）：分段、时间增量、位置分布。"""
import sys
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
path = r'F:\LAB自动化\试验\数据收集\专项位置记录\板卡处位置返回值 .xlsx'
rows = []
with open(path, 'r', encoding='utf-8', errors='replace') as f:
    for i, line in enumerate(f, 1):
        s = line.rstrip('\r\n')
        if not s.strip():
            continue
        parts = s.split('\t')
        try:
            pos = float(parts[0])
            tim = float(parts[1]) if len(parts) > 1 and parts[1].strip() else float('nan')
        except Exception:
            print('BAD line %d: %r' % (i, s))
            continue
        rows.append((i, pos, tim, len(parts)))

print('总行数 =', len(rows))
print('列数分布:', {})
from collections import Counter
print('  每行列数:', Counter(r[3] for r in rows))

pos = np.array([r[1] for r in rows])
tim = np.array([r[2] for r in rows])

# 分段：时间 <= 上一行 或者 时间==0
segs = []
cur = [0]
for k in range(1, len(rows)):
    if tim[k] <= tim[k - 1] - 1e-12 or abs(tim[k]) < 1e-15:
        segs.append(cur)
        cur = [k]
    else:
        cur.append(k)
segs.append(cur)

print('\n分段数 =', len(segs))
print('段号  行范围        行数   时间起->止        时间增量均值   位置首->末        位置min/max')
for idx, s in enumerate(segs):
    a, b = s[0], s[-1]
    n = len(s)
    tt = tim[a:b + 1]
    d = np.diff(tt)
    posv = pos[a:b + 1]
    print('%3d  %5d-%-5d  %5d  %8.3f->%8.3f  %10s  %10.1f->%10.1f  %10.1f/%10.1f' % (
        idx, a + 1, b + 1, n, tt[0], tt[-1],
        ('%.4f' % d.mean()) if n > 1 else '   -   ',
        posv[0], posv[-1], posv.min(), posv.max()))

print('\n位置值出现次数（四舍五入到 1）:')
c = Counter(np.round(pos).astype(int).tolist())
for v, k in c.most_common(40):
    print('   %10d : %d' % (v, k))

print('\n时间增量统计（全局，仅正值）:')
d = np.diff(tim)
d = d[d > 0]
if len(d):
    print('   n=%d  mean=%.5f  median=%.5f  min=%.5f  max=%.5f' % (len(d), d.mean(), np.median(d), d.min(), d.max()))
    print('   >0.5 的增量个数:', int((d > 0.5).sum()))
