#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分析候选调用样本：每个 iUse 节点的端子类型是否全为简单类型（数值/布尔）
用法: python subvi_pick.py <vi文件...>
"""
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixtext import decode_lv  # noqa: E402
from scan_prims import TMP_DIR, extract_one, load_type_map  # noqa: E402

SIMPLE = ("NumFloat64", "NumInt32", "NumUInt32", "NumInt64", "NumUInt64",
          "NumInt16", "NumUInt16", "NumInt8", "NumUInt8", "Boolean",
          "NumSingle", "NumExtended", "NumFloat32")


def analyze(f, idx):
    job = TMP_DIR / ("pick_%d_%04d" % (__import__("os").getpid(), idx))
    bdh, log = extract_one(f, job)
    if bdh is None:
        return None
    tmap = load_type_map(job / "main.xml")
    try:
        root = ET.fromstring(bdh.read_text(encoding="utf-8", errors="replace"))
    except ET.ParseError:
        shutil.rmtree(job, ignore_errors=True)
        return None
    res = {"file": str(f), "nodes": []}
    for el in root.iter():
        if el.get("class") != "iUse":
            continue
        term_types = []
        ok = True
        for t in el.find("termList"):
            dco = t.find("dco")
            td = dco.findtext("typeDesc") if dco is not None else None
            m = re.match(r"TypeID\((\d+)\)", td or "")
            name = tmap.get(int(m.group(1)), td) if m else "?"
            term_types.append(name)
            if name not in SIMPLE:
                ok = False
        lab = el.find("label")
        text = ""
        if lab is not None:
            t = lab.findtext(".//text") or ""
            text = decode_lv(t.strip('"'))
        res["nodes"].append({"simple_all": ok, "nterms": len(term_types),
                             "types": sorted(set(term_types)), "callee_hint": text,
                             "bounds": el.findtext("bounds")})
    shutil.rmtree(job, ignore_errors=True)
    return res


def main():
    for i, f in enumerate(sys.argv[1:]):
        r = analyze(f, i)
        if not r:
            print("%-50s 提取失败" % Path(f).name)
            continue
        for nd in r["nodes"]:
            print("%-48s simple=%-5s terms=%-3d %-42s %s" % (
                Path(f).name[:48], nd["simple_all"], nd["nterms"],
                ",".join(nd["types"])[:42], nd["callee_hint"][:30]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
