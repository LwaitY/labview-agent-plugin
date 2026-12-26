import re, sys
p = sys.argv[1]
s = open(p, encoding="utf-8", errors="replace").read()
tag_re = re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack = []; spans = {}
for m in tag_re.finditer(s):
    if m.group(0) == '</SL__arrayElement>':
        if stack:
            cls, uid, start = stack.pop(); spans[(cls, uid)] = (start, m.start())
        continue
    attrs = m.group(1)
    cm = re.search(r'class="([^"]*)"', attrs); um = re.search(r'uid="(\d+)"', attrs)
    if m.group(2) == '/':
        continue
    stack.append((cm.group(1) if cm else '', um.group(1) if um else '', m.end()))

def body(cls, uid):
    a, b = spans.get((cls, uid), (0, 0)); return s[a:b]

# term -> dco class & dco uid ; term -> signal
termdco = {}; term2sig = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'term':
        continue
    tb = s[a:b]
    d = re.search(r'<dco class="([^"]*)" uid="(\d+)"', tb)
    termdco[uid] = (d.group(1), d.group(2)) if d else (None, None)
for (cls, uid), (a, b) in spans.items():
    if cls != 'signal':
        continue
    for t in re.findall(r'<SL__arrayElement uid="(\d+)" />', s[a:b]):
        term2sig.setdefault(t, []).append(uid)

def show_node(uids, label):
    for u in uids:
        blk = None; cls_used = None
        for cls in ('prim', 'iUse', 'select', 'const', 'VAR', 'propNode', 'sRN', 'eventStruct', 'whileLoop'):
            if ('%s' % cls, u) in spans:
                cls_used = cls; blk = body(cls, u); break
        if blk is None:
            print("  %s uid=%s NOT FOUND" % (label, u)); continue
        name = re.search(r'<text>([^<]*)</text>', blk)
        print("== %s uid=%s class=%s text=%s" % (label, u, cls_used, name.group(1) if name else ''))
        for t in re.findall(r'<SL__arrayElement class="term" uid="(\d+)"', blk):
            print("    term %-5s dco=%-18s sigs=%s" % (t, str(termdco.get(t)), term2sig.get(t)))

print("### prims / nodes ###")
show_node(['4079', '3081', '3049', '2968', '2711', '3049', '4920', '4219', '4208'], 'node')
print("\n### CASE 3168 / 306 / 856 ###")
show_node(['3168', '306', '856'], 'case')
print("\n### GA calls ###")
show_node(['2106'], 'call')
print("\n### constants: value dump ###")
for (cls, uid), (a, b) in sorted(spans.items(), key=lambda kv: int(kv[0][1])):
    if cls != 'const':
        continue
    blk = s[a:b]
    val = re.search(r'<ConstValue>(.*?)</ConstValue>', blk, re.S)
    txt = re.search(r'<text>([^<]*)</text>', blk)
    if val:
        print("  const %s value=%r text=%r" % (uid, val.group(1)[:60], txt.group(1) if txt else ''))
print("\n### numDCO (numeric literals) ###")
for m in re.finditer(r'<dco class="numDCO" uid="(\d+)">(.*?)</dco>', s, re.S):
    v = re.search(r'<value>(.*?)</value>', m.group(2), re.S)
    print("  numDCO %s value=%r" % (m.group(1), v.group(1)[:40] if v else None))
print("\n### varDCO / local var refs ###")
for m in re.finditer(r'<dco class="varDCO" uid="(\d+)">(.*?)</dco>', s, re.S):
    print("  varDCO %s %r" % (m.group(1), re.sub(r'\s+', ' ', m.group(2))[:200]))
