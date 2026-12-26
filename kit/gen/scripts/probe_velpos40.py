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

# signals
term2sig = {}; sigs = {}
for (cls, uid), (a, b) in spans.items():
    if cls != 'signal':
        continue
    tl = re.findall(r'<SL__arrayElement uid="(\d+)" />', s[a:b])
    sigs[uid] = tl
    for t in tl:
        term2sig.setdefault(t, []).append(uid)

print("timeout term 5121 in signals:", term2sig.get('5121'))
print("eventStruct selTun terms:", [t for t in term2sig if t in
      ('5184','5198','5212','5226','5239','5253','5267','4172','4165')])
for t in ('5184','5198','5212','5226','5239','5253','5267','4172','4165'):
    print("  term %s -> sigs %s" % (t, term2sig.get(t)))

print("\n### CASE#306 branch constants ###")
branches = [('406','0 打开板卡'),('477','1 Reset'),('542','2 AxisOn'),('610','3 PrfJog'),
            ('678','4 SetJogPrm'),('749','5 空'),('772','6 速度启动'),('1084','7 ?')]
for d, name in branches:
    blk = body('diag', d)
    consts = []
    for m in re.finditer(r'<ConstValue>([0-9A-Fa-f]+)</ConstValue>', blk):
        consts.append(m.group(1))
    labels = re.findall(r'<text>"([^"]*)"</text>', blk)
    calls = re.findall(r'class="iUse"[^>]*>\s*(?:.*?)<text>([^<]*)</text>', blk)
    print("case %s: consts=%s labels=%s" % (name, consts, labels[:6]))

print("\n### all ConstValue in whole diagram with nearby uid ###")
for m in re.finditer(r'<dco class="bDConstDCO" uid="(\d+)">', s):
    uid = m.group(1)
    seg = s[m.start(): m.start() + 6000]
    cv = re.search(r'<ConstValue>([0-9A-Fa-f]+)</ConstValue>', seg)
    if cv:
        print("  bDConstDCO %s value=%s" % (uid, cv.group(1)))
