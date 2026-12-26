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
def show(net):
    print("### net %s"%net)
    for m in nets.get(net,[]):
        print("   %-8s owner=%s"%(m,own.get(m)))
    print()
for net in sys.argv[2:]:
    show(net)
