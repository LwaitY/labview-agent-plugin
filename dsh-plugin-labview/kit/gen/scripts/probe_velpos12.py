import re
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
tag_re = re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack = []
spans = {}
order = []
for m in tag_re.finditer(s):
    if m.group(0) == '</SL__arrayElement>':
        if stack:
            cls, uid, start = stack.pop()
            spans[(cls, uid)] = (start, m.start())
        continue
    attrs = m.group(1)
    cm = re.search(r'class="([^"]*)"', attrs); um = re.search(r'uid="(\d+)"', attrs)
    if m.group(2) == '/':
        continue
    stack.append((cm.group(1) if cm else '', um.group(1) if um else '', m.end()))

def body(cls, uid):
    a, b = spans[(cls, uid)]
    return s[a:b]

# signals for reference
sig = re.findall(r'<signal uid="(\d+)".*?<termList elements="\d+">(.*?)</termList>', s, re.S)
sigs = {}
for uid, tl in sig:
    sigs[uid] = re.findall(r'<SL__arrayElement uid="(\d+)"', tl)

states = ["406","477","542","610","678","749","772","1084","1107"]
print("=== per-case constants and terminal refs ===")
for i, d in enumerate(states):
    b = body("diag", d)
    consts = re.findall(r'<bDConstDCO uid="(\d+)">.*?<ConstValue>(.*?)</ConstValue>', b, re.S)
    nums = re.findall(r'class="stdNum" uid="(\d+)">\s*<objFlags>\d+</objFlags>\s*<dco class="numLabel"[^>]*/>\s*<value>(.*?)</value>', b, re.S)
    # relative offsets: constants ordered by position inside diagram body
    pos = [(m.start(), m.group(1), m.group(2)) for m in re.finditer(r'<bDConstDCO uid="(\d+)">.*?<ConstValue>(.*?)</ConstValue>', b, re.S)]
    nums2 = [(m.start(), m.group(1), m.group(2)) for m in re.finditer(r'<value>([^<]*)</value>', b)]
    print("case %d diag %s: ConstValue=%s" % (i, d, consts))
    print("           values=%s" % (nums2[:8],))

print()
print("=== strings in each case (to find extFunc-ish text) ===")
for i, d in enumerate(states):
    b = body("diag", d)
    tx = re.findall(r'<text>(.*?)</text>', b, re.S)
    print("case %d: texts=%s" % (i, [t.strip() for t in tx][:8]))
