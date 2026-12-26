import sys,re
import xml.etree.ElementTree as ET
p=sys.argv[1]
r=ET.parse(p).getroot()
# 1) nodeList 里所有节点
nl=None
for e in r.iter('nodeList'):
    nl=e; break
print("--- nodeList ---")
for x in (nl if nl is not None else []):
    if x.tag=='SL__arrayElement':
        print("  class=%-10s uid=%s"%(x.get('class'),x.get('uid')))
# 2) term -> owner
own={}
for e in r.iter('SL__arrayElement'):
    if not e.get('class'): continue
    tl=e.find('termList')
    if tl is None: continue
    for x in tl:
        if x.tag=='SL__arrayElement':
            own.setdefault(x.get('uid'),[]).append((e.get('class'),e.get('uid')))
print("--- 端子归属 ---")
for t in ('6164','6168','6170','6171','6478','1287','6276','2821','2337','4598','1911'):
    print("  term %-6s -> %s"%(t,own.get(t)))
