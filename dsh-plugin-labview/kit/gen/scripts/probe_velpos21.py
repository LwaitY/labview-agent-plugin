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

def body(cls, uid):
    a, b = spans.get((cls, uid), (0, 0)); return s[a:b]

sigs = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'signal':
        continue
    blk = s[a:b]
    sigs[uid] = re.findall(r'<SL__arrayElement uid="(\d+)" />', blk)

term2sig = {}
for uid, terms in sigs.items():
    for t in terms:
        term2sig.setdefault(t, []).append(uid)

print("=== signal lists for interesting terms ===")
for t in ["1441", "1357", "1232", "308", "2310", "194", "1115"]:
    print("term %s -> sigs %s" % (t, term2sig.get(t)))

for sid in ["1441", "1357", "2310", "194"]:
    print("signal %s terms=%s" % (sid, sigs.get(sid)))

print("\n=== who owns each term (class of parent dco) ===")
def owner(term_uid):
    best = None
    for (cls, uid), (a, b) in spans.items():
        if cls in ('signal', 'signalList', '', 'diag', 'select', 'whileLoop', 'eventStruct', 'flatSequence'):
            continue
        blk = s[a:b]
        if ('uid="%s"' % term_uid) in blk[:400]:
            if best is None or (b - a) < best[2]:
                best = (cls, uid, b - a)
    return best
for t in ["1232", "308", "2292", "1115", "1441", "1357"]:
    print(" term %s owner=%s" % (t, owner(t)))

print("\n=== loop terminals / shift registers ===")
for (cls, uid), (a, b) in sorted(spans.items(), key=lambda kv: kv[1][0]):
    if cls in ('lTst', 'lCnt', 'loopTun', 'selTun', 'tunnel', 'lSR', 'inpQ', 'outpQ'):
        blk = s[a:b]
        print(" %s %s %s" % (cls, uid, re.sub(r'\s+', ' ', blk)[:120]))
