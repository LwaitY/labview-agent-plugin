# -*- coding: utf-8 -*-
"""velpos6 采集块数据流：对指定节点打印 端子->dco->信号->对端节点"""
import re, sys
p = sys.argv[1]
targets = set(sys.argv[2].split(',')) if len(sys.argv) > 2 else set()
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


# term -> parent node uid/class
term_parent = {}
for (c, u), (a, b) in spans.items():
    if c in ('term', 'signal'): continue
    for m in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)"', s[a:b]):
        term_parent[m.group(1)] = (c, u)

sig2terms = {}
for (c, u), (a, b) in spans.items():
    if c != 'signal': continue
    sig2terms[u] = [x.group(1) for x in re.finditer(r'<SL__arrayElement\b[^>]*?uid="(\d+)"', s[a:b])]
term2sig = {}
for k, v in sig2terms.items():
    for t in v: term2sig.setdefault(t, []).append(k)

termdco = {}
for (c, u), (a, b) in spans.items():
    if c != 'term': continue
    d = re.search(r'<dco class="([^"]*)" uid="(\d+)"', s[a:b])
    pi = re.search(r'<parmIndex>(-?\d+)</parmIndex>', s[a:b])
    termdco[u] = (d.group(1) if d else None, d.group(2) if d else None, pi.group(1) if pi else None)


def label(u, c):
    t = re.search(r'<text>([^<]{1,60})</text>', body(c, u))
    return t.group(1) if t else ''


def dump(uid):
    for (c, u) in spans:
        if u == uid and c != 'term':
            print("### %s#%s  %s" % (c, uid, label(u, c)))
            for m in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)"', body(c, u)):
                t = m.group(1)
                ds = [x for x in term2sig.get(t, [])]
                peers = []
                for sg in ds:
                    for o in sig2terms[sg]:
                        if o != t:
                            par = term_parent.get(o)
                            nm = ''
                            if par:
                                nm = label(par[1], par[0])
                            peers.append("%s(%s#%s)%s" % (o, par[0] if par else '?', par[1] if par else '?', ('"' + nm + '"') if nm else ''))
                print("   %-5s dco=%-18s parm=%-3s sig=%-6s -> %s" % (
                    t, str(termdco.get(t)), str(termdco.get(t)[2]), ','.join(ds) or '-', ' | '.join(peers) or '-'))
            print()


if targets:
    for t in targets: dump(t)
else:
    print("give uids")
