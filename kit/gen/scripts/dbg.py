#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""调试：某 uid 在 Model 里的身份。用法: python dbg.py <extract_dir> <uid>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding='utf-8')
import bd_outline as B

B.load_prim_names()
m = B.Model(sys.argv[1])
for u in sys.argv[2:]:
    print('uid', u)
    print('  term :', m.term.get(u))
    d = m.defs.get(u)
    print('  defs :', d.get('class') if d is not None else None,
          (' | '.join(B.texts(d)) if d is not None else ''))
    print('  node :', m.node.get(u) is not None)
    print('  kmap :', m.kmap.get(u))
    print('  wire :', m.wires.get(m.wire_of.get(u, u), [])[:8])
