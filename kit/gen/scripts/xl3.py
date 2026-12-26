#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分段详情：以 time==0.000 为块起点；打印每块摘要 + 指定区间原始行。"""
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
        a, b = s.split('\t')
        rows.append((i, float(a), float(b)))

pos = np.array([r[1] for r in rows])
tim = np.array([r[2] for r in rows])

starts = [0]
for k in range(1, len(rows)):
    if tim[k] == 0.0 and tim[k - 1] != 0.0:
        starts.append(k)
starts.append(len(rows))

print('块数 =', len(starts) - 1)
for bi in range(len(starts) - 1):
    a, b = starts[bi], starts[bi + 1] - 1
    tt = tim[a:b + 1]
    pp = pos[a:b + 1]
    d = np.diff(tt)
    tag = '时间递减' if (d.size and (d < 0).all()) else ('时间递增' if (d.size and (d > 0).all()) else '混合')
    print('\n--- 块 %d  行 %d-%d  n=%d  %s' % (bi, a + 1, b + 1, b - a + 1, tag))
    print('    t: %.3f -> %.3f   dt均值=%.4f  dt范围=[%.4f, %.4f]' % (
        tt[0], tt[-1], d.mean() if d.size else float('nan'),
        d.min() if d.size else float('nan'), d.max() if d.size else float('nan')))
    print('    p: 首=%.1f 末=%.1f  min=%.1f max=%.1f' % (pp[0], pp[-1], pp.min(), pp.max()))
    print('    p序列(前16):', [round(float(v), 1) for v in pp[:16]])

print('\n=== 原始行 84-110 ===')
for r in rows[83:110]:
    print('  %5d  %12.3f  %10.3f' % r)
print('\n=== 最后 15 行 ===')
for r in rows[-15:]:
    print('  %5d  %12.3f  %10.3f' % r)

print('\npos 绝对值 < 2000 的行数:', int((np.abs(pos) < 2000).sum()))
print('pos == 0 的行数:', int((pos == 0).sum()))
print('pos == 1 的行数:', int((pos == 1).sum()))
print('pos < 0 的行数:', int((pos < 0).sum()))
u = np.unique(np.round(pos).astype(int))
print('唯一位置值个数:', len(u))
print('唯一位置值:', u[:60])
