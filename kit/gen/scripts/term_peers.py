# -*- coding: utf-8 -*-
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
    if m.group(2)=='/':continue
    stack.append((cm.group(1) if cm else '',um.group(1) if um else '',m.end()))
def body(c,u):
    a,b=spans.get((c,u),(0,0));return s[a:b]
sig2t={}
for (c,u),(a,b) in spans.items():
    if c!='signal':continue
    sig2t[u]=[x.group(1) for x in re.finditer(r'uid="(\d+)"',s[a:b])]
t2sig={}
for k,v in sig2t.items():
    for t in v:t2sig.setdefault(t,[]).append(k)
for t in sys.argv[2:]:
    sigs=t2sig.get(t,[])
    peers=sorted({o for sg in sigs for o in sig2t[sg] if o!=t})
    print("term %-6s sigs=%-14s peers=%s"%(t,",".join(sigs) or "NONE",",".join(peers) or "-"))
