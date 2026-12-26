#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T1-③b 决定性验证：以 Boolean→(0,1) 原语（1167_69）直读真假值
- 比较原语：真值表直读（无 Select 歧义）
- 逻辑原语：GT/非GT 构造操作数 -> 逻辑 -> B2I
- Select 表征：EQ 驱动 + 加法/减法两路数值
- 算术顺序惯例复核（Sub/Div/Q&R 自然接线）
- 单输入数学/单输入布尔复测

产出: verify/prim_semantics2.json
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
B2I_KEY = "1167_69"
SELECT_KEY = "1516_136"
GT_KEY = "1110_113"
EQ_KEY = "1102_109"
NOT_KEY = "1064_29"


def sel_bool_num():
    pl = pg.plan_prim({"id": "x", "key": SELECT_KEY, "position": [0, 0]},
                      pg.load_samples(), pg.Allocator(100000), lambda t: (0, t))
    bools = [i for i, t in enumerate(pl["input_types"], 1) if t and "Boolean" in t]
    nums = [i for i, t in enumerate(pl["input_types"], 1) if not (t and "Boolean" in t)]
    return bools[0], nums[0], nums[1]


def net_cmp_b2i(name, key):
    return {"name": name, "prims": [
        {"id": "c", "key": key, "position": [340, 380]},
        {"id": "b", "key": B2I_KEY, "position": [420, 430]}],
        "wires": [["IN_A", "c.in1"], ["IN_B", "c.in2"],
                  ["c.out1", "b.in1"], ["b.out1", "RESULT"]]}


def net_not_b2i(name):
    return {"name": name, "prims": [
        {"id": "g", "key": GT_KEY, "position": [320, 360]},
        {"id": "n", "key": NOT_KEY, "position": [390, 400]},
        {"id": "b", "key": B2I_KEY, "position": [450, 440]}],
        "wires": [["IN_A", "g.in1"], ["IN_B", "g.in2"],
                  ["g.out1", "n.in1"], ["n.out1", "b.in1"], ["b.out1", "RESULT"]]}


def net_logic_b2i(name, logic_key):
    """x=GT(A,B); y=NOT(GT(B,A)); L(x,y) -> B2I"""
    return {"name": name, "prims": [
        {"id": "g1", "key": GT_KEY, "position": [300, 340]},
        {"id": "g2", "key": GT_KEY, "position": [300, 400]},
        {"id": "n", "key": NOT_KEY, "position": [360, 440]},
        {"id": "L", "key": logic_key, "position": [420, 380]},
        {"id": "b", "key": B2I_KEY, "position": [480, 420]}],
        "wires": [["IN_A", "g1.in1"], ["IN_B", "g1.in2"],
                  ["IN_B", "g2.in1"], ["IN_A", "g2.in2"],
                  ["g1.out1", "L.in1"], ["g2.out1", "n.in1"], ["n.out1", "L.in2"],
                  ["L.out1", "b.in1"], ["b.out1", "RESULT"]]}


def net_b2i_unary(name, key):
    return {"name": name, "prims": [
        {"id": "p", "key": key, "position": [380, 400]},
        {"id": "b", "key": B2I_KEY, "position": [450, 440]}],
        "wires": [["IN_A", "p.in1"], ["p.out1", "b.in1"], ["b.out1", "RESULT"]]}


def net_select_char(name):
    """sel = EQ(A,B); 值1 = A+B(add), 值2 = A-B(sub,自然序 in2-in1)"""
    bi, n1, n2 = sel_bool_num()
    return {"name": name, "prims": [
        {"id": "e", "key": EQ_KEY, "position": [300, 340]},
        {"id": "a", "key": "1050_103", "position": [300, 420]},
        {"id": "s1", "key": "1051_104", "position": [300, 500]},
        {"id": "sel", "key": SELECT_KEY, "position": [420, 430]}],
        "wires": [["IN_A", "e.in1"], ["IN_B", "e.in2"],
                  ["IN_A", "a.in1"], ["IN_B", "a.in2"],
                  ["IN_A", "s1.in2"], ["IN_B", "s1.in1"],
                  ["e.out1", "sel.in%d" % bi],
                  ["a.out1", "sel.in%d" % n1],
                  ["s1.out1", "sel.in%d" % n2],
                  ["sel.out1", "RESULT"]]}


def net_sub_nat(name):
    return {"name": name, "prims": [{"id": "p", "key": "1051_104", "position": [400, 430]}],
            "wires": [["IN_A", "p.in2"], ["IN_B", "p.in1"], ["p.out1", "RESULT"]]}


def net_div_nat(name):
    return {"name": name, "prims": [{"id": "p", "key": "1053_106", "position": [400, 430]}],
            "wires": [["IN_A", "p.in2"], ["IN_B", "p.in1"], ["p.out1", "RESULT"]]}


def net_qr_nat(name, oidx):
    return {"name": name, "prims": [{"id": "p", "key": "1056_108", "position": [400, 430]}],
            "wires": [["IN_A", "p.in2"], ["IN_B", "p.in1"],
                      ["p.out%d" % oidx, "RESULT"]]}


BINARY_FUNCS = {
    "add": lambda a, b: a + b,
    "subtract": lambda a, b: a - b,
    "multiply": lambda a, b: a * b,
    "divide": lambda a, b: a / b if b else None,
    "quotient_floor": lambda a, b: float(math.floor(a / b)) if b else None,
    "remainder_floor": lambda a, b: a - b * math.floor(a / b) if b else None,
    "max": lambda a, b: max(a, b),
    "min": lambda a, b: min(a, b),
}

UNARY_FUNCS = {
    "sqrt": lambda x: math.sqrt(x) if x >= 0 else float("nan"),
    "ln": lambda x: math.log(x) if x > 0 else float("nan"),
    "log10": lambda x: math.log10(x) if x > 0 else float("nan"),
    "exp": lambda x: math.exp(x),
    "exp2": lambda x: 2.0 ** x,
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "abs": abs,
    "negate": lambda x: -x,
    "reciprocal": lambda x: 1.0 / x if x != 0 else float("nan"),
    "square": lambda x: x * x,
    "sign": lambda x: float((x > 0) - (x < 0)),
    "floor": lambda x: float(math.floor(x)),
    "ceil": lambda x: float(math.ceil(x)),
    "round_half_up": lambda x: float(math.floor(x + 0.5)),
    "identity": lambda x: x,
}

UNARY_BOOL = {
    "equal_zero": [1, 0, 0],
    "not_equal_zero": [0, 1, 1],
    "greater_zero": [0, 1, 0],
    "less_zero": [0, 0, 1],
    "greater_or_equal_zero": [1, 1, 0],
    "less_or_equal_zero": [1, 0, 1],
    "always_false": [0, 0, 0],
    "always_true": [1, 1, 1],
}


def close(x, y):
    if x is None or y is None or isinstance(x, str) or isinstance(y, str):
        return False
    if math.isnan(x) and math.isnan(y):
        return True
    if math.isnan(x) or math.isnan(y):
        return False
    return abs(x - y) <= 1e-6 * max(1.0, abs(y))


def read_truth(results):
    out = []
    for r in results:
        v = r["result"]
        out.append(None if isinstance(v, str) or v is None else int(round(v)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    args = ap.parse_args()

    probes = []
    for key in [EQ_KEY, GT_KEY, "1111_114", "1103_110", "1104_111", "1105_112"]:
        probes.append({"name": "q_cmp_%s" % key, "kind": "cmp_b2i",
                       "net": (lambda k=key: net_cmp_b2i("q_cmp_%s" % k, k)),
                       "vectors": [(5.0, 3.0), (3.0, 5.0), (5.0, 5.0)]})
    probes.append({"name": "q_not", "kind": "not",
                   "net": lambda: net_not_b2i("q_not"),
                   "vectors": [(5.0, 3.0), (3.0, 5.0)]})
    for key in ["1061_94", "1062_96", "1063_98"]:
        probes.append({"name": "q_logic_%s" % key, "kind": "logic",
                       "net": (lambda k=key: net_logic_b2i("q_logic_%s" % k, k)),
                       "vectors": [(5.0, 3.0), (3.0, 5.0), (5.0, 5.0)]})
    probes.append({"name": "q_select", "kind": "select",
                   "net": lambda: net_select_char("q_select"),
                   "vectors": [(5.0, 5.0), (5.0, 3.0), (3.0, 5.0)]})
    probes.append({"name": "q_sub_nat", "kind": "binary",
                   "net": lambda: net_sub_nat("q_sub_nat"),
                   "vectors": [(6.0, 4.0), (7.0, 3.0)]})
    probes.append({"name": "q_div_nat", "kind": "binary",
                   "net": lambda: net_div_nat("q_div_nat"),
                   "vectors": [(6.0, 4.0), (7.0, 3.0)]})
    for oi in (1, 2):
        probes.append({"name": "q_qr_nat_o%d" % oi, "kind": "binary",
                       "net": (lambda o=oi: net_qr_nat("q_qr_nat_o%d" % o, o)),
                       "vectors": [(7.0, 3.0), (10.0, 4.0), (9.0, 2.0)]})
    for key in ["1054_37", "1060_40", "1209_47", "1223_52", "1069_39", "1059_38", "1075_36"]:
        probes.append({"name": "q_un_%s" % key, "kind": "unary",
                       "net": (lambda k=key: net_unary_simple("q_un_%s" % k, k)),
                       "vectors": [(2.0, 0.0), (4.0, 0.0), (9.0, 0.0), (0.5, 0.0), (-3.0, 0.0)]})
    for key in ["1113_none", "1114_1", "1116_3", "1117_4", "1118_5"]:
        probes.append({"name": "q_ub_%s" % key, "kind": "unary_bool",
                       "net": (lambda k=key: net_b2i_unary("q_ub_%s" % k, k)),
                       "vectors": [(0.0, 0.0), (5.0, 0.0), (-3.0, 0.0)]})

    report = {"probes": []}
    for pr in probes:
        if args.only and args.only not in pr["name"]:
            continue
        print("==== %s (%s) ====" % (pr["name"], pr["kind"]), flush=True)
        net = pr["net"]()
        ok, vi, _ = pg.build(pr["name"], net)
        if not ok:
            print("  生成失败")
            report["probes"].append({"name": pr["name"], "verdict": "BUILD_FAIL"})
            continue
        results = []
        for a, b in pr["vectors"]:
            r = pg.run_read(vi, a, b)
            results.append({"a": a, "b": b, "result": r["result"], "run_ok": r["run_ok"]})
            print("  (%s, %s) -> %s" % (a, b, r["result"]), flush=True)
        entry = {"name": pr["name"], "kind": pr["kind"], "vi": str(vi),
                 "vectors": pr["vectors"], "results": results}
        if pr["kind"] == "cmp_b2i":
            entry["truth"] = read_truth(results)
            t = entry["truth"]
            if t[:2] == [1, 0]:
                entry["matches"] = ["greater_or_equal", "greater"]
            elif t[:2] == [0, 1]:
                entry["matches"] = ["less_or_equal", "less"]
            elif t[:2] == [1, 1]:
                entry["matches"] = ["not_equal"]
            elif t[:2] == [0, 0]:
                entry["matches"] = ["equal"]
            else:
                entry["matches"] = ["?"]
            print("  真值=%s  判定=%s" % (t, entry["matches"]))
        elif pr["kind"] == "not":
            entry["truth"] = read_truth(results)
            print("  truth=%s -> %s" % (entry["truth"], "not" if entry["truth"] == [0, 1] else "?"))
        elif pr["kind"] == "logic":
            entry["truth"] = read_truth(results)
            t = tuple(entry["truth"])
            fp = {("and"): (1, 0, 0), ("or"): (1, 1, 1), ("xor"): (0, 0, 1)}
            entry["matches"] = [k2 for k2, v in fp.items() if v == t]
            print("  真值=%s 判定=%s" % (entry["truth"], entry["matches"]))
        elif pr["kind"] == "select":
            e = {"(5,5)": results[0]["result"], "(5,3)": results[1]["result"],
                 "(3,5)": results[2]["result"]}
            entry["obs"] = e
            r_eq = e["(5,5)"]
            if close(r_eq, 10.0):
                entry["t_input"] = "add(A+B)"; entry["f_input"] = "sub(A-B)"
            elif close(r_eq, 0.0):
                entry["t_input"] = "sub(A-B)"; entry["f_input"] = "add(A+B)"
            print("  观测=%s -> 真选%s 假选%s" % (e, entry.get("t_input"), entry.get("f_input")))
        elif pr["kind"] == "binary":
            matches = []
            for nm, fn in BINARY_FUNCS.items():
                ok2 = True
                for r in results:
                    exp = fn(r["a"], r["b"])
                    if exp is None or not close(r["result"], exp):
                        ok2 = False
                        break
                if ok2:
                    matches.append(nm)
            entry["matches"] = matches
            print("  判定=%s" % (matches or "(无匹配)"))
        elif pr["kind"] == "unary":
            matches = []
            for nm, fn in UNARY_FUNCS.items():
                try:
                    ok2 = all(close(r["result"], fn(r["a"])) for r in results)
                except (ValueError, OverflowError):
                    ok2 = False
                if ok2:
                    matches.append(nm)
            entry["matches"] = matches
            print("  判定=%s" % (matches or "(无匹配)"))
        elif pr["kind"] == "unary_bool":
            entry["truth"] = read_truth(results)
            t = tuple(entry["truth"])
            entry["matches"] = [k2 for k2, v in UNARY_BOOL.items() if tuple(v) == t]
            print("  真值=%s 判定=%s" % (entry["truth"], entry["matches"]))
        report["probes"].append(entry)

    VERIFY.mkdir(parents=True, exist_ok=True)
    (VERIFY / "prim_semantics2.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n报告: %s" % (VERIFY / "prim_semantics2.json"))
    return 0


def net_unary_simple(name, key):
    return {"name": name, "prims": [{"id": "p", "key": key, "position": [400, 430]}],
            "wires": [["IN_A", "p.in1"], ["p.out1", "RESULT"]]}


if __name__ == "__main__":
    sys.exit(main())
