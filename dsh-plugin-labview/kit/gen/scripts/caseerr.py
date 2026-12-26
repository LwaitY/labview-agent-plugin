import sys
import xml.etree.ElementTree as ET
p=sys.argv[1]
r=ET.parse(p).getroot()
N={}
for e in r.iter('SL__arrayElement'):
    u=e.get('uid'); c=e.get('class')
    if u and c: N[u]=e
parent={}
def walk(node,cur):
    for ch in list(node):
        c=ch.get('class') if ch.tag=='SL__arrayElement' else None
        if c:
            parent[ch.get('uid')]=cur
            walk(ch,ch.get('uid'))
        else:
            walk(ch,cur)
walk(r,None)
own={}
for e in r.iter('SL__arrayElement'):
    if not e.get('class'): continue
    tl=e.find('termList')
    if tl is None: continue
    for x in tl:
        if x.tag=='SL__arrayElement':
            own.setdefault(x.get('uid'),[]).append(e.get('uid'))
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
            return "%s#%s(%s)"%(c,u,(x.text or '').strip()[:16])
    return "%s#%s"%(c,u)
def netof(t):
    for su,mem in nets.items():
        if t in mem: return su
    return None
e=N.get('306')
print("### CASE#306 各分支的子VI 与 error 端子")
for ch in e.iter('SL__arrayElement'):
    if ch.get('class')!='diag': continue
    kids=[u for u,pp in parent.items() if pp==ch.get('uid') and N[u].get('class')=='iUse']
    if not kids: continue
    print("  diag#%s:"%ch.get('uid'))
    for k in kids:
        print("     - %s"%nm(k))
        tl=N[k].find('termList')
        for x in (tl if tl is not None else []):
            t=x.get('uid'); su=netof(t)
            if su:
                peers=[q for q in nets[su] if q!=t]
                print("        t%-6s net=%-6s peers=%s"%(t,su,[nm(q) for q in peers]))
