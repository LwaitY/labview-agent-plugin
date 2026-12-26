#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diag_netlist3.py - BDHb + FPHb -> readable block diagram netlist

Usage: python diag_netlist3.py <BDHb.xml> <FPHb.xml> [out.txt]
"""
import sys
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

PRIM_LIB = Path(r"D:\labviewAI\gen\scan\prim_lib.json")

EV_TYPE = {
    0x40000001: "Timeout",
    0x40000002: "ValueChange",
    0x40000004: "MouseDown",
    0x40000008: "MouseUp",
}


def load_prim_names():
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


def const_value(dco):
    if dco is None:
        return None
    cv = dco.findtext(".//ConstValue")
    if not cv:
        return None
    raw = cv.strip()
    try:
        b = bytes.fromhex(raw)
    except Exception:
        return raw
    if len(b) == 8:
        return "%g" % struct.unpack(">d", b)[0]
    if len(b) == 4:
        v = struct.unpack(">i", b)[0]
        return "%d" % v
    if len(b) == 2:
        return "%d" % int.from_bytes(b, "big", signed=True)
    if len(b) == 1:
        return "%d" % b[0]
    return raw


ROLE = {
    "parm": "in", "overridableParm": "OUT", "iUseDCO": "call",
    "lpTun": "loopTun", "rSR": "SRright", "lSR": "SRleft",
    "selTun": "selTun", "seqTun": "seqTun", "nmxDCO": "tun", "dmxDCO": "tun",
    "srDCO": "sr", "eventDynDCO": "evtDyn", "eventDataNode": "evtData",
}


class Heap:
    def __init__(self, path):
        self.root = ET.parse(path).getroot()
        self.defs = {}
        for e in self.root.iter():
            u = e.get("uid")
            if u is not None and e.get("class") is not None and u not in self.defs:
                self.defs[u] = e

    def resolve(self, e):
        if e is None:
            return None
        if e.get("class") is not None:
            return e
        return self.defs.get(e.get("uid"), e)


def fp_controls(fp):
    out = {}
    for e in fp.root.iter():
        cl = e.get("class")
        if cl not in ("fPDCO", "fPDCO2", "fPIndicator"):
            continue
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
        out[e.get("uid")] = (cl, cap)
    return out


def main():
    bd = Heap(sys.argv[1])
    fp = Heap(sys.argv[2]) if len(sys.argv) > 2 else None
    ctrls = fp_controls(fp) if fp else {}
    prims = load_prim_names()
    out = []
    owner = {}

    def describe(n):
        cl = n.get("class")
        if cl == "prim":
            key = "%s_%s" % (n.findtext("primResID"), n.findtext("primIndex"))
            return "prim %-22s [%s]" % (prims.get(key, "?"), key)
        if cl == "iUse":
            nm = None
            for lb in n.iter():
                if lb.tag == "label" or lb.get("class") == "label":
                    for t in lb.iter():
                        if t.tag == "text" and (t.text or "").strip():
                            nm = fix_text(t.text)
                            break
                if nm:
                    break
            return 'CALL "%s"' % nm
        if cl == "fPTerm":
            d = n.find("dco")
            du = d.get("uid") if d is not None else None
            c = ctrls.get(du)
            return "FP[%s]" % (c[1] if c and c[1] else du)
        if cl == "propNode":
            pi = [fix_text(i.findtext(".//text") or "") for i in n.findall(".//propItemInfo")]
            return "PROPNODE %s" % ([x for x in pi if x] or "")
        if cl == "sRN":
            sc = n.findtext("shortCount")
            cn = n.findtext("clumpNum")
            return "sRN(short=%s,clump=%s)" % (sc, cn)
        if cl == "eventDataNode":
            return "evtData"
        if cl == "demux":
            return "demux"
        if cl == "bDConstDCO":
            return "CONST(%s)" % const_value(n)
        if cl is None:
            return "(ref %s)" % n.get("uid")
        return str(cl)

    def terminals(n):
        res = []
        for tl in n.findall("termList"):
            for t in tl:
                if not isinstance(t.tag, str):
                    continue
                res.append(t)
        return res

    def walk(diag, depth):
        pad = "  " * depth
        refs = []
        for lst in ("zPlaneList", "nodeList"):
            le = diag.find(lst)
            if le is not None:
                refs.extend(list(le))
        seen = set()
        nodes = []
        for r in refs:
            n = bd.resolve(r)
            if n is None:
                continue
            u = n.get("uid")
            if u in seen:
                continue
            seen.add(u)
            nodes.append(n)

        for n in nodes:
            uid = n.get("uid")
            desc = describe(n)
            b = n.findtext("bounds")
            out.append("%s%s {uid=%s} %s" % (pad, desc, uid, b or ""))
            for t in terminals(n):
                dco = t.find("dco")
                if dco is None:
                    continue
                dc = dco.get("class")
                node = dco if dc else bd.defs.get(dco.get("uid"))
                if node is None:
                    node = dco
                dcl = node.get("class") if node is not None else None
                idx = (node.findtext("paramIdx") or node.findtext("parmIndex")) if node is not None else None
                owner[t.get("uid")] = (uid, desc, dcl, idx, const_value(node) if dcl == "bDConstDCO" else None)

        children = []
        for dl in diag.findall("diagramList"):
            for sub in dl:
                sd = bd.resolve(sub)
                if sd is not None and sd.get("class") == "diag":
                    children.append(("diagram", sd))
        for sl in diag.findall("sequenceList"):
            for fr in sl:
                fr = bd.resolve(fr)
                if fr is None:
                    continue
                for dl in fr.findall("diagramList"):
                    for sub in dl:
                        sd = bd.resolve(sub)
                        if sd is not None and sd.get("class") == "diag":
                            children.append(("seqframe", sd))
        for n in nodes:
            for dl in n.findall("diagramList"):
                for sub in dl:
                    sd = bd.resolve(sub)
                    if sd is not None and sd.get("class") == "diag":
                        children.append(("%s inner" % n.get("class"), sd))
            for sl in n.findall("sequenceList"):
                for fr in sl:
                    fr = bd.resolve(fr)
                    if fr is None:
                        continue
                    for dl in fr.findall("diagramList"):
                        for sub in dl:
                            sd = bd.resolve(sub)
                            if sd is not None and sd.get("class") == "diag":
                                children.append(("%s seqframe" % n.get("class"), sd))

        sigrefs = diag.find("signalList")
        sigs = [bd.resolve(s) for s in list(sigrefs)] if sigrefs is not None else []
        if sigs:
            out.append("%s    -- wires %d --" % (pad, len(sigs)))
            for i, s in enumerate(sigs, 1):
                if s is None or s.get("class") != "signal":
                    continue
                tl = s.find("termList")
                eps = []
                for t in (list(tl) if tl is not None else []):
                    tu = t.get("uid")
                    own = owner.get(tu)
                    if own is None:
                        eps.append("T%s" % tu)
                        continue
                    role, idx, cv = own[2], own[3], own[4]
                    tag = "%s{u%s}" % (own[1], own[0])
                    if role == "bDConstDCO":
                        eps.append("CONST(%s{u%s})" % (cv, own[0]))
                    elif role in ("parm", "iUseDCO") and idx:
                        eps.append("%s.in#%s" % (tag, idx))
                    elif role == "overridableParm":
                        eps.append("%s.OUT" % tag)
                    else:
                        eps.append("%s.%s" % (tag, ROLE.get(role, role)))
                out.append("%s      W%02d: %s" % (pad, i, " ==> ".join(eps)))

        for kind, sd in children:
            out.append("%s    +-- %s --" % (pad, kind))
            walk(sd, depth + 2)

    for ch in bd.root:
        if ch.get("class") == "diag":
            out.append("=== FP controls ===")
            for u, (cl, cap) in sorted(ctrls.items(), key=lambda x: int(x[0])):
                out.append("  uid=%-5s %-10s %s" % (u, cl, cap))
            out.append("=== top diagram ===")
            walk(ch, 0)

    out.append("=== event frames ===")
    for e in bd.root.iter():
        if e.get("class") == "EventSpec":
            typ = int(e.findtext("type") or 0)
            duid = e.findtext("ddoUID")
            c = ctrls.get(duid)
            out.append("  frame=%s %s src=%s(%s)" % (
                e.findtext("diagramIdx"), EV_TYPE.get(typ, hex(typ)), duid, c[1] if c else "?"))

    dst = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(sys.argv[1]).with_suffix(".netlist3.txt")
    dst.write_text("\n".join(out), encoding="utf-8")
    print("wrote", dst, len(out))


if __name__ == "__main__":
    main()
