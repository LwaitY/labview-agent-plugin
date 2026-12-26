import io
p=r"F:\LAB自动化\试验\数据收集\闭环速度模式位移返回值.xlsx"
txt=io.open(p,encoding="utf-8",errors="replace").read()
rows=[]
for l in txt.split("\n"):
    if not l.strip(): continue
    a=l.split("\t")
    try: rows.append((float(a[0]),float(a[1])))
    except: pass
print("行数",len(rows))
for i,(v,t) in enumerate(rows):
    flag=""
    if i>0 and rows[i-1][0]!=0 and v==rows[i-1][0]: flag="  <= 与上一行相同"
    print("%3d  t=%8.3f  pos=%9.3f%s"%(i,t,v,flag))
