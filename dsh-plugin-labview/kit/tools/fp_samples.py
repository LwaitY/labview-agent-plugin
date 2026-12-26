#!/usr/bin/env python
"""`components/fp_samples.json` 的登记/查询/校验器（D-018；零 COM、零 VBS、不联网）。

背景
----
D-018：`components/samples.json`（D-016）登记的是**连接器事实**（端子签名 + Pattern/conId）；
而"前面板对象（FP 控件/指示器）的 GUI 采样"是另一类事实：`Timestamp` 输入、
`Error Cluster` 输出这类对象在仓库提取件里没有样本，只能靠用户在 GUI 里建一张
`fp_control_zoo.vi` 后采样。本工具把这类采样登记进 `components/fp_samples.json`
（schema `labview-fp-samples/v1`），供 `tools/comp_fab.py` 的 `Evidence.fp_for()` 消费。

边界（必须记住）
----------------
**登记 ≠ 可造**。`gen/scripts/` 里没有 fPDCO/ddoList/conNum 的写入代码——从采样 VI
克隆 FP 控件的能力尚未实现。本工具只做"登记 + 校验 + 证据化"；`comp_fab` 的
`build_gate()` 仍只认连接器采样 `verified`（D-014/D-016 不变）。
2026-12-23 用户改口径：采样也可以由 MCP（`lvai_generate_vi` + `pylabview`）生成，
`source="mcp"` 单独计数；`verified_at` 由该次生成/测量 + LabVIEW 加载成功的证据置位。

用法
----
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\fp_samples.py add --vi gen/templates/sub_add_template.vi
        --kind NumFloat64 --direction input --control-name 输入A
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\fp_samples.py add-all --vi gen/templates/fp_control_zoo.vi
        （一次登记整颗 VI：控件→input、指示器→output；非规范 kind 跳过）
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\fp_samples.py list --json
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\fp_samples.py lookup --kind Timestamp --direction input
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\fp_samples.py validate

退出码
------
    0 OK（add/add-all 写入/幂等；list/lookup 正常；validate 无问题）
    1 lookup 未命中；add-all 没有可登记对象（不写盘）
    2 用法、文件或 JSON/schema 错误
    3 校验不通过（add/add-all 的控件不存在/不符；validate 有 problems）
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DEFAULT_FP_SAMPLES = REPO / "components" / "fp_samples.json"

SCHEMA = "labview-fp-samples/v1"
SAMPLE_FIELDS = (
    "kind",
    "direction",
    "control_name",
    "fp_index",
    "sample_vi",
    "source",
    "lv_version",
    "host_lv_version",
    "verified_at",
    "notes",
)
DIRECTIONS = ("input", "output")
SOURCES = ("gui", "extract", "mcp")

EXIT_OK = 0
EXIT_MISS = 1
EXIT_USAGE = 2
EXIT_INVALID = 3


class UsageError(Exception):
    """用法或文件错误（→ rc=2）。"""


class SchemaError(Exception):
    """fp_samples.json 结构不合法（→ rc=2）。"""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("；".join(problems))
        self.problems = problems


class CheckError(Exception):
    """校验不通过（→ rc=3），例如采样 VI 里没有该控件。"""


def _import_samples() -> Any:
    """复用 `tools/samples.py` 的 CANONICAL_KINDS（唯一规范 = vi_ir 类型名）。"""
    sys.path.insert(0, str(TOOLS))
    import samples  # noqa: PLC0415 — 延迟导入，避免无 VI 场景付代价

    return samples


def _canonical_kinds() -> frozenset[str]:
    try:
        return frozenset(_import_samples().CANONICAL_KINDS)
    except (ImportError, OSError):  # pragma: no cover - 仓库结构异常时兜底
        return frozenset(
            {
                "NumInt32",
                "NumUInt32",
                "NumUInt16",
                "NumFloat64",
                "String",
                "Path",
                "Boolean",
                "Array<NumFloat64>",
                "Refnum",
                "Timestamp",
                "ErrorCluster",
                "Cluster",
            }
        )


CANONICAL_KINDS = _canonical_kinds()


def is_canonical_kind(kind: Any) -> bool:
    """规范 kind：`vi_ir.kind_name()` 的名字；数组写 `Array<元素>`。"""
    if not isinstance(kind, str) or not kind:
        return False
    if kind in CANONICAL_KINDS:
        return True
    if kind.startswith("Array<") and kind.endswith(">"):
        inner = kind[len("Array<") : -1]
        return inner in CANONICAL_KINDS and not inner.startswith("Array<")
    return False


def canon_fp_kind(raw: Any, name: Any) -> str:
    """FP 对象的规范 kind：vi_ir 的 `Cluster` 在名字以 error 开头时算 `ErrorCluster`（D-031 同一规则）。"""
    kind = str(raw or "")
    if kind == "Cluster" and str(name or "").lower().startswith("error"):
        return "ErrorCluster"
    return kind


def log(msg: str) -> None:
    print(f"[fp_samples] {msg}", flush=True)


def _dumps(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def _rel(path: Path) -> str:
    """仓库内相对路径，统一正斜杠（登记表入库、跨平台一致；LabVIEW/Windows 不敏感）。"""
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


def _import_vi_ir() -> Any:
    sys.path.insert(0, str(TOOLS))
    import vi_ir  # noqa: PLC0415 — 延迟导入

    return vi_ir


def _vi_ir(vi_path: Path) -> dict[str, Any]:
    if not vi_path.is_file():
        raise UsageError(f"采样 VI 不存在：{vi_path}")
    try:
        return _import_vi_ir().analyze(vi_path)
    except Exception as exc:  # noqa: BLE001 — vi_ir 的异常类型不向外暴露
        raise UsageError(f"vi_ir 解析失败：{vi_path}（{exc}）") from exc


# --------------------------------------------------------------------- 载入/校验
def _empty_doc() -> dict[str, Any]:
    return {"schema": SCHEMA, "updated_at": None, "samples": []}


def load_doc(path: Path = DEFAULT_FP_SAMPLES) -> dict[str, Any]:
    if not path.is_file():
        raise UsageError(f"fp_samples 文件不存在：{path}（先 add 一条，或建空骨架）")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UsageError(f"fp_samples 文件不可读：{path}（{exc}）") from exc
    problems = check_fp_samples(doc)
    if problems:
        raise SchemaError(problems)
    return doc


def _iso_like(value: str) -> bool:
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def check_fp_samples(doc: Any) -> list[str]:
    """结构校验（不打开 VI；打开校验在 validate_doc）。"""
    problems: list[str] = []
    if not isinstance(doc, dict):
        return ['顶层必须是对象：{"schema": "labview-fp-samples/v1", "samples": []}']
    if doc.get("schema") != SCHEMA:
        problems.append(f"顶层 schema 必须是 {SCHEMA!r}（当前 {doc.get('schema')!r}）")
    samples = doc.get("samples")
    if not isinstance(samples, list):
        problems.append("顶层 samples 必须是数组")
        return problems
    seen: set[tuple[str, str, str, str]] = set()
    for idx, entry in enumerate(samples):
        if not isinstance(entry, dict):
            problems.append(f"samples[{idx}] 必须是对象")
            continue
        missing = [field for field in SAMPLE_FIELDS if field not in entry]
        if missing:
            problems.append(f"samples[{idx}] 缺字段：{', '.join(missing)}")
            continue
        if not is_canonical_kind(entry["kind"]):
            problems.append(
                f"samples[{idx}].kind {entry['kind']!r} 不是规范 kind"
                f"（唯一规范 = vi_ir 类型名：{'/'.join(sorted(CANONICAL_KINDS))}；"
                "数组写 Array<元素>；禁止 Bool/DBL 等旁支写法）"
            )
        if entry["direction"] not in DIRECTIONS:
            problems.append(f"samples[{idx}].direction 必须是 input 或 output：{entry['direction']!r}")
        if not isinstance(entry["control_name"], str) or not entry["control_name"]:
            problems.append(f"samples[{idx}].control_name 必须是非空字符串（FP 对象 label）")
        fp_index = entry["fp_index"]
        if not isinstance(fp_index, int) or isinstance(fp_index, bool) or fp_index < 0:
            problems.append(f"samples[{idx}].fp_index 必须是非负整数（vi_ir 列表里的 0 基下标）")
        if not isinstance(entry["sample_vi"], str) or not entry["sample_vi"]:
            problems.append(f"samples[{idx}].sample_vi 必须是非空路径")
        if entry["source"] not in SOURCES:
            problems.append(f"samples[{idx}].source 必须是 gui、extract 或 mcp：{entry['source']!r}")
        for field in ("lv_version", "host_lv_version", "notes"):
            if entry[field] is not None and not isinstance(entry[field], str):
                problems.append(f"samples[{idx}].{field} 必须是字符串或 null")
        verified_at = entry["verified_at"]
        if verified_at is not None and not (isinstance(verified_at, str) and _iso_like(verified_at)):
            problems.append(
                f"samples[{idx}].verified_at 必须是 ISO 时间字符串或 null：{verified_at!r}"
            )
        key = (
            str(entry["kind"]),
            str(entry["direction"]),
            str(entry["control_name"]),
            str(entry["sample_vi"]),
        )
        if key in seen:
            problems.append(f"samples[{idx}] 重复条目（kind,direction,control_name,sample_vi 相同）")
        seen.add(key)
    return problems


# --------------------------------------------------------------------- 从 VI 造/改一条
def find_fp(ir: dict[str, Any], kind: str, direction: str, control_name: str) -> tuple[str, int, dict]:
    """在 controls/indicators 里找 kind+label 一致的对象；找不到 → CheckError 列出实际清单。"""
    group = "controls" if direction == "input" else "indicators"
    records = ir.get(group) or []
    for index, rec in enumerate(records):
        if rec.get("name") == control_name and canon_fp_kind(rec.get("type"), rec.get("name")) == kind:
            return group, index, rec
    actual = [f"[{i}] {rec.get('type')}/{rec.get('name')}" for i, rec in enumerate(records)]
    raise CheckError(
        f"{kind} {direction} 的控件 {control_name!r} 在采样 VI 的 {group} 里不存在；"
        f"实际有 {len(records)} 个：{'; '.join(actual) if actual else '（空）'}"
    )


def collect_fp_objects(ir: dict[str, Any]) -> list[dict[str, Any]]:
    """把一颗 VI 的 FP 对象列成候选：控件→input、指示器→output（带是否规范 kind）。"""
    out: list[dict[str, Any]] = []
    for direction, group in (("input", "controls"), ("output", "indicators")):
        for index, rec in enumerate(ir.get(group) or []):
            kind = canon_fp_kind(rec.get("type"), rec.get("name"))
            out.append(
                {
                    "kind": kind,
                    "direction": direction,
                    "control_name": rec.get("name"),
                    "fp_index": index,
                    "canonical": is_canonical_kind(kind),
                }
            )
    return out


def make_entry(
    vi_path: Path,
    kind: str,
    direction: str,
    control_name: str,
    fp_index: int | None = None,
    verified_at: str | None = None,
    host_version: str | None = None,
    notes: str | None = None,
    source: str = "gui",
) -> dict[str, Any]:
    """打开 VI 实校验并生成一条登记条目（不写文件）。"""
    if direction not in DIRECTIONS:
        raise UsageError(f"--direction 必须是 input 或 output：{direction!r}")
    if source not in SOURCES:
        raise UsageError(f"--source 必须是 gui、extract 或 mcp：{source!r}")
    if not is_canonical_kind(kind):
        raise UsageError(f"--kind 不是规范 kind：{kind!r}")
    ir = _vi_ir(vi_path)
    return entry_from_ir(
        vi_path,
        ir,
        kind,
        direction,
        control_name,
        fp_index=fp_index,
        verified_at=verified_at,
        host_version=host_version,
        notes=notes,
        source=source,
    )


def entry_from_ir(
    vi_path: Path,
    ir: dict[str, Any],
    kind: str,
    direction: str,
    control_name: str,
    fp_index: int | None = None,
    verified_at: str | None = None,
    host_version: str | None = None,
    notes: str | None = None,
    source: str = "gui",
) -> dict[str, Any]:
    """从已打开的 VI IR 生成一条登记条目（不再重复打开 VI）。"""
    if source not in SOURCES:
        raise UsageError(f"--source 必须是 gui、extract 或 mcp：{source!r}")
    if not is_canonical_kind(kind):
        raise UsageError(f"--kind 不是规范 kind：{kind!r}")
    _group, found_index, _rec = find_fp(ir, kind, direction, control_name)
    if fp_index is not None and fp_index != found_index:
        raise CheckError(
            f"--fp-index={fp_index} 与实际下标 {found_index} 不一致"
            f"（{kind}/{direction}/{control_name!r} 在 vi_ir 列表里是第 {found_index} 个）"
        )
    entry = {
        "kind": kind,
        "direction": direction,
        "control_name": control_name,
        "fp_index": found_index if fp_index is None else fp_index,
        "sample_vi": _rel(vi_path),
        "source": source,
        "lv_version": str(ir.get("lv_version") or "") or None,
        "host_lv_version": host_version,
        "verified_at": verified_at,
        "notes": notes,
    }
    return entry


def _sort_key(entry: dict[str, Any]) -> tuple:
    return (
        str(entry.get("kind")),
        str(entry.get("direction")),
        str(entry.get("control_name")),
        str(entry.get("sample_vi")),
    )


def upsert_entry(doc: dict[str, Any], entry: dict[str, Any]) -> bool:
    """幂等写入：同 (kind,direction,control_name,sample_vi) 更新，否则追加。返回是否新增。"""
    key = _sort_key(entry)
    samples = doc.setdefault("samples", [])
    for idx, current in enumerate(samples):
        if _sort_key(current) == key:
            samples[idx] = entry
            samples.sort(key=_sort_key)
            return False
    samples.append(entry)
    samples.sort(key=_sort_key)
    return True


def write_doc(doc: dict[str, Any], path: Path = DEFAULT_FP_SAMPLES) -> None:
    problems = check_fp_samples(doc)
    if problems:
        raise SchemaError(problems)
    doc["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dumps(doc), encoding="utf-8")


# --------------------------------------------------------------------- 查询/校验
def filter_entries(
    doc: dict[str, Any], kind: str | None = None, direction: str | None = None
) -> list[dict[str, Any]]:
    out = []
    for entry in doc.get("samples") or []:
        if kind is not None and entry.get("kind") != kind:
            continue
        if direction is not None and entry.get("direction") != direction:
            continue
        out.append(entry)
    return out


def lookup(doc: dict[str, Any], kind: str, direction: str) -> list[dict[str, Any]]:
    return filter_entries(doc, kind=kind, direction=direction)


def validate_doc(doc: dict[str, Any], repo: Path = REPO) -> dict[str, Any]:
    """逐条打开采样 VI，确认该控件存在且 kind/方向/下标一致。"""
    report: dict[str, Any] = {
        "schema": doc.get("schema"),
        "total": len(doc.get("samples") or []),
        "verified": 0,
        "extract": 0,
        "gui": 0,
        "mcp": 0,
        "missing_file": 0,
        "mismatch": 0,
        "problems": [],
    }
    for entry in doc.get("samples") or []:
        if entry.get("verified_at"):
            report["verified"] += 1
        _src = entry.get("source")
        report[_src if _src in SOURCES else "gui"] += 1
        vi_rel = str(entry.get("sample_vi") or "")
        vi_path = Path(vi_rel)
        if not vi_path.is_absolute():
            vi_path = repo / vi_path
        label = f"{entry.get('kind')}/{entry.get('direction')}/{entry.get('control_name')!r}"
        if not vi_path.is_file():
            report["missing_file"] += 1
            report["problems"].append({"entry": label, "code": "missing_file", "detail": vi_rel})
            continue
        try:
            ir = _vi_ir(vi_path)
        except UsageError as exc:
            report["mismatch"] += 1
            report["problems"].append({"entry": label, "code": "unreadable", "detail": str(exc)})
            continue
        group = "controls" if entry.get("direction") == "input" else "indicators"
        records = ir.get(group) or []
        index = entry.get("fp_index")
        actual = records[index] if isinstance(index, int) and 0 <= index < len(records) else None
        if actual is None:
            report["mismatch"] += 1
            report["problems"].append(
                {
                    "entry": label,
                    "code": "mismatch",
                    "detail": f"fp_index={index} 越界（{group} 共 {len(records)} 个）",
                }
            )
            continue
        if (
            actual.get("name") != entry.get("control_name")
            or canon_fp_kind(actual.get("type"), actual.get("name")) != entry.get("kind")
        ):
            report["mismatch"] += 1
            report["problems"].append(
                {
                    "entry": label,
                    "code": "mismatch",
                    "detail": f"{group}[{index}] 实为 {actual.get('type')}/{actual.get('name')!r}",
                }
            )
    return report


# --------------------------------------------------------------------- 输出
def render_table(entries: list[dict[str, Any]]) -> list[str]:
    lines = ["KIND                  DIR     IDX  CONTROL_NAME          SOURCE   VERIFIED  SAMPLE_VI"]
    for e in entries:
        lines.append(
            "%-21s %-7s %-4s %-20s %-8s %-9s %s"
            % (
                e.get("kind"),
                e.get("direction"),
                e.get("fp_index"),
                e.get("control_name"),
                e.get("source"),
                "yes" if e.get("verified_at") else "-",
                e.get("sample_vi"),
            )
        )
    return lines


def _print_report(report: dict[str, Any]) -> None:
    verdict = "OK" if not report["problems"] else "FAIL"
    log(
        "FP_SAMPLES_VALIDATE=%s total=%d verified=%d problems=%d"
        % (verdict, report["total"], report["verified"], len(report["problems"]))
    )
    log(
        "  source: gui=%d extract=%d mcp=%d missing_file=%d mismatch=%d"
        % (
            report["gui"],
            report["extract"],
            report.get("mcp", 0),
            report["missing_file"],
            report["mismatch"],
        )
    )
    for problem in report["problems"]:
        log("  [%s] %s：%s" % (problem["code"], problem["entry"], problem["detail"]))


# --------------------------------------------------------------------- CLI
def cmd_list(args: argparse.Namespace) -> int:
    doc = load_doc(Path(args.fp_samples))
    entries = filter_entries(doc, kind=args.kind, direction=args.direction)
    if args.json:
        print(json.dumps(entries, ensure_ascii=False, indent=2))
    else:
        for line in render_table(entries):
            log(line)
        log("FP_SAMPLES_LIST total=%d kind=%s direction=%s" % (len(entries), args.kind, args.direction))
    return EXIT_OK


def cmd_add(args: argparse.Namespace) -> int:
    path = Path(args.fp_samples)
    if path.is_file():
        doc = load_doc(path)
    else:
        doc = _empty_doc()
    entry = make_entry(
        Path(args.vi),
        args.kind,
        args.direction,
        args.control_name,
        fp_index=args.fp_index,
        verified_at=args.verified_at,
        host_version=args.host_version,
        notes=args.notes,
        source=args.source,
    )
    if args.dry_run:
        log("FP_SAMPLES_ADD=DRY-RUN（未写文件）")
        print(_dumps(entry), end="")
        return EXIT_OK
    created = upsert_entry(doc, entry)
    write_doc(doc, path)
    log(
        "FP_SAMPLES_ADD=%s kind=%s direction=%s control_name=%s fp_index=%d sample_vi=%s source=%s verified=%s"
        % (
            "CREATED" if created else "UPDATED",
            entry["kind"],
            entry["direction"],
            entry["control_name"],
            entry["fp_index"],
            entry["sample_vi"],
            entry["source"],
            "yes" if entry["verified_at"] else "-",
        )
    )
    return EXIT_OK


def cmd_add_all(args: argparse.Namespace) -> int:
    """一次登记一颗采样 VI 里的所有规范 kind FP 对象（控件=input、指示器=output）。"""
    path = Path(args.fp_samples)
    doc = load_doc(path) if path.is_file() else _empty_doc()
    vi_path = Path(args.vi)
    ir = _vi_ir(vi_path)
    candidates = collect_fp_objects(ir)
    if args.kind is not None:
        candidates = [c for c in candidates if c["kind"] == args.kind]
    if args.direction is not None:
        candidates = [c for c in candidates if c["direction"] == args.direction]

    entries: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for cand in candidates:
        if not cand["canonical"]:
            skipped.append(cand)
            continue
        entries.append(
            entry_from_ir(
                vi_path,
                ir,
                cand["kind"],
                cand["direction"],
                cand["control_name"],
                fp_index=cand["fp_index"],
                verified_at=args.verified_at,
                host_version=args.host_version,
                notes=args.notes,
                source=args.source,
            )
        )

    if args.dry_run:
        log(
            "FP_SAMPLES_ADD_ALL=DRY-RUN vi=%s would=%d skipped_noncanonical=%d（未写文件）"
            % (_rel(vi_path), len(entries), len(skipped))
        )
        print(json.dumps({"entries": entries, "skipped": skipped}, ensure_ascii=False, indent=2))
        return EXIT_OK if entries else EXIT_MISS

    created = updated = 0
    for entry in entries:
        if upsert_entry(doc, entry):
            created += 1
        else:
            updated += 1
    if entries:
        write_doc(doc, path)
    for cand in skipped:
        log(
            "  SKIP %s %s %s（kind 不是规范 kind，不入表）"
            % (cand["direction"], cand["kind"], cand["control_name"])
        )
    log(
        "FP_SAMPLES_ADD_ALL=OK vi=%s created=%d updated=%d skipped_noncanonical=%d source=%s verified=%s"
        % (
            _rel(vi_path),
            created,
            updated,
            len(skipped),
            args.source,
            "yes" if args.verified_at else "-",
        )
    )
    return EXIT_OK if entries else EXIT_MISS


def cmd_lookup(args: argparse.Namespace) -> int:
    doc = load_doc(Path(args.fp_samples))
    entries = lookup(doc, args.kind, args.direction)
    if args.json:
        print(json.dumps(entries, ensure_ascii=False, indent=2))
    else:
        if not entries:
            log("FP_SAMPLES_LOOKUP=NONE kind=%s direction=%s" % (args.kind, args.direction))
        for line in render_table(entries):
            log(line)
    return EXIT_OK if entries else EXIT_MISS


def cmd_validate(args: argparse.Namespace) -> int:
    doc = load_doc(Path(args.fp_samples))
    report = validate_doc(doc)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_report(report)
    return EXIT_OK if not report["problems"] else EXIT_INVALID


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="FP 控件采样登记器（D-018；labview-fp-samples/v1；零 COM）"
    )
    parser.add_argument(
        "--fp-samples", default=str(DEFAULT_FP_SAMPLES), help="登记表路径（默认 components/fp_samples.json）"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列出已登记采样")
    p_list.add_argument("--kind", default=None)
    p_list.add_argument("--direction", choices=DIRECTIONS, default=None)
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_add = sub.add_parser("add", help="从采样 VI 实校验并登记（幂等）")
    p_add.add_argument("--vi", required=True, help="采样 VI 路径（会被 vi_ir 打开校验）")
    p_add.add_argument("--kind", required=True, help="规范 kind（vi_ir 类型名，数组写 Array<元素>）")
    p_add.add_argument("--direction", choices=DIRECTIONS, required=True)
    p_add.add_argument("--control-name", required=True, help="FP 对象 label（中文可以）")
    p_add.add_argument("--fp-index", type=int, default=None, help="可选：必须等于实际下标")
    p_add.add_argument("--verified-at", default=None, help="ISO 时间；只在 G2 真机确认后填")
    p_add.add_argument("--host-version", default=None, help="采样时宿主 LabVIEW 版本（如 25.1f0）")
    p_add.add_argument("--notes", default=None)
    p_add.add_argument("--source", choices=SOURCES, default="gui")
    p_add.add_argument("--dry-run", action="store_true", help="只校验并打印，不写文件")
    p_add.set_defaults(func=cmd_add)

    p_add_all = sub.add_parser("add-all", help="一次登记一颗采样 VI 里所有规范 kind 的 FP 对象")
    p_add_all.add_argument("--vi", required=True, help="采样 VI 路径（只打开一次）")
    p_add_all.add_argument("--kind", default=None, help="可选：只登记该 kind")
    p_add_all.add_argument("--direction", choices=DIRECTIONS, default=None, help="可选：只登记该方向")
    p_add_all.add_argument("--verified-at", default=None, help="ISO 时间；只在 G2 真机确认后填")
    p_add_all.add_argument("--host-version", default=None, help="采样时宿主 LabVIEW 版本（如 25.1f0）")
    p_add_all.add_argument("--notes", default=None)
    p_add_all.add_argument("--source", choices=SOURCES, default="gui")
    p_add_all.add_argument("--dry-run", action="store_true", help="只校验并打印，不写文件")
    p_add_all.set_defaults(func=cmd_add_all)

    p_lookup = sub.add_parser("lookup", help="按 kind+direction 查登记")
    p_lookup.add_argument("--kind", required=True)
    p_lookup.add_argument("--direction", choices=DIRECTIONS, required=True)
    p_lookup.add_argument("--json", action="store_true")
    p_lookup.set_defaults(func=cmd_lookup)

    p_validate = sub.add_parser("validate", help="逐条打开采样 VI 验证控件存在")
    p_validate.add_argument("--json", action="store_true")
    p_validate.set_defaults(func=cmd_validate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        print("ERROR: %s（rc=%d）" % (exc, EXIT_USAGE), file=sys.stderr)
        return EXIT_USAGE
    except SchemaError as exc:
        print("ERROR: fp_samples 结构不合法（rc=%d）：%s" % (EXIT_USAGE, exc), file=sys.stderr)
        return EXIT_USAGE
    except CheckError as exc:
        print("ERROR: %s（rc=%d）" % (exc, EXIT_INVALID), file=sys.stderr)
        return EXIT_INVALID


if __name__ == "__main__":
    sys.exit(main())
