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
NODECLS=("iUse","prim","aBuild","fPTerm","bDConstDCO","localVarDCO","select","node","sRN","whileLoop","diag","eventStruct","flatSequence","sequenceFrame","iUseDCO","lpTun","selTun","caseSel","tunnel","DCO")
owner={}
for cls in NODECLS:
    for m in re.finditer(r'<SL__arrayElement class="%s" uid="(\d+)">'%cls,s):
        uid=m.group(1); b=body(cls,uid)
        for t in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',b,re.S):
            tu=t.group(1)
            if tu in owner: continue
            tb=re.search(r'<termBounds>([^<]*)</termBounds>',t.group(2))
            pi=re.search(r'<paramIdx>(\d+)</paramIdx>',t.group(2))
            c=re.search(r'<ConstValue>([^<]*)</ConstValue>',t.group(2))
            owner[tu]=(cls,uid,tb.group(1) if tb else "",pi.group(1) if pi else "-",c.group(1) if c else None)
for sid in sys.argv[2:]:
    print("=== sig",sid)
    for m in sig.get(sid,[]):
        o=owner.get(m)
        if o:
            cls,uid,tb,pi,c=o
            print("   %s#%s.p%s b=%s%s"%(cls,uid,pi,tb,("  const="+str(c)) if c else ""))
            if cls=="bDConstDCO":
                b=body(cls,uid)
                print("      body:", re.sub(r"\s+"," ",b)[:400])
        else:
            print("   term#%s (no owner)"%m)
