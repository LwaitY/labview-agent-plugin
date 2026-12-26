# -*- coding: utf-8 -*-
import io,os
d=r"F:\LAB自动化\试验\数据收集"
for n in ["闭环速度模式位移返回值.xlsx","闭环速度模式速度返回值.xlsx","闭环速度模式加速度.xlsx"]:
    p=os.path.join(d,n)
    rows=[]
    for line in io.open(p,encoding="utf-8",errors="replace"):
        parts=line.rstrip("\r\n").split("\t")
        if len(parts)>=2:
            try: rows.append((float(parts[0]),float(parts[1])))
            except: pass
    c1=[r[0] for r in rows]; c2=[r[1] for r in rows]
    nz1=len([x for x in c1 if abs(x)>5e-4]); nz2=len([x for x in c2 if abs(x)>5e-4])
    print("%s: 行=%d 第1列非零=%d 第2列非零=%d 第1列 min/max=%.3f/%.3f"%(n,len(c1),nz1,nz2,min(c1),max(c1)))
    print("   前5:",c1[:5],"  后5:",c1[-5:])
