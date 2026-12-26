#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原语解剖工具：打印 catalog 中指定原语样例块的端子结构
用法:
  python inspect_prim.py <key> [<key> ...] [--blocks DIR]
  python inspect_prim.py --all --blocks DIR     # 打印全部
"""
import argparse
import json
import re
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent
SCAN = GEN / "scan"
DEFAULT_BLOCKS = SCAN / "blocks"

TERM_RE = re.compile(r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>', re.S)
DCO_RE = re.compile(r'<dco(?: class="(\w+)")? uid="\d+">(.*?)</dco>', re.S)
TAG_FMT = r"<%s>([^<]*)</%s>"


_CATALOG = None


def catalog_blocks():
    """scan/catalog_*.json 里内嵌的原语样例块 {key: xml}。"""
    global _CATALOG
    if _CATALOG is not None:
        return _CATALOG
    out = {}
    for cat in sorted(SCAN.glob("catalog_*.json")):
        try:
            data = json.loads(cat.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for key, v in (data.get("primitives") or {}).items():
            if key in out:
                continue
            for s in v.get("samples") or []:
                if s.get("block"):
                    out[key] = s["block"]
                    break
    _CATALOG = out
    return out


def load_block(key, blocks_dir):
    f = blocks_dir / ("%s.xml" % key)
    if f.exists():
        return f.read_text(encoding="utf-8")
    return catalog_blocks().get(key)


def show(key, blocks_dir):
    t = load_block(key, blocks_dir)
    if t is None:
        print("==== %s ==== (缺失)" % key)
        return
    print("==== %s ====" % key)
    m = re.search(r"<bounds>([^<]+)</bounds>", t)
    rid = re.search(r"<primResID>([^<]*)</primResID>", t)
    pidx = re.search(r"<primIndex>([^<]*)</primIndex>", t)
    print(" resID=%s primIndex=%s bounds=%s" % (
        rid.group(1) if rid else "?",
        pidx.group(1) if pidx else "?",
        m.group(1) if m else "?"))
    for tm in TERM_RE.finditer(t):
        uid, body = tm.group(1), tm.group(2)
        dc = DCO_RE.search(body)
        if not dc:
            print("  term %s: 无 dco" % uid)
            continue
        cls, db = dc.group(1) or "?", dc.group(2)
        def g(tag):
            mm = re.search(TAG_FMT % (tag, tag), db)
            return mm.group(1) if mm else ""
        fields = {x: g(x) for x in ("objFlags", "typeDesc", "dcoFiller", "termBounds",
                                    "primIndex", "parmIndex", "inplace", "maxWordLength",
                                    "override", "overflow", "quantize")}
        keep = {k2: v for k2, v in fields.items() if v}
        tobj = re.search(r"<objFlags>([^<]*)</objFlags>", body)
        print("  term %s dco=%-16s termObjFlags=%-9s %s" % (
            uid, cls, tobj.group(1) if tobj else "", keep))
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keys", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--blocks", default=str(DEFAULT_BLOCKS))
    args = ap.parse_args()
    bd = Path(args.blocks)
    keys = args.keys
    if args.all:
        keys = sorted({p.stem for p in bd.glob("*.xml")} | set(catalog_blocks()))
    for k in keys:
        show(k, bd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
