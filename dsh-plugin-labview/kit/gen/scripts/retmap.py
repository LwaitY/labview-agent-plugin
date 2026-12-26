import sys
import xml.etree.ElementTree as ET
p=sys.argv[1]
r=ET.parse(p).getroot()
N={}
for e in r.iter('SL__arrayElement'):
    u=e.get('uid'); c=e.get('class')
    if u and c: N[u]=e
own={}
for e in r.iter('SL__arrayElement'):
    if not e.get('class'): continue
    tl=e.find('termList')
    if tl is None: continue
    for x in tl:
        if x.tag=='SL__arrayElement':
            own.setdefault(x.get('uid'),[]).append((e.get('class'),e.get('uid')))
nets={}
for s in r.iter('SL__arrayElement'):
    if s.get('class')!='signal': continue
    tl=s.find('termList')
    if tl is None: continue
    nets[s.get('uid')]=[x.get('uid') for x in tl if x.tag=='SL__arrayElement']
def nm(u):
    e=N.get(u)
    if e is None: return 't?%s'%u
    c=e.get('class')
    for tag in ('imp','viName','text','name'):
        x=e.find(tag)
        if x is not None and (x.text or '').strip():
            return "%s#%s(%s)"%(c,u,(x.text or '').strip()[:18])
    return "%s#%s"%(c,u)
def netof(t):
    for su,mem in nets.items():
        if t in mem: return su,[m for m in mem if m!=t]
    return None,[]
for t in sys.argv[2:]:
    su,peers=netof(t)
    print("term %-6s owner=%-24s net=%-6s peers=%s"%(t,own.get(t),su,[(q,nm(q)) for q in peers]))
print()
print("### 三个读子VI 的全部端子")
for uid in ('6987','1294','1569'):
    e=N.get(uid)
    print("--- %s ---"%nm(uid))
    tl=e.find('termList')
    for x in (tl if tl is not None else []):
        t=x.get('uid'); su,peers=netof(t)
        print("   t%-6s net=%-6s -> %s"%(t,su,[nm(q) for q in peers]))
