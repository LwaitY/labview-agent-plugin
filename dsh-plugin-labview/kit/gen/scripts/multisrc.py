import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
# 判断端子是不是输出端：term 的 dco 里 objFlags 含 1
out=set()
for m in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',s,re.S):
    u,seg=m.group(1),m.group(2)
    ob=re.search(r'<objFlags>(\d+)</objFlags>',seg)
    if ob and int(ob.group(1))&1: out.add(u)
multi=0
for m in re.finditer(r'<SL__arrayElement class="signal" uid="(\d+)">(.*?)</SL__arrayElement>',s,re.S):
    u,seg=m.group(1),m.group(2)
    t=[x.group(1) for x in re.finditer(r'<SL__arrayElement uid="(\d+)"',seg)]
    o=[x for x in t if x in out]
    if len(o)>1:
        multi+=1
        print("signal",u,"terms",t,"outputs",o)
print("multi-source nets:",multi)
