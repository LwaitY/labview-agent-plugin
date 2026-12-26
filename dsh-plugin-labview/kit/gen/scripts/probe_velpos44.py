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
            if seg.endswith('/>'): pos = pos2; continue
            if seg.startswith('</'): depth -= 1
            else: depth += 1
            pos = pos2
        out.append((uid, start, pos))
    return out
sigs = {}
for (u, s, e) in spans('signal'):
    body = txt[s:e]
    sigs[u] = re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>', body)
diags = {u: txt[s:e] for (u, s, e) in spans('diag')}
print("signals:", len(sigs), "diags:", len(diags))
for want in sys.argv[2:]:
    body = diags.get(want)
    if body is None:
        print("\ndiag#%s NOT FOUND" % want); continue
    terms = re.findall(r'class="term"\s+uid="(\d+)"', body)
    print("\n=== diag#%s : %d unique terms ===" % (want, len(set(terms))))
    for t in sorted(set(terms), key=int):
        hit = [su for su, tl in sigs.items() if t in tl]
        print("   term %-5s sigs=%s" % (t, ','.join(hit)))
