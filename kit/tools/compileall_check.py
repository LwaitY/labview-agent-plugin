#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compileall_check — 全量语法检查 + 源文件编码/BOM/换行审计（只读）

用法:
  python -X utf8 tools\\compileall_check.py                 # 人类可读摘要
  python -X utf8 tools\\compileall_check.py --json out.json  # 另存机读报告
  python -X utf8 tools\\compileall_check.py --strict-vbs    # 把损坏的 .vbs 也算失败

退出码: 0=全部 .py 可编译（且有镜像 .py 的产物文件编码正常）
        1=存在编译失败 / 存在坏字节文件（--strict-vbs 时含 .vbs）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", "tmp", "out", ".mypy_cache", ".pytest_cache"}
AUDIT_EXT = {".py", ".vbs", ".json", ".md", ".txt", ".bat", ".xml", ".pyi"}
PY_EXT = {".py", ".pyi"}


def _rel(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def iter_files(exts):
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = Path(dirpath) / fn
            if p.suffix.lower() in exts:
                yield p


def check_syntax(py_files):
    """内存编译（不落 .pyc、不写磁盘）：bytes 输入会自动识别 coding 声明"""
    import warnings

    ok, fail = 0, []
    for p in py_files:
        try:
            src = p.read_bytes()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                compile(src, str(p), "exec")
            ok += 1
        except SyntaxError as exc:
            fail.append({"file": _rel(p),
                         "error": "%s at line %s: %s" % (type(exc).__name__, exc.lineno, exc.msg)})
        except ValueError as exc:       # 源码里含 NUL 等
            fail.append({"file": _rel(p), "error": "%s: %s" % (type(exc).__name__, exc)})
        except Exception as exc:  # noqa: BLE001
            fail.append({"file": _rel(p), "error": "%s: %s" % (type(exc).__name__, exc)})
    return ok, fail


def audit_encoding(files):
    """分类: utf-8 / utf-16 / gbk-only / broken(都解不了)；顺带记 BOM 与换行类型"""
    rows, bom, mixed = [], [], []
    for p in files:
        raw = p.read_bytes()
        item = {"file": _rel(p), "bytes": len(raw)}
        text = None
        codec = None
        if raw.startswith(b"\xef\xbb\xbf"):
            item["bom"] = "utf-8"
            try:
                text, codec = raw.decode("utf-8-sig"), "utf-8"
            except UnicodeDecodeError:
                pass
        elif raw.startswith(b"\xff\xfe"):
            item["bom"] = "utf-16-le"
            try:
                text, codec = raw[2:].decode("utf-16-le"), "utf-16le"
            except UnicodeDecodeError:
                pass
        elif raw.startswith(b"\xfe\xff"):
            item["bom"] = "utf-16-be"
            try:
                text, codec = raw[2:].decode("utf-16-be"), "utf-16be"
            except UnicodeDecodeError:
                pass
        if item.get("bom"):
            bom.append(_rel(p))
        if text is None and not item.get("bom"):
            for cand in ("utf-8", "gbk"):
                try:
                    text, codec = raw.decode(cand), cand
                    break
                except UnicodeDecodeError:
                    continue
        if text is None:
            codec = "broken"
            item["error"] = "utf-8 与 gbk 均解码失败（有坏字节）"
            text = raw.decode("latin-1")   # 只为统计换行结构
            stats_only = True
        else:
            stats_only = False
        if codec in ("utf-8", "utf-8sig") and not stats_only:
            item["fffd"] = text.count("\ufffd")
            if item["fffd"]:
                item["codec"] = "utf8-with-fffd"
        crlf, lf = text.count("\r\n"), text.count("\n") - text.count("\r\n")
        if crlf and lf:
            item["newline"] = "mixed"
            mixed.append(_rel(p))
        elif crlf:
            item["newline"] = "crlf"
        else:
            item["newline"] = "lf"
        item["codec"] = codec if not item.get("codec") else item["codec"]
        rows.append(item)
    return rows, bom, mixed


def _console():
    """尽力复用 console_out（GBK 控制台也不崩）；失败就算了"""
    try:
        sys.path.insert(0, str(ROOT / "gen" / "scripts"))
        import console_out

        console_out.configure()
    except Exception:  # noqa: BLE001
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="", help="机读报告输出路径")
    ap.add_argument("--strict-vbs", action="store_true", help="损坏的 .vbs 也计入失败")
    args = ap.parse_args()
    _console()
    t0 = time.time()

    py_files = sorted(iter_files(PY_EXT))
    ok, fail = check_syntax(py_files)
    rows, bom, mixed = audit_encoding(sorted(iter_files(AUDIT_EXT)))

    broken = [r for r in rows if str(r.get("codec", "")).startswith("broken")]
    gbk_only = [r for r in rows if r.get("codec") == "gbk"]
    vbs_broken = [r for r in broken if r["file"].lower().endswith(".vbs")]
    py_broken = [r for r in broken if r["file"].lower().endswith((".py", ".pyi"))]

    print("== compileall: %d/%d .py 编译通过，失败 %d" % (ok, len(py_files), len(fail)))
    for f in fail:
        print("   FAIL %s :: %s" % (f["file"], f["error"]))
    print("== 编码审计: %d 文件（utf-8 %d / gbk-only %d / broken %d）"
          % (len(rows), sum(1 for r in rows if r.get("codec") == "utf-8"),
             len(gbk_only), len(broken)))
    for r in gbk_only:
        print("   GBK-ONLY %s" % r["file"])
    for r in broken[:40]:
        print("   BROKEN   %s (%s)" % (r["file"], r.get("error", "含 U+FFFD")))
    print("== BOM: %d 个 -> %s" % (len(bom), ", ".join(bom) if bom else "-"))
    print("== 混用 CRLF/LF: %d 个 -> %s" % (len(mixed), ", ".join(mixed[:12]) if mixed else "-"))

    verdict = 0
    if fail or py_broken:
        verdict = 1
    if args.strict_vbs and vbs_broken:
        verdict = 1
    print("COMPILE_CHECK=%s files=%d fails=%d broken=%d (%.1fs)"
          % ("FAIL" if verdict else "PASS", len(py_files), len(fail), len(broken), time.time() - t0))

    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        from collections import Counter

        by_codec = Counter(str(r.get("codec")) for r in rows)
        # 只落"有问题"的行，避免报告几百 KB
        issues = [r for r in rows
                  if str(r.get("codec")) != "utf-8" or r.get("bom")
                  or r.get("newline") == "mixed" or r.get("fffd")]
        out.write_text(json.dumps({
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "python": sys.version,
            "files_py": len(py_files), "compile_ok": ok, "compile_fail": fail,
            "audit": {"files": len(rows), "by_codec": dict(by_codec),
                      "bom": bom, "mixed_newline": mixed, "issues": issues},
            "broken": [r["file"] for r in broken],
            "verdict": "FAIL" if verdict else "PASS",
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print("report: %s" % out)
    return verdict


if __name__ == "__main__":
    raise SystemExit(main())
