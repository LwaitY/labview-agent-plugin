import sys, re
import xml.etree.ElementTree as ET
p=sys.argv[1]
raw=open(p,encoding='utf-8',errors='replace').read()
r=ET.parse(p).getroot()
# 词表: label 文本
lab={}
for e in r.iter('SL__arrayElement'):
    if e.get('class')=='label':
        t=e.find('text')
        if t is not None: lab[e.get('uid')]=(t.text or '').strip()
print("=== label 表 ===")
for k,v in lab.items(): print("  ",k,repr(v))
print()
print("=== fPDCO（前面板控件）文档顺序 ===")
for e in r.iter('SL__arrayElement'):
    if e.get('class')!='fPDCO': continue
    u=e.get('uid')
    tags=[]
    for ch in e.iter('SL__arrayElement'):
        c=ch.get('class')
        if c in ('label','stdString','stdNum','stdBool','numLabel'):
            t=ch.find('text')
            tags.append("%s:%s"%(c,(t.text or '').strip() if t is not None else ''))
    print("  fPDCO#%s  %s"%(u,tags))
print()
print("=== ConpaneConnection ===")
for e in r.iter('SL__arrayElement'):
    if e.get('class')!='ConpaneConnection': continue
    print("  ",ET.tostring(e,encoding='unicode')[:300].replace('\n',' '))
