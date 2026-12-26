#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_wire.py — 给定 BDHb/FPHb 与目标（常量值或控件名），打印该端点所在网线的全部端点。
用法: python probe_wire.py <BDHb.xml> <FPHb.xml> const <值> | fp <控件名>
"""
import sys, json, struct
import xml.etree.ElementTree as ET
from pathlib import Path

PRIM_LIB = Path(r"D:\labviewAI\gen\scan\prim_lib.json")


def prim_names():
    try:
        d = json.loads(PRIM_LIB.read_text(encoding="utf-8"))
    except Exception:
        return {}
    m = {}
    for k, v in d.get("prims", {}).items():
        m[k] = v["name"]
    for k, v in d.get("unverified_catalog", {}).items():
        m.setdefault(k, v["name"] + "?")
    return m


def fix_text(s):
    if not s:
        return s
    s = s.strip().strip('"')
    if all(ord(c) < 128 for c in s):
        return s
    for enc in ("mac_roman", "latin-1", "cp437"):
        try:
            b = s.encode(enc)
        except Exception:
            continue
        for dec in ("gb18030", "gbk", "utf-8"):
            try:
                t = b.decode(dec)
            except Exception:
                continue
            if t and not any(0x80 <= ord(c) <= 0xFF for c in t):
                return t
    return s


def cval(dco):
    cv = dco.findtext(".//ConstValue")
    if not cv:
        return None
    try:
        b = bytes.fromhex(cv.strip())
    except Exception:
        return cv.strip()
    if len(b) == 8:
        return "%g" % struct.unpack(">d", b)[0]
    if len(b) == 4:
        return "%d" % struct.unpack(">i", b)[0]
    if len(b) == 2:
        return "%d" % int.from_bytes(b, "big", signed=True)
    if len(b) == 1:
        return "%d" % b[0]
    return cv.strip()


def main():
    bd = ET.parse(sys.argv[1]).getroot()
    fp = ET.parse(sys.argv[2]).getroot()
    mode, arg = sys.argv[3], sys.argv[4]
    pn = prim_names()

    defs = {}
    for e in bd.iter():
        u = e.get("uid")
        if u is not None and e.get("class") is not None and u not in defs:
            defs[u] = e

    # 控件名
    caps = {}
    for e in fp.iter():
        if e.get("class") in ("fPDCO", "fPDCO2", "fPIndicator"):
            for lb in e.iter():
                if lb.get("class") != "label":
                    continue
                for t in lb.iter():
                    if t.tag == "text" and (t.text or "").strip():
                        caps[e.get("uid")] = fix_text(t.text)
                        break

    terms = {}   # term uid -> (owner, term class, dco)
    for e in bd.iter():
        tl = e.find("termList")
        if tl is None:
            continue
        for t in tl:
            if not isinstance(t.tag, str):
                continue
            terms[t.get("uid")] = (e, t)

    def path_of(e):
        # 向上找所属 diag 的层级说明
        return ""

    def describe_owner(o):
        cl = o.get("class")
        if cl == "prim":
            k = "%s_%s" % (o.findtext("primResID"), o.findtext("primIndex"))
            return "prim %s(%s) uid=%s" % (pn.get(k, "?"), k, o.get("uid"))
        if cl == "iUse":
            nm = None
            for lb in o.iter():
                if lb.tag == "label" or lb.get("class") == "label":
                    for t in lb.iter():
                        if t.tag == "text" and (t.text or "").strip():
                            nm = fix_text(t.text)
                            break
                if nm:
                    break
            return 'SUBVI "%s" uid=%s' % (nm, o.get("uid"))
        if cl == "fPTerm":
            d = o.find("dco")
            du = d.get("uid") if d is not None else None
            return 'FP[%s] uid=%s' % (caps.get(du, du), o.get("uid"))
        if cl == "sRN":
            return "sRN uid=%s" % o.get("uid")
        if cl == "bDConstDCO":
            return "CONST(%s) uid=%s" % (cval(o), o.get("uid"))
        if cl in ("whileLoop", "caseStruct", "flatSequence", "eventStruct"):
            return "%s uid=%s" % (cl, o.get("uid"))
        return "%s uid=%s" % (cl, o.get("uid"))

    def endpoint(term_uid):
        own = terms.get(term_uid)
        if own is None:
            return "T%s(未归属)" % term_uid
        e, t = own
        dco = t.find("dco")
        dc = dco.get("class") if dco is not None else None
        idx = None
        if dco is not None:
            idx = dco.findtext("paramIdx") or dco.findtext("parmIndex")
            if dc is None:
                dr = defs.get(dco.get("uid"))
                if dr is not None:
                    dc = dr.get("class")
        extra = ""
        if dc == "bDConstDCO":
            extra = "=%s" % cval(dco if dco.get("class") else defs.get(dco.get("uid")))
        elif dc == "seqTun":
            dr = defs.get(dco.get("uid"))
            tb = dr.findtext("termBounds") if dr is not None else ""
            extra = "[seqTun]"
        role = {"parm": "in", "overridableParm": "OUT", "iUseDCO": "call",
                "seqTun": "seqTun", "lSR": "SR左", "rSR": "SR右"}.get(dc, str(dc))
        return "%s  .%s%s%s" % (describe_owner(e), role,
                                ("#%s" % idx) if idx else "", extra)

    # 找目标 term
    targets = []
    for tu, (o, t) in terms.items():
        dco = t.find("dco")
        if dco is None:
            continue
        dc = dco.get("class")
        node = dco if dc else defs.get(dco.get("uid"))
        if node is None:
            continue
        if mode == "const" and node.get("class") == "bDConstDCO":
            v = cval(node)
            if v is not None and v.strip().lstrip("-0") == arg.strip().lstrip("-0"):
                targets.append(tu)
        if mode == "fp" and o.get("class") == "fPTerm":
            d = o.find("dco")
            if caps.get(d.get("uid")) == arg:
                targets.append(tu)

    print("命中端点 %d 个" % len(targets))
    sigs = [e for e in bd.iter() if e.get("class") == "signal"]
    for tu in targets:
        print("\n== 端点 T%s (%s)" % (tu, endpoint(tu)))
        for s in sigs:
            tl = s.find("termList")
            if tl is None:
                continue
            uids = [x.get("uid") for x in tl]
            if tu not in uids:
                continue
            print("   网线 %s:" % s.get("uid"))
            for u in uids:
                print("      - %s" % endpoint(u))


if __name__ == "__main__":
    main()
