import re, sys
path = sys.argv[1]; want = sys.argv[2]
txt = open(path, encoding='utf-8', errors='replace').read()

m = re.search(r'<SL__arrayElement\s+class="diag"\s+uid="%s"' % want, txt)
start = m.start(); depth = 1; pos = m.end()
while depth > 0:
    n = re.search(r'</?SL__arrayElement\b[^>]*?(/?)>', txt[pos:])
    if not n: break
    seg = n.group(0); p2 = pos + n.end()
    if seg.endswith('/>'): pos = p2; continue
    if seg.startswith('</'): depth -= 1
    else: depth += 1
    pos = p2
block = txt[start:pos]

toks = re.finditer(r'<SL__arrayElement\s+class="([A-Za-z_0-9]+)"\s+uid="(\d+)"|</SL__arrayElement>', block)
stack = []
nodes = []
for t in toks:
    if t.group(0).startswith('</'):
        if stack:
            d, u, s, st = stack.pop()
            nodes.append((d, u, s, st, t.start()))
    else:
        stack.append((len(stack), t.group(2), t.group(1), t.start()))

for (d, u, s, st, en) in sorted(nodes, key=lambda x: x[3]):
    if d > 3:
        continue
    body = block[st:en]
    hdr_end = body.find('>') + 1
    rest = body[hdr_end:]
    first_nested = re.search(r'<SL__arrayElement\s+class="(?!term)[A-Za-z_0-9]+"', rest)
    cut = hdr_end + (first_nested.start() if first_nested else len(rest))
    direct = re.findall(r'class="term"\s+uid="(\d+)"', body[:cut])
    cv = re.search(r'<ConstValue>([0-9A-Fa-f]*)</ConstValue>', body)
    txts = re.findall(r'<text>([^<]*)</text>', body)
    print("%s%-10s uid=%-6s terms=%-34s const=%-20s text=%s" % (
        '  ' * d, s, u, ','.join(direct)[:34], cv.group(1) if cv else '', txts[:3]))
