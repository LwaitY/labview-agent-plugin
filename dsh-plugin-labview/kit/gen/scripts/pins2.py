import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
def rng(uid):
    m=re.search(r'<SL__arrayElement class="[^"]*" uid="%s"[^>]*>'%uid,s)
    if not m: return None
    return m
def node_body(cls,uid):
    m=re.search(r'<SL__arrayElement class="%s" uid="%s"[^>]*?(/?)>'%(cls,uid),s)
    if not m: return ""
    if m.group(1)=='/>': return ""
    start=m.end(); depth=1; i=start
    pat=re.compile(r'<SL__arrayElement\b[^>]*?(/?)>|</SL__arrayElement>')
    for t in pat.finditer(s,start):
        if t.group(0)=='</SL__arrayElement>':
            depth-=1
            if depth==0: return s[start:t.start()]
        elif t.group(1)!='/': depth+=1
    return s[start:]
# collect signals: uid -> (members, dco)
sig={}
sg=re.search(r'<signalList>(.*?)</signalList>',s,re.S)
body=sg.group(1) if sg else ""
for m in re.finditer(r'<SL__arrayElement class="sig" uid="(\d+)"[^>]*>(.*?)</SL__arrayElement>',body,re.S):
    uid=m.group(1); inner=m.group(2)
    mem=re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>',inner)
    sig[uid]=mem
term2sig={}
for k,v in sig.items():
    for t in v: term2sig.setdefault(t,[]).append(k)
for uid in sys.argv[2:]:
    for cls in ("iUse","prim","node"):
        b=node_body(cls,uid)
        if b:
            print("### %s uid=%s"%(cls,uid))
            lab=re.search(r'<labelText>(.*?)</labelText>',b,re.S)
            if lab: print("  label:",lab.group(1).strip()[:60])
            for t in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)"[^>]*?>(.*?)</SL__arrayElement>',b,re.S):
                tu=t.group(1); inner=t.group(2)
                pi=re.search(r'<parmIndex>(\d+)</parmIndex>',inner)
                c=re.search(r'<ConstValue>([^<]*)</ConstValue>',inner)
                sg2=term2sig.get(tu,[])
                extra=("const="+c.group(1)) if c else ""
                print("   term %-5s parm=%-3s sig=%-22s %s"%(tu, pi.group(1) if pi else "-", ",".join(sg2) if sg2 else "-", extra))
            break
