#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sig.py — 生成 VI 框图的语义签名（用于两版本 diff）
用法: python sig.py <BDHb.xml> <FPHb.xml> > sig.txt
"""
import sys, json, re, struct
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
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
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


def const_value(dco):
    cv = dco.findtext(".//ConstValue")
    if not cv:
        return None
    raw = cv.strip()
    try:
        b = bytes.fromhex(raw)
    except Exception:
        return raw
    if len(b) == 8:
        v = struct.unpack(">d", b)[0]
        return ("%g" % v)
    if len(b) == 4:
        v = struct.unpack(">i", b)[0]
        return "%d" % v
    if len(b) == 2:
        return "%d" % int.from_bytes(b, "big", signed=True)
    if len(b) == 1:
        return "%d" % b[0]
    return raw


def main():
    bd = ET.parse(sys.argv[1]).getroot()
    fp = ET.parse(sys.argv[2]).getroot()
    pn = prim_names()
    lines = []

    for e in fp.iter():
        if e.get("class") in ("fPDCO", "fPDCO2", "fPIndicator"):
            cap = None
            for lb in e.iter():
                if lb.get("class") != "label":
                    continue
                for t in lb.iter():
                    if t.tag == "text" and (t.text or "").strip():
                        cap = fix_text(t.text)
                        break
                if cap:
                    break
            lines.append("FP\t%s" % cap)

    for e in bd.iter():
        cl = e.get("class")
        if cl == "prim":
            key = "%s_%s" % (e.findtext("primResID"), e.findtext("primIndex"))
            lines.append("PRIM\t%s\t%s" % (key, pn.get(key, "?")))
        elif cl == "iUse":
            nm = None
            for lb in e.iter():
                if lb.tag == "label" or lb.get("class") == "label":
                    for t in lb.iter():
                        if t.tag == "text" and (t.text or "").strip():
                            nm = fix_text(t.text)
                            break
                if nm:
                    break
            lines.append("SUBVI\t%s" % nm)
        elif cl == "bDConstDCO":
            v = const_value(e)
            if v is None and e.find(".//stdBool") is not None:
                v = "bool"
            lines.append("CONST\t%s" % v)
        elif cl == "EventSpec":
            lines.append("EVT\tframe=%s\ttype=%s\tsrc=%s" % (
                e.findtext("diagramIdx"), e.findtext("type"), e.findtext("ddoUID")))
        elif cl in ("whileLoop", "forLoop", "caseStruct", "flatSequence", "eventStruct",
                    "sRN", "demux", "propNode", "seqFrame", "diag", "nodeList",
                    "signalList", "signal", "term", "fPTerm", "eventDataNode"):
            pass
        elif cl is not None:
            lines.append("NODE\t%s" % cl)

    for l in sorted(lines):
        print(l)


if __name__ == "__main__":
    main()
