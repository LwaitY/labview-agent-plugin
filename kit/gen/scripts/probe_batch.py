#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T1-③ 批量行为探测：为候选原语生成探针 VI -> 运行 -> 语义指纹判定

用法:
  python probe_batch.py                # 全部
  python probe_batch.py --only cmp     # 只跑名字含 cmp 的
  python probe_batch.py --dry          # 只列出计划

产出:
  verify/prim_semantics.json   全部原始结果与判定
  verify/prim_semantics.txt    可读报告
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prim_gen as pg  # noqa: E402

GEN = Path(__file__).resolve().parent.parent
VERIFY = GEN / "verify"
SELECT_KEY = "1516_136"   # Select（待验证）
GT_KEY = "1110_113"       # Greater（待标定）
EQ_KEY = "1102_109"       # Equal（待验证）
NOT_KEY = "1064_29"       # Not（待验证）
TOL = 1e-6

STATE = {"t_is_a": None}   # True: Select 的"真"输入接的是 IN_A


def close(x, y):
    if isinstance(x, str) or x is None or y is None:
        return False
    if math.isnan(x) and math.isnan(y):
        return True
    if math.isnan(x) or math.isnan(y):
        return False
    return abs(x - y) <= TOL * max(1.0, abs(y))


def plan_types(key):
    samples = pg.load_samples()
    return pg.plan_prim({"id": "x", "key": key, "position": [0, 0]},
                        samples, pg.Allocator(100000), lambda t: (0, t))


def sel_inputs():
    pl = plan_types(SELECT_KEY)
    bools = [i for i, t in enumerate(pl["input_types"], 1) if t and "Boolean" in t]
    nums = [i for i, t in enumerate(pl["input_types"], 1) if not (t and "Boolean" in t)]
    if not bools or len(nums) < 2:
        raise SystemExit("Select(%s) 端子类型异常: %s" % (SELECT_KEY, pl["input_types"]))
    return bools[0], nums[0], nums[1]


# ---------- netlist builders ----------

def net_binary(name, key, oidx=1):
    return {"name": name, "prims": [{"id": "p0", "key": key, "position": [400, 430]}],
            "wires": [["IN_A", "p0.in1"], ["IN_B", "p0.in2"],
                      ["p0.out%d" % oidx, "RESULT"]]}


def net_unary(name, key):
    return {"name": name, "prims": [{"id": "p0", "key": key, "position": [400, 430]}],
            "wires": [["IN_A", "p0.in1"], ["p0.out1", "RESULT"]]}


def net_random(name, key):
    return {"name": name, "prims": [{"id": "p0", "key": key, "position": [400, 430]}],
            "wires": [["p0.out1", "RESULT"]]}


def net_cmpselect(name, cmpkey):
    bi, n1, n2 = sel_inputs()
    return {"name": name, "prims": [
        {"id": "c", "key": cmpkey, "position": [340, 380]},
        {"id": "s", "key": SELECT_KEY, "position": [420, 430]}],
        "wires": [["IN_A", "c.in1"], ["IN_B", "c.in2"],
                  ["c.out1", "s.in%d" % bi],
                  ["IN_A", "s.in%d" % n1], ["IN_B", "s.in%d" % n2],
                  ["s.out1", "RESULT"]]}


def net_logic(name, logic_key, variant):
    """variant=1: y=NOT(GT(B,A)); variant=2: y=EQ(A,B)"""
    bi, n1, n2 = sel_inputs()
    prims = [{"id": "g1", "key": GT_KEY, "position": [300, 340]},
             {"id": "L", "key": logic_key, "position": [400, 420]},
             {"id": "s", "key": SELECT_KEY, "position": [480, 460]}]
    wires = [["IN_A", "g1.in1"], ["IN_B", "g1.in2"], ["g1.out1", "L.in1"]]
    if variant == 1:
        prims.append({"id": "x2", "key": GT_KEY, "position": [300, 480]})
        prims.append({"id": "n", "key": NOT_KEY, "position": [360, 520]})
        wires += [["IN_B", "x2.in1"], ["IN_A", "x2.in2"],
                  ["x2.out1", "n.in1"], ["n.out1", "L.in2"]]
    else:
        prims.append({"id": "e", "key": EQ_KEY, "position": [300, 480]})
        wires += [["IN_A", "e.in1"], ["IN_B", "e.in2"], ["e.out1", "L.in2"]]
    wires += [["L.out1", "s.in%d" % bi],
              ["IN_A", "s.in%d" % n1], ["IN_B", "s.in%d" % n2],
              ["s.out1", "RESULT"]]
    return {"name": name, "prims": prims, "wires": wires}


def net_not(name):
    bi, n1, n2 = sel_inputs()
    return {"name": name, "prims": [
        {"id": "g1", "key": GT_KEY, "position": [340, 380]},
        {"id": "n", "key": NOT_KEY, "position": [400, 430]},
        {"id": "s", "key": SELECT_KEY, "position": [460, 470]}],
        "wires": [["IN_A", "g1.in1"], ["IN_B", "g1.in2"],
                  ["g1.out1", "n.in1"], ["n.out1", "s.in%d" % bi],
                  ["IN_A", "s.in%d" % n1], ["IN_B", "s.in%d" % n2],
                  ["s.out1", "RESULT"]]}


# ---------- 推理 ----------

BINARY_FUNCS = {
    "add": lambda a, b: a + b,
    "subtract": lambda a, b: a - b,
    "reverse_subtract": lambda a, b: b - a,
    "multiply": lambda a, b: a * b,
    "divide": lambda a, b: a / b if b else None,
    "quotient_floor": lambda a, b: float(math.floor(a / b)) if b else None,
    "quotient_trunc": lambda a, b: float(math.trunc(a / b)) if b else None,
    "remainder_floor": lambda a, b: a - b * math.floor(a / b) if b else None,
    "remainder_trunc": lambda a, b: math.fmod(a, b) if b else None,
    "max": lambda a, b: max(a, b),
    "min": lambda a, b: min(a, b),
    "hypot": lambda a, b: math.hypot(a, b),
}


def _safe(fn, x):
    try:
        v = fn(x)
    except (ValueError, OverflowError, ZeroDivisionError):
        return float("nan")
    return v


UNARY_FUNCS = {
    "sqrt": lambda x: _safe(math.sqrt, x) if x >= 0 else float("nan"),
    "ln": lambda x: _safe(math.log, x) if x > 0 else float("nan"),
    "log10": lambda x: _safe(math.log10, x) if x > 0 else float("nan"),
    "exp": lambda x: _safe(math.exp, x) if x < 700 else float("inf"),
    "exp-1": lambda x: _safe(math.expm1, x),
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "arcsin": lambda x: _safe(math.asin, x) if -1 <= x <= 1 else float("nan"),
    "arctan": math.atan,
    "abs": abs,
    "negate": lambda x: -x,
    "reciprocal": lambda x: 1.0 / x if x != 0 else float("nan"),
    "square": lambda x: x * x,
    "sign": lambda x: float((x > 0) - (x < 0)),
    "floor": lambda x: float(math.floor(x)),
    "ceil": lambda x: float(math.ceil(x)),
    "round_half_up": lambda x: float(math.floor(x + 0.5)),
    "round_half_away": lambda x: float(math.copysign(math.floor(abs(x) + 0.5), x)),
    "identity": lambda x: x,
}


def infer_unary(results):
    matches = []
    for nm, fn in UNARY_FUNCS.items():
        ok = True
        for r in results:
            if r["result"] is None or isinstance(r["result"], str):
                ok = False
                break
            exp = _safe(fn, r["a"])
            if not close(r["result"], exp):
                ok = False
                break
        if ok:
            matches.append(nm)
    return matches


def infer_binary(results):
    matches = []
    for nm, fn in BINARY_FUNCS.items():
        ok = True
        for r in results:
            if r["result"] is None or isinstance(r["result"], str):
                ok = False
                break
            exp = fn(r["a"], r["b"])
            if exp is None or not close(r["result"], exp):
                ok = False
                break
        if ok:
            matches.append(nm)
    return matches


def sel_from_result(r, t_is_a):
    """由 Select 输出判定选择器真假：True/False/None"""
    res, a, b = r["result"], r["a"], r["b"]
    if res is None or isinstance(res, str):
        return None
    t_val, f_val = (a, b) if t_is_a else (b, a)
    if close(res, t_val) and not close(res, f_val):
        return True
    if close(res, f_val) and not close(res, t_val):
        return False
    return None


def infer_cmp(results, t_is_a):
    sel = []
    for r in results:
        if abs(r["a"] - r["b"]) < 1e-12:
            sel.append(None)
        else:
            sel.append(sel_from_result(r, t_is_a))
    obs = [s for s in sel if s is not None]
    if len(obs) < 2:
        return ["无法判定"], sel
    if obs[0] and not obs[1]:
        return ["greater", "greater_or_equal"], sel
    if not obs[0] and obs[1]:
        return ["less", "less_or_equal"], sel
    if not any(obs):
        return ["equal"], sel
    return ["not_equal"], sel


def infer_logic(results, t_is_a):
    obs = [sel_from_result(r, t_is_a) for r in results]
    if any(o is None for o in obs):
        return ["无法判定"], obs
    return ["观测"], obs


# ---------- 探测清单 ----------

def build_probe_list():
    P = []

    def add(name, kind, net_fn, vectors):
        P.append({"name": name, "kind": kind, "net": net_fn, "vectors": vectors})

    for key, label in [("1050_103", "add"), ("1051_104", "sub"),
                       ("1052_105", "mul"), ("1053_106", "div")]:
        add("p_%s_%s" % (label, key), "binary",
            (lambda k=key: net_binary("p_%s_%s" % (label, k), k)),
            [(6.0, 4.0), (7.0, 3.0), (-2.0, 4.0), (5.0, 5.0)])

    for key in ["1054_37", "1060_40", "1069_39", "1059_38", "1209_47",
                "1223_52", "1075_36"]:
        add("p_un_%s" % key, "unary",
            (lambda k=key: net_unary("p_un_%s" % k, k)),
            [(2.0, 0.0), (4.0, 0.0), (9.0, 0.0), (0.5, 0.0), (-3.0, 0.0)])

    # 比较（GT 先跑，用于标定 Select 的真/假输入）
    add("p_cmp_%s" % GT_KEY, "cmp",
        (lambda: net_cmpselect("p_cmp_%s" % GT_KEY, GT_KEY)),
        [(5.0, 3.0), (3.0, 5.0), (5.0, 5.0)])
    for key in [EQ_KEY, "1111_114", "1105_112", "1104_111", "1103_110"]:
        add("p_cmp_%s" % key, "cmp",
            (lambda k=key: net_cmpselect("p_cmp_%s" % k, k)),
            [(5.0, 3.0), (3.0, 5.0), (5.0, 5.0)])

    add("p_qr_1056_108_o1", "binary", (lambda: net_binary("p_qr_1056_108_o1", "1056_108", 1)),
        [(7.0, 3.0), (10.0, 4.0), (9.0, 2.0)])
    add("p_qr_1056_108_o2", "binary", (lambda: net_binary("p_qr_1056_108_o2", "1056_108", 2)),
        [(7.0, 3.0), (10.0, 4.0), (9.0, 2.0)])
    add("p_mm_1108_117_o1", "binary", (lambda: net_binary("p_mm_1108_117_o1", "1108_117", 1)),
        [(6.0, 4.0), (4.0, 6.0), (-2.0, 4.0)])
    add("p_mm_1108_117_o2", "binary", (lambda: net_binary("p_mm_1108_117_o2", "1108_117", 2)),
        [(6.0, 4.0), (4.0, 6.0), (-2.0, 4.0)])

    add("p_not_%s" % NOT_KEY, "logic",
        (lambda: net_not("p_not_%s" % NOT_KEY)), [(5.0, 3.0), (3.0, 5.0)])
    for key, label in [("1061_94", "and"), ("1062_96", "or"), ("1063_98", "xor")]:
        add("p_%s_%s_v1" % (label, key), "logic",
            (lambda k=key, l2=label: net_logic("p_%s_%s_v1" % (l2, k), k, 1)),
            [(5.0, 3.0), (3.0, 5.0)])
        add("p_%s_%s_v2" % (label, key), "logic",
            (lambda k=key, l2=label: net_logic("p_%s_%s_v2" % (l2, k), k, 2)),
            [(5.0, 3.0), (3.0, 5.0)])

    add("p_rnd_1070_135", "random",
        (lambda: net_random("p_rnd_1070_135", "1070_135")),
        [(0.0, 0.0), (0.0, 0.0), (0.0, 0.0)])
    return P


LOGIC_FP = {
    ("and", 1): (True, False), ("and", 2): (False, False),
    ("or", 1): (True, True), ("or", 2): (True, False),
    ("xor", 1): (False, False), ("xor", 2): (True, False),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    probes = build_probe_list()
    if args.dry:
        for p in probes:
            print("%-24s %-7s vectors=%s" % (p["name"], p["kind"], p["vectors"]))
        return 0

    report = {"probes": [], "semantics": {}, "started": ""}
    fails = 0
    for pr in probes:
        if args.only and args.only not in pr["name"]:
            continue
        print("==== %s (%s) ====" % (pr["name"], pr["kind"]), flush=True)
        net = pr["net"]()
        ok, vi, _ = pg.build(pr["name"], net)
        if not ok:
            print("  生成失败，跳过")
            fails += 1
            report["probes"].append({"name": pr["name"], "kind": pr["kind"],
                                     "verdict": "BUILD_FAIL"})
            continue
        results = []
        for a, b in pr["vectors"]:
            r = pg.run_read(vi, a, b)
            results.append({"a": a, "b": b, "result": r["result"], "run_ok": r["run_ok"]})
            print("  (%s, %s) -> %s" % (a, b, r["result"]), flush=True)
            if not r["run_ok"]:
                fails += 1
        entry = {"name": pr["name"], "kind": pr["kind"], "vi": str(vi),
                 "vectors": pr["vectors"], "results": results}
        verdict = ""
        if pr["kind"] == "binary":
            entry["matches"] = infer_binary(results)
            verdict = ",".join(entry["matches"]) or "(无匹配)"
        elif pr["kind"] == "unary":
            entry["matches"] = infer_unary(results)
            verdict = ",".join(entry["matches"]) or "(无匹配)"
        elif pr["kind"] == "cmp":
            if STATE["t_is_a"] is None and pr["name"].endswith(GT_KEY):
                r0 = results[0]
                if r0["result"] is not None and not isinstance(r0["result"], str):
                    STATE["t_is_a"] = close(r0["result"], r0["a"])
                    print("  [标定] Select 真输入 = %s" % ("IN_A" if STATE["t_is_a"] else "IN_B"))
            entry["matches"], entry["sel"] = infer_cmp(results, STATE["t_is_a"] if STATE["t_is_a"] is not None else True)
            verdict = ",".join(entry["matches"])
        elif pr["kind"] == "logic":
            entry["matches"], entry["sel"] = infer_logic(results, STATE["t_is_a"] if STATE["t_is_a"] is not None else True)
            verdict = "sel=%s" % entry["sel"]
        elif pr["kind"] == "random":
            vals = [r["result"] for r in results]
            good = all(v is not None and not isinstance(v, str) and 0.0 <= v < 1.0 for v in vals)
            entry["random_in_range"] = good
            verdict = "random_ok" if good else "(越界/失败)"
        entry["verdict"] = verdict
        print("  判定: %s" % verdict, flush=True)
        report["probes"].append(entry)

    # 汇总语义
    print("\n===== 语义汇总 =====")
    for e in report["probes"]:
        if e.get("verdict") in ("BUILD_FAIL",):
            continue
        if e["kind"] in ("binary", "unary") and e.get("matches"):
            report["semantics"][e["name"]] = e["matches"]
            print("%-24s %s" % (e["name"], ",".join(e["matches"])))
        elif e["kind"] == "cmp":
            print("%-24s %s (sel=%s)" % (e["name"], e["verdict"], e.get("sel")))
        else:
            print("%-24s %s" % (e["name"], e["verdict"]))

    VERIFY.mkdir(parents=True, exist_ok=True)
    (VERIFY / "prim_semantics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n报告: %s" % (VERIFY / "prim_semantics.json"))
    print("失败计数: %d" % fails)
    return 0


if __name__ == "__main__":
    sys.exit(main())
