import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

def ctx(pat, before=200, after=1200, limit=3, label=""):
    hits = [m.start() for m in re.finditer(pat, s)]
    out.write("### %s  hits=%d\n" % (label or pat, len(hits)))
    for i in hits[:limit]:
        out.write(s[max(0,i-before):i+after].replace("\n"," ") + "\n" + "-"*70 + "\n")

ctx(r"class=\"prim\" uid=\"3502\"", 60, 900, 1, "prim 3502 (1058/35)")
ctx(r"class=\"prim\" uid=\"3555\"", 60, 900, 1, "prim 3555 (1074/107)")
ctx(r"class=\"prim\" uid=\"171\"", 60, 900, 1, "prim 171 (1053/106 Divide)")
ctx(r"class=\"prim\" uid=\"2185\"", 60, 900, 1, "prim 2185 (1110/113 Greater?)")
ctx(r"<objFlags>10<\/objFlags>", 60, 300, 1, "sample")

# event spec text
hits = [m.start() for m in re.finditer(r"值改变", s)]
out.write("### 值改变 hits=%d\n" % len(hits))
for i in hits[:2]:
    out.write(s[max(0,i-1500):i+900].replace("\n"," ") + "\n" + "-"*70 + "\n")

# timeout
ctx(r"timeout", 400, 400, 3, "timeout")
print(out.getvalue()[:20000])
