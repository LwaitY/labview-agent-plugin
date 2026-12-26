import os, glob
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
vel=rd(os.path.join(d,"闭环速度模式速度返回值.xlsx"))
n=min(len(pos),len(vel))
dt=[]
for i in range(1,n):
    dt.append(pos[i][1]-pos[i-1][1])
import statistics as st
print("总样本",n,"时间跨度 %.2f s"%pos[-1][1])
good=[dt[i-1] for i in range(1,n) if abs(pos[i][0])>1e-9]
zero=[dt[i-1] for i in range(1,n) if abs(pos[i][0])<1e-9]
def s(x,t):
    x=[v for v in x if v>=0]
    if not x: return t+" 无"
    x.sort()
    return "%s n=%d 中位=%.1fms 均值=%.1fms p90=%.1fms 最大=%.3fs"%(t,len(x),x[len(x)//2]*1000,sum(x)/len(x),x[int(len(x)*0.9)]*1000,x[-1])
print(s(dt,"全部"))
print(s(good,"位置非0的行"))
print(s(zero,"位置=0的行"))
print()
# 打印 45..60 行的时间
print("行 45..58: t, p, v")
for i in range(45,min(59,n)):
    print("  %3d t=%8.3f p=%9.3f v=%8.3f"%(i,pos[i][1],pos[i][0],vel[i][0]))
