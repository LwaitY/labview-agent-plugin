import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
tag=re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack=[];spans={}
for m in tag.finditer(s):
    if m.group(0)=='</SL__arrayElement>':
        if stack:
            c,u,st=stack.pop();spans[(c,u)]=(st,m.start())
        continue
    a=m.group(1);cm=re.search(r'class="([^"]*)"',a);um=re.search(r'uid="(\d+)"',a)
    if m.group(2)=='/': continue
    stack.append((cm.group(1) if cm else '',um.group(1) if um else '',m.end()))
def body(c,u):
    a,b=spans.get((c,u),(0,0));return s[a:b]
sig2t={}
for (c,u),(a,b) in spans.items():
    if c!='signal':continue
    sig2t[u]=[x.group(1) for x in re.finditer(r'<SL__arrayElement uid="(\d+)"',s[a:b])]
t2sig={}
for k,v in sig2t.items():
    for t in v:t2sig.setdefault(t,[]).append(k)
def peer(t):
    out=[]
    for sg in t2sig.get(t,[]):
        for o in sig2t[sg]:
            if o!=t: out.append(o)
    return out
diag=sys.argv[2]
seg=body('diag',diag)
print("diag",diag,"len",len(seg))
for m in re.finditer(r'<SL__arrayElement class="(iUse|polyIUse|prim|fPTerm|bDConstDCO|localVarDCO)" uid="(\d+)"',seg):
    c,u=m.group(1),m.group(2)
    inner=body(c,u)
    terms=[x.group(1) for x in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)"',inner)]
    lab=re.search(r'<text>([^<]*)</text>',inner)
    wired=[(i,t,peer(t)) for i,t in enumerate(terms) if peer(t)]
    print("  %-10s uid=%-5s terms=%-3d label=%s"%(c,u,len(terms),(lab.group(1) if lab else '')[:34]))
    for i,t,ps in wired:
        print("       p%-2d term=%-5s -> %s"%(i,t,','.join(ps)))
