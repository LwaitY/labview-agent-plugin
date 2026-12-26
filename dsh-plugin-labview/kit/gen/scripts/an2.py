import io,sys
base=r"F:\LAB自动化\试验\数据收集"
for name in ["闭环速度模式位移返回值.xlsx","闭环速度模式速度返回值.xlsx","闭环速度模式加速度.xlsx"]:
    p=base+"\\"+name
    txt=io.open(p,encoding="utf-8",errors="replace").read()
    lines=[l for l in txt.split("\n") if l.strip()]
    print("=== %s  lines=%d ==="%(name,len(lines)))
    def col(i):
        out=[]
        for l in lines:
            a=l.split("\t")
            if len(a)>i:
                try: out.append(float(a[i]))
                except: out.append(None)
        return out
    c0=col(0); c1=col(1)
    print("  第1列 前 30:", [round(x,4) if x is not None else None for x in c0[:30]])
    good=[x for x in c0 if x is not None]
    nz=[x for x in good if abs(x)>1e-9]
    print("  非零 %d/%d  min=%.4f max=%.4f  去重=%d"%(len(nz),len(good),min(good),max(good),len(set(good))))
    # 相邻相同的对数
    same=sum(1 for i in range(1,len(good)) if good[i]==good[i-1])
    print("  相邻相同值对=%d  (若>>0 则为绝对位置而非增量)"%same)
    # 相邻差分布
    import statistics
    d=[abs(good[i]-good[i-1]) for i in range(1,len(good))]
    if d: print("  |相邻差| 中位数=%.4f 最大=%.4f"%(statistics.median(d),max(d)))
    print()
