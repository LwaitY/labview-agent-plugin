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
        # self-closing: record nothing but remember class
        continue
    stack.append((cm.group(1) if cm else '', um.group(1) if um else '', m.end()))

def body(cls, uid):
    a, b = spans.get((cls, uid), (0, 0)); return s[a:b]

# signals
sigs = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'signal':
        continue
    blk = s[a:b]
    terms = re.findall(r'<SL__arrayElement uid="(\d+)" />', blk)
    state = re.search(r'<state>(\d+)</state>', blk)
    sigs[uid] = (terms, state.group(1) if state else '?')

term2sig = {}
for uid, (terms, st) in sigs.items():
    for t in terms:
        term2sig.setdefault(t, []).append(uid)

print("signals:", len(sigs))

# case selectors
for m in re.finditer(r'<SL__arrayElement class="select" uid="(\d+)">', s):
    uid = m.group(1)
    blk = body('select', uid)
    cs = re.search(r'<dco class="caseSel" uid="(\d+)">\s*<termList elements="\d+">(.*?)</termList>', blk, re.S)
    if not cs:
        print("select %s: no caseSel" % uid); continue
    tl = re.findall(r'<SL__arrayElement uid="(\d+)"', cs.group(2))
    sel_term = tl[-1] if tl else None
    diags = [u for (c, u) in spans if c == 'diag' and spans[(c, u)][0] > spans[('select', uid)][0] and spans[(c, u)][1] < spans[('select', uid)][1]]
    diags.sort(key=lambda u: spans[('diag', u)][0])
    print("select %s: caseSelDCO=%s sel_term=%s in_signal=%s diags=%s" % (
        uid, cs.group(1), sel_term, term2sig.get(sel_term), diags[:12]))

# while loop stop terminal
for m in re.finditer(r'<SL__arrayElement class="lTst" uid="(\d+)">', s):
    uid = m.group(1)
    blk = body('lTst', uid)
    terms = re.findall(r'<SL__arrayElement uid="(\d+)"', re.search(r'<termList elements="\d+">(.*?)</termList>', blk, re.S).group(1)) if '<termList' in blk else []
    print("lTst %s terms=%s sigs=%s" % (uid, terms, [term2sig.get(t) for t in terms]))
