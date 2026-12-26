import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

for key in ['class="lTst"', 'class="stdBool"', 'class="eventTimeOut"', 'class="EventSpec"', 'class="lCnt"']:
    i = s.find(key)
    out.write("### %s at %d\n" % (key, i))
    if i > 0:
        out.write(s[max(0,i-800):i+900].replace("\n"," ") + "\n" + "-"*70 + "\n")

# signal table head
i = s.find('class="signal"')
out.write("\n### signals sample\n" + s[max(0,i-600):i+900].replace("\n"," ") + "\n")
print(out.getvalue()[:16000])
