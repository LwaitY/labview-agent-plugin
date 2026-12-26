import re, sys

path = sys.argv[1]
txt = open(path, encoding='utf-8', errors='replace').read()

CLS = r'<SL__arrayElement\s+class="%s"\s+uid="(\d+)"'

def spans(cls):
    """return list of (uid, start, end) for elements of given class, depth-aware on SL__arrayElement"""
    out = []
    for m in re.finditer(CLS % cls, txt):
        uid = m.group(1)
        start = m.start()
        depth = 1
        pos = m.end()
        while depth > 0:
            n = re.search(r'</?SL__arrayElement\b[^>]*?(/?)>', txt[pos:])
            if not n:
                break
            seg = n.group(0)
            pos2 = pos + n.end()
            if seg.endswith('/>'):
                pos = pos2
                continue
            if seg.startswith('</'):
                depth -= 1
            else:
                depth += 1
            pos = pos2
        out.append((uid, start, pos))
    return out

sig_spans = spans('signal')
diag_spans = spans('diagram')

sigs = {}
for (uid, s, e) in sig_spans:
    body = txt[s:e]
    terms = re.findall(r'class="term"\s+uid="(\d+)"', body)
    sigs[uid] = terms
print("signals:", len(sigs), " diagrams:", len(diag_spans))

def body_of(uid, sp):
    for (u, s, e) in sp:
        if u == uid:
            return txt[s:e]
    return None

for want in sys.argv[2:]:
    b = body_of(want, diag_spans)
    if b is None:
        print("\ndiag %s NOT FOUND" % want); continue
    terms = re.findall(r'class="term"\s+uid="(\d+)"', b)
    print("\n=== diag#%s : %d term-refs (%d unique) ===" % (want, len(terms), len(set(terms))))
    for t in sorted(set(terms), key=int):
        hit = [su for su, tl in sigs.items() if t in tl]
        print("  term %-5s sigs=%-14s" % (t, ','.join(hit)[:14]))
    # constants
    consts = re.findall(r'class="(?:bDConstDCO|stdNum)"[^>]*uid="(\d+)"', b)
    print("  const nodes:", consts)
