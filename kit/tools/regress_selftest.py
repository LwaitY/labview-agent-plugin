#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M1 回归信任自测（不碰 LabVIEW / COM，纯静态 + 临时目录）

为什么需要：
  M1 的核心是「回归说 PASS 时你得能信」。可信性本身不能靠人肉复查——脚本化自测：
  - 期望值文件是否齐套、格式是否合规（缺了就应判红而不是静默跳过）
  - 回提取关键块判定是否会真的判红（删块、删结构标记、结构类型不符）
  - golden 快照机制能否发现「产物悄悄变了」（改一个字节、删一个块）
  - 宿主不在场时两个入口是否 BLOCKED_LV + 非 0 退出码（而不是假绿）
  - M0 的假绿代码是否被彻底清除（_baseline_end / {4:102} / "absent" 当通过）

用法:
  python tools\\regress_selftest.py            # 全部自测，绿=退出 0
  python tools\\regress_selftest.py --verbose

退出码: 0 全绿；1 有红项；2 用法错误
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "gen" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import golden  # noqa: E402
from diff_regress import (  # noqa: E402
    GEN_DIR,
    judge_extract,
    kind_for_case,
    load_expectation,
)

EXTRACT = GEN_DIR / "extract"
VERBOSE = False
RESULTS = []


def check(name):
    def deco(fn):
        fn._check_name = name
        return fn
    return deco


def report(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    mark = "ok " if ok else "RED"
    print("[%s] %-34s %s" % (mark, name, detail))
    return bool(ok)


@check("expectations-齐套合规")
def t_expectations(tmp):
    cases = ("subvi_const", "subvi_param", "file_write", "file_read",
             "subvi_vilib", "vibe_subvi")
    problems = []
    for c in cases:
        try:
            d = load_expectation(c)
        except Exception as ex:  # noqa: BLE001
            problems.append("%s: %s" % (c, ex))
            continue
        if not d.get("vectors"):
            problems.append("%s: 无 vectors" % c)
        if c == "subvi_vilib" and d.get("invariant") != "finite_positive":
            problems.append("%s: 缺 invariant" % c)
    # 缺文件必须抛异常（不能静默回落）
    try:
        load_expectation("__not_exist_case__")
        problems.append("缺文件未抛异常（存在静默回落）")
    except FileNotFoundError:
        pass
    return report("expectations-齐套合规", not problems, "; ".join(problems)[:300])


@check("judge-真产物全过")
def t_judge_real(tmp):
    dirs = sorted(d for d in EXTRACT.iterdir() if d.is_dir() and d.name.endswith("_rdx"))
    bad = []
    for d in dirs:
        j = judge_extract(d, kind_for_case(d.name[:-4]))
        if not j["ok"]:
            bad.append("%s: %s" % (d.name, "; ".join(j["messages"])[:120]))
    return report("judge-真产物全过", not bad, "%d/%d 通过%s" % (
        len(dirs) - len(bad), len(dirs), ("；红: " + " | ".join(bad[:2])) if bad else ""))


def _negative(tmp, src, kind, mutate, want_in_msg, tag):
    d = tmp / ("neg_%s_%s" % (src.replace("_rdx", ""), tag))
    shutil.copytree(EXTRACT / src, d)
    mutate(d)
    j = judge_extract(d, kind)
    msg = " ".join(j["messages"])
    return (not j["ok"]) and (want_in_msg in msg), msg[:160]


def _drop_bdhb(d):
    for f in d.glob("*_BDHb.xml"):
        f.unlink()


def _drop_fphb(d):
    for f in d.glob("*_FPHb.xml"):
        f.unlink()


def _strip_for(d):
    f = next(d.glob("*_BDHb.xml"))
    f.write_text(f.read_text(encoding="utf-8", errors="replace").replace("forLoop", "forXXXX"),
                 encoding="utf-8")


@check("judge-负向能判红")
def t_judge_negative(tmp):
    cases = [
        ("loop_sum_rdx", "loop", _drop_bdhb, "缺少必需块 BDHb.xml", "nobdhb"),
        ("loop_sum_rdx", "loop", _drop_fphb, "缺少必需块 FPHb.xml", "nofphb"),
        ("loop_sum_rdx", "loop", _strip_for, "缺少结构标记", "nofor"),
        ("prim_add_rdx", "loop", lambda d: None, "缺少结构标记", "wrongkind"),
    ]
    bad = []
    for src, kind, mut, want, tag in cases:
        ok, msg = _negative(tmp, src, kind, mut, want, tag)
        if not ok:
            bad.append("%s/%s -> %s" % (src, tag, msg))
    return report("judge-负向能判红", not bad, "; ".join(bad)[:300])


@check("golden-快照与漂移")
def t_golden(tmp):
    g = tmp / "golden"
    g.mkdir()
    src = EXTRACT / "prim_add_rdx"
    r1 = golden.snapshot_case("prim_add", dirpath=src, golden_dir=g)
    r2 = golden.check_case("prim_add", dirpath=src, golden_dir=g)
    cp = tmp / "tamper_rdx"
    shutil.copytree(src, cp)
    bd = next(cp.glob("*_BDHb.xml"))
    bd.write_bytes(bd.read_bytes().replace(b"<zPlaneList", b"<zPlaneList ", 1))
    r3 = golden.check_case("prim_add", dirpath=cp, golden_dir=g)
    cp2 = tmp / "missing_rdx"
    shutil.copytree(src, cp2)
    for f in cp2.glob("*_FPHb.xml"):
        f.unlink()
    r4 = golden.check_case("prim_add", dirpath=cp2, golden_dir=g)
    ok = (r1["ok"] and r2["ok"] is True
          and r3["ok"] is False and any(d["kind"] == "changed" for d in r3["diffs"])
          and r4["ok"] is False and any(d["kind"] == "missing" for d in r4["diffs"]))
    return report("golden-快照与漂移", ok,
                  "snapshot=%s clean=%s tamper=%s missing=%s" % (
                      r1["ok"], r2["ok"], r3["ok"], r4["ok"]))


@check("golden-仓内快照一致")
def t_golden_repo(tmp):
    files = sorted(Path(golden.GOLDEN_DIR).glob("*.sha256"))
    bad = []
    for p in files:
        r = golden.check_case(p.stem)
        if r["ok"] is not True:
            bad.append("%s: %s" % (p.stem, (r["messages"] or r["diffs"])[:1]))
    return report("golden-仓内快照一致", files and not bad,
                  "%d 个快照%s" % (len(files), ("；红: " + " | ".join(bad[:3])) if bad else ""))


def _run(args):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180, cwd=str(ROOT))
    return r.returncode, ((r.stdout or "") + (r.stderr or ""))


@check("入口-LV不在场时阻断")
def t_blocked(tmp):
    py = sys.executable
    rc1, out1 = _run([py, "-X", "utf8", str(SCRIPTS / "batch_run.py"),
                      "run", "--only", "prim_add"])
    rc2, out2 = _run([py, "-X", "utf8", str(SCRIPTS / "vibe.py"),
                      "run", "--req", "做一个加法器"])
    ok = (rc1 == 78 and "BLOCKED_LV" in out1 and "BATCH_RESULT" not in out1
          and rc2 == 78 and "BLOCKED_LV" in out2 and "VIBE_VERDICT=" not in out2)
    return report("入口-LV不在场时阻断", ok,
                  "batch rc=%d vibe rc=%d" % (rc1, rc2))


def _strip_literals(text):
    """去掉行注释与三引号字符串，只留可执行代码用于假绿特征扫描"""
    import re
    text = re.sub(r'""".*?"""', "", text, flags=re.S)
    text = re.sub(r"'''.*?'''", "", text, flags=re.S)
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


@check("M0假绿代码已清除")
def t_no_fake_green(tmp):
    files = {p: _strip_literals((SCRIPTS / p).read_text(encoding="utf-8", errors="replace"))
             for p in ("batch_run.py", "vibe.py", "diff_regress.py")}
    bad = []
    for name, code in files.items():
        if "_baseline_end" in code:
            bad.append("%s 仍有 _baseline_end" % name)
        if "BASELINE_JSON" in code:
            bad.append("%s 仍有 BASELINE_JSON" % name)
        if "102, 7: 170" in code or "{4: 102" in code:
            bad.append("%s 仍有硬编码期望值" % name)
    # diff_regress：absent 只能是「错误状态」，不能出现在通过条件里
    if 'in ("identical", "absent")' in files["diff_regress.py"]:
        bad.append("diff_regress 仍把 absent 当通过")
    return report("M0假绿代码已清除", not bad, "; ".join(bad)[:300])


@check("diff_regress-CLI能判红")
def t_cli(tmp):
    py = sys.executable
    dr = SCRIPTS / "diff_regress.py"
    rc_ok, _ = _run([py, "-X", "utf8", str(dr), "--judge",
                     str(EXTRACT / "loop_sum_rdx"), "--kind", "loop"])
    d = tmp / "cli_bad"
    shutil.copytree(EXTRACT / "loop_sum_rdx", d)
    _drop_bdhb(d)
    rc_bad, out_bad = _run([py, "-X", "utf8", str(dr), "--judge", str(d), "--kind", "loop"])
    rc_host, out_host = _run([py, "-X", "utf8", str(dr), "--hostcheck"])
    ok = (rc_ok == 0 and rc_bad == 1 and "JUDGE_RESULT=FAIL" in out_bad
          and rc_host == 78 and "BLOCKED_LV" in out_host)
    return report("diff_regress-CLI能判红", ok,
                  "judge ok=%d bad=%d host=%d" % (rc_ok, rc_bad, rc_host))


CHECKS = [t_expectations, t_judge_real, t_judge_negative, t_golden,
          t_golden_repo, t_blocked, t_no_fake_green, t_cli]


def main():
    global VERBOSE
    ap = argparse.ArgumentParser(description="M1 回归信任自测")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    VERBOSE = args.verbose
    # 注意：不用 tempfile.mkdtemp —— 它建的临时目录在本机沙箱下不允许再建子目录（WinError 5）
    tmp = Path(tempfile.gettempdir()) / ("m1_selftest_%d" % os.getpid())
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        for fn in CHECKS:
            try:
                fn(tmp)
            except Exception as ex:  # noqa: BLE001
                report(fn._check_name, False, "异常: %s" % ex)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n_pass = sum(1 for _, ok, _ in RESULTS if ok)
    print("SELFTEST=%d/%d" % (n_pass, len(RESULTS)))
    return 0 if n_pass == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
