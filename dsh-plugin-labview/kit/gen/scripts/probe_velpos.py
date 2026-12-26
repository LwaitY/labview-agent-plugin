import re, sys, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

# 1) event structure info
for m in re.finditer(r"eventStruct", s):
    i = m.start()
    out.write("### eventStruct ctx\n" + s[max(0,i-1500):i+400].replace("\n"," ") + "\n" + "-"*70 + "\n")
    break

# 2) unknown prims raw context
for tag in ["1058", "1074", "1110", "1104", "1053"]:
    idxs = [m.start() for m in re.finditer(r'resID="'+tag+r'"', s)]
    out.write("### resID %s hits %d\n" % (tag, len(idxs)))
    for i in idxs[:1]:
        out.write(s[max(0,i-500):i+500].replace("\n"," ") + "\n" + "-"*70 + "\n")

print(out.getvalue()[:12000])
