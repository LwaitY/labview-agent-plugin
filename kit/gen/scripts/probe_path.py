# -*- coding: utf-8 -*-
"""解码 BDHb 里的路径常量 ConstValue，对比新旧 VI"""
import re, sys, binascii


def decode_path(hexstr):
    b = binascii.unhexlify(hexstr)
    # 去掉已知的类型头
    out = []
    i = 0
    # 找 "Sabs" / "Srel" / "Svol"
    m = b.find(b'Sabs')
    kind = None
    if m >= 0:
        kind = b[m:m + 4].decode()
        i = m + 4
    elif b.find(b'Srel') >= 0:
        m = b.find(b'Srel'); kind = b'Srel'; i = m + 4
    if kind:
        # 跳过若干填充字节，然后按 <len><utf8><00> 解析组件
        comps = []
        j = i
        while j < len(b):
            ln = b[j]
            if ln == 0:
                j += 1
                continue
            seg = b[j + 1:j + 1 + ln]
            if len(seg) < ln or any(c < 9 for c in seg):
                break
            try:
                comps.append(seg.decode('utf-8'))
            except UnicodeDecodeError:
                break
            j += 1 + ln
            if j < len(b) and b[j] == 0:
                j += 1
        return kind, comps, b[:12].hex()
    # 退化：直接抽可打印/UTF8 段
    return None, [b.decode('utf-8', 'replace')], b[:12].hex()


for p in sys.argv[1:]:
    s = open(p, encoding='utf-8', errors='replace').read()
    print("=" * 20, p)
    for m in re.finditer(r'<ConstValue>([0-9A-Fa-f]+)</ConstValue>', s):
        v = m.group(1)
        if len(v) > 40 and ('50544832' in v or '53616273' in v):
            kind, comps, head = decode_path(v)
            print("  head=%s kind=%s" % (head, kind))
            print("    comps =", comps)
