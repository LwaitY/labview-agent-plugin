"""registry_patch.py — 把 component_intake 的收货材料安全写回 components/registry.json。

只做一件事：把 intake 生成的 `REGISTRY_PATCH.json` 里的 `golden_rel` 写进对应组件的
`"golden"` 字段（D-010：golden 非空 + 文件存在才允许 place/emit）。

安全约束（全部离线、零 COM）：

1. **绝不写 verified**：`verified` 只能由 L2 MassCompile / L3 测试台证据在真机日置 true；
   本工具对 `verified: true` 的组件直接拒绝（避免把已放行组件改坏）。
2. **端子契约必须一致**：patch 里的 `terminal_signature` 必须与 registry 现算签名逐项相等，
   否则拒绝（名字即契约，D-020）；不允许用 patch 偷偷改端子表。
3. **不重排整个文件**：只做文本级单行替换，registry 的格式（紧凑端子行、字段顺序）保持原样，
   便于 review diff。替换前用 JSON 解析校验，替换后再解析校验一次。
4. **幂等**：`golden` 已等于目标值 → `NOOP`，不写盘。

退出码：0 = APPLIED / NOOP；2 = 用法错；3 = 拒绝（REFUSED_*）；4 = patch/registry 非法或未知组件。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import samples  # noqa: E402  （仓库内共享库：TYPE_MAP / DIR_MAP）

DEFAULT_REGISTRY = REPO / "components" / "registry.json"
PATCH_SCHEMA = "registry-patch-apply/1"
GOLDEN_REL_DIR = "gen/verify/golden/components"

EXIT_OK, EXIT_USAGE, EXIT_REFUSED, EXIT_INVALID = 0, 2, 3, 4

_RE_GOLDEN_LINE = re.compile(r'^(\s*"golden":\s*)(null|"(?:[^"\\]|\\.)*")(\s*,?)\s*$')


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def load_json(path: Path | str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def find_entry(registry: dict[str, Any], cid: str) -> dict[str, Any] | None:
    for comp in registry.get("components") or []:
        if comp.get("id") == cid:
            return comp
    return None


def canonical_dir(value: Any) -> str:
    text = str(value or "").strip().lower()
    return samples.DIR_MAP.get(text, text)


def canonical_kind(value: Any) -> str:
    text = str(value or "").strip()
    return samples.TYPE_MAP.get(text, text) if text else ""


def terminal_signature(terms: list[dict[str, Any]], *, kind_key: str = "type") -> str:
    """规范签名：`kind:dir|kind:dir|…`，按 (名字不参与, 方向, 类型) 排序后拼接。

    名字不参与签名（签名描述"形状"，名字由端子对齐另行检查）。
    """
    items = []
    for term in terms or []:
        items.append(
            (
                canonical_dir(term.get("dir")),
                canonical_kind(term.get(kind_key) if term.get(kind_key) is not None else term.get("kind")),
            )
        )
    items.sort()
    return "|".join("%s:%s" % (kind, direction) for direction, kind in items)


def signature_from_registry(entry: dict[str, Any]) -> str:
    return terminal_signature(list(entry.get("terminals") or []), kind_key="type")


def signature_from_patch(patch: dict[str, Any]) -> str:
    declared = patch.get("terminal_signature")
    if isinstance(declared, str) and declared.strip():
        return declared.strip()
    return terminal_signature(list(patch.get("actual_terminals") or []), kind_key="kind")


def golden_rel_for(cid: str) -> str:
    return "%s/%s.json" % (GOLDEN_REL_DIR, cid)


def locate_golden_line(text: str, cid: str) -> tuple[int, str, str] | None:
    """返回 (1-based 行号, 旧值原文, 缩进)。只在该组件块内查找，避免改到别的组件。"""
    lines = text.splitlines()
    start = None
    for idx, line in enumerate(lines):
        if re.match(r'^\s*"id":\s*"%s"\s*,?\s*$' % re.escape(cid), line):
            start = idx
            break
    if start is None:
        return None
    for idx in range(start + 1, len(lines)):
        if re.match(r'^\s*"id":', lines[idx]):
            return None
        match = _RE_GOLDEN_LINE.match(lines[idx])
        if match:
            return idx + 1, match.group(2), match.group(1)
    return None


# --------------------------------------------------------------------------- #
# 判定
# --------------------------------------------------------------------------- #
def _result(action: str, *, cid: Any = None, reason: str = "", **extra: Any) -> dict[str, Any]:
    out = {
        "schema": PATCH_SCHEMA,
        "action": action,
        "component": cid,
        "reason": reason,
        "golden_before": None,
        "golden_after": None,
        "line": None,
        "changes": [],
    }
    out.update(extra)
    return out


def plan_apply(
    patch: dict[str, Any],
    registry: dict[str, Any],
    *,
    registry_text: str | None = None,
) -> dict[str, Any]:
    """纯函数：产出 {action, reason, golden_before/after, line}。不写盘。"""
    if not isinstance(patch, dict):
        return _result("INVALID_PATCH", reason="patch 不是 JSON 对象")
    cid = patch.get("id")
    if not isinstance(cid, str) or not cid.strip():
        return _result("INVALID_PATCH", reason="patch 缺 id")
    if patch.get("verified") not in (None, False):
        return _result(
            "REFUSED_VERIFIED_FORBIDDEN",
            cid=cid,
            reason="patch 不得携带 verified=%r；verified 只能由真机 L2/L3 证据置 true（D-010）"
            % (patch.get("verified"),),
        )

    entry = find_entry(registry, cid)
    if entry is None:
        return _result("REFUSED_UNKNOWN_COMPONENT", cid=cid, reason="registry 里没有组件 %s" % cid)

    if entry.get("verified") is True and entry.get("golden"):
        return _result(
            "REFUSED_VERIFIED_GUARD",
            cid=cid,
            reason="组件已 verified 且已有 golden；拒绝自动改写（需要时人工 review 后手改）",
            golden_before=entry.get("golden"),
        )

    want_sig = signature_from_patch(patch)
    have_sig = signature_from_registry(entry)
    if not want_sig:
        return _result("REFUSED_PATCH_INCOMPLETE", cid=cid, reason="patch 缺 terminal_signature / actual_terminals")
    if want_sig != have_sig:
        return _result(
            "REFUSED_TERMINAL_DRIFT",
            cid=cid,
            reason="端子契约不一致：registry=%s patch=%s（改 VI 或走契约变更，不许用 patch 改契约）"
            % (have_sig, want_sig),
            registry_signature=have_sig,
            patch_signature=want_sig,
        )

    vi_path = patch.get("vi_path")
    if isinstance(vi_path, str) and vi_path.strip() and entry.get("vi_path") and vi_path != entry.get("vi_path"):
        return _result(
            "REFUSED_VI_PATH_DRIFT",
            cid=cid,
            reason="patch.vi_path=%r 与 registry.vi_path=%r 不一致" % (vi_path, entry.get("vi_path")),
        )

    golden_rel = patch.get("golden_rel") or golden_rel_for(cid)
    if not isinstance(golden_rel, str) or not golden_rel.strip():
        return _result("REFUSED_GOLDEN_NOT_READY", cid=cid, reason="patch 未给 golden_rel")
    golden_rel = golden_rel.strip().replace("\\", "/")
    if not (REPO / golden_rel).is_file():
        return _result(
            "REFUSED_GOLDEN_NOT_READY",
            cid=cid,
            reason="golden 文件不存在：%s（先跑 component_intake.py --apply 生成指纹）" % golden_rel,
            golden_after=golden_rel,
        )

    current = entry.get("golden")
    if isinstance(current, str) and current.strip().replace("\\", "/") == golden_rel:
        return _result(
            "OK_NOOP",
            cid=cid,
            reason="registry.golden 已等于目标值",
            golden_before=current,
            golden_after=golden_rel,
        )

    text = registry_text if registry_text is not None else None
    if text is not None:
        located = locate_golden_line(text, cid)
        if located is None:
            return _result(
                "REFUSED_GOLDEN_LINE_NOT_FOUND",
                cid=cid,
                reason='registry 里找不到该组件块内的 "golden" 行（格式可能已变，拒绝盲改）',
                golden_after=golden_rel,
            )
        line_no, _old, _indent = located
    else:
        line_no = None

    return _result(
        "OK_UPDATE",
        cid=cid,
        reason="写入 golden",
        golden_before=current,
        golden_after=golden_rel,
        line=line_no,
        changes=["components.%s.golden: %r → %r" % (cid, current, golden_rel)],
    )


def apply_text(text: str, cid: str, golden_rel: str) -> tuple[str, int]:
    """文本级单行替换；调用前已由 plan_apply 校验过行存在。"""
    lines = text.splitlines()
    located = locate_golden_line(text, cid)
    assert located is not None
    line_no, _old, indent = located
    comma = ","
    tail_idx = line_no - 1
    raw = lines[tail_idx].rstrip()
    if not raw.endswith(","):
        comma = ""
    lines[tail_idx] = "%s%s%s" % (indent, json.dumps(golden_rel, ensure_ascii=False), comma)
    out = "\n".join(lines) + "\n"
    return out, line_no


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def run(patch_path: Path, registry_path: Path, *, dry_run: bool = False) -> tuple[dict[str, Any], str | None]:
    try:
        patch = load_json(patch_path)
    except (OSError, json.JSONDecodeError) as exc:
        return _result("INVALID_PATCH", reason="读不了 patch：%s" % exc), None
    try:
        registry_text = registry_path.read_text(encoding="utf-8")
        registry = json.loads(registry_text)
    except (OSError, json.JSONDecodeError) as exc:
        return _result("INVALID_REGISTRY", reason="读不了 registry：%s" % exc), None

    report = plan_apply(patch, registry, registry_text=registry_text)
    if report["action"] != "OK_UPDATE":
        return report, None

    new_text, line_no = apply_text(registry_text, report["component"], report["golden_after"])
    # 替换后自校验：JSON 可解析 + 目标组件 golden 正确 + 其它组件逐字段不变
    try:
        new_registry = json.loads(new_text)
    except json.JSONDecodeError as exc:  # pragma: no cover - 防御
        return _result("INVALID_REGISTRY", cid=report["component"], reason="改写后 JSON 不可解析：%s" % exc), None
    entry = find_entry(new_registry, report["component"])
    if not entry or entry.get("golden") != report["golden_after"]:
        return _result("INVALID_REGISTRY", cid=report["component"], reason="改写后 golden 未生效"), None
    before = {c.get("id"): c for c in registry.get("components") or []}
    after = {c.get("id"): c for c in new_registry.get("components") or []}
    if set(before) != set(after):
        return _result("INVALID_REGISTRY", cid=report["component"], reason="改写后组件集合变化"), None
    for other_id, old_comp in before.items():
        if other_id == report["component"]:
            continue
        if old_comp != after[other_id]:
            return _result("INVALID_REGISTRY", cid=report["component"], reason="改写影响了其它组件 %s" % other_id), None
    report["line"] = line_no
    if dry_run:
        return report, new_text
    registry_path.write_text(new_text, encoding="utf-8", newline="\n")
    return report, new_text


def render(report: dict[str, Any]) -> str:
    lines = [
        "# registry_patch 判定",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        "| 动作 | **%s** |" % report["action"],
        "| 组件 | `%s` |" % report.get("component"),
        "| 理由 | %s |" % (report.get("reason") or "-"),
        "| golden before | `%s` |" % report.get("golden_before"),
        "| golden after | `%s` |" % report.get("golden_after"),
        "| registry 行 | %s |" % (report.get("line") if report.get("line") else "-"),
    ]
    if report.get("changes"):
        lines += ["", "## 变更", ""]
        lines += ["- %s" % c for c in report["changes"]]
    lines += ["", "末行标记：`REGISTRY_PATCH=%s`" % report["action"]]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# 自检
# --------------------------------------------------------------------------- #
def selftest() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, ok: bool) -> None:
        checks.append((name, bool(ok)))

    sandbox = REPO / "gen" / "tmp" / ("registry_patch_selftest_%s" % uuid.uuid4().hex[:8])
    sandbox.mkdir(parents=True, exist_ok=True)
    try:
        golden_dir = sandbox / "golden"
        golden_dir.mkdir()
        golden_file = golden_dir / "demo.comp.json"
        golden_file.write_text("{}\n", encoding="utf-8")
        golden_rel = (golden_file.relative_to(REPO)).as_posix()

        registry = {
            "schema_version": 1,
            "components": [
                {
                    "id": "demo.comp",
                    "vi_path": "components/vi/demo/demo.vi",
                    "terminals": [
                        {"name": "a", "dir": "in", "type": "I32", "required": True},
                        {"name": "out", "dir": "out", "type": "NumFloat64"},
                    ],
                    "golden": None,
                    "verified": False,
                },
                {
                    "id": "other.comp",
                    "vi_path": "components/vi/demo/other.vi",
                    "terminals": [{"name": "x", "dir": "in", "type": "String"}],
                    "golden": None,
                    "verified": False,
                },
            ],
        }
        text = json.dumps(registry, ensure_ascii=False, indent=2) + "\n"
        reg_path = sandbox / "registry.json"
        reg_path.write_text(text, encoding="utf-8", newline="\n")

        sig = terminal_signature(list(registry["components"][0]["terminals"]), kind_key="type")
        patch = {
            "id": "demo.comp",
            "vi_path": "components/vi/demo/demo.vi",
            "terminal_signature": sig,
            "golden_rel": golden_rel,
        }
        patch_path = sandbox / "REGISTRY_PATCH.json"
        patch_path.write_text(json.dumps(patch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        rep = plan_apply(patch, registry, registry_text=text)
        check("plan → OK_UPDATE", rep["action"] == "OK_UPDATE")
        check("plan 记录行号", isinstance(rep.get("line"), int) and rep["line"] > 0)

        text2, line_no = apply_text(text, "demo.comp", golden_rel)
        check("apply 后 JSON 可解析", isinstance(json.loads(text2), dict))
        check("apply 只改 golden 行", len(text2.splitlines()) == len(text.splitlines()))
        check("目标组件 golden 生效", find_entry(json.loads(text2), "demo.comp")["golden"] == golden_rel)
        check("其它组件不变", find_entry(json.loads(text2), "other.comp") == find_entry(registry, "other.comp"))
        check("golden 行号一致", text2.splitlines()[line_no - 1].strip().startswith('"golden":'))

        rep2 = plan_apply(patch, json.loads(text2), registry_text=text2)
        check("幂等 → OK_NOOP", rep2["action"] == "OK_NOOP")

        rep3 = plan_apply({**patch, "verified": True}, registry, registry_text=text)
        check("verified=true → 拒绝", rep3["action"] == "REFUSED_VERIFIED_FORBIDDEN")

        rep4 = plan_apply({**patch, "terminal_signature": "NumInt32:in"}, registry, registry_text=text)
        check("签名漂移 → 拒绝", rep4["action"] == "REFUSED_TERMINAL_DRIFT")

        rep5 = plan_apply({**patch, "golden_rel": "gen/verify/golden/components/nope.json"}, registry, registry_text=text)
        check("golden 缺失 → 拒绝", rep5["action"] == "REFUSED_GOLDEN_NOT_READY")

        rep6 = plan_apply({**patch, "id": "ghost.comp"}, registry, registry_text=text)
        check("未知组件 → 拒绝", rep6["action"] == "REFUSED_UNKNOWN_COMPONENT")

        rep7 = plan_apply({**patch, "vi_path": "components/vi/other.vi"}, registry, registry_text=text)
        check("vi_path 漂移 → 拒绝", rep7["action"] == "REFUSED_VI_PATH_DRIFT")

        verified_registry = json.loads(text)
        verified_registry["components"][0]["golden"] = "some/old.json"
        verified_registry["components"][0]["verified"] = True
        rep8 = plan_apply(patch, verified_registry, registry_text=text)
        check("已 verified → 拒绝自动改写", rep8["action"] == "REFUSED_VERIFIED_GUARD")

        run(patch_path, reg_path, dry_run=True)
        check("dry-run 不写盘", json.loads(reg_path.read_text(encoding="utf-8"))["components"][0]["golden"] is None)
        run(patch_path, reg_path)
        check("run 写盘", find_entry(load_json(reg_path), "demo.comp")["golden"] == golden_rel)
        rep11 = run(patch_path, reg_path)
        check("run 幂等", rep11[0]["action"] == "OK_NOOP")

        check("render 有末行标记", "REGISTRY_PATCH=" in render(rep))
        check("DIR_MAP in→input", canonical_dir("in") == "input")
        check("TYPE_MAP I32→NumInt32", canonical_kind("I32") == "NumInt32")
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    passed = sum(1 for _n, ok in checks if ok)
    for name, ok in checks:
        print("[%s] %s" % ("PASS" if ok else "FAIL", name))
    print("REGISTRY_PATCH_SELFTEST=%s %d/%d" % ("PASS" if passed == len(checks) else "FAIL", passed, len(checks)))
    return EXIT_OK if passed == len(checks) else EXIT_INVALID


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="registry_patch.py",
        description="把 component_intake 的 REGISTRY_PATCH.json 安全写回 registry（只写 golden，绝不写 verified）",
    )
    sub = parser.add_subparsers(dest="cmd")

    apply_cmd = sub.add_parser("apply", help="应用一份 REGISTRY_PATCH.json")
    apply_cmd.add_argument("--patch", required=True, help="intake 产出的 REGISTRY_PATCH.json")
    apply_cmd.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="registry 路径（默认 components/registry.json）")
    apply_cmd.add_argument("--dry-run", action="store_true", help="只判定不写盘")
    apply_cmd.add_argument("--json", action="store_true", help="stdout 输出纯 JSON")

    sub.add_parser("selftest", help="跑内置自检（离线）")

    args = parser.parse_args(argv)
    if args.cmd in (None,):
        parser.print_usage()
        return EXIT_USAGE
    if args.cmd == "selftest":
        return selftest()

    report, _new_text = run(Path(args.patch), Path(args.registry), dry_run=args.dry_run)
    action = report["action"]
    if action.startswith("INVALID"):
        code = EXIT_INVALID
    elif action.startswith("REFUSED"):
        code = EXIT_REFUSED
    else:
        code = EXIT_OK
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print(
            "REGISTRY_PATCH=%s rc=%d%s" % (action, code, " dry_run=true" if args.dry_run else ""),
            file=sys.stderr,
        )
    else:
        sys.stdout.write(render(report))
        print(
            "REGISTRY_PATCH=%s rc=%d%s" % (action, code, " dry_run=true" if args.dry_run else ""),
            file=sys.stderr,
        )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
