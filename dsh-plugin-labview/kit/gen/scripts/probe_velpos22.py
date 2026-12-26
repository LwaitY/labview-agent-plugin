import re, sys
p = sys.argv[1] if len(sys.argv) > 1 else r"D:\labviewAI\gen\extract\velpos2\main_BDHb.xml"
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

def show_term(uid):
    a, b = spans.get(('term', uid), (None, None))
    if a is None:
        print(" term %s: NOT a term element" % uid); return
    blk = s[a:b]
    dco = re.search(r'<dco class="([^"]*)" uid="(\d+)">', blk)
    tun = re.findall(r'<SL__arrayElement uid="(\d+)"', blk)
    bnds = re.search(r'<termBounds>([^<]*)</termBounds>', blk)
    print(" term %s dco=%s subterms=%s bounds=%s" % (uid, dco.groups() if dco else None, tun[:6], bnds.group(1) if bnds else None))

print("=== terminal types ===")
for t in ["1420", "1232", "1353", "308", "2197", "2292", "1511", "1115"]:
    show_term(t)

print("\n=== all diag-level non-term nodes in diag#294 ===")
a, b = spans[('diag', '294')]
blk = s[a:b]
for m in re.finditer(r'<SL__arrayElement class="(\w+)" uid="(\d+)">', blk):
    print(" ", m.group(1), m.group(2))

print("\n=== control terminals (fPTerm/ctrlTerm) ===")
for (cls, uid), (a, b) in sorted(spans.items(), key=lambda kv: kv[1][0]):
    if cls in ('fPTerm',):
        blk = s[a:b]
        name = re.search(r'<name>(.*?)</name>', blk, re.S)
        txt = re.findall(r'<text>(.*?)</text>', blk, re.S)
        print(" fPTerm %s name=%r texts=%s" % (uid, name.group(1).strip() if name else None, [t.strip() for t in txt][:3]))
