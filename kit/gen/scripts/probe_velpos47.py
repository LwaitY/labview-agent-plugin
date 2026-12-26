import re, sys
path=sys.argv[1]; want=sys.argv[2]
txt=open(path,encoding='utf-8',errors='replace').read()
m=re.search(r'<SL__arrayElement\s+class="iUse"\s+uid="%s"' % want, txt)
s=m.start(); d=1; p=m.end()
while d>0:
    n=re.search(r'</?SL__arrayElement\b[^>]*?(/?)>', txt[p:])
    if not n: break
    g=n.group(0); p2=p+n.end()
    if g.endswith('/>'): p=p2; continue
    d += -1 if g.startswith('</') else 1
    p=p2
b=txt[s:p]
print("=== iUse#%s raw (first 4000) ===" % want)
print(b[:4000])
