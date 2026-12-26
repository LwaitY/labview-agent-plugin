#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""North Star 离线编排器（D-015 版）：中文需求 → labview-plan/v1 计划 JSON → 真跑 plan_validate 校验。

设计约束（docs/DECISIONS.md D-015）：
- ``labview-plan/v1``（``tools/plan_validate.py``）是唯一规范；本文件是**计划生成端**，只负责适配。
- 意图映射是确定性关键词表：无 LLM、无网络，同一需求必得同一 JSON。
- 组件只从 ``components/registry.json`` 选，绝不编造；缺失能力只写进 ``missing[]``。
- ``args``/``values`` 由生成端补齐：能确定的给 registry 默认值或需求解析出的常量，
  不能确定的显式 ``null`` 并写入 ``missing[]``（kind=args，"需人工给参"）。
- 计划**永远不给自己发 PASS**：最终裁决权在 ``plan_validate.py`` 与真机。
- ``blocked`` 是合法 verdict（D-015 §2）：本文件会输出它，由 registry 证明阻塞理由。

CLI 退出码：0 = 计划就绪且校验通过；1 = 有阻塞（blocked）；2 = 用法/需求无法理解；
78 = 需 LabVIEW 但本机不可用；4 = 校验器判定计划不合法（如实上报，不绕过）。

用法::

    python -X utf8 tools/northstar_orchestrate.py --req "读 10 次电压求平均并保存成 CSV"
    python -X utf8 tools/northstar_orchestrate.py --req "等待 100 毫秒" --json
    python -X utf8 tools/northstar_orchestrate.py --selftest
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GEN_SCRIPTS = REPO / "gen" / "scripts"
DEFAULT_REGISTRY = REPO / "components" / "registry.json"
SCHEMA_VERSION = 1

# rich（内部）verdict —— 与 labview-plan/v1 的规范词表分开，输出时映射
VERDICT_BLOCKED_LV = "BLOCKED_LV"
VERDICT_BLOCKED_COMPONENTS = "BLOCKED_COMPONENTS"
VERDICT_NEEDS_G2 = "NEEDS_G2_VERIFY"
VERDICT_NOT_UNDERSTOOD = "NOT_UNDERSTOOD"
VERDICTS = (
    VERDICT_BLOCKED_LV,
    VERDICT_BLOCKED_COMPONENTS,
    VERDICT_NEEDS_G2,
    VERDICT_NOT_UNDERSTOOD,
)
VERDICT_EXIT = {
    VERDICT_BLOCKED_LV: 78,
    VERDICT_BLOCKED_COMPONENTS: 1,
    VERDICT_NEEDS_G2: 0,
    VERDICT_NOT_UNDERSTOOD: 2,
}
# D-015 §1/§2 的规范词表映射（blocked 合法，draft 表示计划本身不成形）
CANONICAL_VERDICT = {
    VERDICT_BLOCKED_LV: "needs_human",
    VERDICT_BLOCKED_COMPONENTS: "blocked",
    VERDICT_NEEDS_G2: "plan_only",
    VERDICT_NOT_UNDERSTOOD: "draft",
}

EXIT_OK = 0
EXIT_BLOCKED = 1
EXIT_USAGE = 2
EXIT_VALIDATE = 4
EXIT_NEEDS_LV = 78

INTENT_UNKNOWN = "unknown"

# plan_validate.py 的 PLAN_SCHEMA 允许的顶层键（additionalProperties=false）
ALLOWED_PLAN_KEYS = (
    "schema_version",
    "req",
    "goal",
    "intent",
    "components",
    "wiring",
    "values",
    "tests",
    "missing",
    "verdict",
    "next_actions",
    "verified",
    "golden",
    "pass",
    "source",
    "req_normalized",
    "lv_required",
    "labview",
    "gates",
    "exit_code",
    "notes",
)
ALLOWED_COMPONENT_KEYS = (
    "id",
    "instance",
    "args",
    "depends_on",
    "verified",
    "golden",
    "role",
    "category",
    "order",
    "gate_status",
    "blockers",
)

NUMERIC_TYPES = {"I32", "U32", "U16", "DBL"}
# rich plan 必须齐备的字段（人读/测试用；canonical 另受 PLAN_SCHEMA 约束）
PLAN_KEYS = (
    "schema_version",
    "req",
    "req_normalized",
    "intent",
    "components",
    "wiring",
    "missing",
    "lv_required",
    "labview",
    "gates",
    "next_actions",
    "verdict",
    "exit_code",
    "notes",
)
# D-031 后 registry 端子是真实 vi.lib donor 形状（如 "file path (dialog if empty)"、
# "bytes to read (1024)"、"timeout (10sec)"、"write buffer (\"*IDN?\")"）。这里不猜 display 名，
# 而是先归一化（去尾部括号默认值、小写、压空格），再用语义别名表匹配。
RE_TRAILING_PAREN = re.compile(r"\s*\(([^()]*)\)\s*$")
RE_BARE_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")

#: 语义键 → 归一化后的 donor 端子名集合（含历史发明名，保持对旧计划/旧测试的兼容）。
TERMINAL_ALIASES = {
    "ms": {"ms"},
    "command": {"command", "command line", "write buffer", "scpi command"},
    "resource": {"resource", "resource name", "visa resource"},
    "path": {"path", "file path", "file path (dialog if empty)"},
    "host": {"host", "hostname", "server"},
    "port": {"port"},
    "payload": {"payload", "standard input"},
    "count": {"count", "bytes to read", "number of characters", "characters to read"},
    "text": {"character string"},
    "timeout": {"timeout", "timeout_ms", "timeout (10sec)"},
    "delimiter": {"delimiter"},
    "format": {"format"},
    "data": {"data", "1d data", "2d data"},
    "stdout": {"standard output", "stdout"},
    "stderr": {"standard error", "stderr"},
    "return_code": {"return code", "exit_code", "bytes_written"},
    "return_count": {"return count", "read return count", "write return count"},
    "session": {"session", "visa refnum", "visa session"},
    "error_in": {"error in"},
    "error_out": {"error out"},
}

#: 归一化名 → 语义键（反向索引）。
TERMINAL_SEMANTIC_BY_NAME = {
    alias: semantic for semantic, aliases in TERMINAL_ALIASES.items() for alias in aliases
 }

#: 由需求常量/缺省填充的输入端语义：连线不走这些端子（否则会与 args 冲突）。
#: 注意 "path" 不在此列：写文件→读文件的 Path 交接是真实数据流（file_handoff）。
WIRING_IGNORE_IN_SEMANTICS = {
    "host",
    "port",
    "command",
    "count",
    "timeout",
    "delimiter",
    "format",
    "ms",
    "payload",
}
#: 不参与数据连线的输出端语义（返回值/计数不需要再喂给别人）。
WIRING_IGNORE_OUT_SEMANTICS = {"return_code", "return_count"}

# 需求里的常量解析（确定性正则，不猜语义）
RE_MS = re.compile(r"(\d+)\s*(?:毫秒|毫s|ms)")
RE_COUNT = re.compile(r"(\d+)\s*(?:次|个)")
RE_ARITH = re.compile(r"(-?\d+)\s*([+\-*/])\s*(-?\d+)")
RE_RESOURCE = re.compile(r"((?:TCPIP|GPIB|ASRL|USB)[0-9A-Za-z:._\-]*)")
RE_PATH = re.compile(r"((?:[A-Za-z]:)?[\w\-./\\]*[\w\-]+\.(?:csv|txt))")
RE_HOST = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3})")
RE_PORT = re.compile(r":(\d{2,5})")


class OrchestrateError(ValueError):
    """编排失败（用法/数据错误）。"""


# ---------------------------------------------------------------- console_out


def _ensure_utf8_stdout():
    try:
        from console_out import configure

        configure()
    except Exception:  # pragma: no cover - console_out 缺失时静默降级
        pass


# ---------------------------------------------------------------- 意图映射

INTENT_SPECS = (
    {
        "name": "expr_eval",
        "label": "单表达式计算（走表达式生成器，不走组件装配）",
        "requires_any": ("四则运算", "表达式", "算一下", "计算一下", "加减乘除"),
        "bonus": ("(", ")", "*", "/", "+", "-"),
        "components": (),
        "missing": (),
        "route": "generator",
        "generator": ("gen/scripts/flow_gen.py", "expr"),
    },
    {
        "name": "measure_to_csv",
        "label": "读仪器 → 求统计 → 存 CSV",
        "requires_any": ("电压", "电流", "测量", "读数", "采集", "仪器", "visa", "scpi"),
        "bonus": ("csv", "保存", "平均", "统计", "次"),
        "components": (
            ("visa.open", "打开仪器会话"),
            ("visa.measure", "读 N 次并返回数组"),
            ("stats.mean", "求平均值"),
            ("file.write_csv", "把读数写成 CSV"),
            ("visa.close", "关闭会话"),
        ),
        "missing": (),
    },
    {
        "name": "python_compute",
        "label": "调 Python 计算",
        "requires_any": ("python", "脚本", "子进程", "命令行", "stdout"),
        "bonus": ("结果", "读回", "stdout"),
        "components": (("python.exec_capture", "执行 Python 并捕获 stdout"),),
        "missing": (),
    },
    {
        "name": "file_text_roundtrip",
        "label": "写文本 → 读文本 → 比对",
        "requires_any": ("文本", "写文件", "读文件", "写入", "读取", "比对", "比较"),
        "bonus": ("文件", "内容", "roundtrip"),
        "components": (
            ("file.write_text", "写文本文件"),
            ("file.read_text", "读回文本"),
        ),
        "missing": (),
    },
    {
        "name": "file_csv",
        "label": "CSV 读写",
        "requires_any": ("csv", "表格"),
        "bonus": ("读到", "写入", "数据"),
        "components": (
            ("file.write_csv", "写 CSV"),
            ("file.read_csv", "读 CSV"),
        ),
        "missing": (),
    },
    {
        "name": "tcp_query",
        "label": "TCP 收发",
        "requires_any": ("tcp", "socket", "网络", "端口"),
        "bonus": ("发送", "接收", "响应"),
        "components": (("net.tcp_send_recv", "TCP 发送并接收响应"),),
        "missing": (),
    },
    {
        "name": "wait_ms",
        "label": "等待/延时",
        "requires_any": ("等待", "延时", "休眠"),
        "bonus": ("毫秒", "等待后"),
        "components": (("util.wait_ms", "等待指定毫秒"),),
        "missing": (),
    },
    {
        "name": "elapsed",
        "label": "计时/耗时",
        "requires_any": ("耗时", "计时", "用时", "多久"),
        "bonus": ("测量", "记录"),
        "components": (("util.elapsed_ms", "计算耗时（毫秒）"),),
        "missing": (),
    },
)


def normalize_req(req):
    """全角/空白归一：只做确定性文本规整，不做语义猜测。"""
    text = str(req or "")
    for src, dst in (("，", " "), ("、", " "), ("；", " "), ("。", " "), ("：", ":")):
        text = text.replace(src, dst)
    return " ".join(text.split())


def detect_intent(normalized):
    """返回 (spec | None, info)。打分：requires_any 必中至少一个，bonus 每个 +2。"""
    lowered = normalized.lower()
    best = None
    best_score = 0
    best_info = None
    table = []
    for spec in INTENT_SPECS:
        matched_required = [kw for kw in spec["requires_any"] if kw.lower() in lowered]
        if not matched_required:
            continue
        matched_bonus = [kw for kw in spec["bonus"] if kw.lower() in lowered]
        score = len(matched_required) + 2 * len(matched_bonus)
        table.append((spec["name"], score))
        if score > best_score:
            best = spec
            best_score = score
            best_info = (matched_required, matched_bonus)
    candidates = sorted(table, key=lambda item: (-item[1], item[0]))
    if best is None:
        return None, {
            "score": 0,
            "matched_required": [],
            "matched_bonus": [],
            "candidates": candidates,
        }
    matched_required, matched_bonus = best_info
    return best, {
        "score": best_score,
        "matched_required": matched_required,
        "matched_bonus": matched_bonus,
        "candidates": candidates,
    }


# ---------------------------------------------------------------- 组件 / 门禁


def _load_components_module():
    """加载 gen/scripts/components.py。

    注意：仓库根也有 ``components/`` 目录（registry 与 VI 产物），裸 ``import components``
    会命中那个命名空间包而不是 gen/scripts 下的模块；所以这里按文件路径显式加载。
    """
    import importlib.util

    path = GEN_SCRIPTS / "components.py"
    if not path.is_file():
        raise OrchestrateError(f"缺少组件门禁模块：{path}")
    if str(GEN_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(GEN_SCRIPTS))
    spec = importlib.util.spec_from_file_location("lv_components", path)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise OrchestrateError(f"无法加载组件门禁模块：{path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise OrchestrateError(f"组件门禁模块导入失败：{exc}") from exc
    if not hasattr(module, "load_registry") or not hasattr(module, "gate"):  # pragma: no cover
        raise OrchestrateError(f"组件门禁模块接口不完整：{path}")
    return module


def load_registry(path=None, components_mod=None):
    dmod = components_mod or _load_components_module()
    target = Path(path) if path else DEFAULT_REGISTRY
    if not target.is_file():
        raise OrchestrateError(f"registry 不存在：{target}")
    try:
        return dmod.load_registry(str(target))
    except Exception as exc:
        raise OrchestrateError(f"registry 读取失败：{exc}") from exc


def detect_labview_running(override=None):
    """零 COM 探测：--labview-running/--no-labview > LV_ORCH_LABVIEW > tasklist。"""
    if override is not None:
        return bool(override), "explicit"
    env = os.environ.get("LV_ORCH_LABVIEW")
    if env in ("0", "1"):
        return env == "1", "env"
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq LabVIEW.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return ("LabVIEW.exe" in (proc.stdout or "")), "tasklist"
    except Exception:
        return False, "probe_failed"


def _gate_one(gate_fn, registry, cid):
    try:
        return gate_fn(registry, cid)
    except Exception as exc:  # 门禁异常一律当阻塞，绝不当通过
        return {
            "component": cid,
            "ok": False,
            "problems": [f"GATE_ERROR：{exc}"],
            "issues": [],
            "verified": False,
            "golden": None,
        }


# ---------------------------------------------------------------- 常量解析（args 用）


def parse_spec_literals(normalized, spec):
    """从需求里提取能确定的常量；解析不到就是 None（交给 missing 让人补）。"""
    literals = {
        "ms": None,
        "command": None,
        "resource": None,
        "path": None,
        "host": None,
        "port": None,
        "scpi_query": None,
        "payload": None,
        "count": None,
        "text": None,
    }
    name = spec["name"] if spec else ""
    match = RE_MS.search(normalized)
    if match:
        literals["ms"] = int(match.group(1))
    if name == "python_compute":
        match = RE_ARITH.search(normalized)
        if match:
            expr = f"{match.group(1)} {match.group(2)} {match.group(3)}"
            literals["command"] = f'python -c "print({expr})"'
    if name == "measure_to_csv":
        if "电压" in normalized:
            literals["scpi_query"] = ":MEAS:VOLT:DC?"
        elif "电流" in normalized:
            literals["scpi_query"] = ":MEAS:CURR:DC?"
    match = RE_RESOURCE.search(normalized)
    if match:
        literals["resource"] = match.group(1)
    match = RE_PATH.search(normalized)
    if match:
        literals["path"] = match.group(1)
    match = RE_HOST.search(normalized)
    if match:
        literals["host"] = match.group(1)
        match = RE_PORT.search(normalized)
        if match:
            literals["port"] = int(match.group(1))
    if name == "tcp_query":
        literals["payload"] = "PING"
    if name == "measure_to_csv":
        match = RE_COUNT.search(normalized)
        if match:
            literals["count"] = int(match.group(1))
        if literals["resource"] is None:
            literals["resource"] = "TCPIP0::127.0.0.1::5099::SOCKET"
        if literals["path"] is None:
            literals["path"] = "gen/verify/northstar/measure_to_csv.csv"
    if name == "file_text_roundtrip":
        literals["text"] = "hello"
        if literals["path"] is None:
            literals["path"] = "gen/tmp/northstar_file_roundtrip.txt"
    return literals


def split_terminal_name(name):
    """把 donor 端子名拆成 (基名, 括号内默认值文本)；"error in (no error)" → ("error in", "no error")。"""
    text = (name or "").strip()
    match = RE_TRAILING_PAREN.search(text)
    if not match:
        return text, None
    return text[: match.start()].strip(), match.group(1).strip()


def normalize_terminal_name(name):
    """归一化：去掉尾部括号默认值、小写、压缩空白。"""
    base, _ = split_terminal_name(name)
    return re.sub(r"\s+", " ", base).strip().lower()


def terminal_semantic(name):
    """把 donor 端子名映射成语义键（path/command/resource/...）；未知返回 None。"""
    return TERMINAL_SEMANTIC_BY_NAME.get(normalize_terminal_name(name))


def terminal_by_semantic(component, semantic):
    """在组件里找该语义的端子（找不到返回 None）。"""
    for term in _node_terminals(component):
        if terminal_semantic(term.get("name")) == semantic:
            return term
    return None


def embedded_numeric_default(name):
    """donor 端子名括号里若只是纯数字（如 "bytes to read (1024)"），返回该数字。"""
    _, inner = split_terminal_name(name)
    if inner is None or not RE_BARE_NUMBER.fullmatch(inner):
        return None
    number = float(inner)
    return int(number) if number.is_integer() else number


def _value_for_terminal(comp_id, term, literals):
    """把语义常量映射到具体端子；返回 (found, value)。按归一化语义匹配，不认 display 名。"""
    semantic = terminal_semantic(term.get("name"))
    if semantic == "ms" and literals["ms"] is not None:
        return True, literals["ms"]
    if semantic == "command":
        if comp_id.startswith("python.") and literals["command"]:
            return True, literals["command"]
        if comp_id == "visa.query" and literals["scpi_query"]:
            return True, literals["scpi_query"]
    if semantic == "resource" and literals["resource"]:
        return True, literals["resource"]
    if semantic == "path" and literals["path"]:
        return True, literals["path"]
    if semantic == "host" and literals["host"]:
        return True, literals["host"]
    if semantic == "port" and literals["port"] is not None:
        return True, literals["port"]
    if semantic == "payload" and literals["payload"]:
        return True, literals["payload"]
    if semantic == "count" and literals.get("count") is not None:
        return True, literals["count"]
    if semantic == "text" and literals.get("text"):
        return True, literals["text"]
    if comp_id == "net.tcp_send_recv" and semantic == "host":
        return True, "127.0.0.1"
    if comp_id == "net.tcp_send_recv" and semantic == "port":
        return True, 5099
    default = embedded_numeric_default(term.get("name"))
    if default is not None:
        return True, default
    return False, None


def _node_terminals(component):
    return list(component.get("terminals") or [])


def _has_terminal(component, name):
    return any(term.get("name") == name for term in _node_terminals(component))


def _type_ok(src_type, dst_type):
    if not src_type or not dst_type:
        return False
    if src_type == dst_type:
        return True
    if src_type in NUMERIC_TYPES and dst_type in NUMERIC_TYPES:
        return True
    return (src_type, dst_type) == ("String", "Path")


# ---------------------------------------------------------------- 连线


def build_wiring(nodes, missing):
    """只产出**真实可校验**的边（error 链 + 同/兼容类型数据线）。

    D-015 之后不再输出 blocked 边：未连上的端子由 args=null + missing 表达。
    返回 [{kind, from:{node,terminal,type}, to:{node,terminal,type}, status, note}]。
    """
    wires = []
    for index in range(len(nodes) - 1):
        prev, cur = nodes[index], nodes[index + 1]
        src = terminal_by_semantic(prev["component"], "error_out")
        dst = terminal_by_semantic(cur["component"], "error_in")
        if src is not None and dst is not None:
            wires.append(
                {
                    "kind": "error_chain",
                    "from": {"node": prev["node"], "terminal": src["name"], "type": src["type"]},
                    "to": {"node": cur["node"], "terminal": dst["name"], "type": dst["type"]},
                    "status": "suggested",
                    "note": "error cluster 顺序串联",
                }
            )
    used_targets = set()
    for index, src_node in enumerate(nodes):
        for src_term in _node_terminals(src_node["component"]):
            src_semantic = terminal_semantic(src_term.get("name"))
            if src_term.get("dir") != "out" or src_semantic in WIRING_IGNORE_OUT_SEMANTICS:
                continue
            if src_semantic == "error_out":
                continue
            for dst_node in nodes[index + 1 :]:
                for dst_term in _node_terminals(dst_node["component"]):
                    dst_semantic = terminal_semantic(dst_term.get("name"))
                    if dst_term.get("dir") != "in" or dst_semantic in WIRING_IGNORE_IN_SEMANTICS:
                        continue
                    if dst_semantic == "error_in":
                        continue
                    # 不建议把字符串数据线接到路径端子：SCPI 响应不是文件名（String→Path 只在显式来源时用）
                    if dst_semantic == "path" and src_term.get("type") != "Path":
                        continue
                    key = f"{dst_node['node']}.{dst_term.get('name')}"
                    if key in used_targets:
                        continue
                    if not _type_ok(src_term.get("type"), dst_term.get("type")):
                        continue
                    used_targets.add(key)
                    wires.append(
                        {
                            "kind": "data",
                            "from": {
                                "node": src_node["node"],
                                "terminal": src_term.get("name"),
                                "type": src_term.get("type"),
                            },
                            "to": {
                                "node": dst_node["node"],
                                "terminal": dst_term.get("name"),
                                "type": dst_term.get("type"),
                            },
                            "status": "suggested",
                            "note": "类型兼容直连（plan_validate 可校验）",
                        }
                    )
    return wires


def _wired_targets(wires):
    targets = set()
    for wire in wires:
        to = wire.get("to") or {}
        if to.get("terminal"):
            targets.add(f"{to['node']}.{to['terminal']}")
    return targets


def fill_args(node, literals, wired_targets):
    """为单个组件补 args；返回 (args, missing_entries)。"""
    args = {}
    missing = []
    comp = node["component"]
    instance = node["node"]
    for term in _node_terminals(comp):
        if term.get("dir") != "in":
            continue
        name = term.get("name")
        if not name or terminal_semantic(name) == "error_in":
            continue
        key = f"{instance}.{name}"
        if key in wired_targets:
            continue
        found, value = _value_for_terminal(node["id"], term, literals)
        if found:
            args[name] = value
            continue
        if "default" in term and term["default"] is not None:
            args[name] = term["default"]
            continue
        if term.get("required"):
            args[name] = None
            missing.append(
                {
                    "kind": "args",
                    "id": key,
                    "in_registry": True,
                    "reason": f"需人工给参：{node['id']}.{name}（需求里没有可确定的常量）",
                }
            )
    return args, missing


# ---------------------------------------------------------------- 计划构建


def _missing_entries(spec, expect_csv):
    entries = []
    for kind, cid, reason in spec["missing"]:
        entries.append({"kind": kind, "id": cid, "in_registry": False, "reason": reason})
    if expect_csv:
        path = Path(expect_csv)
        if not path.is_file():
            entries.append(
                {
                    "kind": "artifact",
                    "id": "expect_csv",
                    "in_registry": False,
                    "path": str(expect_csv),
                    "reason": "给定的期望 CSV 不存在（与 tools/northstar/compare.py 的 --expect 契约对应）",
                }
            )
    return entries


def _next_actions(spec, verdict, labview, registry_ids, expect_csv):
    if verdict == VERDICT_NOT_UNDERSTOOD:
        return [
            "换一种说法再试：把需求写成「动作 + 对象 + 输出」（如：读 10 次电压求平均并保存成 CSV）",
            "可用意图见 tools/northstar_orchestrate.py 的 INTENT_SPECS（7 个）",
        ]
    actions = ["把本计划 JSON 交给 plan_validate.py 校验：python -X utf8 tools\\plan_validate.py <plan.json>"]
    actions.append("让 G2 在 LabVIEW 2025（32 位）里按本计划接线并真跑一遍：python tools\\g2_gate.py")
    if any(cid.startswith("visa.") for cid in registry_ids):
        actions.append("安装 NI-VISA 32 位 Runtime（≥2024 Q3，只需 Runtime 组件），装完复跑 tools\\instr\\visa_probe.py")
        actions.append("离线联调用假仪器：python -X utf8 tools\\instr_cli.py sim --config <yaml>，再用 query 子命令读数")
    if any(cid.startswith("python.") for cid in registry_ids):
        actions.append("B 轴固定用 System Exec 调 gen\\tmp\\.venv\\Scripts\\python.exe，不装 32 位 Python（D-003）")
    if any(cid.startswith("file.") and cid.endswith("_csv") for cid in registry_ids) or expect_csv:
        actions.append("生成参考基线：python -X utf8 tools\\northstar\\ref.py --n 10 --seed 42 --out ref.json")
        if expect_csv:
            actions.append(
                f"对比观测 CSV：python -X utf8 tools\\northstar\\compare.py --csv {expect_csv} --expect ref.json"
            )
        else:
            actions.append("对比观测 CSV：python -X utf8 tools\\northstar\\compare.py --csv <obs.csv> --expect ref.json")
    missing_ids = [
        cid
        for cid in ("visa.measure", "parse.float_list", "stats.mean", "string.compare", "assert.compare")
        if cid in {entry[1] for entry in spec["missing"]}
    ]
    if missing_ids:
        actions.append(f"按 docs\\COMPONENTS_SPEC.md 制作缺失组件并回填 registry（verified/golden）：{', '.join(missing_ids)}")
    actions.append("补齐 missing[] 里 kind=args 的端子后重跑本命令（args 全为非 null 时计划才可能校验通过）")
    if verdict == VERDICT_BLOCKED_LV:
        actions.append("启动 LabVIEW 2025 32 位并勾选「启用 ActiveX」，然后重跑本编排器")
    if verdict == VERDICT_BLOCKED_COMPONENTS and labview.get("running"):
        actions.append("LabVIEW 已在运行，但组件门禁未过：先把组件 VI 做出来 + 真机验证 + 回填 golden")
    actions.append("重跑本命令确认 verdict：python -X utf8 tools\\northstar_orchestrate.py --req \"<本需求>\"")
    return actions


def _notes(spec, labview, info=None):
    notes = [
        "意图映射是确定性关键词表（无 LLM、无网络），同一输入必得同一 JSON。",
        "verdict 永远不是 PASS：最终由 plan_validate.py 与真机决定，本文件只产计划。",
        "components[] 里的 id 全部来自 components/registry.json；missing[] 里的 id 是缺口提议，不是可调用组件。",
        "D-015：labview-plan/v1 是唯一规范，本文件适配它（intent 为字符串、wiring 为端点字符串）。",
    ]
    if info:
        notes.append(
            "intent_detail: score={score} matched_required={mr} matched_bonus={mb} candidates={cand}".format(
                score=info.get("score"),
                mr=info.get("matched_required"),
                mb=info.get("matched_bonus"),
                cand=info.get("candidates"),
            )
        )
    if labview.get("source") == "tasklist":
        notes.append("LabVIEW 是否在跑由 tasklist 进程表判定（零 COM）；探测失败按不可用处理。")
    return notes


def build_plan(
    req,
    *,
    registry=None,
    registry_path=None,
    gate_fn=None,
    labview_running=None,
    expect_csv=None,
    components_mod=None,
):
    """纯函数式编排：同一输入 → 同一 rich plan（不含时间戳、不含随机）。"""
    dmod = components_mod or _load_components_module()
    if registry is None:
        registry = load_registry(registry_path, dmod)
    if gate_fn is None:
        gate_fn = dmod.gate

    normalized = normalize_req(req)
    spec, info = detect_intent(normalized)
    running, source = detect_labview_running(labview_running)
    labview = {"running": running, "source": source}

    plan = {
        "schema_version": SCHEMA_VERSION,
        "req": str(req or ""),
        "req_normalized": normalized,
        "intent": None,
        "components": [],
        "wiring": [],
        "missing": [],
        "unwired": [],
        "lv_required": False,
        "labview": labview,
        "gates": {"total": 0, "passed": 0, "blocked": 0},
        "next_actions": [],
        "verdict": VERDICT_NOT_UNDERSTOOD,
        "exit_code": EXIT_USAGE,
        "notes": [],
    }

    if spec is None:
        plan["intent"] = {
            "name": None,
            "label": None,
            "score": info["score"],
            "matched_required": info["matched_required"],
            "matched_bonus": info["matched_bonus"],
            "candidates": info["candidates"],
        }
        plan["missing"] = [
            {
                "kind": "intent",
                "id": "unknown",
                "in_registry": False,
                "reason": "没有命中任何意图关键词（确定性映射，不做语义猜测）",
            }
        ]
        plan["next_actions"] = _next_actions(spec, VERDICT_NOT_UNDERSTOOD, labview, [], None)
        plan["notes"] = _notes(spec, labview, info)
        return plan

    plan["intent"] = {
        "name": spec["name"],
        "label": spec["label"],
        "score": info["score"],
        "matched_required": info["matched_required"],
        "matched_bonus": info["matched_bonus"],
        "candidates": info["candidates"],
    }
    plan["route"] = spec.get("route", "assembly")
    if plan["route"] == "generator":
        # 单表达式不需要组件装配：直接交给 M0–M2 已有的表达式生成器（同一套生成+验证闭环）
        plan["lv_required"] = True
        plan["verdict"] = VERDICT_NEEDS_G2
        plan["exit_code"] = 1
        plan["missing"] = []
        gen_cmd = "python -X utf8 gen\\scripts\\vibe.py run --req \"%s\"" % plan["req"]
        plan["next_actions"] = [
            {
                "kind": "run",
                "title": "用 vibe.py 一句话流水线生成 VI（不需要组件/门禁）",
                "command": gen_cmd,
                "minutes": 1,
            },
            {
                "kind": "verify",
                "title": "生成后跑真机验证（需 LabVIEW 2025 + ActiveX）",
                "command": "python -X utf8 gen\\scripts\\batch_run.py run",
                "minutes": 2,
            },
        ]
        plan["notes"] = [
            "路由=表达式生成器：该需求由既有 vibe.py/flow_gen 直接生成，不必走组件装配。",
            "生成是离线可做的（pylabview 写盘）；运行与读数比对需要 LabVIEW。",
        ]
        return plan

    plan["lv_required"] = True

    by_id = {comp["id"]: comp for comp in registry.get("components", [])}
    nodes = []
    missing = _missing_entries(spec, expect_csv)
    registry_ids = []
    for index, (cid, role) in enumerate(spec["components"], start=1):
        if cid not in by_id:
            missing.append(
                {
                    "kind": "component",
                    "id": cid,
                    "in_registry": False,
                    "reason": f"计划需要 {cid}（{role}），但 registry 里没有这个 id",
                }
            )
            continue
        comp = by_id[cid]
        decision = _gate_one(gate_fn, registry, cid)
        registry_ids.append(cid)
        plan["components"].append(
            {
                "id": cid,
                "instance": f"n{index}",
                "args": {},
                "role": role,
                "order": index,
                "category": comp.get("category"),
                "gate_status": "pass" if decision["ok"] else "blocked",
                "blockers": decision["problems"],
                "verified": decision["verified"],
                "golden": decision["golden"],
            }
        )
        nodes.append({"node": f"n{index}", "id": cid, "component": comp, "role": role})

    plan["wiring"] = build_wiring(nodes, missing)
    wired = _wired_targets(plan["wiring"])
    literals = parse_spec_literals(normalized, spec)
    for node in nodes:
        args, arg_missing = fill_args(node, literals, wired)
        entry = next(comp for comp in plan["components"] if comp["instance"] == node["node"])
        entry["args"] = args
        missing.extend(arg_missing)
    plan["missing"] = missing
    plan["gates"] = {
        "total": len(plan["components"]),
        "passed": sum(1 for c in plan["components"] if c["gate_status"] == "pass"),
        "blocked": sum(1 for c in plan["components"] if c["gate_status"] == "blocked"),
    }
    unwired = []
    for node in nodes:
        entry = next(comp for comp in plan["components"] if comp["instance"] == node["node"])
        provided = set(entry.get("args") or {})
        for term in _node_terminals(node["component"]):
            name = term.get("name")
            if term.get("dir") != "in" or not name or terminal_semantic(name) == "error_in":
                continue
            if f"{node['node']}.{name}" in wired or name in provided:
                continue
            unwired.append(
                {
                    "node": node["node"],
                    "component": node["id"],
                    "terminal": name,
                    "reason": "该输入端既没有连线、也没有可确定常量/默认值"
                    if term.get("required")
                    else "可选输入端未连",
                }
            )
    plan["unwired"] = unwired

    if missing or plan["gates"]["blocked"]:
        verdict = VERDICT_BLOCKED_COMPONENTS
    elif running:
        verdict = VERDICT_NEEDS_G2
    else:
        verdict = VERDICT_BLOCKED_LV
    plan["verdict"] = verdict
    plan["exit_code"] = VERDICT_EXIT[verdict]
    plan["next_actions"] = _next_actions(spec, verdict, labview, registry_ids, expect_csv)
    plan["notes"] = _notes(spec, labview, info)
    return plan


# ---------------------------------------------------------------- canonical（labview-plan/v1）


def _canonical_missing(entries):
    """把 rich missing 映射成 schema 允许的两种形态（北星对象 / 字符串）。"""
    out = []
    for entry in entries:
        kind = entry.get("kind")
        if kind == "artifact":
            out.append(f"artifact:{entry.get('path')} 不存在（compare.py --expect 契约）")
            continue
        out.append(
            {
                "id": str(entry.get("id")),
                "in_registry": bool(entry.get("in_registry")),
                "kind": str(kind),
                "reason": str(entry.get("reason")),
            }
        )
    return out


def to_canonical_plan(plan):
    """rich plan → labview-plan/v1（唯一规范；plan_validate.py 可校验）。"""
    intent = plan.get("intent") or {}
    canonical = {
        "schema_version": SCHEMA_VERSION,
        "req": plan["req"],
        "req_normalized": plan["req_normalized"],
        "goal": f"把需求编排成可执行计划并由 plan_validate 裁决：{plan['req']}",
        "intent": intent.get("name") or INTENT_UNKNOWN,
        "components": [],
        "wiring": [],
        "missing": _canonical_missing(plan.get("missing") or []),
        "verdict": CANONICAL_VERDICT[plan["verdict"]],
        "next_actions": list(plan.get("next_actions") or []),
        "notes": list(plan.get("notes") or []),
        "source": "tools/northstar_orchestrate.py",
        "lv_required": bool(plan.get("lv_required")),
        "labview": dict(plan.get("labview") or {}),
        "gates": dict(plan.get("gates") or {}),
        "exit_code": int(plan["exit_code"]),
        "verified": False,
        "golden": None,
    }
    for comp in plan.get("components") or []:
        item = {key: comp.get(key) for key in ALLOWED_COMPONENT_KEYS if key in comp}
        canonical["components"].append(item)
    for wire in plan.get("wiring") or []:
        src = wire.get("from") or {}
        dst = wire.get("to") or {}
        if not src.get("terminal") or not dst.get("terminal"):
            continue
        canonical["wiring"].append(
            {
                "from": f"{src['node']}.{src['terminal']}",
                "to": f"{dst['node']}.{dst['terminal']}",
            }
        )
    return canonical


def _load_validator():
    """懒 import plan_validate（不退化为"自己模仿校验"）。"""
    candidates = []
    for name in ("tools.plan_validate", "plan_validate"):
        try:
            module = __import__(name, fromlist=["validate_plan"])
            candidates.append(module)
            break
        except Exception:
            continue
    if not candidates:
        try:
            sys.path.insert(0, str(REPO))
            module = __import__("tools.plan_validate", fromlist=["validate_plan"])
        except Exception as exc:
            raise OrchestrateError(f"无法导入 tools/plan_validate.py：{exc}") from exc
        return module
    return candidates[0]


def validate_plan_dict(plan, registry_path=None):
    """真跑 plan_validate.validate_plan；返回 report（含 exit_code/issues/schema_errors）。"""
    module = _load_validator()
    target = Path(registry_path) if registry_path else DEFAULT_REGISTRY
    registry = module.load_registry(str(target))
    return module.validate_plan(plan, registry, strict=False)


def _issue_codes(report):
    codes = []
    for item in report.get("schema_errors") or []:
        codes.append(str(item.get("code") if isinstance(item, dict) else item))
    for item in report.get("issues") or []:
        code = item.get("code") if isinstance(item, dict) else None
        if code and code not in codes:
            codes.append(str(code))
    return codes


# ---------------------------------------------------------------- 输出


def render_text(plan, validation=None):
    """人读摘要（JSON 仍由 --json 输出 canonical 规范计划）。"""
    lines = []
    intent = plan["intent"] or {}
    lines.append(f"需求: {plan['req']}")
    lines.append(
        f"意图: {intent.get('name') or '未识别'}（{intent.get('label') or '无'}，score={intent.get('score', 0)}）"
    )
    lines.append(
        f"rich_verdict={plan['verdict']}  canonical_verdict={CANONICAL_VERDICT[plan['verdict']]}  "
        f"exit={plan['exit_code']}  LabVIEW在跑={plan['labview']['running']}（{plan['labview']['source']}）"
    )
    comps = plan["components"]
    lines.append(f"组件({len(comps)}):")
    if not comps:
        lines.append("  - （无：组件全缺或需求未识别）")
    for comp in comps:
        blocker = "；".join(comp["blockers"]) if comp["blockers"] else "无"
        lines.append(
            f"  - {comp['instance']} {comp['id']:<24} gate={comp['gate_status']:<7} 角色={comp['role']}"
        )
        args = comp.get("args") or {}
        if args:
            rendered = ", ".join(f"{key}={value!r}" for key, value in sorted(args.items()))
            lines.append(f"      args: {rendered}")
        if comp["gate_status"] != "pass":
            lines.append(f"      阻塞: {blocker}")
    lines.append(f"连线({len(plan['wiring'])}):")
    if not plan["wiring"]:
        lines.append("  - 无")
    for wire in plan["wiring"]:
        src = wire.get("from") or {}
        dst = wire.get("to") or {}
        lines.append(f"  - {wire['kind']}: {src.get('node')}.{src.get('terminal')} -> {dst.get('node')}.{dst.get('terminal')}")
    if plan.get("unwired"):
        lines.append(f"未连输入端({len(plan['unwired'])}):")
        for item in plan["unwired"]:
            lines.append(f"  - {item['node']}.{item['terminal']}（{item['component']}）：{item['reason']}")
    lines.append(f"缺口({len(plan['missing'])}):")
    if not plan["missing"]:
        lines.append("  - 无（能力都在 registry 里）")
    for miss in plan["missing"]:
        lines.append(f"  - [{miss['kind']}] {miss['id']}（in_registry={miss['in_registry']}）：{miss['reason']}")
    lines.append(f"下一步({len(plan['next_actions'])}):")
    for idx, action in enumerate(plan["next_actions"], start=1):
        lines.append(f"  {idx}. {action}")
    if validation is not None:
        codes = _issue_codes(validation)
        lines.append(
            "plan_validate: rc={rc} ok={ok} verdict={verdict} issues={issues}".format(
                rc=validation.get("exit_code"),
                ok=validation.get("ok"),
                verdict=validation.get("verdict"),
                issues=codes or "无",
            )
        )
    return "\n".join(lines)


def plan_json(plan, compact=False):
    if compact:
        return json.dumps(plan, ensure_ascii=False, sort_keys=True)
    return json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True)


# ---------------------------------------------------------------- 自检


def _synthetic_registry(ids):
    comps = []
    for cid in ids:
        category, name = cid.split(".", 1)
        comps.append(
            {
                "id": cid,
                "name_zh": cid,
                "category": category,
                "vi_path": f"components/vi/{category}/{name}.vi",
                "connector": "4x2x2x4",
                "terminals": [
                    {"name": "ms", "dir": "in", "type": "I32", "required": True},
                    {"name": "error in", "dir": "in", "type": "Error Cluster", "required": False},
                    {"name": "error out", "dir": "out", "type": "Error Cluster"},
                ],
                "depends_on": [],
                "lv_version": "25.1f0",
                "golden": f"golden/{name}.bin",
                "examples": [],
                "risks": [],
                "verified": True,
            }
        )
    return {"schema_version": 1, "generated_at": "2026-10-22T00:00:00+08:00", "components": comps}


def _pass_gate(_registry, cid):
    return {"component": cid, "ok": True, "problems": [], "issues": [], "verified": True, "golden": "x"}


def _blocked_gate(_registry, cid):
    return {
        "component": cid,
        "ok": False,
        "problems": ["NOT_VERIFIED：verified=False"],
        "issues": [],
        "verified": False,
        "golden": None,
    }


def run_selftest():
    checks = []

    def check(name, cond, detail=""):
        checks.append({"name": name, "ok": bool(cond), "detail": detail})
        mark = "PASS" if cond else "FAIL"
        suffix = f"  [{detail}]" if detail else ""
        print(f"[{mark}] {name}{suffix}")

    real_registry = load_registry()
    real_ids = {comp["id"] for comp in real_registry["components"]}

    demo1 = build_plan("读 10 次电压求平均并保存成 CSV", registry=real_registry, labview_running=True)
    canonical1 = to_canonical_plan(demo1)
    check(
        "demo1 意图=measure_to_csv",
        demo1["intent"]["name"] == "measure_to_csv",
        f"got={demo1['intent']['name']} score={demo1['intent']['score']}",
    )
    check(
        "demo1 rich verdict=NEEDS_G2_VERIFY rc=0 / canonical=plan_only（全组件 verified）",
        demo1["verdict"] == VERDICT_NEEDS_G2
        and demo1["exit_code"] == 0
        and canonical1["verdict"] == "plan_only",
        f"{demo1['verdict']}/{demo1['exit_code']}",
    )
    check(
        "canonical intent 是字符串（D-015 §1）",
        isinstance(canonical1["intent"], str) and canonical1["intent"] == "measure_to_csv",
        f"intent={canonical1['intent']!r}",
    )
    check(
        "canonical 顶层键全在 PLAN_SCHEMA 允许集合内",
        set(canonical1) <= set(ALLOWED_PLAN_KEYS),
        f"extra={sorted(set(canonical1) - set(ALLOWED_PLAN_KEYS))}",
    )
    check(
        "canonical wiring 全是端点字符串（node.terminal）",
        all(
            isinstance(w.get("from"), str) and isinstance(w.get("to"), str) and "." in w["to"]
            for w in canonical1["wiring"]
        ),
        f"wiring={[w['to'] for w in canonical1['wiring']]}",
    )
    comps1 = {comp["id"]: comp for comp in canonical1["components"]}
    check(
        "demo1 选中 visa.open/visa.measure/stats.mean/file.write_csv/visa.close 五组件",
        [comp["id"] for comp in canonical1["components"]]
        == ["visa.open", "visa.measure", "stats.mean", "file.write_csv", "visa.close"],
        f"components={list(comps1)}",
    )
    check(
        "demo1 把需求常量填进 donor 端子名（visa.measure「count」= 10）",
        comps1["visa.measure"]["args"].get("count") == 10,
        f"visa.measure.args={comps1['visa.measure']['args']}",
    )
    check(
        "default args：visa.open resource name 用本地仿真默认，file.write_csv file path 用默认 CSV 路径",
        comps1["visa.open"]["args"].get("resource name") == "TCPIP0::127.0.0.1::5099::SOCKET"
        and comps1["file.write_csv"]["args"].get("file path (dialog if empty)")
        == "gen/verify/northstar/measure_to_csv.csv",
        f"open.args={comps1['visa.open']['args']} csv.args={comps1['file.write_csv']['args']}",
    )
    check(
        "端子名括号里的数字默认值被识别（bytes to read (1024) → 1024）",
        embedded_numeric_default("bytes to read (1024)") == 1024,
        f"embedded_numeric_default={embedded_numeric_default('bytes to read (1024)')}",
    )
    check(
        "端子名归一化/语义映射：error in (no error) 与 error in 同语义",
        terminal_semantic("error in (no error)") == "error_in"
        and terminal_semantic("error in") == "error_in"
        and terminal_semantic("file path (dialog if empty)") == "path"
        and terminal_semantic("timeout (10sec)") == "timeout"
        and terminal_semantic("1D data") == "data"
        and terminal_semantic("standard output") == "stdout",
        "path/timeout/data/stdout/error_in",
    )
    check(
        "demo1 所有必需端子有值 → missing 为空且 args 无 null",
        not canonical1["missing"]
        and all(
            value is not None
            for comp in canonical1["components"]
            for value in comp.get("args", {}).values()
        ),
        f"missing={[m.get('id') for m in canonical1['missing']]}",
    )
    state_by_id = {comp["id"]: comp for comp in real_registry["components"]}
    check(
        "demo1 选中组件全在 registry 且无假 PASS（passed 必是 registry verified=true）",
        all(c["id"] in real_ids for c in demo1["components"])
        and all(
            c["gate_status"] != "passed" or state_by_id[c["id"]].get("verified") is True
            for c in demo1["components"]
        ),
        f"components={[(c['id'], c['verified'], c['gate_status']) for c in demo1['components']]}",
    )

    demo2 = build_plan("让 Python 算 1+2 并把结果读回来", registry=real_registry)
    canonical2 = to_canonical_plan(demo2)
    check(
        "demo2 意图=python_compute 且选中 python.exec_capture",
        demo2["intent"]["name"] == "python_compute"
        and [c["id"] for c in demo2["components"]] == ["python.exec_capture"],
        f"got={demo2['intent']['name']}/{ [c['id'] for c in demo2['components']] }",
    )
    check(
        "demo2 从需求解析出 command 并填进 donor 端子「command line」",
        canonical2["components"][0]["args"].get("command line") == 'python -c "print(1 + 2)"',
        f"args={canonical2['components'][0]['args']}",
    )

    demo3 = build_plan("写一个文本文件再读出来比对", registry=real_registry)
    check(
        "demo3 意图=file_text_roundtrip 且选中 write_text+read_text",
        demo3["intent"]["name"] == "file_text_roundtrip"
        and [c["id"] for c in demo3["components"]] == ["file.write_text", "file.read_text"],
        f"got={demo3['intent']['name']}/{ [c['id'] for c in demo3['components']] }",
    )

    unknown = build_plan("帮我预测明天天气", registry=real_registry)
    canonical_unknown = to_canonical_plan(unknown)
    check(
        "未知需求 → NOT_UNDERSTOOD rc=2 / canonical=draft（无组件不校验）",
        unknown["verdict"] == VERDICT_NOT_UNDERSTOOD
        and unknown["exit_code"] == 2
        and canonical_unknown["verdict"] == "draft"
        and not canonical_unknown["components"],
        f"{unknown['verdict']}/{unknown['exit_code']}",
    )

    # 合成 registry + 假门禁：验证 verdict 的其余两条分支（不需要真 LabVIEW）
    synth = _synthetic_registry(["util.wait_ms"])
    lv_off = build_plan("等待 100 毫秒", registry=synth, gate_fn=_pass_gate, labview_running=False)
    lv_on = build_plan("等待 100 毫秒", registry=synth, gate_fn=_pass_gate, labview_running=True)
    check(
        "门禁全过 + LabVIEW 不可用 → BLOCKED_LV rc=78 / canonical=needs_human",
        lv_off["verdict"] == VERDICT_BLOCKED_LV
        and lv_off["exit_code"] == 78
        and to_canonical_plan(lv_off)["verdict"] == "needs_human",
        f"{lv_off['verdict']}/{lv_off['exit_code']}",
    )
    check(
        "门禁全过 + LabVIEW 在跑 → NEEDS_G2_VERIFY rc=0 / canonical=plan_only（仍不是 PASS）",
        lv_on["verdict"] == VERDICT_NEEDS_G2
        and lv_on["exit_code"] == 0
        and to_canonical_plan(lv_on)["verdict"] == "plan_only",
        f"{lv_on['verdict']}/{lv_on['exit_code']}",
    )
    check(
        "verdict 永不为 PASS 且 rich/canonical 都在封闭集合内",
        all(p["verdict"] in VERDICTS for p in (demo1, demo2, demo3, unknown, lv_off, lv_on))
        and all(
            to_canonical_plan(p)["verdict"] in ("plan_only", "blocked", "needs_human", "draft")
            for p in (demo1, demo2, demo3, unknown, lv_off, lv_on)
        ),
        "4 种 rich / 4 种 canonical",
    )
    blocked_gate = build_plan("等待 100 毫秒", registry=synth, gate_fn=_blocked_gate, labview_running=True)
    check(
        "门禁被拦即便 LabVIEW 在跑也 BLOCKED_COMPONENTS",
        blocked_gate["verdict"] == VERDICT_BLOCKED_COMPONENTS and blocked_gate["exit_code"] == 1,
        f"{blocked_gate['verdict']}/{blocked_gate['exit_code']}",
    )
    partial = build_plan(
        "写一个文本文件再读出来比对",
        registry=_synthetic_registry(["file.write_text"]),
        gate_fn=_pass_gate,
        labview_running=True,
    )
    check(
        "registry 缺组件 → missing 标记 + BLOCKED_COMPONENTS",
        any(m["id"] == "file.read_text" and m["in_registry"] is False for m in partial["missing"])
        and partial["verdict"] == VERDICT_BLOCKED_COMPONENTS
        and partial["exit_code"] == 1,
        f"missing={[m['id'] for m in partial['missing']]}",
    )
    again = build_plan("读 10 次电压求平均并保存成 CSV", registry=real_registry, labview_running=True)
    check(
        "确定性：两次构建 rich/canonical JSON 逐字节相同",
        plan_json(demo1, compact=True) == plan_json(again, compact=True)
        and plan_json(canonical1, compact=True) == plan_json(to_canonical_plan(again), compact=True),
        "sort_keys=True",
    )
    check(
        "rich plan 字段齐备（含 req/intent/components/wiring/missing/verdict/next_actions）",
        all(key in demo1 for key in PLAN_KEYS),
        f"keys={len(demo1)}",
    )
    check(
        "多节点计划生成 error 链",
        any(w["kind"] == "error_chain" for w in demo1["wiring"]),
        f"wiring={[w['kind'] for w in demo1['wiring']]}",
    )
    check(
        "门禁汇总与组件状态一致",
        demo1["gates"]["total"] == len(demo1["components"])
        and demo1["gates"]["passed"] + demo1["gates"]["blocked"] == demo1["gates"]["total"],
        f"gates={demo1['gates']}",
    )

    # ---- 真跑 plan_validate 的证据链 ----
    wait_canonical = to_canonical_plan(lv_on)
    try:
        wait_report = validate_plan_dict(wait_canonical)
        wait_codes = _issue_codes(wait_report)
        check(
            "反滥用：合成门禁称 verified/golden → plan_validate 判 SELF_CLAIMED_PASS rc=4",
            wait_report.get("exit_code") == 4 and "SELF_CLAIMED_PASS" in wait_codes,
            f"rc={wait_report.get('exit_code')} codes={wait_codes}",
        )
    except OrchestrateError as exc:
        check("plan_validate 可导入并校验", False, str(exc))

    bad = to_canonical_plan(lv_on)
    bad["components"][0]["id"] = "no.such_component"
    try:
        bad_report = validate_plan_dict(bad)
        check(
            "--validate 失败路径：编造组件 → rc=4 且码表含 UNKNOWN_COMPONENT",
            bad_report.get("exit_code") == 4 and "UNKNOWN_COMPONENT" in _issue_codes(bad_report),
            f"rc={bad_report.get('exit_code')} codes={_issue_codes(bad_report)}",
        )
    except OrchestrateError as exc:
        check("--validate 失败路径可运行", False, str(exc))

    try:
        real_report = validate_plan_dict(canonical1)
        codes = _issue_codes(real_report)
        check(
            "demo1 canonical（plan_only + args 齐全）被 plan_validate 判 rc=0",
            real_report.get("exit_code") == 0,
            f"rc={real_report.get('exit_code')} codes={codes} "
            f"blocked_justified={real_report.get('blocked_justified')}",
        )
    except OrchestrateError as exc:
        check("demo1 校验可运行", False, str(exc))

    passed = sum(1 for item in checks if item["ok"])
    failed = [item for item in checks if not item["ok"]]
    print(f"ORCH_SELFTEST={'PASS' if not failed else 'FAIL'} {passed}/{len(checks)}")
    if failed:
        for item in failed:
            print(f"  FAILED: {item['name']} {item['detail']}")
        return 1
    return 0


# ---------------------------------------------------------------- CLI


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="northstar_orchestrate.py",
        description="North Star 离线编排器：中文需求 → labview-plan/v1 计划 → 真跑 plan_validate（零 COM/网络）",
    )
    parser.add_argument("--req", default=None, help='中文需求，如 "读 10 次电压求平均并保存成 CSV"')
    parser.add_argument("--expect-csv", default=None, help="期望/观测 CSV 路径（与 northstar compare 契约对应）")
    parser.add_argument("--registry", default=None, help="registry.json 路径（默认 components/registry.json）")
    parser.add_argument("--json", action="store_true", help="输出紧凑单行 canonical JSON（默认人读摘要 + pretty JSON）")
    parser.add_argument("--plan-out", default=None, help="把 canonical 计划 JSON 写到该文件（UTF-8 无 BOM）")
    parser.add_argument("--details", action="store_true", help="把意图打分细节打到 stderr（schema 无 intent_detail 键）")
    parser.add_argument("--selftest", action="store_true", help="离线自检（含真跑 plan_validate）")
    parser.add_argument(
        "--validate",
        dest="validate",
        action="store_true",
        default=True,
        help="输出前真跑 plan_validate.py（默认开）",
    )
    parser.add_argument(
        "--no-validate",
        dest="validate",
        action="store_false",
        help="跳过 plan_validate 校验（仅调试用）",
    )
    parser.add_argument(
        "--labview-running",
        dest="labview_running",
        action="store_true",
        default=None,
        help="显式声明 LabVIEW 在跑（默认用 tasklist 探测）",
    )
    parser.add_argument(
        "--no-labview",
        dest="labview_running",
        action="store_false",
        help="显式声明 LabVIEW 不可用",
    )
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()
    if not args.req or not args.req.strip():
        parser.print_help()
        print('[northstar_orchestrate] 用法错误：必须给 --req "<中文需求>" 或 --selftest', file=sys.stderr)
        return EXIT_USAGE

    try:
        plan = build_plan(
            args.req,
            registry_path=args.registry,
            labview_running=args.labview_running,
            expect_csv=args.expect_csv,
        )
        if plan.get("route") == "generator":
            print("[northstar_orchestrate] 路由=表达式生成器（不产 plan JSON，跳过 plan_validate）")
            for act in plan.get("next_actions", []):
                print("  - %s: %s" % (act.get("title"), act.get("command")))
            for note in plan.get("notes", []):
                print("  注：%s" % note)
            return plan["exit_code"]
        canonical = to_canonical_plan(plan)
    except OrchestrateError as exc:
        print(f"[northstar_orchestrate] {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.details:
        print(f"DETAIL={plan_json(plan['intent'], compact=True)}", file=sys.stderr)

    validation = None
    rc = int(plan["exit_code"])
    if args.validate and canonical["components"]:
        try:
            validation = validate_plan_dict(canonical, args.registry)
        except OrchestrateError as exc:
            print(f"VALIDATE=UNAVAILABLE {exc}", file=sys.stderr)
            return EXIT_VALIDATE
        codes = _issue_codes(validation)
        state = "PASS" if validation.get("exit_code") == 0 else "FAIL"
        print(
            f"VALIDATE={state} rc={validation.get('exit_code')} codes={codes}",
            file=sys.stderr,
        )
        if validation.get("exit_code") != 0:
            rc = EXIT_VALIDATE

    if args.json:
        print(plan_json(canonical, compact=True))
    else:
        print(render_text(plan, validation))
        print("")
        print(plan_json(canonical))
    if args.plan_out:
        target = Path(args.plan_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(plan_json(canonical) + "\n", encoding="utf-8", newline="\n")
        print(f"PLAN_OUT={target}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
