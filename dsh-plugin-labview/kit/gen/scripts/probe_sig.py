# -*- coding: utf-8 -*-
"""Trace a term uid in a BDHb XML: find its signal (wire) and print all endpoints
with the owning node (class, subVI name, FP control name).
Usage: python gen/scripts/probe_sig.py <BDHb.xml> <FPHb.xml> <uid> [uid ...]
"""
import sys
import xml.etree.ElementTree as ET

def tag(el):
    return el.tag.split('}')[-1]

def cls(el):
    return el.get('class') or ''

def fix(s):
    if s is None:
        return ''
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1]
    for enc in ('mac_roman', 'latin-1'):
        try:
            return s.encode(enc).decode('gb18030')
        except Exception:
            continue
    return s

def fp_names(fphb):
    names = {}
    try:
        root = ET.parse(fphb).getroot()
    except Exception:
        return names
    for el in root.iter():
        if tag(el) == 'SL__arrayElement' and cls(el) == 'fPDCO':
            uid = el.get('uid')
            nm = None
            for sub in el.iter():
                if tag(sub) == 'SL__arrayElement' and cls(sub) in ('label', 'bdLabel'):
                    tx = sub.find('.//text')
                    if tx is not None and tx.text:
                        nm = fix(tx.text)
                        break
            if nm:
                names[uid] = nm
    return names

def build_parents(root):
    par = {}
    for p in root.iter():
        for c in p:
            par[c] = p
    return par

def owner_node(term_el, par):
    cur = term_el
    while cur is not None:
        p = par.get(cur)
        if p is None:
            return None
        if cls(p) == 'termList' or tag(p) == 'termList':
            return par.get(p)
        cur = p
    return None

def subvi_name(owner):
    for sub in owner.iter():
        if tag(sub) in ('LinkSaveQualName', 'qualName') and sub.text:
            return fix(sub.text)
    return None

def describe(owner, names):
    if owner is None:
        return '?'
    c = cls(owner)
    uid = owner.get('uid')
    extra = ''
    if c == 'fPTerm' or tag(owner) == 'fPTerm':
        dco = None
        for sub in owner:
            if tag(sub) == 'dco':
                dco = sub.get('uid')
        extra = ' -> FP[' + names.get(dco, 'dcoUid=' + str(dco)) + ']'
    else:
        nm = subvi_name(owner)
        if nm:
            extra = ' "' + nm + '"'
        else:
            for sub in owner.iter():
                if tag(sub) == 'bdLabel':
                    tx = sub.find('.//text')
                    if tx is not None and tx.text:
                        extra = ' label=' + fix(tx.text)
                        break
            if not extra:
                # constant value?
                for sub in owner.iter():
                    if tag(sub) == 'ConstValue' and sub.text:
                        extra = ' C=' + sub.text.strip()
                        break
    prim = ''
    for sub in owner.iter():
        if tag(sub) == 'primResID' and sub.text:
            prim = ' prim=' + sub.text.strip()
            break
    return '%s%s%s#%s' % (c or tag(owner), prim, extra, uid)

def main():
    bd, fp = sys.argv[1], sys.argv[2]
    want = set(sys.argv[3:])
    names = fp_names(fp)
    root = ET.parse(bd).getroot()
    par = build_parents(root)
    nsig = 0
    for sig in root.iter():
        if cls(sig) != 'signal':
            continue
        nsig += 1
        tl = None
        for c in sig:
            if tag(c) == 'termList':
                tl = c
        if tl is None:
            continue
        terms = list(tl)
        uids = set(t.get('uid') for t in terms)
        if not (want & uids):
            continue
        print('=== signal uid=%s endpoints=%d' % (sig.get('uid'), len(terms)))
        for t in terms:
            mark = '  * ' if t.get('uid') in want else '    '
            print(mark + 'term#%-6s %s' % (t.get('uid'), describe(owner_node(t, par), names)))
    print('signals scanned:', nsig)

if __name__ == '__main__':
    main()
