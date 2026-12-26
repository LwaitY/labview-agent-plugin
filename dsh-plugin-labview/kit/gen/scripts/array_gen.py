#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T11 数组数据处理器：数组求和（Add Array Elements = prim 1903_210）

数据源（权威样本，由用户在 LabVIEW 2025 手工搭建）：
  templates/array_sum_template.vi  ->  extract/array_sum_template/
  结构：数值数组输入("数组") --prim 1903_210--> 数值指示器("数值")
  语义实测：SUM([1,2,3])=6

生成：extract/<name>/ -> out/<name>.vi（默认规范化）
用法:
  python array_gen.py build [--name array_sum] [--no-normalize]
  python array_gen.py test --vi <vi路径> [--vectors "1,2,3=6;-1.5,2.5,4=5;=0;10=10"]

附注：早期"forLoop + auto-index 隧道"路线不可用（pylabview 重建后结构无法编译），
      已确认 Add Array Elements 为普通 prim（1903_210，Array->NumFloat64），
      本生成器以模板为基础（如需扩展为更多数组运算，可在模板内替换/增加 prim）。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import log, normalize_vi  # noqa: E402

TEMPLATE_DIR = GEN_DIR / "extract" / "array_sum_template"
TEMPLATE_MAIN = TEMPLATE_DIR / "array_sum_template.xml"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
VERIFY_VBS = Path(__file__).resolve().parent / "verify_array.vbs"


def build(name="array_sum", normalize=True, key="1903_210"):
    """以人工模板为蓝本生成数组归约 VI（默认 1903_210 Add Array Elements；可换 key）"""
    if not TEMPLATE_MAIN.exists():
        log("失败：模板提取不存在 %s（请先提取 templates/array_sum_template.vi）" % TEMPLATE_MAIN)
        return False, None, None
    out_dir = GEN_DIR / "extract" / name
    out_vi = GEN_DIR / "out" / (name + ".vi")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(TEMPLATE_DIR, out_dir)

    main_f = out_dir / "array_sum_template.xml"
    t = main_f.read_text(encoding="utf-8")
    t = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
               lambda m: m.group(1) + name + ".vi" + m.group(2), t)
    main_f.write_text(t, encoding="utf-8", newline="\n")

    # BDHb：替换原语（resID_primIndex），保持 Array->标量 端子结构
    resid, pidx = key.split("_")
    bdh_f = out_dir / "array_sum_template_BDHb.xml"
    bt = bdh_f.read_text(encoding="utf-8")
    bt = re.sub(r'<primResID>\d+</primResID>', '<primResID>%s</primResID>' % resid, bt)
    bt = re.sub(r'<primIndex>\d+</primIndex>', '<primIndex>%s</primIndex>' % pidx, bt)
    bdh_f.write_text(bt, encoding="utf-8", newline="\n")

    # FPHb：StdNum* 带括号的值会使 pylabview 的 int 分支解析失败 -> 规范化为纯整数
    fphb_f = out_dir / "array_sum_template_FPHb.xml"
    ft = fphb_f.read_text(encoding="utf-8")
    ft = ft.replace("<StdNumMin>-inf (0xFFF0000000000000)</StdNumMin>",
                    "<StdNumMin>-2147483648</StdNumMin>")
    ft = ft.replace("<StdNumMax>inf (0x7FF0000000000000)</StdNumMax>",
                    "<StdNumMax>2147483647</StdNumMax>")
    ft = ft.replace("<StdNumInc>0 (0x0000000000000000)</StdNumInc>",
                    "<StdNumInc>0</StdNumInc>")
    fphb_f.write_text(ft, encoding="utf-8", newline="\n")

    rc, _ = run_pylabview(["-c", "-m", str(main_f), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-160:]))
    (out_dir / "array_meta.json").write_text(json.dumps({
        "in_name": "数组", "out_name": "数值",
        "prim": "%s (key)" % key,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    log("生成成功: %s（模板：array_sum_template；prim %s）" % (out_vi, key))
    return True, out_vi, out_dir


def cmd_test(args):
    meta_p = Path(args.vi).parent.parent / "extract" / Path(args.vi).stem / "array_meta.json"
    in_name, out_name = args.in_name or "数组", args.out_name or "数值"
    if meta_p.exists():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        in_name = args.in_name or meta.get("in_name", in_name)
        out_name = args.out_name or meta.get("out_name", out_name)
    ok_all = True
    for v in args.vectors.split(";"):
        nums, _, exp = v.partition("=")
        exp = exp if exp else "0"
        r = subprocess.run(
            [CSCRIPT, "//Nologo", str(VERIFY_VBS), args.vi, nums, exp, in_name, out_name],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        passed = "VERDICT=PASS" in out
        got = re.search(r"RESULT=([^\r\n]+)", out)
        print("  SUM([%s]) -> %s 期望=%s %s" % (
            nums, got.group(1) if got else "?", exp, "PASS" if passed else "FAIL"))
        if not passed:
            print(out[-500:])
            ok_all = False
    return 0 if ok_all else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", default="array_sum")
    p.add_argument("--key", default="1903_210", help="原语 key（默认 1903_210 Add Array Elements）")
    p.add_argument("--no-normalize", action="store_true")
    t = sub.add_parser("test")
    t.add_argument("--vi", required=True)
    t.add_argument("--in-name", default="")
    t.add_argument("--out-name", default="")
    t.add_argument("--vectors", default="1,2,3=6;-1.5,2.5,4=5;=0;10=10")
    args = ap.parse_args()
    if args.cmd == "build":
        ok, vi, _ = build(args.name, normalize=not args.no_normalize, key=args.key)
        if not ok:
            return 2
        print("VI=%s" % vi)
        return 0
    if args.cmd == "test":
        return cmd_test(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
