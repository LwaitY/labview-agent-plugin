#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分析 xlsx：工作表、单元格类型/公式、两列数值的统计与分段。"""
import sys
from openpyxl import load_workbook

sys.stdout.reconfigure(encoding='utf-8')
path = r'F:\LAB自动化\试验\数据收集\专项位置记录\板卡处位置返回值 .xlsx'
wb = load_workbook(path, data_only=False)
print('sheets:', wb.sheetnames)
for ws in wb.worksheets:
    print('=== sheet %r  dims=%s  max_row=%d max_col=%d' % (ws.title, ws.dimensions, ws.max_row, ws.max_column))
    formulas = 0
    types = {}
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 4000)):
        for c in row:
            t = c.data_type
            types[t] = types.get(t, 0) + 1
            if t == 'f':
                formulas += 1
                if formulas <= 10:
                    print('   FORMULA %s = %r' % (c.coordinate, c.value))
    print('   types:', types, 'formulas:', formulas)
    # 前 5 行原样
    for row in ws.iter_rows(min_row=1, max_row=5, values_only=True):
        print('   row:', row)
