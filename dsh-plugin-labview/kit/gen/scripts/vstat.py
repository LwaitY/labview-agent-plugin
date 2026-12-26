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
vel=rd(os.path.join(d,"闭环速度模式速度返回值.xlsx"))
vals=[r[0] for r in vel]
import collections
big=[v for v in vals if abs(v)>60]
print("速度列 |v|>60 的行数 =",len(big))
print("样例:",sorted(big,key=abs,reverse=True)[:12])
pos=rd(os.path.join(d,"闭环速度模式位移返回值.xlsx"))
pv=[r[0] for r in pos]
print("位置列范围: min=%.3f max=%.3f"%(min(pv),max(pv)))
# 速度列的合理值（用户设定速度应该是多少）
from collections import Counter
c=Counter(round(v,1) for v in vals)
print("速度出现最多的值:",c.most_common(8))
