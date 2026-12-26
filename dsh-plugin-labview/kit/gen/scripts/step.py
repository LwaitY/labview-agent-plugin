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
vel=rd(os.path.join(d,"闭环速度模式速度返回值.xlsx"))
n=min(len(pos),len(vel))
steps=[];dts=[]
for i in range(1,n):
    if abs(vel[i][0])>15 and abs(vel[i-1][0])>15:
        dp=abs(pos[i][0]-pos[i-1][0]); dt=pos[i][1]-pos[i-1][1]
        if 0<dt<0.5 and dp<5:
            steps.append(dp); dts.append(dt)
steps.sort(); dts.sort()
print("匀速段样本数",len(steps))
print("每圈位移 中位=%.3f mm  均值=%.3f mm  p10=%.3f p90=%.3f"%(steps[len(steps)//2],sum(steps)/len(steps),steps[int(len(steps)*0.1)],steps[int(len(steps)*0.9)]))
print("采样间隔 中位=%.1f ms  p90=%.1f ms"%(dts[len(dts)//2]*1000,dts[int(len(dts)*0.9)]*1000))
print()
print("死区 ±0.05 mm = 窗宽 0.10 mm")
print("一圈跨过的距离 中位 %.3f mm  →  是窗宽的 %.1f 倍"%(steps[len(steps)//2],steps[len(steps)//2]/0.10))
