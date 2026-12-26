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
acc=rd(os.path.join(d,"闭环速度模式加速度.xlsx"))
n=len(pos)
z=[abs(r[0])<1e-9 for r in pos]
print("总行",n,"零行",sum(z),"占比 %.1f%%"%(100*sum(z)/n))
# 时间倒挂次数（多次运行 append）
neg=sum(1 for i in range(1,n) if pos[i][1]<pos[i-1][1])
print("时间倒挂(新一段开始)次数:",neg)
# 游程长度分布
runs=[];i=0
while i<n:
    if z[i]:
        j=i
        while j<n and z[j]: j+=1
        runs.append(j-i); i=j
    else: i+=1
from collections import Counter
print("零游程段数",len(runs),"长度分布",dict(sorted(Counter(runs).items())))
print("最长的几段",sorted(runs)[-5:])
# 检查零行与速度零行是否完全一致
zv=[abs(r[0])<1e-9 for r in vel]
same=sum(1 for i in range(min(n,len(zv))) if z[i]==zv[i])
print("位置零 与 速度零 判定一致的行数: %d / %d"%(same,min(n,len(zv))))
za=[abs(r[0])<1e-9 for r in acc]
same2=sum(1 for i in range(min(n,len(za))) if z[i]==za[i])
print("位置零 与 加速度零 一致的行数: %d / %d"%(same2,min(n,len(za))))
