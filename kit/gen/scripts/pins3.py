import re,sys
p=sys.argv[1]; s=open(p,encoding="utf-8",errors="replace").read()
sig={}
for m in re.finditer(r'<SL__arrayElement class="signal" uid="(\d+)">(.*?)</SL__arrayElement>',s,re.S):
    uid=m.group(1)
    mem=re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>',m.group(2))
    if mem: sig[uid]=mem
term2sig={}
for k,v in sig.items():
    for t in v: term2sig.setdefault(t,[]).append(k)
def body(cls,uid):
    m=re.search(r'<SL__arrayElement class="%s" uid="%s">'%(cls,uid),s)
    if not m: return ""
    start=m.end(); depth=1
    pat=re.compile(r'<SL__arrayElement\b[^>]*?(/?)>|</SL__arrayElement>')
    for t in pat.finditer(s,start):
        if t.group(0)=='</SL__arrayElement>':
            depth-=1
            if depth==0: return s[start:t.start()]
        elif t.group(1)!='/': depth+=1
    return ""
for uid in sys.argv[2:]:
    b=body("iUse",uid)
    if not b: print("uid",uid,"not found"); continue
    print("### iUse uid=%s"%uid)
    lab=re.search(r'<labelText>(.*?)</labelText>',b,re.S)
    print("  label:", lab.group(1).strip() if lab else "-")
    for t in re.finditer(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>',b,re.S):
        tu=t.group(1); inner=t.group(2)
        pi=re.search(r'<paramIdx>(\d+)</paramIdx>',inner)
        c=re.search(r'<ConstValue>([^<]*)</ConstValue>',inner)
        tb=re.search(r'<termBounds>([^<]*)</termBounds>',inner)
        sg=term2sig.get(tu,[])
        print("   term %-5s paramIdx=%-3s bounds=%-20s sig=%-10s %s"%(tu, pi.group(1) if pi else "-", tb.group(1) if tb else "-", ",".join(sg) if sg else "-", ("const="+c.group(1)) if c else ""))
