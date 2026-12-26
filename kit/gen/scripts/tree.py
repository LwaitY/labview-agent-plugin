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
NODECLS=("iUse","prim","aBuild","fPTerm","bDConstDCO","localVarDCO","select","node","sRN","whileLoop","diag","eventStruct","flatSequence","sequenceFrame","caseSel","tunnel","selTun")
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
            owner[tu]=(cls,uid,tb.group(1) if tb else "",pi.group(1) if pi else "-", c.group(1) if c else None)
# for each node: input terms = those that are not members of a signal whose owner-output... simpler: a term is an output if it appears as the 'source' -> hard.
# heuristic: for each node build map term->sig
node_terms={}
for tu,(cls,uid,tb,pi,c) in owner.items():
    node_terms.setdefault((cls,uid),[]).append((tu,tb,pi,c))
def node_inputs(cls,uid):
    out=[]
    for tu,tb,pi,c in node_terms[(cls,uid)]:
        for sid in [k for k,v in sig.items() if tu in v]:
            others=[m for m in sig[sid] if m!=tu]
            for m in others:
                o=owner.get(m)
                if o and (o[0],o[1])!=(cls,uid):
                    out.append((tu,tb,pi,sid,m,o))
    return out
def render(sid,depth,maxd,seen):
    ind="   "*depth
    mem=sig.get(sid,[])
    lines=[]
    for m in mem:
        o=owner.get(m)
        if not o: continue
        cls,uid,tb,pi,c=o
        tag="%s#%s.p%s"%(cls,uid,pi)
        if cls=="bDConstDCO":
            lines.append(ind+tag+" const="+str(c)); continue
        if cls=="fPTerm":
            lines.append(ind+tag+" <FP>"); continue
        if c: tag+=" const="+str(c)
        lines.append(ind+tag)
        if depth>=maxd or (cls,uid) in seen: continue
        for tu,tb2,pi2,sid2,m2,o2 in node_inputs(cls,uid):
            lines.append(ind+"  .in p%s "%pi2)
            lines.extend(render(sid2,depth+2,maxd,seen|{(cls,uid)}))
    return lines
for sid in sys.argv[2:]:
    print("=== data sig",sid,"===")
    for l in render(sid,1,4,set()): print(l)
