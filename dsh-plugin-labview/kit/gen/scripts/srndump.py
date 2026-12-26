import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
sig={}
for m in re.finditer(r'<SL__arrayElement class="signal" uid="(\d+)">(.*?)</SL__arrayElement>',s,re.S):
    mem=re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>',m.group(2))
    if mem: sig[m.group(1)]=mem
term2sig={}
for k,v in sig.items():
    for t in v: term2sig.setdefault(t,[]).append(k)
def body(cls,uid):
    m=re.search(r'<SL__arrayElement class="%s" uid="%s">'%(cls,uid),s)
    if not m: return ""
    start=m.end(); depth=1
    pat=re.compile(r'<SL__arrayElement\b[^>]*?(/?)>|</SL__arrayElement>')
    for t in pat.finditer(s,start):
        if t.group(0)=='</SL__arrayElement>':
            depth-=1
            if depth==0: return s[start:t.start()]
        elif t.group(1)!='/': depth+=1
    return ""
cls,uid=sys.argv[2].split(":")
b=body(cls,uid)
print("### %s#%s  len=%d"%(cls,uid,len(b)))
for t in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',b,re.S):
    tu=t.group(1); inner=t.group(2)
    of=re.search(r'<objFlags>(\d+)</objFlags>',inner)
    tb=re.search(r'<termBounds>([^<]*)</termBounds>',inner)
    dco=re.search(r'<dco class="([A-Za-z_]+)" uid="(\d+)"',inner)
    pi=re.search(r'<paramIdx>(\d+)</paramIdx>',inner)
    sg=term2sig.get(tu,[])
    print("  t%-6s obj=%-10s b=%-20s dco=%s p=%s sig=%s"%(tu, of.group(1) if of else "-", tb.group(1) if tb else "-", (dco.group(1)+"#"+dco.group(2)) if dco else "-", pi.group(1) if pi else "-", ",".join(sg) if sg else "-"))
