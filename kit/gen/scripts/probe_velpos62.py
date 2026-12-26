# -*- coding: utf-8 -*-
"""velpos5 专查2：CASE#306 每一格内部有没有给隧道赋值（状态能否推进）"""
import re, sys
p = sys.argv[1] if len(sys.argv) > 1 else r"D:\labviewAI\gen\extract\velpos5\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()

tag = re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack = []; spans = {}
for m in tag.finditer(s):
    if m.group(0) == '</SL__arrayElement>':
        if stack:
            cls, uid, st = stack.pop(); spans[(cls, uid)] = (st, m.start())
        continue
    a = m.group(1)
    cm = re.search(r'class="([^"]*)"', a); um = re.search(r'uid="(\d+)"', a)
    if m.group(2) == '/': continue
    stack.append((cm.group(1) if cm else '', um.group(1) if um else '', m.end()))


def body(cls, uid):
    a, b = spans.get((cls, uid), (0, 0)); return s[a:b]


texts = {u: (re.search(r'<text>([^<]*)</text>', s[a:b]).group(1)
             if re.search(r'<text>([^<]*)</text>', s[a:b]) else '')
         for (c, u), (a, b) in spans.items() if c in ('call', 'case', 'prim', 'iUse')}

sig2terms = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'signal': continue
    sig2terms[uid] = [x.group(1) for x in re.finditer(r'<SL__arrayElement\b[^>]*?uid="(\d+)"', s[a:b])]
term2sig = {}
for sig, ts in sig2terms.items():
    for t in ts: term2sig.setdefault(t, []).append(sig)

termdco = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'term': continue
    d = re.search(r'<dco class="([^"]*)" uid="(\d+)"', s[a:b])
    termdco[uid] = d.group(1) if d else None

# CASE#306 的 8 个 case diag
cases = ['406', '477', '542', '610', '678', '749', '772', '1084']
names = {c: texts.get(c, '') for c in cases}
# 找出每个 case 内部出现在 sig 里的 term（说明该格里有接线）
for c in cases:
    blk = body('diag', c)
    terms = set(re.findall(r'<SL__arrayElement\b[^>]*?uid="(\d+)"', blk))
    inner = []
    for t in sorted(terms, key=lambda x: int(x)):
        sg = term2sig.get(t)
        if sg:
            others = set()
            for x in sg: others |= set(sig2terms[x])
            others.discard(t)
            if others:
                inner.append((t, termdco.get(t), sorted(others, key=lambda x: int(x))))
    print("### case diag#%s  name=%r  接线端子 %d 个" % (c, names.get(c, ''), len(inner)))
    for t, d, o in inner:
        print("    term %-5s dco=%-12s <-> %s" % (t, d, ','.join(o)))
    print()
