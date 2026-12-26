import sys
import xml.etree.ElementTree as ET
p=sys.argv[1]
r=ET.parse(p).getroot()
N={}
for e in r.iter('SL__arrayElement'):
    u=e.get('uid'); c=e.get('class')
    if u and c: N[u]=e
def nm(u):
    e=N.get(u)
    if e is None: return 't?'+str(u)
    c=e.get('class')
    for tag in ('imp','viName','text','name'):
        x=e.find(tag)
        if x is not None and (x.text or '').strip():
            return "%s#%s(%s)"%(c,u,(x.text or '').strip()[:20])
    return "%s#%s"%(c,u)
nets={}
for s in r.iter('SL__arrayElement'):
    if s.get('class')!='signal': continue
    tl=s.find('termList')
    if tl is None: continue
    nets[s.get('uid')]=[x.get('uid') for x in tl if x.tag=='SL__arrayElement']
print("signals parsed:",len(nets))
def netof(tu):
    out=[]
    for su,mem in nets.items():
        if tu in mem: out.append((su,[m for m in mem if m!=tu]))
    return out
for uid in sys.argv[2:]:
    e=N.get(uid)
    if e is None:
        print('no node',uid); continue
    print("=== %s ==="%nm(uid))
    tl=e.find('termList')
    for x in (tl if tl is not None else []):
        tu=x.get('uid')
        hits=netof(tu)
        if not hits:
            print("   t%-6s  <-- 未接线"%tu)
        for su,mem in hits:
            print("   t%-6s  net=%-6s <-> %s"%(tu,su,[nm(m) for m in mem]))
