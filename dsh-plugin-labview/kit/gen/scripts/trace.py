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
owner={}
for cls in ("iUse","prim","aBuild","fPTerm","bDConstDCO","localVarDCO","select","node","sRN","whileLoop","diag","iUseDCO","eventStruct","flatSequence","sequenceFrame"):
    for m in re.finditer(r'<SL__arrayElement class="%s" uid="(\d+)">'%cls,s):
        uid=m.group(1); b=body(cls,uid)
        for t in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',b,re.S):
            tu=t.group(1)
            if tu in owner: continue
            tb=re.search(r'<termBounds>([^<]*)</termBounds>',t.group(2))
            c=re.search(r'<ConstValue>([^<]*)</ConstValue>',t.group(2))
            owner[tu]=(cls,uid,tb.group(1) if tb else "", c.group(1) if c else None)
def describe(tu,depth,maxd,seen):
    o=owner.get(tu)
    if not o: return "term#"+tu
    cls,uid,tb,c=o
    tag="%s#%s"%(cls,uid)
    if cls=="bDConstDCO": return tag+"("+str(c)+")"
    if cls=="fPTerm":
        lab=""
        m=re.search(r'<SL__arrayElement class="fPTerm" uid="%s">(.*?)</SL__arrayElement>'%uid,s,re.S)
        return "FP:"+uid
    if depth>=maxd or uid in seen: return tag
    seen=seen|{uid}
    b=body(cls,uid)
    ins=[]
    for t in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',b,re.S):
        tu2=t.group(1)
        sg=term2sig.get(tu2,[])
        tb2=re.search(r'<termBounds>([^<]*)</termBounds>',t.group(2))
        for sid in sg:
            for m2 in sig[sid]:
                if m2==tu2: continue
                o2=owner.get(m2)
                # only inputs (not from self)
                if o2 and o2[1]==uid and o2[0]==cls: continue
                ins.append("  "*depth+"<- "+describe(m2,depth+1,maxd,seen))
    return tag+"("+tb+")"+"\n"+"\n".join(ins)
for sid in sys.argv[2:]:
    print("=== sig",sid,"===")
    for t in sig.get(sid,[]):
        o=owner.get(t)
        print("  member",t,o[:2] if o else None)
    for t in sig.get(sid,[]):
        o=owner.get(t)
        if o and not (o[0]=="iUse" and o[1]=="1569"):
            pass
print()
for tu in sys.argv[2:]:
    pass
