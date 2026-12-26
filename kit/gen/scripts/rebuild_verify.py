#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重建+再提取+差分验证（用于"已编辑 XML"场景）

用法: python rebuild_verify.py <编辑好的主XML> --tag 名称 [--extract-src 编辑目录]

流程:
  1) 从编辑好的主 XML 重建 VI -> out/<tag>.vi
  2) 再提取（对重建 VI）    -> extract/<tag>_r2/
  3) 对比：编辑目录 vs 再提取目录（配对逻辑与 diff_regress 相同）
  4) 报告 verify/<tag>_rebuild_report.txt / .json
"""
import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import (GEN_DIR, CORE_BLOCKS, compare_dirs,  # noqa: E402
                          run_pylabview, scan_log_warnings)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("xml", help="编辑好的主 XML 路径")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--extract-src", default=None, help="编辑目录（默认=主XML所在目录）")
    args = ap.parse_args()

    xml = Path(args.xml).resolve()
    tag = args.tag
    src_dir = Path(args.extract_src).resolve() if args.extract_src else xml.parent
    src_prefix = xml.stem

    out_vi = GEN_DIR / "out" / (tag + ".vi")
    ex2 = GEN_DIR / "extract" / (tag + "_r2")
    vdir = GEN_DIR / "verify"
    for d in (ex2, vdir, out_vi.parent):
        d.mkdir(parents=True, exist_ok=True)
    if ex2.exists():
        shutil.rmtree(ex2)
    ex2.mkdir(parents=True, exist_ok=True)

    report = {"xml": str(xml), "tag": tag, "started": datetime.now().isoformat()}

    # 1) 重建
    rc1, log1 = run_pylabview(["-c", "-m", str(xml), "-i", str(out_vi)],
                              vdir / ("%s_rebuild.log" % tag))
    if not out_vi.exists():
        print("FAIL: 重建失败 rc=%d，日志 %s" % (rc1, vdir / ("%s_rebuild.log" % tag)))
        return 2
    report["rebuild_rc"] = rc1
    report["rebuild_warnings"] = scan_log_warnings(log1)

    # 2) 再提取
    rc2, log2 = run_pylabview(["-i", str(out_vi), "-x", "-m", str(ex2 / (tag + "_r2.xml")), "-v"],
                              vdir / ("%s_extract_r2.log" % tag))
    if not (ex2 / (tag + "_r2.xml")).exists():
        print("FAIL: 再提取失败 rc=%d，日志 %s" % (rc2, vdir / ("%s_extract_r2.log" % tag)))
        return 2
    report["extract_rc"] = rc2
    report["extract_warnings"] = scan_log_warnings(log2)

    # 3) 对比
    rows = compare_dirs(src_dir, src_prefix, ex2, tag + "_r2")
    report["compare"] = rows

    identical = [r["key"] for r in rows if r["status"] == "identical"]
    different = [r for r in rows if r["status"] == "different"]
    missing = [r for r in rows if r["status"] == "missing"]
    core_status = {k: next((r["status"] for r in rows if r["key"] == k), "absent")
                   for k in CORE_BLOCKS}
    report["summary"] = {"identical": len(identical), "different": len(different),
                         "missing": len(missing), "core_status": core_status}

    # 4) 报告
    lines = []
    lines.append("重建差分报告（编辑版 -> 重建 -> 再提取）  %s" % tag)
    lines.append("=" * 60)
    lines.append("编辑主 XML : %s" % xml)
    lines.append("重建 VI    : %s" % out_vi)
    lines.append("时间       : %s" % report["started"])
    lines.append("")
    lines.append("重建 rc=%s 警告%d条 | 再提取 rc=%s 警告%d条" % (
        rc1, len(report["rebuild_warnings"]), rc2, len(report["extract_warnings"])))
    lines.append("核心块状态: %s" % ", ".join("%s=%s" % (k, v) for k, v in core_status.items()))
    lines.append("")
    lines.append("文件对比 (%d 相同 / %d 不同 / %d 缺失):" % (
        len(identical), len(different), len(missing)))
    for r in rows:
        if r["status"] == "identical":
            lines.append("  [=] %-24s %d bytes" % (r["key"], r["size"]))
        elif r["status"] == "missing":
            lines.append("  [!] %-24s 仅存在于 %s" % (r["key"], r["only_in"]))
        else:
            if "changed_lines" in r:
                lines.append("  [~] %-24s 大小 %d -> %d，%d 行差异" % (
                    r["key"], r["size1"], r["size2"], r["changed_lines"]))
                for s in r.get("sample", [])[:40]:
                    lines.append("        %s" % s)
            else:
                lines.append("  [~] %-24s 二进制不同 %d -> %d bytes" % (
                    r["key"], r["size1"], r["size2"]))
    text = "\n".join(lines)
    (vdir / ("%s_rebuild_report.txt" % tag)).write_text(text, encoding="utf-8")
    with open(vdir / ("%s_rebuild_report.json" % tag), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(text)
    print("")
    print("报告已写入: %s" % (vdir / ("%s_rebuild_report.txt" % tag)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
