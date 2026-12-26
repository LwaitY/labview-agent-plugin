import re, sys, json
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

print("### prim term bounds (y order -> which is x) ###")
for pu in ['3081', '4079', '2968', '2711', '3049']:
    blk = body('prim', pu)
    head = re.search(r'<bounds>([^<]*)</bounds>', blk)
    res = re.search(r'<resID>(\d+)</resID>', blk)
    idx = re.search(r'<primIndex>(\d+)</primIndex>', blk)
    print("prim %s res=%s idx=%s bounds=%s" % (pu, res.group(1) if res else '?', idx.group(1) if idx else '?', head.group(1) if head else '?'))
    for tm in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>', blk, re.S):
        tu, tb = tm.group(1), tm.group(2)
        b = re.search(r'<bounds>([^<]*)</bounds>', tb)
        d = re.search(r'<dco class="([^"]*)"', tb)
        print("   term %-5s dco=%-16s bounds=%s" % (tu, d.group(1) if d else None, b.group(1) if b else '?'))

print("\n### const 5105 raw region ###")
a, b = spans.get(('const', '5105'), (0, 0))
seg = s[a:b]
print(seg[:2500].replace('\n', ' ')[:2500])

print("\n### all const nodes with any digits ###")
for (cls, uid), (x, y) in sorted(spans.items(), key=lambda kv: int(kv[0][1])):
    if cls != 'const':
        continue
    blk = s[x:y]
    print("  const %-6s len=%d :: %s" % (uid, y - x, re.sub(r'\s+', ' ', blk)[:220]))
