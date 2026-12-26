import io
p=r"F:\LAB自动化\试验\数据收集\闭环速度模式位移返回值.xlsx"
rows=[]
with io.open(p,encoding="utf-8",errors="replace") as f:
    for ln in f:
        a=ln.rstrip("\n").split("\t")
        if len(a)>=2:
            try: rows.append(float(a[0]))
            except: pass
cs=0.0; out=[]
for v in rows:
    cs+=v; out.append(cs)
print("rows",len(rows))
print("sum(位置列) =",round(cs,3))
print("累加过程 min/max =",round(min(out),3),round(max(out),3))
print("前 20 个累加值:",[round(x,3) for x in out[:20]])
print("后 10 个累加值:",[round(x,3) for x in out[-10:]])
# 每 50 行取一个
print("抽样:",[round(out[i],3) for i in range(0,len(out),50)])
