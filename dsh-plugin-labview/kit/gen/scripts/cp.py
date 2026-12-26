import re,sys
s=open(sys.argv[1],encoding="utf-8",errors="replace").read()
i=s.find("conpane")
print("conpane idx:",i)
if i>0:
    seg=s[i-200:i+4000]
    # 打印所有 <name> 与 terminal 结构
    for m in re.finditer(r'class="(\w+)" uid="(\d+)"',seg):
        pass
    print(re.sub(r"\s+"," ",seg)[:3000])
