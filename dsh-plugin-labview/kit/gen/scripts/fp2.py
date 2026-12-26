import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
sig={}
for m in re.finditer(r'<SL__arrayElement class="signal" uid="(\d+)">(.*?)</SL__arrayElement>',s,re.S):
    mem=re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>',m.group(2))
    if mem: sig[m.group(1)]=mem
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
for dco in sys.argv[2:]:
    b=body("fPTerm",dco) or ""
    m=re.search(r'<dco uid="(\d+)"',b)
    du=m.group(1) if m else dco
    db=body("DCO",du) or body("iUseDCO",du) or ""
    if not db:
        # try generic: find any element with uid=du
        mm=re.search(r'<SL__arrayElement class="([A-Za-z_]+)" uid="%s">'%du,s)
        if mm: db=body(mm.group(1),du); cls=mm.group(1)
    print("fPTerm",dco,"dco",du,"len",len(db))
    for tu in re.findall(r'<SL__arrayElement class="term" uid="(\d+)"',db):
        for sid,mem in sig.items():
            if tu in mem: print("   term",tu,"-> sig",sid,"members",mem)
