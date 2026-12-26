#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T4 通用网络生成器：JSON DAG / 表达式 -> VI（≥3 节点）-> 运行验证 -> manifest

用法:
  python flow_gen.py build-index                       # 导出端子名索引 scan/terminals_index.json
  python flow_gen.py run --flow flows/expr1.json       # JSON DAG 生成+验证
  python flow_gen.py expr --expr "(A+B)*(A-B)" --name t4_expr1 --a 7 --b 3 --expect 40

flow JSON（nodes + edges 的 DAG，定稿格式）:
{
  "name": "t4_dag_expr1",
  "nodes": [
    {"id": "n1", "op": "add", "args": ["A", "B"]},
    {"id": "n2", "op": "sub", "args": ["A", "B"]},
    {"id": "n3", "op": "mul", "args": ["n1", "n2"]}
  ],
  "output": "n3",
  "test": {"a": 7, "b": 3, "expect": 40}
}
输出:
  out/<name>.vi、extract/<name>/、manifests/<name>.json、verify/<name>_flow_report.json
"""
import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prim_gen as pg  # noqa: E402

GEN = Path(__file__).resolve().parent.parent
SCAN = GEN / "scan"
MANI = GEN / "manifests"
VERIFY = GEN / "verify"
SCRIPTS = Path(__file__).resolve().parent
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())

# 语义化操作表（基于 T1/T3 实测惯例；map = 参数 x,y 对应的端子名）
OPS = {
    "add":   {"key": "1050_103", "arity": 2, "map": ["in1", "in2"], "out": "out1", "syntax": "x + y"},
    "sub":   {"key": "1051_104", "arity": 2, "map": ["in2", "in1"], "out": "out1", "syntax": "x - y"},
    "mul":   {"key": "1052_105", "arity": 2, "map": ["in1", "in2"], "out": "out1", "syntax": "x * y"},
    "div":   {"key": "1053_106", "arity": 2, "map": ["in2", "in1"], "out": "out1", "syntax": "x / y"},
    "quo":   {"key": "1056_108", "arity": 2, "map": ["in2", "in1"], "out": "out1", "syntax": "floor(x / y)"},
    "mod":   {"key": "1056_108", "arity": 2, "map": ["in2", "in1"], "out": "out2", "syntax": "x mod y"},
    "max":   {"key": "1108_117", "arity": 2, "map": ["in1", "in2"], "out": "out2", "syntax": "max(x, y)"},
    "min":   {"key": "1108_117", "arity": 2, "map": ["in1", "in2"], "out": "out1", "syntax": "min(x, y)"},
    "abs":   {"key": "1054_37",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "|x|"},
    "neg":   {"key": "1069_39",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "-x"},
    "recip": {"key": "1059_38",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "1/x"},
    "sqrt":  {"key": "1060_40",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "sqrt(x)"},
    "ln":    {"key": "1209_47",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "ln(x)"},
    "exp2":  {"key": "1223_52",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "2^x"},
    "floor": {"key": "1075_36",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "floor(x)"},
    "sin":   {"key": "1200_72",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "sin(x)"},
    "cos":   {"key": "1201_73",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "cos(x)"},
    "tan":   {"key": "1202_74",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "tan(x)"},
    "sec":   {"key": "1203_76",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "sec(x)"},
    "csc":   {"key": "1204_75",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "csc(x)"},
    "cot":   {"key": "1205_77",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "cot(x)"},
    "asin":  {"key": "1206_78",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "asin(x)"},
    "acos":  {"key": "1207_79",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "acos(x)"},
    "atan":  {"key": "1208_80",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "atan(x)"},
    "log10": {"key": "1210_51",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "log10(x)"},
    "exp":   {"key": "1211_46",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "e^x"},
    "exp10": {"key": "1212_50",  "arity": 1, "map": ["in1"], "out": "out1", "syntax": "10^x"},
    "pow":   {"key": "1213_89",  "arity": 2, "map": ["in1", "in2"], "out": "out1", "syntax": "x^y"},
}
BOOL_OPS = {  # 列入索引（布尔类，需 Select/B2I 组合链才能参与数值网络）
    "eq":  {"key": "1102_109", "syntax": "x == y"},
    "neq": {"key": "1105_112", "syntax": "x != y"},
    "gt":  {"key": "1110_113", "syntax": "y > x（自然序 x > y 需换位）"},
    "lt":  {"key": "1111_114", "syntax": "y < x"},
    "ge":  {"key": "1103_110", "syntax": "y >= x"},
    "le":  {"key": "1104_111", "syntax": "y <= x"},
    "and": {"key": "1061_94",  "syntax": "x ∧ y"},
    "or":  {"key": "1062_96",  "syntax": "x ∨ y"},
    "xor": {"key": "1063_98",  "syntax": "x ⊕ y"},
    "not": {"key": "1064_29",  "syntax": "¬x"},
}
FUNC_TOKENS = {"sqrt": "sqrt", "abs": "abs", "ln": "ln", "exp2": "exp2",
"recip": "recip", "floor": "floor", "neg": "neg",
"max": "max", "min": "min",
"sin": "sin", "cos": "cos", "tan": "tan", "sec": "sec", "csc": "csc", "cot": "cot",
"asin": "asin", "acos": "acos", "atan": "atan",
"log10": "log10", "exp": "exp", "exp10": "exp10", "pow": "pow"}


def log(msg):
    print("[flow_gen] %s" % msg)


# ---------- 端子名索引导出 ----------

def build_index():
    samples = pg.load_samples()
    prims = {}
    for op, meta in OPS.items():
        key = meta["key"]
        pl = pg.plan_prim({"id": "x", "key": key, "position": [0, 0]},
                          samples, pg.Allocator(100000), lambda t: (0, t))
        prims.setdefault(key, {
            "op": op,
            "name": key,
            "inputs": [{"name": "in%d" % (i + 1), "type": t}
                       for i, t in enumerate(pl["input_types"])],
            "outputs": [{"name": "out%d" % (i + 1), "type": t}
                        for i, t in enumerate(pl["output_types"])],
            "semantics": meta["syntax"],
        })
    idx = {
        "version": 2,
        "date": "2026-09-27",
        "desc": "端子名索引（对象→端子名/类型；uid 为每次生成动态分配，见 manifests/）",
        "fp": {
            "IN_A": {"uid": 62, "label": "输入A", "type": "NumFloat64"},
            "IN_B": {"uid": 89, "label": "输入B", "type": "NumFloat64"},
            "RESULT": {"uid": 203, "label": "结果", "type": "NumFloat64"},
        },
        "ops": {op: {k: v for k, v in meta.items()} for op, meta in OPS.items()},
        "ops_boolean": BOOL_OPS,
        "prims": prims,
    }
    out = SCAN / "terminals_index.json"
    out.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    log("端子索引: %s（ops %d 个，prims %d 个）" % (out, len(OPS), len(prims)))
    return idx


# ---------- DAG 构建 ----------

class NetBuilder:
    def __init__(self, name, vars=None):
        self.name = name
        self.vars = list(vars) if vars else ["A", "B"]
        self.varset = set(self.vars)
        self.prims = []
        self.wires = []
        self.node_out = {}      # node id -> 输出端点名
        self.depth = {v: 0 for v in self.vars}
        self.counter = 0

    def add_const(self, value):
        self.counter += 1
        nid = "n%d" % self.counter
        self.prims.append({"id": nid, "const": float(value), "position": [0, 0]})
        self.node_out[nid] = "%s.out1" % nid
        self.depth[nid] = 0
        return nid

    def add_node(self, op, args):
        if op not in OPS:
            raise ValueError("不支持的运算: %s" % op)
        meta = OPS[op]
        if len(args) != meta["arity"]:
            raise ValueError("%s 需要 %d 个参数，得到 %d" % (op, meta["arity"], len(args)))
        self.counter += 1
        nid = "n%d" % self.counter
        sources = []
        for a in args:
            if a in self.varset:
                sources.append(a)
            elif a in self.node_out:
                sources.append(self.node_out[a])
            elif re.match(r"^n\d+\.out\d+$", a) and a.split(".")[0] in self.node_out:
                sources.append(a)
            else:
                raise ValueError("参数 %s 未定义（仅支持变量 %s / 在先节点）" % (a, self.vars))
        self.prims.append({"id": nid, "key": meta["key"], "position": [0, 0]})
        for slot, src in zip(meta["map"], sources):
            self.wires.append([self._fp(src), "%s.%s" % (nid, slot)])
        self.node_out[nid] = "%s.%s" % (nid, meta["out"])
        self.depth[nid] = max(self.depth.get(s.split(".")[0], 0) for s in sources) + 1
        return nid

    def _fp(self, tok):
        return ("IN_%s" % tok) if tok in self.varset else tok

    def layout(self):
        by_depth = {}
        for p in self.prims:
            d = self.depth[p["id"]]
            by_depth.setdefault(d, []).append(p)
        for d, plist in by_depth.items():
            for i, p in enumerate(plist):
                p["position"] = [360 + 95 * d, 270 + 72 * i]

    def finish(self, output):
        if output not in self.node_out:
            raise ValueError("输出节点 %s 未定义" % output)
        self.layout()
        wires = list(self.wires)
        wires.append([self.node_out[output], "RESULT"])
        return {"name": self.name, "prims": self.prims, "wires": wires}


# ---------- 表达式解析 ----------

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+\.?\d*|[()+\-*/,%]")


class ExprParser:
    def __init__(self, text, builder):
        self.tokens = TOKEN_RE.findall(text)
        self.i = 0
        self.b = builder

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def next(self):
        t = self.peek()
        self.i += 1
        return t

    def expect(self, tok):
        t = self.next()
        if t != tok:
            raise ValueError("表达式错误：期望 %s，得到 %s" % (tok, t))

    def parse(self):
        ep = self.expr()
        if self.i != len(self.tokens):
            raise ValueError("表达式尾部多余: %s" % self.tokens[self.i:])
        return ep

    def expr(self):
        ep = self.term()
        while self.peek() in ("+", "-"):
            op = self.next()
            rhs = self.term()
            nid = self.b.add_node("add" if op == "+" else "sub", [ep, rhs])
            ep = nid
        return ep

    def term(self):
        ep = self.factor()
        while self.peek() in ("*", "/", "%"):
            op = self.next()
            rhs = self.factor()
            nid = self.b.add_node({"*": "mul", "/": "div", "%": "mod"}[op], [ep, rhs])
            ep = nid
        return ep

    def factor(self):
        tok = self.peek()
        if tok in ("+", "-"):
            self.next()
            inner = self.factor()
            if tok == "-":
                return self.b.add_node("neg", [inner])
            return inner
        return self.primary()

    def primary(self):
        tok = self.next()
        if tok is None:
            raise ValueError("表达式意外结束")
        if tok == "(":
            ep = self.expr()
            self.expect(")")
            return ep
        if tok in self.b.varset:
            return tok
        if re.match(r"^\d", tok):
            return self.b.add_const(float(tok))
        if tok in FUNC_TOKENS:
            self.expect("(")
            args = [self.expr()]
            while self.peek() == ",":
                self.next()
                args.append(self.expr())
            self.expect(")")
            return self.b.add_node(FUNC_TOKENS[tok], args)
        raise ValueError("无法识别的记号: %s" % tok)


# ---------- 运行 ----------

def run_flow(flow, normalize=True, do_test=True):
    name = flow.get("name")
    if not name:
        raise ValueError("flow 缺少 name")
    if "nodes" not in flow:
        raise ValueError("flow 需要 nodes 数组")
    b = NetBuilder(name)
    id_map = {}
    for node in flow["nodes"]:
        args = []
        for a in node["args"]:
            if a in ("A", "B"):
                args.append(a)
            elif a in id_map:
                args.append(id_map[a])
            else:
                raise ValueError("节点 %s 的参数 %s 未定义（须为 A/B 或先声明的节点 id）"
                                 % (node.get("id"), a))
        real = b.add_node(node["op"], args)
        id_map[node["id"]] = real
    if flow["output"] not in id_map:
        raise ValueError("输出节点 %s 未定义" % flow["output"])
    netlist = b.finish(id_map[flow["output"]])
    return _build_and_test(name, netlist, flow.get("test"), normalize, do_test)


def run_expr(expr, name, a=None, b=None, expect=None, normalize=True,
             vars=None, skeleton=None, fp_terms=None, vals=None):
    builder = NetBuilder(name, vars=vars)
    ep = ExprParser(expr, builder).parse()
    netlist = builder.finish(ep)
    test = None
    if vals is not None:
        test = {"vals": list(vals), "expect": expect}
    elif a is not None and b is not None:
        test = {"a": a, "b": b, "expect": expect}
    return _build_and_test(name, netlist, test, normalize, expect is not None,
                           skeleton=skeleton, fp_terms=fp_terms, vars=vars)


def _run_multi(vi, vars, vals):
    """多输入运行：设置 输入<var> = val，运行，读 结果。"""
    cmd = [CSCRIPT, "//Nologo",
           str(SCRIPTS / "verify_multi.vbs"), str(vi), "结果"]
    for v, val in zip(vars, vals):
        cmd += ["输入%s" % v, repr(float(val))]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    res = None
    m = re.search(r"RESULT=([^\r\n]+)", out)
    if m:
        s = m.group(1).strip()
        try:
            res = float(s)
        except ValueError:
            res = s
    return {"run_ok": "RUN_OK" in out, "result": res, "raw": out}


def _build_and_test(name, netlist, test, normalize, do_test, skeleton=None, fp_terms=None, vars=None):
    MANI.mkdir(parents=True, exist_ok=True)
    VERIFY.mkdir(parents=True, exist_ok=True)
    mani_path = MANI / ("%s.json" % name)
    n_obj = len(netlist["prims"])
    log("生成 %s（%d 对象，%d 连线）..." % (name, n_obj, len(netlist["wires"])))
    ok, vi, out_dir = pg.build(name, netlist, normalize=normalize, manifest_path=mani_path,
                               skeleton=skeleton, fp_terms=fp_terms)
    report = {"name": name, "netlist": netlist, "ok": bool(ok), "vi": str(vi) if vi else None,
              "manifest": str(mani_path)}
    if ok and do_test and test:
        if "vals" in test:
            res = _run_multi(vi, vars or ["A", "B"], test["vals"])
        else:
            res = pg.run_read(vi, test.get("a", 0), test.get("b", 0))
        got = res["result"]
        exp = test.get("expect")
        passed = (got is not None and not isinstance(got, str) and exp is not None
                  and abs(float(got) - float(exp)) < 1e-6)
        report["test"] = {"vals": test.get("vals"), "a": test.get("a"), "b": test.get("b"),
                          "expect": exp, "got": got, "run_ok": res["run_ok"], "pass": passed}
        label = ("vals=%s" % test.get("vals")) if "vals" in test else (
            "a=%s b=%s" % (test.get("a"), test.get("b")))
        print("TEST: %s -> %s（期望 %s）run_ok=%s -> %s" % (
            label, got, exp, res["run_ok"], "PASS" if passed else "FAIL"))
        if not passed:
            print(res["raw"][-800:])
    elif ok:
        print("VI=%s" % vi)
    (VERIFY / ("%s_flow_report.json" % name)).write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("build-index", help="导出端子名索引")

    p1 = sub.add_parser("run", help="从 flow JSON 生成")
    p1.add_argument("--flow", required=True)
    p1.add_argument("--no-normalize", action="store_true")

    p2 = sub.add_parser("expr", help="从表达式生成")
    p2.add_argument("--expr", required=True)
    p2.add_argument("--name", required=True)
    p2.add_argument("--a", type=float, default=None)
    p2.add_argument("--b", type=float, default=None)
    p2.add_argument("--vars", default="", help="变量列表，如 A,B,C,D（默认 A,B）")
    p2.add_argument("--vals", default="", help="对应变量的测试值，如 3,4,2,5")
    p2.add_argument("--skeleton", default="", help="自定义骨架提取目录（含 skl.xml）")
    p2.add_argument("--fp", default="", help="fp_terms.json（控件名->uid）")
    p2.add_argument("--expect", type=float, default=None)
    p2.add_argument("--no-normalize", action="store_true")

    args = ap.parse_args()
    if args.cmd == "build-index":
        build_index()
        return 0
    if args.cmd == "run":
        flow = json.loads(Path(args.flow).read_text(encoding="utf-8-sig"))
        rep = run_flow(flow, normalize=not args.no_normalize)
        return 0 if rep.get("ok") and (("test" not in rep) or rep["test"]["pass"]) else 5
    if args.cmd == "expr":
        vars_ = [v.strip() for v in args.vars.split(",")] if args.vars else None
        vals = [float(v) for v in args.vals.split(",")] if args.vals else None
        fp_terms = None
        if args.fp:
            fp_terms = json.loads(Path(args.fp).read_text(encoding="utf-8-sig"))
        skel = Path(args.skeleton) if args.skeleton else None
        rep = run_expr(args.expr, args.name, args.a, args.b, args.expect,
                       normalize=not args.no_normalize, vars=vars_, skeleton=skel,
                       fp_terms=fp_terms, vals=vals)
        return 0 if rep.get("ok") and (("test" not in rep) or rep["test"]["pass"]) else 5
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
