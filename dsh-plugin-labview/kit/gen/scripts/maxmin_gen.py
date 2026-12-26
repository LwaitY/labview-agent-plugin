#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1b 数组最值：Array Max & Min（1907_203）模板法生成器

模板（用户手工）：`gen\templates\array_maxmin_template.vi` -> extract\array_maxmin_template\
  数组(数组输入) -> Array Max & Min(1907_203) -> 最大值(+最大索引/最小值/最小索引)
生成：拷贝模板 -> 改 VI 内部名 -> (StdNum 规范化) -> 重建 -> 规范化。
验收：[1,5,3] -> 最大值5/最大索引1/最小值1/最小索引0。

用法:
  python maxmin_gen.py build [--name array_maxmin] [--no-normalize] [--no-verify]
  python maxmin_gen.py test --vi <vi> [--vectors "1,5,3=5,1,1,0;..."]
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import log, normalize_vi  # noqa: E402

SRC = GEN_DIR / "extract" / "array_maxmin_template"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
VERIFY_VBS = Path(__file__).resolve().parent / "verify_maxmin.vbs"


def build(name="array_maxmin", normalize=True):
    if not (SRC / "array_maxmin_template.xml").exists():
        log("失败：模板提取不存在 %s（请先提取 templates/array_maxmin_template.vi）" % SRC)
        return False, None, None
    out_dir = GEN_DIR / "extract" / name
    out_vi = GEN_DIR / "out" / (name + ".vi")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(SRC, out_dir)

    main_f = out_dir / "array_maxmin_template.xml"
    t = main_f.read_text(encoding="utf-8")
    t = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
               lambda m: m.group(1) + name + ".vi" + m.group(2), t)
    main_f.write_text(t, encoding="utf-8", newline="\n")

    fphb_f = out_dir / "array_maxmin_template_FPHb.xml"
    if fphb_f.exists():
        ft = fphb_f.read_text(encoding="utf-8")
        ft = ft.replace("<StdNumMin>-inf (0xFFF0000000000000)</StdNumMin>",
                        "<StdNumMin>-2147483648</StdNumMin>")
        ft = ft.replace("<StdNumMax>inf (0x7FF0000000000000)</StdNumMax>",
                        "<StdNumMax>2147483647</StdNumMax>")
        ft = ft.replace("<StdNumInc>0 (0x0000000000000000)</StdNumInc>", "<StdNumInc>0</StdNumInc>")
        fphb_f.write_text(ft, encoding="utf-8", newline="\n")

    rc, _ = run_pylabview(["-c", "-m", str(main_f), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-200:]))
    log("生成成功: %s（模板：array_maxmin_template，1907_203，4 输出）" % out_vi)
    return True, out_vi, out_dir


def run_vec(vi, nums, exp):
    r = subprocess.run([CSCRIPT, "//Nologo", str(VERIFY_VBS), str(vi), nums, exp, "数组"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    m = re.search(r"RESULT=([^\r\n]+)", out)
    return {"ok": "VERDICT=PASS" in out, "run_ok": "RUN_OK" in out,
            "got": m.group(1).strip() if m else None, "raw": out}


def cmd_test(args):
    ok_all = True
    for v in args.vectors.split(";"):
        nums, _, exp = v.partition("=")
        r = run_vec(args.vi, nums, exp)
        ok_all = ok_all and r["ok"]
        print("  数组=[%s] -> %s 期望=%s run_ok=%s -> %s"
              % (nums, r["got"], exp, r["run_ok"], "PASS" if r["ok"] else "FAIL"))
        if not r["ok"]:
            print(r["raw"][-600:])
    print("VERDICT=%s" % ("PASS" if ok_all else "FAIL"))
    return 0 if ok_all else 5


def main():
    ap = argparse.ArgumentParser(description="Array Max & Min 生成器（模板法）")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", default="array_maxmin")
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--no-verify", action="store_true")
    t = sub.add_parser("test")
    t.add_argument("--vi", required=True)
    t.add_argument("--vectors", default="1,5,3=5,1,1,0;2,3,4=4,2,2,0;7=7,0,7,0;-2,-8=-2,0,-8,1")
    args = ap.parse_args()
    if args.cmd == "build":
        ok, vi, _ = build(args.name, normalize=not args.no_normalize)
        if not ok:
            return 2
        print("VI=%s" % vi)
        if not args.no_verify:
            return cmd_test(argparse.Namespace(
                vi=str(vi), vectors="1,5,3=5,1,1,0;2,3,4=4,2,2,0;7=7,0,7,0;-2,-8=-2,0,-8,1"))
        return 0
    if args.cmd == "test":
        return cmd_test(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
