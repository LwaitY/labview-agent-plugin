#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 BDHb.xml 还原成可读的框图网表：结构树 + 节点 + 网线端点。

用法: python diag_netlist.py <BDHb.xml> [out.txt]
"""
import sys
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

PRIM_LIB = Path(r"D:\labviewAI\gen\scan\prim_lib.json")

STRUCT = {
    "whileLoop", "forLoop", "caseStruct", "flatSequence", "sequenceFrame",
    "eventStruct", "timedLoop", "diag",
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
    """pylabview 把非 ASCII 文本按 latin-1 写出；还原为 GBK。"""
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


def bounds(e):
    t = e.findtext("bounds")
    if not t:
        return None
    m = re.match(r"\((-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\)", t.strip())
    if not m:
        return None
    return tuple(int(x) for x in m.groups())


def label_text(node):
    for lb in node.findall(".//label"):
        t = lb.findtext(".//text")
        if t:
            return fix_text(t.strip().strip('"'))
    return None


def const_value(node):
    cv = node.findtext(".//ConstValue")
    if cv:
        raw = cv.strip()
        try:
            b = bytes.fromhex(raw)
        except Exception:
            return raw
        if len(b) == 8:
            import struct
            return "%g (DBL)" % struct.unpack(">d", b)[0]
        if len(b) == 4:
            import struct
            return "%d (I32)" % struct.unpack(">i", b)[0]
        if len(b) == 2:
            return "%d (I16)" % int.from_bytes(b, "big", signed=True)
        if len(b) == 1:
            return "%d (U8)" % b[0]
        return raw
    sb = node.findtext(".//stdBool")
    if sb is not None:
        return "bool"
    return None


def term_info(t):
    """返回 (role, idx, dco_class)"""
    dco = t.find("dco")
    if dco is None:
        return ("?", None, None)
    cl = dco.get("class")
    idx = dco.findtext("paramIdx") or dco.findtext("parmIndex")
    return (cl, idx, cl)


OUT_CLASSES = {"overridableParm", "iUseDCO_out"}


def collect(diag, prim_names, out, depth, path, term_owner, node_desc):
    pad = "  " * depth
    nodes = []
    zp = diag.find("zPlaneList")
    if zp is not None:
        nodes.extend(list(zp))
    nl = diag.find("nodeList")
    if nl is not None:
        seen = {n.get("uid") for n in nodes}
        nodes.extend([n for n in nl if n.get("uid") not in seen])

    for n in nodes:
        if n.tag != "SL__arrayElement":
            continue
        cl = n.get("class")
        uid = n.get("uid")
        b = bounds(n)
        desc = cl
        extra = ""
        if cl == "prim":
            rid = n.findtext("primResID")
            pidx = n.findtext("primIndex")
            key = "%s_%s" % (rid, pidx)
            nm = prim_names.get(key, "?")
            desc = "prim %s [%s]" % (nm, key)
            # 聚合函数模式 (Add/Subtract/Multiply...) 通过 primIndex 判断
        elif cl == "iUse":
            desc = 'iUse "%s"' % (label_text(n) or "?")
        elif cl in ("const",):
            desc = "const"
        else:
            # const 可能是 ddo/dco 包裹
            dd = n.find(".//bDConstDCO")
            if dd is not None:
                desc = "const " + str(const_value(dd))
        if cl in STRUCT:
            extra = ""
        # 常量值补充
        if cl not in ("prim", "iUse") and n.find(".//ConstValue") is not None:
            desc = "const %s" % const_value(n)
        if cl == "propNode":
            props = [fix_text(p.findtext(".//text") or "") for p in n.findall(".//propItemInfo")]
            desc = "propNode %s" % (props or "")
        if cl == "eventStruct":
            desc = "eventStruct"
        # 记录端子
        tl = n.find("termList")
        tlist = list(tl) if tl is not None else []
        for t in tlist:
            role, idx, _ = term_info(t)
            tb = t.findtext(".//termBounds")
            term_owner[t.get("uid")] = (uid, desc, role, idx, tb)
        node_desc[uid] = desc
        out.append("%s[%s] %s  uid=%s bounds=%s terms=%d" % (pad, uid, desc, uid, b, len(tlist)))
        if cl in ("const",) or n.find(".//ConstValue") is not None:
            pass
        # 递归结构体
        for dl in n.findall("diagramList"):
            for sub in dl:
                if sub.tag == "SL__arrayElement" and sub.get("class") == "diag":
                    out.append("%s  --- %s 的子框图 ---" % (pad, cl))
                    collect(sub, prim_names, out, depth + 2, path + [desc], term_owner, node_desc)
        if cl in ("flatSequence", "sequenceFrame"):
            for sl in n.findall("sequenceList"):
                for fr in sl:
                    for dl in fr.findall("diagramList"):
                        for sub in dl:
                            if sub.tag == "SL__arrayElement" and sub.get("class") == "diag":
                                out.append("%s  --- 顺序帧 ---" % pad)
                                collect(sub, prim_names, out, depth + 2, path + [desc], term_owner, node_desc)

    # 信号
    sl = diag.find("signalList")
    sigs = list(sl) if sl is not None else []
    if sigs:
        out.append("%s  ~~~ 网线 %d 条 ~~~" % (pad, len(sigs)))
        for s in sigs:
            tl = s.find("termList")
            eps = []
            for t in (list(tl) if tl is not None else []):
                uid = t.get("uid")
                own = term_owner.get(uid)
                if own:
                    eps.append("%s.%s%s" % (own[1], own[2], ("#" + own[3]) if own[3] else ""))
                else:
                    eps.append("t%s(未登记)" % uid)
            out.append("%s   signal %s: %s" % (pad, s.get("uid"), "  ->  ".join(eps)))


def main():
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else src.with_suffix(".netlist.txt")
    prim_names = load_prim_names()
    root = ET.parse(src).getroot()
    out = []
    term_owner = {}
    node_desc = {}
    for ch in root:
        if ch.get("class") == "diag":
            out.append("=== 顶层框图 ===")
            collect(ch, prim_names, out, 0, [], term_owner, node_desc)
    dst.write_text("\n".join(out), encoding="utf-8")
    print("wrote", dst, len(out), "lines")


if __name__ == "__main__":
    main()
