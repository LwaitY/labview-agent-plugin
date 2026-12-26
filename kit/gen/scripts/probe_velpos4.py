import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

i = s.find('class="whileLoop" uid="260"')
seg = s[i:i+14000]
# list each term uid + dco class
for m in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>\s*(?=<SL__arrayElement|</termList>)', seg, re.S):
    uid, body = m.group(1), m.group(2)
    cls = re.search(r'<dco class="([^"]+)"', body)
    tid = re.search(r'<typeDesc>([^<]+)</typeDesc>', body)
    flags = re.search(r'<objFlags>(\d+)</objFlags>', body)
    tm = re.search(r'<termList elements="(\d+)"', body)
    out.write("term %s  dco=%s type=%s flags=%s terms=%s\n" % (uid, cls.group(1) if cls else "-", tid.group(1) if tid else "-", flags.group(1) if flags else "-", tm.group(1) if tm else "-"))

# conditional terminal candidates
for key in ["cTerm", "lpCTun", "loopCond", "condTun", "lpC"]:
    out.write("%s hits=%d\n" % (key, len(re.findall(key, s))))
print(out.getvalue())
