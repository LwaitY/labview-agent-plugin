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
pos=load("闭环速度模式位移返回值.xlsx"); vel=load("闭环速度模式速度返回值.xlsx"); acc=load("闭环速度模式加速度.xlsx")
print("pos rows",len(pos),"vel",len(vel),"acc",len(acc))
for name,r in (("pos",pos),("vel",vel),("acc",acc)):
    v=[x[0] for x in r]; t=[x[1] for x in r]
    print(name,"first",v[:3],"min",min(v),"max",max(v),"last",v[-3:],"t_end",t[-1])
# 积分速度 vs 位置变化
import math
iv=0.0
prev=vel[0]
for i in range(1,len(vel)):
    dt=vel[i][1]-prev[1]; iv+=0.5*(vel[i][0]+prev[0])*dt; prev=vel[i]
print("integral vel dt =",round(iv,3))
print("pos delta =",round(pos[-1][0]-pos[0][0],3))
# 打印若干行对照
for i in range(0,min(len(pos),40)):
    print(i,"pos=%.3f t=%.3f   vel=%.3f   acc=%.3f"%(pos[i][0],pos[i][1],vel[i][0],acc[i][0]))
