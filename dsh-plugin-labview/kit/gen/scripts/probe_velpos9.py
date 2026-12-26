import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

OPEN_RE = re.compile(r'<SL__arrayElement\b[^>]*?(/?)>')

def elem_range(start_pos):
    # start_pos points at the '<' of an opening SL__arrayElement (non self-closing)
    i = start_pos
    depth = 0
    while i < len(s):
        m = OPEN_RE.search(s, i)
        if not m:
            return None
        if m.group(1) == '/':
            if depth == 0:
                return None
            i = m.end()
            continue
        depth += 1
        i = m.end()
        if depth == 1:
            first_open_end = i
        j = s.find('</SL__arrayElement>', i)
        # find next tag of interest
        m2 = OPEN_RE.search(s, i)
        if m2 and (j == -1 or m2.start() < j):
            continue
        depth -= 1
        i = j + len('</SL__arrayElement>')
        if depth == 0:
            return first_open_end, i
    return None

for uid in ["306", "2239", "1113", "2934"]:
    cls = "select" if uid != "2934" else "eventStruct"
    pos = s.find('<SL__arrayElement class="%s" uid="%s">' % (cls, uid))
    r = elem_range(pos)
    if not r:
        out.write("### %s %s NOT FOUND\n" % (cls, uid)); continue
    body = s[pos:r[1]]
    diagrams = re.findall(r'<SL__arrayElement class="diag" uid="(\d+)">', body)
    texts = re.findall(r'<selString[^>]*>.*?<text>(.*?)</text>', body, re.S)
    ranges = re.findall(r'<start>(-?\d+)</start>', body)
    out.write("### %s %s len=%d\n  diagrams=%s\n  starts=%s\n  labels=%s\n" % (cls, uid, len(body), diagrams, ranges, texts))
print(out.getvalue()[:6000])
