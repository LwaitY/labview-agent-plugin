import re
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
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

print("=== all bDConstDCO with ConstValue ===")
for m in re.finditer(r'<SL__arrayElement class="bDConstDCO" uid="(\d+)">(.*?)</SL__arrayElement>', s, re.S):
    uid, b = m.group(1), m.group(2)
    cv = re.search(r'<ConstValue>(.*?)</ConstValue>', b, re.S)
    print(" uid=%s ConstValue=%r" % (uid, cv.group(1).strip() if cv else None))

print("\n=== tunnnel/selTun inner terms in CASE#306 ===")
for t in ["320","332","344","356","368","392"]:
    a,b = spans.get(("term", t), (0,0))
    print(" term %s: %s" % (t, re.sub(r'\s+',' ', s[a:b])[:200]))

print("\n=== loop shift-register signals ===")
for m in re.finditer(r'<signal uid="(\d+)"(.*?)</signal>', s, re.S):
    uid, b = m.group(1), m.group(2)
    terms = re.findall(r'<SL__arrayElement uid="(\d+)"', b)
    st = re.search(r'<state>(\d+)</state>', b)
    print(" sig %s state=%s terms=%s" % (uid, st.group(1) if st else '?', terms))
