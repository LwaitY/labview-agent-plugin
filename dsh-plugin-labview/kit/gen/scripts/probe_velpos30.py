import re, sys
p = sys.argv[1]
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

print("=== EventSpec ===")
for m in re.finditer(r'<EventSpec>(.*?)</EventSpec>', s, re.S):
    print("  ", re.sub(r'\s+', ' ', m.group(1))[:300])

print("\n=== eventStruct terminals ===")
for m in re.finditer(r'<SL__arrayElement class="eventStruct" uid="(\d+)">', s):
    uid = m.group(1)
    blk = body('eventStruct', uid)
    terms = re.findall(r'<SL__arrayElement class="term" uid="(\d+)">', blk)
    for t in terms:
        tb = body('term', t)
        dco = re.search(r'<dco class="([^"]*)" uid="(\d+)"', tb)
        print("  eventStruct %s term %s dco=%s" % (uid, t, dco.groups() if dco else None))

print("\n=== signals mentioning interesting terms ===")
sigs = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'signal':
        continue
    sigs[uid] = re.findall(r'<SL__arrayElement uid="(\d+)" />', s[a:b])
term2sig = {}
for uid, terms in sigs.items():
    for t in terms:
        term2sig.setdefault(t, []).append(uid)
for t in ["308", "3201", "3863", "5231", "3206", "4108"]:
    print(" term %s sigs=%s" % (t, term2sig.get(t)))

print("\n=== all signals ===")
for uid in sorted(sigs, key=lambda x: int(x)):
    print("  sig %s: %s" % (uid, " -> ".join(sigs[uid])))
