import re, sys

path = sys.argv[1]
txt = open(path, encoding='utf-8', errors='replace').read()

def spans(cls):
    out = []
    for m in re.finditer(r'<SL__arrayElement\s+class="%s"\s+uid="(\d+)"' % cls, txt):
        uid = m.group(1); start = m.start(); depth = 1; pos = m.end()
        while depth > 0:
            n = re.search(r'</?SL__arrayElement\b[^>]*?(/?)>', txt[pos:])
            if not n: break
            seg = n.group(0); pos2 = pos + n.end()
            if seg.endswith('/>'):
                pos = pos2; continue
            if seg.startswith('</'): depth -= 1
            else: depth += 1
            pos = pos2
        out.append((uid, start, pos))
    return out

diags = {u: txt[s:e] for (u, s, e) in spans('diag')}
sigs = {}
for (u, s, e) in spans('signal'):
    sigs[u] = re.findall(r'class="term"\s+uid="(\d+)"', txt[s:e])

def gbk(hexs):
    try:
        return bytes.fromhex(hexs).decode('gbk', 'replace')
    except Exception:
        return ''

# direct children only: iterate top-level SL__arrayElement inside a diag body
def children(body):
    res = []
    depth = 0
    for m in re.finditer(r'<SL__arrayElement\s+class="([a-zA-Z_0-9]+)"\s+uid="(\d+)"|</SL__arrayElement>', body):
        if m.group(0).startswith('</'):
            depth -= 1
        else:
            if depth == 0:
                res.append((m.group(1), m.group(2), m.start()))
            depth += 1
    return res

# map each diag to its enclosing select case index handled by caller (we just print children)
for want in sys.argv[2:]:
    body = diags.get(want)
    if body is None:
        print("\ndiag#%s NOT FOUND" % want); continue
    print("\n=== diag#%s ===" % want)
    terms = re.findall(r'class="term"\s+uid="(\d+)"', body)
    for t in sorted(set(terms), key=int):
        hit = [su for su, tl in sigs.items() if t in tl]
        print("   term %-5s sigs=%s" % (t, ','.join(hit)))
    for (cls, uid, pos) in children(body):
        seg = body[pos:pos+3000]
        cv = re.search(r'class="bDConstDCO"[^>]*uid="\d+".*?<ConstValue>([0-9A-Fa-f]*)</ConstValue>', seg, re.S)
        val = ''
        if cv:
            h = cv.group(1)
            val = 'ConstValue=%s' % h
            if len(h) % 2 == 0 and len(h) <= 40:
                val += '  gbk=%r' % gbk(h)
        lab = re.findall(r'<text>([^<]*)</text>', seg[:2500])
        print("   node %-12s uid=%-6s %s   labels=%s" % (cls, uid, val, lab[:3]))
