# -*- coding: utf-8 -*-
import io,os
d=r"F:\LAB自动化\试验\数据收集"
def load(n):
    rows=[]
    for line in io.open(os.path.join(d,n),encoding="utf-8",errors="replace"):
        p=line.rstrip("\r\n").split("\t")
        if len(p)>=2:
            try: rows.append((float(p[0]),float(p[1])))
            except: pass
    return rows
pos=load("闭环速度模式位移返回值.xlsx"); vel=load("闭环速度模式速度返回值.xlsx"); acc=load("闭环速度模式加速度.xlsx")
print("idx   位置mm     速度mm/s   加速度     时间s")
for i in range(max(len(pos),len(vel),len(acc))):
    p=pos[i][0] if i<len(pos) else float('nan')
    v=vel[i][0] if i<len(vel) else float('nan')
    a=acc[i][0] if i<len(acc) else float('nan')
    t=pos[i][1] if i<len(pos) else float('nan')
    print("%3d %10.3f %10.3f %10.3f %9.3f"%(i,p,v,a,t))
