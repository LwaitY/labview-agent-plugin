import json, sys, re
p = r"D:\labviewAI\gen\scan\prim_lib.json"
try:
    d = json.load(open(p, encoding="utf-8"))
except Exception as e:
    print("load failed:", e); sys.exit()

flat = []
def walk(o):
    if isinstance(o, dict):
        flat.append(o)
        for v in o.values(): walk(v)
    elif isinstance(o, list):
        for v in o: walk(v)
walk(d)
print("total records:", len(flat))
wanted = {"1058", "1074", "1302", "1111", "1110", "1051", "1052", "1053", "1054", "1057", "1043"}
for o in flat:
    s = json.dumps(o, ensure_ascii=False)
    for w in wanted:
        if re.search(r'"%s"' % w, s) and re.search(r'(res|Res)[Ii][Dd]', s):
            print(w, "::", s[:260])
            break
