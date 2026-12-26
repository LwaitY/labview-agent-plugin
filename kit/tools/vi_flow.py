"""读 → 改 → 验：把三件已验证的事串成一条命令。

为什么需要它：`vi_ir.py` 会读、`vi_edit.py` 会改、`lv_gate.py` 会验，但用起来要三次手工接
（而且改完没人告诉你「拓扑到底变了哪几根线」）。这个脚本负责：**读现状 → 落改动 → 读回并对比
→ 真机加载门禁**，每一步的结果都留下可复核的记录。

用法（改动用 uid；`read` 会把 uid 与名字一起列出来）::

    python tools\\vi_flow.py read --vi gen\\out\\m3a1_e3f.vi
    python tools\\vi_flow.py wire --vi IN.vi --from-uid 74 --to-uid 302 \\
        --remove-signal 312 --out OUT.vi --verify
    python tools\\vi_flow.py unwire --vi IN.vi --signal 313 --out OUT.vi
    python tools\\vi_flow.py rewire --vi IN.vi --at "prim#304.in2" \\
        --from "prim#297.out" --out OUT.vi --verify
    python tools\\vi_flow.py add-prim --vi IN.vi --key 1050_103 \\
        --in1 74 --in2 126 --out1 305 --out OUT.vi --verify
    python tools\\vi_flow.py remove-prim --vi IN.vi --node 304 --out OUT.vi --verify
    python tools\\vi_flow.py move --vi IN.vi --out OUT.vi
    python tools\\vi_flow.py prims --search add      # 原语目录：key / 语义名 / 语法

真机验数值（设输入 → 跑 → 读输出 → 断言期望值）::

    python tools\\vi_flow.py run --vi OUT.vi --set 输入A=3 --set 输入B=5 \\
        --get 结果 --expect 结果=64

按计划批量改（多步串行，每步读回，最后合并一份 before/after 差分；计划里的 run 段可带数值断言）::

    python tools\\vi_flow.py apply --vi IN.vi --plan plan.json --out OUT.vi --verify

plan.json 形如::

    {"ops": [{"op": "set-const", "const_uid": 206, "value": 10},
             {"op": "rewire", "at": "prim#304.in2", "from": "prim#297.out"}],
     "run": {"set": {"输入A": 3, "输入B": 5}, "expect": {"结果": 64}}}

plan 的 op 还支持 ``{"op": "remove-prim", "node": 304}``（删一个原语节点及其端子连线）。

`--json` 输出机器可读的整份记录；退出码：改动/运行失败 2，门禁未过 3，数值断言未过 4，参数/环境问题 1。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
EDITOR = REPO / "gen" / "scripts" / "vi_edit.py"
GATE = TOOLS / "lv_gate.py"
BRIDGE = TOOLS / "lv_bridge.py"


class FlowError(RuntimeError):
    """改动或环境层面的失败（不是断言失败）。"""


def _interpreter_in_repo() -> bool:
    """当前解释器是否落在仓库里（`lv_bridge` 会因此拒绝跑 COM）。"""
    try:
        return Path(sys.executable).resolve().is_relative_to(REPO)
    except AttributeError:  # pragma: no cover - py<3.9
        return str(Path(sys.executable).resolve()).lower().startswith(str(REPO).lower())


def _py_has_deps(py: str) -> bool:
    """外部解释器得能跑 `vi_ir`（pylabview 依赖 lxml + Pillow），否则读图就挂。"""
    try:
        r = subprocess.run([py, "-c", "import lxml.etree, PIL"],
                           capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def gate_python() -> str:
    """跑 `lv_gate.py` 要用的解释器。

    门禁走的是 32 位 cscript 桥（`tools/lv_bridge.py`），而桥明确拒绝「解释器在仓库内」
    的运行方式（沙箱会盒住 cscript 创建），所以仓库内的 venv 不能用来验。
    """
    for key in ("LV_GATE_PYTHON", "LV_BRIDGE_PYTHON"):
        env = os.environ.get(key)
        if env and Path(env).exists():
            return env
    if not _interpreter_in_repo():
        return sys.executable
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    cands = [c for c in sorted((base / "Programs" / "Python").glob("Python3*/python.exe"),
                               reverse=True) if c.exists()]
    for cand in cands:
        if _py_has_deps(str(cand)):
            return str(cand)
    if cands:
        return str(cands[0])
    raise FlowError("验这一步需要工作区外的解释器（COM 桥拒绝仓库内的 python），"
                    "请设 LV_GATE_PYTHON 指向外部 python.exe")


def _ensure_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:  # pragma: no cover - 老环境降级
            pass


def _vi_ir():
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    import vi_ir

    return vi_ir


def _run(argv: list[str], timeout: int = 900) -> dict:
    proc = subprocess.run(argv, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    return {"cmd": argv, "rc": proc.returncode,
            "stdout": (proc.stdout or "").strip(), "stderr": (proc.stderr or "").strip()}


def _json_tail(text: str) -> dict | None:
    """从命令输出里捞最后一段 JSON（`lv_gate --json` 前面会先打日志）。"""
    start = text.find("{")
    if start < 0:
        return None
    try:
        return json.loads(text[start:])
    except json.JSONDecodeError:
        return None


# ------------------------------------------------------------------ 读
def _endpoint(e: dict) -> str:
    """一条线的一端写成「谁.哪里」：控件名 / 节点#uid(参数号)。"""
    name = e.get("name")
    if name:
        return str(name)
    owner = e.get("owner")
    param = e.get("param_index")
    if owner and param is not None:
        return "%s(%s)" % (owner, param)
    if owner:
        return str(owner)
    return e.get("role") or "?"


def link_signature(link: dict) -> str:
    """连线的身份：两端端点签名的有序对（不看 signal uid，换个 uid 也是同一根线）。"""
    ends = sorted(_endpoint(e) for e in link.get("ends") or [])
    return " <-> ".join(ends)


# ------------------------------------------------------------- 拓扑描述 → 端子 uid
def _ends_by_uid(doc: dict) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for link in doc.get("links") or []:
        for e in link.get("ends") or []:
            uid = e.get("uid")
            if isinstance(uid, int):
                out.setdefault(uid, e)
    return out


def terminal_names(rec: dict) -> dict[int, str]:
    """控件/指示器名 → 端子 uid 的反查表（给未接线的端子也能按名字找）。"""
    out: dict[int, str] = {}
    for key in ("controls", "indicators"):
        for c in rec.get(key) or []:
            tu = c.get("terminal_uid")
            if isinstance(tu, int) and c.get("name"):
                out[tu] = str(c["name"])
    return out


def _all_ends(doc: dict, names: dict[int, str] | None = None) -> dict[int, dict]:
    """全部端子：线网里的 ends + 各框图节点上还没接线的端子。"""
    ends = _ends_by_uid(doc)
    for rec in doc.get("diagrams") or []:
        for node in rec.get("nodes") or []:
            owner = ("prim#%s" % node.get("uid")) if node.get("class") == "prim" else None
            for t in node.get("terminals") or []:
                uid = t.get("uid")
                if not isinstance(uid, int) or uid in ends:
                    continue
                e = {"uid": uid, "role": "term", "owner": owner,
                     "param_index": t.get("param_index")}
                if names and uid in names:
                    e["name"] = names[uid]
                ends[uid] = e
    for uid, name in (names or {}).items():
        if uid not in ends:
            ends[uid] = {"uid": uid, "role": "term", "owner": None, "name": name,
                         "param_index": None}
    return ends


def endpoint_aliases(doc: dict, names: dict[int, str] | None = None) -> dict[str, set[int]]:
    """所有能用来描述端子的写法 → 端子 uid 集合。

    控件/指示器名（`输入B`）、`prim#304.in2` / `prim#304(2)`、`prim#297.out` / `prim#297`、
    原语语义名（`Add.in1` / `Add.out`，前提是 read 的 diagram 节点带 `prim_name`），
    以及裸 uid（`309`）。给了 names（`terminal_names` 的结果）时，没接线的控件端子也能按名字找。
    """
    aliases: dict[str, set[int]] = {}
    for uid, e in _all_ends(doc, names).items():
        aliases.setdefault(str(uid), set()).add(uid)
        name = e.get("name")
        if name:
            aliases.setdefault(str(name), set()).add(uid)
        if names and uid in names:
            aliases.setdefault(str(names[uid]), set()).add(uid)
        owner = e.get("owner")
        if not owner:
            continue
        param = e.get("param_index")
        if param is not None:
            aliases.setdefault("%s(%s)" % (owner, param), set()).add(uid)
            aliases.setdefault("%s.in%s" % (owner, param), set()).add(uid)
            aliases.setdefault("%s.p%s" % (owner, param), set()).add(uid)
        else:
            aliases.setdefault("%s.out" % owner, set()).add(uid)
            aliases.setdefault(str(owner), set()).add(uid)
    # 原语语义名 → 端子：Add.in1 / Add.out（同名多实例时命中多个 uid，由 resolve 报“不唯一”）
    for rec in doc.get("diagrams") or []:
        for node in rec.get("nodes") or []:
            pname = node.get("prim_name")
            if not pname or node.get("class") != "prim":
                continue
            for t in node.get("terminals") or []:
                uid = t.get("uid")
                if not isinstance(uid, int):
                    continue
                param = t.get("param_index")
                if param is not None:
                    aliases.setdefault("%s.in%s" % (pname, param), set()).add(uid)
                    aliases.setdefault("%s.p%s" % (pname, param), set()).add(uid)
                else:
                    aliases.setdefault("%s.out" % pname, set()).add(uid)
    return aliases


def resolve_endpoint(doc: dict, spec: str, names: dict[int, str] | None = None) -> dict:
    """把一句拓扑描述解析成端子 uid；找不到或歧义就抛 FlowError 并给出候选。"""
    spec = (spec or "").strip()
    if not spec:
        raise FlowError("端点描述为空")
    aliases = endpoint_aliases(doc, names)
    hits = aliases.get(spec)
    if not hits:
        named = [a for a in aliases if not a.isdigit()]
        hint = ", ".join(sorted(named)[:16])
        raise FlowError("找不到端点 %r；可用的写法有：%s%s"
                        % (spec, hint, " …" if len(named) > 16 else ""))
    if len(hits) > 1:
        raise FlowError("端点 %r 不唯一：对应 uid %s" % (spec, sorted(hits)))
    uid = next(iter(hits))
    return {"uid": uid, "spec": spec, "end": _all_ends(doc, names)[uid]}


def read_vi(path: str | Path, with_diagram: bool = True) -> dict:
    """一份 VI 的现状：前面板/连接器摘要 + 框图拓扑（可选）。

    控件记录里带 `terminal_uid`：**改线时 `vi_edit` 要的是这个端子 uid**，不是控件 uid。
    """
    vi_ir = _vi_ir()
    p = Path(path)
    if not p.exists():
        raise FlowError("输入不存在: %s" % p)
    ir = vi_ir.analyze(p)
    doc = vi_ir.diagram(p) if with_diagram else None
    term_of_control: dict[int, int] = {}
    for rec in (doc or {}).get("diagrams") or []:
        for node in rec.get("nodes") or []:
            for term in node.get("terminals") or []:
                dco = term.get("dco_uid")
                if isinstance(dco, int) and isinstance(term.get("uid"), int):
                    term_of_control.setdefault(dco, term["uid"])

    def rows(key: str) -> list[dict]:
        out = []
        for c in ir.get(key) or []:
            uid = c.get("uid")
            out.append({"uid": uid, "name": c.get("name"), "type": c.get("type"),
                        "type_desc": c.get("type_desc"),
                        "terminal_uid": term_of_control.get(uid),
                        "on_connector": bool(c.get("on_connector"))})
        return out

    out = {
        "vi": str(p),
        "name": ir.get("vi_name"),
        "counts": {
            "controls": len(ir.get("controls") or []),
            "indicators": len(ir.get("indicators") or []),
            "terminals": (ir.get("connector") or {}).get("terminal_count"),
            "subvi_refs": len(ir.get("subvi_refs") or []),
        },
        "controls": rows("controls"),
        "indicators": rows("indicators"),
        "degradations": [d.get("code") for d in ir.get("degradations") or []],
        "constants": (doc or {}).get("constants") or [],
    }
    if with_diagram:
        out["diagram"] = {
            "status": (doc or {}).get("status"),
            "counts": (doc or {}).get("counts"),
            "subvi_calls": (doc or {}).get("subvi_calls") or [],
        }
        out["_diagram_doc"] = doc
    return out


def _public(rec: dict) -> dict:
    """去掉内部字段，供 JSON 输出。"""
    return {k: v for k, v in rec.items() if not k.startswith("_")}


# ------------------------------------------------------------- 比
def diff_diagram(before: dict | None, after: dict | None) -> dict:
    """两张框图文档的差：连线的增删按端点签名比，节点按 class#uid 比。"""
    if not before or not after:
        return {"comparable": False, "links_added": [], "links_removed": [],
                "nodes_added": [], "nodes_removed": [], "counts": {}}

    def sigs(doc: dict) -> dict[str, dict]:
        return {link_signature(ln): ln for ln in doc.get("links") or []}

    def nodes(doc: dict) -> set[str]:
        return {"%s#%s" % (n.get("class"), n.get("uid"))
                for rec in doc.get("diagrams") or [] for n in rec.get("nodes") or []}

    a, b = sigs(before), sigs(after)
    na, nb = nodes(before), nodes(after)
    return {
        "comparable": True,
        "links_added": [{"signature": s, "signal": b[s].get("signal")} for s in b if s not in a],
        "links_removed": [{"signature": s, "signal": a[s].get("signal")} for s in a if s not in b],
        "links_unchanged": len([s for s in a if s in b]),
        "nodes_added": sorted(nb - na),
        "nodes_removed": sorted(na - nb),
        "counts": {"before": before.get("counts") or {}, "after": after.get("counts") or {}},
    }


def diff_controls(before: dict, after: dict) -> list[dict]:
    """按 uid 比前面板：只报真正变了的字段。"""
    def index(rec: dict) -> dict[int, dict]:
        rows = {}
        for kind in ("controls", "indicators"):
            for c in rec.get(kind) or []:
                if isinstance(c.get("uid"), int):
                    rows[c["uid"]] = dict(c, kind=kind)
        return rows

    a, b = index(before), index(after)
    changes = []
    for uid in sorted(set(a) | set(b)):
        old, new = a.get(uid), b.get(uid)
        if old is None:
            changes.append({"uid": uid, "change": "added", "name": new.get("name")})
            continue
        if new is None:
            changes.append({"uid": uid, "change": "removed", "name": old.get("name")})
            continue
        fields = [f for f in ("name", "type", "type_desc")
                  if old.get(f) != new.get(f)]
        if fields:
            changes.append({"uid": uid, "change": "modified", "fields": fields,
                            "before": {f: old.get(f) for f in fields},
                            "after": {f: new.get(f) for f in fields}})
    return changes


def diff_constants(before: dict | None, after: dict | None) -> list[dict]:
    """两次 read 的常量表按 dco_uid 比，只报变了值的。"""
    if not before or not after:
        return []
    old = {c.get("dco_uid"): c for c in before.get("constants") or []}
    new = {c.get("dco_uid"): c for c in after.get("constants") or []}
    out = []
    for uid in sorted(set(old) | set(new), key=lambda x: (x is None, x)):
        if uid not in new:
            out.append({"dco_uid": uid, "change": "removed"})
        elif uid not in old:
            out.append({"dco_uid": uid, "change": "added", "value": new[uid].get("value")})
        elif old[uid].get("value") != new[uid].get("value"):
            out.append({"dco_uid": uid, "change": "modified",
                        "before": old[uid].get("value"), "after": new[uid].get("value")})
    return out


# ------------------------------------------------------------- 改
def build_edit_cmd(action: str, vi: str, out: str | None, **kw) -> list[str]:
    """把动作翻译成 `gen/scripts/vi_edit.py` 的命令行（纯函数，方便单测）。"""
    # vi_edit 会把路径原样交给子进程（其 cwd 不一定是仓库根），所以这里必须绝对化
    cmd = [sys.executable, "-X", "utf8", str(EDITOR), action,
           "--vi", str(Path(vi).resolve())]
    if action == "wire":
        cmd += ["--from", str(kw["from_uid"]), "--to", str(kw["to_uid"])]
        if kw.get("remove_signal") is not None:
            cmd += ["--remove-signal", str(kw["remove_signal"])]
        if kw.get("sig_uid") is not None:
            cmd += ["--sig-uid", str(kw["sig_uid"])]
    elif action == "unwire":
        cmd += ["--signal", str(kw["signal"])]
    elif action == "rewire":
        cmd += ["--from", str(kw["from_uid"]), "--to", str(kw["to_uid"])]
    elif action == "add-prim":
        cmd += ["--key", str(kw["key"]),
                "--in1", str(kw["in1"]), "--in2", str(kw["in2"]),
                "--out1", str(kw["out1"])]
        if kw.get("position"):
            cmd += ["--position", str(kw["position"])]
        if kw.get("remove_signal") is not None:
            cmd += ["--remove-signal", str(kw["remove_signal"])]
    elif action == "remove-prim":
        cmd += ["--node", str(kw["node"])]
    elif action == "set-const":
        cmd += ["--dco-uid", str(kw["dco_uid"]), "--value", str(kw["value"])]
    elif action == "move":
        pass
    else:  # pragma: no cover - argparse 已限制取值
        raise FlowError("未知动作: %s" % action)
    if out:
        cmd += ["--out", str(Path(out).resolve())]
    return cmd


def apply_edit(action: str, vi: str, out: str | None, **kw) -> dict:
    if not EDITOR.exists():
        raise FlowError("找不到编辑器: %s" % EDITOR)
    res = _run(build_edit_cmd(action, vi, out, **kw))
    if res["rc"] != 0:
        tail = (res["stderr"] or "") + (res["stdout"] or "")
        if "缺少对象" in tail:
            raise FlowError("改动失败：LabVIEW COM 拿不到（当前解释器在仓库内被盒住了）。\n"
                            "改用工作区外的解释器重跑：\n  & \"%s\" -X utf8 %s ..."
                            % (gate_python(), Path(__file__).name))
        raise FlowError("改动失败（rc=%d）：%s" % (res["rc"], res["stderr"] or res["stdout"]))
    return res


# ------------------------------------------------------------- 验
def verify(vi_path: str, timeout: int = 900) -> dict:
    """真机加载门禁（需要 LabVIEW 已开；要工作区外的解释器，见 `gate_python`）。"""
    res = _run([gate_python(), "-X", "utf8", str(GATE), "--vi", str(vi_path), "--json"],
               timeout=timeout)
    body = _json_tail(res["stdout"]) or {}
    text = res["stdout"] or ""
    if body:
        rows = body.get("results") or []
        ok = bool(rows) and all(bool(r.get("ok")) for r in rows) and not body.get("fail")
    else:  # lv_gate --json 主要把结果写证据文件，stdout 只有人读行
        ok = "LV_GATE=PASS" in text and "fail=0" in text
    return {"rc": res["rc"], "passed": ok, "detail": body, "stdout": text,
            "stderr": res["stderr"]}


# ------------------------------------------------------------- 跑数值
def parse_assignments(items: list[str] | None) -> dict:
    """把 `--set 名称=值` / `--expect 名称=值` 解析成 dict：值先按 JSON 解，解不了当字符串。"""
    out: dict = {}
    for item in items or []:
        name, sep, value = str(item).partition("=")
        name = name.strip()
        if not sep or not name:
            raise FlowError("要写成 名称=值：%r" % item)
        try:
            out[name] = json.loads(value)
        except json.JSONDecodeError:
            out[name] = value
    return out


def _as_number(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return None
    return None


def check_expectations(values: dict, expects: dict, tol: float = 1e-6) -> list[dict]:
    """把运行读回的值和期望值逐条比对。

    数值按绝对+相对容差 `tol * max(1, |期望|)` 比；布尔按 true/false/1/0 比；
    其它按去空白后的字符串比。返回每条断言 `{name, expected, got, ok, detail}`。
    """
    checks: list[dict] = []
    for name, want in expects.items():
        got = values.get(name)
        ok = False
        detail = ""
        if got is None:
            detail = "没读到该输出（--get 没包含它，或名字不存在）"
        elif isinstance(want, bool):
            g = str(got).strip().lower()
            ok = g == ("true" if want else "false") or g == ("1" if want else "0")
            if not ok:
                detail = "布尔不符"
        else:
            wn, gn = _as_number(want), _as_number(got)
            if wn is not None and gn is not None:
                limit = tol * max(1.0, abs(wn))
                ok = abs(gn - wn) <= limit
                if not ok:
                    detail = "差值 %.6g 超过容差 %.6g" % (abs(gn - wn), limit)
            else:
                ok = str(got).strip() == str(want).strip()
                if not ok:
                    detail = "字符串不符"
        checks.append({"name": name, "expected": want, "got": got,
                       "ok": ok, "detail": detail})
    return checks


def build_run_cmd(vi: str, sets: dict | None = None, gets: list[str] | None = None,
                  python: str | None = None) -> list[str]:
    """把「真机跑数值」翻译成 `lv_bridge.py run` 的命令行（纯函数，方便单测）。"""
    cmd = [python or gate_python(), "-X", "utf8", str(BRIDGE), "run",
           "--vi", str(Path(vi).resolve())]
    for name, value in (sets or {}).items():
        cmd += ["--set", "%s=%s" % (name, json.dumps(value, ensure_ascii=False))]
    for name in gets or []:
        cmd += ["--get", str(name)]
    cmd.append("--json")
    return cmd


def run_values(vi_path: str, sets: dict | None = None, gets: list[str] | None = None,
               timeout: int = 300) -> dict:
    """真机跑一遍并读输出值（需要 LabVIEW 已开；要工作区外的解释器，见 `gate_python`）。"""
    p = Path(vi_path)
    if not p.exists():
        raise FlowError("输入不存在: %s" % p)
    res = _run(build_run_cmd(str(p), sets, gets), timeout=timeout)
    body = _json_tail(res["stdout"]) or {}
    values = body.get("values") if isinstance(body.get("values"), dict) else {}
    ok = res["rc"] == 0 and bool(body.get("ok"))
    return {"rc": res["rc"], "ok": ok, "values": values,
            "stdout": res["stdout"], "stderr": res["stderr"]}


def _cmd_run(a) -> int:
    p = Path(a.vi)
    if not p.exists():
        raise FlowError("输入不存在: %s" % p)
    sets = parse_assignments(a.set)
    expects = parse_assignments(a.expect)
    gets = list(a.get or [])
    if not gets:
        info = read_vi(p, with_diagram=False)
        gets = [c["name"] for c in info.get("indicators") or [] if c.get("name")]
    for name in expects:
        if name not in gets:
            gets.append(name)
    rv = run_values(str(p), sets, gets)
    if not rv["ok"]:
        tail = "\n".join(x for x in (rv["stderr"], rv["stdout"]) if x).strip()
        raise FlowError("真机运行失败（rc=%s）：%s"
                        % (rv["rc"], tail[-400:] if tail else "无输出"))
    checks = check_expectations(rv["values"], expects, a.tol)
    passed = all(c["ok"] for c in checks)
    rec = {"action": "run", "vi": str(p.resolve()), "sets": sets, "gets": gets,
           "values": rv["values"], "expect": checks, "passed": passed}
    if a.json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    else:
        for k, v in rv["values"].items():
            print("%s=%s" % (k, v))
        for c in checks:
            print("断言 %s：%s（期望 %r，实际 %r）%s"
                  % (c["name"], "OK" if c["ok"] else "FAIL", c["expected"], c["got"],
                     "  " + c["detail"] if c["detail"] else ""))
        if checks:
            print("数值验证：%s" % ("PASS" if passed else "FAIL"))
    return 0 if passed else 4


# ------------------------------------------------------------- 计划（批量改动）
_PLAN_OP_SPECS = {
    # op -> (必填字段, 可选字段)；值为字段类型：int / str / "value"
    "rewire": ({"at": "str", "from": "str"}, {}),
    "wire": ({"from_uid": "int", "to_uid": "int"},
             {"from": "str", "to": "str", "remove_signal": "int", "sig_uid": "int"}),
    "unwire": ({"signal": "int"}, {}),
    "add-prim": ({"key": "str", "in1": "int", "in2": "int", "out1": "int"},
                 {"position": "str", "remove_signal": "int"}),
    "remove-prim": ({"node": "int"}, {}),
    "set-const": ({"const_uid": "int", "value": "value"}, {}),
    "move": ({}, {}),
}


def _plan_int(value, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise FlowError("%s 要写成整数：%r" % (where, value))
    try:
        return int(value)
    except (TypeError, ValueError):
        raise FlowError("%s 要写成整数：%r" % (where, value)) from None


def _plan_text(value, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FlowError("%s 要写成非空字符串：%r" % (where, value))
    return value.strip()


def _normalize_plan_op(raw, index: int) -> dict:
    if not isinstance(raw, dict):
        raise FlowError("计划第 %d 步要是 JSON 对象" % index)
    where = "计划第 %d 步" % index
    action = raw.get("op")
    if not isinstance(action, str) or action not in _PLAN_OP_SPECS:
        raise FlowError("%s 的 op 取值必须是 %s 之一：%r"
                        % (where, " / ".join(_PLAN_OP_SPECS), action))
    required, optional = _PLAN_OP_SPECS[action]
    allowed = {"op", *required, *optional}
    if action == "set-const":
        allowed.add("dco_uid")          # 兼容 read 输出里的字段名
    unknown = set(raw) - allowed
    if unknown:
        raise FlowError("%s（%s）有未知字段：%s" % (where, action, ", ".join(sorted(unknown))))
    out = {"op": action}
    if action == "set-const" and "const_uid" not in raw and "dco_uid" in raw:
        raw = dict(raw, const_uid=raw.get("dco_uid"))
        unknown = set(raw) - allowed - {"dco_uid"}
        if unknown:
            raise FlowError("%s（%s）有未知字段：%s" % (where, action, ", ".join(sorted(unknown))))
    if action == "wire":
        for uid_key, spec_key in (("from_uid", "from"), ("to_uid", "to")):
            has_uid = raw.get(uid_key) is not None
            has_spec = raw.get(spec_key) is not None
            if has_uid and has_spec:
                raise FlowError("%s（wire）的 %s 与 %s 只能写一个" % (where, uid_key, spec_key))
            if not has_uid and not has_spec:
                raise FlowError("%s（wire）缺 %s（也可以写 %s）" % (where, uid_key, spec_key))
            if has_spec:
                out[spec_key] = _plan_text(raw[spec_key], "%s.%s" % (where, spec_key))
            else:
                out[uid_key] = _plan_int(raw[uid_key], "%s.%s" % (where, uid_key))
        for key in ("remove_signal", "sig_uid"):
            if raw.get(key) is not None:
                out[key] = _plan_int(raw[key], "%s.%s" % (where, key))
        return out
    for key, kind in required.items():
        if key not in raw:
            raise FlowError("%s（%s）缺字段 %s" % (where, action, key))
        if kind == "int":
            out[key] = _plan_int(raw[key], "%s.%s" % (where, key))
        elif kind == "str":
            out[key] = _plan_text(raw[key], "%s.%s" % (where, key))
        else:  # "value"
            value = raw[key]
            if isinstance(value, bool):
                out[key] = "true" if value else "false"
            elif isinstance(value, (int, float)):
                out[key] = repr(value)
            elif isinstance(value, str) and value.strip():
                out[key] = value.strip()
            else:
                raise FlowError("%s.value 要写成数字、布尔或非空字符串：%r" % (where, value))
    for key, kind in optional.items():
        if raw.get(key) is None:
            continue
        if kind == "int":
            out[key] = _plan_int(raw[key], "%s.%s" % (where, key))
        else:
            out[key] = _plan_text(raw[key], "%s.%s" % (where, key))
    return out


def _normalize_plan_run(run) -> dict:
    if not isinstance(run, dict):
        raise FlowError("计划 run 段要是 JSON 对象")
    unknown = set(run) - {"set", "get", "expect", "tol"}
    if unknown:
        raise FlowError("计划 run 段有未知字段：%s" % ", ".join(sorted(unknown)))
    out: dict = {}
    for key in ("set", "expect"):
        val = run.get(key)
        if val is None:
            continue
        if not isinstance(val, dict):
            raise FlowError("计划 run.%s 要是对象（名称→值）" % key)
        out[key] = dict(val)
    if "get" in run:
        gets = run.get("get")
        if not isinstance(gets, (list, tuple)) or not all(isinstance(x, str) for x in gets):
            raise FlowError("计划 run.get 要是字符串数组")
        out["get"] = list(gets)
    if "tol" in run:
        tol = run.get("tol")
        if isinstance(tol, bool) or not isinstance(tol, (int, float)) or tol < 0:
            raise FlowError("计划 run.tol 要是非负数：%r" % (tol,))
        out["tol"] = float(tol)
    return out


def load_plan(source) -> dict:
    """读入并校验改动计划；source 可以是 JSON 路径、已解析的 dict 或 ops 数组。

    归一化返回 ``{"ops": [...], "run": {...} | None}``：op 字段与命令行参数同名
    （snake_case）；``set-const`` 的 ``dco_uid`` 是 ``const_uid`` 的别名。
    """
    if isinstance(source, (str, os.PathLike)):
        p = Path(source)
        if not p.exists():
            raise FlowError("计划文件不存在: %s" % p)
        try:
            source = json.loads(p.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise FlowError("计划文件不是合法 JSON：%s" % exc) from None
    if isinstance(source, list):
        source = {"ops": source}
    if not isinstance(source, dict):
        raise FlowError("计划要是 JSON 对象或数组")
    unknown = set(source) - {"ops", "run"}
    if unknown:
        raise FlowError("计划有未知顶层字段：%s" % ", ".join(sorted(unknown)))
    raw_ops = source.get("ops")
    if not isinstance(raw_ops, list) or not raw_ops:
        raise FlowError("计划缺 ops（非空数组）")
    ops = [_normalize_plan_op(op, i) for i, op in enumerate(raw_ops, 1)]
    run = source.get("run")
    if run is not None:
        run = _normalize_plan_run(run)
    return {"ops": ops, "run": run}


def resolve_plan_op(doc: dict, op: dict, names: dict[int, str] | None = None) -> tuple[str, dict, dict]:
    """在当前框图文档上把一条计划动作解析成 `vi_edit` 的参数。

    只有 ``rewire`` 要按拓扑描述找端子 uid；其余照抄字段。返回 ``(action, kw, resolved)``。
    """
    action = op["op"]
    if action == "rewire":
        at = resolve_endpoint(doc, op["at"], names)
        src = resolve_endpoint(doc, op["from"], names)
        if at["uid"] == src["uid"]:
            raise FlowError("rewire 的 at 与 from 指向同一个端子（uid=%s）" % at["uid"])
        resolved = {"at": {"spec": at["spec"], "uid": at["uid"]},
                    "from": {"spec": src["spec"], "uid": src["uid"]}}
        return action, {"from_uid": src["uid"], "to_uid": at["uid"]}, resolved
    if action == "wire":
        kw: dict = {}
        resolved: dict = {}
        for uid_key, spec_key in (("from_uid", "from"), ("to_uid", "to")):
            if op.get(spec_key) is not None:
                hit = resolve_endpoint(doc, op[spec_key], names)
                kw[uid_key] = hit["uid"]
                resolved[spec_key] = {"spec": hit["spec"], "uid": hit["uid"]}
            else:
                kw[uid_key] = op[uid_key]
        for key in ("remove_signal", "sig_uid"):
            if op.get(key) is not None:
                kw[key] = op[key]
        return action, kw, resolved
    if action == "unwire":
        return action, {"signal": op["signal"]}, {}
    if action == "add-prim":
        kw = {"key": op["key"], "in1": op["in1"], "in2": op["in2"], "out1": op["out1"]}
        for key in ("position", "remove_signal"):
            if op.get(key) is not None:
                kw[key] = op[key]
        return action, kw, {}
    if action == "remove-prim":
        return action, {"node": op["node"]}, {}
    if action == "set-const":
        return action, {"dco_uid": op["const_uid"], "value": op["value"]}, {}
    return "move", {}, {}


def apply_plan(vi: str, out: str, plan: dict, verify_after: bool = False) -> dict:
    """按归一化计划串行改动：每步读 → 解 → 改 → 读回，最后合并一份 before/after 记录。

    中间文件放在输出目录下的临时目录里，最后一步原子替换到 ``out``；失败时清理临时目录。
    """
    src = Path(vi).resolve()
    dst = Path(out).resolve()
    if not src.exists():
        raise FlowError("输入不存在: %s" % src)
    if src == dst:
        raise FlowError("--out 不能等于 --vi（保留原件，另存输出）")
    dst.parent.mkdir(parents=True, exist_ok=True)
    before = read_vi(src)
    prev = before
    current = src
    steps: list[dict] = []
    ops = plan.get("ops") or []
    tmpdir = Path(tempfile.mkdtemp(prefix="vi_flow_", dir=str(dst.parent)))
    try:
        for idx, op in enumerate(ops, 1):
            action, kw, resolved = resolve_plan_op(prev.get("_diagram_doc") or {}, op,
                                                   terminal_names(prev))
            # 最后一步直接写到 out：VI 内部名字跟着最后这一步的路径走，中间步才用临时名
            step_out = dst if idx == len(ops) else tmpdir / ("step%d.vi" % idx)
            edit = apply_edit(action, str(current), str(step_out), **kw)
            after = read_vi(step_out)
            step = {"index": idx, "action": action, "op": op, "edit": edit,
                    "after": _public(after),
                    "diff": diff_diagram(prev.get("_diagram_doc"), after.get("_diagram_doc")),
                    "control_changes": diff_controls(prev, after),
                    "const_changes": diff_constants(prev, after)}
            if resolved:
                step["resolved"] = resolved
            steps.append(step)
            prev = after
            current = step_out
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    final = read_vi(dst)
    record = {"action": "apply", "vi": str(src), "out": str(dst), "plan": plan,
              "before": _public(before), "after": _public(final), "steps": steps,
              "control_changes": diff_controls(before, final),
              "const_changes": diff_constants(before, final),
              "diff": diff_diagram(before.get("_diagram_doc"), final.get("_diagram_doc"))}
    if verify_after:
        record["verify"] = verify(str(dst))
    rp = plan.get("run")
    gate_ok = not verify_after or bool((record.get("verify") or {}).get("passed"))
    if rp and gate_ok:
        expects = rp.get("expect") or {}
        gets = list(rp.get("get") or [])
        for name in expects:
            if name not in gets:
                gets.append(name)
        if not gets:
            gets = [c["name"] for c in final.get("indicators") or [] if c.get("name")]
        rv = run_values(str(dst), rp.get("set") or {}, gets)
        if not rv["ok"]:
            tail = "\n".join(x for x in (rv["stderr"], rv["stdout"]) if x).strip()
            raise FlowError("真机运行失败（rc=%s）：%s"
                            % (rv["rc"], tail[-400:] if tail else "无输出"))
        checks = check_expectations(rv["values"], expects, rp.get("tol") if rp.get("tol") is not None
                                    else 1e-6)
        record["run"] = {"sets": rp.get("set") or {}, "gets": gets, "values": rv["values"],
                         "expect": checks, "passed": all(c["ok"] for c in checks)}
    return record


def _cmd_apply(a) -> int:
    plan = load_plan(a.plan)
    record = apply_plan(a.vi, a.out, plan, verify_after=a.verify)
    rc = 0
    v = record.get("verify")
    if v is not None and not v.get("passed"):
        rc = 3
    r = record.get("run")
    if r is not None and not r.get("passed") and rc == 0:
        rc = 4
    if a.json:
        print(json.dumps(record, ensure_ascii=False, indent=2))
    else:
        print(render_apply(record))
    return rc


# ------------------------------------------------------------- 输出
def render(record: dict) -> str:
    lines = []
    before, after = record.get("before") or {}, record.get("after") or {}
    lines.append("读 %s：控件 %s / 指示器 %s / 端子 %s / 子VI %s"
                 % (before.get("name"), before["counts"]["controls"],
                    before["counts"]["indicators"], before["counts"]["terminals"],
                    before["counts"]["subvi_refs"]))
    if record.get("action") == "remove-prim" and record.get("node") is not None:
        lines.append("remove-prim  node=%s" % record["node"])
    rz = record.get("resolved") or {}
    if rz and "at" in rz:
        lines.append("改接 %s (uid=%s) ← %s (uid=%s)"
                     % (rz["at"]["spec"], rz["at"]["uid"],
                        rz["from"]["spec"], rz["from"]["uid"]))
    elif rz:
        src = rz.get("from")
        dst = rz.get("to")
        lines.append("接线 %s → %s"
                     % ("%s (uid=%s)" % (src["spec"], src["uid"]) if src else "?",
                        "%s (uid=%s)" % (dst["spec"], dst["uid"]) if dst else "?"))
    ed = record.get("edit") or {}
    if ed:
        lines.append("改 %s：rc=%s  %s"
                     % (record.get("action"), ed.get("rc"),
                        " ".join(Path(a).name if i < 2 else a
                                 for i, a in enumerate(ed.get("cmd") or []))))
    if after:
        lines.append("读回 %s：控件 %s / 指示器 %s / 端子 %s / 子VI %s"
                     % (after.get("name"), after["counts"]["controls"],
                        after["counts"]["indicators"], after["counts"]["terminals"],
                        after["counts"]["subvi_refs"]))
        changes = record.get("control_changes") or []
        lines.append("前面板变化：%s" % ("无" if not changes else "%d 处" % len(changes)))
        for c in changes:
            if c["change"] == "modified":
                lines.append("  ~ uid=%s %s" % (c["uid"], c.get("fields")))
            else:
                lines.append("  %s uid=%s %s" % (c["change"], c["uid"], c.get("name")))
        cchanges = record.get("const_changes") or []
        if cchanges:
            lines.append("常量变化：%d 处" % len(cchanges))
            for cc in cchanges:
                if cc["change"] == "modified":
                    lines.append("  ~ dco uid=%s  %r → %r"
                                 % (cc["dco_uid"], cc["before"], cc["after"]))
                elif cc["change"] == "added":
                    lines.append("  + dco uid=%s = %r" % (cc["dco_uid"], cc.get("value")))
                else:
                    lines.append("  - dco uid=%s" % cc["dco_uid"])
        d = record.get("diff") or {}
        if d.get("comparable"):
            lines.append("连线：新增 %d / 删除 %d / 保留 %d"
                         % (len(d["links_added"]), len(d["links_removed"]),
                            d.get("links_unchanged") or 0))
            for x in d["links_added"]:
                lines.append("  + %s" % x["signature"])
            for x in d["links_removed"]:
                lines.append("  - %s" % x["signature"])
            if d["nodes_added"] or d["nodes_removed"]:
                lines.append("节点：+%s / -%s"
                             % (",".join(d["nodes_added"]) or "无",
                                ",".join(d["nodes_removed"]) or "无"))
    v = record.get("verify")
    if v:
        lines.append("门禁：%s（rc=%s）" % ("LOAD_OK" if v.get("passed") else "未过", v.get("rc")))
        if not v.get("passed") and v.get("stderr"):
            lines.append("  %s" % v["stderr"].splitlines()[-1][:200])
    return "\n".join(lines)


def _plan_op_brief(step: dict) -> str:
    rz = step.get("resolved") or {}
    op = step.get("op") or {}
    action = step.get("action")
    if rz and "at" in rz:
        return ("%s  %s(uid=%s) ← %s(uid=%s)"
                % (action, rz["at"]["spec"], rz["at"]["uid"],
                   rz["from"]["spec"], rz["from"]["uid"]))
    if rz:
        src = rz.get("from") or {"spec": op.get("from_uid"), "uid": op.get("from_uid")}
        dst = rz.get("to") or {"spec": op.get("to_uid"), "uid": op.get("to_uid")}
        return ("%s  %s(uid=%s) → %s(uid=%s)"
                % (action, src["spec"], src["uid"], dst["spec"], dst["uid"]))
    if action == "set-const":
        return "set-const  dco uid=%s = %s" % (op.get("const_uid"), op.get("value"))
    if action == "wire":
        extra = "".join(" %s=%s" % (k, op[k]) for k in ("remove_signal", "sig_uid")
                        if op.get(k) is not None)
        return "wire  %s → %s%s" % (op.get("from_uid"), op.get("to_uid"), extra)
    if action == "unwire":
        return "unwire  signal=%s" % op.get("signal")
    if action == "add-prim":
        return "add-prim  key=%s in1=%s in2=%s out1=%s" % (
            op.get("key"), op.get("in1"), op.get("in2"), op.get("out1"))
    if action == "remove-prim":
        return "remove-prim  node=%s" % op.get("node")
    return str(action)


def render_apply(record: dict) -> str:
    steps = record.get("steps") or []
    lines = ["按计划改 %s（%d 步）→ %s"
             % (Path(record.get("vi") or "?").name, len(steps),
                Path(record.get("out") or "?").name)]
    for st in steps:
        lines.append("  %d) %s" % (st.get("index"), _plan_op_brief(st)))
    lines.append(render(record))
    r = record.get("run")
    if r:
        lines.append("数值验证：%s" % ("PASS" if r.get("passed") else "FAIL"))
        for k, v in (r.get("values") or {}).items():
            lines.append("  %s=%s" % (k, v))
        for c in r.get("expect") or []:
            lines.append("  断言 %s：%s（期望 %r，实际 %r）%s"
                         % (c["name"], "OK" if c["ok"] else "FAIL", c["expected"],
                            c["got"], "  " + c["detail"] if c["detail"] else ""))
    return "\n".join(lines)


def _warn_if_confined() -> None:
    """仓库内的解释器碰不到 LabVIEW 的 COM（沙箱连着子进程一起盒住）。

    `os.execv` 换解释器没用 —— 受限的是进程本身，只能由工作区外的父进程（比如终端的
    pwsh）重新起一份。所以这里只提醒，不假装能绕过。
    """
    if not _interpreter_in_repo():
        return
    try:
        py = gate_python()
    except FlowError:
        py = "<工作区外的 python.exe>"
    print("提示：当前解释器在仓库内，LabVIEW COM 用不了（改/验会失败）；"
          "请改用：\n  & \"%s\" -X utf8 %s ..." % (py, Path(__file__).name),
          file=sys.stderr)


def main(argv=None) -> int:
    _ensure_utf8_stdout()
    if argv is None:
        _warn_if_confined()
    ap = argparse.ArgumentParser(description="读 → 改 → 验：VI 改动的单条流水线")
    sub = ap.add_subparsers(dest="action", required=True)

    pr = sub.add_parser("prims", help="列原语目录（key / 语义名 / 语法 / 是否已验证）")
    pr.add_argument("--search", default=None, help="按语义名子串过滤（如 add）")
    pr.add_argument("--json", action="store_true")

    rd = sub.add_parser("read", help="只读：前面板 + 连接器 + 框图拓扑")
    rd.add_argument("--vi", required=True)
    rd.add_argument("--diagram", action="store_true", help="附完整框图拓扑（节点/连线/子VI）")
    rd.add_argument("--json", action="store_true")

    w = sub.add_parser("wire", help="接一根线（可同时删掉旧信号；端点可写拓扑描述）")
    w.add_argument("--vi", required=True)
    w.add_argument("--from-uid", type=int, default=None)
    w.add_argument("--to-uid", type=int, default=None)
    w.add_argument("--from", dest="source", default=None,
                   help="起点拓扑描述（例：prim#297.out / 输入A），与 --from-uid 二选一")
    w.add_argument("--to", dest="target", default=None,
                   help="终点拓扑描述，与 --to-uid 二选一")
    w.add_argument("--remove-signal", type=int, default=None)
    w.add_argument("--sig-uid", type=int, default=None)
    w.add_argument("--out", required=True)
    w.add_argument("--verify", action="store_true")
    w.add_argument("--json", action="store_true")
    w.add_argument("--dry-run", action="store_true", help="只解析端点描述并打印，不改文件")

    u = sub.add_parser("unwire", help="删一根线")
    u.add_argument("--vi", required=True)
    u.add_argument("--signal", required=True, type=int)
    u.add_argument("--out", required=True)
    u.add_argument("--verify", action="store_true")
    u.add_argument("--json", action="store_true")

    rw = sub.add_parser("rewire", help="按拓扑描述改接一根线（摘旧源 → 接新源）")
    rw.add_argument("--vi", required=True)
    rw.add_argument("--at", required=True,
                    help="要改接的端子（例：prim#304.in2 / 输入B）")
    rw.add_argument("--from", dest="source", required=True,
                    help="新源（例：prim#297.out / 输入A）")
    rw.add_argument("--out", required=True)
    rw.add_argument("--verify", action="store_true")
    rw.add_argument("--json", action="store_true")
    rw.add_argument("--dry-run", action="store_true", help="只解析描述并打印，不改文件")

    a2 = sub.add_parser("add-prim", help="插一个原语（加/减/乘…）")
    a2.add_argument("--vi", required=True)
    a2.add_argument("--key", required=True,
                    help="原语 key（如 1050_103）或语义名（Add / Multiply，见 prims 子命令）")
    a2.add_argument("--in1", required=True, type=int)
    a2.add_argument("--in2", required=True, type=int)
    a2.add_argument("--out1", required=True, type=int)
    a2.add_argument("--position", default=None, help="放置坐标 x,y")
    a2.add_argument("--remove-signal", type=int, default=None)
    a2.add_argument("--out", required=True)
    a2.add_argument("--verify", action="store_true")
    a2.add_argument("--json", action="store_true")

    rm = sub.add_parser("remove-prim", help="删一个原语节点（连同它的端子连线）")
    rm.add_argument("--vi", required=True)
    rm.add_argument("--node", required=True, type=int,
                    help="要删的 prim 节点 uid（read/diff 里的 prim#<uid>）")
    rm.add_argument("--out", required=True)
    rm.add_argument("--verify", action="store_true")
    rm.add_argument("--json", action="store_true")

    mv = sub.add_parser("move", help="规整后另存（不改拓扑）")
    mv.add_argument("--vi", required=True)
    mv.add_argument("--out", required=True)
    mv.add_argument("--verify", action="store_true")
    mv.add_argument("--json", action="store_true")

    sc = sub.add_parser("set-const", help="改一个常量值（dco uid 见 read 的常量列表）")
    sc.add_argument("--vi", required=True)
    sc.add_argument("--const-uid", required=True, type=int, dest="const_uid",
                    help="常量的 dco uid")
    sc.add_argument("--value", required=True, help="新值：数字、true/false 或字符串")
    sc.add_argument("--out", required=True)
    sc.add_argument("--verify", action="store_true")
    sc.add_argument("--json", action="store_true")

    rn = sub.add_parser("run", help="真机跑一遍并读值（可断言期望值）")
    rn.add_argument("--vi", required=True)
    rn.add_argument("--set", action="append", default=[], metavar="名称=值",
                    help="设输入控件（值按 JSON 解，解不了当字符串）")
    rn.add_argument("--get", action="append", default=[], metavar="名称",
                    help="要读的输出名（省略时读全部指示器）")
    rn.add_argument("--expect", action="append", default=[], metavar="名称=值",
                    help="断言某个输出等于该值（数值按 --tol 容差比）")
    rn.add_argument("--tol", type=float, default=1e-6, help="数值比较容差（默认 1e-6）")
    rn.add_argument("--json", action="store_true")

    ap2 = sub.add_parser("apply", help="按计划批量改（多步串行，一次落盘 + 可选门禁/数值断言）")
    ap2.add_argument("--vi", required=True)
    ap2.add_argument("--plan", required=True, help="计划 JSON 路径")
    ap2.add_argument("--out", required=True)
    ap2.add_argument("--verify", action="store_true")
    ap2.add_argument("--json", action="store_true")

    a = ap.parse_args(argv)
    try:
        if a.action == "prims":
            table = _vi_ir().load_prim_names()
            q = (a.search or "").strip().casefold()
            rows = sorted(((k, v) for k, v in table.items()
                           if not q or q in str(v.get("name") or "").casefold()),
                          key=lambda kv: (str(kv[1].get("name") or "").casefold(), kv[0]))
            if a.json:
                print(json.dumps({"count": len(rows),
                                  "prims": [{"key": k, **v} for k, v in rows]},
                                 ensure_ascii=False, indent=2))
            else:
                print("原语目录 %d 条（key / 名 / 语法 / 状态）" % len(rows))
                for k, v in rows:
                    print("  %-8s %-26s %-18s %s"
                          % (k, v.get("name") or "", v.get("syntax") or "",
                             "verified" if v.get("verified") else "unverified"))
            return 0
        if a.action == "apply":
            return _cmd_apply(a)
        if a.action == "run":
            return _cmd_run(a)
        if a.action == "read":
            rec = read_vi(a.vi)
            if a.json:
                print(json.dumps(_public(rec), ensure_ascii=False, indent=2))
            else:
                print(render({"before": _public(rec)}))
                for c in rec["controls"]:
                    print("  控件 uid=%-4s %-12s %-10s 端子=%-5s%s"
                          % (c["uid"], c["type"], c["name"], c.get("terminal_uid") or "-",
                             "" if not c.get("type_desc") else "  <%s>" % c["type_desc"]))
                for i in rec["indicators"]:
                    print("  指示器 uid=%-4s %-12s %-10s 端子=%-5s%s"
                          % (i["uid"], i["type"], i["name"], i.get("terminal_uid") or "-",
                             "" if not i.get("type_desc") else "  <%s>" % i["type_desc"]))
                for c in rec.get("constants") or []:
                    print("  常量 dco uid=%-4s %s = %r  [%s]"
                          % (c.get("dco_uid"), c.get("kind") or "?",
                             c.get("value"), c.get("owner")))
                for s in (rec.get("diagram") or {}).get("subvi_calls") or []:
                    print("  子VI %s -> %s" % (s["node_uid"], s["target"]))
                if a.diagram:
                    print()
                    print(_vi_ir().render_diagram_summary(rec["_diagram_doc"]))
            return 0

        resolved = None
        if a.action == "rewire":
            before = read_vi(a.vi)
            doc = before.get("_diagram_doc") or {}
            names = terminal_names(before)
            at = resolve_endpoint(doc, a.at, names)
            src = resolve_endpoint(doc, a.source, names)
            if at["uid"] == src["uid"]:
                raise FlowError("--at 与 --from 指向同一个端子（uid=%s）" % at["uid"])
            resolved = {"at": {"spec": at["spec"], "uid": at["uid"]},
                        "from": {"spec": src["spec"], "uid": src["uid"]}}
            if a.dry_run:
                if a.json:
                    print(json.dumps({"vi": str(Path(a.vi)), "resolved": resolved},
                                     ensure_ascii=False, indent=2))
                else:
                    print("改接计划：%s (uid=%s) ← %s (uid=%s)"
                          % (at["spec"], at["uid"], src["spec"], src["uid"]))
                return 0
            kw = {"from_uid": src["uid"], "to_uid": at["uid"]}
        elif a.action == "wire":
            if a.source is not None and a.from_uid is not None:
                raise FlowError("wire 的 --from 与 --from-uid 只能给一个")
            if a.target is not None and a.to_uid is not None:
                raise FlowError("wire 的 --to 与 --to-uid 只能给一个")
            if a.source is None and a.from_uid is None:
                raise FlowError("wire 缺起点：写 --from 或 --from-uid")
            if a.target is None and a.to_uid is None:
                raise FlowError("wire 缺终点：写 --to 或 --to-uid")
            before = read_vi(a.vi)
            doc = before.get("_diagram_doc") or {}
            names = terminal_names(before)
            served = {}
            from_uid, to_uid = a.from_uid, a.to_uid
            if a.source is not None:
                hit = resolve_endpoint(doc, a.source, names)
                from_uid = hit["uid"]
                served["from"] = {"spec": hit["spec"], "uid": hit["uid"]}
            if a.target is not None:
                hit = resolve_endpoint(doc, a.target, names)
                to_uid = hit["uid"]
                served["to"] = {"spec": hit["spec"], "uid": hit["uid"]}
            if from_uid == to_uid:
                raise FlowError("起点与终点是同一个端子（uid=%s）" % from_uid)
            if served:
                resolved = served
            if a.dry_run:
                src_txt = ("%s (uid=%s)" % (served["from"]["spec"], served["from"]["uid"])
                           if "from" in served else str(from_uid))
                dst_txt = ("%s (uid=%s)" % (served["to"]["spec"], served["to"]["uid"])
                           if "to" in served else str(to_uid))
                if a.json:
                    print(json.dumps({"vi": str(Path(a.vi)), "resolved": served,
                                      "from_uid": from_uid, "to_uid": to_uid},
                                     ensure_ascii=False, indent=2))
                else:
                    print("接线计划：%s → %s" % (src_txt, dst_txt))
                return 0
            kw = {"from_uid": from_uid, "to_uid": to_uid}
            for key in ("remove_signal", "sig_uid"):
                if getattr(a, key, None) is not None:
                    kw[key] = getattr(a, key)
        else:
            if a.action == "set-const":
                kw = {"dco_uid": a.const_uid, "value": a.value}
            else:
                kw = {}
                for key in ("from_uid", "to_uid", "remove_signal", "sig_uid", "signal",
                            "key", "in1", "in2", "out1", "position", "node"):
                    if hasattr(a, key):
                        kw[key] = getattr(a, key)
            before = read_vi(a.vi)

        edit = apply_edit(a.action, a.vi, a.out, **kw)
        after = read_vi(a.out) if Path(a.out).exists() else None
        record = {
            "action": a.action,
            "before": _public(before),
            "edit": edit,
            "after": _public(after) if after else None,
            "control_changes": diff_controls(before, after) if after else [],
            "const_changes": diff_constants(before, after) if after else [],
            "diff": diff_diagram(before.get("_diagram_doc"), after.get("_diagram_doc")) if after else
            {"comparable": False},
        }
        if resolved:
            record["resolved"] = resolved
        if a.action == "remove-prim":
            record["node"] = a.node
        rc = 0
        if a.verify:
            record["verify"] = verify(a.out)
            rc = 0 if record["verify"]["passed"] else 3
        if a.json:
            print(json.dumps(record, ensure_ascii=False, indent=2))
        else:
            print(render(record))
        return rc
    except FlowError as exc:
        print("FLOW_FAIL %s" % exc, file=sys.stderr)
        return 2
    except subprocess.TimeoutExpired:
        print("FLOW_FAIL 子进程超时", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
