import re, sys

path = sys.argv[1]
txt = open(path, encoding='utf-8', errors='replace').read()

SKIP = ('term', 'signal', 'label', 'Image', 'cosm', 'multiCosm', 'annex', 'textHair', 'fontRun',
        'parm', 'SelectorRange', 'propItem', 'propItemInfo', 'nmxDCO')

nodes = []
stack = []
tok = re.compile(r'<SL__arrayElement\s+class="([A-Za-z_0-9]+)"\s+uid="(\d+)"|</SL__arrayElement>')
for m in tok.finditer(txt):
    if m.group(0).startswith('</'):
        if stack:
            st, cls, uid, dep = stack.pop()
            nodes.append((st, m.end(), cls, uid, dep))
    else:
        stack.append((m.start(), m.group(1), m.group(2), len(stack)))

container = [n for n in nodes if n[2] not in SKIP]

def chain(pos):
    """all containers containing pos, outermost -> innermost"""
    c = [n for n in container if n[0] <= pos < n[1]]
    c.sort(key=lambda n: n[0] - n[1], reverse=True)  # largest span first
    return ["%s#%s" % (n[2], n[3]) for n in c]

def label_of(cls, uid):
    for (s, e, c, u, d) in nodes:
        if c == cls and u == uid:
            tx = re.findall(r'<text>([^<]*)</text>', txt[s:e])
            return tx[0] if tx else ''
    return ''

term_pos = {}
for m in re.finditer(r'<SL__arrayElement\s+class="term"\s+uid="(\d+)"', txt):
    term_pos.setdefault(m.group(1), []).append(m.start())

def desc(t):
    ps = term_pos.get(t, [])
    if not ps:
        return '?'
    out = []
    for p in ps[:2]:
        ch = chain(p)
        out.append(' < '.join(ch[-3:]))
    return ' ;; '.join(out)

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
    sigs.append((m.group(1), re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>', body)))

print("signals:", len(sigs))
want = set(sys.argv[2:])
for (su, tl) in sigs:
    if want and su not in want:
        continue
    print("\nsig %s:" % su)
    for t in tl:
        print("   term %-6s : %s" % (t, desc(t)))
