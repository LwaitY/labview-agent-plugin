"""采样日登记器：扫一个目录里的采样 VI，按签名自动对上 registry 组件并登记（D-016）。

动机
----
GUI 采样日要在 `gen\\templates\\` 下造 4~6 个采样 VI，然后对每个 VI 手工跑
`tools\\samples.py add --vi ... --id ...`（id 要记对、签名不必对了工具才拒）。本工具把
这一步压成一条命令：**扫目录 → 读 vi_ir → 用签名匹配 registry → 给出 id → 登记**，
并在登记前复算签名，签名不符绝不当"可造"证据（D-014 / D-016）。

它**不复制** `tools/samples.py` 的判定逻辑（那是唯一规范）：读采样用
`samples.sample_from_vi()`、签名用 `samples.component_signature()`、校验用
`samples.check_samples()`、写盘用 `samples.write_samples()`。

只用离线文件（vi_ir 解析 .vi），零 COM，不需要 LabVIEW。

契约
----
- 采样 VI 必须真的带连接器端子（`on_connector` 全为真、端子数 ≥ 1），否则报错跳过。
- 匹配规则：`samples.component_signature(组件) == 采样签名`；0 个 → `UNMATCHED`，
  多个 → `AMBIGUOUS`（不猜，用 `--map` 显式指定）。
- 已经有同 `sample_vi` 的条目时按 `samples.py add` 的语义覆盖（幂等）。
- 不写 registry、不改 `verified`：登记 ≠ 可造。

用法
----
    python -X utf8 tools\\sample_register.py scan --from gen\\templates
    python -X utf8 tools\\sample_register.py scan --from gen\\templates \\
        --verified-at 2026-10-25T15:00:00+08:00 --host-version 25.1f0 --apply
    python -X utf8 tools\\sample_register.py scan --from gen\\templates --map gen\\tmp\\map.json --json
    python -X utf8 tools\\sample_register.py selftest

产物：`<out>\\SAMPLING_SESSION.md`（人读）+ `<out>\\plan.json`（机器读，schema
`sample-register/1`）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DEFAULT_DIR = REPO / "gen" / "templates"
DEFAULT_OUT = REPO / "gen" / "tmp" / "sample_session"
SCHEMA = "sample-register/1"

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2
EXIT_EMPTY = 3

# 每个采样 VI 的处置
ACTION_REGISTER = "REGISTER"
ACTION_ALREADY = "ALREADY_REGISTERED"
ACTION_AMBIGUOUS = "AMBIGUOUS"
ACTION_UNMATCHED = "UNMATCHED"
ACTION_NO_CONNECTOR = "NO_CONNECTOR"
ACTION_PARSE_ERROR = "PARSE_ERROR"


def _import_samples() -> Any:
    sys.path.insert(0, str(TOOLS))
    import samples  # noqa: PLC0415 - 延迟导入，避免无 VI 场景付代价

    return samples


# --------------------------------------------------------------------- 纯函数部分
def empty_doc() -> dict[str, Any]:
    return {"schema": "labview-samples/v1", "samples": []}


def classify(
    entry: dict[str, Any],
    registry: dict[str, Any],
    doc: dict[str, Any],
    mapping: dict[str, str] | None = None,
    samples_mod: Any = None,
) -> dict[str, Any]:
    """判定一条采样该登记给哪个组件（纯函数，便于单测）。"""
    samples = samples_mod or _import_samples()
    signature = entry["signature"]
    sample_vi = entry["sample_vi"]
    candidates = [
        str(comp.get("id"))
        for comp in registry.get("components", [])
        if samples.component_signature(comp) == signature
    ]
    hint_id = (mapping or {}).get(Path(sample_vi).name)
    result: dict[str, Any] = {
        "sample_vi": sample_vi,
        "signature": signature,
        "candidates": candidates,
        "hint_id": hint_id,
        "action": ACTION_UNMATCHED,
        "component": None,
        "reason": "",
    }

    existing = [item for item in doc.get("samples", []) if item.get("sample_vi") == sample_vi]
    if existing:
        current = existing[0]
        if current.get("signature") == signature and current.get("verified_at") == entry.get("verified_at"):
            result["action"] = ACTION_ALREADY
            result["reason"] = "同 sample_vi 的同签名条目已存在（幂等）"
            return result

    if hint_id:
        if hint_id not in candidates:
            result["action"] = ACTION_UNMATCHED
            result["reason"] = (
                f"--map 指定的 {hint_id} 签名不符（该组件签名与采样不一致，D-014 不许登记）"
            )
            return result
        result["action"] = ACTION_REGISTER
        result["component"] = hint_id
        result["reason"] = "--map 显式指定"
        return result

    if len(candidates) == 1:
        result["action"] = ACTION_REGISTER
        result["component"] = candidates[0]
        result["reason"] = "签名唯一匹配"
        return result
    if not candidates:
        result["action"] = ACTION_UNMATCHED
        result["reason"] = "registry 里没有组件与该签名相同（检查端子类型/方向/个数）"
        return result
    result["action"] = ACTION_AMBIGUOUS
    result["reason"] = "多个组件签名相同，请用 --map 指定（不猜）"
    return result


def summarize(rows: list[dict[str, Any]], *, applied: bool) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["action"]] = counts.get(row["action"], 0) + 1
    issues = [
        row
        for row in rows
        if row["action"] in (ACTION_AMBIGUOUS, ACTION_UNMATCHED, ACTION_PARSE_ERROR, ACTION_NO_CONNECTOR)
    ]
    return {
        "schema": SCHEMA,
        "applied": applied,
        "counts": counts,
        "rows": rows,
        "issues": issues,
        "verdict": "OK" if not issues else "ISSUES",
    }


def render(payload: dict[str, Any]) -> str:
    lines = [
        "# 采样日登记报告",
        "",
        f"> 生成工具：`tools/sample_register.py`（schema `{SCHEMA}`）",
        "",
        f"- 结论：**{payload['verdict']}**"
        + ("（已写盘）" if payload["applied"] else "（dry-run，未写盘）"),
        f"- 统计：{json.dumps(payload['counts'], ensure_ascii=False)}",
        "",
        "| 采样 VI | 签名 | 判定 | 组件 | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in payload["rows"]:
        lines.append(
            "| `{vi}` | `{sig}` | {action} | {comp} | {reason} |".format(
                vi=row["sample_vi"],
                sig=row["signature"],
                action=row["action"],
                comp=row.get("component") or ("、".join(row.get("candidates") or []) or "-"),
                reason=row["reason"].replace("|", "\\|"),
            )
        )
    lines.append("")
    if payload["issues"]:
        lines.append("## 待处理")
        lines.append("")
        for row in payload["issues"]:
            lines.append(f"- `{row['sample_vi']}`：{row['action']} —— {row['reason']}")
        lines.append("")
    lines.append("## 下一步")
    lines.append("")
    lines.append("- 登记成功后跑 `python -X utf8 tools\\samples.py validate` 看还剩哪些组件缺采样。")
    lines.append("- 采样必须**真机 G2 当天**登记 `--verified-at`，否则门禁不会放行（D-016）。")
    lines.append("- 登记 ≠ 可造：组件 VI 的 `verified` 仍要人确认（D-010）。")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------- 扫描/登记
def scan_dir(
    src: Path,
    registry: dict[str, Any],
    doc: dict[str, Any],
    mapping: dict[str, str] | None = None,
    *,
    verified_at: str | None = None,
    host_version: str | None = None,
    source: str = "gui:sample-vi",
) -> list[dict[str, Any]]:
    samples = _import_samples()
    rows: list[dict[str, Any]] = []
    vIs = sorted(p for p in src.glob("sample_*.vi") if p.is_file())
    for path in vIs:
        rel = path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else path.as_posix()
        try:
            entry = samples.sample_from_vi(path, source, verified_at, host_version)
        except Exception as exc:  # noqa: BLE001 - 采样 VI 坏了不该中断整批
            text = str(exc)
            action = ACTION_NO_CONNECTOR if "连接器" in text else ACTION_PARSE_ERROR
            rows.append(
                {
                    "sample_vi": rel,
                    "signature": "",
                    "candidates": [],
                    "hint_id": (mapping or {}).get(path.name),
                    "action": action,
                    "component": None,
                    "reason": text.replace("|", "\\|"),
                }
            )
            continue
        row = classify(entry, registry, doc, mapping)
        row["sample_vi"] = entry["sample_vi"]
        row["entry"] = entry
        rows.append(row)
    return rows


def apply_rows(
    rows: list[dict[str, Any]],
    doc: dict[str, Any],
    samples_path: Path,
) -> dict[str, Any]:
    """只把 REGISTER 行写进 samples 文档；ALREADY 行不动（幂等），没有可写内容时不写盘。"""
    samples = _import_samples()
    added = 0
    for row in rows:
        if row["action"] != ACTION_REGISTER:
            continue
        entry = row.get("entry")
        if entry is None:
            continue
        doc["samples"] = [item for item in doc["samples"] if item.get("sample_vi") != entry["sample_vi"]]
        doc["samples"].append(entry)
        added += 1
    if not added and samples_path.is_file():
        return {"added": 0, "total": len(doc["samples"]), "written": False}
    if not added:
        return {"added": 0, "total": len(doc["samples"]), "written": False}
    problems = samples.check_samples(doc)
    if problems:  # 写盘前自检，绝不写坏表
        raise ValueError("samples.json 自检不过：" + "；".join(problems))
    samples.write_samples(doc, samples_path)
    return {"added": added, "total": len(doc["samples"]), "written": True}


def run(
    src: Path,
    *,
    registry_path: Path,
    samples_path: Path,
    out: Path,
    mapping: dict[str, str] | None = None,
    verified_at: str | None = None,
    host_version: str | None = None,
    apply: bool = False,
) -> tuple[dict[str, Any], int]:
    samples = _import_samples()
    if not src.is_dir():
        raise FileNotFoundError(2, f"目录不存在：{src}", str(src))
    registry = samples.load_registry(registry_path)
    doc = samples.load_samples(samples_path) if samples_path.is_file() else empty_doc()
    rows = scan_dir(
        src,
        registry,
        doc,
        mapping,
        verified_at=verified_at,
        host_version=host_version,
    )
    payload = summarize(rows, applied=apply)
    if apply:
        info = apply_rows(rows, doc, samples_path)
        payload["written"] = info
    payload["samples_path"] = samples_path.relative_to(REPO).as_posix() if samples_path.is_relative_to(REPO) else str(samples_path)
    payload["src"] = src.relative_to(REPO).as_posix() if src.is_relative_to(REPO) else str(src)

    out.mkdir(parents=True, exist_ok=True)
    plan = dict(payload)
    for row in plan["rows"]:
        row.pop("entry", None)
    (out / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out / "SAMPLING_SESSION.md").write_text(render(payload), encoding="utf-8")

    if not rows:
        return payload, EXIT_EMPTY
    return payload, (EXIT_OK if payload["verdict"] == "OK" else EXIT_ISSUES)


# --------------------------------------------------------------------- CLI
def _parse_map(path: str | None) -> dict[str, str] | None:
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        raise ValueError("--map 需要 JSON 对象：{\"sample_xxx.vi\": \"组件id\"}")
    return data


def selftest() -> int:
    samples = _import_samples()
    checks: list[tuple[str, bool]] = []

    def chk(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    def comp(cid: str, terms: list[tuple[str, str]]) -> dict[str, Any]:
        return {
            "id": cid,
            "terminals": [
                {"name": f"t{i}", "dir": direction, "type": kind}
                for i, (kind, direction) in enumerate(terms)
            ],
        }

    three_f64 = [("NumFloat64", "out"), ("NumFloat64", "in"), ("NumFloat64", "in")]
    reg = {"components": [comp("a.three", three_f64)]}
    doc = empty_doc()
    entry = {
        "signature": samples.signature_of([("NumFloat64", "output"), ("NumFloat64", "input"), ("NumFloat64", "input")]),
        "sample_vi": "gen/templates/sample_a.vi",
        "verified_at": None,
    }
    row = classify(entry, reg, doc, None, samples)
    chk("唯一匹配 → REGISTER", row["action"] == ACTION_REGISTER and row["component"] == "a.three")

    reg2 = {"components": [comp("a.three", three_f64), comp("b.three", three_f64)]}
    row = classify(entry, reg2, doc, None, samples)
    chk("多匹配 → AMBIGUOUS", row["action"] == ACTION_AMBIGUOUS and len(row["candidates"]) == 2)

    row = classify(entry, reg2, doc, {"sample_a.vi": "b.three"}, samples)
    chk("--map 消歧 → REGISTER", row["action"] == ACTION_REGISTER and row["component"] == "b.three")

    row = classify(entry, reg2, doc, {"sample_a.vi": "c.none"}, samples)
    chk("--map 指错 → UNMATCHED", row["action"] == ACTION_UNMATCHED)

    reg3 = {"components": [comp("z.one", [("NumInt32", "in")])]}
    row = classify(entry, reg3, doc, None, samples)
    chk("无匹配 → UNMATCHED", row["action"] == ACTION_UNMATCHED)

    doc_has = {"schema": "labview-samples/v1", "samples": [dict(entry, source="x")]}
    row = classify(entry, reg, doc_has, None, samples)
    chk("同 sample_vi 同 verified_at → ALREADY", row["action"] == ACTION_ALREADY)

    payload = summarize([row], applied=False)
    chk("汇总 verdict", payload["verdict"] == "OK" and payload["counts"][ACTION_ALREADY] == 1)
    payload = summarize([{"action": ACTION_UNMATCHED, "sample_vi": "x", "signature": "", "reason": "r"}], applied=False)
    chk("有问题 verdict=ISSUES", payload["verdict"] == "ISSUES")

    text = render(payload)
    chk("报告含表格头", "| 采样 VI | 签名 | 判定 |" in text)
    chk("报告含下一步", "samples.py validate" in text)

    issues_payload = summarize(
        [{"action": ACTION_UNMATCHED, "sample_vi": "x", "signature": "", "reason": "r"}],
        applied=False,
    )
    chk("有 issue 时报告含待处理段", "## 待处理" in render(issues_payload))

    passed = sum(1 for _, okk in checks if okk)
    for name, okk in checks:
        print(f"  {'PASS' if okk else 'FAIL'}  {name}")
    print(f"SAMPLE_REGISTER_SELFTEST={'PASS' if passed == len(checks) else 'FAIL'} {passed}/{len(checks)}")
    return EXIT_OK if passed == len(checks) else EXIT_ISSUES


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="采样日登记器：扫目录自动按签名登记采样（D-016）")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("scan", help="扫目录并登记")
    p.add_argument("--from", dest="src", default=str(DEFAULT_DIR), help="采样 VI 目录（默认 gen/templates）")
    p.add_argument("--registry", default=str(REPO / "components" / "registry.json"))
    p.add_argument("--samples", default=str(REPO / "components" / "samples.json"))
    p.add_argument("--out", default=str(DEFAULT_OUT), help="报告输出目录")
    p.add_argument("--map", default=None, help="消歧 JSON：{\"sample_x.vi\": \"组件id\"}")
    p.add_argument("--verified-at", default=None, help="真机确认时间（ISO）；G2 当天才填")
    p.add_argument("--host-version", default=None, help="采样时宿主版本，如 25.1f0")
    p.add_argument("--apply", action="store_true", help="真的写 samples.json（默认 dry-run）")
    p.add_argument("--json", action="store_true", help="stdout 只输出 JSON")

    sub.add_parser("selftest", help="离线自检")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.cmd in (None, "selftest"):
        return selftest()
    try:
        payload, rc = run(
            Path(args.src),
            registry_path=Path(args.registry),
            samples_path=Path(args.samples),
            out=Path(args.out),
            mapping=_parse_map(args.map),
            verified_at=args.verified_at,
            host_version=args.host_version,
            apply=args.apply,
        )
    except FileNotFoundError as exc:
        print(f"[sample_register] 出错：{exc}", file=sys.stderr)
        return EXIT_USAGE
    except ValueError as exc:
        print(f"[sample_register] 出错：{exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        sys.stdout.write(render(payload))
        sys.stderr.write(
            f"SAMPLE_REGISTER={payload['verdict']} rc={rc} "
            f"applied={payload['applied']} out={args.out}\n"
        )
    return rc


if __name__ == "__main__":
    sys.exit(main())
