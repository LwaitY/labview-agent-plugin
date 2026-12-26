import re
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()

# locate each select's span using simple depth walk (verified working in probe_velpos10)
tag_re = re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack = []
spans = {}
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

for uid in ["306", "2239", "1113"]:
    a, b = spans[('select', uid)]
    body = s[a:b]
    ranges = re.findall(r'<SelectorRange>.*?<start>(-?\d+)</start>.*?</SelectorRange>', body, re.S)
    ranges2 = re.findall(r'<start>(-?\d+)</start>', body)
    diags = re.findall(r'<SL__arrayElement class="diag" uid="(\d+)">', body)
    # only top-level diags: recompute by depth
    print("select %s: starts=%s all_starts=%s diags=%s" % (uid, ranges, ranges2[:20], diags))
