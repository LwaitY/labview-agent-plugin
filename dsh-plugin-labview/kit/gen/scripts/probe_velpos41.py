import re, sys, html

path = sys.argv[1]
txt = open(path, encoding='utf-8', errors='replace').read()

# span helper: match <tag ...> ... </tag> with depth counting for same tag
def spans(tag):
    out = []
    for m in re.finditer(r'<%s\b[^>]*?(/?)>' % tag, txt):
        if m.group(1) == '/':
            continue
        start = m.start()
        depth = 1
        pos = m.end()
        while depth > 0:
            n = re.search(r'<(/?)%s\b[^>]*?(/?)>' % tag, txt[pos:])
            if not n:
                break
            if n.group(2) == '/':
                pos = pos + n.end()
                continue
            if n.group(1) == '/':
                depth -= 1
            else:
                depth += 1
            pos = pos + n.end()
        out.append((start, pos))
    return out

diag_spans = spans('diagram')
print("diagram spans:", len(diag_spans))

# signals
sigs = {}
for m in re.finditer(r'<signal\b[^>]*uid="(\d+)"[^>]*>(.*?)</signal>', txt, re.S):
    uid = m.group(1)
    body = m.group(2)
    terms = re.findall(r'<term\b[^>]*uid="(\d+)"', body)
    sigs[uid] = terms
print("signals:", len(sigs))

def diag_body(uid):
    for m in re.finditer(r'<diagram\b[^>]*uid="%s"[^>]*>' % uid, txt):
        for (s, e) in diag_spans:
            if s <= m.start() < e:
                return txt[s:e]
    return None

for want in sys.argv[2:]:
    body = diag_body(want)
    if body is None:
        print("diag %s not found" % want); continue
    terms = re.findall(r'<term\b[^>]*uid="(\d+)"[^>]*>', body)
    print("\n=== diag#%s : %d terms ===" % (want, len(terms)))
    for t in sorted(set(terms), key=int):
        # find sigs containing this term
        hit = [su for su, tl in sigs.items() if t in tl]
        # dco of this term
        dm = re.search(r'<term\b[^>]*uid="%s".*?<dco\b([^>]*)>' % t, body, re.S)
        d = ''
        if dm:
            d = dm.group(1)
        print("  term %-5s sigs=%-12s %s" % (t, ','.join(hit)[:12], d[:140]))
