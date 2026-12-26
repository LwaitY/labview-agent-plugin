# -*- coding: utf-8 -*-
import re, sys, binascii
for p in sys.argv[1:]:
    s = open(p, encoding='utf-8', errors='replace').read()
    print("=" * 25, p)
    for m in re.finditer(r'<ConstValue>([0-9A-Fa-f]+)</ConstValue>', s):
        v = m.group(1)
        if len(v) < 60:
            continue
        try:
            b = binascii.unhexlify(v)
        except Exception:
            continue
        if b[:4] not in (b'PTH0', b'PTH1', b'PTH2') and b'abs' not in b[:16]:
            continue
        print("  len=%d head=%r" % (len(v) // 2, b[:16]))
        # 抽 UTF-8 片段
        txt = b.decode('utf-8', 'replace')
        frags = re.findall(r'[\u4e00-\u9fff\w\\.:$\- ]{3,}', txt)
        print("    frags:", [f for f in frags if any('\u4e00' <= c <= '\u9fff' for c in f) or '.xlsx' in f or '.CSV' in f])
        print("    raw:", b.hex()[:120])
