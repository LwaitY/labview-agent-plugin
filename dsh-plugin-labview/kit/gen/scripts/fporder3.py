import sys, re
p=sys.argv[1]
raw=open(p,encoding='utf-8',errors='replace').read()
# 按 fPDCO 元素切块（非自闭合），抓 name / caption 之类字符串
blocks=re.findall(r'<SL__arrayElement class="fPDCO" uid="(\d+)">(.*?)\n\s*</SL__arrayElement>', raw, re.S)
print("count",len(blocks))
for uid,body in blocks:
    strs=re.findall(r'<text>([^<]*)</text>', body)
    names=re.findall(r'<name>([^<]*)</name>', body)
    print("fPDCO#%-5s text=%s name=%s len=%d"%(uid,strs[:6],names[:3],len(body)))
