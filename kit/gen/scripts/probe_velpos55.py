import re, sys, struct

path = sys.argv[1]
txt = open(path, encoding='utf-8', errors='replace').read()

SKIP = ('term', 'signal', 'label', 'Image', 'cosm', 'multiCosm', 'annex', 'textHair', 'fontRun',
        'parm', 'SelectorRange', 'propItem', 'propItemInfo', 'nmxDCO', 'stdNum', 'bDConstDCO',
        'numLabel', 'stdString', 'stdBool')

nodes = []
stack = []
tok = re.compile(r'<SL__arrayElement\s+class="([A-Za-z_0-9]+)"\s+uid="(\d+)"|</SL__arrayElement>')
for m in tok.finditer(txt):
    if m.group(0).startswith('</'):
        if stack:
            st, cls, uid, dep = stack.pop()
            nodes.append((st, m.end(), cls, uid, dep))
    else:
        stack.append((m.start(), m.group(1), m.group(2), len(stack)))

container = [n for n in nodes if n[2] not in SKIP]

def chain(pos):
    c = [n for n in container if n[0] <= pos < n[1]]
    c.sort(key=lambda n: n[0] - n[1], reverse=True)
    return ["%s#%s" % (n[2], n[3]) for n in c]

def f64(h):
    try:
        if len(h) == 16:
            v = struct.unpack('>d', bytes.fromhex(h))[0]
            return repr(v)
        if len(h) == 8: return str(struct.unpack('>i', bytes.fromhex(h))[0])
        if len(h) == 4: return str(struct.unpack('>h', bytes.fromhex(h))[0])
    except Exception:
        pass
    return '?'

def gbk(h):
    try: return bytes.fromhex(h).decode('gbk', 'replace')
    except Exception: return ''

print("=== every ConstValue with owner chain ===")
for m in re.finditer(r'<ConstValue>([0-9A-Fa-f]*)</ConstValue>', txt):
    h = m.group(1)
    ch = chain(m.start())
    # find nearest term uid before this point inside same node
    print("%-20s %-22s | %s" % (h, (f64(h) if len(h) in (4, 8, 16) else gbk(h)[:20]), ' < '.join(ch[-5:])))

print("\n=== stdNum blocks ===")
for m in re.finditer(r'<SL__arrayElement class="stdNum" uid="(\d+)"', txt):
    uid = m.group(1)
    ch = chain(m.start())
    print("stdNum#%s : %s" % (uid, ' < '.join(ch[-5:])))
