import re, sys, struct

path = sys.argv[1]; sel = sys.argv[2]
txt = open(path, encoding='utf-8', errors='replace').read()

def block_at(pos, tag='SL__arrayElement'):
    dep = 1; p = pos
    while dep > 0:
        n = re.search(r'</?%s\b[^>]*?(/?)>' % tag, txt[p:])
        if not n: break
        g = n.group(0); p2 = p + n.end()
        if g.endswith('/>'): p = p2; continue
        dep += -1 if g.startswith('</') else 1
        p = p2
    return txt[pos:p]

def block_of(cls, uid):
    m = re.search(r'<SL__arrayElement\s+class="%s"\s+uid="%s"' % (cls, uid), txt)
    if not m: return None
    return block_at(m.end())

sb = block_of('select', sel)
print("select#%s block %d chars" % (sel, len(sb)))

# case diagram uids in order, from diagramList
dl = re.search(r'<diagramList[^>]*>(.*?)</diagramList>', sb, re.S)
order = []
if dl:
    order = re.findall(r'class="diag"\s+uid="(\d+)"', dl.group(1))
print("diagramList order:", order)

# case labels
labels = re.findall(r'<SL__arrayElement class="selLabel".*?<text>([^<]*)</text>', sb, re.S)
print("selLabels:", labels)

# SelectorRange starts
ser = re.search(r'<SelectorRangeArray32[^>]*>(.*?)</SelectorRangeArray32>', sb, re.S)
if ser:
    print("range starts:", re.findall(r'<start>(-?\d+)</start>', ser.group(1)))

def gbk(h):
    try: return bytes.fromhex(h).decode('gbk', 'replace')
    except Exception: return ''

def f64(h):
    try:
        if len(h) == 16: return struct.unpack('>d', bytes.fromhex(h))[0]
        if len(h) == 8: return struct.unpack('>i', bytes.fromhex(h))[0]
        if len(h) == 4: return struct.unpack('>h', bytes.fromhex(h))[0]
    except Exception:
        pass
    return None

for uid in order:
    b = block_of('diag', uid)
    if b is None:
        print("\ndiag#%s MISSING" % uid); continue
    consts = re.findall(r'<SL__arrayElement class="stdNum" uid="(\d+)"(.*?)(?=<SL__arrayElement class="(?!term)|</SL__arrayElement>\s*$)', b, re.S)
    print("\n=== diag#%s : %d chars, stdNum=%d ===" % (uid, len(b), len(consts)))
    for (cu, cbody) in consts:
        cv = re.search(r'<ConstValue>([0-9A-Fa-f]*)</ConstValue>', cbody)
        if cv:
            h = cv.group(1)
            print("   stdNum#%-5s ConstValue=%-20s num=%s gbk=%s" % (cu, h, f64(h), gbk(h)[:16]))
        else:
            print("   stdNum#%-5s (no ConstValue in own range)" % cu)
    # any ConstValue at all
    allcv = re.findall(r'<ConstValue>([0-9A-Fa-f]*)</ConstValue>', b)
    print("   all ConstValue count=%d : %s" % (len(allcv), allcv[:12]))
