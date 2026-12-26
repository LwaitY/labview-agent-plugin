#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rsrc_roundtrip —— 全部模板 VI 的"提取 → 重建 → 再提取"往返稳定性检查（离线）。

为什么单独做一件事：`fp_construct` 的验收建立在"readRSRC 写回是忠实的"这个假设上，
而那个假设此前只在 `skeleton_io.vi` 一个样本上验过。模板库里有 16 个 VI（含 LV23 回退样本、
文件读/写模板、子 VI 模板），只要有一个文件的写回路径不稳，"写回即正确"就不成立。

判据（与 D-038 一致）：
* **归一化结构比较**，不比字节——readRSRC 重排缩进，字节必然不同；
* 主 XML 不比（`File=` 前缀与 `Version Build` 会被改写），只比各 Section 块
  （FPHb/BDHb/VITS/ICON…）；
* 另外校验每个块的 `elements` 声明数与真实子元素数一致。

用法：
    python -X utf8 tools\\rsrc_roundtrip.py --glob "gen/templates/*.vi"
    python -X utf8 tools\\rsrc_roundtrip.py --vi gen\\templates\\skeleton_io.vi --json
    python -X utf8 tools\\rsrc_roundtrip.py --selftest
"""

from __future__ import annotations

import argparse
import glob as globmod
import importlib.util
import json
import os
import shutil
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GEN_TMP = REPO / "gen" / "tmp"
SCHEMA = "rsrc-roundtrip/1"

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2


def _fc():
    spec = importlib.util.spec_from_file_location(
        "fp_construct_mod", REPO / "tools" / "fp_construct.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class RoundtripError(RuntimeError):
    """输入不合法（用法层错误，rc=2）。"""


def _blocks(directory: Path) -> dict[str, Path]:
    """取提取目录里除主 XML 之外的所有块（以第一个 '_' 之后的名字为键）。"""
    out: dict[str, Path] = {}
    for p in sorted(directory.iterdir()):
        if not p.is_file() or p.suffix.lower() != ".xml":
            continue
        if p.name.endswith("t.xml") or p.name.endswith("r.xml"):
            continue
        key = p.name.split("_", 1)[1] if "_" in p.name else p.name
        out[key] = p
    return out


def roundtrip(vi: str | Path, work_dir: str | Path | None = None,
              timeout: float = 600.0) -> dict:
    """跑一个 VI 的往返，返回 report dict。"""
    fc = _fc()
    src = Path(vi)
    if not src.is_file():
        raise RoundtripError("VI 不存在：%s" % src)
    work = Path(work_dir) if work_dir else (
        GEN_TMP / ("rt_" + os.urandom(4).hex()))
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    rep: dict = {"schema": SCHEMA, "vi": str(src), "status": "OK",
                 "problems": [], "blocks": {}, "counts": {},
                 "verdict": None, "elapsed_ms": 0, "vi_size": None}
    started = time.time()

    ex1 = work / "ex1"
    ex1.mkdir()
    rc1, log1 = fc._run(["-i", str(src), "-x", "-m", str(ex1 / "t.xml"), "-v"],
                        work / "extract.log", timeout)
    rep["extract_rc"] = rc1
    if not (ex1 / "t.xml").is_file():
        rep["status"] = "BLOCKED"
        rep["problems"].append("EXTRACT_FAILED rc=%d（%s）" % (rc1, log1.strip()[-200:]))
        rep["verdict"] = "RSRC_ROUNDTRIP=BLOCKED"
        rep["elapsed_ms"] = int((time.time() - started) * 1000)
        return rep

    out_vi = work / ("built_" + src.stem + ".vi")
    rc2, log2 = fc._run(["-c", "-m", str(ex1 / "t.xml"), "-i", str(out_vi)],
                        work / "rebuild.log", timeout)
    rep["rebuild_rc"] = rc2
    if not out_vi.is_file():
        rep["status"] = "BLOCKED"
        rep["problems"].append("REBUILD_FAILED rc=%d（%s）" % (rc2, log2.strip()[-200:]))
        rep["verdict"] = "RSRC_ROUNDTRIP=BLOCKED"
        rep["elapsed_ms"] = int((time.time() - started) * 1000)
        return rep
    rep["vi_size"] = out_vi.stat().st_size

    ex2 = work / "ex2"
    ex2.mkdir()
    rc3, log3 = fc._run(["-i", str(out_vi), "-x", "-m", str(ex2 / "r.xml"), "-v"],
                        work / "reextract.log", timeout)
    rep["reextract_rc"] = rc3
    if not (ex2 / "r.xml").is_file():
        rep["status"] = "BLOCKED"
        rep["problems"].append("REEXTRACT_FAILED rc=%d（%s）" % (rc3, log3.strip()[-200:]))
        rep["verdict"] = "RSRC_ROUNDTRIP=BLOCKED"
        rep["elapsed_ms"] = int((time.time() - started) * 1000)
        return rep

    before, after = _blocks(ex1), _blocks(ex2)
    for key in sorted(set(before) | set(after)):
        a, b = before.get(key), after.get(key)
        if a is None or b is None:
            rep["blocks"][key] = {"same": False, "first_diff": (
                "MISSING_BEFORE" if a is None else "MISSING_AFTER")}
            rep["problems"].append("%s_MISSING" % key)
            continue
        try:
            ca, cb = fc._canonical(a), fc._canonical(b)
            same = ca == cb
            diff = None if same else fc._first_diff(ca, cb)
        except ET.ParseError as ex:  # noqa: BLE001
            same, diff = False, "PARSE_ERROR %s" % ex
        rep["blocks"][key] = {
            "byte_equal": a.read_bytes() == b.read_bytes(),
            "same": same, "first_diff": diff}
        if not same:
            rep["problems"].append("%s_ROUNDTRIP_DIFF %s" % (key, diff))
        counts = fc._counts(b)
        rep["counts"][key] = counts
        for tag, c in counts.items():
            if isinstance(c, dict) and c.get("ok") is False and "parse_error" not in c:
                rep["problems"].append("%s_%s_COUNT_MISMATCH(declared=%s,actual=%s)" % (
                    key, tag, c["declared"], c["actual"]))

    rep["status"] = "OK" if not rep["problems"] else "MISMATCH"
    rep["verdict"] = "RSRC_ROUNDTRIP=%s" % rep["status"]
    rep["elapsed_ms"] = int((time.time() - started) * 1000)
    return rep


def run_many(paths, timeout: float = 600.0) -> dict:
    results = []
    for p in paths:
        try:
            results.append(roundtrip(p, timeout=timeout))
        except RoundtripError as ex:
            results.append({"schema": SCHEMA, "vi": str(p), "status": "ERROR",
                            "problems": [str(ex)], "verdict": "RSRC_ROUNDTRIP=ERROR",
                            "blocks": {}, "counts": {}, "elapsed_ms": 0})
    ok = [r for r in results if r["status"] == "OK"]
    bad = [r for r in results if r["status"] != "OK"]
    return {"schema": SCHEMA, "total": len(results), "ok": len(ok),
            "fail": len(bad), "results": results,
            "verdict": "RSRC_ROUNDTRIP=%s files=%d ok=%d fail=%d" % (
                "PASS" if not bad else "FAIL", len(results), len(ok), len(bad))}


def render(summary: dict) -> str:
    lines = ["# rsrc_roundtrip：模板 VI 往返稳定性", "",
             "| VI | 状态 | 块 | 字节相等 | 用时 ms |", "|---|---|---|---|---|"]
    for r in summary["results"]:
        same = sum(1 for b in r["blocks"].values() if b.get("same"))
        byte = sum(1 for b in r["blocks"].values() if b.get("byte_equal"))
        lines.append("| `%s` | %s | %d/%d 结构一致 | %d | %d |" % (
            Path(r["vi"]).name, r["status"], same, len(r["blocks"]), byte,
            r.get("elapsed_ms") or 0))
    if summary["fail"]:
        lines += ["", "## 失败项", ""]
        for r in summary["results"]:
            if r["status"] != "OK":
                lines.append("- `%s`：%s" % (Path(r["vi"]).name,
                                             "；".join(r["problems"])[:300]))
    lines += ["", summary["verdict"]]
    return "\n".join(lines) + "\n"


def _selftest() -> int:
    fails = []

    def chk(name, cond):
        print(("  [PASS] " if cond else "  [FAIL] ") + name)
        if not cond:
            fails.append(name)

    tmpl = REPO / "gen" / "templates" / "sub_add_template.vi"
    rep = roundtrip(tmpl, timeout=600)
    chk("模板往返 OK", rep["status"] == "OK")
    chk("至少比到一个块", len(rep["blocks"]) >= 1)
    chk("FPHb 结构一致", rep["blocks"].get("FPHb.xml", {}).get("same") is True)
    chk("BDHb 结构一致", rep["blocks"].get("BDHb.xml", {}).get("same") is True)
    chk("产物是 .vi 且非空", (rep.get("vi_size") or 0) > 1000)
    chk("verdict 带计数", rep["verdict"] == "RSRC_ROUNDTRIP=OK")

    try:
        roundtrip(REPO / "gen" / "templates" / "__nope__.vi")
        chk("缺文件应抛错", False)
    except RoundtripError:
        chk("缺文件应抛错", True)

    print("RSRC_ROUNDTRIP_SELFTEST=%s %d/%d" % (
        "PASS" if not fails else "FAIL", 7 - len(fails), 7))
    return 0 if not fails else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="模板 VI 往返稳定性检查（离线）")
    ap.add_argument("--vi", action="append", default=[], help="单个 VI（可重复）")
    ap.add_argument("--glob", default=None, help="glob 模式，如 gen/templates/*.vi")
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", default=None, help="写 markdown 报告")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    paths = [Path(p) for p in args.vi]
    if args.glob:
        paths += [Path(p) for p in sorted(globmod.glob(args.glob, root_dir=str(REPO)))
                  if Path(p).is_file()] if False else [
            Path(p) for p in sorted(globmod.glob(str(REPO / args.glob)))
            if Path(p).is_file()]
    if not paths:
        print("用法错误：需要 --vi 或 --glob（或 --selftest）", file=sys.stderr)
        return EXIT_USAGE

    summary = run_many(paths, timeout=args.timeout)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(summary), encoding="utf-8")
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        print(render(summary))
    print(summary["verdict"])
    return EXIT_OK if summary["fail"] == 0 else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
