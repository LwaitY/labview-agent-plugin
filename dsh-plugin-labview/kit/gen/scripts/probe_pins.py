# -*- coding: utf-8 -*-
"""打印某个 iUse/polyIUse 节点的每个引脚：term -> iUseDCO 名字 -> 连接的对端"""
import re, sys
p = sys.argv[1]; uid = sys.argv[2]
s = open(p, encoding="utf-8", errors="replace").read()

tag = re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack = []; spans = {}
for m in tag.finditer(s):
    if m.group(0) == '</SL__arrayElement>':
        if stack:
            c, u, st = stack.pop(); spans[(c, u)] = (st, m.start())
        continue
    a = m.group(1)
    cm = re.search(r'class="([^"]*)"', a); um = re.search(r'uid="(\d+)"', a)
    if m.group(2) == '/': continue
    stack.append((cm.group(1) if cm else '', um.group(1) if um else '', m.end()))


def body(c, u):
    a, b = spans.get((c, u), (0, 0)); return s[a:b]


# 引脚顺序：按 termList 顺序
node_body = body('iUse', uid) or body('polyIUse', uid) or body('call', uid)
terms = [m.group(1) for m in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)"', node_body)]
# 每个 term 的 dco
def dco_of(t):
    for (c, u), (a, b) in spans.items():
        if c == 'term' and u == t:
            d = re.search(r'<dco class="([^"]*)" uid="(\d+)"', s[a:b])
            return (d.group(1), d.group(2)) if d else (None, None)
    return (None, None)

# sig 映射
sig2terms = {}
for (c, u), (a, b) in spans.items():
    if c != 'signal': continue
    sig2terms[u] = [x.group(1) for x in re.finditer(r'<SL__arrayElement\b[^>]*?uid="(\d+)"', s[a:b])]
term2sig = {}
for k, v in sig2terms.items():
    for t in v: term2sig.setdefault(t, []).append(k)

print("### node uid=%s  pins=%d" % (uid, len(terms)))
for i, t in enumerate(terms):
    cls, du = dco_of(t)
    name = ''
    if du:
        db = body(cls, du) if cls else ''
        nm = re.search(r'<name>([^<]*)</name>', db)
        name = nm.group(1) if nm else ''
        if not name:
            # 有时是 <SL__arrayElement class="iUseDCO"> 内部 <parmName>
            nm = re.search(r'<parmName>([^<]*)</parmName>', db)
            name = nm.group(1) if nm else ''
    sigs = term2sig.get(t, [])
    peers = []
    for sg in sigs:
        for o in sig2terms[sg]:
            if o != t: peers.append(o)
    print("  p%-3d term=%-6s dco=%-14s name=%-28r sig=%-6s peers=%s" % (
        i, t, str(cls) + ':' + str(du), name, ','.join(sigs) or '-', ','.join(peers) or '-'))
