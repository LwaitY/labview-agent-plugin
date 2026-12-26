#!/usr/bin/env python3
"""components — 组件库 registry 校验器（M3 离线部分，全离线、不造 VI）

职责（对应 docs/COMPONENTS_SPEC.md §6 的接口草案，只实现【离线】部分）：
  - load_registry(path)        注册表加载 + schema 校验（缺字段/未知 category/id 重复 → 报错但不崩）
  - validate_component(...)    纯离线四类诊断：UNKNOWN_COMPONENT / UNWIRED_TERMINAL /
                               TYPE_MISMATCH / MISSING_RUNTIME（VI 文件不存在 → blocked，rc=0）
  - build_plan(...)            调用计划 IR（组件调用序列 + 端子值 + 运行时依赖），不生成任何 VI
  - gate(...) / require_gate()  D-010 双门禁：verified is True 且 golden 存在才允许 place/emit
  - place() / emit()           先过双门禁，再用占位异常说明"仍需 G2（LabVIEW 2025 32 位 + COM）"

命令行（GBK 控制台安全：统一走 console_out）：
  python gen/scripts/components.py list
  python gen/scripts/components.py get <id>
  python gen/scripts/components.py validate <id> [--args '{"path":"x","text":"t"}']
  python gen/scripts/components.py plan <id> [--args '{...}']
  python gen/scripts/components.py gate <id>       # D-010 体检（离线，0=放行 4=被拦）
  python gen/scripts/components.py place <id>      # 需 G2：先门禁后 NotImplemented

退出码：
  0 OK（含 MISSING_RUNTIME/gate 放行的正常状态）
  2 用法错误（未知子命令 / --args 不是 JSON 对象 / 未知端子）
  3 输入或 registry 无效（schema 错、id 重复、未知组件 id）
  4 校验发现硬错误（UNWIRED_TERMINAL / TYPE_MISMATCH / gate 被拦）
  6 未实现（place / emit / --live 门禁已过但仍需 G2）
  7 D-010 双门禁未通过（NOT_VERIFIED / NO_GOLDEN / GOLDEN_MISSING / MISSING_VI）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:  # console_out: 统一控制台输出（GBK 下中文/符号不崩；缺失/异常均静默降级）
    try:
        import console_out as _co
    except ImportError:  # 兼容 python -m gen.scripts.components 这类执行方式
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import console_out as _co
    _co.configure()
except Exception:  # noqa: BLE001
    pass

REPO = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = REPO / "components" / "registry.json"

SCHEMA_VERSION = 1

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_INVALID = 3
EXIT_ISSUES = 4
EXIT_NOT_IMPLEMENTED = 6
EXIT_GATE = 7

# 分类白名单：与 components/vi/<category>/ 目录 + SPEC §4 的 P0/P1/P2 清单对齐。
# 新增 category 必须同时改这里并建目录（否则 load_registry 直接报错，防拼写漂移）。
CATEGORIES = frozenset(
    {
        "util",
        "file",
        "python",
        "visa",
        "net",
        "daqmx",
        "string",
        "array",
        "struct",
        "timing",
        "error",
    }
)

# 端子类型词表（LabVIEW 侧类型名；TYPE_MISMATCH 的 expected/actual 都用这套词）
TERMINAL_TYPES = frozenset(
    {
        "String",
        "Path",
        "I32",
        "U32",
        "U16",
        "DBL",
        "Bool",
        "Timestamp",
        "Error Cluster",
        "VISA Refnum",
        "String Array",
        "I32 Array",
        "Dbl Array",
        "Cluster",
    }
)

ID_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
CONNECTOR_RE = re.compile(r"^\d+x\d+x\d+x\d+$")

#: D-016：registry 端子类型 → samples.json 的 canonical kind（vi_ir 类型名）。
#: 注意 error cluster 在采样口径是 `ErrorCluster`（不是 vi_ir 的 `Cluster`）。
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
SAMPLES_DIR_MAP = {"in": "input", "out": "output"}
DEFAULT_SAMPLES_PATH = REPO / "components" / "samples.json"

COMPONENT_FIELDS = (
    "id",
    "name_zh",
    "category",
    "vi_path",
    "connector",
    "terminals",
    "depends_on",
    "lv_version",
    "golden",
    "examples",
    "risks",
    "verified",
)

ISSUE_CODES = ("UNKNOWN_COMPONENT", "UNWIRED_TERMINAL", "TYPE_MISMATCH", "MISSING_RUNTIME")


# registry.json 的机器可读 schema（供 tests/L0 用 jsonschema 复检；与本模块的
# check_registry() 双保险：前者是标准 schema，后者给出中文可读报错）。
REGISTRY_JSON_SCHEMA = {
    "type": "object",
    "required": ["schema_version", "generated_at", "components"],
    "additionalProperties": False,
    "properties": {
        "schema_version": {"type": "integer", "const": SCHEMA_VERSION},
        "generated_at": {"type": "string", "minLength": 1},
        "components": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": list(COMPONENT_FIELDS),
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string", "pattern": ID_RE.pattern},
                    "name_zh": {"type": "string", "minLength": 1},
                    "category": {"type": "string", "enum": sorted(CATEGORIES)},
                    "vi_path": {"type": "string", "pattern": r"^components/vi/[a-z_]+/[a-z0-9_]+\.vi$"},
                    "connector": {"type": "string", "pattern": CONNECTOR_RE.pattern},
                    "terminals": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "required": ["name", "dir", "type"],
                            "additionalProperties": False,
                            "properties": {
                                "name": {"type": "string", "minLength": 1},
                                "dir": {"type": "string", "enum": ["in", "out"]},
                                "type": {"type": "string", "enum": sorted(TERMINAL_TYPES)},
                                "required": {"type": "boolean"},
                                "default": {},
                            },
                        },
                    },
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "lv_version": {"type": "string", "minLength": 1},
                    "golden": {
                        "anyOf": [{"type": "null"}, {"type": "string", "minLength": 1}]
                    },
                    "examples": {"type": "array", "items": {"type": "string"}},
                    "risks": {"type": "array", "items": {"type": "string"}},
                    "verified": {"type": "boolean"},
                    # D-007：verified=true 时的证据字段（可选；gate 仍只认 verified 布尔 + 三件套）
                    "verified_at": {"type": "string", "minLength": 1},
                    "evidence": {"type": "array", "items": {"type": "string", "minLength": 1}},
                    # D-031：真实 vi.lib donor 形状（端子名/数量/类型来自 donor，不再是我们发明的名字）
                    "implementation": {
                        "type": "object",
                        "required": ["kind", "donor_vi", "pattern", "con_id", "terminal_count"],
                        "additionalProperties": False,
                        "properties": {
                            "kind": {"type": "string", "minLength": 1},
                            "donor_vi": {"type": "string", "minLength": 1},
                            "pattern": {"type": "string", "pattern": r"^0x[0-9A-Fa-f]+$"},
                            "con_id": {"type": "integer", "minimum": 0},
                            "terminal_count": {"type": "integer", "minimum": 1},
                            "dir_overrides": {},
                        },
                    },
                },
            },
        },
    },
}


class RegistryError(ValueError):
    """registry.json 结构不合法；problems 是中文可读的错误列表。"""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__(f"registry 校验失败（{len(self.problems)} 项）：{'; '.join(self.problems)}")


class UsageError(ValueError):
    """命令行/实参用法错误（退出码 2）。"""


# ---------------------------------------------------------------- 加载与校验


def _check_component(comp, where, problems):
    if not isinstance(comp, dict):
        problems.append(f"{where} 必须是 JSON 对象")
        return

    cid = comp.get("id")
    if not isinstance(cid, str) or not ID_RE.match(cid):
        problems.append(f"{where}.id 缺失或格式不对（应为 <category>.<verb>，如 util.wait_ms）")
    for key in COMPONENT_FIELDS:
        if key not in comp:
            problems.append(f"{where} 缺字段 {key}")

    name = comp.get("name_zh")
    if not (isinstance(name, str) and name.strip()):
        problems.append(f"{where}.name_zh 必须是非空字符串")

    category = comp.get("category")
    if category not in CATEGORIES:
        problems.append(f"{where}.category 未知：{category!r}（白名单见 CATEGORIES）")

    vi_path = comp.get("vi_path")
    if not (isinstance(vi_path, str) and vi_path.startswith("components/vi/") and vi_path.endswith(".vi")):
        problems.append(f"{where}.vi_path 必须形如 components/vi/<category>/<name>.vi")

    connector = comp.get("connector")
    if not (isinstance(connector, str) and CONNECTOR_RE.match(connector)):
        problems.append(f"{where}.connector 必须形如 4x2x2x4（占位值，待 G2 回填真实连接器）")

    terminals = comp.get("terminals")
    if not isinstance(terminals, list) or not terminals:
        problems.append(f"{where}.terminals 必须是非空数组")
    else:
        seen_names = set()
        for tidx, term in enumerate(terminals):
            twhere = f"{where}.terminals[{tidx}]"
            if not isinstance(term, dict):
                problems.append(f"{twhere} 必须是 JSON 对象")
                continue
            tname = term.get("name")
            if not (isinstance(tname, str) and tname.strip()):
                problems.append(f"{twhere}.name 必须是非空字符串")
            elif tname in seen_names:
                problems.append(f"{where} 端子重名：{tname}")
            else:
                seen_names.add(tname)
            if term.get("dir") not in ("in", "out"):
                problems.append(f"{twhere}.dir 必须是 in/out")
            if term.get("type") not in TERMINAL_TYPES:
                problems.append("{}.type 未知：{!r}（白名单见 TERMINAL_TYPES）".format(twhere, term.get("type")))
            if "required" in term and not isinstance(term["required"], bool):
                problems.append(f"{twhere}.required 必须是 bool")
            if term.get("dir") == "out" and term.get("required") is True:
                problems.append(f"{twhere} 输出端子不能 required=true")

    for key in ("depends_on", "examples", "risks"):
        value = comp.get(key)
        if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            problems.append(f"{where}.{key} 必须是字符串数组")

    lv_version = comp.get("lv_version")
    if not (isinstance(lv_version, str) and lv_version.strip()):
        problems.append(f"{where}.lv_version 必须是非空字符串")

    golden = comp.get("golden")
    if not (golden is None or (isinstance(golden, str) and golden.strip())):
        problems.append(f"{where}.golden 必须是 null 或非空路径")

    if not isinstance(comp.get("verified"), bool):
        problems.append(f"{where}.verified 必须是 bool（false = L0 未验证，禁止被生成器使用）")


def check_registry(data):
    """纯校验：返回中文问题列表（空列表 = 合法）。不抛异常。"""
    problems = []
    if not isinstance(data, dict):
        return ["registry 顶层必须是 JSON 对象"]

    if data.get("schema_version") != SCHEMA_VERSION:
        problems.append(
            f"schema_version 必须是 {SCHEMA_VERSION}（当前 {data.get('schema_version')!r}）"
        )
    if not isinstance(data.get("generated_at"), str) or not data.get("generated_at"):
        problems.append("generated_at 必须是非空字符串（ISO 8601）")

    components = data.get("components")
    if not isinstance(components, list) or not components:
        problems.append("components 必须是非空数组")
        return problems

    seen_ids = set()
    for idx, comp in enumerate(components):
        _check_component(comp, f"components[{idx}]", problems)
        if not isinstance(comp, dict):
            continue
        cid = comp.get("id")
        if isinstance(cid, str):
            if cid in seen_ids:
                problems.append(f"组件 id 重复：{cid}")
            seen_ids.add(cid)
    return problems


def load_registry(path=None) -> dict:
    """读 registry.json 并做 schema 校验；不合法抛 RegistryError（带全部问题）。"""
    target = Path(path) if path else DEFAULT_REGISTRY
    if not target.is_file():
        raise RegistryError([f"registry 文件不存在：{target}"])
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RegistryError([f"registry 不是合法 JSON：{exc}"]) from exc
    problems = check_registry(data)
    if problems:
        raise RegistryError(problems)
    return data


def find_component(registry, component_id):
    """按 id 取组件 dict；不存在返回 None（不抛异常，交给 validate 报 UNKNOWN_COMPONENT）。"""
    for comp in registry.get("components", []):
        if comp.get("id") == component_id:
            return comp
    return None


# ---------------------------------------------------------------- D-010 双门禁


class GateBlocked(Exception):
    """D-010 双门禁未通过：`verified is True` 且 `golden` 非空才允许 place/emit。

    这是**离线可判定**的门禁，与 LabVIEW 是否在场无关；它只保证"没经过真机验证、
    没有 golden 的组件"不会被生成器拿去拼进用户的 VI。
    """

    def __init__(self, component_id, problems, issues):
        self.component_id = component_id
        self.problems = problems
        self.issues = issues
        super().__init__(
            "组件 {!r} 未过 D-010 双门禁：{}".format(component_id, "；".join(problems) or "未知原因")
        )


def component_sample_signature(comp) -> str:
    """组件的 canonical 签名串（D-016：`kind:dir|kind:dir|…`，kind 用 vi_ir 类型名）。"""
    terms = []
    for term in comp["terminals"]:
        kind = SAMPLES_KIND.get(term["type"], term["type"])
        direction = SAMPLES_DIR_MAP.get(term["dir"], term["dir"])
        terms.append("{}:{}".format(kind, direction))
    return "|".join(sorted(terms))


def sample_decision(comp, samples_path=None) -> dict:
    """D-016：查 components/samples.json 里该组件签名是否有**已验证**（verified_at 非空）采样。

    纯读文件、不依赖 tools/samples.py（components.py 要能单独拷走）；返回 dict 不抛异常。
    """
    path = Path(samples_path) if samples_path is not None else DEFAULT_SAMPLES_PATH
    signature = component_sample_signature(comp)
    info = {
        "signature": signature,
        "path": str(path),
        "status": "unknown",
        "verified": False,
        "registered": 0,
        "sample_vi": None,
        "pattern": None,
        "conId": None,
        "verified_at": None,
        "error": None,
    }
    if not path.is_file():
        info["error"] = "samples.json 不存在：{}".format(path)
        return info
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        info["error"] = "samples.json 不可读：{!r}".format(exc)
        return info
    samples = doc.get("samples")
    if not isinstance(samples, list):
        info["error"] = "samples.json 缺 samples 数组"
        return info
    exact = [item for item in samples if isinstance(item, dict) and item.get("signature") == signature]
    verified = [item for item in exact if item.get("verified_at")]
    info["registered"] = len(exact)
    entry = verified[0] if verified else (exact[0] if exact else None)
    if verified:
        info["status"] = "verified"
        info["verified"] = True
    elif exact:
        info["status"] = "synthetic"
    else:
        info["status"] = "missing"
    if entry is not None:
        info["sample_vi"] = entry.get("sample_vi")
        info["pattern"] = entry.get("pattern")
        info["conId"] = entry.get("conId")
        info["verified_at"] = entry.get("verified_at")
    return info


def gate(registry, component_id, samples_path=None) -> dict:
    """D-010 双门禁 + D-016 采样门禁（纯离线、确定性）。

    返回 {component, ok, problems, issues, verified, golden, sample}。

    判据（docs/DECISIONS.md D-010 + D-016）：
      1) registry 里存在该组件；
      2) `verified is True`（bool，不接受 "true"/1）；
      3) `golden` 是非空字符串；
      4) `golden` 指向的文件存在（相对 REPO 解析；不存在即拦）；
      5) 组件 VI 文件存在（否则即使 verified=true 也只是"漂移"，同样拦）；
      6) `components/samples.json` 里有**同签名且 verified_at 非空**的采样（G2 真机确认过
         Pattern/conId）—— 这是数据驱动门禁，防止"verified 了但连接器来源没人验过"。
    """
    comp = find_component(registry, component_id)
    if comp is None:
        return {
            "component": component_id,
            "ok": False,
            "problems": ["UNKNOWN_COMPONENT：registry 里没有 id={!r}".format(component_id)],
            "issues": [_issue("UNKNOWN_COMPONENT", message="未知组件 {}".format(component_id))],
            "verified": None,
            "golden": None,
            "sample": None,
        }

    problems = []
    issues = []

    if comp.get("verified") is not True:
        problems.append("NOT_VERIFIED：verified={!r}（必须为 bool true）".format(comp.get("verified")))
        issues.append(
            _issue(
                "NOT_VERIFIED",
                message="组件未被真机验证（verified={!r}）；按 D-010 禁止 place/emit".format(
                    comp.get("verified")
                ),
            )
        )

    golden = comp.get("golden")
    if not (isinstance(golden, str) and golden.strip()):
        problems.append("NO_GOLDEN：golden={!r}（必须是非空路径）".format(golden))
        issues.append(
            _issue("NO_GOLDEN", message="组件没有 golden 快照；按 D-010 禁止 place/emit")
        )
    else:
        golden_path = REPO / golden
        if not golden_path.is_file():
            problems.append("GOLDEN_MISSING：golden 文件不存在 {}".format(golden))
            issues.append(
                _issue("GOLDEN_MISSING", message="golden 文件不存在：{}".format(golden))
            )

    vi_path = REPO / comp["vi_path"]
    if not vi_path.is_file():
        problems.append("MISSING_VI：{}".format(comp["vi_path"]))
        issues.append(
            _issue(
                "MISSING_RUNTIME",
                message="组件 VI 不存在（{}）：需先在 LabVIEW 里制作并回填 golden/verified".format(
                    comp["vi_path"]
                ),
            )
        )

    # D-016 采样门禁：只有前面全通过后才查（否则 shipped registry 会多一层噪音）
    sample = sample_decision(comp, samples_path)
    if not problems:
        if sample["error"]:
            problems.append("SAMPLE_MISSING：{}".format(sample["error"]))
            issues.append(
                _issue(
                    "SAMPLE_MISSING",
                    message="采样登记表不可用（{}）；无法证明连接器 Pattern/conId 来源".format(
                        sample["error"]
                    ),
                )
            )
        elif sample["status"] == "synthetic":
            problems.append(
                "SAMPLE_MISSING：同签名采样只有 synthetic（verified_at 为空），需 G2 真机确认"
            )
            issues.append(
                _issue(
                    "SAMPLE_MISSING",
                    message="samples.json 里签名 {} 只有 synthetic 采样（{}）；"
                    "需 G2 在 GUI 里复核 Pattern/conId 并补 verified_at".format(
                        sample["signature"], sample["sample_vi"]
                    ),
                )
            )
        elif sample["status"] != "verified":
            problems.append(
                "SAMPLE_MISSING：samples.json 里没有签名 {} 的已验证采样".format(sample["signature"])
            )
            issues.append(
                _issue(
                    "SAMPLE_MISSING",
                    message="samples.json 里没有签名 {} 的采样；先按 D-016 登记采样再 place".format(
                        sample["signature"]
                    ),
                )
            )

    return {
        "component": component_id,
        "ok": not problems,
        "problems": problems,
        "issues": issues,
        "verified": comp.get("verified"),
        "golden": golden,
        "sample": sample,
    }


def require_gate(registry, component_id, samples_path=None) -> dict:
    """gate() 的抛异常版本：不通过直接 GateBlocked。"""
    decision = gate(registry, component_id, samples_path=samples_path)
    if not decision["ok"]:
        raise GateBlocked(component_id, decision["problems"], decision["issues"])
    return decision



# ---------------------------------------------------------------- 类型兼容


def python_type_of(value) -> str:
    """把 JSON/Python 实参映射到 LabVIEW 端子类型词表（用于 TYPE_MISMATCH 的 actual）。"""
    if isinstance(value, bool):
        return "Bool"
    if isinstance(value, int):
        return "I32"
    if isinstance(value, float):
        return "DBL"
    if isinstance(value, str):
        return "String"
    if isinstance(value, list):
        if all(isinstance(v, str) for v in value):
            return "String Array"
        if all(isinstance(v, int) and not isinstance(v, bool) for v in value):
            return "I32 Array"
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
            return "Dbl Array"
        return "Array"
    if isinstance(value, dict):
        return "Cluster"
    return "Unknown"


def type_compatible(value, terminal_type) -> bool:
    """实参能否直接接到该类型端子（宽松：I32→DBL/U32/U16 可隐式转换，Path 接受 String）。"""
    actual = python_type_of(value)
    if actual == terminal_type:
        return True
    if actual in ("Array", "Unknown"):
        return False
    if actual == "I32":
        if terminal_type == "DBL":
            return True
        if terminal_type == "U32":
            return value >= 0
        if terminal_type == "U16":
            return 0 <= value <= 65535
        return False
    if actual == "String":
        # D-031：visa.* 的 resource name 在 donor 里是 VISA Refnum（Easy VISA Open 的
        # resource name 控件就是 VISA Session），但调用方写的始终是资源字符串
        # （如 "TCPIP0::127.0.0.1::5025::SOCKET"），所以 String 必须能落到 VISA Refnum。
        return terminal_type in ("Path", "Timestamp", "VISA Refnum")
    if actual == "Dbl Array":
        return terminal_type == "Dbl Array"
    if actual == "I32 Array":
        return terminal_type in ("I32 Array", "Dbl Array")
    if actual == "Cluster":
        return terminal_type in ("Cluster", "Error Cluster")
    return False


# ---------------------------------------------------------------- 四类诊断


def _issue(code, terminal=None, expected=None, actual=None, severity="error", message=""):
    return {
        "code": code,
        "terminal": terminal,
        "expected": expected,
        "actual": actual,
        "severity": severity,
        "message": message,
    }


def validate_component(registry, component_id, args=None) -> dict:
    """纯离线校验一个组件调用。

    args=None：只查"能不能用"（VI 是否存在 → MISSING_RUNTIME/blocked）+ 注册表内自洽；
    args=dict：再查 required 端子是否给全（UNWIRED_TERMINAL）与实参类型（TYPE_MISMATCH）。

    返回 {"component", "available", "blocked", "issues"}：
      available=False 表示组件 VI 尚未制作（G2 前正常状态），blocked=True 但不算错误。
    """
    comp = find_component(registry, component_id)
    if comp is None:
        return {
            "component": component_id,
            "available": False,
            "blocked": False,
            "issues": [
                _issue(
                    "UNKNOWN_COMPONENT",
                    message=f"registry 中不存在组件 {component_id!r}（生成器禁止绕过 registry 直接调 vi.lib）",
                )
            ],
        }

    issues = []
    vi_path = REPO / comp["vi_path"]
    available = vi_path.is_file()
    if not available:
        issues.append(
            _issue(
                "MISSING_RUNTIME",
                expected=comp["vi_path"],
                severity="blocked",
                message="组件 VI 尚未制作（{} 不存在）：需 G2 用 LabVIEW 制作，再回填 golden/verified；"
                "当前为 blocked 状态（非错误）".format(comp["vi_path"]),
            )
        )

    if args is not None:
        if not isinstance(args, dict):
            raise UsageError(f"--args 必须是 JSON 对象（收到 {type(args).__name__}）")
        known = {term["name"] for term in comp["terminals"]}
        for unknown in sorted(set(args) - known):
            raise UsageError("未知端子 {!r}：{} 未声明（可用端子：{}）".format(
                unknown, component_id, ", ".join(sorted(known)) or "无"))
        for term in comp["terminals"]:
            if term.get("dir") != "in":
                continue
            name = term["name"]
            if name in args:
                value = args[name]
            elif "default" in term:
                value = term["default"]
            elif term.get("required"):
                issues.append(
                    _issue(
                        "UNWIRED_TERMINAL",
                        terminal=name,
                        expected=term["type"],
                        message=f"required 端子 {name!r} 未接线（args 缺该键，且 registry 未给 default）",
                    )
                )
                continue
            else:
                continue
            if not type_compatible(value, term["type"]):
                issues.append(
                    _issue(
                        "TYPE_MISMATCH",
                        terminal=name,
                        expected=term["type"],
                        actual=python_type_of(value),
                        message="端子 {!r} 期望 {}，实参是 {}".format(name, term["type"], python_type_of(value)),
                    )
                )

    return {"component": component_id, "available": available, "blocked": not available, "issues": issues}


def build_plan(registry, component_id, args=None) -> dict:
    """生成调用计划 IR（纯数据，不写文件、不造 VI）。确定性：同一输入 → 同一 JSON。"""
    if args is None:
        args = {}
    result = validate_component(registry, component_id, args)
    comp = find_component(registry, component_id)

    plan = {
        "schema_version": 1,
        "component": component_id,
        "dry_run": True,
        "nodes": [],
        "wires": [],
        "depends_on": [],
        "order": [],
        "blocked": result["blocked"],
        "issues": result["issues"],
    }
    if comp is None:
        return plan

    terminals = []
    for term in comp["terminals"]:
        if term.get("dir") == "out":
            value, source = None, "output"
        elif term["name"] in args:
            value, source = args[term["name"]], "literal"
        elif "default" in term:
            value, source = term["default"], "default"
        else:
            value, source = None, "unwired"
        terminals.append(
            {
                "name": term["name"],
                "dir": term["dir"],
                "type": term["type"],
                "value": value,
                "source": source,
            }
        )

    plan["nodes"] = [
        {
            "id": "n1",
            "component": component_id,
            "vi_path": comp["vi_path"],
            "terminals": terminals,
        }
    ]
    plan["depends_on"] = list(comp["depends_on"])
    plan["order"] = ["n1"]
    # error cluster 串联 / 多节点拓扑由 M4 的 planner 扩展，本脚手架只做单节点。
    return plan


def place(ir_node, registry=None, samples_path=None):
    """把组件 VI 实例化到 BD 上（SPEC §6 接口草案）——先过 D-010 双门禁 + D-016 采样门禁，
    再报"需 G2"。

    门禁是离线可判定的：verified 必须是 true、golden 必须存在、samples.json 里同签名采样
    必须已由 G2 真机确认（verified_at 非空）；否则连"尝试实例化"都不允许。
    """
    component_id = ir_node.get("component") if isinstance(ir_node, dict) else None
    if registry is None:
        registry = load_registry()
    require_gate(registry, component_id, samples_path=samples_path)  # 未过门禁 → GateBlocked（rc=7）
    raise NotImplementedError(
        "place 需 G2：双门禁已通过，但实例化组件 VI 仍需 LabVIEW 2025 32 位 + COM 打开 BD"
    )


def emit(component_id, registry=None, samples_path=None):
    """从组件生成调用片段——同样先过 D-010 双门禁 + D-016 采样门禁，再报"需 G2"。"""
    if registry is None:
        registry = load_registry()
    require_gate(registry, component_id, samples_path=samples_path)
    raise NotImplementedError(
        f"emit 需 G2：{component_id!r} 已过双门禁，但从组件 VI 出发生成调用片段仍需 LabVIEW"
    )


# ---------------------------------------------------------------- 输出与 CLI


def _exit_code_for(result) -> int:
    codes = {issue["code"] for issue in result["issues"]}
    if "UNKNOWN_COMPONENT" in codes:
        return EXIT_INVALID
    if codes & {"UNWIRED_TERMINAL", "TYPE_MISMATCH"}:
        return EXIT_ISSUES
    return EXIT_OK


def _dump(obj, as_json, indent=2):
    if as_json:
        return json.dumps(obj, ensure_ascii=False, sort_keys=True)
    return json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=True)


def cmd_list(registry, args):
    records = [
        {
            "id": comp["id"],
            "category": comp["category"],
            "terminals": len(comp["terminals"]),
            "verified": comp["verified"],
            "available": (REPO / comp["vi_path"]).is_file(),
        }
        for comp in registry["components"]
    ]
    if args.json:
        print(_dump(records, True))
        return EXIT_OK

    widths = {
        "id": max([len("id")] + [len(r["id"]) for r in records]),
        "cat": max([len("category")] + [len(r["category"]) for r in records]),
    }
    header = "{:<{w}}  {:<{c}}  term  verif  vi".format(
        "id", "category", w=widths["id"], c=widths["cat"]
    )
    print(header)
    print("-" * len(header))
    for row in records:
        print(
            "{:<{w}}  {:<{c}}  {:<4}  {:<5}  {}".format(
                row["id"],
                row["category"],
                row["terminals"],
                "yes" if row["verified"] else "no",
                "OK" if row["available"] else "MISSING",
                w=widths["id"],
                c=widths["cat"],
            )
        )
    print("")
    print(
        f"[components] {len(records)} 个组件"
        "（verified=yes 才允许被生成器使用；vi=MISSING 表示需 G2 制作）"
    )
    return EXIT_OK


def cmd_get(registry, args):
    comp = find_component(registry, args.component_id)
    if comp is None:
        print(f"[components] UNKNOWN_COMPONENT: {args.component_id!r} 不在 registry（可用 list 查看）",
              file=sys.stderr)
        return EXIT_INVALID
    print(_dump(comp, args.json, indent=2))
    return EXIT_OK


def _parse_args_json(raw):
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UsageError(f"--args 不是合法 JSON：{exc}") from exc
    if not isinstance(value, dict):
        raise UsageError("--args 必须是 JSON 对象（如 '{\"ms\": 100}'）")
    return value


def cmd_validate(registry, args):
    given = _parse_args_json(args.args)
    result = validate_component(registry, args.component_id, given)
    if args.json:
        print(_dump(result, True))
    else:
        print(
            f"[components] validate {result['component']}："
            f"available={result['available']} blocked={result['blocked']} "
            f"issues={len(result['issues'])}"
        )
        for issue in result["issues"]:
            print("  - {} terminal={} expected={} actual={}".format(
                issue["code"], issue["terminal"], issue["expected"], issue["actual"]))
            print("      {}".format(issue["message"]))
        if not result["issues"]:
            print("  - 无问题")
    return _exit_code_for(result)


def cmd_plan(registry, args):
    if args.live:
        raise NotImplementedError("--live 需 G2：真实实例化组件 VI 需要 LabVIEW 2025 32 位 + COM")
    given = _parse_args_json(args.args) or {}
    plan = build_plan(registry, args.component_id, given)
    print(_dump(plan, args.json, indent=2))
    return _exit_code_for(plan)


def cmd_place(registry, args):
    place(
        {"id": "n1", "component": args.component_id, "args": _parse_args_json(args.args) or {}},
        registry,
        samples_path=getattr(args, "samples", None),
    )
    return EXIT_OK  # 不可达：place 只会抛 GateBlocked / NotImplementedError


def cmd_emit(registry, args):
    emit(args.component_id, registry, samples_path=getattr(args, "samples", None))
    return EXIT_OK  # 不可达


def cmd_gate(registry, args):
    """D-010 双门禁 + D-016 采样门禁体检（离线）：返回 0/4，并打印缺什么。"""
    decision = gate(registry, args.component_id, samples_path=getattr(args, "samples", None))
    for issue in decision["issues"]:
        print(
            "[components] {}".format(issue.get("message") or issue.get("code")),
            file=sys.stderr,
        )
    print(_dump(decision, args.json))
    return EXIT_OK if decision["ok"] else EXIT_ISSUES


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="components.py",
        description="组件库 registry 校验器（M3 离线部分；place/emit 需 G2）",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="输出紧凑 JSON（默认人读格式）")
    common.add_argument("--registry", default=None, help="registry.json 路径（默认 components/registry.json）")
    common.add_argument(
        "--samples", default=None, help="samples.json 路径（D-016 采样登记表；默认 components/samples.json）"
    )
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list", parents=[common], help="列出全部组件")

    p = sub.add_parser("get", parents=[common], help="打印单个组件定义")
    p.add_argument("component_id")

    p = sub.add_parser("validate", parents=[common], help="离线校验（四类诊断）")
    p.add_argument("component_id")
    p.add_argument("--args", default=None, help="实参 JSON（缺省只查 VI/registry 自洽）")

    p = sub.add_parser("plan", parents=[common], help="输出调用计划 IR（dry-run，不造 VI）")
    p.add_argument("component_id")
    p.add_argument("--args", default=None, help="实参 JSON，如 '{\"ms\": 100}'")
    p.add_argument("--dry-run", action="store_true", default=True, help="默认开启；本脚手架只支持 dry-run")
    p.add_argument("--live", action="store_true", help="真实实例化（需 G2，未实现）")

    p = sub.add_parser("place", parents=[common], help="实例化组件 VI（需 G2，未实现）")
    p.add_argument("component_id")
    p.add_argument("--args", default=None)

    p = sub.add_parser("emit", parents=[common], help="生成调用片段（需 G2，未实现）")
    p.add_argument("component_id")

    p = sub.add_parser("gate", parents=[common], help="D-010 双门禁体检（离线，0=可放行 4=被拦）")
    p.add_argument("component_id")

    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return EXIT_USAGE

    try:
        registry = load_registry(getattr(args, "registry", None))
    except RegistryError as exc:
        print(f"[components] {exc}", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return EXIT_INVALID

    handlers = {
        "list": cmd_list,
        "get": cmd_get,
        "validate": cmd_validate,
        "plan": cmd_plan,
        "place": cmd_place,
        "emit": cmd_emit,
        "gate": cmd_gate,
    }
    try:
        return handlers[args.cmd](registry, args)
    except UsageError as exc:
        print(f"[components] 用法错误：{exc}", file=sys.stderr)
        return EXIT_USAGE
    except GateBlocked as exc:
        print(f"[components] {exc}", file=sys.stderr)
        for issue in exc.issues:
            print(f"  - {issue.get('message') or issue.get('code')}", file=sys.stderr)
        return EXIT_GATE
    except NotImplementedError as exc:
        print(f"[components] {exc}", file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED


if __name__ == "__main__":
    sys.exit(main())
