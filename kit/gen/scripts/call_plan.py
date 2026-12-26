#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T28 调用规划层（call_plan）：把 callee 的真实端子表变成可执行的「调用计划」。

职责（纯离线，M3-a3 的第 1 层）：
  1) 读 callee 连接器：`tools/vi_ir.py --types` 给出端子表（槽位 conNum、方向、
     类型、FlatTypeID、label）与类型闭包（roots/import_order/类型定义）；
  2) 计算类型导入：`tools/vi_type_remap.py::plan_remap` 把 callee 端子类型映射到
     caller 已有的类型定义（reuse）或标记需要新增（append）；
  3) **按类型签名选 donor**（v2 的核心修正）：donor 索引由
     `tools/donor_index.py` 扫描本仓 `gen/scan/refs/**` 与 `gen/extract/**` 的
     iUse/polyIUse 节点生成（`gen/scan/refs/donor_index.json`，schema
     donor_index/v1）。签名 = 每端子 (kind, direction) 排序后的多重集，与
     `components/samples.json`（D-016）同一口径。D-014 明确：**禁止按端子数推断
     donor**，必须签名匹配；
  4) 给出分层的 blocker：plan 阶段（端子表/类型闭包）与 build 阶段
     （donor 签名、FP 控件样本、布局）分开，blocker 非空时分别置
     plan_ready / build_ready / call_gen_ready=False。

v1 → v2 变更（详见 docs/review/CALLPLAN_V2_result.md）：
  * schema `call_plan/v1` → `call_plan/v2`（v1 字段全部保留，只新增字段）；
  * donor 从「端子数 → 固定 iuse1/iuse3」改为「签名多重集 → donor 索引」，
    新增 donor_fit(exact|partial|none)/donor_candidates/slot_map/signature；
  * 去掉 NUMERIC_ONLY，改为 KIND_SUPPORT 支持矩阵（每类给能力列 + path:line 证据）；
  * blocker 代码细化为 NEEDS_DONOR / NEEDS_CONNECTOR_SAMPLE /
    NEEDS_FP_CONTROL_SAMPLE / UNSUPPORTED_LAYOUT，并带 phase=plan|build；
  * 控件名补 ASCII 名 + 中文显示名（control / control_zh），重名去重加 `_2`。

本层不生成 VI、不碰 COM、不调 cscript、不写任何文件（只读 + stdout）。

CLI:
  python gen/scripts/call_plan.py plan --callee <vi> --json
  python gen/scripts/call_plan.py plan --vilib --json        # 默认 vi.lib Hires VI
  python gen/scripts/call_plan.py plan --callee <vi> --out plan.json
  python gen/scripts/call_plan.py plan --callee <vi> --strict  # 未就绪时 rc=3
  python gen/scripts/call_plan.py matrix --json              # 端子类型支持矩阵

退出码：0 OK（含 BLOCKED 但未 --strict）/ 2 用法或输入错误 / 3 计划未就绪（--strict）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
TOOLS = REPO / "tools"
VI_IR = TOOLS / "vi_ir.py"
GEN = REPO / "gen"
DONOR_INDEX = GEN / "scan" / "refs" / "donor_index.json"
DONOR_INDEX_ENV = "LVIBE_DONOR_INDEX"

PLAN_SCHEMA = "call_plan/v2"
DONOR_INDEX_SCHEMA = "donor_index/v1"

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BLOCKED = 3

# call_gen 的骨架 FP 控件（固定 uid，见 gen/extract/skeleton/skl_FPHb.xml:87/241/394）
FP_CONTROL_UIDS = {"in_a": 62, "in_b": 89, "out": 203}

KIND_MAP = {
    "Num": "numeric",
    "Boolean": "boolean",
    "String": "string",
    "Path": "path",
    "Cluster": "cluster",
    "Refnum": "refnum",
    "Void": "void",
    "Array": "array",
    "TypeDef": "typedef",
    "Picture": "picture",
    "PtrTo": "ptr",
}

# 端子类型支持矩阵（task-31 必做 3）：4 个能力列 + path:line 证据。
#   plan      规划层能不能为该类端子产出映射（只依赖 vi_ir/索引，离线可证）
#   donor     仓库里有没有该类的 iUse donor 证据（tools/donor_index.py 索引）
#   fp_sample 有没有该类的**骨架 FP 控件样本**（生成器唯一骨架是 3 个 NumFloat64）
#   build     端到端可造（fp_sample + 布局都满足；当前仅数值 1 出/1 出 2 入）
KIND_SUPPORT = {
    "numeric": {
        "plan": True, "donor": True, "fp_sample": True, "build": True,
        "evidence": [
            "gen/scripts/subvi_gen.py:318-327 只接线 3 个数值控件（62/89/203）",
            "gen/extract/skeleton/skl_FPHb.xml:87/241/394 是 3 个 NumFloat64 fPDCO",
            "gen/scan/refs/donor_index.json: by_signature 含 numeric:*（33 个 donor）",
        ],
    },
    "boolean": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 boolean 证据：donor_index.json 中 iuse3/uid760 等条目含 boolean:input",
            "但生成器骨架只有数值控件：gen/scripts/subvi_gen.py:318-327、skl_FPHb.xml:87/241/394",
            "→ 需 D-016 采样一张带 Boolean 控件的骨架 VI（GUI，一次性）",
        ],
    },
    "string": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 string 证据：donor_index.json 中 iuse3/uid922（Trim Whitespace）为 string:input+string:output+typedef:input",
            "骨架无 String 控件（skl_FPHb.xml 只有 3 个 NumFloat64）→ 需 D-016 采样",
        ],
    },
    "path": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 path 证据：donor_index.json 中 iuse1/uid1012（Application Directory）为 path:output",
            "骨架无 Path 控件（skl_FPHb.xml）→ 需 D-016 采样",
        ],
    },
    "refnum": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 refnum 证据：donor_index.json 中 iuse3/uid319 含 refnum:input/refnum:output",
            "骨架无 Refnum 控件（skl_FPHb.xml）→ 需 D-016 采样",
        ],
    },
    "cluster": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 cluster 证据：donor_index.json 中 iuse1/uid43 含 cluster:input/cluster:output",
            "骨架无 Cluster 控件（skl_FPHb.xml）→ 需 D-016 采样",
        ],
    },
    "void": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "Void 在多端子 donor 里是空槽占位（donor_index.json 16 端子样本）",
            "真实连接器不应有 Void 端子（gen/scripts/call_plan.py 会打 VOID_TERMINAL 警告）",
        ],
    },
    "array": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 array 证据：donor_index.json 中 iuse3/uid823 为 array:output",
            "骨架无 Array 控件（skl_FPHb.xml）→ 需 D-016 采样",
        ],
    },
    "typedef": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 typedef 证据：donor_index.json 中 iuse3/uid455（Get Method）为 typedef:output",
            "骨架无 TypeDef 控件（skl_FPHb.xml）→ 需 D-016 采样",
        ],
    },
    "picture": {
        "plan": True, "donor": True, "fp_sample": False, "build": False,
        "evidence": [
            "donor 侧有 picture 证据：donor_index.json 中 squares/uid329（Picture to Pixmap）",
            "骨架无 Picture 控件（skl_FPHb.xml）→ 需 D-016 采样",
        ],
    },
    "ptr": {
        "plan": True, "donor": False, "fp_sample": False, "build": False,
        "evidence": [
            "PtrTo 只出现在 vi.lib callee 的类型闭包里（如 vilib_callee 的 GetHiResRelativeSeconds）",
            "本仓 donor 索引里没有 ptr 端子样本 → 需 D-016 采样",
        ],
    },
    "other": {
        "plan": False, "donor": False, "fp_sample": False, "build": False,
        "evidence": [
            "未知类型前缀：gen/scripts/call_plan.py::KIND_MAP 未收录，规划层拒绝冒充成功",
        ],
    },
}

DEFAULT_SUPPORT = {
    "plan": False, "donor": False, "fp_sample": False, "build": False,
    "evidence": ["未知 kind：KIND_MAP 未收录"],
}

_RESERVED = {
    "and", "as", "assert", "async", "await", "break", "class", "continue",
    "def", "del", "elif", "else", "except", "finally", "for", "from",
    "global", "if", "import", "in", "is", "lambda", "nonlocal", "not", "or",
    "pass", "raise", "return", "try", "while", "with", "yield", "none", "true",
    "false",
}


class CallPlanError(Exception):
    """规划失败（用法/输入/无法解析 callee）。"""

    def __init__(self, message, code=EXIT_USAGE):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def terminal_kind(type_name):
    """LabVIEW 类型名 → 类别（NumFloat64 → numeric）。"""
    for prefix, kind in KIND_MAP.items():
        if (type_name or "").startswith(prefix):
            return kind
    return "other"


# D-018/D-044 之后：FP 控件样本已按 kind 登记进 components/fp_samples.json，
# 且 Boolean/String/Path/NumUInt32 能由 tools/fp_newkind_chain.py 直接造出来。
# 这里把 support_for 从"静态表"改成"静态表 + 真实登记"，避免继续报早已解决的
# NEEDS_FP_CONTROL_SAMPLE（wave-58 收口）。
FP_KIND_ALIASES = {
    "numeric": {"NumFloat64", "NumInt32", "NumUInt32", "NumUInt16"},
    "boolean": {"Boolean"},
    "string": {"String"},
    "path": {"Path"},
    "cluster": {"ErrorCluster", "Cluster"},
}
FP_BUILDABLE = {"numeric", "boolean", "string", "path"}  # fp_newkind_chain 已端到端验证


def fp_sample_kinds():
    """components/fp_samples.json 里登记过的 FP 控件 kind 集合（缺文件则空集）。"""
    path = REPO / "components" / "fp_samples.json"
    if not path.is_file():
        return set()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - 坏了就当没有样本，不静默放宽
        return set()
    return {(e.get("kind") or "").strip() for e in (doc.get("samples") or []) if e.get("kind")}


def support_for(kind):
    """某 kind 的能力行（缺失时返回全 False 行，避免静默放行）。"""
    row = KIND_SUPPORT.get(kind) or DEFAULT_SUPPORT
    sampled = FP_KIND_ALIASES.get(kind, set()) & fp_sample_kinds()
    fp_sample = bool(row["fp_sample"]) or bool(sampled)
    build = bool(row["build"]) or (bool(sampled) and kind in FP_BUILDABLE)
    evidence = list(row["evidence"])
    if sampled:
        evidence.append(
            "components/fp_samples.json 已登记 %s 的 FP 控件样本（D-018）%s"
            % ("/".join(sorted(sampled)),
               "；且 tools/fp_newkind_chain.py 能离线造出该类型（D-044）" if kind in FP_BUILDABLE else ""))
    return {
        "kind": kind,
        "plan": bool(row["plan"]),
        "donor": bool(row["donor"]),
        "fp_sample": fp_sample,
        "build": build,
        "evidence": evidence,
    }


def signature_matrix():
    """7 类（+扩展类）支持矩阵，供 CLI `matrix` 与报告引用。"""
    rows = []
    for kind in ("numeric", "boolean", "string", "path", "refnum", "cluster",
                 "void", "array", "typedef", "picture", "ptr", "other"):
        rows.append(support_for(kind))
    return rows


def slugify(text):
    """ASCII 安全化：只留 [a-z0-9_]，中文等直接丢弃。"""
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    if text in _RESERVED:
        text = text + "_v"
    return text


def unique_name(base, used):
    """重名去重规则（写进测试）：base 已用则依次尝试 base_2、base_3…。"""
    if base not in used:
        used.add(base)
        return base
    index = 2
    while True:
        candidate = "%s_%d" % (base, index)
        if candidate not in used:
            used.add(candidate)
            return candidate
        index += 1


def control_name(direction, slot, label):
    """稳定、可预测的控件/指示器名：<out|in>_<槽位>[_<label slug>]。"""
    prefix = "out" if direction == "output" else "in"
    slug = slugify(label)
    return "%s_%d" % (prefix, slot) + ("_" + slug if slug else "")


def _hex_ft(value, default="0x00"):
    """统一成 '0xNN' 形式（int / '3' / '0x03' 都接受）。"""
    if value is None:
        return default
    if isinstance(value, str):
        value = int(value, 16) if value.lower().startswith("0x") else int(value)
    return "0x%02X" % int(value)


def _as_int(value):
    if value is None:
        return None
    if isinstance(value, str):
        return int(value, 16) if value.lower().startswith("0x") else int(value)
    return int(value)


def canonical_kind(term):
    """vi_ir 原始类型名 → 规范 kind（D-031/D-033 同一规则：error 前缀的 Cluster 算 ErrorCluster）。

    `Array<X>`/`Refnum`/其余原样返回，保证与 `tools/samples.py::signature_key()` 逐字节同构。
    """
    type_name = str(term.get("type") or "")
    name = str(term.get("name") or "")
    if type_name == "Cluster" and name.lower().startswith("error"):
        return "ErrorCluster"
    return type_name


def signature_canonical(terminals):
    """跨文件签名（canonical）= 每端子 (LabVIEW 类型名, direction) 排序多重集。

    与 `tools/samples.py::signature_key()`、`components/samples.json::signature`
    逐字节同构（Lead 2026-10-22 裁决：donor_index 也用同一串）。例：
    `NumFloat64:input|NumFloat64:input|NumFloat64:output`。
    """
    items = sorted("%s:%s" % (canonical_kind(t), t["direction"]) for t in terminals)
    return {"count": len(items), "items": items, "key": "|".join(items)}


def signature_of(terminals):
    """kind 口径签名 = 每端子 (kind, direction) 排序多重集（D-016 粗粒度分桶）。

    用于 donor 的 partial 差异明细（`missing_in_donor` / `extra_in_donor`）。
    """
    items = sorted("%s:%s" % (t["kind"], t["direction"]) for t in terminals)
    return {"count": len(items), "items": items, "key": "|".join(items)}


def multiset_diff(expected, actual):
    """expected(callee) 与 actual(donor) 的多重集差异（给 DONOR_PARTIAL 明细）。"""
    exp, act = Counter(expected), Counter(actual)
    missing = sorted((exp - act).elements())
    extra = sorted((act - exp).elements())
    return {
        "missing_in_donor": missing,
        "extra_in_donor": extra,
        "missing_count": len(missing),
        "extra_count": len(extra),
    }


# ---------------------------------------------------------------------------
# donor 索引（tools/donor_index.py 的构建产物）
# ---------------------------------------------------------------------------
class DonorIndex:
    """iUse/polyIUse donor 索引：按签名查候选，绝不按端子数猜。"""

    def __init__(self, data, path=None):
        self.path = Path(path) if path else None
        self.schema = data.get("schema")
        self.summary = data.get("summary") or {}
        self.donors = list(data.get("donors") or [])
        self._by_count = {}
        for donor in self.donors:
            self._by_count.setdefault(int(donor["term_count"]), []).append(donor)

    def candidates(self, signature, signature_kind=None):
        """返回同端子数的候选（exact 优先），每个带 fit/diff。

        exact 用 canonical 签名（类型名:方向）判等；partial 的差异明细用
        kind 口径签名（与 D-016 的粗粒度分桶一致）。
        """
        kind_items = (signature_kind or signature)["items"]
        rows = []
        for donor in self._by_count.get(int(signature["count"]), []):
            exact = donor["signature"]["key"] == signature["key"]
            call_site = donor.get("call_site") or {}
            donor_kind = donor.get("signature_kind") or {}
            rows.append({
                "donor_id": donor["donor_id"],
                "donor_dir": donor["donor_dir"],
                "node_class": donor["node_class"],
                "iuse_uid": donor["iuse_uid"],
                "label": donor["label"],
                "term_count": donor["term_count"],
                "fit": "exact" if exact else "partial",
                "pattern": call_site.get("pattern"),
                "con_id": donor.get("con_id"),
                "source_vi": donor.get("source_vi"),
                "signature": donor["signature"],
                "signature_kind": donor_kind,
                "diff": None if exact else multiset_diff(
                    kind_items, donor_kind.get("items", [])),
                "terms": donor["terms"],
                "call_site": call_site,
            })
        # 确定性排序：exact > 有 pattern > 有 source_vi > donor_dir > iuse_uid
        rows.sort(key=lambda row: (
            0 if row["fit"] == "exact" else 1,
            0 if row["pattern"] else 1,
            0 if row["source_vi"] else 1,
            row["donor_dir"],
            row["iuse_uid"],
        ))
        return rows

    def select(self, signature, signature_kind=None):
        """选一个 donor：返回 (selected, fit, candidates)，无候选时 fit='none'。"""
        rows = self.candidates(signature, signature_kind)
        if not rows:
            return None, "none", []
        selected = rows[0]
        return selected, selected["fit"], rows


_INDEX_CACHE = {}


def clear_donor_index_cache():
    """测试/CLI 切换索引时清缓存。"""
    _INDEX_CACHE.clear()


def load_donor_index(path=None, use_env=True):
    """读 donor 索引；不存在返回 None（调用方据此挂 NEEDS_DONOR，不静默回落）。"""
    if path is None and use_env:
        path = os.environ.get(DONOR_INDEX_ENV) or None
    key = str(Path(path).resolve()) if path else str(DONOR_INDEX)
    if key in _INDEX_CACHE:
        return _INDEX_CACHE[key]
    resolved = Path(path) if path else DONOR_INDEX
    if not resolved.is_file():
        _INDEX_CACHE[key] = None
        return None
    try:
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CallPlanError("donor 索引不可读: %s（%s）" % (resolved, exc))
    if data.get("schema") != DONOR_INDEX_SCHEMA:
        raise CallPlanError("donor 索引 schema 不是 %s: %s"
                            % (DONOR_INDEX_SCHEMA, resolved))
    index = DonorIndex(data, resolved)
    _INDEX_CACHE[key] = index
    return index


# ---------------------------------------------------------------------------
# 读 callee（vi_ir 子进程）
# ---------------------------------------------------------------------------
def load_callee_doc(vi_path, timeout=300):
    """调 tools/vi_ir.py --types --json，返回完整 IR dict。失败抛 CallPlanError。"""
    vi_path = Path(vi_path).resolve()
    if not vi_path.is_file():
        raise CallPlanError("callee 不存在: %s" % vi_path)
    if not VI_IR.is_file():
        raise CallPlanError("tools/vi_ir.py 不存在: %s" % VI_IR)
    cmd = [sys.executable, "-X", "utf8", str(VI_IR), str(vi_path),
           "--types", "--json"]
    try:
        proc = subprocess.run(cmd, cwd=str(REPO), capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CallPlanError("vi_ir 调用失败: %s" % exc, EXIT_BLOCKED)
    out = proc.stdout or ""
    if proc.returncode != 0 or not out.strip().startswith("{"):
        tail = ((proc.stderr or "") + out).strip().splitlines()[-3:]
        raise CallPlanError(
            "vi_ir 无法解析 callee（rc=%d）: %s"
            % (proc.returncode, " | ".join(tail)), EXIT_BLOCKED)
    try:
        return json.loads(out)
    except ValueError as exc:
        raise CallPlanError("vi_ir 输出不是合法 JSON: %s" % exc, EXIT_BLOCKED)


def _types_doc(doc):
    """从 IR 中取类型闭包段（vi_ir --types 把 types 文档嵌在 doc['types']）。"""
    nested = doc.get("types")
    if isinstance(nested, dict) and isinstance(nested.get("types"), list):
        return nested
    if isinstance(nested, list):  # 兼容只有列表的旧格式
        return {"types": nested}
    raise CallPlanError("输入 JSON 缺少 types 段（需要 vi_ir --types 输出）")


# ---------------------------------------------------------------------------
# 计划构造
# ---------------------------------------------------------------------------
def _vilib_parts(vi_path):
    """从 vi.lib 绝对路径里取 <vilib> 之后的相对目录段。"""
    parts = Path(vi_path).parts
    lowered = [p.lower() for p in parts]
    if "vi.lib" not in lowered:
        return []
    return list(parts[lowered.index("vi.lib") + 1:-1])


def _slot_map(terminals, donor_terms):
    """callee 端子 → donor term 的映射（按 callee 连接器子项下标对位）。

    sg.build 用 donor term 的 paramIdx 去取**callee 连接器子项**，所以对位键
    是 callee 的 `index`（连接器子项下标，0..N-1），不是连接器槽位 conNum。
    """
    by_index = {}
    for term in donor_terms:
        by_index.setdefault(int(term["param_idx"]), term)
    rows = []
    for term in terminals:
        donor = by_index.get(int(term["index"]))
        if donor is None:
            # 兜底：按 (kind, direction) 贪心匹配（paramIdx 稀疏的旧 donor）
            used = {row["donor_term_order"] for row in rows}
            candidates = [t for t in donor_terms
                          if t["order"] not in used
                          and t["kind"] == term["kind"]
                          and t["direction"] == term["direction"]]
            donor = candidates[0] if candidates else None
        rows.append({
            "slot": term["slot"],
            "index": term["index"],
            "direction": term["direction"],
            "kind": term["kind"],
            "type": term["type"],
            "donor_param_idx": donor["param_idx"] if donor else None,
            "donor_term_order": donor["order"] if donor else None,
            "donor_type": donor["type"] if donor else None,
            "donor_direction": donor["direction"] if donor else None,
            "exact_type": bool(donor and donor["type"] == term["type"]),
        })
    return rows


def _legacy_layout(terminals, slot_map):
    """call_gen 旧 build 支持的两种布局 → (mode, term_map)。

    term_map 的值是 **donor term 在 termList 里的序号**（sg.build 用
    term_info[term_map[key]]），不是槽位号。
    """
    outputs = [t for t in terminals if t["direction"] == "output"]
    inputs = [t for t in terminals if t["direction"] == "input"]
    if len(outputs) == 1 and not inputs:
        mode, keys = "out", [("out", outputs[0])]
    elif len(outputs) == 1 and len(inputs) == 2:
        mode, keys = "param", [("out", outputs[0]),
                               ("in_b", inputs[0]), ("in_a", inputs[1])]
    else:
        return None, {}
    by_slot = {row["slot"]: row["donor_term_order"] for row in slot_map}
    if any(t["slot"] not in by_slot or by_slot[t["slot"]] is None
           for _key, t in keys):
        return None, {}
    return mode, {key: by_slot[t["slot"]] for key, t in keys}


def build_plan(doc, vi_path, vilib=False, name=None, donor_index=None,
               donor_index_path=None, use_donor_index=True):
    """由 vi_ir IR 构造调用计划（纯函数，不读 callee 盘；donor 索引可选注入）。

    use_donor_index=False 表示「明确不使用索引」（CLI `--no-donor-index`）：
    不静默回落到仓内默认索引，donor_fit 直接判 none 并挂 NEEDS_DONOR。
    """
    conn = doc.get("connector")
    if not isinstance(conn, dict):
        raise CallPlanError("IR 缺少 connector 段（vi_ir 未能解析连接器）",
                            EXIT_BLOCKED)
    tdoc = _types_doc(doc)
    vi_path = Path(vi_path)
    callee_stem = vi_path.stem
    caller_name = name or (slugify(callee_stem) or "caller") + "_caller"

    if donor_index is None and use_donor_index:
        donor_index = load_donor_index(donor_index_path)
    index_missing = donor_index is None

    blockers = []
    warnings = []

    def block(code, detail, slots=None, phase="plan"):
        blockers.append({"code": code, "detail": detail,
                         "slots": list(slots or []), "phase": phase})

    if not conn.get("terminals"):
        block("NO_TERMINALS",
              "callee 连接器没有任何端子（空连接器，不能当子 VI 调用）；"
              "需先用 LabVIEW 给 callee 分配端子")

    terminals = []
    for term in conn["terminals"]:
        slot = int(term.get("conNum", term.get("index", 0)))
        kind = terminal_kind(term.get("type"))
        direction = term.get("direction") or "input"
        label = term.get("name") or ""
        terminals.append({
            "slot": slot,
            "index": int(term.get("index", 0)),
            "type": term.get("type"),
            "type_flat": _hex_ft(term.get("flat_type_id")),
            "type_flat_int": _as_int(term.get("flat_type_id")),
            "kind": kind,
            "direction": direction,
            "flags": term.get("flags"),
            "label": label,
            "on_connector": bool(term.get("on_connector", True)),
            "direction_crosscheck": bool(term.get("direction_crosscheck", True)),
        })

    terminals.sort(key=lambda t: t["slot"])
    declared = int(conn.get("terminal_count") or len(terminals))
    if declared != len(terminals):
        block("CONNECTOR_INCONSISTENT",
              "terminal_count=%d 而 terminals 列表有 %d 项"
              % (declared, len(terminals)))

    # ---- 控件名：ASCII + 中文显示名 + 重名去重 ----
    used_names = set()
    for term in terminals:
        ascii_name = unique_name(
            control_name(term["direction"], term["slot"], term["label"]),
            used_names)
        role = "indicator" if term["direction"] == "output" else "control"
        term["control"] = {"name": ascii_name, "role": role,
                           "zh": term["label"] or ascii_name}
        term["control_zh"] = term["label"] or ascii_name

    for term in terminals:
        if not term["direction_crosscheck"]:
            warnings.append("槽位 %d(%s) 的方向与 fPDCO objFlags 交叉校验不一致"
                            % (term["slot"], term["label"]))
        if not term["on_connector"]:
            warnings.append("槽位 %d(%s) 未真正上连接器（on_connector=False）"
                            % (term["slot"], term["label"]))
        if term["kind"] == "void":
            warnings.append("槽位 %d 是 Void 占位，不能当真实端子接线"
                            % term["slot"])
        sup = support_for(term["kind"])
        if not sup["plan"]:
            block("UNSUPPORTED_TERMINAL_TYPE",
                  "槽位 %d(%s) 类型 %s（kind=%s）不在规划层支持矩阵内"
                  % (term["slot"], term["label"], term["type"], term["kind"]),
                  [term["slot"]])

    signature = signature_canonical(
        [
            dict(t, name=t.get("name") or t.get("label"))
            for t in terminals
        ]
    )
    signature_kind = signature_of(terminals)

    # ---- 类型闭包 ----
    try:
        defs = tdoc["types"]
        defined = {_as_int(d.get("flat_type_id_int", d.get("flat_type_id")))
                   for d in defs}
        roots = [_hex_ft(x) for x in tdoc.get("roots_int", tdoc.get("roots", []))]
        import_order = [_hex_ft(x) for x in tdoc.get("import_order", [])]
    except (KeyError, TypeError) as exc:
        raise CallPlanError("types 段结构异常: %s" % exc)
    missing = [t["slot"] for t in terminals if t["type_flat_int"] not in defined]
    for slot in missing:
        term = next(t for t in terminals if t["slot"] == slot)
        block("MISSING_TYPE",
              "槽位 %d(%s) 的 FlatTypeID %s 在 VCTP 中无定义"
              % (slot, term["label"], term["type_flat"]), [slot])

    # ---- type_import（复用 vi_type_remap）----
    try:
        from vi_type_remap import plan_remap
    except ImportError:  # pragma: no cover - 同目录导入兜底
        sys.path.insert(0, str(TOOLS))
        from vi_type_remap import plan_remap
    try:
        remap = plan_remap(tdoc, tdoc)
    except Exception as exc:  # noqa: BLE001 - 规划层要把任何失败翻译成 blocker
        raise CallPlanError("plan_remap 失败: %s" % exc)

    # ---- donor（v2：签名多重集匹配）----
    if index_missing:
        warnings.append("donor 索引缺失（%s）；无法校验签名，按 NEEDS_DONOR 处理"
                        % (donor_index_path or DONOR_INDEX))
    selected, fit, candidates = (None, "none", [])
    if donor_index is not None and signature["count"]:
        selected, fit, candidates = donor_index.select(signature, signature_kind)
    if signature["count"] and selected is None:
        block("NEEDS_DONOR",
              "没有端子数为 %d 的 iUse donor（本仓 donor 索引见 %s）；"
              "≥4 端子需先补 donor 提取"
              % (signature["count"], DONOR_INDEX),
              [t["slot"] for t in terminals], phase="build")
    if fit == "partial":
        warnings.append(
            "DONOR_PARTIAL donor %s 的签名与 callee 不完全一致：%s"
            % (selected["donor_dir"], json.dumps(selected["diff"], sort_keys=True)))

    slot_map = []
    mode, term_map = None, {}
    donor_terms = selected["terms"] if selected else []
    if donor_terms:
        slot_map = _slot_map(terminals, donor_terms)
        mode, term_map = _legacy_layout(terminals, slot_map)
    if selected is not None and fit != "exact":
        block("NEEDS_CONNECTOR_SAMPLE",
              "没有与 callee 签名完全一致的 donor（当前 best=%s/%s）；"
              "D-014 要求按签名成对复制，需 D-016 采样一张该签名的连接器样本"
              % (selected["donor_dir"], fit), phase="build")
    if terminals and mode is None:
        outputs = sum(1 for t in terminals if t["direction"] == "output")
        inputs = sum(1 for t in terminals if t["direction"] == "input")
        block("UNSUPPORTED_LAYOUT",
              "端子布局 output=%d input=%d 超出 call_gen 现有骨架能力"
              "（仅支持 1 输出 或 1 输出+2 输入）" % (outputs, inputs),
              [t["slot"] for t in terminals], phase="build")
    # ---- 端子类型支持：缺 FP 控件样本的 kind（每个 kind 一条） ----
    for kind in sorted({t["kind"] for t in terminals}):
        sup = support_for(kind)
        if sup["fp_sample"] and sup["build"]:
            continue
        slots = [t["slot"] for t in terminals if t["kind"] == kind]
        block("NEEDS_FP_CONTROL_SAMPLE",
              "kind=%s 没有可用的骨架 FP 控件样本（现有骨架只有 3 个 NumFloat64："
              "gen/extract/skeleton/skl_FPHb.xml:87/241/394）；需 D-016 采样"
              % kind, slots, phase="build")

    controls = [{"name": t["control"]["name"], "zh": t["control"]["zh"],
                 "role": t["control"]["role"],
                 "type": t["type"], "kind": t["kind"], "slot": t["slot"],
                 "index": t["index"], "direction": t["direction"]}
                for t in terminals]
    wiring = []
    for t in terminals:
        if t["direction"] == "input":
            wiring.append({"from": t["control"]["name"], "to": t["slot"],
                           "kind": "control->terminal"})
        else:
            wiring.append({"from": t["slot"], "to": t["control"]["name"],
                           "kind": "terminal->indicator"})

    # ---- 链接方式 ----
    if vilib:
        link = {"mode": "vilib", "name": vi_path.name,
                "vilib_path": _vilib_parts(vi_path)}
        if not link["vilib_path"]:
            warnings.append("callee 路径不含 vi.lib，vilib 链接段为空")
    else:
        link = {"mode": "relative", "name": caller_name + "_callee.vi",
                "vilib_path": []}

    plan_blockers = [b for b in blockers if b["phase"] == "plan"]
    build_blockers = [b for b in blockers if b["phase"] == "build"]
    plan_ready = not plan_blockers
    build_ready = plan_ready and not build_blockers
    codes = sorted({b["code"] for b in blockers})
    call_site = (selected or {}).get("call_site") or {}

    def _donor_block():
        if not selected:
            return {"name": None, "term_count": None, "uid": None,
                    "callee_name": None, "extract_dir": None,
                    "node_class": None, "call_site_pattern": None,
                    "con_id": None, "source_vi": None, "terms": [],
                    "signature": None, "signature_kind": None}
        return {
            "name": selected["donor_id"],
            "term_count": selected["term_count"],
            "uid": selected["iuse_uid"],
            "callee_name": selected["label"],
            "extract_dir": selected["donor_dir"],
            "node_class": selected["node_class"],
            "call_site_pattern": selected["pattern"],
            "con_id": selected["con_id"],
            "source_vi": selected["source_vi"],
            "terms": selected["terms"],
            "signature": selected["signature"],
            "signature_kind": selected.get("signature_kind"),
        }

    plan = {
        "schema": PLAN_SCHEMA,
        "callee": {
            "vi": str(vi_path),
            "name": vi_path.name,
            "stem": callee_stem,
            "source": "vilib" if vilib else "local",
            "sha256": hashlib.sha256(vi_path.read_bytes()).hexdigest()
            if vi_path.is_file() else None,
        },
        "link": link,
        "connector": {
            "conp_index": conn.get("conp_index"),
            "connector_flat_type_id": _hex_ft(conn.get("connector_flat_type_id")),
            "pattern": conn.get("pattern"),
            "con_id": conn.get("con_id"),
            "conPane_uid": conn.get("conPane_uid"),
            "slot_count": conn.get("slot_count"),
            "cons_total": conn.get("cons_total"),
            "terminal_count": declared,
        },
        "signature": signature,
        "signature_kind": signature_kind,
        "terminals": terminals,
        "caller": {
            "name": caller_name,
            "mode": mode,
            "controls": controls,
            "term_map": term_map,
            "fp_control_uids": FP_CONTROL_UIDS if mode == "param" else
            {"out": FP_CONTROL_UIDS["out"]},
            "wiring": wiring,
        },
        "type_import": {
            "count": tdoc.get("count"),
            "roots": roots,
            "import_order": import_order,
            "assignments": remap.get("assignments", []),
            "next_ftid": remap.get("next_ftid"),
            "violations": remap.get("violations", []),
            "stats": remap.get("stats", {}),
            "missing": missing,
        },
        "donor": _donor_block(),
        "donor_fit": fit,
        "donor_candidates": [{
            "donor_id": row["donor_id"],
            "donor_dir": row["donor_dir"],
            "iuse_uid": row["iuse_uid"],
            "label": row["label"],
            "fit": row["fit"],
            "pattern": row["pattern"],
            "con_id": row["con_id"],
            "source_vi": row["source_vi"],
            "diff": row["diff"],
        } for row in candidates[:10]],
        "donor_index": {
            "path": str(donor_index.path) if donor_index else None,
            "schema": DONOR_INDEX_SCHEMA if donor_index else None,
            "donors": donor_index.summary.get("donors") if donor_index else 0,
            "missing": index_missing,
        },
        "slot_map": slot_map,
        "support": {t["kind"]: support_for(t["kind"])
                    for t in sorted(terminals, key=lambda t: t["kind"])},
        "capabilities": {
            "plan_ready": plan_ready,
            "build_ready": build_ready,
            "call_gen_ready": build_ready,
            "build_reasons": sorted({b["code"] for b in build_blockers}),
        },
        "blockers": blockers,
        "blocker_codes": codes,
        "plan_blocker_codes": sorted({b["code"] for b in plan_blockers}),
        "build_blocker_codes": sorted({b["code"] for b in build_blockers}),
        "warnings": warnings,
        "plan_ready": plan_ready,
        "build_ready": build_ready,
        "call_gen_ready": build_ready,
    }
    return plan


def plan_for_vi(vi_path, vilib=False, name=None, timeout=300,
                donor_index=None, donor_index_path=None,
                use_donor_index=True):
    """读 callee + 构造计划（会启动 vi_ir 子进程，纯离线）。"""
    return build_plan(load_callee_doc(vi_path, timeout=timeout),
                      vi_path, vilib=vilib, name=name,
                      donor_index=donor_index,
                      donor_index_path=donor_index_path,
                      use_donor_index=use_donor_index)


def plan_from_json(path, donor_index=None, donor_index_path=None,
                   use_donor_index=True):
    """从已保存的 vi_ir JSON（含 --types）构造计划。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    vi_path = Path(data.get("vi") or "<unknown>.vi")
    return build_plan(data, vi_path, donor_index=donor_index,
                      donor_index_path=donor_index_path,
                      use_donor_index=use_donor_index)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def format_plan(plan):
    """人读摘要（确定性）。"""
    c = plan["connector"]
    lines = [
        "CALL_PLAN=%s (plan_ready=%s build_ready=%s)"
        % ("OK" if plan["call_gen_ready"] else "BLOCKED",
           "yes" if plan["plan_ready"] else "no",
           "yes" if plan["build_ready"] else "no"),
        "CALLEE=%s source=%s terminals=%d slots=%s pattern=%s conId=%s"
        % (plan["callee"]["name"], plan["callee"]["source"],
           c["terminal_count"], c["slot_count"], c["pattern"], c["con_id"]),
        "SIGNATURE=%s" % plan["signature"]["key"],
    ]
    for t in plan["terminals"]:
        lines.append("  TERM slot=%d %-6s %-12s %-16s control=%s zh=%s"
                     % (t["slot"], t["direction"], t["type"], t["type_flat"],
                        t["control"]["name"], t["control"]["zh"]))
    if plan["caller"]["mode"]:
        lines.append("MODE=%s TERM_MAP=%s"
                     % (plan["caller"]["mode"],
                        json.dumps(plan["caller"]["term_map"], sort_keys=True)))
    ti = plan["type_import"]
    lines.append("TYPE_IMPORT=count=%s roots=%d import_order=%s "
                 "reuse=%s append=%s"
                 % (ti["count"], len(ti["roots"]), len(ti["import_order"]),
                    ti["stats"].get("reuse", "-"), ti["stats"].get("append", "-")))
    donor = plan["donor"]
    lines.append("DONOR_FIT=%s" % plan["donor_fit"])
    if donor.get("name"):
        lines.append("DONOR=%s uid=%s term_count=%s pattern=%s dir=%s"
                     % (donor["name"], donor["uid"], donor["term_count"],
                        donor["call_site_pattern"], donor["extract_dir"]))
    else:
        lines.append("DONOR=(none)")
    if plan["blocker_codes"]:
        lines.append("BLOCKERS=%s" % ",".join(plan["blocker_codes"]))
        for b in plan["blockers"]:
            lines.append("  [x] %s(%s): %s"
                         % (b["code"], b.get("phase", "plan"), b["detail"]))
    else:
        lines.append("BLOCKERS=NONE")
    for w in plan["warnings"]:
        lines.append("  [warn] %s" % w)
    return lines


def dumps(plan):
    return json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True)


def format_matrix(rows):
    lines = ["TERMINAL_SUPPORT_MATRIX=1（plan/donor/fp_sample/build）"]
    for row in rows:
        lines.append("  %-8s plan=%-5s donor=%-5s fp_sample=%-5s build=%-5s"
                     % (row["kind"], row["plan"], row["donor"],
                        row["fp_sample"], row["build"]))
    return lines


def cmd_plan(args):
    callee = args.callee
    if not callee:
        raise CallPlanError("缺少 --callee（call_gen 的 plan --vilib 会提供默认 vi.lib callee）")
    donor_index_path = None if args.no_donor_index else args.donor_index
    plan = plan_for_vi(callee, vilib=args.vilib, name=args.name,
                       donor_index_path=donor_index_path,
                       use_donor_index=not args.no_donor_index)
    if args.json:
        # stdout 只放 JSON（便于管道/测试）；状态行统一走 stderr
        print(dumps(plan))
        print("CALL_GEN_READY=%s" % ("yes" if plan["call_gen_ready"] else "no"),
              file=sys.stderr)
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(dumps(plan) + "\n", encoding="utf-8")
            print("PLAN_JSON=%s" % out_path, file=sys.stderr)
    else:
        for line in format_plan(plan):
            print(line)
        print("CALL_GEN_READY=%s" % ("yes" if plan["call_gen_ready"] else "no"))
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(dumps(plan) + "\n", encoding="utf-8")
            print("PLAN_JSON=%s" % out_path)
    if args.strict and not plan["call_gen_ready"]:
        return EXIT_BLOCKED
    return EXIT_OK


def cmd_matrix(args):
    rows = signature_matrix()
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        for line in format_matrix(rows):
            print(line)
    return EXIT_OK


def main(argv=None):
    ap = argparse.ArgumentParser(description="调用规划层（call_plan）：callee 端子表 "
                                             "→ 调用计划（离线）")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan", help="生成调用计划")
    p.add_argument("--callee", default="", help="callee .vi 路径")
    p.add_argument("--vilib", action="store_true",
                   help="按 <vilib> 链接方式规划（callee 在 vi.lib 下）")
    p.add_argument("--name", default=None, help="caller 名称（默认 <callee>_caller）")
    p.add_argument("--json", action="store_true", help="stdout 打完整 JSON 计划")
    p.add_argument("--out", default=None, help="把 JSON 计划写到文件")
    p.add_argument("--strict", action="store_true",
                   help="计划未就绪时返回 3（BLOCKED）")
    p.add_argument("--donor-index", default=None,
                   help="donor 索引路径（默认 gen/scan/refs/donor_index.json）")
    p.add_argument("--no-donor-index", action="store_true",
                   help="不读 donor 索引（用于验证索引缺失时的行为）")
    m = sub.add_parser("matrix", help="打印端子类型支持矩阵")
    m.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "matrix":
        return cmd_matrix(args)
    if args.cmd != "plan":
        ap.print_help()
        return EXIT_USAGE
    try:
        return cmd_plan(args)
    except CallPlanError as exc:
        print("CALL_PLAN=ERROR %s" % exc)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
