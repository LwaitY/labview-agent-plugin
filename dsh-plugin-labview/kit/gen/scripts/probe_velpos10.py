import re, io, json
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()

tag_re = re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack = []
elems = {}   # (class,uid) -> (start_open_end, end_start, parent)
for m in tag_re.finditer(s):
    if m.group(0) == '</SL__arrayElement>':
        if stack:
            cls, uid, start = stack.pop()
            elems[(cls, uid)] = (start, m.start(), stack[-1][0:2] if stack else None)
        continue
    attrs = m.group(1)
    cm = re.search(r'class="([^"]*)"', attrs)
    um = re.search(r'uid="(\d+)"', attrs)
    cls = cm.group(1) if cm else ''
    uid = um.group(1) if um else ''
    if m.group(2) == '/':
        continue
    stack.append((cls, uid, m.end()))

out = io.StringIO()
def show(cls, uid):
    k = (cls, uid)
    if k not in elems:
        out.write("### %s %s MISSING\n" % (cls, uid)); return
    start, end, parent = elems[k]
    kids = [ (c,u) for (c,u),(a,b,par) in elems.items() if par == k ]
    kids.sort(key=lambda t: elems[t][0])
    out.write("### %s %s parent=%s span=%d\n" % (cls, uid, parent, end-start))
    out.write("  direct kids: %s\n" % (kids[:20],))
    # labels inside (selString elements that are descendants)
    labels = [(u, re.sub(r'\s+',' ', s[a:b])[:60]) for (c,u),(a,b,par) in elems.items()
              if c=='selString' and par==k]
    labels.sort(key=lambda t: elems[('selString', t[0])][0])
    out.write("  selStrings: %s\n" % (labels,))
    diags = [u for (c,u) in kids if c=='diag']
    out.write("  child diags: %s\n" % (diags,))

for cu in [("select","306"),("select","2239"),("select","1113"),("eventStruct","2934")]:
    show(*cu)

out.write("\nselString classes: %d\n" % sum(1 for (c,u) in elems if c=='selString'))
for (c,u),(a,b,par) in sorted(elems.items(), key=lambda kv: kv[1][0]):
    if c == 'selString':
        txt = re.search(r'<text>(.*?)</text>', s[a:b], re.S)
        out.write("  selString uid=%s parent=%s text=%r\n" % (u, par, txt.group(1) if txt else None))
print(out.getvalue()[:5000])
