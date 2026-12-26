import sys
import xml.etree.ElementTree as ET
p=sys.argv[1]
r=ET.parse(p).getroot()
out=[]
for e in r.iter('SL__arrayElement'):
    c=e.get('class'); u=e.get('uid')
    if not c: continue
    txt=''
    for tag in ('text','name','ddoName'):
        x=e.find(tag)
        if x is not None and (x.text or '').strip(): txt=(x.text or '').strip(); break
    ob=e.find('objFlags')
    tb=e.find('termBounds')
    line="%-10s #%-6s %s"%(c,u,txt[:24])
    if tb is not None: line+="  b=%s"%(tb.text or '').strip()
    if c in ('cnTun','ddo','fPTerm','term','ctrl','ind'):
        out.append(line)
print("\n".join(out[:120]))
print("----- 全部 class 统计 -----")
from collections import Counter
print(Counter(e.get('class') for e in r.iter('SL__arrayElement') if e.get('class')))
