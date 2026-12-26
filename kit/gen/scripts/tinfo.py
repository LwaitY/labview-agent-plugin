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
    if m.group(2)=='/':
        if cm and um: spans[(cm.group(1),um.group(1))]=(m.start(),m.start())
        continue
    stack.append((cm.group(1) if cm else '',um.group(1) if um else '',m.end()))
for u in sys.argv[2:]:
    hits=[k for k in spans if k[1]==u]
    print("term",u,hits)
    for k in hits[:1]:
        a,b=spans[k]
        if b-a<40: print("   self-closing")
        else:
            seg=s[a:b]
            td=re.search(r'<typeDesc>([^<]*)',seg); dco=re.search(r'<dco class="(\w+)" uid="(\d+)"',seg)
            ob=re.search(r'<objFlags>(\d+)',seg); pb=re.search(r'<paramIdx>(\d+)',seg)
            print("   dco=%s objFlags=%s paramIdx=%s type=%s"%(dco.groups() if dco else None, ob.group(1) if ob else None, pb.group(1) if pb else None, td.group(1) if td else None))
