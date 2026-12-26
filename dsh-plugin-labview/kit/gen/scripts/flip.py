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
# 方向翻转次数：速度符号变化
flip=0; prev=0
for i in range(n):
    v=vel[i][0]
    if abs(v)<1: continue
    s=1 if v>0 else -1
    if prev and s!=prev: flip+=1
    prev=s
print("速度符号翻转次数 =",flip,"(3064 行)")
# 位置在 0 附近停留的行数
near0=sum(1 for r in pos if abs(r[0])<0.05)
zero=sum(1 for r in pos if abs(r[0])<1e-9)
print("|位置|<0.05 的行:",near0,"  恰好=0 的行:",zero,"  差值(假0估测):",near0-zero)
