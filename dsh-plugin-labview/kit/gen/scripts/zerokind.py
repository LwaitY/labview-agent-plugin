import os
d=r"F:\LAB自动化\试验\数据收集"
def rd(p):
    rows=[]
    for ln in open(p,encoding='utf-8',errors='replace'):
        parts=ln.rstrip("\r\n").split("\t")
        if len(parts)<2: continue
        try: rows.append([float(x) for x in parts])
        except: pass
    return rows
pos=rd(os.path.join(d,"闭环速度模式位移返回值.xlsx"))
n=len(pos); z=[abs(r[0])<1e-9 for r in pos]
runs=[];i=0
while i<n:
    if z[i]:
        j=i
        while j<n and z[j]: j+=1
        runs.append((i,j-1,j-i)); i=j
    else: i+=1
print("零段数",len(runs))
real=0;fak=0
for s,e,L in runs:
    bef=abs(pos[s-1][0]) if s>0 else None
    aft=abs(pos[e+1][0]) if e+1<n else None
    nb=[x for x in (bef,aft) if x is not None]
    m=min(nb) if nb else 9e9
    tag="真停(附近本来就在0附近)" if m<0.5 else "假0(附近有明显位移)"
    if m<0.5: real+=L
    else: fak+=L
    if L>=5: print("  行%d-%d 长%d  前一值%.3f 后一值%.3f  %s"%(s,e,L,bef if bef is not None else -1,aft if aft is not None else -1,tag))
print()
print("零行中:  真停 =",real,"  假0 =",fak)
