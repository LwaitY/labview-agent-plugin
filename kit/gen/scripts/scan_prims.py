#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原语扫描器（T1）：遍历 VI 文件，提取 BDHb，收集 prim 节点（primResID/primIndex/端子结构）

用法:
  python scan_prims.py --vi-list list.txt [--out catalog.json] [--workers 4] [--keep]
  python scan_prims.py --roots <目录...> [--max-size 10240] [--min-size 0]
                       [--name-regex "..."] [--exclude-regex "..."] [--limit N]
                       [--out catalog.json] [--workers 4] [--keep]

输出:
  scan/catalog.json          原语目录（按 resID+primIndex 聚合）
  scan/catalog_summary.txt   可读汇总表
  scan/blocks/<key>.xml      每个原语的样例 XML 块（供克隆复用）
  scan/scan_log.txt          每个文件的提取结果与警告数
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import xml.etree.ElementTree as ET

GEN = Path(__file__).resolve().parent.parent
# 相对本文件解析：kit/gen/scripts/scan_prims.py -> kit/lib/pylabview/pylabview/readRSRC.py
READRSRC = Path(__file__).resolve().parents[2] / "lib" / "pylabview" / "pylabview" / "readRSRC.py"
PYLABVIEW_DIR = READRSRC.parent.parent
SCAN_DIR = GEN / "scan"
TMP_DIR = SCAN_DIR / "tmp"
BLOCKS_DIR = SCAN_DIR / "blocks"
EXTRACT_TIMEOUT = 90

SE_OPEN = re.compile(r"<SL__arrayElement\b")
SE_SELFCLOSE = re.compile(r"<SL__arrayElement\b[^>]*/>")
SE_CLOSE = re.compile(r"</SL__arrayElement>")
TYPE_COMMENT = re.compile(
    r"Heap TypeID\s+(\d+)\s*=\s*Consolidated TypeID\s+\d+:\s*([\w ]+?)\s*-->")


def load_type_map(main_xml):
    """从 main.xml 的 DTHP 注释解析 Heap TypeID -> 类型名"""
    if not main_xml.exists():
        return {}
    txt = main_xml.read_text(encoding="utf-8", errors="replace")
    return {int(m.group(1)): m.group(2) for m in TYPE_COMMENT.finditer(txt)}


def find_block(lines, uid):
    """按缩进配对法找 class=.. uid=<uid> 元素的文本块 [start, end]（含端点）"""
    pat = re.compile(r'class="prim" uid="%d"' % uid)
    start = None
    for i, ln in enumerate(lines):
        if pat.search(ln):
            start = i
            break
    if start is None:
        return None
    depth = 0
    for j in range(start, len(lines)):
        opens = len(SE_OPEN.findall(lines[j])) - len(SE_SELFCLOSE.findall(lines[j]))
        closes = len(SE_CLOSE.findall(lines[j]))
        depth += opens - closes
        if depth == 0:
            return start, j
    return None


def term_signature(term, tid2type):
    """端子布局签名（跨 VI 稳定）：(dco类, parmIndex, termBounds, 类型名, 有无dco.primIndex, 角色)"""
    dco = term.find("dco")
    if dco is None:
        return ("no-dco",)
    pi = dco.findtext("primIndex") or ""
    parm = dco.findtext("parmIndex") or ""
    td = dco.findtext("typeDesc") or ""
    tname = ""
    m = re.match(r"TypeID\((\d+)\)", td)
    if m:
        tname = tid2type.get(int(m.group(1)), td)
    role = "out" if (dco.findtext("objFlags") or "") == "1" else "in"
    return (dco.get("class"), parm, dco.findtext("termBounds") or "",
            tname, pi, role)


def parse_bdhb(bdh_path, file_path, tid2type):
    """解析 BDHb，返回 prim 记录列表"""
    text = bdh_path.read_text(encoding="utf-8", errors="replace")
    lines = text.split("\n")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as ex:
        return None, "parse_error: %s" % ex
    out = []
    for el in root.iter():
        if el.get("class") != "prim":
            continue
        uid = int(el.get("uid"))
        loc = find_block(lines, uid)
        block = "\n".join(lines[loc[0]:loc[1] + 1]) if loc else None
        res_id = el.findtext("primResID")
        prim_index = el.findtext("primIndex")
        tl = el.find("termList")
        terms = []
        sigs = []
        typeids = []
        if tl is not None:
            for t in tl:
                sigs.append(term_signature(t, tid2type))
                dco = t.find("dco")
                tname = None
                if dco is not None:
                    td = dco.findtext("typeDesc")
                    if td and td.startswith("TypeID("):
                        tid = int(td[7:-1])
                        typeids.append(tid)
                        tname = tid2type.get(tid, td)
                terms.append({
                    "uid": t.get("uid"),
                    "objFlags": t.findtext("objFlags"),
                    "dcoClass": (dco.get("class") if dco is not None else None),
                    "dcoUid": (dco.get("uid") if dco is not None else None),
                    "parmIndex": (dco.findtext("parmIndex") if dco is not None else None),
                    "typeDesc": (dco.findtext("typeDesc") if dco is not None else None),
                    "type": tname,
                    "role": ("out" if dco is not None and (dco.findtext("objFlags") or "") == "1"
                             else "in"),
                    "termBounds": (dco.findtext("termBounds") if dco is not None else None),
                })
        out.append({
            "resID": res_id, "primIndex": prim_index,
            "uid": uid, "termCount": len(terms), "terms": terms,
            "signature": tuple(sorted(sigs)),
            "typeids": sorted(set(typeids)),
            "inTypes": sorted({t["type"] for t in terms if t["role"] == "in" and t["type"]}),
            "outTypes": sorted({t["type"] for t in terms if t["role"] == "out" and t["type"]}),
            "nIn": sum(1 for t in terms if t["role"] == "in"),
            "nOut": sum(1 for t in terms if t["role"] == "out"),
            "bounds": el.findtext("bounds"),
            "shortCount": el.findtext("shortCount"),
            "block": block,
            "file": str(file_path),
        })
    return out, None


def extract_one(file_path, job_dir):
    """提取单个 VI，返回 (bdhb路径或None, 日志摘要)"""
    if job_dir.exists():
        shutil.rmtree(job_dir)
    job_dir.mkdir(parents=True)
    main_xml = job_dir / "main.xml"
    cmd = [sys.executable, str(READRSRC), "-i", str(file_path), "-x", "-m", str(main_xml)]
    try:
        r = subprocess.run(cmd, cwd=str(PYLABVIEW_DIR), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=EXTRACT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    bdh = job_dir / "main_BDHb.xml"
    if not bdh.exists():
        return None, "rc=%d no_bdhb" % r.returncode
    warns = sum(1 for l in out.splitlines() if ("warning" in l.lower() or "raw" in l.lower()))
    return bdh, "rc=%d warn=%d" % (r.returncode, warns)


def scan_files(files, workers, keep):
    """并发扫描文件列表，返回 (prims, file_rows)"""
    files = sorted(set(str(Path(f)) for f in files))
    prims = []
    file_rows = []
    t0 = time.time()
    run_id = "j%d" % os.getpid()

    def work(idx_file):
        idx, f = idx_file
        job_dir = TMP_DIR / ("%s_%04d" % (run_id, idx))
        bdh, log = extract_one(f, job_dir)
        if bdh is None:
            return {"file": f, "status": log, "prims": 0}, []
        tid2type = load_type_map(job_dir / "main.xml")
        recs, err = parse_bdhb(bdh, f, tid2type)
        if recs is None:
            return {"file": f, "status": "bdhb_%s" % err, "prims": 0}, []
        rows_out = []
        for rec in recs:
            rec.pop("signature_raw", None)
            rec["signature"] = "|".join(";".join(s) for s in rec["signature"])
            rows_out.append(rec)
        if not keep:
            shutil.rmtree(job_dir, ignore_errors=True)
        return {"file": f, "status": log, "prims": len(recs)}, rows_out

    n = len(files)
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, (i, f)): f for i, f in enumerate(files)}
        for fut in as_completed(futs):
            try:
                row, recs = fut.result()
            except Exception as e:  # noqa: BLE001
                row = {"file": futs[fut], "status": "exception: %s" % e, "prims": 0}
                recs = []
            file_rows.append(row)
            prims.extend(recs)
            done += 1
            if done % 25 == 0 or done == n:
                el = time.time() - t0
                print("  [%d/%d] %.1fs 提取 %s" % (done, n, el, row["file"].split("\\")[-1][:60]),
                      flush=True)
    return prims, file_rows


def aggregate(prims):
    """按 (resID, primIndex) 聚合"""
    agg = {}
    for p in prims:
        key = "%s_%s" % (p["resID"], p["primIndex"] if p["primIndex"] is not None else "none")
        e = agg.setdefault(key, {
            "resID": p["resID"], "primIndex": p["primIndex"],
            "count": 0, "layouts": Counter(), "sources": Counter(),
            "samples": [], "inTypes": Counter(), "outTypes": Counter(),
            "nIn": Counter(), "nOut": Counter(),
        })
        e["count"] += 1
        e["layouts"][p["signature"]] += 1
        e["sources"][p["file"]] += 1
        for t in p["inTypes"]:
            e["inTypes"][t] += 1
        for t in p["outTypes"]:
            e["outTypes"][t] += 1
        e["nIn"][p["nIn"]] += 1
        e["nOut"][p["nOut"]] += 1
        if len(e["samples"]) < 3 and p["block"]:
            e["samples"].append({
                "file": p["file"], "uid": p["uid"], "bounds": p["bounds"],
                "shortCount": p["shortCount"], "termCount": p["termCount"],
                "typeids": p["typeids"], "terms": p["terms"], "block": p["block"],
            })
    return agg


def write_outputs(agg, file_rows, out_json, tag):
    SCAN_DIR.mkdir(parents=True, exist_ok=True)
    BLOCKS_DIR.mkdir(parents=True, exist_ok=True)
    # JSON
    data = {
        "tag": tag,
        "scanned_files": len(file_rows),
        "ok_files": sum(1 for r in file_rows if r["prims"] > 0),
        "prim_instances": sum(r["prims"] for r in file_rows),
        "primitives": {k: {
            "resID": e["resID"], "primIndex": e["primIndex"], "count": e["count"],
            "layouts": dict(e["layouts"]),
            "inTypes": dict(e["inTypes"]), "outTypes": dict(e["outTypes"]),
            "nIn": dict(e["nIn"]), "nOut": dict(e["nOut"]),
            "sources": dict(e["sources"].most_common(20)),
            "samples": e["samples"][:2],
        } for k, e in sorted(agg.items())},
    }
    out_json.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    # 样例块
    for k, e in agg.items():
        if e["samples"]:
            (BLOCKS_DIR / ("%s.xml" % k)).write_text(e["samples"][0]["block"], encoding="utf-8")

    # 汇总表
    lines = []
    lines.append("原语扫描汇总  tag=%s" % tag)
    lines.append("=" * 110)
    lines.append("扫描文件 %d 个；含原语文件 %d 个；原语实例 %d 个；原语种类 %d" % (
        len(file_rows), data["ok_files"], data["prim_instances"], len(agg)))
    lines.append("")
    lines.append("%-14s %6s %8s  %-26s %-34s %s" % (
        "resID_index", "实例数", "入/出", "输入类型", "输出类型", "来源文件名（提示）"))
    lines.append("-" * 110)
    for k, e in sorted(agg.items(), key=lambda kv: -kv[1]["count"]):
        names = []
        for f in e["sources"]:
            nm = Path(f).stem
            if nm not in names:
                names.append(nm)
        ni = e["samples"][0]["termCount"] if e["samples"] else "?"
        ins = ",".join(t2 for t2, _ in e["inTypes"].most_common(3)) or "-"
        outs = ",".join(t2 for t2, _ in e["outTypes"].most_common(3)) or "-"
        lines.append("%-14s %6d %8s  %-26s %-34s %s" % (
            k, e["count"], "%d/%d" % (max(e["nIn"], default=0), max(e["nOut"], default=0))
            if e["nIn"] else ni,
            ins[:26], outs[:34], ", ".join(names[:4])[:40]))
    lines.append("")
    lines.append("失败/无原语文件:")
    for r in file_rows:
        if r["prims"] == 0:
            lines.append("  [%s] %s" % (r["status"], r["file"]))
    (SCAN_DIR / ("catalog_summary_%s.txt" % tag)).write_text("\n".join(lines), encoding="utf-8")
    return data, lines


def collect_from_roots(args):
    files = []
    for root in args.roots:
        root = Path(root)
        if root.is_file():
            files.append(root)
            continue
        for p in root.rglob("*.vi"):
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            if args.min_size and sz < args.min_size:
                continue
            if args.max_size and sz > args.max_size:
                continue
            if args.name_regex and not re.search(args.name_regex, p.name):
                continue
            if args.exclude_regex and re.search(args.exclude_regex, p.name):
                continue
            files.append(p)
    if args.limit:
        files = files[:args.limit]
    return files


def main():
    ap = argparse.ArgumentParser(description="LabVIEW 原语扫描器")
    ap.add_argument("--vi-list", help="VI 路径清单（每行一个）")
    ap.add_argument("--roots", nargs="*", default=[], help="扫描根目录")
    ap.add_argument("--max-size", type=int, default=0)
    ap.add_argument("--min-size", type=int, default=0)
    ap.add_argument("--name-regex", default="")
    ap.add_argument("--exclude-regex", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--tag", default="scan")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if args.vi_list:
        files = [l.strip() for l in Path(args.vi_list).read_text(encoding="utf-8-sig").splitlines()
                 if l.strip() and not l.strip().startswith("#")]
    else:
        files = collect_from_roots(args)
    if not files:
        print("失败：没有候选文件")
        return 2
    print("候选文件: %d 个；workers=%d" % (len(files), args.workers))

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    prims, file_rows = scan_files(files, args.workers, args.keep)
    agg = aggregate(prims)
    out_json = Path(args.out) if args.out else (SCAN_DIR / "catalog.json")
    data, lines = write_outputs(agg, file_rows, out_json, args.tag)
    print("\n".join(lines[:60]))
    print("")
    print("目录: %s" % out_json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
