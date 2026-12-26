import sys, os, glob
d=r"F:\LAB自动化\试验\数据收集"
fs=sorted(glob.glob(os.path.join(d,"闭环速度模式*.xlsx")), key=os.path.getmtime)
def rd(p):
    rows=[]
    for ln in open(p,encoding='utf-8',errors='replace'):
        parts=ln.rstrip("\r\n").split("\t")
        if len(parts)<2: continue
        try: rows.append([float(x) for x in parts])
        except: pass
    return rows
data={os.path.basename(p):rd(p) for p in fs}
for k,v in data.items():
    print(k,"rows=",len(v),"cols=",len(v[0]) if v else 0)
print()
pos=data.get(" 闭环速度模式位移返回值.xlsx") or data.get("闭环速度模式位移返回值.xlsx")
vel=data.get("闭环速度模式速度返回值.xlsx")
acc=data.get("闭环速度模式加速度.xlsx")
if pos and vel:
    n=min(len(pos),len(vel))
    # 统计: 位置==0 时速度是否==0
    both=0; pz_vnz=0; pnz_vz=0; bothnz=0
    for i in range(n):
        p=abs(pos[i][0])<1e-9; v=abs(vel[i][0])<1e-9
        if p and v: both+=1
        elif p and not v: pz_vnz+=1
        elif not p and v: pnz_vz+=1
        else: bothnz+=1
    print("位置=0且速度=0 :",both)
    print("位置=0但速度≠0 :",pz_vnz)
    print("位置≠0但速度=0 :",pnz_vz)
    print("两者都非0      :",bothnz)
    print()
    # 打印前 60 行三元组
    for i in range(min(n,60)):
        p=pos[i][0]; v=vel[i][0]; a=acc[i][0] if acc and i<len(acc) else 0
        print("%3d p=%9.3f v=%9.3f a=%8.3f"%(i,p,v,a))
