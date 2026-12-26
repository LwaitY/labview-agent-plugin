#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T7a 批量验证流水线：生成 -> 闭环回提取 -> UID 图检查 -> 加载运行读数 -> 报告

覆盖全部生成器（prim/flow/loop/subvi/case）的端到端回归：
  每个用例：gen（含 pylabview 重建+规范化）-> rdx（回提取）-> uid（无悬空/无重复）
           -> run（数值向量对照）-> PASS/FAIL

用法:
  python batch_run.py list                # 列出用例
  python batch_run.py run                 # 跑全部
  python batch_run.py run --only subvi    # 只跑名字含 subvi 的
  python batch_run.py run --no-extract    # 跳过回提取/UID 检查（快）
输出:
  verify/batch_<时间戳>.json / .md
"""
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case_gen as cg  # noqa: E402
import call_gen as cg3  # noqa: E402
import array_gen as ag  # noqa: E402
import disable_gen as dg  # noqa: E402
import maxmin_gen as mg  # noqa: E402
import nest_gen as ngt  # noqa: E402
import backport as bp  # noqa: E402
import flow_gen as fg  # noqa: E402
import file_gen as fgen  # noqa: E402
import loop_gen as lg  # noqa: E402
import prim_gen as pg  # noqa: E402
import subvi_gen as sg  # noqa: E402
import while_gen as wg  # noqa: E402
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
from diff_regress import (  # noqa: E402
    EXIT_BLOCKED, GEN_DIR, guard_labview, judge_extract, kind_for_case,
    load_expectation, run_pylabview,
)
from uid_graph import analyze, build as ug_build  # noqa: E402

try:  # console_out: 统一控制台输出（GBK 下不因 ²/¬ 等字符崩；缺失/异常均静默降级）
    try:
        import console_out as _co
    except ImportError:  # 兼容 python -m gen.scripts.batch_run 这类执行方式
        import os as _os

        sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
        import console_out as _co
    _co.configure()
except Exception:  # noqa: BLE001
    pass

VERIFY = GEN_DIR / "verify"
EXTRACT = GEN_DIR / "extract"


def log(msg):
    print("[batch] %s" % msg)


def _case_expectation(case):
    """M1：期望值只来自 gen/verify/expectations/<case>.json

    禁止回落 verify/t6c_baseline.json（那是被调 VI 自己上一次运行的输出，等于自证），
    也禁止硬编码 102/170/119 —— 缺失即抛异常，用例判红。
    """
    return load_expectation(case)


def _scalar_vectors(case):
    """期望值文件里 a/b/expected 三元组 -> 运行向量"""
    return [(v["a"], v["b"], v["expected"]) for v in _case_expectation(case)["vectors"]]


def build_prim_add(cfg):
    name = "batch_prim_add"
    netlist = {"name": name,
               "prims": [{"id": "p0", "key": "1050_103", "position": [400, 430]}],
               "wires": [["IN_A", "p0.in1"], ["IN_B", "p0.in2"], ["p0.out1", "RESULT"]]}
    ok, vi, out_dir = pg.build(name, netlist, normalize=cfg["normalize"])
    return {"vi": vi, "extract": out_dir, "vectors": [(3, 5, 8), (7, 2, 9)]}


def build_prim_branch(cfg):
    name = "batch_prim_branch"
    netlist = {"name": name,
               "prims": [{"id": "a1", "key": "1050_103", "position": [320, 300]},
                         {"id": "a2", "key": "1050_103", "position": [320, 420]}],
               "wires": [["IN_A", "a1.in1"], ["IN_A", "a2.in1"],
                         ["IN_B", "a1.in2"], ["IN_B", "a2.in2"],
                         ["a1.out1", "RESULT"]]}
    ok, vi, out_dir = pg.build(name, netlist, normalize=cfg["normalize"])
    return {"vi": vi, "extract": out_dir, "vectors": [(5, 3, 8), (7, 2, 9)]}


def build_flow_dag(cfg):
    name = "batch_flow_dag"
    flow = json.loads((GEN_DIR / "flows" / "t4_dag_expr1.json").read_text(encoding="utf-8-sig"))
    flow["name"] = name
    rep = fg.run_flow(flow, normalize=cfg["normalize"], do_test=False)
    return {"vi": Path(rep["vi"]) if rep.get("vi") else None,
            "extract": EXTRACT / name, "vectors": [(7, 3, 40)]}


def _flow_expr_case(name, expr, vectors):
    def fn(cfg):
        rep = fg.run_expr(expr, name, normalize=cfg["normalize"])
        return {"vi": Path(rep["vi"]) if rep.get("vi") else None,
                "extract": EXTRACT / name, "vectors": vectors}
    return fn


def build_loop_sum(cfg):
    name = "batch_loop_sum"
    ok, vi, out_dir = lg.build(name, normalize=cfg["normalize"], variant="ni")
    return {"vi": vi, "extract": out_dir,
            "vectors": [(100, 0, 4950), (10, 0, 45), (0, 0, 0)]}


def build_subvi_const(cfg):
    name = "batch_subvi_const"
    vi = sg.build(name, mode="const", consts=(4, 2), normalize=cfg["normalize"])
    return {"vi": vi, "extract": EXTRACT / name,
            "vectors": _scalar_vectors("subvi_const")}


def build_subvi_param(cfg):
    name = "batch_subvi_param"
    vi = sg.build(name, mode="param", normalize=cfg["normalize"])
    return {"vi": vi, "extract": EXTRACT / name,
            "vectors": _scalar_vectors("subvi_param")}


def build_case_bool(cfg):
    name = "batch_case_bool"
    vi = cg.build(name, consts=(1, 2), normalize=cfg["normalize"])
    return {"vi": vi, "extract": EXTRACT / name,
            "vectors": [(5, 3, 2), (3, 5, 1), (2, 2, 1)]}


def build_backport_19(cfg):
    """端到端跨版本：生成 -> 回退 19.0 -> 加载运行"""
    src = fg.run_expr("(A+B)*(A-B)", "batch_bp_src", normalize=cfg["normalize"])
    if not src.get("vi"):
        return {"vi": None, "extract": None, "vectors": []}
    out_vi = GEN_DIR / "out" / "batch_bp_19.vi"
    e = bp.build(Path(src["vi"]), (19, 0), out_vi, vectors=[(7, 3, 40)])
    return {"vi": out_vi if e.get("ok") else None,
            "extract": EXTRACT / "backport_batch_bp_src_19.0", "vectors": [(7, 3, 40)]}


def build_while_count(cfg):
    name = "batch_while_count"
    ok, vi, out_dir = wg.build(name, normalize=cfg["normalize"], variant="sr")
    return {"vi": vi, "extract": out_dir,
            "vectors": [(0, 0, 1), (5, 0, 21), (10, 0, 66)]}


def build_array_sum(cfg):
    name = "batch_array_sum"
    ok, vi, out_dir = ag.build(name, normalize=cfg["normalize"])
    return {"vi": vi, "extract": out_dir,
            "vectors": [("1,2,3", 6), ("-1.5,2.5,4", 5), ("", 0), ("10", 10)]}


def build_flow_multi4(cfg):
    name = "batch_flow_multi4"
    skel = GEN_DIR / "extract" / "skeleton4"
    fp = json.loads((skel / "fp_terms.json").read_text(encoding="utf-8"))
    rep = fg.run_expr("sqrt(A*A+B*B)+C*D", name, normalize=cfg["normalize"],
                      vars=["A", "B", "C", "D"], skeleton=str(skel), fp_terms=fp,
                      vals=[3, 4, 2, 5], expect=15)
    return {"vi": Path(rep["vi"]) if rep.get("vi") else None, "extract": EXTRACT / name,
            "vectors": [([3, 4, 2, 5], 15), ([6, 8, 2, 5], 20)]}


def build_array_product(cfg):
    name = "batch_array_product"
    ok, vi, out_dir = ag.build(name, normalize=cfg["normalize"], key="1904_211")
    return {"vi": vi, "extract": out_dir,
            "vectors": [("1,2,3", 6), ("2,3,4", 24), ("5", 5)]}


def build_disable(cfg):
    name = "batch_disable"
    ok, vi, out_dir = dg.build(name, normalize=cfg["normalize"])
    return {"vi": vi, "extract": out_dir,
            "vectors": [(5, 3, 8), (7, 2, 9), (0, 0, 0)]}


def build_array_maxmin(cfg):
    name = "batch_array_maxmin"
    ok, vi, out_dir = mg.build(name, normalize=cfg["normalize"])
    return {"vi": vi, "extract": out_dir,
            "vectors": [("1,5,3", "5,1,1,0"), ("2,3,4", "4,2,2,0"), ("7", "7,0,7,0")]}


def build_nest_for_case(cfg):
    name = "batch_nest_for_case"
    ok, vi, out_dir = ngt.build(name, normalize=cfg["normalize"])
    return {"vi": vi, "extract": out_dir,
            "vectors": [(0, 0, 0), (1, 0, 1), (2, 0, 2), (5, 0, 8), (10, 0, 18)]}


def build_nest_param(cfg):
    """参数化嵌套：i<3 ? 5 : -1"""
    name = "batch_nest_param"
    ok, vi, out_dir = ngt.build(name, normalize=cfg["normalize"],
                                cond=3, true_val=5, false_val=-1)
    return {"vi": vi, "extract": out_dir,
            "vectors": [(0, 0, 0), (2, 0, 10), (3, 0, 15), (5, 0, 13), (10, 0, 8)]}


def build_subvi_call3(cfg):
    """调用 3 端子子 VI（模板连接器，相对链接）"""
    name = "batch_subvi_call3"
    ok, vi, out_dir = cg3.build(name, normalize=cfg["normalize"])
    return {"vi": vi, "extract": out_dir,
            "vectors": [(3, 5, 8), (7, 2, 9), (0, 0, 0)]}


def build_subvi_vilib(cfg):
    """调用 vi.lib 1 端子数值 VI（<vilib> 链接）"""
    name = "batch_subvi_vilib"
    ok, vi, out_dir = cg3.build(name, normalize=cfg["normalize"], vilib=True)
    exp = _case_expectation("subvi_vilib")
    return {"vi": vi, "extract": out_dir, "vectors": [(0, 0, exp["invariant"])]}


def build_file_write(cfg):
    name = "batch_file_write"
    ok, vi, out_dir = fgen.build("write", name, normalize=cfg["normalize"])
    # 期望值：输入数据规整成 2D 网格（';' 分行，',' 分列），不是 None
    vectors = [(v["data"], v["expected_grid"]) for v in _case_expectation("file_write")["vectors"]]
    return {"vi": vi, "extract": out_dir, "vectors": vectors}


def build_file_read(cfg):
    name = "batch_file_read"
    ok, vi, out_dir = fgen.build("read", name, normalize=cfg["normalize"])
    # 期望值：读回的 2D 网格，不是输入字符串本身
    vectors = [(v["data"], v["expected_grid"]) for v in _case_expectation("file_read")["vectors"]]
    return {"vi": vi, "extract": out_dir, "vectors": vectors}


CASES = [
    {"name": "prim_add", "desc": "单原语加法 3+5", "fn": build_prim_add},
    {"name": "prim_branch", "desc": "分支信号（A 扇出到两个加法）", "fn": build_prim_branch},
    {"name": "flow_dag", "desc": "JSON DAG (A+B)*(A-B)", "fn": build_flow_dag},
    {"name": "flow_poly", "desc": "表达式 (A+B)*(A-B)",
     "fn": _flow_expr_case("batch_flow_poly", "(A+B)*(A-B)", [(7, 3, 40)])},
    {"name": "flow_sqrtmax", "desc": "表达式 sqrt(A)+max(A,B)",
     "fn": _flow_expr_case("batch_flow_sqrtmax", "sqrt(A)+max(A,B)", [(9, 4, 12)])},
    {"name": "flow_prec", "desc": "表达式 A+B*A（优先级）",
     "fn": _flow_expr_case("batch_flow_prec", "A+B*A", [(4, 6, 28)])},
    {"name": "flow_multi4", "desc": "4 输入表达式 sqrt(A²+B²)+C·D", "fn": build_flow_multi4, "runner": "multi"},
    {"name": "flow_const", "desc": "纯常量表达式 3+5",
     "fn": _flow_expr_case("batch_flow_const", "3+5", [(0, 0, 8)])},
    {"name": "loop_sum", "desc": "For 循环 sum(0..N-1)", "fn": build_loop_sum},
    {"name": "while_count", "desc": "While 循环 sum(1..N+1)（移位寄存器）", "fn": build_while_count},
    {"name": "nest_for_case", "desc": "For 内嵌 Case（嵌套模板）", "fn": build_nest_for_case, "runner": "nest"},
    {"name": "nest_param", "desc": "参数化嵌套 i<3?5:-1", "fn": build_nest_param, "runner": "nest"},
    {"name": "subvi_call3", "desc": "调用 3 端子子 VI（模板连接器）", "fn": build_subvi_call3},
    {"name": "subvi_vilib", "desc": "调用 vi.lib 单端子（vilib 链接）", "fn": build_subvi_vilib, "runner": "vilib"},
    {"name": "file_write", "desc": "写文件（2D 数组 -> TAB）", "fn": build_file_write, "runner": "file_write"},
    {"name": "file_read", "desc": "读文件（TAB -> 2D 数组）", "fn": build_file_read, "runner": "file_read"},
    {"name": "array_sum", "desc": "数组求和 SUM（Add Array Elements）", "fn": build_array_sum, "runner": "array"},
    {"name": "array_product", "desc": "数组乘积 PROD（Multiply Array Elements）", "fn": build_array_product, "runner": "array"},
    {"name": "array_maxmin", "desc": "数组最值 / 索引（Array Max & Min）", "fn": build_array_maxmin, "runner": "maxmin"},
    {"name": "disable", "desc": "Diagram Disable 结构（禁用帧不编译）", "fn": build_disable, "runner": "disable"},
    {"name": "subvi_const", "desc": "子 VI 调用（常量版）", "fn": build_subvi_const},
    {"name": "subvi_param", "desc": "子 VI 调用（参数化 IN_A/IN_B）", "fn": build_subvi_param},
    {"name": "case_bool", "desc": "布尔 Case（A>B 选常量）", "fn": build_case_bool},
    {"name": "math_trig", "desc": "三角函数 sin(A)+cos(B)",
     "fn": _flow_expr_case("batch_math_trig", "sin(A)+cos(B)",
                           [(1.5707963267948966, 0, 2.0)])},
    {"name": "math_exp", "desc": "指数/幂 exp(A)+pow(A,B)",
     "fn": _flow_expr_case("batch_math_exp", "exp(A)+pow(A,B)",
                           [(1, 2, 2.718281828459045 + 1.0)])},
    {"name": "math_mix", "desc": "混合 log10(A)*sin(B)",
     "fn": _flow_expr_case("batch_math_mix", "log10(A)*sin(B)",
                           [(100, 1.5707963267948966, 2.0)])},
    {"name": "backport_19", "desc": "跨版本回退至 19.0 并运行", "fn": build_backport_19},
    # --- 单原语覆盖扩容：每个表达式只压一个算术/数学原语（flow_gen OPS 全表） ---
    {"name": "mathop_sub", "desc": "单原语减法 A-B",
     "fn": _flow_expr_case("batch_mathop_sub", "A-B", [(7, 3, 4)])},
    {"name": "mathop_mul", "desc": "单原语乘法 A*B",
     "fn": _flow_expr_case("batch_mathop_mul", "A*B", [(6, 7, 42)])},
    {"name": "mathop_div", "desc": "单原语除法 A/B",
     "fn": _flow_expr_case("batch_mathop_div", "A/B", [(7, 2, 3.5)])},
    {"name": "mathop_mod", "desc": "单原语取模 A%B",
     "fn": _flow_expr_case("batch_mathop_mod", "A%B", [(7, 3, 1)])},
    {"name": "mathop_quo", "desc": "商向下取整 floor(A/B)",
     "fn": _flow_expr_case("batch_mathop_quo", "floor(A/B)", [(7, 2, 3)])},
    {"name": "mathop_max", "desc": "两数最大值 max(A,B)",
     "fn": _flow_expr_case("batch_mathop_max", "max(A,B)", [(3, 9, 9)])},
    {"name": "mathop_min", "desc": "两数最小值 min(A,B)",
     "fn": _flow_expr_case("batch_mathop_min", "min(A,B)", [(3, 9, 3)])},
    {"name": "mathop_abs", "desc": "绝对值 abs(A-B)",
     "fn": _flow_expr_case("batch_mathop_abs", "abs(A-B)", [(3, 7, 4)])},
    {"name": "mathop_neg", "desc": "取负 -A",
     "fn": _flow_expr_case("batch_mathop_neg", "-A", [(3, 0, -3)])},
    {"name": "mathop_recip", "desc": "倒数 1/A",
     "fn": _flow_expr_case("batch_mathop_recip", "1/A", [(4, 0, 0.25)])},
    {"name": "mathop_ln", "desc": "自然对数 ln(A)",
     "fn": _flow_expr_case("batch_mathop_ln", "ln(A)", [(2.718281828459045, 0, 1.0)])},
    {"name": "mathop_exp2", "desc": "2 的幂 exp2(A)",
     "fn": _flow_expr_case("batch_mathop_exp2", "exp2(A)", [(3, 0, 8)])},
    {"name": "mathop_exp10", "desc": "10 的幂 exp10(A)",
     "fn": _flow_expr_case("batch_mathop_exp10", "exp10(A)", [(2, 0, 100)])},
    {"name": "mathop_floor", "desc": "向下取整 floor(A)",
     "fn": _flow_expr_case("batch_mathop_floor", "floor(A)", [(2.7, 0, 2)])},
    {"name": "mathop_pow", "desc": "幂运算 pow(A,B)",
     "fn": _flow_expr_case("batch_mathop_pow", "pow(A,B)", [(2, 3, 8)])},
    {"name": "mathop_tan", "desc": "正切 tan(A)",
     "fn": _flow_expr_case("batch_mathop_tan", "tan(A)",
                           [(0.7853981633974483, 0, 1.0)])},
    {"name": "mathop_asin", "desc": "反正弦 asin(A)",
     "fn": _flow_expr_case("batch_mathop_asin", "asin(A)",
                           [(1, 0, 1.5707963267948966)])},
    {"name": "mathop_acos", "desc": "反余弦 acos(A)",
     "fn": _flow_expr_case("batch_mathop_acos", "acos(A)",
                           [(0, 0, 1.5707963267948966)])},
    {"name": "mathop_atan", "desc": "反正切 atan(A)",
     "fn": _flow_expr_case("batch_mathop_atan", "atan(A)",
                           [(1, 0, 0.7853981633974483)])},
    {"name": "mathop_sqrt", "desc": "平方根 sqrt(A)",
     "fn": _flow_expr_case("batch_mathop_sqrt", "sqrt(A)", [(9, 0, 3)])},
]


def stage_rdx(name, vi):
    """回提取（闭环）+ M1 关键块齐套判定

    旧实现只判 `main.xml` 是否存在 —— main.xml 在、BDHb 丢了也算 PASS。
    现在按用例结构类型断言必需块（BDHb/FPHb/SR 段）与结构标记（forLoop/whileLoop/case/Disable/tunnel），
    缺哪个块、缺哪个结构标记都写进 err。
    """
    rdx = EXTRACT / ("%s_rdx" % name)
    if rdx.exists():
        shutil.rmtree(rdx)
    rdx.mkdir(parents=True)
    rc, out = run_pylabview(["-i", str(vi), "-x", "-m", str(rdx / "main.xml")],
                            VERIFY / ("%s_rdx.log" % name))
    j = judge_extract(rdx, kind_for_case(name))
    err = "; ".join(j["messages"]) if j["messages"] else (out[-400:] if not j["ok"] else "")
    return j["ok"], rdx, err


def stage_uid(rdx):
    """UID 图检查（FPHb+BDHb 合并）"""
    fp = rdx / "main_FPHb.xml"
    bd = rdx / "main_BDHb.xml"
    if not (fp.exists() and bd.exists()):
        return {"ok": False, "err": "FPHb/BDHb 缺失"}
    defs, refs, classes, refcount, dangling, duplicates = analyze(ug_build([fp, bd]))
    return {"ok": len(dangling) == 0 and len(duplicates) == 0,
            "dangling": len(dangling), "duplicates": len(duplicates),
            "objects": sum(len(v) for v in defs.values())}


def stage_run(vi, vectors):
    rows = []
    ok_all = True
    for a, b, exp in vectors:
        r = pg.run_read(vi, a, b)
        got = r["result"]
        ok = bool(r["run_ok"])
        if ok and exp is not None:
            ok = (got is not None and not isinstance(got, str)
                  and abs(float(got) - float(exp)) < 1e-6)
        ok_all = ok_all and ok
        rows.append({"a": a, "b": b, "expect": exp, "got": got,
                     "run_ok": r["run_ok"], "ok": ok})
        if not ok:
            log("  RUN 失败 (%s,%s) -> %s（期望 %s）" % (a, b, got, exp))
    return ok_all, rows


def stage_run_array(vi, vectors):
    """数组用例运行：vectors = [(nums_str, expect)]，控件名 数组/数值"""
    vbs = Path(__file__).resolve().parent / "verify_array.vbs"
    rows = []
    ok_all = True
    for nums, exp in vectors:
        r = subprocess.run(
            [CSCRIPT, "//Nologo", str(vbs),
             str(vi), nums, str(exp), "数组", "数值"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        ok = "VERDICT=PASS" in out
        got = re.search(r"RESULT=([^\r\n]+)", out)
        got_s = got.group(1).strip() if got else None
        ok_all = ok_all and ok
        rows.append({"a": nums, "b": "", "expect": exp, "got": got_s,
                     "run_ok": "RUN_OK" in out, "ok": ok})
        if not ok:
            log("  RUN 失败 SUM([%s]) -> %s（期望 %s）" % (nums, got_s, exp))
    return ok_all, rows


def stage_run_disable(vi, vectors):
    """Diagram Disable 用例运行：控件名 X/Y/结果（verify_disable.vbs）"""
    rows = []
    ok_all = True
    for a, b, exp in vectors:
        r = dg.run_xy(vi, a, b)
        ok = bool(r["run_ok"])
        if ok and exp is not None:
            ok = (isinstance(r["result"], float) and abs(r["result"] - float(exp)) < 1e-6)
        ok_all = ok_all and ok
        rows.append({"a": a, "b": b, "expect": exp, "got": r["result"],
                     "run_ok": r["run_ok"], "ok": ok})
        if not ok:
            log("  RUN 失败 X=%s Y=%s -> %s（期望 %s）" % (a, b, r["result"], exp))
    return ok_all, rows


def stage_run_maxmin(vi, vectors):
    """数组最值用例运行：vectors = [(nums_str, "max,maxIdx,min,minIdx")]"""
    rows = []
    ok_all = True
    for nums, exp in vectors:
        r = mg.run_vec(vi, nums, exp)
        ok_all = ok_all and r["ok"]
        rows.append({"a": nums, "b": "", "expect": exp, "got": r["got"],
                     "run_ok": r["run_ok"], "ok": r["ok"]})
        if not r["ok"]:
            log("  RUN 失败 MAXMIN([%s]) -> %s（期望 %s）" % (nums, r["got"], exp))
    return ok_all, rows


def stage_run_file_write(vi, vectors):
    """vectors = [(data_str, expected_grid)]；expected_grid 是写盘后应读回的 2D 网格

    M1 之前期望值是 None；现在与期望值文件里的网格逐元素比对（数值，容差 1e-9）。
    """
    rows = []
    ok_all = True
    p = GEN_DIR / "tmp" / "file_test" / "batch_write.txt"
    for data, exp_grid in vectors:
        r = fgen.run_write(vi, p, data, 0, 0)
        got = None
        if r["run_ok"] and Path(p).exists():
            got = fgen._read_tsv(p)
        exp = [[float(x) for x in row] for row in exp_grid]
        ok = bool(r["run_ok"]) and bool(r["set_ok"]) and got is not None and got == exp
        ok_all = ok_all and ok
        rows.append({"a": data, "b": "", "expect": exp, "got": got,
                     "run_ok": r["run_ok"], "ok": ok})
        if not ok:
            log("  RUN 失败 写文件 %s -> %s（期望 %s）" % (data, got, exp))
    return ok_all, rows


def stage_run_file_read(vi, vectors):
    """vectors = [(data_str, expected_grid)]；expected_grid 是读回的真实 2D 网格

    M1 之前期望值是输入字符串本身，等于不校验。
    """
    rows = []
    ok_all = True
    p = GEN_DIR / "tmp" / "file_test" / "batch_read.txt"
    for data, exp_grid in vectors:
        r = fgen.run_read(vi, p, data)
        exp = [[float(x) for x in row] for row in exp_grid]
        ok = bool(r["run_ok"]) and r["got"] == exp
        ok_all = ok_all and ok
        rows.append({"a": data, "b": "", "expect": exp, "got": r["got"],
                     "run_ok": r["run_ok"], "ok": ok})
        if not ok:
            log("  RUN 失败 读文件 %s -> %s（期望 %s）" % (data, r["got"], exp))
    return ok_all, rows


def stage_run_vilib(vi, vectors):
    """vi.lib 用例：无输入，断言返回值满足期望文件里的『不变量』（finite_positive）"""
    rows = []
    ok_all = True
    for a, b, inv in vectors:
        r = cg3.run_vec(vi, None, None, None)
        got = r["result"]
        ok = bool(r["run_ok"]) and isinstance(got, float) and math.isfinite(got) and got > 0
        ok_all = ok_all and ok
        rows.append({"a": a, "b": b, "expect": inv, "got": got,
                     "run_ok": r["run_ok"], "ok": ok})
        if not ok:
            log("  RUN 失败 vi.lib 调用 -> %s（要求有限实数且 >0）" % got)
    return ok_all, rows


def stage_run_nest(vi, vectors):
    """嵌套用例运行：vectors = [(N, 0, expect)]，控件 输入N/结果"""
    rows = []
    ok_all = True
    for n, _, exp in vectors:
        r = ngt.run_vec(vi, n, exp)
        ok_all = ok_all and r["ok"]
        rows.append({"a": n, "b": "", "expect": exp, "got": r["result"],
                     "run_ok": r["run_ok"], "ok": r["ok"]})
        if not r["ok"]:
            log("  RUN 失败 N=%s -> %s（期望 %s）" % (n, r["result"], exp))
    return ok_all, rows


def stage_run_multi(vi, vectors):
    """多输入用例运行：vectors = [(vals_list, expect)]，变量 A,B,C,D。"""
    rows = []
    ok_all = True
    for vals, exp in vectors:
        r = fg._run_multi(vi, ["A", "B", "C", "D"], vals)
        got = r["result"]
        ok = bool(r["run_ok"]) and isinstance(got, (int, float)) and abs(float(got) - exp) < 1e-6
        ok_all = ok_all and ok
        rows.append({"a": vals, "b": "", "expect": exp, "got": got,
                     "run_ok": r["run_ok"], "ok": ok})
        if not ok:
            log("  RUN 失败 vals=%s -> %s（期望 %s）" % (vals, got, exp))
    return ok_all, rows


def run_case(case, cfg):
    t0 = time.time()
    entry = {"name": case["name"], "desc": case["desc"], "stages": {}, "vectors": []}
    retries = cfg.get("gen_retries", 1)
    res = None
    last_err = ""
    for attempt in range(retries + 1):
        try:
            res = case["fn"](cfg)
        except Exception:  # noqa: BLE001
            res = None
            last_err = traceback.format_exc()[-500:]
        if res and res.get("vi") and Path(res["vi"]).exists():
            break
        if attempt < retries:
            log("  生成未成功（疑似 COM 瞬时失败），60s 后重试 %d/%d ..." % (attempt + 1, retries))
            time.sleep(60)
    if not (res and res.get("vi") and Path(res["vi"]).exists()):
        entry["stages"]["gen"] = {"ok": False, "err": last_err}
        entry["verdict"] = "FAIL"
        entry["elapsed"] = round(time.time() - t0, 1)
        return entry
    vi, ext, vectors = res["vi"], res.get("extract"), res["vectors"]
    entry["stages"]["gen"] = {"ok": True, "vi": str(vi) if vi else None,
                              "extract": str(ext) if ext else None}
    entry["vi"] = str(vi)
    vi = Path(vi)

    all_ok = True
    if cfg["extract"]:
        uid_info = {}
        try:
            rdx_ok, rdx, err = stage_rdx(case["name"], vi)
            entry["stages"]["rdx"] = {"ok": rdx_ok, "dir": str(rdx), "err": err}
            if rdx_ok:
                uid_info = stage_uid(rdx)
                entry["stages"]["uid"] = uid_info
                all_ok = uid_info["ok"]
            else:
                all_ok = False
        except Exception:  # noqa: BLE001
            entry["stages"]["rdx"] = {"ok": False, "err": traceback.format_exc()[-500:]}
            all_ok = False

    # M1 golden 快照比对：有快照才比（差异即判红）；无快照标 skipped，不算绿也不算红
    if cfg.get("golden") and cfg["extract"]:
        try:
            import golden as _golden
            g = _golden.check_case(case["name"], dirpath=EXTRACT / ("%s_rdx" % case["name"]))
            entry["stages"]["golden"] = {"ok": g["ok"], "skipped": g["skipped"],
                                         "diffs": g["diffs"], "messages": g["messages"]}
            if g["ok"] is False:
                all_ok = False
                log("  GOLDEN 差异: %s" % "; ".join(g["messages"][:3]))
        except Exception:  # noqa: BLE001
            entry["stages"]["golden"] = {"ok": False, "err": traceback.format_exc()[-300:]}
            all_ok = False

    try:
        if case.get("runner") == "array":
            run_ok, rows = stage_run_array(vi, vectors)
        elif case.get("runner") == "maxmin":
            run_ok, rows = stage_run_maxmin(vi, vectors)
        elif case.get("runner") == "multi":
            run_ok, rows = stage_run_multi(vi, vectors)
        elif case.get("runner") == "disable":
            run_ok, rows = stage_run_disable(vi, vectors)
        elif case.get("runner") == "nest":
            run_ok, rows = stage_run_nest(vi, vectors)
        elif case.get("runner") == "vilib":
            run_ok, rows = stage_run_vilib(vi, vectors)
        elif case.get("runner") == "file_write":
            run_ok, rows = stage_run_file_write(vi, vectors)
        elif case.get("runner") == "file_read":
            run_ok, rows = stage_run_file_read(vi, vectors)
        else:
            run_ok, rows = stage_run(vi, vectors)
        entry["stages"]["run"] = {"ok": run_ok, "runs": rows}
        entry["vectors"] = rows
        all_ok = all_ok and run_ok
    except Exception:  # noqa: BLE001
        entry["stages"]["run"] = {"ok": False, "err": traceback.format_exc()[-500:]}
        all_ok = False

    entry["verdict"] = "PASS" if all_ok else "FAIL"
    entry["elapsed"] = round(time.time() - t0, 1)
    return entry


def write_report(entries, cfg, t0):
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    n_pass = sum(1 for e in entries if e["verdict"] == "PASS")
    data = {"time": datetime.now().isoformat(), "cfg": cfg,
            "total": len(entries), "pass": n_pass, "cases": entries}
    jp = VERIFY / ("batch_%s.json" % ts)
    jp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = ["# 批量验证报告 %s" % ts, "",
             "用例 %d 个，PASS %d，FAIL %d，总耗时 %.1fs" % (
                 len(entries), n_pass, len(entries) - n_pass, time.time() - t0),
             "", "| 用例 | 说明 | GEN | RDX | UID | GOLD | RUN | 判定 | 用时 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for e in entries:
        st = e["stages"]
        def mk(k):
            v = st.get(k)
            if not v:
                return "-"
            if v.get("skipped"):
                return "SKIP"
            return "OK" if v.get("ok") else "FAIL"
        run = st.get("run") or {}
        nr = len(run.get("runs", []))
        nrok = sum(1 for r in run.get("runs", []) if r["ok"])
        lines.append("| %s | %s | %s | %s | %s | %s | %s | **%s** | %.1fs |" % (
            e["name"], e["desc"], mk("gen"), mk("rdx"), mk("uid"), mk("golden"),
            ("%d/%d" % (nrok, nr)) if nr else mk("run"),
            e["verdict"], e["elapsed"]))
    mp = VERIFY / ("batch_%s.md" % ts)
    mp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return jp, mp, n_pass


def main():
    ap = argparse.ArgumentParser(description="批量验证流水线")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("list", help="列出用例")
    p = sub.add_parser("run", help="执行")
    p.add_argument("--only", default="")
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument("--no-extract", action="store_true")
    p.add_argument("--no-golden", action="store_true", help="跳过 golden 快照比对（M1）")
    p.add_argument("--gen-retries", type=int, default=1,
                   help="生成失败（疑似 COM 瞬时失败）重试次数，默认 1")
    args = ap.parse_args()
    if args.cmd == "list":
        for c in CASES:
            print("  %-14s %s" % (c["name"], c["desc"]))
        return 0
    if args.cmd != "run":
        ap.print_help()
        return 2

    # M1 防假绿：宿主 LabVIEW 不可用时不跑（否则会 N 次 60s 睡眠后假装出报告）
    ok_lv, host, why_lines = guard_labview()
    if not ok_lv:
        for ln in why_lines:
            log(ln)
        print("BLOCKED_LV=%s" % host.get("detail", "LabVIEW 不在场"))
        return EXIT_BLOCKED

    cfg = {"normalize": not args.no_normalize, "extract": not args.no_extract,
           "golden": not args.no_golden, "gen_retries": max(0, args.gen_retries)}
    sel = [c for c in CASES if args.only in c["name"]]
    if not sel:
        log("没有匹配 --only %r 的用例" % args.only)
        return 2
    t0 = time.time()
    entries = []
    for c in sel:
        log("==== %s（%s）====" % (c["name"], c["desc"]))
        e = run_case(c, cfg)
        st = e["stages"]
        log("  -> %s  GEN=%s RDX=%s UID=%s GOLD=%s RUN=%s（%.1fs）" % (
            e["verdict"],
            (st.get("gen") or {}).get("ok"),
            (st.get("rdx") or {}).get("ok"),
            (st.get("uid") or {}).get("ok"),
            (st.get("golden") or {}).get("ok"),
            (st.get("run") or {}).get("ok"),
            e["elapsed"]))
        entries.append(e)
    jp, mp, n_pass = write_report(entries, cfg, t0)
    log("报告: %s / %s" % (jp, mp))
    print("BATCH_RESULT=%d/%d" % (n_pass, len(entries)))
    return 0 if n_pass == len(entries) else 5


if __name__ == "__main__":
    sys.exit(main())
