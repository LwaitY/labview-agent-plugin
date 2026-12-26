import sys
import xml.etree.ElementTree as ET
p=sys.argv[1]
r=ET.parse(p).getroot()
N={}
for e in r.iter('SL__arrayElement'):
    u=e.get('uid'); c=e.get('class')
    if u and c: N[u]=e
nets={}
for s in r.iter('SL__arrayElement'):
    if s.get('class')!='signal': continue
    tl=s.find('termList')
    if tl is None: continue
    nets[s.get('uid')]=[x.get('uid') for x in tl if x.tag=='SL__arrayElement']
def nm(u):
    e=N.get(u)
    if e is None: return 't?'+str(u)
    c=e.get('class')
    for tag in ('imp','viName','text','name'):
        x=e.find(tag)
        if x is not None and (x.text or '').strip():
            return "%s#%s(%s)"%(c,u,(x.text or '').strip()[:20])
    return "%s#%s"%(c,u)
# 列出所有 sRN / lSR / rSR / fPTerm
print("--- 移位寄存器与端子节点 ---")
for u,e in N.items():
    c=e.get('class')
    if c in ('lSR','rSR'):
        tl=e.find('termList')
        print("%s#%s terms=%s"%(c,u,[x.get('uid') for x in (tl if tl is not None else [])]))
print("--- 含 6276 的 net ---")
for su,mem in nets.items():
    if '6276' in mem:
        print("  net %s -> %s"%(su,[nm(m) for m in mem]))
print("--- sRN#7 terms ---")
e=N.get('7')
if e is not None:
    tl=e.find('termList')
    for x in (tl if tl is not None else []):
        tu=x.get('uid')
        hits=[(su,[nm(m) for m in mem if m!=tu]) for su,mem in nets.items() if tu in mem]
        print("   t%-6s %s"%(tu,hits))
