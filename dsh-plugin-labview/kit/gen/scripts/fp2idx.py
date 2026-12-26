import re,sys
b=open(sys.argv[1],encoding="utf-8",errors="replace").read()
f=open(sys.argv[2],encoding="utf-8",errors="replace").read()
# FP 名字表: fPTerm uid -> 名字（FPHb 里 FPHb#N 的 <name> 或 text）
names={}
for m in re.finditer(r'<SL__arrayElement class="fPTerm" uid="(\d+)">(.*?)</SL__arrayElement>',f,re.S):
    u,seg=m.group(1),m.group(2)
    nm=re.search(r'<name>([^<]*)</name>',seg) or re.search(r'<text>([^<]*)</text>',seg)
    names[u]=(nm.group(1) if nm else '?')
for m in re.finditer(r'<SL__arrayElement class="fPTerm" uid="(\d+)">(.*?)</SL__arrayElement>',b,re.S):
    u,seg=m.group(1),m.group(2)
    pi=re.search(r'<paramIdx>(\d+)</paramIdx>',seg)
    print("fPTerm %-5s paramIdx=%-4s name=%s"%(u,pi.group(1) if pi else '?',names.get(u,'?')))
