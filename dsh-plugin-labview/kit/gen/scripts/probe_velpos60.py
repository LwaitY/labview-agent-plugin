# -*- coding: utf-8 -*-
"""velpos5 专查：sig 1260 来源 / 开关接线 / 读位置链 / CASE#3168 真假分支 / 状态初值"""
import sys, re
path = sys.argv[1] if len(sys.argv) > 1 else r"D:\labviewAI\gen\extract\velpos5\main_BDHb.xml"
s = open(path, encoding="utf-8", errors="replace").read()


def block(uid, cls=None):
    """取 <SL__arrayElement ... uid="uid"> ... </SL__arrayElement> 的原文（深度配对，处理自闭合）"""
    pat = re.compile(r'<SL__arrayElement\b[^>]*\buid="%s"[^>]*>' % re.escape(str(uid)))
    m = pat.search(s)
    if not m:
        return ""
    start = m.start()
    i = m.end()
    depth = 1
    token = re.compile(r'<(/?)SL__arrayElement\b[^>]*?(/?)>')
    while depth > 0:
        t = token.search(s, i)
        if not t:
            break
        if t.group(1) == '/':
            depth -= 1
        elif not t.group(2):
            depth += 1
        i = t.end()
    return s[start:i]


def hdr(frag):
    m = re.search(r'<SL__arrayElement\b([^>]*)>', frag)
    return m.group(1).strip() if m else ""


# 1) 所有 signal，看 sig 1260 / 3206 / 4108
print("=== signals 1260 / 3206 / 4108 ===")
for sig in re.finditer(r'<signal\b[^>]*uid="(\d+)"[^>]*>(.*?)</signal>', s, re.S):
    if sig.group(1) in ("1260", "3206", "4108"):
        terms = re.findall(r'<SL__arrayElement\b[^>]*\buid="(\d+)"\s*/?>', sig.group(2))
        print("sig", sig.group(1), "->", terms)

# 2) 开关 fPTerm#1467 出现在哪些 signal 里
print("\n=== fPTerm#1467 (开关) 相关 signal ===")
for sig in re.finditer(r'<signal\b[^>]*uid="(\d+)"[^>]*>(.*?)</signal>', s, re.S):
    terms = re.findall(r'<SL__arrayElement\b[^>]*\buid="(\d+)"\s*/?>', sig.group(2))
    if "1467" in terms:
        print("sig", sig.group(1), "->", terms)
        for t in terms:
            if t != "1467":
                f = block(t)
                print("    term", t, ":", hdr(f)[:150])

# 3) 读位置链关键 prim 的端子接线
print("\n=== prim terms ===")
for uid in (2711, 2968, 3049, 3081, 4079, 4920):
    f = block(uid)
    print("PRIM", uid, hdr(f)[:120])
    for m in re.finditer(r'<SL__arrayElement\b([^>]*)>(.*?)</SL__arrayElement>', f, re.S):
        a = m.group(1)
        if 'dco' not in a and 'parmIndex' not in a:
            continue
        tu = re.search(r'uid="(\d+)"', a)
        print("   term", tu.group(1) if tu else "?", a.strip()[:160])
    print()

# 4) CASE#3168 两个分支的 SelectorRange 顺序
print("=== select 3168 / 306 ranges ===")
f = block(3168)
print("3168 ranges:", re.findall(r'<start>(-?\d+)</start>', f))
print("3168 labels:", re.findall(r'<selString>(.*?)</selString>', f, re.S))
f = block(306)
print("306 ranges:", re.findall(r'<start>(-?\d+)</start>', f))
print("306 labels:", [x.strip() for x in re.findall(r'<selString>(.*?)</selString>', f, re.S)])

# 5) 输出隧道 4172 存不存在
print("\n=== 4172 exists? ===", bool(block(4172)))
for sig in re.finditer(r'<signal\b[^>]*uid="(\d+)"[^>]*>(.*?)</signal>', s, re.S):
    terms = re.findall(r'<SL__arrayElement\b[^>]*\buid="(\d+)"\s*/?>', sig.group(2))
    if "4172" in terms:
        print("sig", sig.group(1), "->", terms)
