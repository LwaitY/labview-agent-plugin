#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P4 中文需求流水线：一句话 -> 路由到生成器/表达式 -> 生成 -> 验证

把现有各生成器（expr/op/loop/while/array/case/subvi）串成一条命令：
  python vibe.py run --req "算一下 (7+3)*(7-3)"
  python vibe.py run --req "做一个加法器" --a 3 --b 5 --expect 8
  python vibe.py run --req "数组求和" --nums "1,2,3"
  python vibe.py run --req "For 循环累加" --a 10
  python vibe.py run --req "当 N 计数循环" --a 10
  python vibe.py run --req "如果 A>B 否则选择" --consts 1,2 --a 5 --b 3
  python vibe.py run --req "调用子VI 计算距离" --mode const --consts 4,2
  python vibe.py list                 # 列出路由
  python vibe.py smoke                # 内置多路由冒烟（产出证据）

输出（stdout）:
  VIBE_VERDICT=PASS|FAIL ROUTE=<路由> VI=<路径>
详情写 verify/vibe_<name>.json；smoke 写 verify/vibe_smoke_<时间戳>.json/.md

宿主：LabVIEW 2025（COM）。本脚本只读宿主版本、只写 gen/ 目录。
"""
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import array_gen as ag  # noqa: E402
import case_gen as cg  # noqa: E402
import disable_gen as dg  # noqa: E402
import maxmin_gen as mg  # noqa: E402
import flow_gen as fg  # noqa: E402
import loop_gen as lg  # noqa: E402
import prim_gen as pg  # noqa: E402
import subvi_gen as sg  # noqa: E402
import while_gen as wg  # noqa: E402
from diff_regress import (  # noqa: E402
    EXIT_BLOCKED, GEN_DIR, guard_labview, load_expectation, probe_host,
)

try:  # console_out: 统一控制台输出（GBK 下不因 ²/¬ 等字符崩；缺失/异常均静默降级）
    try:
        import console_out as _co
    except ImportError:  # 兼容 python -m gen.scripts.vibe 这类执行方式
        import os as _os

        sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
        import console_out as _co
    _co.configure()
except Exception:  # noqa: BLE001
    pass

SCRIPTS = Path(__file__).resolve().parent
VERIFY = GEN_DIR / "verify"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
VERIFY_ARRAY_VBS = SCRIPTS / "verify_array.vbs"
# M1：期望值统一放 gen/verify/expectations/，不再从 verify/t6c_baseline.json 自证
EXPECTATIONS = VERIFY / "expectations"


def log(msg):
    print("[vibe] %s" % msg)


# ---------------------------------------------------------------------------
# 数学 / 表达式工具
# ---------------------------------------------------------------------------
_MATH = {
    "sqrt": math.sqrt, "abs": abs, "ln": math.log, "exp2": lambda x: 2.0 ** x,
    "recip": lambda x: 1.0 / x, "floor": math.floor, "neg": lambda x: -x,
    "max": max, "min": min, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "sec": lambda x: 1.0 / math.cos(x), "csc": lambda x: 1.0 / math.sin(x),
    "cot": lambda x: 1.0 / math.tan(x),
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "log10": math.log10, "exp": math.exp, "exp10": lambda x: 10.0 ** x, "pow": pow,
}

_EXPR_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
                  "0123456789_.+-*/^() ,")


def extract_expr(req):
    """从中文句子里抽出内嵌的 ASCII 数学表达式（取含运算符/函数调用的最长片段）。"""
    runs, cur = [], ""
    for ch in req:
        if ch in _EXPR_CHARS:
            cur += ch
        else:
            if cur:
                runs.append(cur)
            cur = ""
    if cur:
        runs.append(cur)
    best = ""
    for r in runs:
        s = r.strip()
        if len(s) < 3:
            continue
        has_op = re.search(r"[+\-*/^]", s) is not None
        has_call = re.search(r"[A-Za-z_]\w*\s*\(", s) is not None
        has_alnum = re.search(r"[A-Za-z0-9]", s) is not None
        if has_alnum and (has_op or has_call) and len(s) > len(best):
            best = s
    return best


def strip_expr(req, expr):
    return req.replace(expr, " ")


def numbers(text):
    out = []
    for m in re.findall(r"-?\d+\.?\d*", text):
        try:
            out.append(float(m))
        except ValueError:
            pass
    return out


def compute_expr(expr, a, b):
    env = dict(_MATH)
    env["A"], env["B"] = float(a), float(b)
    try:
        return float(eval(expr, {"__builtins__": {}}, env))  # noqa: S307 - 白名单
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------
OP_TABLE = {
    "add": ("1050_103", [["IN_A", "p0.in1"], ["IN_B", "p0.in2"], ["p0.out1", "RESULT"]],
            lambda a, b: a + b, "A + B"),
    "sub": ("1051_104", [["IN_A", "p0.in2"], ["IN_B", "p0.in1"], ["p0.out1", "RESULT"]],
            lambda a, b: a - b, "A - B"),
    "mul": ("1052_105", [["IN_A", "p0.in1"], ["IN_B", "p0.in2"], ["p0.out1", "RESULT"]],
            lambda a, b: a * b, "A × B"),
    "div": ("1053_106", [["IN_A", "p0.in2"], ["IN_B", "p0.in1"], ["p0.out1", "RESULT"]],
            lambda a, b: a / b, "A ÷ B"),
}

ROUTE_DESC = {
    "expr": "表达式 / 多节点网络（flow_gen）",
    "op": "单运算 加/减/乘/除（prim_gen）",
    "loop": "For 循环累加 sum(0..N-1)（loop_gen）",
    "while": "While 计数循环（while_gen）",
    "array": "数组求和 SUM（array_gen）",
    "array_product": "数组乘积 PROD（array_gen, 1904_211）",
    "maxmin": "数组最值 / 索引（maxmin_gen, Array Max & Min）",
    "case": "布尔 Case 分支选择（case_gen）",
    "subvi": "子 VI 调用（subvi_gen）",
    "disable": "Diagram Disable 结构（disable_gen）",
}


def op_from_req(req):
    if "乘" in req or "×" in req or "＊" in req:
        return "mul"
    if "除" in req or "÷" in req or "/" in req:
        return "div"
    if "减" in req or "－" in req:
        return "sub"
    if "加" in req or "＋" in req:
        return "add"
    return "add"


def detect_route(req, expr_opt):
    """返回 (route, params)。关键字优先，表达式兜底。"""
    if expr_opt:
        return "expr", {"expr": expr_opt}
    if re.search(r"乘积|连乘|相乘", req):
        return "array_product", {}
    if re.search(r"最值|最大|最小|maxmin", req, re.I):
        return "maxmin", {}
    if re.search(r"数组|SUM|求和", req, re.I):
        return "array", {}
    if re.search(r"子\s*VI|子vi|调用", req, re.I):
        return "subvi", {}
    if re.search(r"禁用|disable|禁用结构", req, re.I):
        return "disable", {}
    if re.search(r"case|分支|如果|否则|判断|来选择|择一", req, re.I):
        return "case", {}
    if re.search(r"while|当|反复|计数循环", req, re.I):
        return "while", {}
    if re.search(r"for|循环|累加", req, re.I):
        return "loop", {}
    if re.search(r"加|减|乘|除|×|÷", req):
        return "op", {"op": op_from_req(req)}
    ex = extract_expr(req)
    if ex:
        return "expr", {"expr": ex}
    return None, {}


# ---------------------------------------------------------------------------
# 各路由执行器：统一返回 {ok, vi, rows, formula, note}
# ---------------------------------------------------------------------------
def _verdict(got, exp):
    if got is None or isinstance(got, str) or exp is None:
        return False
    try:
        return abs(float(got) - float(exp)) < 1e-6
    except (TypeError, ValueError):
        return False


SKIP_VERIFY = False  # --offline 时置 True：只生成，不跑任何 VBS/COM（D-041）


def _scalar_rows(vi, vectors):
    if SKIP_VERIFY:
        return False, []
    rows, ok_all = [], True
    for a, b, exp in vectors:
        r = pg.run_read(vi, a, b)
        ok = bool(r["run_ok"]) and _verdict(r["result"], exp)
        ok_all = ok_all and ok
        rows.append({"a": a, "b": b, "expect": exp, "got": r["result"],
                     "run_ok": r["run_ok"], "ok": ok})
    return ok_all, rows


def run_expr(name, expr, a, b, expect, normalize):
    if a is None or b is None:
        a = a if a is not None else 0.0
        b = b if b is not None else 0.0
    if expect is None:
        expect = compute_expr(expr, a, b)
    rep = fg.run_expr(expr, name, a, b, expect, normalize=normalize)
    vi = rep.get("vi")
    ok = bool(rep.get("ok")) and bool((rep.get("test") or {}).get("pass"))
    rows = []
    if rep.get("test"):
        t = dict(rep["test"])
        t["ok"] = bool(t.get("pass"))
        rows = [t]
    return {"ok": ok, "vi": vi and Path(vi), "rows": rows,
            "formula": "%s  @A=%s,B=%s" % (expr, a, b)}


def run_op(name, op, a, b, expect, normalize):
    key, wires, fn, syntax = OP_TABLE[op]
    if a is None:
        a = 3.0
    if b is None:
        b = 5.0
    if expect is None:
        expect = fn(a, b)
    netlist = {"name": name,
               "prims": [{"id": "p0", "key": key, "position": [400, 430]}],
               "wires": wires}
    ok, vi, _ = pg.build(name, netlist, normalize=normalize)
    if not ok:
        return {"ok": False, "vi": None, "rows": [], "formula": syntax}
    ok_run, rows = _scalar_rows(vi, [(a, b, expect)])
    return {"ok": ok_run, "vi": vi, "rows": rows,
            "formula": "%s  @A=%s,B=%s" % (syntax, a, b)}


def run_loop(name, n, normalize):
    ok, vi, _ = lg.build(name, normalize=normalize, variant="ni")
    if not ok:
        return {"ok": False, "vi": None, "rows": [], "formula": "sum(0..N-1)"}
    ns = [n] if n is not None else [0, 5, 10, 100]
    vectors = [(float(x), 0.0, float(x) * (float(x) - 1) / 2.0) for x in ns]
    ok_run, rows = _scalar_rows(vi, vectors)
    return {"ok": ok_run, "vi": vi, "rows": rows, "formula": "sum(0..N-1)"}


def run_while(name, n, normalize):
    ok, vi, _ = wg.build(name, normalize=normalize, variant="sr")
    if not ok:
        return {"ok": False, "vi": None, "rows": [], "formula": "(N+1)(N+2)/2"}
    ns = [n] if n is not None else [0, 5, 10, 100]
    vectors = [(float(x), 0.0, (float(x) + 1.0) * (float(x) + 2.0) / 2.0) for x in ns]
    ok_run, rows = _scalar_rows(vi, vectors)
    return {"ok": ok_run, "vi": vi, "rows": rows, "formula": "(N+1)(N+2)/2"}


def _run_array_one(vi, nums, exp):
    if SKIP_VERIFY:
        return {"nums": nums, "expect": exp, "got": None, "run_ok": False, "ok": False}
    r = subprocess.run(
        [CSCRIPT, "//Nologo", str(VERIFY_ARRAY_VBS), str(vi), nums, str(exp), "数组", "数值"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    got = re.search(r"RESULT=([^\r\n]+)", out)
    return {"nums": nums, "expect": exp, "got": got.group(1).strip() if got else None,
            "run_ok": "RUN_OK" in out, "ok": "VERDICT=PASS" in out}


def run_array(name, nums, expect, normalize, key="1903_210"):
    ok, vi, _ = ag.build(name, normalize=normalize, key=key)
    if not ok:
        return {"ok": False, "vi": None, "rows": [], "formula": "array reduce"}
    nums = nums if nums is not None else "1,2,3"
    try:
        vals = [float(x) for x in nums.split(",") if x.strip()]
    except ValueError:
        vals = []
    if expect is None:
        if key == "1904_211":
            p = 1.0
            for x in vals:
                p *= x
            expect = p
        else:
            expect = sum(vals)
    row = _run_array_one(vi, nums, expect)
    fn = "PROD" if key == "1904_211" else "SUM"
    return {"ok": row["ok"], "vi": vi, "rows": [row], "formula": "%s([%s])" % (fn, nums)}


def run_case(name, consts, a, b, normalize):
    vi = cg.build(name, consts=consts, position=(430, 240), normalize=normalize)
    if vi is None:
        return {"ok": False, "vi": None, "rows": [], "formula": "A>B ? c1 : c0"}
    vectors = [(5.0, 3.0), (3.0, 5.0), (2.0, 2.0)]
    if a is not None and b is not None:
        vectors = [(float(a), float(b))]
    vecs = []
    for x, y in vectors:
        exp = consts[1] if x > y else consts[0]
        vecs.append((x, y, exp))
    ok_run, rows = _scalar_rows(vi, vecs)
    return {"ok": ok_run, "vi": vi, "rows": rows,
            "formula": "A>B 选 %s / 否则 %s" % (consts[1], consts[0])}


def _expect_end(a, b):
    """子 VI 期望值（M1）：只从 gen/verify/expectations/vibe_subvi.json 读取

    M1 之前这里读 verify/t6c_baseline.json（被调子 VI 自己上一次运行的输出），读不到还回落到
    硬编码 {4: 102, 7: 170, 6: 119} —— 期望值来自被测自己，等于自证。现在缺文件/缺向量一律判红。
    """
    data = load_expectation("vibe_subvi")
    for v in data["vectors"]:
        if int(v["a"]) == int(a) and int(v["b"]) == int(b):
            return float(v["expected"])
    raise KeyError("expectations/vibe_subvi.json 里没有 (a=%s, b=%s) 的期望值" % (a, b))


def run_subvi(name, mode, consts, normalize):
    vi = sg.build(name, mode=mode, consts=consts, position=(430, 300), normalize=normalize)
    if vi is None:
        return {"ok": False, "vi": None, "rows": [], "formula": "子VI 调用"}
    try:
        if mode == "const":
            vectors = [(float(consts[0]), float(consts[1]), _expect_end(consts[0], consts[1]))]
        else:
            vectors = [(float(v["a"]), float(v["b"]), float(v["expected"]))
                       for v in load_expectation("vibe_subvi")["vectors"]]
    except (OSError, ValueError, KeyError) as ex:
        return {"ok": False, "vi": vi, "rows": [],
                "formula": "子VI 调用期望值不可用: %s" % ex}
    ok_run, rows = _scalar_rows(vi, vectors)
    return {"ok": ok_run, "vi": vi, "rows": rows, "formula": "子VI(%s)" % mode}


def run_disable(name, a, b, normalize):
    ok, vi, _ = dg.build(name, normalize=normalize)
    if not ok:
        return {"ok": False, "vi": None, "rows": [], "formula": "Diagram Disable X+Y"}
    vecs = [(float(a), float(b))] if (a is not None and b is not None) else [(5.0, 3.0), (7.0, 2.0)]
    rows, ok_all = [], True
    for x, y in vecs:
        r = dg.run_xy(vi, x, y)
        okc = bool(r["run_ok"]) and isinstance(r["result"], float) and abs(r["result"] - (x + y)) < 1e-6
        ok_all = ok_all and okc
        rows.append({"a": x, "b": y, "expect": x + y, "got": r["result"],
                     "run_ok": r["run_ok"], "ok": okc})
    return {"ok": ok_all, "vi": vi, "rows": rows,
            "formula": "X + Y（启用帧；禁用帧不编译）"}


def run_maxmin(name, nums, expect, normalize):
    ok, vi, _ = mg.build(name, normalize=normalize)
    if not ok:
        return {"ok": False, "vi": None, "rows": [], "formula": "Array Max & Min"}
    nums = nums if nums is not None else "1,5,3"
    vals = [float(x) for x in nums.split(",") if x.strip()]
    if expect is None:
        mx, mn = max(vals), min(vals)
        expect = "%g,%g,%g,%g" % (mx, vals.index(mx), mn, vals.index(mn))
    row = mg.run_vec(vi, nums, expect)
    rows = [{"a": nums, "b": "", "expect": expect, "got": row["got"],
             "run_ok": row["run_ok"], "ok": row["ok"]}]
    return {"ok": row["ok"], "vi": vi, "rows": rows,
            "formula": "maxmin([%s]) -> %s" % (nums, expect)}


# ---------------------------------------------------------------------------
# 调度
# ---------------------------------------------------------------------------
def default_name(route):
    return "vibe_%s_%s" % (route, datetime.now().strftime("%H%M%S"))


def dispatch(route, params, name, values, normalize):
    if route == "expr":
        return run_expr(name, params["expr"], values.get("a"), values.get("b"),
                        values.get("expect"), normalize)
    if route == "op":
        return run_op(name, params["op"], values.get("a"), values.get("b"),
                      values.get("expect"), normalize)
    if route == "loop":
        return run_loop(name, values.get("a"), normalize)
    if route == "while":
        return run_while(name, values.get("a"), normalize)
    if route == "array":
        return run_array(name, values.get("nums"), values.get("expect"), normalize)
    if route == "array_product":
        return run_array(name, values.get("nums"), values.get("expect"), normalize, key="1904_211")
    if route == "case":
        return run_case(name, values.get("consts", (1.0, 2.0)),
                        values.get("a"), values.get("b"), normalize)
    if route == "subvi":
        return run_subvi(name, values.get("mode", "const"),
                         values.get("consts", (4, 2)), normalize)
    if route == "disable":
        return run_disable(name, values.get("a"), values.get("b"), normalize)
    if route == "maxmin":
        return run_maxmin(name, values.get("nums"), values.get("expect"), normalize)
    raise ValueError("未知路由 %s" % route)


def check_host():
    """宿主探测（M1）：走 probe_host 的旁路信号（tasklist + VI Server 端口），不碰 COM

    旧实现读 SCRIPTS/tmp/probe_version.vbs —— 该文件在仓库里根本不存在，于是永远返回 None，
    宿主自检形同虚设。
    """
    h = probe_host()
    if h["present"]:
        return "present（running=%s, VI Server=%s；%s）" % (
            h["running"], h["port"], h["method"])
    return None


def write_detail(name, req, route, res, t0):
    VERIFY.mkdir(parents=True, exist_ok=True)
    detail = {
        "time": datetime.now().isoformat(), "req": req, "route": route,
        "name": name, "formula": res.get("formula"),
        "vi": str(res["vi"]) if res.get("vi") else None,
        "ok": res["ok"], "rows": res["rows"],
        "elapsed_sec": round(time.time() - t0, 1),
    }
    p = VERIFY / ("vibe_%s.json" % name)
    p.write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# 子命令
# ---------------------------------------------------------------------------
SMOKE_CASES = [
    {"req": "算一下 (7+3)*(7-3)", "route_hint": "expr"},
    {"req": "算 sin(A)+cos(B)", "a": 1.5707963267948966, "b": 0.0, "route_hint": "expr"},
    {"req": "做一个加法器", "a": 3, "b": 5, "expect": 8, "route_hint": "op"},
    {"req": "六乘七", "a": 6, "b": 7, "expect": 42, "route_hint": "op"},
    {"req": "For 循环累加", "a": 10, "route_hint": "loop"},
    {"req": "当 N 计数循环", "a": 10, "route_hint": "while"},
    {"req": "数组求和", "nums": "1,2,3", "route_hint": "array"},
    {"req": "数组乘积（连乘）", "nums": "2,3,4", "route_hint": "array_product"},
    {"req": "如果 A>B 否则分支选择", "consts": "1,2", "a": 5, "b": 3, "route_hint": "case"},
    {"req": "调用子VI 计算距离", "mode": "const", "consts": "4,2", "route_hint": "subvi"},
    {"req": "禁用结构 演示", "a": 5, "b": 3, "route_hint": "disable"},
    {"req": "数组最值（最大值最大索引最小值最小索引）", "nums": "1,5,3", "route_hint": "maxmin"},
]


def build_values(args, req):
    v = {}
    if args.a is not None:
        v["a"] = args.a
    if args.b is not None:
        v["b"] = args.b
    if args.expect is not None:
        v["expect"] = args.expect
    if args.nums:
        v["nums"] = args.nums
    if args.consts:
        v["consts"] = tuple(float(x) for x in args.consts.split(","))
    if args.mode:
        v["mode"] = args.mode
    return v


def static_check(vi_path):
    """离线静态校验：VI 能被 pylabview 解析、前面板有控件/指示器、连接器信息可读。

    这不是"通过"——运行/读数仍需 LabVIEW（见 D-041）。返回 dict。
    """
    out = {"ok": False, "vi": str(vi_path or ""), "problems": [], "detail": {}}
    if not vi_path:
        out["problems"].append("NO_VI：生成器没有产出 VI")
        return out
    p = Path(vi_path)
    if not p.is_file():
        out["problems"].append("MISSING_VI：%s" % p)
        return out
    try:
        import importlib.util as _ilu
        root = Path(__file__).resolve().parents[2]
        spec = _ilu.spec_from_file_location("vi_ir_for_vibe", root / "tools" / "vi_ir.py")
        mod = _ilu.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        doc = mod.analyze(str(p))
    except Exception as ex:  # noqa: BLE001
        out["problems"].append("PARSE_ERROR：%s" % ex)
        return out
    if doc.get("status") not in (None, "ok", "OK"):
        out["problems"].append("PARSE_STATUS：%s" % doc.get("status"))
    conn = doc.get("connector") or {}
    n_ctl = len(doc.get("controls") or [])
    n_ind = len(doc.get("indicators") or [])
    out["detail"] = {
        "controls": n_ctl,
        "indicators": n_ind,
        "connector_terminals": conn.get("terminal_count"),
        "con_id": conn.get("con_id"),
        "pattern": conn.get("pattern"),
        "subvi_refs": len(doc.get("subvi_refs") or []),
    }
    if not (n_ctl or n_ind):
        out["problems"].append("EMPTY_FRONT_PANEL：前面板没有控件/指示器")
    out["ok"] = not out["problems"]
    return out


def _patch_offline_verifiers():
    """离线模式：把"读数"入口换成桩，并让产物落在 gen/tmp（D-041）。

    `flow_gen._build_and_test` 与 `prim_gen.run_read` 都会启动 cscript 并等 LabVIEW；
    不替换它们，一次离线生成会白等约 60 秒（COM 超时）。另外生成会把提取目录写进
    `gen/extract/<name>/`，那是被 `tools/donor_index.py` 扫描的目录，离线试用几次就会让
    `donor_index --check` 报 DRIFT——所以离线产物统一落到 `gen/tmp/offline/`。
    """
    global SKIP_VERIFY
    SKIP_VERIFY = True
    stub = {"result": None, "run_ok": False, "raw": "OFFLINE_SKIP：未跑 LabVIEW"}
    pg.run_read = lambda *a, **k: dict(stub)  # type: ignore[assignment]
    fg._run_multi = lambda *a, **k: dict(stub)  # type: ignore[attr-defined]
    if not getattr(pg.build, "_offline_wrapped", False):
        orig_build = pg.build
        tmp_root = GEN_DIR / "tmp" / "offline"
        # 注意：不要重定向各生成器的模块级 GEN_DIR——它们既用于写产物，也用于读
        # donor 提取（如 gen/extract/case_bool_rdx）；改常量会让 case/subvi 直接失效。
        # 正确做法是只把"这次生成的提取目录"在结束后清掉（见 _cleanup_offline）。
        for attr in ("MANI", "VERIFY"):
            if hasattr(fg, attr):
                setattr(fg, attr, tmp_root / attr.lower())
        (tmp_root / "manifests").mkdir(parents=True, exist_ok=True)
        (tmp_root / "verify").mkdir(parents=True, exist_ok=True)

        def _build(*a, **k):
            # 注意：调用方常显式传 out_root=None，setdefault 吃不到，必须判真值
            if not k.get("out_root"):
                k["out_root"] = GEN_DIR / "tmp" / "offline"
            root = k["out_root"]
            (Path(root) / "out").mkdir(parents=True, exist_ok=True)
            return orig_build(*a, **k)

        _build._offline_wrapped = True  # type: ignore[attr-defined]
        pg.build = _build  # type: ignore[assignment]

        # 重建日志：gen/verify 下有一批已入库的 *_rebuild.log，离线跑会把它们改脏，
        # 所以把日志路径重定向到 gen/tmp/offline/logs。
        (tmp_root / "logs").mkdir(parents=True, exist_ok=True)

        def _wrap_logger(mod):
            orig = getattr(mod, "run_pylabview", None)
            if orig is None or getattr(orig, "_offline_wrapped", False):
                return

            def _runner(args, logpath, *a, **k):
                lp = Path(logpath)
                if "verify" in lp.parts:
                    lp = tmp_root / "logs" / lp.name
                return orig(args, lp, *a, **k)

            _runner._offline_wrapped = True  # type: ignore[attr-defined]
            mod.run_pylabview = _runner

        for mod in (pg, fg, ag, cg, dg, mg, lg, sg, wg):
            _wrap_logger(mod)


def _extract_dir_is_tracked(name):
    """`gen/extract/<name>` 是否已入库（git 跟踪）。

    离线清理必须尊重入库资产：2026-11-04 真机 G2 跑出 `disable` 用例 GEN=False，
    根因就是一次离线冒烟把**已入库的** `gen/extract/batch_disable/` 整个删掉了。
    判定失败（git 不可用等）时保守返回 True —— 宁可不删。
    """
    rel = "gen/extract/%s" % name
    try:
        r = subprocess.run(["git", "ls-files", "--error-unmatch", rel],
                           cwd=str(GEN_DIR.parent), capture_output=True, text=True)
        return r.returncode == 0 or bool((r.stdout or "").strip())
    except Exception:
        return True


def _cleanup_offline(name, keep_vi=False):
    """离线模式下删掉本次生成的提取目录。

    生成器会把提取写到 `gen/extract/<name>/`，而那是 `tools/donor_index.py` 扫描的目录：
    留几个就会让 `donor_index --check` 报 DRIFT。离线模式只关心 .vi 能否被解析，
    提取目录没有保留价值（D-041）—— **但已入库的提取目录绝不能删**（D-048）。
    """
    if not name:
        return
    tracked = _extract_dir_is_tracked(name)
    for base in (GEN_DIR, GEN_DIR / "tmp" / "offline"):
        d = base / "extract" / name
        if d.is_dir():
            if tracked and base == GEN_DIR:
                log("[vibe] 保留已入库的提取目录: %s" % d)
            else:
                shutil.rmtree(d, ignore_errors=True)
        vi = base / "out" / (name + ".vi")
        if vi.is_file() and not keep_vi:
            vi.unlink()


def cmd_run(args):
    offline = bool(getattr(args, "offline", False))
    if offline:
        _patch_offline_verifiers()
    # M1 防假绿：宿主不在场时直接阻断（不跑生成/不跑 VBS），退出码 78
    # 例外：--offline 明确只要"生成 + 静态校验"，此时不碰 COM，也不声称 PASS（D-041）
    if not offline:
        ok_lv, host, why_lines = guard_labview()
        if not ok_lv:
            for ln in why_lines:
                log(ln)
            print("BLOCKED_LV=%s" % host.get("detail", "LabVIEW 不在场"))
            print("提示: 只想看产物可用 --offline（生成 + 静态校验，不判定 PASS）")
            return EXIT_BLOCKED
    req = args.req or ""
    route, params = detect_route(req, args.expr)
    if route is None:
        log("无法识别需求：%r（可加 --expr 指定表达式）" % req)
        print("VIBE_VERDICT=FAIL ROUTE=none")
        return 2
    values = build_values(args, req)
    if route == "expr" and ("num" not in values):
        # 从句子中（去掉表达式后）补充 A/B 测试值
        nums = numbers(strip_expr(req, params["expr"]))
        if "a" not in values and len(nums) >= 1:
            values["a"] = nums[0]
        if "b" not in values and len(nums) >= 2:
            values["b"] = nums[1]
    name = re.sub(r"[^0-9A-Za-z_\-]", "_", args.name) if args.name else default_name(route)
    log("路由=%s（%s）" % (route, ROUTE_DESC[route]))
    t0 = time.time()
    res = dispatch(route, params, name, values, False if offline else not args.no_normalize)
    if offline:
        _cleanup_offline(name, keep_vi=True)  # 保留用户要的那个 .vi
    p = write_detail(name, req, route, res, t0)
    if args.out and res.get("vi"):
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(res["vi"]), args.out)
        log("已另存到: %s" % args.out)
        res["vi"] = Path(args.out)
    nrok = sum(1 for r in res["rows"] if r.get("ok"))
    log("公式: %s" % res.get("formula"))
    log("结果: %d/%d 向量通过；VI=%s" % (nrok, len(res["rows"]), res.get("vi")))
    log("详情: %s" % p)
    if offline:
        st = static_check(res.get("vi"))
        log("静态校验: %s" % ("OK" if st["ok"] else "；".join(st["problems"])))
        log("注意: --offline 只证明「生成了可解析的 VI」，运行/读数比对仍需 LabVIEW（D-041）")
        verdict = "GENERATED_OFFLINE" if st["ok"] else "STATIC_FAIL"
        print("VIBE_VERDICT=%s ROUTE=%s VI=%s CONTROLS=%s CONNECTOR=%s"
              % (verdict, route, res.get("vi"), st["detail"].get("controls"),
                 st["detail"].get("connector_terminals")))
        return 0 if st["ok"] else 5
    verdict = "PASS" if res["ok"] else "FAIL"
    print("VIBE_VERDICT=%s ROUTE=%s VI=%s" % (verdict, route, res.get("vi")))
    return 0 if res["ok"] else 5


def cmd_list(args):
    print("可用路由：")
    for k, d in ROUTE_DESC.items():
        print("  %-6s %s" % (k, d))
    return 0


def cmd_smoke(args):
    offline = bool(getattr(args, "offline", False))
    if offline:
        _patch_offline_verifiers()
    # M1 防假绿：宿主不在场时直接阻断（12 条冒烟会逐条失败并写出假报告）
    ok_lv, host_info, why_lines = (True, {"detail": "offline"}, []) if offline else guard_labview()
    if not ok_lv:
        for ln in why_lines:
            log(ln)
        print("BLOCKED_LV=%s" % host_info.get("detail", "LabVIEW 不在场"))
        return EXIT_BLOCKED
    normalize = (not args.no_normalize) and not offline
    host = "offline（未探测宿主）" if offline else check_host()
    log("宿主版本: %s" % host)
    entries, t0 = [], time.time()
    for c in SMOKE_CASES:
        req = c["req"]
        route, params = detect_route(req, None)
        values = {}
        for k in ("a", "b", "expect", "nums", "mode"):
            if k in c:
                values[k] = c[k]
        if "consts" in c:
            values["consts"] = tuple(float(x) for x in c["consts"].split(","))
        name = "vibe_smoke_%s" % re.sub(r"[^0-9A-Za-z]+", "_", c.get("route_hint", route)).strip("_")
        name = name + "_%02d" % (len(entries) + 1)
        log("==== [%d] %s -> 路由 %s ====" % (len(entries) + 1, req, route))
        ts = time.time()
        try:
            res = dispatch(route, params, name, values, normalize)
        except Exception as ex:  # noqa: BLE001
            res = {"ok": False, "vi": None, "rows": [], "formula": "异常: %s" % ex}
        if offline:
            chk = static_check(res.get("vi"))
            _cleanup_offline(name)
            res["ok"] = bool(res.get("vi")) and bool(chk.get("ok"))
            res["static"] = chk
        nrok = sum(1 for r in res["rows"] if r.get("ok"))
        ent = {"req": req, "route": route, "expect_route": c.get("route_hint"),
               "name": name, "formula": res.get("formula"),
               "vi": str(res["vi"]) if res.get("vi") else None,
               "ok": res["ok"], "rows": res["rows"],
               "elapsed": round(time.time() - ts, 1)}
        entries.append(ent)
        if offline:
            probs = "；".join((res.get("static") or {}).get("problems") or []) or "静态校验 OK"
            log("  -> %s（静态：%s）" % ("GENERATED" if res["ok"] else "FAILED", probs))
        else:
            log("  -> %s（%d/%d）" % ("PASS" if res["ok"] else "FAIL", nrok, len(res["rows"])))
    write_smoke_report(entries, host, t0,
                       out_dir=(GEN_DIR / "tmp" / "offline" / "verify") if offline else None)
    n_pass = sum(1 for e in entries if e["ok"])
    if offline:
        print("VIBE_SMOKE_OFFLINE=%d/%d（只证明生成了可解析的 VI；运行/读数仍需 LabVIEW，D-041）"
              % (n_pass, len(entries)))
    else:
        print("VIBE_SMOKE=%d/%d" % (n_pass, len(entries)))
    return 0 if n_pass == len(entries) else 5


def write_smoke_report(entries, host, t0, out_dir=None):
    out_dir = Path(out_dir) if out_dir else VERIFY
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    n_pass = sum(1 for e in entries if e["ok"])
    data = {"time": datetime.now().isoformat(), "host": host,
            "total": len(entries), "pass": n_pass, "cases": entries}
    jp = out_dir / ("vibe_smoke_%s.json" % ts)
    jp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# 中文流水线冒烟报告 %s" % ts, "",
             "宿主 %s；用例 %d，PASS %d，总耗时 %.1fs" % (
                 host, len(entries), n_pass, time.time() - t0),
             "", "| # | 中文需求 | 路由 | 期望路由 | 公式 | 结果 | VI | 用时 |",
             "|---|---|---|---|---|---|---|---|"]
    for i, e in enumerate(entries, 1):
        nrok = sum(1 for r in e["rows"] if r.get("ok"))
        lines.append("| %d | %s | %s | %s | %s | %s | %s | %.1fs |" % (
            i, e["req"], e["route"], e.get("expect_route", ""), e.get("formula", ""),
            ("**PASS** %d/%d" % (nrok, len(e["rows"]))) if e["ok"] else ("FAIL %d/%d" % (nrok, len(e["rows"]))),
            (e["vi"] or ""), e["elapsed"]))
    mp = out_dir / ("vibe_smoke_%s.md" % ts)
    mp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log("报告: %s / %s" % (jp, mp))


def main():
    ap = argparse.ArgumentParser(description="P4 中文需求流水线")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("run", help="中文一句话 -> 生成 -> 验证")
    p.add_argument("--req", default="")
    p.add_argument("--expr", default=None, help="显式指定表达式（覆盖自动识别）")
    p.add_argument("--name", default=None)
    p.add_argument("--out", default=None, help="另存生成 VI 到指定路径（可任意目录）")
    p.add_argument("--a", type=float, default=None)
    p.add_argument("--b", type=float, default=None)
    p.add_argument("--expect", type=float, default=None)
    p.add_argument("--nums", default=None, help="数组输入，如 \"1,2,3\"")
    p.add_argument("--consts", default=None, help="Case/子VI 常量，如 \"1,2\"")
    p.add_argument("--mode", default=None, choices=["const", "param"])
    p.add_argument("--no-normalize", action="store_true")
    p.add_argument(
        "--offline", action="store_true",
        help="只生成 + 静态校验（不需要 LabVIEW）；判定为 GENERATED_OFFLINE，绝不是 PASS")

    sub.add_parser("list", help="列出路由")

    s = sub.add_parser("smoke", help="内置多路由冒烟")
    s.add_argument("--no-normalize", action="store_true")
    s.add_argument("--offline", action="store_true",
                   help="不碰 LabVIEW：只生成 + 静态校验（结论 GENERATED_OFFLINE）")

    args = ap.parse_args()
    if args.cmd == "list":
        return cmd_list(args)
    if args.cmd == "smoke":
        return cmd_smoke(args)
    if args.cmd == "run":
        return cmd_run(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
