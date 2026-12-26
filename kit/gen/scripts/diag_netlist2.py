#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diag_netlist2.py — BDHb/FPHb -> 可读框图网表

用法: python diag_netlist2.py <BDHb.xml> <FPHb.xml> [out.txt]
"""
import sys
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

PRIM_LIB = Path(r"D:\labviewAI\gen\scan\prim_lib.json")

STRUCT_WITH_DIAGRAM = {
    "whileLoop", "forLoop", "caseStruct", "timedLoop", "eventStruct",
    "flatSequence", "sequenceFrame", "diag", "feedbackNode",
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
        m[k] = v["name"] + "?"
    return m


def fix_text(s):
    if not s:
        return s
    if all(ord(c) < 128 for c in s):
        return s
    for enc in ("gbk", "utf-8"):
        try:
            return s.encode("latin-1").decode(enc)
        except Exception:
            continue
    return s


def parse_bounds(t):
    if not t:
        return None
    m = re.match(r"\((-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\)", t.strip())
    return tuple(int(x) for x in m.groups()) if m else None


class Heap:
    def __init__(self, path):
        self.root = ET.parse(path).getroot()
        self.defs = {}
        self.parent = {}
        for e in self.root.iter():
            for c in e:
                self.parent[id(c)] = e
        for e in self.root.iter():
            u = e.get("uid")
            if u is None:
                continue
            if e.get("class") is not None and u not in self.defs:
                self.defs[u] = e

    def resolve(self, e):
        """若 e 只是 uid 引用，返回其定义元素。"""
        if e.get("class") is None and len(list(e)) == 0:
            d = self.defs.get(e.get("uid"))
            return d if d is not None else e
        return e


def fp_names(fphb):
    """FPHb: uid -> 控件名（label 文本）"""
    out = {}
    for e in fphb.root.iter():
        if e.tag != "label" and e.get("class") != "label":
            continue
        t = e.find(".//text")
        if t is None or not t.text:
            continue
        txt = fix_text(t.text.strip().strip('"'))
        # 向上找最近的有 class 的祖先
        cur = e
        while id(cur) in fphb.parent:
            cur = fphb.parent[id(cur)]
            if cur.get("class"):
                out[cur.get("uid")] = txt
                break
    return out


def const_value(dco):
    cv = dco.findtext(".//ConstValue")
    if not cv:
        sb = dco.find(".//stdBool")
        if sb is not None:
            return "bool"
        return None
    raw = cv.strip()
    try:
        b = bytes.fromhex(raw)
    except Exception:
        return raw
    if len(b) == 8:
        return "%g (DBL)" % struct.unpack(">d", b)[0]
    if len(b) == 4:
        v = struct.unpack(">i", b)[0]
        u = struct.unpack(">I", b)[0]
        if 0 <= v <= 100000:
            return "%d (I32)" % v
        return "0x%08X (I32)" % u
    if len(b) == 2:
        return "%d (I16)" % int.from_bytes(b, "big", signed=True)
    return raw


def main():
    bd = Heap(sys.argv[1])
    fp = Heap(sys.argv[2]) if len(sys.argv) > 2 else None
    names = fp_names(fp) if fp else {}
    prims = load_prim_names()

    # 全局 term -> (owner_uid, owner_desc, role, idx)
    term_owner = {}
    node_desc = {}

    def walk(diag, depth, out):
        pad = "  " * depth
        refs = []
        for lst in ("zPlaneList", "nodeList"):
            le = diag.find(lst)
            if le is not None:
                refs.extend(list(le))
        sigrefs = diag.find("signalList")
        sigs = [bd.resolve(s) for s in list(sigrefs)] if sigrefs is not None else []

        nodes = []
        for ref in refs:
            n = bd.resolve(ref)
            if n is None or n.get("uid") is None:
                continue
            nodes.append(n)

        for n in nodes:
            cl = n.get("class")
            uid = n.get("uid")
            b = parse_bounds(n.findtext("bounds"))
            desc = cl
            if cl == "prim":
                key = "%s_%s" % (n.findtext("primResID"), n.findtext("primIndex"))
                desc = "prim %-26s [%s]" % (prims.get(key, "?"), key)
            elif cl == "iUse":
                t = None
                for lb in n.findall("label"):
                    tt = lb.findtext(".//text")
                    if tt:
                        t = fix_text(tt.strip().strip('"'))
                desc = 'CALL "%s"' % (t or "?")
            elif cl == "fPTerm":
                dco = n.find("dco")
                duid = dco.get("uid") if dco is not None else None
                desc = "FP[%s]" % names.get(duid, "uid" + str(duid))
            elif cl == "propNode":
                pi = [fix_text(i.findtext(".//text") or "") for i in n.findall(".//propItemInfo")]
                pi = [x for x in pi if x]
                desc = "PROPNODE %s" % (pi if pi else "")
            elif cl in ("sRN", "lCnt"):
                desc = cl + " " + str(n.findtext("srNum") or "")
            else:
                bdco = n.find(".//bDConstDCO")
                if bdco is not None:
                    desc = "CONST %s" % const_value(bdco)
            node_desc[uid] = desc
            tl = n.find("termList")
            tlist = list(tl) if tl is not None else []
            for t in tlist:
                dco = t.find("dco")
                if dco is None:
                    continue
                role = dco.get("class")
                idx = dco.findtext("paramIdx") or dco.findtext("parmIndex")
                term_owner[t.get("uid")] = (uid, desc, role, idx)
            out.append("%s[%s] %s   %s  nterm=%d" % (pad, uid, desc, b, len(tlist)))
            # 结构子框图
            for dl in n.findall("diagramList"):
                for sub in dl:
                    sd = bd.resolve(sub)
                    if sd is not None and sd.get("class") == "diag":
                        out.append("%s  ┌─ %s 内部 ─" % (pad, desc.split()[0]))
                        walk(sd, depth + 2, out)
            for sl in n.findall("sequenceList"):
                for fr in sl:
                    fr = bd.resolve(fr)
                    for dl in fr.findall("diagramList"):
                        for sub in dl:
                            sd = bd.resolve(sub)
                            if sd is not None and sd.get("class") == "diag":
                                out.append("%s  ┌─ 顺序帧 ─" % pad)
                                walk(sd, depth + 2, out)

        if sigs:
            out.append("%s  ── 网线 %d 条 ──" % (pad, len(sigs)))
            for i, s in enumerate(sigs, 1):
                if s is None or s.get("class") != "signal":
                    continue
                tl = s.find("termList")
                eps = []
                for t in (list(tl) if tl is not None else []):
                    tu = t.get("uid")
                    own = term_owner.get(tu)
                    if own:
                        role = own[2] or ""
                        idx = ("#" + own[3]) if own[3] else ""
                        tag = "OUT" if role in ("overridableParm", "propItem") and not own[3] else (
                            "in" if own[3] else role)
                        eps.append("%s.%s%s" % (own[1], tag, idx))
                    else:
                        eps.append("T%s" % tu)
                out.append("%s    W%02d: %s" % (pad, i, "  ──>  ".join(eps)))

    out = []
    for ch in bd.root:
        if ch.get("class") == "diag":
            out.append("=== 顶层框图 ===")
            walk(ch, 0, out)
    dst = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(sys.argv[1]).with_suffix(".netlist2.txt")
    dst.write_text("\n".join(out), encoding="utf-8")
    print("wrote", dst, len(out))


if __name__ == "__main__":
    main()
