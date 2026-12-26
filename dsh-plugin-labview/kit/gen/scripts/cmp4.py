import io
base=r"F:\LAB自动化\试验\数据收集"
def load(n):
    rows=[]
    with io.open(base+"\\"+n,encoding="utf-8",errors="replace") as f:
        for ln in f:
            p=ln.rstrip("\n").split("\t")
            if len(p)>=2:
                try: rows.append((float(p[0]),float(p[1])))
                except: pass
    return rows
pos=load("闭环速度模式位移返回值.xlsx"); vel=load("闭环速度模式速度返回值.xlsx")
# 零值游程
runs=[];cur=None
for i,(v,t) in enumerate(pos):
    z = abs(v)<1e-12
    if cur is None or cur[0]!=z:
        if cur: runs.append(cur)
        cur=[z,i,i]
    else: cur[2]=i
if cur: runs.append(cur)
print("pos zero-runs (nonzero? start..end len):")
for z,a,b in runs[:25]: print(("ZERO" if z else "VAL "),a,b,b-a+1)
print("total runs",len(runs))
print()
vals=sorted(set(round(v,6) for v,t in pos))
print("distinct pos values:",len(vals))
print(vals[:15],"...",vals[-10:])
# 同一时刻 vel 与 pos 的零值是否同步
sync=sum(1 for i in range(len(pos)) if (abs(pos[i][0])<1e-12)==(abs(vel[i][0])<1e-12))
print("pos/vel zero-sync rows:",sync,"/",len(pos))
