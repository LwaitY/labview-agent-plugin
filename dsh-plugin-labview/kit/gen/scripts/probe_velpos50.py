import re, sys, collections

path = sys.argv[1]
txt = open(path, encoding='utf-8', errors='replace').read()

# --- collect all SL__arrayElement nodes with class+uid and spans ---
nodes = []  # (start, end, cls, uid, depth)
stack = []
tok = re.compile(r'<SL__arrayElement\s+class="([A-Za-z_0-9]+)"\s+uid="(\d+)"|</SL__arrayElement>')
for m in tok.finditer(txt):
    if m.group(0).startswith('</'):
        if stack:
            st, cls, uid, dep = stack.pop()
            nodes.append((st, m.end(), cls, uid, dep))
    else:
        stack.append((m.start(), m.group(1), m.group(2), len(stack)))

# innermost owner for a given position: smallest span containing it
def owner(pos):
    best = None
    for (s, e, cls, uid, dep) in nodes:
        if s <= pos < e:
            if best is None or (e - s) < (best[0] - best[1] and 0 or (best[0] - best[1])):
                pass
    # simpler: pick node with max depth start<=pos<end
    cand = [n for n in nodes if n[0] <= pos < n[1]]
    if not cand:
        return ('?', '?', '')
    cand.sort(key=lambda n: n[0] - n[1])  # most negative span first => largest? invert
    c = sorted(cand, key=lambda n: (n[1] - n[0]))[0]
    return (c[2], c[3], '')

# term -> owner node
term_owner = {}
for m in re.finditer(r'<SL__arrayElement\s+class="term"\s+uid="(\d+)"', txt):
    uid = m.group(1)
    term_owner[uid] = owner(m.start())

# signals
sigs = []
for m in re.finditer(r'<SL__arrayElement\s+class="signal"\s+uid="(\d+)"', txt):
    s = m.start(); dep = 1; p = m.end()
    while dep > 0:
        n = re.search(r'</?SL__arrayElement\b[^>]*?(/?)>', txt[p:])
        if not n: break
        g = n.group(0); p2 = p + n.end()
        if g.endswith('/>'): p = p2; continue
        dep += -1 if g.startswith('</') else 1
        p = p2
    body = txt[s:p]
    terms = re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>', body)
    sigs.append((m.group(1), terms))

def label_of(cls, uid):
    for (s, e, c, u, d) in nodes:
        if c == cls and u == uid:
            body = txt[s:e]
            tx = re.findall(r'<text>([^<]*)</text>', body)
            return tx[0] if tx else ''
    return ''

def desc(t):
    c, u, _ = term_owner.get(t, ('?', '?', ''))
    lb = label_of(c, u)
    return "%s#%s%s" % (c, u, ('[' + lb[:40] + ']') if lb else '')

want = sys.argv[2:]
print("total signals:", len(sigs), " nodes:", len(nodes))
for (su, tl) in sigs:
    if want and su not in want:
        continue
    print("\nsig %s:" % su)
    for t in tl:
        print("   term %-6s -> %s" % (t, desc(t)))
