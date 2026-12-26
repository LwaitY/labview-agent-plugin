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
    out=[]
    for su,mem in nets.items():
        if t in mem: out.append(su)
    return out
print("### 关键节点")
for uid in ('1294','6987','1569','2723','306','298','260'):
    e=N.get(uid)
    print("  %-6s %s"%(uid,nm(uid)))
print()
print("### 追踪错误源: term 273 / 344 所在节点全部端子")
for t in ('273','344'):
    print("  term %s owner=%s nets=%s"%(t,own.get(t),netof(t)))
print()
print("### sRN#298 全部端子")
e=N.get('298')
tl=e.find('termList')
for x in (tl if tl is not None else []):
    tu=x.get('uid')
    print("   t%-6s nets=%s"%(tu,netof(tu)))
print()
print("### select#306 全部隧道")
e=N.get('306')
tl=e.find('termList')
for x in (tl if tl is not None else []):
    tu=x.get('uid')
    peers=[]
    for su,mem in nets.items():
        if tu in mem:
            peers.append([m for m in mem if m!=tu])
    print("   t%-6s nets=%s peers=%s"%(tu,netof(tu),peers))
