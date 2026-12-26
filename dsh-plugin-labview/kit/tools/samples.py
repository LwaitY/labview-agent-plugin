#!/usr/bin/env python
"""`components/samples.json` 的登记/查询/校验器（D-016 落地；零 COM、零 VBS、不联网）。

背景
----
D-016：`components/registry.json` 里的 `connector: "4x2x2x4"` 只是**容量/布局声明**，
不是 LabVIEW 连接器事实。真实的 `(Pattern, conId)` 与端子序必须在 G2 阶段从
"端子类型组合完全相同"的 GUI 采样成对复制（D-014），并登记到
`components/samples.json`。`tools/comp_fab.py` 的 probe 正是以"有无同签名采样"
判定组件能否离线制造；采样缺失 → 永远 `needs_gui_sample`。

签名口径（与 task-31 donor 索引对齐）
------------------------------------
`signature` = 每端子 `(kind, direction)` 的**排序多重集**稳定字符串：

    3:NumFloat64(input),NumFloat64(input),NumFloat64(output)

- `kind` 取 vi_ir 的类型名（`NumInt32` / `String` / `Path` / `ErrorCluster` / `Refnum` ...），
  即 comp_fab.TYPE_MAP 的右侧值；
- `direction` = `input` / `output`；
- 排序：先 kind 再 direction，重复按次数展开；前缀是端子总数。

签名**不含顺序**（同一多重集 = 同签名，连接器可互换槽位）；真实槽位顺序另存
`term_order`（端子名）与 `con_num`（每端子的 conNum），供 G2 成对复制时对齐。

用法
----
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\samples.py add --vi gen/templates/sub_add_template.vi
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\samples.py add --vi <sample.vi> --id util.wait_ms --verified-at 2026-10-23T10:00:00+08:00
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\samples.py list
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\samples.py validate
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\samples.py lookup --id util.wait_ms

退出码
------
    0 OK（validate：无缺失；lookup：exact；add：写入或幂等）
    1 有缺口（validate 有缺失 / lookup partial|none / add 与 --id 期望签名不符）
    2 用法、文件或 JSON/schema 错误
    3 validate：有缺失，但在离线阶段属**预期** blocked（registry 全是 verified=false）
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DEFAULT_SAMPLES = REPO / "components" / "samples.json"
DEFAULT_REGISTRY = REPO / "components" / "registry.json"

SCHEMA = "labview-samples/v1"
SAMPLE_FIELDS = (
    "signature",
    "pattern",
    "conId",
    "con_num",
    "term_order",
    "sample_vi",
    "source",
    "verified_at",
    "lv_version",
    "host_lv_version",
)

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2
EXIT_EXPECTED_MISSING = 3

#: registry 缺 `priority` 字段时的兜底（registry 自己有 priority 就以 registry 为准，D-033）
P0_IDS = (
    "util.wait_ms",
    "file.write_text",
    "file.read_text",
    "util.elapsed_ms",
    "python.exec_capture",
    "python.exec_json",
)

# registry 端子 type → vi_ir kind（与 tools/comp_fab.py 的 TYPE_MAP 保持一致，D-016）
TYPE_MAP = {
    "I32": "NumInt32",
    "U32": "NumUInt32",
    "U16": "NumUInt16",
    "NumFloat64": "NumFloat64",
    "DBL": "NumFloat64",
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
DIR_MAP = {"in": "input", "out": "output"}

#: 反向映射：签名里的 kind（**唯一规范 = vi_ir 类型名**）→ registry 端子类型。
#: 禁止在签名里出现 `Bool` / `DBL` 这类旁支写法；`KIND_TO_TYPE` 与 `TYPE_MAP` 必须往返相等。
KIND_TO_TYPE = {
    "NumInt32": "I32",
    "NumUInt32": "U32",
    "NumUInt16": "U16",
    "NumFloat64": "NumFloat64",
    "String": "String",
    "Path": "Path",
    "Boolean": "Bool",
    "Array<NumFloat64>": "Dbl Array",
    "Refnum": "VISA Refnum",
    "Timestamp": "Timestamp",
    "ErrorCluster": "Error Cluster",
    "Cluster": "Cluster",
}
CANONICAL_KINDS = frozenset(KIND_TO_TYPE)

# G2 给控件时的建议（工单/采样工单复用；只是提示，不是事实）
# 值是 (输入控件, 显示控件)：前面板对象方向必须与端子方向一致（in→输入控件，out→显示控件）。
CONTROL_HINTS = {
    "NumInt32": ("数值输入控件（表示法=I32）", "数值显示控件（表示法=I32）"),
    "NumUInt32": ("数值输入控件（表示法=U32）", "数值显示控件（表示法=U32）"),
    "NumUInt16": ("数值输入控件（表示法=U16）", "数值显示控件（表示法=U16）"),
    "NumFloat64": ("数值输入控件（表示法=DBL）", "数值显示控件（表示法=DBL）"),
    "String": ("字符串输入控件", "字符串显示控件"),
    "Path": ("路径输入控件", "路径显示控件"),
    "Boolean": ("布尔输入控件", "布尔显示控件"),
    "Array<NumFloat64>": ("数组输入控件（元素=DBL）", "数组显示控件（元素=DBL）"),
    "Refnum": ("VISA 会话引用（引用输入控件；或 I/O→VISA 资源名称常量）", "VISA 会话引用（引用显示控件）"),
    "Timestamp": ("时间戳输入控件（时间标识）", "时间戳显示控件（时间标识）"),
    "ErrorCluster": ("错误输入簇（error in）", "错误输出簇（error out）"),
    "Cluster": ("簇输入控件（结构待 G2 确认）", "簇显示控件（结构待 G2 确认）"),
}


class UsageError(Exception):
    """用法或文件错误（→ rc=2）。"""


class SchemaError(Exception):
    """samples.json 结构不合法（→ rc=2）。"""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("；".join(problems))
        self.problems = problems


def log(msg: str) -> None:
    print(f"[samples] {msg}", flush=True)


def _dumps(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


# --------------------------------------------------------------------- 签名
def signature_of(terms: list[tuple[str, str]]) -> str:
    """每端子 (kind, direction) 的排序多重集 → 唯一规范串 `kind:dir|kind:dir|…`。

    这是 samples.json / donor_index.json / 门禁共用的**唯一签名格式**（D-016）；
    只表达"有哪些端子类型+方向"，不表达槽位顺序。
    """
    return "|".join(f"{kind}:{direction}" for kind, direction in sorted(terms))


def signature_items(signature: str) -> list[str]:
    """规范串 → 排序后的 `kind:dir` 列表；容忍空白与空串（0 端子签名 = ""）。"""
    items = [item.strip() for item in str(signature).split("|")]
    return sorted(item for item in items if item)


def signature_key(signature: str) -> str:
    """规范化签名（排序重排），返回规范串本身；供 donor_index 等外部工具共用。"""
    return "|".join(signature_items(signature))


def signature_count(signature: str) -> int:
    return len(signature_items(signature))


def is_valid_signature(signature: Any) -> bool:
    """规范串校验：`kind:dir`（dir ∈ input/output）用 `|` 连接；空串表示 0 端子。"""
    if not isinstance(signature, str):
        return False
    items = signature.split("|")
    if signature == "":
        return True
    for item in items:
        if item != item.strip() or ":" not in item:
            return False
        _kind, _, direction = item.partition(":")
        if direction not in ("input", "output"):
            return False
    return True


def component_signature(comp: dict[str, Any]) -> str:
    terms: list[tuple[str, str]] = []
    for terminal in comp.get("terminals") or []:
        kind = TYPE_MAP.get(str(terminal.get("type")), str(terminal.get("type")))
        direction = DIR_MAP.get(str(terminal.get("dir")), str(terminal.get("dir")))
        terms.append((kind, direction))
    return signature_of(terms)


# --------------------------------------------------------------------- 载入/校验
def load_samples(path: Path = DEFAULT_SAMPLES) -> dict[str, Any]:
    if not path.is_file():
        raise UsageError(f"samples 文件不存在：{path}（先 add 一条，或建空骨架）")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UsageError(f"samples 文件不可读：{path}（{exc}）") from exc
    problems = check_samples(doc)
    if problems:
        raise SchemaError(problems)
    return doc


def check_samples(doc: Any) -> list[str]:
    problems: list[str] = []
    if not isinstance(doc, dict):
        return ["顶层必须是对象：{\"schema\": \"labview-samples/v1\", \"samples\": []}"]
    if doc.get("schema") != SCHEMA:
        problems.append(f"顶层 schema 必须是 {SCHEMA!r}（当前 {doc.get('schema')!r}）")
    samples = doc.get("samples")
    if not isinstance(samples, list):
        problems.append("顶层 samples 必须是数组")
        return problems
    seen: dict[tuple[str, str], int] = {}
    for idx, entry in enumerate(samples):
        if not isinstance(entry, dict):
            problems.append(f"samples[{idx}] 必须是对象")
            continue
        missing = [field for field in SAMPLE_FIELDS if field not in entry]
        if missing:
            problems.append(f"samples[{idx}] 缺字段：{', '.join(missing)}")
            continue
        signature = entry["signature"]
        if not is_valid_signature(signature) or signature != signature_key(signature):
            problems.append(
                f"samples[{idx}].signature 不是规范签名（要求 'kind:dir|kind:dir|…' 且已排序）：{signature!r}"
            )
        elif isinstance(entry["term_order"], list) and signature_count(signature) != len(entry["term_order"]):
            problems.append(
                f"samples[{idx}] 签名端子数 {signature_count(signature)} 与 term_order 长度"
                f" {len(entry['term_order'])} 不一致"
            )
        if is_valid_signature(signature):
            for item in signature_items(signature):
                kind, _, _direction = item.partition(":")
                if kind not in CANONICAL_KINDS:
                    problems.append(
                        f"samples[{idx}].signature 里的 kind {kind!r} 不是规范 kind"
                        f"（唯一规范 = vi_ir 类型名：{'/'.join(sorted(CANONICAL_KINDS))}；"
                        "禁止 Bool/DBL 等旁支写法）"
                    )
                    break
        if not isinstance(entry["pattern"], str) or not entry["pattern"]:
            problems.append(f"samples[{idx}].pattern 必须是非空字符串（如 '0x10'）")
        if not isinstance(entry["conId"], int):
            problems.append(f"samples[{idx}].conId 必须是整数（连接器 conId）")
        con_num = entry["con_num"]
        if not (isinstance(con_num, list) and all(isinstance(x, int) for x in con_num)):
            problems.append(f"samples[{idx}].con_num 必须是整数数组（每端子 conNum）")
        term_order = entry["term_order"]
        if not (isinstance(term_order, list) and all(isinstance(x, str) for x in term_order)):
            problems.append(f"samples[{idx}].term_order 必须是字符串数组（端子名，按槽位序）")
        if isinstance(con_num, list) and isinstance(term_order, list) and len(con_num) != len(term_order):
            problems.append(f"samples[{idx}] con_num 与 term_order 长度不一致")
        if not isinstance(entry["sample_vi"], str) or not entry["sample_vi"]:
            problems.append(f"samples[{idx}].sample_vi 必须是非空路径")
        if not isinstance(entry["source"], str) or not entry["source"]:
            problems.append(f"samples[{idx}].source 必须说明来源（synthetic:... / g2:...）")
        verified_at = entry["verified_at"]
        if verified_at is not None and not isinstance(verified_at, str):
            problems.append(f"samples[{idx}].verified_at 必须是 ISO 字符串或 null")
        lv_version = entry["lv_version"]
        if lv_version is not None and not isinstance(lv_version, str):
            problems.append(f"samples[{idx}].lv_version 必须是字符串或 null（采样 VI 自身版本）")
        host_version = entry["host_lv_version"]
        if host_version is not None and not isinstance(host_version, str):
            problems.append(f"samples[{idx}].host_lv_version 必须是字符串或 null（采样时宿主版本）")
        key = (str(signature), str(entry["sample_vi"]))
        if key in seen:
            problems.append(f"samples[{idx}] 与 samples[{seen[key]}] 重复（同签名+同 VI）")
        else:
            seen[key] = idx
    return problems


def load_registry(path: Path = DEFAULT_REGISTRY) -> dict[str, Any]:
    if not path.is_file():
        raise UsageError(f"registry 不存在：{path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UsageError(f"registry 不可读：{path}（{exc}）") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("components"), list):
        raise UsageError(f"registry 结构不对：{path}")
    return doc


def _empty_doc() -> dict[str, Any]:
    return {"schema": SCHEMA, "samples": []}


def write_samples(doc: dict[str, Any], path: Path = DEFAULT_SAMPLES) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dumps(doc), encoding="utf-8")


# --------------------------------------------------------------------- 从 VI 造一条 sample
def _import_vi_ir() -> Any:
    sys.path.insert(0, str(TOOLS))
    import vi_ir  # noqa: PLC0415 - 延迟导入，避免无 VI 场景付代价

    return vi_ir


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO))
    except ValueError:
        return str(path)


def _canon_kind(raw_type: str, name: str) -> str:
    """vi_ir 原始类型名 → 规范 kind（D-031 的 error 前缀规则必须在这里也生效）。"""
    kind = TYPE_MAP.get(str(raw_type), str(raw_type))
    if kind == "Cluster" and str(name).lower().startswith("error"):
        return "ErrorCluster"
    return kind


def sample_from_vi(
    vi_path: Path,
    source: str,
    verified_at: str | None,
    host_lv_version: str | None = None,
    dir_hints: dict[str, str] | None = None,
) -> dict[str, Any]:
    """用 vi_ir 读采样 VI，生成一条 sample 条目（只读 VI，不修改）。

    `lv_version` = 采样 VI **自身**的 LabVIEW 版本（二进制布局跟 VI 版本走）；
    `host_lv_version` = 采样时宿主 LabVIEW 版本（可选，只影响保存行为）。

    `dir_hints`：vi_ir 对某些端子（典型是 VISA/DAQmx 引用）读不出方向，
    传 `{端子名: "in"|"out"}` 兜底；只用于补 None，绝不覆盖 vi_ir 的读数。
    """
    if not vi_path.is_file():
        raise UsageError(f"采样 VI 不存在：{vi_path}")
    vi_ir = _import_vi_ir()
    try:
        ir = vi_ir.analyze(vi_path)
    except Exception as exc:  # noqa: BLE001 - vi_ir 的异常类型不向外暴露
        raise UsageError(f"vi_ir 解析失败：{vi_path}（{exc}）") from exc
    connector = ir["connector"]
    terminals = sorted(connector["terminals"], key=lambda item: item["index"])
    if not terminals:
        raise UsageError(
            f"{_rel(vi_path)} 的连接器没有任何已分配端子（多为 12 空槽），不能当采样；"
            "请在 GUI 里新建带端子的临时采样 VI（见 sample-registration.md）"
        )
    off = [t for t in terminals if not t.get("on_connector", True)]
    if off:
        raise UsageError(
            f"{_rel(vi_path)} 有 {len(off)} 个端子未在连接器上（on_connector=false），不能当采样"
        )
    hints = {str(k): str(v) for k, v in (dir_hints or {}).items()}
    terms: list[tuple[str, str]] = []
    for t in terminals:
        name = str(t.get("name") or "")
        direction = str(t.get("direction") or "")
        if not direction or direction == "None":
            direction = hints.get(name, "")
        if direction == "in":
            direction = "input"
        elif direction == "out":
            direction = "output"
        terms.append((_canon_kind(str(t["type"]), name), direction))
    lv_version = str(ir.get("lv_version") or "")
    return {
        "signature": signature_of(terms),
        "pattern": str(connector["pattern"]),
        "conId": int(connector["con_id"]),
        "con_num": [int(t.get("conNum", t["index"])) for t in terminals],
        "term_order": [str(t.get("name") or f"#{t['index']}") for t in terminals],
        "sample_vi": _rel(vi_path),
        "source": source,
        "verified_at": verified_at,
        "lv_version": lv_version,
        "host_lv_version": host_lv_version,
    }


# --------------------------------------------------------------------- 查询/对照
def find_exact(doc: dict[str, Any], signature: str) -> list[dict[str, Any]]:
    return [s for s in doc["samples"] if s["signature"] == signature]


def same_count(doc: dict[str, Any], signature: str) -> list[dict[str, Any]]:
    count = signature_count(signature)
    return [s for s in doc["samples"] if signature_count(s["signature"]) == count]


def _signature_terms(signature: str) -> Counter[tuple[str, str]]:
    terms: Counter[tuple[str, str]] = Counter()
    for item in signature_items(signature):
        kind, _, direction = item.partition(":")
        terms[(kind, direction)] += 1
    return terms


def diff_signatures(expected: str, actual: str) -> list[str]:
    want = _signature_terms(expected)
    got = _signature_terms(actual)
    lines: list[str] = []
    for (kind, direction), count in sorted((want - got).items()):
        lines.append(f"缺 {kind}({direction}) ×{count}")
    for (kind, direction), count in sorted((got - want).items()):
        lines.append(f"多 {kind}({direction}) ×{count}")
    if not lines and expected != actual:
        lines.append("签名多重集相同但字符串不同（实现不一致，需排查）")
    return lines


def lookup(doc: dict[str, Any], comp: dict[str, Any]) -> dict[str, Any]:
    component_id = str(comp["id"])
    expected = component_signature(comp)
    exact = find_exact(doc, expected)
    verified = [sample for sample in exact if sample.get("verified_at")]
    if exact:
        status = "exact"
        diff: list[str] = []
    else:
        candidates = same_count(doc, expected)
        status = "partial" if candidates else "none"
        diff = []
        for sample in candidates:
            diff.extend(diff_signatures(expected, sample["signature"]))
    gate_hint = "SAMPLES_READY" if verified else "NEEDS_CONNECTOR_SAMPLE"
    return {
        "id": component_id,
        "expected_signature": expected,
        "terminal_count": signature_count(expected),
        "status": status,
        "exact": exact,
        "verified": verified,
        "diff": diff,
        "gate_hint": gate_hint,
        "suggested_controls": suggested_controls(comp),
    }


def suggested_controls(comp: dict[str, Any]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for terminal in comp.get("terminals") or []:
        kind = TYPE_MAP.get(str(terminal.get("type")), str(terminal.get("type")))
        direction = str(terminal.get("dir") or "")
        hints = CONTROL_HINTS.get(kind)
        if hints is None:
            hint = f"{kind} 控件（G2 确认）"
        else:
            hint = hints[0] if direction == "in" else hints[1]
        rows.append(
            {
                "terminal": str(terminal.get("name")),
                "type": str(terminal.get("type")),
                "dir": direction,
                "lv_control": hint,
            }
        )
    return rows


def verify_entries(doc: dict[str, Any]) -> dict[str, Any]:
    """逐条回读采样 VI，检查"文件还在吗 / 现算签名还等于登记值吗"。

    动机（D-035）：`sample_vi` 允许指向 NI 安装目录的绝对路径（不复制入库），
    换机/升级 LabVIEW 后这些路径会静默失效——`validate` 只比签名、不看文件，
    等于把"证据已烂"当"证据仍在"。这里只诊断，绝不改 `verified_at`。
    """
    rows: list[dict[str, Any]] = []
    for sample in doc["samples"]:
        rel = str(sample.get("sample_vi") or "")
        row: dict[str, Any] = {
            "signature": sample.get("signature"),
            "sample_vi": rel,
            "status": "ok",
            "detail": "",
        }
        path = Path(rel)
        if not path.is_absolute():
            path = REPO / rel
        if not path.is_file():
            row["status"] = "missing_file"
            row["detail"] = "登记的文件不存在"
            rows.append(row)
            continue
        try:
            fresh = sample_from_vi(
                path,
                str(sample.get("source") or "extract"),
                sample.get("verified_at"),
                sample.get("host_lv_version"),
            )
        except Exception as exc:  # noqa: BLE001 - 任何失败都只是"这条证据不可用"
            row["status"] = "unreadable"
            row["detail"] = str(exc)[:200]
            rows.append(row)
            continue
        if fresh["signature"] != sample.get("signature"):
            row["status"] = "signature_mismatch"
            row["detail"] = "现算 %s" % fresh["signature"]
        elif int(fresh["conId"]) != int(sample.get("conId") or -1):
            row["status"] = "signature_mismatch"
            row["detail"] = "conId 现算 %s ≠ 登记 %s" % (fresh["conId"], sample.get("conId"))
        rows.append(row)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    problems = sum(n for status, n in counts.items() if status != "ok")
    return {"rows": rows, "counts": counts, "problems": problems}


def validate_samples(doc: dict[str, Any], registry: dict[str, Any]) -> dict[str, Any]:
    missing: list[dict[str, Any]] = []
    covered: list[str] = []
    for comp in registry["components"]:
        info = lookup(doc, comp)
        if info["status"] == "exact":
            covered.append(str(comp["id"]))
        else:
            missing.append(
                {
                    "id": str(comp["id"]),
                    "name_zh": comp.get("name_zh"),
                    "category": comp.get("category"),
                    "priority": str(comp.get("priority") or ("P0" if str(comp["id"]) in P0_IDS else "P1")),
                    "verified": bool(comp.get("verified")),
                    "expected_signature": info["expected_signature"],
                    "terminal_count": info["terminal_count"],
                    "status": info["status"],
                    "diff": info["diff"],
                    "gate_hint": info["gate_hint"],
                    "suggested_controls": info["suggested_controls"],
                }
            )
    p0_missing = [row["id"] for row in missing if row["priority"] == "P0"]
    return {
        "schema": SCHEMA,
        "samples_total": len(doc["samples"]),
        "samples_verified": sum(1 for s in doc["samples"] if s.get("verified_at")),
        "missing_samples": missing,
        "covered": covered,
        "p0_missing": p0_missing,
        "p0_missing_count": len(p0_missing),
        "samples_needed": len(missing),
    }


# --------------------------------------------------------------------- 渲染
def render_samples_table(doc: dict[str, Any]) -> list[str]:
    lines = [f"{'签名（kind:dir|…）':<58} {'pattern':<8} {'conId':<6} {'VI 版本':<8} verified"]
    for sample in doc["samples"]:
        verified = sample.get("verified_at") or "未真机确认"
        lv_version = sample.get("lv_version") or "?"
        lines.append(
            f"{sample['signature']:<58} {sample['pattern']:<8} {sample['conId']:<6} "
            f"{lv_version:<8} {verified}  {sample['sample_vi']}"
        )
    lines.append(f"共 {len(doc['samples'])} 条（verified {sum(1 for s in doc['samples'] if s.get('verified_at'))} 条）")
    return lines


def render_validate(report: dict[str, Any]) -> list[str]:
    lines = [
        f"采样：{report['samples_total']} 条（已真机确认 {report['samples_verified']} 条）",
        f"registry：覆盖 {len(report['covered'])} 个组件，缺采样 {report['samples_needed']} 个"
        f"（其中 P0 {report['p0_missing_count']} 个）",
    ]
    checks = report.get("file_checks")
    if checks:
        counts = checks["counts"]
        lines.append(
            "证据文件回读：problems=%d（%s）"
            % (checks["problems"], "，".join(f"{k}={v}" for k, v in sorted(counts.items())))
        )
        for row in checks["rows"]:
            if row["status"] != "ok":
                lines.append(f"  ✗ {row['status']}：{row['sample_vi']}（{row['detail']}）")
    if not report["missing_samples"]:
        lines.append("全部组件的连接器签名都有采样 → SAMPLES_READY")
        return lines
    lines.append("缺采样清单（G2 要造的临时采样 VI；expected_signature = 每端子 type+方向多重集）：")
    for row in report["missing_samples"]:
        lines.append(
            f"  - {row['id']} [{row['priority']}] {row['terminal_count']} 端子  {row['expected_signature']}"
        )
        if row["diff"]:
            lines.append("    与同端子数的现有采样差异：" + "；".join(row["diff"]))
        lines.append(
            "    控件建议：" + "；".join(f"{item['terminal']}（{item['lv_control']}）" for item in row["suggested_controls"])
        )
    lines.append(
        "离线阶段这些缺失属预期（registry 全 verified=false）→ 退出码 3；G2 造好采样 VI 后 "
        "`samples.py add --vi <该 VI> --verified-at <时间>` 再 validate 应转 0。"
    )
    return lines


def render_lookup(info: dict[str, Any]) -> list[str]:
    lines = [
        f"{info['id']}：期望签名 {info['expected_signature']}（{info['terminal_count']} 端子）",
        f"结果：{info['status']}；gate_hint={info['gate_hint']}",
    ]
    if info["status"] == "exact":
        for sample in info["exact"]:
            lines.append(
                f"  命中：{sample['pattern']} conId={sample['conId']} ← {sample['sample_vi']}（{sample['source']}）"
            )
        if not info["verified"]:
            lines.append("  注意：命中的采样 verified_at=null（未真机确认），门禁仍不放行。")
        return lines
    if info["status"] == "partial":
        lines.append("  同端子数的现有采样差异：" + "；".join(info["diff"]))
    else:
        lines.append("  仓库里没有任何同端子数的采样。")
    lines.append("  需在 GUI 里新建该签名的临时采样 VI（D-014：不许按端子数推断 Pattern/conId）。")
    for item in info["suggested_controls"]:
        lines.append(f"  - {item['terminal']}（{item['dir']}）：{item['lv_control']}")
    return lines


# --------------------------------------------------------------------- 子命令
def cmd_list(args: argparse.Namespace) -> int:
    doc = load_samples(args.samples)
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        for line in render_samples_table(doc):
            log(line)
    return EXIT_OK


def cmd_add(args: argparse.Namespace) -> int:
    doc = load_samples(args.samples) if args.samples.is_file() else _empty_doc()
    source = args.source or "synthetic:not G2-verified"
    comp = None
    dir_hints: dict[str, str] | None = None
    if args.id:
        registry = load_registry(args.registry)
        comp = next(
            (item for item in registry["components"] if str(item.get("id")) == args.id),
            None,
        )
        if comp is None:
            raise UsageError(f"registry 里没有组件：{args.id}")
        # vi_ir 读不出方向的端子（引用类）用组件声明的方向兜底；只补 None，不覆盖读数
        dir_hints = {
            str(t.get("name")): str(t.get("dir"))
            for t in (comp.get("terminals") or [])
            if t.get("name") and t.get("dir")
        }
    entry = sample_from_vi(args.vi, source, args.verified_at, args.host_version, dir_hints)
    if comp is not None:
        expected = component_signature(comp)
        if expected != entry["signature"]:
            log(f"签名不符：{args.id} 期望 {expected}，该 VI 实际 {entry['signature']}")
            log("该采样不能登记为这个组件的连接器来源（D-014）；未写入。")
            return EXIT_ISSUES
    existing = [s for s in doc["samples"] if s["sample_vi"] == entry["sample_vi"]]
    if existing:
        current = existing[0]
        same_host = current.get("host_lv_version") == entry.get("host_lv_version")
        if current["signature"] == entry["signature"] and current.get("verified_at") == entry["verified_at"] and same_host:
            log(f"已存在（幂等，不重复写）：{entry['sample_vi']} → {entry['signature']}")
            return EXIT_OK
        doc["samples"] = [s for s in doc["samples"] if s["sample_vi"] != entry["sample_vi"]]
        doc["samples"].append(entry)
        write_samples(doc, args.samples)
        log(f"已更新采样：{entry['sample_vi']} → {entry['signature']}")
        return EXIT_OK
    doc["samples"].append(entry)
    write_samples(doc, args.samples)
    log(f"已登记采样：{entry['sample_vi']} → {entry['signature']}（pattern={entry['pattern']} conId={entry['conId']}）")
    if not args.verified_at:
        log("verified_at=null：这是合成/未真机确认的采样，门禁不会放行（G2 真机确认时补 --verified-at）。")
    return EXIT_OK


def cmd_validate(args: argparse.Namespace) -> int:
    doc = load_samples(args.samples)
    registry = load_registry(args.registry)
    report = validate_samples(doc, registry)
    if getattr(args, "check_files", True):
        report["file_checks"] = verify_entries(doc)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for line in render_validate(report):
            log(line)
    if report.get("file_checks") and report["file_checks"]["problems"]:
        # 证据文件烂了比"缺证据"更严重：缺证据是预期的（rc=3），烂证据是事故（rc=1）。
        return EXIT_ISSUES
    return EXIT_OK if not report["missing_samples"] else EXIT_EXPECTED_MISSING


def cmd_lookup(args: argparse.Namespace) -> int:
    doc = load_samples(args.samples)
    registry = load_registry(args.registry)
    comp = next((item for item in registry["components"] if str(item.get("id")) == args.id), None)
    if comp is None:
        raise UsageError(f"registry 里没有组件：{args.id}")
    info = lookup(doc, comp)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        for line in render_lookup(info):
            log(line)
    return EXIT_OK if info["status"] == "exact" else EXIT_ISSUES


# --------------------------------------------------------------------- 入口
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="samples.py",
        description="components/samples.json 的登记/查询/校验器（D-016）",
    )
    parser.add_argument("--samples", type=Path, default=DEFAULT_SAMPLES, help="samples.json 路径")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY, help="registry.json 路径")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出已登记采样")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(fn=cmd_list)

    p_add = sub.add_parser("add", help="用 vi_ir 从采样 VI 自动生成一条 sample")
    p_add.add_argument("--vi", type=Path, required=True, help="采样 VI（只读）")
    p_add.add_argument("--id", default=None, help="可选：期望与该组件签名一致，不一致则拒绝登记")
    p_add.add_argument("--source", default=None, help="来源说明（默认 synthetic:not G2-verified）")
    p_add.add_argument("--verified-at", default=None, help="真机确认时间（ISO）；G2 才填")
    p_add.add_argument(
        "--host-version",
        default=None,
        help="采样时宿主 LabVIEW 版本（可选，如 25.1f0）；采样 VI 自身版本自动写入 lv_version",
    )
    p_add.add_argument("--json", action="store_true")
    p_add.set_defaults(fn=cmd_add)

    p_val = sub.add_parser("validate", help="对照 registry 找出缺哪些采样")
    p_val.add_argument("--json", action="store_true")
    p_val.add_argument(
        "--check-files",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="回读每条采样 VI，检查文件还在且签名未漂移（默认开；证据失效比缺证据更严重）",
    )
    p_val.set_defaults(fn=cmd_validate)

    p_lookup = sub.add_parser("lookup", help="查单个组件的采样状态（exact/partial/none）")
    p_lookup.add_argument("--id", required=True)
    p_lookup.add_argument("--json", action="store_true")
    p_lookup.set_defaults(fn=cmd_lookup)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.fn(args))
    except UsageError as exc:
        log(f"错误：{exc}")
        return EXIT_USAGE
    except SchemaError as exc:
        log("samples.json 结构不合法：")
        for problem in exc.problems:
            log(f"  - {problem}")
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
