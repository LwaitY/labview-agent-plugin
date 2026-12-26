#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印某节点的每个端子所在的整根导线（所有端点，不过滤）。
用法: python wire.py <extract_dir> <node_uid>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding='utf-8')
import bd_outline as B


def main():
    B.load_prim_names()
    m = B.Model(sys.argv[1])
    uid = sys.argv[2]
    el = m._el(uid)
    print('=== %s#%s  %s' % (m.desc(uid), uid, ' | '.join(B.texts(el) if el is not None else [])))
    tl = el.find('termList')
    if tl is None:
        print('  no termList')
        return
    for t in tl:
        tuid = t.get('uid')
        r = m.term.get(tuid, {})
        print('  term %-8s p%-3s dir=%-3s const=%s' %
              (tuid, r.get('pidx', '?'), r.get('dir', '?'), r.get('const', '')))
        grp = m.wires.get(m.wire_of.get(tuid, tuid), [])
        for o in grp:
            rr = m.term.get(o, {})
            print('        - %-10s p%-4s %-4s %s' %
                  (o, rr.get('pidx', '?'), rr.get('dir', '?'), m.resolve(o)))


main()
