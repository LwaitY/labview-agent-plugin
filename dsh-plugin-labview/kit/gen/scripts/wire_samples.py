#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wireTable 样本采集器：从提取目录收集 signal（端点/几何/压缩路径值）

用法:
  python wire_samples.py [--roots DIR...] [--out scan/wire/samples.json]

输出每条信号:
  file, vi, sig uid, wiretable, lastSignalKind, state,
  endpoints: [{uid, kind, container_class, container_bounds,
               term_bounds(如可得), dco_uid, term_objFlags}]
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent
DEFAULT_ROOTS = [GEN / "extract", GEN / "scan" / "refs"]


def load_pair(bdh_path):
    """返回 (BDHb root, 同目录 FPHb root or None)"""
    root = ET.parse(bdh_path).getroot()
    fp = bdh_path.parent / bdh_path.name.replace("_BDHb.xml", "_FPHb.xml")
    root2 = ET.parse(fp).getroot() if fp.exists() else None
    return root, root2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roots", nargs="*", default=[str(p) for p in DEFAULT_ROOTS])
    ap.add_argument("--out", default=str(GEN / "scan" / "wire" / "samples.json"))
    args = ap.parse_args()

    files = []
    for r in args.roots:
        files += sorted(Path(r).rglob("*_BDHb.xml"))
    print("BDHb 文件: %d" % len(files))

    rows = []
    for bdh in files:
        try:
            root, root_fp = load_pair(bdh)
        except ET.ParseError:
            continue
        parents = {c: p for p in root.iter() for c in p}
        uid_el = {}
        for e in root.iter():
            u = e.get("uid")
            if u is not None:
                uid_el.setdefault(u, e)
        if root_fp is not None:
            for e in root_fp.iter():
                u = e.get("uid")
                if u is not None:
                    uid_el.setdefault(u, e)

        def resolve_endpoint(uid_str):
            el = uid_el.get(uid_str)
            info = {"uid": uid_str}
            if el is None:
                info["kind"] = "unresolved"
                return info
            info["kind"] = el.get("class") or el.tag
            # 找容器与 bounds
            cur = el
            while cur is not None:
                cls = cur.get("class")
                b = cur.find("bounds")
                if cls and b is not None:
                    info["container_class"] = cls
                    info["container_bounds"] = b.text
                    if cur is not el:
                        info["embedded_in_term"] = (el.find("bounds") is not None)
                    break
                cur = parents.get(cur)
            # term 自身 bounds（fPTerm 等）
            if el.find("bounds") is not None:
                info["term_self_bounds"] = el.find("bounds").text
            # dco：inline 或引用
            dco = el.find("dco")
            if dco is not None:
                info["dco_uid"] = dco.get("uid")
                dco_cls = dco.get("class")
                if dco_cls:
                    info["dco_class"] = dco_cls
                tb = dco.find("termBounds")
                if tb is not None:
                    info["term_bounds"] = tb.text
                    info["dco_inline"] = True
                else:
                    ref = uid_el.get(dco.get("uid") or "")
                    if ref is not None:
                        tb2 = ref.find("termBounds")
                        if tb2 is not None:
                            info["term_bounds"] = tb2.text
                            info["dco_inline"] = False
                tdesc = dco.find("typeDesc")
                if tdesc is not None:
                    info["type_desc"] = tdesc.text
            tof = el.find("objFlags")
            if tof is not None:
                info["term_objFlags"] = tof.text
            return info

        signals = []
        for e in root.iter():
            if e.get("class") == "signal":
                signals.append(e)
        # 补 FPHb 中可能的信号（少见）
        for e in signals:
            tl = e.find("termList")
            uids = [c.get("uid") for c in tl] if tl is not None else []
            wt = e.findtext("compressedWireTable") or ""
            rows.append({
                "file": str(bdh),
                "vi": bdh.name.replace("_BDHb.xml", ""),
                "sig": e.get("uid"),
                "wiretable": wt.upper(),
                "lastSignalKind": e.findtext("lastSignalKind"),
                "state": e.findtext("state"),
                "endpoints": [resolve_endpoint(u) for u in uids],
            })

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    nat = sum(1 for r in rows if r["wiretable"] and r["wiretable"] != "0208")
    print("信号总数: %d（非0208: %d）" % (len(rows), nat))
    print("输出: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
