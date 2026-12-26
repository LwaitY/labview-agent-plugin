import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
tag=re.compile(r'<SL__arrayElement\b([^>]*?)(/?)>|</SL__arrayElement>')
stack=[];spans={};parent={}
for m in tag.finditer(s):
    if m.group(0)=='</SL__arrayElement>':
        if stack:
            c,u,st=stack.pop();spans[(c,u)]=(st,m.start())
        continue
    a=m.group(1);cm=re.search(r'class="([^"]*)"',a);um=re.search(r'uid="(\d+)"',a)
    if m.group(2)=='/': continue
    cls=cm.group(1) if cm else ''; uu=um.group(1) if um else ''
    if stack: parent[(cls,uu)]=stack[-1][:2]
    stack.append((cls,uu,m.end()))
for tgt in sys.argv[2:]:
    hits=[k for k in spans if k[1]==tgt]
    for k in hits:
        chain=[k]; cur=k
        while cur in parent:
            cur=parent[cur]; chain.append(cur)
        print(tgt,"->"," <- ".join("%s#%s"%c for c in chain[:5]))
