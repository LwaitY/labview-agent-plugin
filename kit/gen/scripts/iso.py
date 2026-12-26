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
n=len(pos)
z=[abs(r[0])<1e-9 for r in pos]
# 统计: 零行前后行的位置差（是否物理不可能）
bad=0; ex=[]
for i in range(1,n-1):
    if z[i] and not z[i-1] and not z[i+1]:
        dt=pos[i+1][1]-pos[i-1][1]
        jump=abs(pos[i+1][0]-pos[i-1][0])
        bad+=1
        if len(ex)<8: ex.append((i,pos[i-1][0],pos[i][0],pos[i+1][0],dt))
print("孤立零行(前后都非零)数 =",bad)
for e in ex: print("  行%d: %.3f -> 0.000 -> %.3f  (前后间隔 %.3f s)"%e)
