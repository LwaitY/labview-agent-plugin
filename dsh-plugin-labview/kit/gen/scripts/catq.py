#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原语目录查询工具
用法:
  python catq.py keys <key...>                       # 查看指定键详情
  python catq.py find --in Boolean --out Boolean     # 按输入/输出类型筛选
  python catq.py find --resid 1061 --resid 1062      # 按 resID 筛选
  python catq.py find --nIn 2 --nOut 1 --out Boolean
  python catq.py find --name Boolean                 # 来源文件名包含关键词
  python catq.py sources <key>                       # 完整来源列表
默认加载 scan/catalog_*.json 中除 *r2 外最新版本，可用 --catalogs 指定。
"""
import argparse
import json
import os
import sys
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent
SCAN = GEN / "scan"


def load_catalogs(paths):
    merged = {}
    for p in paths:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        tag = d.get("tag", Path(p).stem)
        for k, e in d["primitives"].items():
            m = merged.setdefault(k, {"resID": e["resID"], "primIndex": e["primIndex"],
                                      "count": 0, "sources": {}, "tags": set(),
                                      "inTypes": {}, "outTypes": {}, "nIn": {}, "nOut": {}})
            m["count"] += e["count"]
            m["tags"].add(tag)
            for s, c in e.get("sources", {}).items():
                m["sources"][s] = m["sources"].get(s, 0) + c
            for fld in ("inTypes", "outTypes", "nIn", "nOut"):
                for t, c in e.get(fld, {}).items():
                    m[fld][t] = m[fld].get(t, 0) + c
    return merged


def fmt_key(k, e, full=False):
    srcs = sorted(e["sources"], key=lambda s: -e["sources"][s])
    names = []
    for s in srcs:
        nm = os.path.basename(s)
        if nm not in names:
            names.append(nm)
    ins = [t for t, _ in sorted(e["inTypes"].items(), key=lambda x: -x[1])][:4]
    outs = [t for t, _ in sorted(e["outTypes"].items(), key=lambda x: -x[1])][:4]
    nIn = max(e["nIn"], key=e["nIn"].get) if e["nIn"] else "?"
    nOut = max(e["nOut"], key=e["nOut"].get) if e["nOut"] else "?"
    line = ("%-10s cnt=%-4d %s/%s in=[%s] out=[%s]\n    srcs: %s" % (
        k, e["count"], nIn, nOut, ",".join(ins), ",".join(outs),
        "; ".join(names[:8 if full else 5])))
    return line


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["keys", "find", "sources"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--catalogs", nargs="*", default=None)
    ap.add_argument("--in", dest="infilter", default="")
    ap.add_argument("--out", dest="outfilter", default="")
    ap.add_argument("--resid", action="append", default=[])
    ap.add_argument("--nIn", type=int, default=None)
    ap.add_argument("--nOut", type=int, default=None)
    ap.add_argument("--name", default="")
    a = ap.parse_args()

    paths = a.catalogs or [str(p) for p in sorted(SCAN.glob("catalog_*.json"))
                           if not p.name.endswith("_r2.json")]
    merged = load_catalogs(paths)

    if a.cmd == "keys":
        for k in a.args:
            e = merged.get(k)
            print(fmt_key(k, e, full=True) if e else "%s (未找到)" % k)
            print()
    elif a.cmd == "sources":
        for k in a.args:
            e = merged.get(k)
            if not e:
                print("%s (未找到)" % k)
                continue
            print("== %s ==" % k)
            for s in sorted(e["sources"], key=lambda s: -e["sources"][s]):
                print("  %3d  %s" % (e["sources"][s], s))
    else:
        hits = []
        for k, e in merged.items():
            if a.resid and e["resID"] not in a.resid:
                continue
            if a.nIn is not None and str(a.nIn) not in e["nIn"]:
                continue
            if a.nOut is not None and str(a.nOut) not in e["nOut"]:
                continue
            if a.infilter and not any(a.infilter.lower() in t.lower() for t in e["inTypes"]):
                continue
            if a.outfilter and not any(a.outfilter.lower() in t.lower() for t in e["outTypes"]):
                continue
            if a.name:
                if not any(a.name.lower() in os.path.basename(s).lower() for s in e["sources"]):
                    continue
            hits.append((k, e))
        hits.sort(key=lambda kv: -kv[1]["count"])
        for k, e in hits:
            print(fmt_key(k, e))
        print("(%d 个匹配)" % len(hits))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
