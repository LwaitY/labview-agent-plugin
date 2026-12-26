#!/usr/bin/env python
"""M4-a 组件 VI 的 GUI 工单生成器（纯离线、零 COM）。

背景
----
M4-a 的 6 个 P0 组件 VI（及 P1 8 个）**只能在 LabVIEW GUI 里手工造**：连接器不能
文件级新建，Pattern/conId 只能从"端子类型组合完全相同"的 GUI 模板成对复制
（D-006 / D-014）。用户不常开机，所以每次开 LabVIEW 必须一次到位——本工具把
`components/registry.json` 渲染成可照抄的工单：

    gen/tmp/workorders/<id>.md     每组件一份（控件表 / 连接器要求 / 验证命令 / 失败判据 / 回贴）
    gen/tmp/workorders/INDEX.md    推荐执行顺序 + 预计分钟数（--index）

约束：只读 registry，不写 registry，不调 LabVIEW，不联网，不 git；输出不含时间戳，
两次运行逐字节一致（幂等）。控制台只打 ASCII，避免 GBK 控制台乱码。

用法
----
    python -X utf8 tools/workorder.py --p0 --index
    python -X utf8 tools/workorder.py --id util.wait_ms
    python -X utf8 tools/workorder.py --category util --out gen/tmp/workorders
    python -X utf8 tools/workorder.py --id util.wait_ms --no-template-candidates   # 跳过 §3.5

每份工单第 3.5 节 = 「采样模板候选」：离线用 `tools/vi_ir.py` 扫 `gen/templates/*.vi` 与
`components/vi/**/*.vi`，按「每端子类型家族 + 方向」与目标签名比对，给出
「完全同签名 / 部分相同（逐条差异）/ 无」并区分「已验证采样」与「待 G2 手工确认」。

退出码：0 OK / 2 用法 / 3 选择器无效（未知 id、未知 category） / 4 registry 不可用。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REGISTRY_PATH = REPO / "components" / "registry.json"
DEFAULT_OUT = REPO / "gen" / "tmp" / "workorders"

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_SELECTOR = 3
EXIT_REGISTRY = 4

#: P0 6 个（docs/COMPONENTS_SPEC.md §4）；registry 暂无 priority 字段，故在此固化，
#: 并允许 registry 条目用可选 "priority": "P0" 覆盖/扩展（未来迁移用）。
P0_IDS = (
    "util.wait_ms",
    "file.write_text",
    "file.read_text",
    "util.elapsed_ms",
    "python.exec_capture",
    "python.exec_json",
)

#: registry 类型 → GUI 里该放什么控件（输入/输出分别给词）。
#: 键是 registry 的 terminals[].type，值 = (输入控件名, 显示控件名, 签名 token 提示)。
TYPE_TO_LV = {
    "I32": ("数值输入控件（Numeric Control，表示法 I32）", "数值显示控件（Numeric Indicator，I32）"),
    "DBL": ("数值输入控件（Numeric Control，表示法 DBL）", "数值显示控件（Numeric Indicator，DBL）"),
    "U16": ("数值输入控件（Numeric Control，表示法 U16）", "数值显示控件（Numeric Indicator，U16）"),
    "U32": ("数值输入控件（Numeric Control，表示法 U32）", "数值显示控件（Numeric Indicator，U32）"),
    "String": ("字符串输入控件（String Control）", "字符串显示控件（String Indicator）"),
    "Path": ("路径输入控件（Path Control）", "路径显示控件（Path Indicator）"),
    "Timestamp": ("时间戳输入控件（Timestamp Control）", "时间戳显示控件（Timestamp Indicator）"),
    "Error Cluster": ("错误簇控件（error in：布尔 status + I32 code + 字符串 source）",
                      "错误簇控件（error out，与 error in 同构）"),
    "VISA Refnum": ("VISA 会话控件（VISA Session Refnum Control）", "VISA 会话显示控件（VISA Session Indicator）"),
    "Dbl Array": ("二维 DBL 数组控件（Numeric Array，2D DBL）", "二维 DBL 数组显示控件（2D DBL Indicator）"),
    "Bool": ("布尔输入控件（Boolean Control，真/T）", "布尔显示控件（Boolean Indicator，真/T）"),
}

#: 签名 token：让"类型组合签名"单行可读（D-014 要求的不是端子数，而是每端子 Type + 方向）。
SIGNATURE_TOKEN = {
    "I32": "I32",
    "DBL": "DBL",
    "U16": "U16",
    "U32": "U32",
    "String": "String",
    "Path": "Path",
    "Timestamp": "Timestamp",
    "Error Cluster": "ErrorCluster",
    "VISA Refnum": "VISARefnum",
    "Dbl Array": "DblArray",
    "Bool": "Bool",
}

DIR_TEXT = {"in": "输入（Control）", "out": "输出（Indicator）"}
DIR_TOKEN = {"in": "in", "out": "out"}

#: registry 类型 → vi_ir 端子类型家族（两者命名不同：I32↔NumInt32、Dbl Array↔Array…）。
#: D-014 的「同签名」按家族 + 方向比较；未映射的原样参与比较（差异会被显式列出）。
FAMILY_BY_REGISTRY = {
    "I32": "NumInt32",
    "DBL": "NumFloat64",
    "U16": "NumUInt16",
    "U32": "NumUInt32",
    "String": "String",
    "Path": "Path",
    "Timestamp": "Timestamp",
    "Error Cluster": "Cluster",
    "VISA Refnum": "Refnum",
    "Dbl Array": "Array<NumFloat64>",
}

#: vi_ir `connector.terminals[].type` → 家族；只列入已实测过的名字，其余原样保留。
#: 注：`Cluster`（error cluster）尚未在本机模板里实测，G2 造出首个含 error 的采样时校正。
FAMILY_BY_VI_IR = {
    "NumInt32": "NumInt32",
    "NumUInt16": "NumUInt16",
    "NumUInt32": "NumUInt32",
    "NumFloat64": "NumFloat64",
    "String": "String",
    "Path": "Path",
    "Bool": "Bool",
    "Timestamp": "Timestamp",
    "Cluster": "Cluster",
    "Refnum": "Refnum",
    "Array": "Array",
}

#: 已验证采样（GUI 手工造、连接器被本机实测过）。其余一律标「待 G2 手工确认」。
VERIFIED_SAMPLES = {
    "sub_add_template.vi": "BASELINES S0.7 / D-006：3 端子 (pattern=0x10, conId=4802) 已实测",
}

#: 候选 VI 扫描范围（gen/extract 里只有 XML、没有 .vi，故不扫；components/vi 供 G2 造好后复用）。
CANDIDATE_GLOBS = ("gen/templates/*.vi", "components/vi/**/*.vi")

#: D-016：连接器采样的权威登记表（模板扫描只是「参考」，是否已验证以本文件为准）。
DEFAULT_SAMPLES = REPO / "components" / "samples.json"

#: D-018：FP 控件采样的权威登记表（与连接器采样分表；同样「登记 ≠ 可造」）。
DEFAULT_FP_SAMPLES = REPO / "components" / "fp_samples.json"

#: registry 端子类型 → samples.json canonical 类型名（与 tools/samples.py 的 TYPE_MAP 对齐；
#: 注意 error cluster 在采样口径里是 `ErrorCluster`，在 vi_ir 口径里是 `Cluster`，两者不可混用）。
SAMPLES_KIND = {
    "I32": "NumInt32",
    "U32": "NumUInt32",
    "U16": "NumUInt16",
    "DBL": "NumFloat64",
    "NumFloat64": "NumFloat64",
    "String": "String",
    "Path": "Path",
    "Bool": "Boolean",
    "Boolean": "Boolean",
    "Dbl Array": "Array<NumFloat64>",
    "VISA Refnum": "Refnum",
    "Timestamp": "Timestamp",
    "Error Cluster": "ErrorCluster",
    "Cluster": "Cluster",
}

REQUIRED_KEYS = ("id", "name_zh", "category", "vi_path", "connector", "terminals", "verified")
TERMINAL_KEYS = ("name", "dir", "type")


class SelectorError(Exception):
    """未知 --id / --category（rc=3）。"""


class RegistryError(Exception):
    """registry 缺失或结构不合法（rc=4）。"""


# ---------------------------------------------------------------- registry


def load_registry(path: Path = REGISTRY_PATH) -> dict:
    """读并做最小结构校验；错在 registry 本身 → RegistryError。"""
    if not path.is_file():
        raise RegistryError(f"registry 不存在：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"registry 解析失败：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("components"), list):
        raise RegistryError("registry 顶层必须是 {components: [...]}")
    seen = set()
    for comp in data["components"]:
        if not isinstance(comp, dict):
            raise RegistryError(f"registry 条目不是对象：{comp!r}")
        missing = [key for key in REQUIRED_KEYS if key not in comp]
        if missing:
            raise RegistryError("组件 {:r} 缺字段：{}".format(comp.get("id"), ", ".join(missing)))
        if comp["id"] in seen:
            raise RegistryError("组件 id 重复：{}".format(comp["id"]))
        seen.add(comp["id"])
        if not isinstance(comp["terminals"], list) or not comp["terminals"]:
            raise RegistryError("组件 {} 的 terminals 必须是非空列表".format(comp["id"]))
        for term in comp["terminals"]:
            bad = [key for key in TERMINAL_KEYS if key not in term]
            if bad:
                raise RegistryError("组件 {} 端子 {:r} 缺字段：{}".format(comp["id"], term, ", ".join(bad)))
            if term["dir"] not in DIR_TEXT:
                raise RegistryError("组件 {} 端子 {:r} 的 dir 必须是 in/out".format(comp["id"], term["name"]))
    return data


def component_id(comp: dict) -> str:
    return str(comp["id"])


def is_p0(comp: dict) -> bool:
    return comp.get("priority") == "P0" or component_id(comp) in P0_IDS


def data_terminal_count(comp: dict) -> int:
    """数据端子数 = 不含 error in/out 的端子数（难度排序的第一关键字）。"""
    return sum(1 for term in comp["terminals"] if term["type"] != "Error Cluster")


def total_terminal_count(comp: dict) -> int:
    return len(comp["terminals"])


def type_text(term: dict) -> tuple[str, str]:
    """returns (控件列文字, 未知类型提示)；未知类型返回带 ⚠ 的占位并由调用方标红。"""
    in_text, out_text = TYPE_TO_LV.get(term["type"], ("", ""))
    if not in_text:
        return ("（registry 类型 {!r} 未映射，请人工确认）".format(term["type"]), "unknown")
    return (in_text if term["dir"] == "in" else out_text, "")


def signature(comp: dict) -> str:
    tokens = []
    for term in comp["terminals"]:
        token = SIGNATURE_TOKEN.get(term["type"], "Unknown")
        tokens.append("{}({})".format(token, term["dir"]))
    return " + ".join(tokens)


def signature_lines(comp: dict) -> list[str]:
    return [
        "| {} | `{}` | {} | {} | `{}` |".format(
            index,
            term["name"],
            DIR_TOKEN[term["dir"]],
            term["type"],
            SIGNATURE_TOKEN.get(term["type"], "Unknown"),
        )
        for index, term in enumerate(comp["terminals"], start=1)
    ]


def default_text(term: dict) -> str:
    """默认值列：registry 有 default 就照抄；否则按类型/方向给可执行提示。"""
    if "default" in term:
        return "`{}`（registry 默认）".format(term["default"])
    if term["type"] == "Error Cluster":
        return "status=F、code=0、source=空" if term["dir"] == "in" else "（框图输出；无错误时 status=F）"
    if term["dir"] == "out":
        return "（框图里写入，无需设默认）"
    if term.get("required"):
        return "（必填，无默认）"
    return "（可选，无默认）"


def vi_rel_path(comp: dict) -> str:
    return str(comp["vi_path"]).replace("\\", "/")


def vi_stem(comp: dict) -> str:
    return Path(vi_rel_path(comp)).stem


def expected_minutes(comp: dict) -> int:
    """GUI 工时粗估：基线 8 分钟 + 每数据端子 6 分钟 + VISA/数组加成。"""
    minutes = 8 + 6 * data_terminal_count(comp)
    types = {term["type"] for term in comp["terminals"]}
    if "VISA Refnum" in types:
        minutes += 4
    if "Dbl Array" in types:
        minutes += 3
    return minutes


# ---------------------------------------------------------------- 渲染


def _deps_text(comp: dict) -> str:
    deps = comp.get("depends_on") or []
    return "、".join(str(dep) for dep in deps) if deps else "无"


def _examples_text(comp: dict) -> str:
    examples = comp.get("examples") or []
    if not examples:
        return "（registry 未提供）"
    return " / ".join(f"`{item}`" for item in examples)


def _risks_text(comp: dict) -> str:
    risks = comp.get("risks") or []
    if not risks:
        return "- 无登记风险。"
    return "\n".join(f"- {risk}" for risk in risks)


# ---------------------------------------------------------------- 采样候选（§3.5）
#
# 用途：D-014 禁止按端子数推断 Pattern/conId，必须从「每端子 Type + 方向完全相同」的
# GUI 模板成对复制。本段用 vi_ir 静态扫描 `gen/templates/*.vi` 与 `components/vi/**/*.vi`，
# 把每个候选与目标组件的签名做多重集比对，输出「完全同签名 / 部分相同（逐条差异）/ 无」，
# 并区分「已验证采样」与「待 G2 手工确认」——没有同签名时明确要求 GUI 新建采样，不许猜。

_CANDIDATES: list[dict] | None = None
_CANDIDATES_SKIPPED_UNSAFE = 0
_VI_IR_MODULE = None
_SAMPLES_MODULE = None
_FP_SAMPLES_MODULE = None


def _vi_ir(repo: Path = REPO):
    """延迟导入 tools/vi_ir.py（只有需要候选表时才 import；失败返回 None）。"""
    global _VI_IR_MODULE
    if _VI_IR_MODULE is not None:
        return _VI_IR_MODULE
    tools_dir = str(repo / "tools")
    try:
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import vi_ir  # noqa: PLC0415 — 延迟导入，避免每次运行都解包 pylabview

        _VI_IR_MODULE = vi_ir
    except (ImportError, OSError):
        _VI_IR_MODULE = None
    return _VI_IR_MODULE


def _vi_ir_dir(direction: object) -> str:
    """vi_ir 的 direction（input/output）→ 本工具的 in/out。"""
    return "in" if str(direction) == "input" else "out"


def _family_base(name: object) -> str:
    """`Array<NumFloat64>` → `Array`（D-017：家族比较只看基础名）。"""
    return str(name).split("<", 1)[0]


def _family_of_vi_ir(type_name: object) -> str:
    mapped = FAMILY_BY_VI_IR.get(str(type_name))
    return mapped if mapped else _family_base(type_name)


def component_family(comp: dict) -> dict[tuple[str, str], int]:
    """目标组件的签名多重集：(家族, in/out) → 端子数。"""
    counts: dict[tuple[str, str], int] = {}
    for term in comp["terminals"]:
        key = (_family_base(FAMILY_BY_REGISTRY.get(term["type"], term["type"])),
               DIR_TOKEN[term["dir"]])
        counts[key] = counts.get(key, 0) + 1
    return counts


def _counter(signature: list[list[str]]) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for family, direction in signature:
        key = (family, direction)
        counts[key] = counts.get(key, 0) + 1
    return counts


def compare_family(target: dict, candidate: dict) -> tuple[str, list[str]]:
    """返回 (判定, 差异列表)：完全同签名 / 部分相同 / 无。"""
    if not candidate:
        return "无", ["该 VI 没有已分配端子（多为 12 空槽），不能当采样"]
    if candidate == target:
        return "完全同签名", []
    diffs = []
    for key in sorted(set(target) | set(candidate)):
        delta = candidate.get(key, 0) - target.get(key, 0)
        family, direction = key
        if delta > 0:
            diffs.append(f"多 {family}({direction})×{delta}")
        elif delta < 0:
            diffs.append(f"缺 {family}({direction})×{-delta}")
    return "部分相同", diffs


def _sig_text(signature: list[list[str]]) -> str:
    return "+".join(f"{family}({direction})" for family, direction in signature) or "（无端子）"


def scan_candidates(repo: Path = REPO) -> list[dict]:
    """扫描候选 VI 的连接器（vi_ir 静态提取，按路径排序 → 输出确定）。

    路径含中文/空格的 VI 直接跳过（工单路径纪律：LabVIEW/cscript 断链风险），
    跳过数记在 `_CANDIDATES_SKIPPED_UNSAFE`。
    """
    global _CANDIDATES, _CANDIDATES_SKIPPED_UNSAFE
    if _CANDIDATES is not None:
        return _CANDIDATES
    paths: list[Path] = []
    seen: set[Path] = set()
    for pattern in CANDIDATE_GLOBS:
        for path in sorted(repo.glob(pattern)):
            if path not in seen:
                seen.add(path)
                paths.append(path)
    # 跨两个 glob 合起来再排序（不能只各排各的：components/vi/**.vi 会排在 gen/templates 之后）
    paths.sort(key=lambda item: rel_display(item).casefold())
    candidates: list[dict] = []
    _CANDIDATES_SKIPPED_UNSAFE = 0
    vi_ir = _vi_ir(repo)
    if vi_ir is None:
        return [{"path": "-", "name": "-", "error": "tools/vi_ir.py 不可导入（缺 pylabview？）"}]
    for path in paths:
        display = rel_display(path)
        if not display.isascii() or " " in display:
            _CANDIDATES_SKIPPED_UNSAFE += 1
            continue
        item: dict = {
            "path": display,
            "name": path.name,
            "error": None,
            "terminal_count": 0,
            "cons_total": 0,
            "pattern": "-",
            "signature": [],
            "family": {},
        }
        try:
            ir = vi_ir.analyze(path)
        except Exception as exc:  # noqa: BLE001 — 单个坏 VI 不能拖垮整份工单
            item["error"] = f"{type(exc).__name__}: {exc}"
            candidates.append(item)
            continue
        conn = ir.get("connector") or {}
        terms = conn.get("terminals") or []
        item["terminal_count"] = int(conn.get("terminal_count") or len(terms))
        item["cons_total"] = conn.get("cons_total")
        item["pattern"] = conn.get("pattern") or "-"
        item["signature"] = [[_family_of_vi_ir(t.get("type")), _vi_ir_dir(t.get("direction"))] for t in terms]
        item["family"] = _counter(item["signature"])
        candidates.append(item)
    _CANDIDATES = candidates
    return candidates


# ---------------------------------------------------------------- samples.json（D-016）


def _samples_mod():
    """延迟导入 tools/samples.py（只有要登记状态时付代价；失败返回 None）。"""
    global _SAMPLES_MODULE
    if _SAMPLES_MODULE is not None:
        return _SAMPLES_MODULE
    tools_dir = str(REPO / "tools")
    try:
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import samples  # noqa: PLC0415 — 延迟导入

        _SAMPLES_MODULE = samples
    except (ImportError, OSError):
        _SAMPLES_MODULE = None
    return _SAMPLES_MODULE


def component_signature_string(comp: dict) -> str:
    """组件的（类型, 方向）多重集 → samples.json 的 canonical 签名串（升序、`|` 分隔）。

    类型名走 `SAMPLES_KIND`（与 `tools/samples.py` 的 `TYPE_MAP` 对齐），方向 `in/out` →
    `input/output`；这是 D-016 里 `signature` 字段的正式形态。
    """
    terms: list[str] = []
    direction_map = {"in": "input", "out": "output"}
    for term in comp["terminals"]:
        kind = SAMPLES_KIND.get(term["type"], term["type"])
        direction = direction_map.get(term["dir"], term["dir"])
        terms.append(f"{kind}:{direction}")
    return "|".join(sorted(terms))


def load_sample_doc(samples_path: Path | None = None) -> tuple[dict | None, str | None]:
    """读 components/samples.json（默认 D-016 权威表）；返回 (doc, error)，不抛异常。"""
    mod = _samples_mod()
    if mod is None:
        return None, "tools/samples.py 不可导入"
    path = Path(samples_path) if samples_path else DEFAULT_SAMPLES
    if not path.is_file():
        return None, f"samples.json 不存在：{rel_display(path)}"
    try:
        doc = mod.load_samples(path)
    except Exception as exc:  # noqa: BLE001 — 坏文件要在工单里写成「不可用」，不拖垮生成
        return None, f"{type(exc).__name__}: {exc}"
    problems = mod.check_samples(doc)
    if problems:
        return None, "samples.json 校验失败：" + "；".join(problems[:3])
    return doc, None


def sample_status(comp: dict, samples_path: Path | None = None) -> dict:
    """该组件在 samples.json 里的登记状态：verified / synthetic / partial / none / unknown。

    - `verified`：有同签名条目且 `verified_at` 非空（G2 真机确认过 Pattern/conId）；
    - `synthetic`：有同签名条目但 `verified_at` 为空（离线骨架登记，**不能当真**）；
    - `partial`：没有同签名条目，但有同端子数的采样（差异列在 `diff`）；
    - `none`：连同端子数的都没有 → 必须 GUI 新建；
    - `unknown`：samples.json 不可用（`error` 给原因）。
    """
    signature = component_signature_string(comp)
    info: dict = {
        "signature": signature,
        "status": "unknown",
        "source": rel_display(DEFAULT_SAMPLES),
        "registered": 0,
        "verified": 0,
        "sample_vi": None,
        "pattern": None,
        "conId": None,
        "verified_at": None,
        "diff": [],
        "error": None,
    }
    doc, error = load_sample_doc(samples_path)
    if doc is None:
        info["error"] = error
        return info
    mod = _samples_mod()
    samples = doc.get("samples") or []
    exact = [item for item in samples if item.get("signature") == signature]
    verified = [item for item in exact if item.get("verified_at")]
    info["registered"] = len(exact)
    info["verified"] = len(verified)
    same_count = [
        item
        for item in samples
        if mod.signature_count(item.get("signature", "")) == mod.signature_count(signature)
    ]
    # 同签名条目零差异；partial（无同签名）才列最近候选差异，避免污染 verified 工单。
    if not exact:
        for item in same_count:
            for line in mod.diff_signatures(signature, item.get("signature", "")):
                if line not in info["diff"]:
                    info["diff"].append(line)
    entry = verified[0] if verified else (exact[0] if exact else None)
    if verified:
        info["status"] = "verified"
    elif exact:
        info["status"] = "synthetic"
    else:
        info["status"] = "partial" if same_count else "none"
    if entry is not None:
        info.update(
            {
                "sample_vi": entry.get("sample_vi"),
                "pattern": entry.get("pattern"),
                "conId": entry.get("conId"),
                "verified_at": entry.get("verified_at"),
            }
        )
    return info


def sample_status_section(comp: dict, samples_path: Path | None = None) -> list[str]:
    """§3.5.1：samples.json 的权威登记状态（静态文本，无时间戳 → 幂等）。"""
    status = sample_status(comp, samples_path)
    cid = component_id(comp)
    lines = [
        "### 3.5.1 采样登记状态（`components/samples.json`，权威；D-016）",
        "",
        f"- 目标签名（canonical）：`{status['signature']}`",
        f"- 登记来源：`{status['source']}`；命中同签名 {status['registered']} 条，其中已验证 "
        f"{status['verified']} 条",
    ]
    kind = status["status"]
    if kind == "verified":
        lines.append(
            f"- 状态：**✅ 已验证采样** —— `{status['sample_vi']}` "
            f"（Pattern=`{status['pattern']}`, conId=`{status['conId']}`, "
            f"verified_at=`{status['verified_at']}`）"
        )
        lines.append(
            "- 做法：按第 3 节槽位顺序，从该采样**成对复制** `Pattern` 与 `conId`（D-014），"
            "然后直接在本 VI 的控件上动手（控件必须逐字同名）。"
        )
    elif kind == "synthetic":
        lines.append(
            f"- 状态：**⚠ 已登记但未真机确认（synthetic）** —— `{status['sample_vi']}`；"
            "`verified_at` 为空，Pattern/conId 来自离线骨架，**不能当真**"
        )
        lines.append(
            "- 待采集：G2 在 GUI 里搭一次同签名采样 VI（控件照第 1 节摆、逐字命名、拖好连接器），"
            "跑下面的命令登记（或对已有条目补 `verified_at`），再回来造目标 VI。"
        )
    elif kind == "partial":
        lines.append(
            "- 状态：**待采集** —— samples.json 里没有同签名条目（有同端子数的采样，差异见下）"
        )
        if status["diff"]:
            lines.append("- 差异（相对最接近的采样）：" + "；".join(f"`{d}`" for d in status["diff"]))
        lines.append(
            "- 待采集：**需在 GUI 里新建**同签名采样 VI（控件照第 1 节摆、逐字命名、拖好连接器），"
            "登记后把 `Pattern`/`conId` 填回第 3 节；**不许按端子数猜**（D-014）。"
        )
    elif kind == "none":
        lines.append(
            "- 状态：**待采集** —— samples.json 里没有同签名、也没有同端子数的采样 → "
            "**需在 GUI 里新建**一个采样 VI（控件照第 1 节摆、逐字命名、拖好连接器）"
        )
    else:
        lines.append(f"- 状态：**⚠ 无法判定** —— samples.json 不可用：{status['error']}")
        lines.append(
            "- 处理：先修好登记表再回来（`python -X utf8 tools\\samples.py validate`），"
            "否则工单里的采样路径不可信。"
        )
    lines.extend(
        [
            "",
            "- 登记 / 复核命令（G2 在 GUI 里做好采样 VI 后跑）：",
            "",
            "```powershell",
            "# 用 vi_ir 从采样 VI 自动登记（--id 会校验签名与目标组件一致）",
            f"python -X utf8 tools\\samples.py add --vi gen\\templates\\sample_{cid.replace('.', '_')}.vi "
            f"--id {cid} --source \"<谁采的>\"",
            "# 复核：exact/partial/none + 差异",
            f"python -X utf8 tools\\samples.py lookup --id {cid}",
            "```",
            "",
        ]
    )
    return lines


# ---------------------------------------------------------------- FP 控件采样（D-018）


def _fp_samples_mod():
    """延迟导入 tools/fp_samples.py（只有要 FP 证据时付代价；失败返回 None）。"""
    global _FP_SAMPLES_MODULE
    if _FP_SAMPLES_MODULE is not None:
        return _FP_SAMPLES_MODULE
    tools_dir = str(REPO / "tools")
    try:
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import fp_samples  # noqa: PLC0415 — 延迟导入

        _FP_SAMPLES_MODULE = fp_samples
    except (ImportError, OSError):
        _FP_SAMPLES_MODULE = None
    return _FP_SAMPLES_MODULE


def load_fp_doc(fp_path: Path | None = None) -> tuple[dict | None, str | None]:
    """读 components/fp_samples.json（D-018 权威表）；返回 (doc, error)，不抛异常。"""
    mod = _fp_samples_mod()
    if mod is None:
        return None, "tools/fp_samples.py 不可导入"
    path = Path(fp_path) if fp_path else DEFAULT_FP_SAMPLES
    if not path.is_file():
        return None, f"fp_samples.json 不存在：{rel_display(path)}"
    try:
        doc = mod.load_doc(path)
    except Exception as exc:  # noqa: BLE001 — 坏文件写成「不可用」，不拖垮生成
        return None, f"{type(exc).__name__}: {exc}"
    problems = mod.check_fp_samples(doc)
    if problems:
        return None, "fp_samples.json 校验失败：" + "；".join(problems[:3])
    return doc, None


def fp_requirement_status(comp: dict, fp_path: Path | None = None) -> dict:
    """该组件每个端子在 fp_samples.json 里的 FP 控件登记情况（D-018）。

    返回 `{rows: [...], registered: n, verified: n, total: n, error: str|None, source: str}`。
    每行：`{name, dir, type, kind, control, entry|None}`；`entry` 命中按 (kind, direction)。
    """
    info: dict = {
        "rows": [],
        "registered": 0,
        "verified": 0,
        "total": 0,
        "error": None,
        "source": rel_display(DEFAULT_FP_SAMPLES),
    }
    doc, error = load_fp_doc(fp_path)
    entries = (doc or {}).get("samples") or []
    direction_map = {"in": "input", "out": "output"}
    for term in comp["terminals"]:
        kind = SAMPLES_KIND.get(term["type"], term["type"])
        direction = direction_map.get(term["dir"], term["dir"])
        entry = next(
            (
                item
                for item in entries
                if item.get("kind") == kind and item.get("direction") == direction
            ),
            None,
        )
        control_text, _unknown = type_text(term)
        info["rows"].append(
            {
                "name": term["name"],
                "dir": term["dir"],
                "type": term["type"],
                "kind": kind,
                "direction": direction,
                "control": control_text,
                "entry": entry,
            }
        )
        info["total"] += 1
        if entry is not None:
            info["registered"] += 1
            if entry.get("verified_at"):
                info["verified"] += 1
    info["error"] = error
    return info


def fp_requirement_section(comp: dict, fp_path: Path | None = None) -> list[str]:
    """§1.1：每个端子需要的 FP 控件在 fp_samples.json 里的登记证据（D-018，静态文本）。"""
    status = fp_requirement_status(comp, fp_path)
    lines = [
        "### 1.1 FP 控件采样证据（`components/fp_samples.json`，D-018）",
        "",
        f"- 登记表：`{status['source']}`；本工单需要 {status['total']} 个 FP 对象，"
        f"其中已登记 {status['registered']} 个、已验证 {status['verified']} 个",
        "",
        "| # | 端子名（FP 标签） | 规范 kind | 方向 | GUI 里选什么控件 | 登记状态 |",
        "| ---: | --- | --- | --- | --- | --- |",
    ]
    for index, row in enumerate(status["rows"], start=1):
        entry = row["entry"]
        if entry is None:
            cell = "**未登记** → 先在 Z1 采样后 `fp_samples.py add`"
        elif entry.get("verified_at"):
            cell = "✅ 已验证：`{}` @ `{}`".format(
                entry.get("control_name"), entry.get("sample_vi")
            )
        else:
            cell = "⚠ 已登记未验证：`{}` @ `{}`（`verified_at` 空，仅作命名/摆法参考）".format(
                entry.get("control_name"), entry.get("sample_vi")
            )
        lines.append(
            "| {} | `{}` | `{}` | {} | {} | {} |".format(
                index,
                row["name"],
                row["kind"],
                DIR_TEXT[row["dir"]],
                row["control"],
                cell,
            )
        )
    if status["error"]:
        lines.extend(["", f"> ⚠ fp_samples.json 不可用：{status['error']}"])
    lines.extend(
        [
            "",
            "> **登记 ≠ 可造（D-018）**：登记只说明「这种控件怎么摆、叫什么名字」，"
            "`gen/scripts/` 仍没有 fPDCO/ddoList/conNum 的写入代码，"
            "所以本 VI 的前面板**必须在 GUI 手工摆**；`tools/comp_fab.py` 的 "
            "`build_gate()` 也只认连接器采样，不被 FP 登记放宽。",
            "",
        ]
    )
    return lines


def candidate_section(
    comp: dict,
    repo: Path = REPO,
    samples_path: Path | None = None,
    include_reference: bool = True,
) -> list[str]:
    """§3.5 采样候选：3.5.1 权威登记状态（samples.json）+ 3.5.2 模板扫描参考（vi_ir）。

    `include_reference=False` 只省略 3.5.2 的 vi_ir 扫描（慢），**保留**权威的 3.5.1：
    登记状态是门禁事实，不能被「关掉参考表」连带关掉。
    """
    target = component_family(comp)
    rows: list[str] = []
    exact: list[dict] = []
    empty = 0
    broken = 0
    for cand in scan_candidates(repo) if include_reference else []:
        if cand.get("error"):
            broken += 1
            rows.append("| `{}` | – | – | – | 跳过 | {} |".format(cand["path"], cand["error"]))
            continue
        if not cand["family"]:
            empty += 1
            continue
        verdict, diffs = compare_family(target, cand["family"])
        if verdict == "完全同签名":
            exact.append(cand)
        sample = "已验证采样" if cand["name"] in VERIFIED_SAMPLES else "待 G2 手工确认"
        rows.append(
            "| `{}` | {} | `{}` | `{}` | {} | {} | {} |".format(
                cand["path"],
                cand["terminal_count"],
                cand["pattern"],
                _sig_text(cand["signature"]),
                verdict,
                sample,
                "；".join(diffs) if diffs else "—",
            )
        )
    lines = [
        "## 3.5 采样候选（D-014 不猜 / D-016 登记）",
        "",
        "> 本节的判定按「每端子类型家族 + 方向」多重集比较，**不看端子数**；"
        "顺序按连接器槽位（vi_ir 提取）。权威口径：3.5.1 的 `components/samples.json`"
        + ("；3.5.2 只是模板扫描参考（不代表已登记）。" if include_reference else "。"),
        "",
        *sample_status_section(comp, samples_path),
    ]
    if not include_reference:
        return lines
    lines.extend(
        [
            "### 3.5.2 模板扫描参考（`vi_ir` 静态扫描，非权威）",
            "",
            "> 扫描范围：`gen/templates/*.vi` + `components/vi/**/*.vi`（`gen/extract` 只有 XML、无 .vi）。"
            "表里的「采样状态」来自旧的手工名单（`VERIFIED_SAMPLES`），**是否已验证请以 3.5.1 为准**。",
            "",
            "| 候选 VI | terminal_count | pattern | 签名（槽位顺序） | 判定 | 采样状态 | 差异 |",
            "| --- | ---: | --- | --- | --- | --- | --- |",
            *rows,
            "",
        ]
    )
    if empty:
        lines.append(f"另有 {empty} 个 VI 连接器为空（12 槽 0 端子），不能当采样，已略过。")
    if broken:
        lines.append(f"有 {broken} 个 VI 用 vi_ir 解析失败（见上表「跳过」行）。")
    if _CANDIDATES_SKIPPED_UNSAFE:
        lines.append(
            f"另有 {_CANDIDATES_SKIPPED_UNSAFE} 个 VI 因路径含中文/空格被跳过（不可作为采样路径）。"
        )
    if exact:
        lines.append("")
        lines.append(
            "✅ 找到 **完全同签名** 采样：{} → 把路径填回第 3 节「采样模板路径」，"
            "按上表槽位顺序成对复制 `Pattern` 与 `conId`（D-014）。".format(
                "、".join("`{}`".format(item["path"]) for item in exact)
            )
        )
    else:
        lines.append("")
        lines.append(
            f"❌ **没有完全同签名的采样** → 需在 GUI 里新建 1 个 {total_terminal_count(comp)}-端子的临时采样 VI"
            "（控件照第 1 节摆、逐字命名），拖好连接器后跑 `tools\\vi_ir.py` 回读并记录 "
            "`pattern` / `con_id`，登记为采样后再造目标 VI；**不许按端子数猜**（D-014）。"
        )
    lines.append("")
    return lines


def render_workorder(
    comp: dict,
    with_candidates: bool = True,
    samples_path: Path | None = None,
    fp_samples_path: Path | None = None,
) -> str:
    """单组件工单 Markdown。不含时间戳（幂等）。"""
    cid = component_id(comp)
    stem = vi_stem(comp)
    rel = vi_rel_path(comp)
    n = total_terminal_count(comp)
    data_n = data_terminal_count(comp)
    minutes = expected_minutes(comp)
    sig = signature(comp)
    rel_win = rel.replace("/", "\\")
    sample = sample_status(comp, samples_path)
    if sample.get("status") == "verified":
        sample_line = (
            f"- 采样模板路径：`{sample['sample_vi']}`（D-016 已验证；"
            f"Pattern=`{sample['pattern']}`、conId=`{sample['conId']}` → 成对复制，D-014）"
        )
    elif sample.get("status") == "synthetic":
        sample_line = (
            f"- 采样模板路径：`{sample['sample_vi']}`（⚠ D-016 synthetic：`verified_at` 为空，"
            "Pattern/conId 未真机确认 → 先按 §3.5.1 补验证，别直接拿来用）"
        )
    else:
        sample_line = (
            "- 采样模板路径：`[待填：见 §3.5.1 登记状态；G2 在 GUI 里做出同签名采样并登记后，"
            "把路径写回本行]`"
        )

    rows = []
    for index, term in enumerate(comp["terminals"], start=1):
        control_text, unknown = type_text(term)
        if unknown:
            control_text = control_text + " ⚠"
        rows.append(
            "| {} | `{}` | {} | {} | {} | {} |".format(
                index, term["name"], DIR_TEXT[term["dir"]], term["type"], control_text, default_text(term)
            )
        )

    return "\n".join(
        [
            "# 工单：{}（{}）".format(cid, comp["name_zh"]),
            "",
            "> 生成器：`tools/workorder.py`（纯离线，零 COM）｜数据源：`components/registry.json`｜"
            "SOP：`docs/COMPONENT_AUTHORING_SOP.md` S1–S10",
            "> 用法：在 LabVIEW GUI 里照着本工单做；**不要**用脚本/XML 建连接器（D-006/D-014 已证死）。",
            "",
            "## 0. 一页速览",
            "",
            "| 项 | 值 |",
            "| --- | --- |",
            f"| 组件 id | `{cid}` |",
            "| 名称 | {} |".format(comp["name_zh"]),
            "| 类别 / 优先级 | `{}` / {} |".format(comp["category"], "P0" if is_p0(comp) else "P1"),
            f"| 目标 VI 路径 | `{rel}` |",
            f"| VI 名（FP 上显示 / 文件名） | `{stem}`（ASCII，无中文、无空格；**不要**另起中文名） |",
            f"| 端子总数 N（期望 `connector.terminal_count`） | {n}（其中数据端子 {data_n} 个，error in/out {n - data_n} 个） |",
            f"| 类型组合签名（D-014） | `{sig}` |",
            f"| 依赖 | {_deps_text(comp)} |",
            "| registry.connector | `{}` —— **占位值，不可当真（D-009），G2 用 vi_ir 回填** |".format(
                comp["connector"]
            ),
            "| 当前状态 | `verified={}`、`golden={}` → 造完按 S7/S10 再回填 |".format(
                json.dumps(comp["verified"]), json.dumps(comp.get("golden"))
            ),
            f"| 预计工时 | 约 {minutes} 分钟（含连接器拖拽与自检） |",
            "",
            "## 1. 前面板控件清单（顺序摆、名字逐字一致）",
            "",
            "| # | 端子名（FP 标签） | 方向 | 类型（registry） | GUI 里选什么控件 | 默认值 |",
            "| ---: | --- | --- | --- | --- | --- |",
            *rows,
            "",
            "摆放规则：数据输入 → `error in` → `error out`（error 贯穿全 VI）；"
            "**控件标签必须逐字等于第一列**——它是将来 `SetControlValue` / 生成器使用的 VI Server 名"
            "（改可见标题无效，见 SOP §4）。",
            "",
            *fp_requirement_section(comp, fp_path=fp_samples_path),
            "## 2. 组件职责（框图逻辑）",
            "",
            del_hint(comp),
            "",
            "## 3. 连接器要求（D-014：不许按端子数推断）",
            "",
            f"- 端子数：**{n}**；连接器类型组合签名：`{sig}`",
            "- 顺序（从上到下 / 从左到右，与第 1 节同序）：",
            "",
            "| 槽位 | 端子 | 方向 | 类型 | 签名 token |",
            "| ---: | --- | --- | --- | --- |",
            *signature_lines(comp),
            "",
            "> **禁止按端子数推断 Pattern/conId（D-014）**。同一个「端子数」可能对应多套 "
            "(Pattern, conId)：3 端子既有 `(0x10, 4802)`（全 NumFloat64）也有 `(0x19, 4803)`"
            "（Complex+UInt8→String）；1 槽 `(0x0, 4800)`、12 槽 `(0x78, 4815)`。"
            "必须从一个「端子类型组合与上表**完全相同**」的 GUI 模板 VI 成对复制 Pattern 与 conId；"
            "找不到同组合采样就报「无采样」，**不许猜**。",
            "",
            sample_line,
            "- 候选检查命令（看 `connector.terminals[].type/direction` 是否与第 1 节逐项一致）：",
            "",
            "```powershell",
            "python -X utf8 tools\\vi_ir.py gen\\templates\\file_write_template.vi --json",
            "```",
            "",
            "- 回填（S5b，D-009）：VI 造好后把 `connector.pattern` / `connector.con_id` / "
            "`connector.slot_count` / `connector.terminal_count` 记入 registry 的 `connector` 字段"
            "（字段 schema 由 Lead 定）。",
            "",
            *candidate_section(comp, samples_path=samples_path, include_reference=with_candidates),
            "## 4. 验证命令（逐条复制可跑，离线）",
            "",
            "> 本机可用 venv：`gen\\tmp\\.venv\\Scripts\\python.exe`（把 `python` 换成它即可）。",
            "",
            "```powershell",
            f"# ① 接口回读（第一道门禁）：期望 status=OK、connector.terminal_count=={n}",
            f"python -X utf8 tools\\vi_ir.py {rel_win} --json",
            "",
            "# ② 类型表闭包（--types 会多出 types 键，用于类型导入排查）",
            f"python -X utf8 tools\\vi_ir.py {rel_win} --json --types",
            "",
            "# ③ registry 离线校验（VI 存在后不再 blocked）",
            f"python -X utf8 gen\\scripts\\components.py validate {cid}",
            "",
            "# ④ D-010 双门禁体检（造完且 golden 非空后才会 rc=0）",
            f"python -X utf8 gen\\scripts\\components.py gate {cid}",
            "```",
            "",
            f"判据：`connector.terminal_count == {n}`、`terminals[].name/direction/type` 与第 1 节逐项一致、"
            "`degradations` 只允许 `vits_raw`。",
            "",
            "## 5. 失败判据（对应回哪一步）",
            "",
            "| 现象 | 含义 | 回哪一步 |",
            "| --- | --- | --- |",
            "| `vi_ir` 报 `no_conpane` | VI 没有连接器段 | 回 S2：确认右上连接器存在（新建 VI 默认 12 槽） |",
            "| `vi_ir` 报 `conpane_no_assignments` | 有槽位但 0 端子（12 空槽） | 回 S2：把控件逐个拖到连接器 |",
            f"| `connector.terminal_count != {n}` | 端子漏拖/多拖 | 回 S2，按第 1 节顺序重拖 |",
            "| `terminals[].name/direction/type` 不符 | 改名/方向/类型不一致 | 回 S2：控件标签逐字等于第 1 节 |",
            "| `components.py validate` 报 `MISSING_RUNTIME` | VI 文件不在目标路径 | 回 S1/S3（存对目录、ASCII 文件名） |",
            "| `components.py gate` rc=4（预期，G2 前必然） | `verified=false` 或 `golden=null` | 先做 S7 golden，再按 S10 置 true |",
            "| 保存失败 / broken 箭头 | VI 损坏 | 回 S1；坏 VI 会让 COM 假死约 60 s，先停手 |",
            "",
            "## 6. 完成后回贴（一行，粘回给 Lead）",
            "",
            "```text",
            f"{cid}: terminal_count={n} cons_total=<vi_ir 的 connector.cons_total> "
            "sha256=<vi_ir 的 source_sha256>",
            "```",
            "",
            "## 7. 完成定义（DoD）",
            "",
            f"- [ ] VI 存在，`vi_ir` 的 `status=OK`、`connector.terminal_count=={n}`",
            "- [ ] `terminals[].name/direction/type` 与第 1 节逐字一致",
            "- [ ] 连接器从同签名模板成对复制，第 3 节「采样模板路径」已填",
            "- [ ] S7 golden 快照通过，registry 填 `golden` / `verified_at` / `evidence`",
            "- [ ] S10 置 `verified: true`（D-007 的 bool；D-010 双门禁）",
            f"- [ ] `python -X utf8 gen\\scripts\\components.py gate {cid}` rc=0",
            "",
        ]
    )


def del_hint(comp: dict) -> str:
    """§2 组件职责：把 registry 的 name_zh/examples/risks 转成三行提示（不臆造逻辑）。"""
    lines = [
        "- 职责：{}（具体框图画法按 `docs/COMPONENTS_SPEC.md` 对应条目；本工单只保证接口）。".format(
            comp["name_zh"]
        ),
        f"- examples：{_examples_text(comp)}",
        "- 已登记风险：",
        _risks_text(comp),
    ]
    return "\n".join(lines)


def render_index(comps: list[dict], total_minutes: int) -> str:
    rows = []
    for pos, comp in enumerate(comps, start=1):
        cid = component_id(comp)
        rows.append(
            "| {} | `{}` | {} | {} | {} | {} | [{}]({}.md) |".format(
                pos,
                cid,
                comp["category"],
                data_terminal_count(comp),
                total_terminal_count(comp),
                expected_minutes(comp),
                cid,
                cid,
            )
        )
    p0_n = sum(1 for comp in comps if is_p0(comp))
    p1_n = len(comps) - p0_n
    return "\n".join(
        [
            "# M4-a 工单索引（推荐执行顺序）",
            "",
            "> 由 `tools/workorder.py --index` 从 `components/registry.json` 生成；"
            "**只读 registry**、不含时间戳（幂等）。",
            "> 顺序规则：**P0 先**（先打通 B 轴闭环），组内按「数据端子数」升序（不含 error in/out），"
            "同分按总端子数、再按 id。",
            "> 预计分钟数 = 8 + 6×数据端子数 + 4×(含 VISA Refnum) + 3×(含 Dbl Array)。",
            "",
            "| # | 组件 id | 类别 | 数据端子 | 总端子 | 预计分钟 | 工单 |",
            "| ---: | --- | --- | ---: | ---: | ---: | --- |",
            *rows,
            "",
            f"合计：**{len(comps)} 个**（P0 {p0_n} / P1 {p1_n}），预计约 **{total_minutes} 分钟**（约 {total_minutes / 60.0:.1f} 小时）。",
            "",
            f"执行建议：① 先做前 6 个 P0（一次开机约 {sum(expected_minutes(comp) for comp in comps if is_p0(comp)):.0f} 分钟可全部造完并自检）；"
            "② 每个工单做完立刻跑第 4 节验证并回贴；③ 不要跳过 `--p0` 以外的组件顺序。",
            "",
            "> 连接器纪律：任何组件都**不许**按端子数推断 Pattern/conId（D-014），"
            "必须从同签名 GUI 模板成对复制；找不到采样就报「无采样」，不许猜。",
            "",
        ]
    )


# ---------------------------------------------------------------- CLI


def select(components: list[dict], args: argparse.Namespace) -> list[dict]:
    """按 --id / --category / --p0 过滤；未知选择器抛 SelectorError。"""
    if args.component_id is not None:
        for comp in components:
            if component_id(comp) == args.component_id:
                return [comp]
        raise SelectorError(
            f"UNKNOWN_COMPONENT: {args.component_id!r} 不在 registry（用 --p0/--category 查看分组）"
        )
    if args.category is not None:
        picked = [comp for comp in components if comp["category"] == args.category]
        if not picked:
            known = sorted({comp["category"] for comp in components})
            raise SelectorError(
                "UNKNOWN_CATEGORY: {!r}（可用：{}）".format(args.category, ", ".join(known))
            )
        return picked
    if args.p0:
        picked = [comp for comp in components if is_p0(comp)]
        if not picked:
            raise SelectorError("registry 里没有 P0 组件（P0_IDS 与 registry 不匹配）")
        return picked
    return list(components)


def recommended_order(components: list[dict]) -> list[dict]:
    """P0 先、组内按数据端子数/总端子数/id 升序（与 INDEX.md 文档一致）。"""
    return sorted(
        components,
        key=lambda comp: (
            0 if is_p0(comp) else 1,
            data_terminal_count(comp),
            total_terminal_count(comp),
            component_id(comp),
        ),
    )


def rel_display(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def write_outputs(
    components: list[dict],
    out_dir: Path,
    with_index: bool,
    with_candidates: bool = True,
    samples_path: Path | None = None,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for comp in sorted(components, key=component_id):
        cid = component_id(comp)
        text = render_workorder(comp, with_candidates=with_candidates, samples_path=samples_path)
        path = out_dir / f"{cid}.md"
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    index_path = None
    if with_index:
        ordered = recommended_order(components)
        total = sum(expected_minutes(comp) for comp in ordered)
        index_path = out_dir / "INDEX.md"
        index_path.write_text(render_index(ordered, total), encoding="utf-8", newline="\n")
    return {"written": written, "index": index_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="workorder.py",
        description="生成 M4-a 组件 VI 的 GUI 工单（纯离线；读 components/registry.json）",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--id", dest="component_id", default=None, help="只生成一个组件（未知 id → rc=3）")
    group.add_argument("--category", default=None, help="按类别过滤（util/file/python/visa/net）")
    group.add_argument("--p0", action="store_true", help="只生成 P0 6 个组件")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出目录（默认 gen/tmp/workorders）")
    parser.add_argument("--index", action="store_true", help="额外生成 INDEX.md（推荐顺序 + 预计分钟）")
    parser.add_argument(
        "--template-candidates",
        dest="template_candidates",
        action="store_true",
        default=True,
        help="在每份工单里加 §3.5 采样模板候选表（默认开，离线扫 gen/templates + components/vi）",
    )
    parser.add_argument(
        "--no-template-candidates",
        dest="template_candidates",
        action="store_false",
        help="不加 §3.5 候选表（更快；适合只看工单正文）",
    )
    parser.add_argument(
        "--registry", default=str(REGISTRY_PATH), help="registry.json 路径（默认 components/registry.json）"
    )
    parser.add_argument(
        "--samples",
        default=str(DEFAULT_SAMPLES),
        help="samples.json 路径（D-016 采样登记表；默认 components/samples.json）",
    )
    args = parser.parse_args(argv)

    registry_path = Path(args.registry)
    try:
        registry = load_registry(registry_path)
    except RegistryError as exc:
        print(f"[workorder] REGISTRY_ERROR: {exc}", file=sys.stderr)
        return EXIT_REGISTRY

    try:
        picked = select(registry["components"], args)
    except SelectorError as exc:
        print(f"[workorder] {exc}", file=sys.stderr)
        return EXIT_SELECTOR

    # 输出路径必须 ASCII 且无空格（LabVIEW/cscript 断链风险）
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = REPO / out_dir
    bad = [part for part in out_dir.parts if re.search(r"[^\x00-\x7f]", part) or " " in part]
    if bad:
        print(f"[workorder] BAD_OUT_PATH: 输出路径含中文/空格：{out_dir}", file=sys.stderr)
        return EXIT_SELECTOR

    result = write_outputs(
        picked,
        out_dir,
        args.index,
        with_candidates=args.template_candidates,
        samples_path=Path(args.samples),
    )
    print("[workorder] registry={} components={} selected={}".format(
        rel_display(registry_path), len(registry["components"]), len(picked)))
    print("[workorder] wrote {} work order(s) -> {}".format(len(result["written"]), rel_display(out_dir)))
    if result["index"] is not None:
        print("[workorder] INDEX -> {}".format(rel_display(result["index"])))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
