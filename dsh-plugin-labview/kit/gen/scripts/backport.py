#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T7b 跨版本回退（backport）：修改版本标号 -> pylabview 按目标版本重建 -> 验证

原理（pylabview README「Backport VI files」）：LV 版本号存于 XML（LVSR 与 vers 两个段），
pylabview 重建时依据版本标号选择各代二进制结构布局；改小版本号即可生成旧版格式文件。

验证链：提取 -> 改版本 -> 重建 -> 回提取核对版本 -> LabVIEW 加载 -> 运行读数（可选向量）

用法:
  python backport.py build --vi out/x.vi --target 19.0 [--out out/bp.vi] [--vectors "7,3,40"]
  python backport.py sweep --vi out/x.vi [--targets 23.0,21.0,20.0,19.0,18.0] [--vectors ...]
  python backport.py explore --vi out/x.vi            # 扫到较低版本找边界
输出:
  sweep: verify/backport_<tag>.json / .md
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prim_gen as pg  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402

from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
SCRIPTS = Path(__file__).resolve().parent
VERIFY = GEN_DIR / "verify"
EXTRACT = GEN_DIR / "extract"
OPEN_VBS = SCRIPTS / "open_vi.vbs"
RUN_VBS = SCRIPTS / "run_vi.vbs"
LVSR_VER_RE = re.compile(r'<Version Major="(\d+)" Minor="(\d+)" Bugfix="(\d+)" '
                         r'Stage="([^"]+)" Build="(\d+)" />')
VERS_VER_RE = re.compile(r'<Version Major="(\d+)" Minor="(\d+)" Bugfix="(\d+)" '
                         r'Stage="([^"]+)" Build="(\d+)" Language="(\d+)" '
                         r'Info="([^"]*)" Comment="([^"]*)" />')


def log(msg):
    print("[backport] %s" % msg)


def fmt_ver(target):
    return "%d.%d" % (target[0], target[1])


def parse_target(s):
    parts = s.split(".")
    return (int(parts[0]), int(parts[1]))


def patch_versions(main_text, target):
    """把 LVSR 与 vers 两个 Version 元素改为目标版本（release）"""
    major, minor = target
    i, j = main_text.index("<LVSR>"), main_text.index("</LVSR>")
    seg = main_text[i:j]
    new_seg, n1 = LVSR_VER_RE.subn(
        '<Version Major="%d" Minor="%d" Bugfix="0" Stage="release" Build="0" />'
        % (major, minor), seg, count=1)
    if n1 != 1:
        raise ValueError("LVSR 版本元素未找到")
    main_text = main_text[:i] + new_seg + main_text[j:]

    i, j = main_text.index("<vers>"), main_text.index("</vers>")
    seg = main_text[i:j]

    def repl(m):
        return ('<Version Major="%d" Minor="%d" Bugfix="0" Stage="release" Build="0" '
                'Language="%s" Info="%s" Comment="" />'
                % (major, minor, m.group(6), fmt_ver(target)))

    new_seg, n2 = VERS_VER_RE.subn(repl, seg, count=1)
    if n2 != 1:
        raise ValueError("vers 版本元素未找到")
    return main_text[:i] + new_seg + main_text[j:], {"lvsr": n1, "vers": n2}


def read_versions(main_xml):
    """读取提取文件中的版本标号"""
    text = Path(main_xml).read_text(encoding="utf-8", errors="replace")
    out = {}
    i, j = text.index("<LVSR>"), text.index("</LVSR>")
    m = LVSR_VER_RE.search(text[i:j])
    if m:
        out["lvsr"] = "%s.%s.%s.%s" % (m.group(1), m.group(2), m.group(3), m.group(5))
    i, j = text.index("<vers>"), text.index("</vers>")
    m = VERS_VER_RE.search(text[i:j])
    if m:
        out["vers"] = "%s.%s.%s.%s Info=%s" % (m.group(1), m.group(2), m.group(3),
                                               m.group(5), m.group(7))
    return out


def com_check(vbs, vi):
    r = subprocess.run([CSCRIPT, "//Nologo", str(vbs), str(vi)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    return (r.stdout or "") + "\n" + (r.stderr or "")


def build(vi_in, target, out_vi, vectors=None):
    tag = "%s_%s" % (Path(vi_in).stem, fmt_ver(target))
    t0 = time.time()
    entry = {"vi_in": str(vi_in), "target": fmt_ver(target), "out": str(out_vi),
             "tag": tag}
    work = EXTRACT / ("backport_%s" % tag)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    rc, out = run_pylabview(["-i", str(vi_in), "-x", "-m", str(work / "main.xml")],
                            VERIFY / ("backport_%s_extract.log" % tag))
    if not (work / "main.xml").exists():
        entry.update({"ok": False, "stage": "extract", "err": out[-300:]})
        return entry
    entry["extract_ok"] = True

    text = (work / "main.xml").read_text(encoding="utf-8")
    entry["ver_before"] = read_versions(work / "main.xml")
    try:
        new_text, _ = patch_versions(text, target)
    except ValueError as ex:
        entry.update({"ok": False, "stage": "patch", "err": str(ex)})
        return entry
    (work / "main.xml").write_text(new_text, encoding="utf-8", newline="\n")
    entry["ver_patched"] = read_versions(work / "main.xml")
    entry["patch_ok"] = True

    out_vi = Path(out_vi)
    if out_vi.exists():
        out_vi.unlink()
    rc, out = run_pylabview(["-c", "-m", str(work / "main.xml"), "-i", str(out_vi)],
                            VERIFY / ("backport_%s_rebuild.log" % tag))
    if not out_vi.exists():
        entry.update({"ok": False, "stage": "rebuild", "err": out[-400:]})
        return entry
    entry["rebuild_ok"] = True

    rdx = EXTRACT / ("backport_%s_rdx" % tag)
    if rdx.exists():
        shutil.rmtree(rdx)
    rdx.mkdir(parents=True)
    run_pylabview(["-i", str(out_vi), "-x", "-m", str(rdx / "main.xml")],
                  VERIFY / ("backport_%s_rdx.log" % tag))
    if (rdx / "main.xml").exists():
        entry["ver_after"] = read_versions(rdx / "main.xml")
        entry["ver_stamp_ok"] = (entry["ver_after"].get("vers", "").startswith(fmt_ver(target)))

    out = com_check(OPEN_VBS, out_vi)
    entry["load_ok"] = "OPEN_OK" in out
    if not entry["load_ok"]:
        entry["load_raw"] = out[-300:]
        entry["stage"] = "load"
        entry["err"] = out[-300:]
    if entry["load_ok"] and vectors:
        rows = []
        ok_all = True
        for a, b, exp in vectors:
            r = pg.run_read(out_vi, a, b)
            got = r["result"]
            ok = bool(r["run_ok"]) and got is not None and not isinstance(got, str) \
                and abs(float(got) - float(exp)) < 1e-6
            ok_all = ok_all and ok
            rows.append({"a": a, "b": b, "expect": exp, "got": got,
                         "run_ok": r["run_ok"], "ok": ok})
        entry["run_ok"] = ok_all
        entry["runs"] = rows
        if not ok_all:
            entry["stage"] = "run"
            entry["err"] = str(rows)[-300:]
    elif entry["load_ok"]:
        out = com_check(RUN_VBS, out_vi)
        entry["run_ok"] = "RUNNABLE" in out
        entry["run_raw"] = out[-200:]

    entry["ok"] = bool(entry.get("rebuild_ok") and entry.get("load_ok")
                       and entry.get("run_ok", True))
    entry["elapsed"] = round(time.time() - t0, 1)
    return entry


def run_sweep(vi, targets, vectors=None, out_dir=None):
    t0 = time.time()
    stem = Path(vi).stem
    out_dir = Path(out_dir) if out_dir else (GEN_DIR / "out")
    entries = []
    for t in targets:
        out_vi = out_dir / ("backport_%s_%s.vi" % (stem, fmt_ver(t)))
        log("==== %s -> %s ====" % (stem, fmt_ver(t)))
        e = build(vi, t, out_vi, vectors=vectors)
        entries.append(e)
        log("  %s  rebuild=%s load=%s run=%s  ver_after=%s（%.1fs）" % (
            "OK" if e.get("ok") else "FAIL", e.get("rebuild_ok"),
            e.get("load_ok"), e.get("run_ok"),
            (e.get("ver_after") or {}).get("vers"), e.get("elapsed", 0)))
        if not e.get("ok"):
            log("  失败阶段=%s err=%s" % (e.get("stage"), str(e.get("err"))[-200:]))

    ts = time.strftime("%Y%m%d_%H%M%S")
    data = {"vi": str(vi), "time": ts, "total": len(entries),
            "pass": sum(1 for e in entries if e.get("ok")), "entries": entries}
    jp = VERIFY / ("backport_%s_%s.json" % (stem, ts))
    jp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (VERIFY / ("backport_%s.json" % stem)).write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# Backport 报告：%s" % stem, "",
             "目标 %d 个，通过 %d 个，总耗时 %.1fs" % (
                 len(entries), data["pass"], time.time() - t0), "",
             "| 目标 | 重建 | 版本戳 | 加载 | 运行 | 判定 | 用时 |",
             "|---|---|---|---|---|---|---|"]
    for e in entries:
        lines.append("| %s | %s | %s | %s | %s | **%s** | %.1fs |" % (
            e["target"], e.get("rebuild_ok"), e.get("ver_stamp_ok", "-"),
            e.get("load_ok"), e.get("run_ok"), "OK" if e.get("ok") else "FAIL",
            e.get("elapsed", 0)))
    mp = VERIFY / ("backport_%s_%s.md" % (stem, ts))
    mp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (VERIFY / ("backport_%s.md" % stem)).write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    log("报告: %s / %s" % (jp, mp))
    print("BACKPORT_RESULT=%d/%d" % (data["pass"], data["total"]))
    return data


def main():
    ap = argparse.ArgumentParser(description="跨版本回退（backport）")
    sub = ap.add_subparsers(dest="cmd")
    p1 = sub.add_parser("build")
    p1.add_argument("--vi", required=True)
    p1.add_argument("--target", required=True)
    p1.add_argument("--out", default=None)
    p1.add_argument("--vectors", default="")
    p2 = sub.add_parser("sweep")
    p2.add_argument("--vi", required=True)
    p2.add_argument("--targets", default="23.0,21.0,20.0,19.0,18.0")
    p2.add_argument("--vectors", default="")
    p2.add_argument("--out-dir", default=None)
    p3 = sub.add_parser("explore")
    p3.add_argument("--vi", required=True)
    p3.add_argument("--vectors", default="")
    args = ap.parse_args()

    def vecs(s):
        out = []
        for v in s.split():
            a, b, e = v.split(",")
            out.append((float(a), float(b), float(e)))
        return out or None

    if args.cmd == "build":
        out_vi = Path(args.out) if args.out else \
            GEN_DIR / "out" / ("backport_%s_%s.vi" % (Path(args.vi).stem, args.target))
        e = build(Path(args.vi), parse_target(args.target), out_vi, vectors=vecs(args.vectors))
        print(json.dumps({k: v for k, v in e.items() if k not in ("runs",)},
                         ensure_ascii=False, indent=1))
        return 0 if e.get("ok") else 5
    if args.cmd in ("sweep", "explore"):
        targets = args.targets if args.cmd == "sweep" else "23.0,21.0,20.0,19.0,18.0,17.0,15.0,14.0,12.0"
        data = run_sweep(Path(args.vi), [parse_target(t) for t in targets.split(",")],
                         vectors=vecs(args.vectors),
                         out_dir=getattr(args, "out_dir", None))
        return 0 if data["pass"] == data["total"] else 5
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
