#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""块 6（行87起）位置上升过程细节：找 0->9614 的过渡、稳态、突变点。"""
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

seg = rows[86:]          # 行 87 起
pos = np.array([r[1] for r in seg])
tim = np.array([r[2] for r in seg])
print('块6 n=%d  t=[%.3f,%.3f]  pos=[%.1f,%.1f]' % (len(seg), tim[0], tim[-1], pos.min(), pos.max()))

# 位置变化点
chg = [k for k in range(1, len(pos)) if pos[k] != pos[k - 1]]
print('\n位置发生变化的次数 =', len(chg))
print('前 25 个变化点 (行号, t, pos_old -> pos_new):')
for k in chg[:25]:
    print('   %5d  %9.3f  %10.1f -> %10.1f  (dt=%.3f)' % (
        seg[k][0], tim[k], pos[k - 1], pos[k], tim[k] - tim[k - 1]))

# 首次到达 9614
first = next((k for k in range(len(pos)) if pos[k] >= 9613), None)
print('\n首次 >=9613 的位置: k=%s 行=%s t=%.3f  pos=%.1f' % (
    first, seg[first][0] if first is not None else '-',
    tim[first] if first is not None else float('nan'),
    pos[first] if first is not None else float('nan')))
print('从块起始到首次到位: %.3f s（%d 个采样点）' % (abs(tim[first]) if first else float('nan'), first or 0))

# 稳态判断：9614 之前的最后 5 个非 9614 值
print('\n到位前的 12 个采样 (行, t, pos):')
for k in range(max(0, (first or 0) - 12), (first or 0) + 3):
    print('   %5d  %9.3f  %10.1f' % seg[k])

# 采样周期分布
d = np.diff(tim)
print('\ndt(负值) 分布: mean=%.4f  median=%.4f  p10=%.4f p90=%.4f' % (
    d.mean(), np.median(d), np.percentile(d, 10), np.percentile(d, 90)))
print('dt 绝对值 <=0.012 的占比: %.1f%%' % (100.0 * (np.abs(d) <= 0.012).mean()))
