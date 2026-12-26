#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1 结构：Diagram Disable Structure（commentNode）生成器

以官方 `Diagram Disable Structure.vi` 提取为模板（gen/tmp/seq_probe/disable）：
  结构 class="commentNode"：tunnelList/commentTun + diagramList(2 帧) + activeDiag + commentMode。
  启用帧执行；禁用帧内的代码**不参与编译**（模板内放的是 "Multiply 接字符串" 这类本应 broken
  的代码，用来证明禁用语义 —— 若禁用帧被编译，VI 必 broken）。
  顶层：X + Y -> 结果（prim 1050 Add）。控件名 X/Y/结果（模板 VI 文本编码为 mac_roman，
  不新增中文，避免编码失败）。

生成：拷贝模板 -> 改 VI 内部名 -> 重建 -> 规范化。
验收：X=5,Y=3 -> 8；X=7,Y=2 -> 9。

用法:
  python disable_gen.py build [--name disable_demo] [--no-normalize] [--no-verify]
  python disable_gen.py test --vi <vi> [--vectors "5,3=8;7,2=9"]

注：验证用 gen/scripts/verify_disable.vbs（由 verify_expr.vbs 派生，控件名 X/Y/结果）。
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

# 模板提取目录：历史上是 gen/tmp/seq_probe/disable（临时目录，未入库）——
# 新克隆的仓库里它不存在，disable 路由就整个不可用（wave-52 修）。
# 现在按顺序找：tmp 里的实验提取 -> 已入库的 gen/extract/batch_disable。
TEMPLATE_CANDIDATES = (
    GEN_DIR / "tmp" / "seq_probe" / "disable",
    GEN_DIR / "extract" / "batch_disable",
)


def template_dir():
    for d in TEMPLATE_CANDIDATES:
        if (d / "main.xml").exists():
            return d
    return TEMPLATE_CANDIDATES[-1]


def is_in_place(template, out_dir):
    """模板与输出目录是否同一路径（同一则必须原地改写，绝不可 rmtree 模板）。"""
    try:
        return Path(template).resolve() == Path(out_dir).resolve()
    except OSError:
        return False
VERIFY_VBS = Path(__file__).resolve().parent / "verify_disable.vbs"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())


def build(name="disable_demo", normalize=True, out_root=None):
    template = template_dir()
    if not (template / "main.xml").exists():
        log("失败：模板提取不存在 %s" % template)
        return False, None, None
    root = Path(out_root) if out_root else GEN_DIR
    out_dir = root / "extract" / name
    out_vi = root / "out" / (name + ".vi")
    out_vi.parent.mkdir(parents=True, exist_ok=True)
    # 模板可能与输出目录**是同一个**（用例名 batch_disable + 兜底模板 gen/extract/batch_disable）：
    # 此时绝不能 rmtree/copytree，否则先删模板再复制失败（G2 真机 26/27 的唯一红点就是这么来的）。
    in_place = is_in_place(template, out_dir)
    if in_place:
        log("模板与输出目录同一（%s）：原地改写，不复制" % template)
    else:
        if out_dir.exists():
            shutil.rmtree(out_dir)
        shutil.copytree(template, out_dir)

    # 仅改 VI 内部名（ASCII，安全）；控件名保持 X/Y/结果，不新增中文
    main_f = out_dir / "main.xml"
    t = main_f.read_text(encoding="utf-8")
    t = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
               lambda m: m.group(1) + name + ".vi" + m.group(2), t)
    main_f.write_text(t, encoding="utf-8", newline="\n")

    rc, _ = run_pylabview(["-c", "-m", str(main_f), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-200:]))
    log("生成成功: %s（模板：Diagram Disable；commentNode + commentTun）" % out_vi)
    return True, out_vi, out_dir


def run_xy(vi, x, y):
    r = subprocess.run([CSCRIPT, "//Nologo", str(VERIFY_VBS), str(vi),
                        repr(float(x)), repr(float(y)), "0"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    m = re.search(r"RESULT=([^\r\n]+)", out)
    got = m.group(1).strip() if m else None
    try:
        got = float(got)
    except (TypeError, ValueError):
        pass
    return {"run_ok": "RUN_OK" in out, "result": got, "raw": out}


def cmd_test(args):
    ok_all = True
    for v in args.vectors.split(";"):
        a, _, exp = v.partition("=")
        a, b = (a.split(",") + ["0"])[:2]
        exp = float(exp) if exp else 0.0
        r = run_xy(args.vi, float(a), float(b))
        got = r["result"]
        ok = (r["run_ok"] and isinstance(got, float) and abs(got - exp) < 1e-6)
        ok_all = ok_all and ok
        print("  X=%s Y=%s -> %s 期望=%s run_ok=%s -> %s"
              % (a, b, got, exp, r["run_ok"], "PASS" if ok else "FAIL"))
        if not ok:
            print(r["raw"][-700:])
    print("VERDICT=%s" % ("PASS" if ok_all else "FAIL"))
    return 0 if ok_all else 5


def main():
    ap = argparse.ArgumentParser(description="Diagram Disable Structure 生成器")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", default="disable_demo")
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--no-verify", action="store_true")
    t = sub.add_parser("test")
    t.add_argument("--vi", required=True)
    t.add_argument("--vectors", default="5,3=8;7,2=9")
    args = ap.parse_args()
    if args.cmd == "build":
        ok, vi, _ = build(args.name, normalize=not args.no_normalize)
        if not ok:
            return 2
        print("VI=%s" % vi)
        if not args.no_verify:
            return cmd_test(argparse.Namespace(vi=str(vi), vectors="5,3=8;7,2=9"))
        return 0
    if args.cmd == "test":
        return cmd_test(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
