import sys
import xml.etree.ElementTree as ET
p=sys.argv[1]
r=ET.parse(p).getroot()
N={}
for e in r.iter('SL__arrayElement'):
    u=e.get('uid'); c=e.get('class')
    if u and c: N[u]=e
nets={}
for u,e in N.items():
    if e.get('class')!='signal': continue
    tl=e.find('termList')
    if tl is None: continue
    nets[u]=[x.get('uid') for x in tl if x.tag=='SL__arrayElement']
def netof(t):
    for su,m in nets.items():
        if t in m: return su,[q for q in m if q!=t]
    return None,[]
src=sys.argv[2]
iu=N[src]
tl=iu.find('termList')
print("iUse#%s 端子:"%src)
for x in tl:
    t=x.get('uid')
    d=x.find('dco')
    dt=''
    if d is not None:
        uid=d.get('uid'); dt=N.get(uid).get('class') if N.get(uid) is not None else '?'
    tb=x.find('termBounds')
    su,peers=netof(t)
    print("  t%-6s dco=%-10s bounds=%-22s net=%-6s peers=%s"%(t,dt,(tb.text or '').strip() if tb is not None else '',su or '-',peers))
