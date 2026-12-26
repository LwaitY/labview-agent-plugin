#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T24 For 内嵌 Case 生成器（嵌套模板法，nest_gen）

模板 gen/templates/nested_for_case_template.vi：
  For(N=输入N) + Case(i<2: 真=1/假=2) + 移位寄存器累加 -> 结果
预期：结果 = min(N,2) + max(N-2,0)*2

用法:
  python nest_gen.py build [--name batch_nest_for_case] [--no-normalize]
  python nest_gen.py run --vi <vi> --n 5 --expect 8
"""
import argparse
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import log, normalize_vi  # noqa: E402

TEMPLATE_VI = GEN_DIR / "templates" / "nested_for_case_template.vi"
VERIFY_VBS = Path(__file__).resolve().parent / "verify_multi.vbs"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())

# 模板中的 I32 常量 dco（值见 BDHb <ConstValue>，4 字节大端）
COND_DCO = 350      # i < k 的阈值 k
TRUE_DCO = 411      # TRUE 分支常量
FALSE_DCO = 439     # FALSE 分支常量


def expected(n, cond=2, true_val=1, false_val=2):
    """sum_{i=0..n-1} (i < cond ? true : false)"""
    n = max(int(n), 0)
    hi = min(n, max(int(cond), 0))
    return hi * int(true_val) + (n - hi) * int(false_val)


def set_const_value(text, dco_uid, value):
    """把 bDConstDCO(dco_uid) 的 ConstValue 改成 I32（4 字节大端）"""
    m = re.search(r'<dco class="bDConstDCO" uid="%d">.*?</dco>' % dco_uid, text, re.S)
    if not m:
        raise RuntimeError("找不到常量 dco uid=%d" % dco_uid)
    blk = m.group(0)
    raw = struct.pack(">i", int(value)).hex().upper()
    blk2, n = re.subn(r'<ConstValue>[0-9A-Fa-f]{8}</ConstValue>',
                      '<ConstValue>%s</ConstValue>' % raw, blk, count=1)
    if n != 1:
        raise RuntimeError("dco uid=%d 未找到 ConstValue" % dco_uid)
    return text[:m.start()] + blk2 + text[m.end():]


def build(name="batch_nest_for_case", normalize=True, cond=2, true_val=1, false_val=2):
    if not TEMPLATE_VI.exists():
        log("失败：嵌套模板不存在: %s" % TEMPLATE_VI)
        return False, None, None
    out_dir = GEN_DIR / "extract" / name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    main_xml = out_dir / (name + ".xml")
    rc, _ = run_pylabview(["-i", str(TEMPLATE_VI), "-x", "-m", str(main_xml)],
                          GEN_DIR / "verify" / ("%s_extract.log" % name))
    if not main_xml.exists():
        log("失败：模板提取失败 rc=%d" % rc)
        return False, None, out_dir

    text = main_xml.read_text(encoding="utf-8")
    text = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
                  lambda m: m.group(1) + name + ".vi" + m.group(2), text)
    main_xml.write_text(text, encoding="utf-8", newline="\n")

    bd = out_dir / (name + "_BDHb.xml")
    if not bd.exists():
        log("失败：模板 BDHb 缺失: %s" % bd)
        return False, None, out_dir
    # LabVIEW/pylabview 对"常量值 0"重建后 VI 损坏（cond=0 实测 broken）；
    # i 恒为非负，i<0 与 i<-1 等价，故内部用 -1 规避。
    if int(cond) == 0:
        log("提示: cond=0 与 cond=-1 对 i>=0 等价；内部用 -1 规避常量 0 重建缺陷")
        cond = -1
    bt = bd.read_text(encoding="utf-8")
    try:
        bt = set_const_value(bt, COND_DCO, cond)
        bt = set_const_value(bt, TRUE_DCO, true_val)
        bt = set_const_value(bt, FALSE_DCO, false_val)
    except RuntimeError as ex:
        log("失败：常量参数化失败: %s" % ex)
        return False, None, out_dir
    bd.write_text(bt, encoding="utf-8", newline="\n")
    log("参数: i < %d ? %d : %d（预期 sum = min(N,k)*true + max(N-k,0)*false）"
        % (cond, true_val, false_val))

    out_vi = GEN_DIR / "out" / (name + ".vi")
    rc, _ = run_pylabview(["-c", "-m", str(main_xml), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-160:]))
    log("生成成功: %s（模板：nested_for_case_template）" % out_vi)
    return True, out_vi, out_dir


def run_vec(vi, n, expect=None, cond=2, true_val=1, false_val=2):
    vi = Path(vi).resolve()
    if expect is None:
        expect = expected(n, cond, true_val, false_val)
    r = subprocess.run([CSCRIPT, "//Nologo", str(VERIFY_VBS), str(vi),
                        "结果", "输入N", str(n)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    run_ok = "RUN_OK" in out
    m = re.search(r"RESULT=([^\r\n]+)", out)
    got = None
    if m:
        try:
            got = float(m.group(1).strip())
        except ValueError:
            got = m.group(1).strip()
    ok = run_ok and (expect is None or (isinstance(got, float)
                                       and abs(got - float(expect)) < 1e-6))
    return {"run_ok": run_ok, "result": got, "ok": ok, "out": out.strip()}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", default="batch_nest_for_case")
    p.add_argument("--cond", type=int, default=2, help="阈值 k（i < k），默认 2")
    p.add_argument("--true", dest="true_val", type=int, default=1, help="真分支常量，默认 1")
    p.add_argument("--false", dest="false_val", type=int, default=2, help="假分支常量，默认 2")
    p.add_argument("--no-normalize", action="store_true")
    q = sub.add_parser("run")
    q.add_argument("--vi", required=True)
    q.add_argument("--n", type=int, required=True)
    q.add_argument("--cond", type=int, default=2)
    q.add_argument("--true", dest="true_val", type=int, default=1)
    q.add_argument("--false", dest="false_val", type=int, default=2)
    q.add_argument("--expect", type=float, default=None)
    args = ap.parse_args()

    if args.cmd == "build":
        ok, vi, _ = build(args.name, normalize=not args.no_normalize,
                          cond=args.cond, true_val=args.true_val,
                          false_val=args.false_val)
        print("VI=%s" % vi if ok else "FAIL")
        return 0 if ok else 2
    if args.cmd == "run":
        exp = args.expect
        if exp is None:
            exp = expected(args.n, args.cond, args.true_val, args.false_val)
        r = run_vec(args.vi, args.n, exp, args.cond, args.true_val, args.false_val)
        print("N=%d -> %s（期望 %s：i<%d?%d:%d）run_ok=%s -> %s"
              % (args.n, r["result"], exp, args.cond, args.true_val,
                 args.false_val, r["run_ok"], "PASS" if r["ok"] else "FAIL"))
        return 0 if r["ok"] else 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
