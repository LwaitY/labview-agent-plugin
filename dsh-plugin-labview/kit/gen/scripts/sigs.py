import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
sig={}
for m in re.finditer(r'<SL__arrayElement class="signal" uid="(\d+)">(.*?)</SL__arrayElement>',s,re.S):
    mem=re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>',m.group(2))
    if mem: sig[m.group(1)]=mem
# map term uid -> owner node (class,uid) and paramIdx
owner={}
for m in re.finditer(r'<SL__arrayElement class="(iUse|prim|aBuild|fPTerm|bDConstDCO|localVarDCO)" uid="(\d+)">',s):
    pass
def all_nodes():
    for m in re.finditer(r'<SL__arrayElement class="([A-Za-z_]+)" uid="(\d+)">',s):
        yield m.group(1),m.group(2),m.start(),m.end()
nodes=list(all_nodes())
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
terms={}
for cls,uid,st,en in nodes:
    pass
for cls in ("iUse","prim","aBuild","fPTerm","bDConstDCO","localVarDCO","node","sRN","whileLoop","select","diag"):
    for m in re.finditer(r'<SL__arrayElement class="%s" uid="(\d+)">'%cls,s):
        uid=m.group(1); b=body(cls,uid)
        for t in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',b,re.S):
            tu=t.group(1)
            if tu in owner: continue
            pi=re.search(r'<paramIdx>(\d+)</paramIdx>',t.group(2))
            owner[tu]=(cls,uid,pi.group(1) if pi else "-")
def sig_owner(sid):
    out=[]
    for t in sig.get(sid,[]):
        o=owner.get(t)
        out.append("%s#%s.p%s"%(o[0],o[1],o[2]) if o else ("term#"+t))
    return out
for sid in sys.argv[2:]:
    print("sig",sid,":", " , ".join(sig_owner(sid)))
