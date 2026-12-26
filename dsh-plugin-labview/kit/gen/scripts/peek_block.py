#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印某个 class 的元素原文块（按深度配对），用于探查 XML 结构。

用法:
  python peek_block.py <xml> <class> [--limit N] [--maxchars N]
"""
import re
import sys
from pathlib import Path

TAG = re.compile(r'<(/?)([A-Za-z_0-9:]+)([^>]*?)(/?)>')


def blocks(text, cls):
    out = []
    for m in TAG.finditer(text):
        if m.group(1) or m.group(4):
            continue
        attrs = m.group(3)
        if 'class="%s"' % cls not in attrs:
            continue
        depth = 1
        pos = m.end()
        for m2 in TAG.finditer(text, m.end()):
            if m2.group(2) != m.group(2):
                continue
            if m2.group(1):
                depth -= 1
                if depth == 0:
                    pos = m2.end()
                    break
            elif not m2.group(4):
                depth += 1
        out.append(text[m.start():pos])
    return out


def main():
    xml = Path(sys.argv[1])
    cls = sys.argv[2]
    limit = 1
    maxchars = 2500
    a = sys.argv[3:]
    if '--limit' in a:
        limit = int(a[a.index('--limit') + 1])
    if '--maxchars' in a:
        maxchars = int(a[a.index('--maxchars') + 1])
    text = xml.read_text(encoding='utf-8', errors='replace')
    bs = blocks(text, cls)
    print('total %s blocks: %d' % (cls, len(bs)))
    for i, b in enumerate(bs[:limit]):
        print('======= #%d (%d chars) =======' % (i, len(b)))
        print(b[:maxchars])


if __name__ == '__main__':
    main()
