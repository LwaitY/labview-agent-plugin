import re, sys
path = sys.argv[1]; want = sys.argv[2]
txt = open(path, encoding='utf-8', errors='replace').read()

# locate diag block
m = re.search(r'<SL__arrayElement\s+class="diag"\s+uid="%s"' % want, txt)
start = m.start(); depth=1; pos=m.end()
while depth>0:
    n = re.search(r'</?SL__arrayElement\b[^>]*?(/?)>', txt[pos:])
    if not n: break
    seg=n.group(0); p2=pos+n.end()
    if seg.endswith('/>'): pos=p2; continue
    if seg.startswith('</'): depth-=1
    else: depth+=1
    pos=p2
block = txt[start:pos]

# depth-aware node listing
toks = re.finditer(r'<SL__arrayElement\s+class="([A-Za-z_0-9]+)"\s+uid="(\d+)"|</SL__arrayElement>', block)
stack=[]; nodes=[]
for t in toks:
    if t.group(0).startswith('</'):
        if stack:
            d,u,s = stack.pop()
            if d<=2: nodes.append((d,u,s,t.start()))
    else:
        stack.append((len(stack), t.group(2), t.group(1)))
for (d,u,s,e) in nodes:
    body = block[s:e]
    terms = re.findall(r'class="term"\s+uid="(\d+)"', body)
    # only direct-ish terms: those not inside a deeper node -> approximate by taking terms before first nested node
    first_nested = re.search(r'<SL__arrayElement\s+class="(?!term)[A-Za-z_0-9]+"', body[body.find('>')+1:])
    cut = first_nested.start() if first_nested else len(body)
    direct = re.findall(r'class="term"\s+uid="(\d+)"', body[:cut])
    cv = re.search(r'<ConstValue>([0-9A-Fa-f]*)</ConstValue>', body)
    print("%s%-8s uid=%-6s own_terms=%-30s const=%s" % ('  '*d, s, u, ','.join(direct)[:30], cv.group(1) if cv else ''))
