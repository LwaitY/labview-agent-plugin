import io
base=r"F:\LAB自动化\试验\数据收集"
def load(n):
    txt=io.open(base+"\\"+n,encoding="utf-8",errors="replace").read()
    out=[]
    for l in txt.split("\n"):
        if not l.strip(): continue
        a=l.split("\t")
        try: out.append((float(a[0]),float(a[1])))
        except: pass
    return out
d=load("闭环速度模式位移返回值.xlsx")
v=load("闭环速度模式速度返回值.xlsx")
a=load("闭环速度模式加速度.xlsx")
n=min(len(d),len(v),len(a))
print("rows d/v/a = %d/%d/%d  比对 %d"%(len(d),len(v),len(a),n))
print("行  t(pos)   pos     vel      acc    零标记")
for i in range(n):
    z=("P" if abs(d[i][0])<1e-9 else "-")+("V" if abs(v[i][0])<1e-9 else "-")+("A" if abs(a[i][0])<1e-9 else "-")
    mark = "***" if ("P" in z and ("V" in z or "A" in z)) else ""
    print("%3d %7.3f %9.3f %9.3f %9.3f   %s %s"%(i,d[i][1],d[i][0],v[i][0],a[i][0],z,mark))
