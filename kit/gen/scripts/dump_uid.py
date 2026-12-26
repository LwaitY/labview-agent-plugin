# -*- coding: utf-8 -*-
"""Dump everything in a BDHb XML that carries a given uid (node definitions + all references).
Usage: python gen\scripts\dump_uid.py <BDHb.xml> <uid> [uid2 ...]
"""
import sys
import xml.etree.ElementTree as ET

def tag(el):
    return el.tag.split('}')[-1]

def fix(s):
    if s is None:
        return ''
    s = s.strip()
    try:
        return s.encode('mac_roman').decode('gb18030')
    except Exception:
        return s

def brief(el, depth=0, maxd=6, out=None):
    if out is None:
        out = []
    if depth > maxd:
        return out
    t = tag(el)
    cls = el.get('class')
    uid = el.get('uid')
    txt = (el.text or '').strip()
    head = '  ' * depth + t
    if cls:
        head += '[' + cls + ']'
    if uid:
        head += '#uid=' + uid
    if txt and len(txt) < 120:
        head += ' = ' + repr(fix(txt))
    out.append(head)
    for c in el:
        brief(c, depth + 1, maxd, out)
    return out

def main():
    path = sys.argv[1]
    uids = set(sys.argv[2:])
    root = ET.parse(path).getroot()
    parents = {}
    for p in root.iter():
        for c in p:
            parents[c] = p
    for uid in uids:
        print('#' * 70)
        print('UID', uid)
        hits = [e for e in root.iter() if e.get('uid') == uid]
        print('occurrences:', len(hits))
        for i, e in enumerate(hits):
            print('--- occurrence %d (tag=%s class=%s)' % (i, tag(e), e.get('class')))
            for line in brief(e):
                print(line)
            # parent chain
            chain = []
            p = parents.get(e)
            while p is not None and len(chain) < 8:
                chain.append('%s[%s]' % (tag(p), p.get('class') or ''))
                p = parents.get(p)
            print('    parent chain:', ' < '.join(chain))

if __name__ == '__main__':
    main()
