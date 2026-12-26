import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

# find bDConstDCO uid=1515 fully
i = s.find('<dco class="bDConstDCO" uid="1515">')
out.write("### const 1515\n" + s[i:i+3000].replace("\n"," ") + "\n" + "="*70 + "\n")

# is term 303 / 4006 / 4005 in signals?
for t in ["303", "4006", "4005", "4122"]:
    hits = [m.start() for m in re.finditer(r'uid="'+t+r'" />', s)]
    out.write("### term uid=%s refs=%d\n" % (t, len(hits)))
    for h in hits:
        out.write("   ctx: " + s[max(0,h-160):h+40].replace("\n"," ") + "\n")
print(out.getvalue()[:9000])
