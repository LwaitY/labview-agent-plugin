# -*- coding: utf-8 -*-
"""velpos5 专查：sig1260 来源 / 开关1467 / 循环移位寄存器初值 / 每格输出去向"""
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


def text(uid):
    t = re.search(r'<text>([^<]*)</text>', body('', uid))
    return t.group(1) if t else ''


# term -> sig ; sig -> terms
term2sig = {}; sig2terms = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'signal': continue
    ms = [x.group(1) for x in re.finditer(r'<SL__arrayElement\b[^>]*?uid="(\d+)"', s[a:b])]
    sig2terms[uid] = ms
    for t in ms: term2sig.setdefault(t, []).append(uid)

termdco = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'term': continue
    d = re.search(r'<dco class="([^"]*)" uid="(\d+)"', s[a:b])
    termdco[uid] = (d.group(1), d.group(2)) if d else (None, None)

print("=== sig 1260 ->", sig2terms.get('1260'))
for t in sig2terms.get('1260', []):
    print("   term", t, "dco", termdco.get(t), "owner-class",
          [c for (c, u) in spans if u == t][:3])

print("\n=== 开关 fPTerm#1467 ===")
print("body:", re.sub(r'\s+', ' ', body('fPTerm', '1467'))[:300])
print("in signals:", term2sig.get('1467'))

print("\n=== loop terminals (sRN) ===")
for (cls, uid), (a, b) in sorted(spans.items(), key=lambda kv: int(kv[0][1] or 0)):
    if cls in ('sRN', 'loop'):
        print("node class=%s uid=%s" % (cls, uid))
        for m in re.finditer(r'<SL__arrayElement\b[^>]*?uid="(\d+)"[^>]*?/?>', s[a:b]):
            tu = m.group(1)
            if tu == uid: continue
            print("   term", tu, "dco", termdco.get(tu), "sigs", term2sig.get(tu))

print("\n=== CASE#306 每格直接子节点 + 6 个值隧道 ===")
for tu in ['320', '332', '344', '356', '368', '392']:
    print("tunnel", tu, "dco", termdco.get(tu), "sigs", term2sig.get(tu))

print("\n=== diag#772 (case6) 直接子节点 ===")
b772 = body('diag', '772')
for m in re.finditer(r'<SL__arrayElement class="(\w+)" uid="(\d+)"', b772):
    print("  ", m.group(1), m.group(2), re.sub(r'\s+', ' ', text(m.group(2)))[:40])
