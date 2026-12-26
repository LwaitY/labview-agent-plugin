import re, sys

path = sys.argv[1]; want = sys.argv[2]
txt = open(path, encoding='utf-8', errors='replace').read()

def block_of(cls, uid):
    m = re.search(r'<SL__arrayElement\s+class="%s"\s+uid="%s"' % (cls, uid), txt)
    if not m: return None
    s = m.start(); dep = 1; p = m.end()
    while dep > 0:
        n = re.search(r'</?SL__arrayElement\b[^>]*?(/?)>', txt[p:])
        if not n: break
        g = n.group(0); p2 = p + n.end()
        if g.endswith('/>'): p = p2; continue
        dep += -1 if g.startswith('</') else 1
        p = p2
    return txt[s:p]

def tree(cls, uid, maxdepth=2):
    b = block_of(cls, uid)
    if b is None:
        print("not found"); return
    print("### %s#%s  (%d chars)" % (cls, uid, len(b)))
    stack = []
    for m in re.finditer(r'<SL__arrayElement\s+class="([A-Za-z_0-9]+)"\s+uid="(\d+)"|</SL__arrayElement>', b):
        if m.group(0).startswith('</'):
            if stack: stack.pop()
        else:
            dep = len(stack)
            c, u = m.group(1), m.group(2)
            if dep <= maxdepth:
                # own terms: those before first nested non-term element
                sub = b[m.end():m.end()+4000]
                stop = re.search(r'<SL__arrayElement\s+class="(?!term)[A-Za-z_0-9]+"', sub)
                cut = stop.start() if stop else len(sub)
                own = re.findall(r'class="term"\s+uid="(\d+)"', sub[:cut])
                cv = re.search(r'<ConstValue>([0-9A-Fa-f]*)</ConstValue>', sub[:cut+600])
                tx = re.findall(r'<text>([^<]*)</text>', sub[:cut])
                print("%s%-6s #%-6s terms=%-28s const=%-18s text=%s" % (
                    '  '*dep, c, u, ','.join(own)[:28], cv.group(1) if cv else '', tx[:2]))
            stack.append(c)

tree(sys.argv[3], sys.argv[4], int(sys.argv[5]) if len(sys.argv) > 5 else 2)
