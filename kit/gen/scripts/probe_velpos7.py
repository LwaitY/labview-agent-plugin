import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

# all signal blocks: termList members
sigs = []
for m in re.finditer(r'<SL__arrayElement class="signal" uid="(\d+)">(.*?)</SL__arrayElement>', s, re.S):
    uid, body = m.group(1), m.group(2)
    terms = re.findall(r'<SL__arrayElement uid="(\d+)" />', body)
    st = re.search(r'<state>(\d+)</state>', body)
    sigs.append((uid, terms, st.group(1) if st else "-"))
out.write("signals=%d\n" % len(sigs))

def refs(t):
    return [sg for sg in sigs if t in sg[1]]

for t in ["308", "303", "4006", "1533", "2932"]:
    out.write("\n### term %s appears in %d signals: %s\n" % (t, len(refs(t)), refs(t)))

# dump full term inventory of the outermost diagram to map consts
out.write("\n### caseSel term 308 dco\n")
i = s.find('uid="308"')
out.write(s[max(0,i-500):i+1500].replace("\n"," ") + "\n")
print(out.getvalue()[:9000])
