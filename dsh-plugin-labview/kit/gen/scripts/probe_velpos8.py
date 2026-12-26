import re, io
p = r"D:\labviewAI\gen\extract\velpos\main_BDHb.xml"
s = open(p, encoding="utf-8", errors="replace").read()
out = io.StringIO()

# For each <select ...> block, extract diagram uids in order and selString texts in order
for m in re.finditer(r'<SL__arrayElement class="select" uid="(\d+)">', s):
    uid = m.group(1)
    end = s.find('</SL__arrayElement>', m.end())
    # crude: take next 60000 chars, find diagramList children and selString texts before next select end
    seg = s[m.end():m.end()+80000]
    # find where the select element ends by counting nested arrayElements
    depth = 1
    i = m.end()
    while i < len(s) and depth > 0:
        nxt_open = s.find('<SL__arrayElement', i)
        nxt_close = s.find('</SL__arrayElement>', i)
        if nxt_close == -1:
            break
        if nxt_open != -1 and nxt_open < nxt_close:
            depth += 1
            i = nxt_open + 1
        else:
            depth -= 1
            i = nxt_close + len('</SL__arrayElement>')
    body = s[m.end():i]
    diagrams = re.findall(r'<SL__arrayElement class="diag" uid="(\d+)">', body)
    texts = re.findall(r'<selString[^>]*uid="(\d+)">.*?<text>(.*?)</text>', body, re.S)
    ranges = re.findall(r'<SelectorRange>\s*<start>(-?\d+)</start>', body)
    out.write("select %s: diagrams=%s ranges=%s texts=%s\n" % (uid, diagrams, ranges, [t[1] for t in texts]))
print(out.getvalue()[:4000])
