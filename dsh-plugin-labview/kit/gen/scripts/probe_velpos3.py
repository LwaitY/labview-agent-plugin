import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

# 1) boolean constant / True text
for pat in [r">True<", r"True", r">布尔<", r"boolDCO"]:
    hits = [m.start() for m in re.finditer(pat, s)]
    out.write("### %s hits=%d\n" % (pat, len(hits)))

hits = [m.start() for m in re.finditer(r"True", s)]
for i in hits[:4]:
    out.write("--- True ctx ---\n" + s[max(0,i-900):i+500].replace("\n"," ") + "\n")

# 2) while loop node
i = s.find('class="whileLoop" uid="260"')
out.write("\n### whileLoop 260 at %d\n" % i)
if i > 0:
    out.write(s[i-200:i+2500].replace("\n"," ") + "\n")
print(out.getvalue()[:14000])
