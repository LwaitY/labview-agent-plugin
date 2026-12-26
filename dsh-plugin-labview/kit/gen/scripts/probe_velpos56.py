import re, sys
path=sys.argv[1]
txt=open(path,encoding='utf-8',errors='replace').read()
def block_of(cls,uid):
    m=re.search(r'<SL__arrayElement\s+class="%s"\s+uid="%s"'%(cls,uid),txt)
    if not m: return None
    s=m.start(); dep=1; p=m.end()
    while dep>0:
        n=re.search(r'</?SL__arrayElement\b[^>]*?(/?)>',txt[p:])
        if not n: break
        g=n.group(0); p2=p+n.end()
        if g.endswith('/>'): p=p2; continue
        dep += -1 if g.startswith('</') else 1
        p=p2
    return txt[s:p]
b=block_of('whileLoop','260')
print("whileLoop#260 block:",len(b))
# direct termList of the loop
tl=re.search(r'<termList[^>]*>(.*?)</termList>',b,re.S)
terms=re.findall(r'class="term"\s+uid="(\d+)"',tl.group(1)) if tl else []
print("loop border terms:",terms)
for t in terms:
    m=re.search(r'<SL__arrayElement class="term" uid="%s">(.*?)</SL__arrayElement>'%t,b,re.S)
    d=re.search(r'<dco class="([A-Za-z_0-9]+)" uid="(\d+)"',m.group(1)) if m else None
    tb=re.search(r'<termBounds>([^<]*)</termBounds>',m.group(1)) if m else None
    print("  term %-5s dco=%-10s %-12s bounds=%s"%(t, d.group(1) if d else '?', d.group(2) if d else '?', tb.group(1) if tb else ''))
# signals containing these
sigs=[]
for mm in re.finditer(r'<SL__arrayElement class="signal" uid="(\d+)"',txt):
    s=mm.start(); dep=1; p=mm.end()
    while dep>0:
        n=re.search(r'</?SL__arrayElement\b[^>]*?(/?)>',txt[p:])
        if not n: break
        g=n.group(0); p2=p+n.end()
        if g.endswith('/>'): p=p2; continue
        dep += -1 if g.startswith('</') else 1
        p=p2
    body=txt[s:p]
    ts=re.findall(r'<SL__arrayElement uid="(\d+)"\s*/>',body)
    sigs.append((mm.group(1),ts))
print("\nsignals touching loop border terms:")
for su,ts in sigs:
    hit=[t for t in ts if t in terms]
    if hit:
        print("  sig %-6s terms=%-30s hits=%s"%(su,','.join(ts),','.join(hit)))
