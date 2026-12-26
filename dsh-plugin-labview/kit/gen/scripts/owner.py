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
for u in sys.argv[2:]:
    hits=[(c,uu) for (c,uu) in spans if uu==u]
    print("uid",u,"->",hits)
    for c,uu in hits[:1]:
        a,b=spans[(c,uu)];print("   ",s[a:a+320].replace("\n"," ")[:320])
