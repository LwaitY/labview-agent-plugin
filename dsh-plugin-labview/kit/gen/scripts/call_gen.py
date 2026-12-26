#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T25 子 VI 调用生成器（call_gen）：按 callee 真实端子表生成调用 VI

依赖：
  - 调用规划层 call_plan.py（M3-a3）：读 callee 连接器端子表 + 类型闭包，
    给出 term_map / donor / blocker（离线，可用 `plan` 子命令单独跑）
  - 子 VI 连接器模板（用户建）：gen/templates/sub_add_template.vi（3 端子：结果/输入B/输入A）
  - iUse donor：由 call_plan v2 按**类型签名**从 `gen/scan/refs/donor_index.json`
    选出（v1 的「端子数→写死 iuse1/iuse3」已废弃，见 D-014）
流程（build）：
  0) guard_labview：LabVIEW 不在场 → BLOCKED_LV rc=78（绝不静默假绿）
  1) plan：callee 端子表 → term_map / donor / blocker；未就绪 → BLOCKED_PLAN rc=3
  2) 复制 callee 到 gen/out/<name>_callee.vi（与顶层同目录，相对链接）
  3) 提取 callee 连接器，type_import 导入端子类型
  4) 克隆 donor iUse 节点，VIVI/IUVI 改写为相对链接 / <vilib>
  5) 接线（FP 控件 → 端子；端子 → 指示器）；重建+规范化
  6) 运行验证

用法:
  python call_gen.py plan --callee <vi> [--vilib] [--json]
  python call_gen.py build --name call_add [--callee <vi>]
  python call_gen.py run --vi gen/out/call_add.vi --a 3 --b 5 --expect 8
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import call_plan as cp  # noqa: E402
import subvi_gen as sg  # noqa: E402
from diff_regress import EXIT_BLOCKED, GEN_DIR, guard_labview, run_pylabview  # noqa: E402
from prim_gen import log  # noqa: E402

from lvibe_config import labview_dir  # noqa: E402

DEFAULT_CALLEE = GEN_DIR / "templates" / "sub_add_template.vi"
VILIB_CALLEE = (labview_dir() / "vi.lib" / "Utility"
                / "High Resolution Relative Seconds.vi")
VERIFY_VBS = Path(__file__).resolve().parent / "verify_multi.vbs"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())


def _callee_path(callee, vilib):
    """callee 路径：显式 > vi.lib 默认 > 3 端子模板默认。"""
    if callee:
        return Path(callee).resolve()
    return (VILIB_CALLEE if vilib else DEFAULT_CALLEE).resolve()


def _donor_for(plan):
    """plan.donor（call_plan v2 签名匹配结果）→ (提取目录, donor uid, 标签)。"""
    donor = plan.get("donor") or {}
    if not donor.get("extract_dir"):
        return None, None, None
    return (GEN_DIR.parent / donor["extract_dir"], donor.get("uid"),
            donor.get("callee_name"))


def _extract_callee(vi_path, callee_x, name):
    """把 callee 提取到 callee_x（内含 main.xml）。返回是否成功。"""
    if callee_x.exists():
        shutil.rmtree(callee_x)
    callee_x.mkdir(parents=True)
    rc, _ = run_pylabview(["-i", str(vi_path), "-x", "-m", str(callee_x / "main.xml"), "-v"],
                          GEN_DIR / "verify" / ("%s_callee_extract.log" % name))
    if not (callee_x / "main.xml").exists():
        log("失败：callee 提取失败 rc=%d" % rc)
        return False
    return True


def _stage_donor(donor_dir, name):
    """把 donor 提取目录规范成 sg.build 认的 main.xml / main_BDHb.xml。

    donor 索引里的目录有两种命名：`gen/scan/refs/*`（main.*）与
    `gen/extract/*`（skl.*，骨架提取）。后者需改名前缀到 staging 目录，
    返回 None 表示 donor 不完整。
    """
    donor_dir = Path(donor_dir)
    if (donor_dir / "main.xml").is_file() and (donor_dir / "main_BDHb.xml").is_file():
        return donor_dir
    if not (donor_dir / "skl.xml").is_file():
        return None
    stage = GEN_DIR / "tmp" / (name + "_donor")
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    for src in donor_dir.iterdir():
        if not src.is_file():
            continue
        dst = stage / (("main" + src.name[len("skl"):])
                       if src.name.startswith("skl") else src.name)
        shutil.copy2(src, dst)
    if not (stage / "main.xml").is_file() or not (stage / "main_BDHb.xml").is_file():
        return None
    return stage


def build(name="call_add", callee=None, normalize=True, vilib=False, plan=None):
    """按 callee 真实端子表生成调用 VI（M3-a3）。

    plan: call_plan.plan_for_vi() 的结果；None 时在本函数内现算（离线）。
          端子布局/类型当前生成器不支持时返回 (False, None, None) 并打 BLOCKED_PLAN。
    """
    callee = _callee_path(callee, vilib)
    if not callee.exists():
        log("失败：callee 不存在: %s" % callee)
        return False, None, None
    if plan is None:
        try:
            plan = cp.plan_for_vi(callee, vilib=vilib)
        except cp.CallPlanError as exc:
            log("失败：调用计划不可用：%s" % exc)
            return False, None, None
    if not plan["call_gen_ready"]:
        log("失败：BLOCKED_PLAN 调用计划未就绪：%s"
            % ",".join(plan["blocker_codes"]))
        return False, None, None

    donor_dir, donor_uid, donor_name = _donor_for(plan)
    if donor_dir is None or not donor_dir.is_dir():
        log("失败：调用计划选出的 donor 目录不存在: %s" % donor_dir)
        return False, None, None
    donor_dir = _stage_donor(donor_dir, name)
    if donor_dir is None:
        log("失败：donor 提取目录缺 main.xml / main_BDHb.xml，无法 staging")
        return False, None, None
    term_map = dict(plan["caller"]["term_map"])
    mode = plan["caller"]["mode"]
    callee_x = GEN_DIR / "extract" / (name + "_callee")

    if vilib:
        if not _extract_callee(callee, callee_x, name):
            return False, None, None
        vi = sg.build(name, mode=mode, donor_uid=donor_uid,
                      donor_dir=donor_dir, callee_dir=callee_x,
                      callee_name=donor_name, link_name=callee.name,
                      link_mode="vilib",
                      vilib_path=list(plan["link"]["vilib_path"]),
                      term_map=term_map, normalize=normalize)
    else:
        link_name = plan["link"]["name"]
        callee_out = GEN_DIR / "out" / link_name
        callee_out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(callee, callee_out)
        if not _extract_callee(callee_out, callee_x, name):
            return False, None, None
        vi = sg.build(name, mode=mode, donor_uid=donor_uid,
                      donor_dir=donor_dir, callee_dir=callee_x,
                      callee_name=donor_name, link_name=link_name,
                      term_map=term_map, normalize=normalize)
    if not vi:
        return False, None, GEN_DIR / "extract" / name
    return True, vi, GEN_DIR / "extract" / name


def run_vec(vi, a=None, b=None, expect=None):
    vi = Path(vi).resolve()
    args = [CSCRIPT, "//Nologo", str(VERIFY_VBS), str(vi), "结果"]
    if a is not None and b is not None:
        args += ["输入A", str(a), "输入B", str(b)]
    r = subprocess.run(args,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    run_ok = "RUN_OK" in out
    got = None
    for line in out.splitlines():
        if line.startswith("RESULT="):
            try:
                got = float(line.split("=", 1)[1])
            except ValueError:
                got = line.split("=", 1)[1]
    ok = run_ok and (expect is None or (isinstance(got, float)
                                       and abs(got - float(expect)) < 1e-6))
    return {"run_ok": run_ok, "result": got, "ok": ok, "out": out.strip()}


def _plan_argv(args):
    """把 call_gen plan 的参数翻译成 call_plan CLI 参数。"""
    callee = args.callee or (
        str(VILIB_CALLEE) if args.vilib else str(DEFAULT_CALLEE))
    argv = ["plan", "--callee", callee]
    if args.vilib:
        argv.append("--vilib")
    if args.json:
        argv.append("--json")
    if args.out:
        argv += ["--out", args.out]
    if args.strict:
        argv.append("--strict")
    if args.name:
        argv += ["--name", args.name]
    if getattr(args, "donor_index", ""):
        argv += ["--donor-index", args.donor_index]
    if getattr(args, "no_donor_index", False):
        argv.append("--no-donor-index")
    return argv


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--name", default="call_add")
    p.add_argument("--callee", default="")
    p.add_argument("--vilib", action="store_true", help="调用 vi.lib VI（<vilib> 链接）")
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--donor-index", default="",
                   help="donor 索引 JSON（默认 gen/scan/refs/donor_index.json）")
    p.add_argument("--no-donor-index", action="store_true",
                   help="不自动回退加载索引")
    pl = sub.add_parser("plan", help="只做离线调用规划（不生成 VI）")
    pl.add_argument("--callee", default="")
    pl.add_argument("--vilib", action="store_true")
    pl.add_argument("--name", default=None)
    pl.add_argument("--json", action="store_true")
    pl.add_argument("--out", default=None)
    pl.add_argument("--strict", action="store_true",
                    help="计划未就绪时返回 3（BLOCKED）")
    pl.add_argument("--donor-index", default="",
                    help="donor 索引 JSON（默认 gen/scan/refs/donor_index.json）")
    pl.add_argument("--no-donor-index", action="store_true",
                    help="不回退现扫，只用显式 --donor-index")
    q = sub.add_parser("run")
    q.add_argument("--vi", required=True)
    q.add_argument("--a", type=float, default=None)
    q.add_argument("--b", type=float, default=None)
    q.add_argument("--expect", type=float, default=None)
    args = ap.parse_args()

    if args.cmd == "plan":
        return cp.main(_plan_argv(args))
    if args.cmd == "build":
        ok_lv, host, why_lines = guard_labview()
        if not ok_lv:
            for line in why_lines:
                print(line)
            print("BLOCKED_LV=%s" % host)
            return EXIT_BLOCKED
        callee = _callee_path(args.callee or None, args.vilib)
        try:
            plan = cp.plan_for_vi(
                callee, vilib=args.vilib,
                donor_index_path=None if args.no_donor_index
                else (args.donor_index or None),
                use_donor_index=not args.no_donor_index)
        except cp.CallPlanError as exc:
            print("CALL_GEN=BLOCKED_PLAN %s" % exc)
            return cp.EXIT_BLOCKED
        if not plan["call_gen_ready"]:
            print("CALL_GEN=BLOCKED_PLAN codes=%s"
                  % ",".join(plan["blocker_codes"]))
            for b in plan["blockers"]:
                print("  [x] %s: %s" % (b["code"], b["detail"]))
            return cp.EXIT_BLOCKED
        ok, vi, _ = build(args.name, args.callee or None,
                          normalize=not args.no_normalize, vilib=args.vilib,
                          plan=plan)
        print("VI=%s" % vi if ok else "FAIL")
        return 0 if ok else 2
    if args.cmd == "run":
        r = run_vec(args.vi, args.a, args.b, args.expect)
        print("A=%s B=%s -> %s（期望 %s）run_ok=%s -> %s"
              % (args.a, args.b, r["result"], args.expect, r["run_ok"],
                 "PASS" if r["ok"] else "FAIL"))
        return 0 if r["ok"] else 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
