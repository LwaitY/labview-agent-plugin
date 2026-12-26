import sys, re
import xml.etree.ElementTree as ET
p=sys.argv[1]
txt=open(p,encoding='utf-8',errors='replace').read()
r=ET.parse(p).getroot()
N={};F={}
for e in r.iter('SL__arrayElement'):
    u=e.get('uid'); c=e.get('class')
    if u and c: N[u]=e; F[u]=e.get('objFlags')
parent={}
def walk(node,cur):
    for ch in list(node):
        c=ch.get('class') if ch.tag=='SL__arrayElement' else None
        if c:
            parent[ch.get('uid')]=cur; walk(ch,ch.get('uid'))
        else:
            walk(ch,cur)
walk(r,None)
own={}
for u,e in N.items():
    tl=e.find('termList')
    if tl is None: continue
    for x in tl:
        if x.tag=='SL__arrayElement': own.setdefault(x.get('uid'),[]).append(u)
nets={}
for u,e in N.items():
    if e.get('class')!='signal': continue
    tl=e.find('termList')
    if tl is None: continue
    nets[u]=[x.get('uid') for x in tl if x.tag=='SL__arrayElement']
def info(t):
    return "t%s -> objs=%s parent=%s"%(t,own.get(t),parent.get(t))
print("=== net 1272 成员归属 ===")
for t in nets.get('1272',[]):
    print(" ",info(t))
print()
print("=== 273 相关: 同 lSR/rSR 内其它端子 ===")
for u,e in N.items():
    if e.get('class') not in ('lSR','rSR'): continue
    tl=e.find('termList'); ts=[x.get('uid') for x in tl if x.tag=='SL__arrayElement'] if tl is not None else []
    if '273' in ts:
        rd=e.find('rsrDCO'); print("  %s#%s terms=%s rsrDCO=%s flags=%s"%(e.get('class'),u,ts,None if rd is None else rd.get('uid'),F.get(u)))
print()
print("=== 所有 signal 里含 273 的 ===")
for su,mem in nets.items():
    if '273' in mem: print("  net",su,mem,[info(x) for x in mem if x!='273'])
print()
print("=== t344 相关 ===")
for su,mem in nets.items():
    if '344' in mem: print("  net",su,mem)
print(" 344 own:",own.get('344'),"parent:",parent.get('344'))
