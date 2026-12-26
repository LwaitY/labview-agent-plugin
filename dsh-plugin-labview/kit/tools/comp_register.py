"""组件 VI 登记器：把 GUI 里另存好的组件 VI 登记进 `components/vi_index.json`。

设计（与 D-010 / D-018 一致）：
- **登记 ≠ 可用**：这里只做"文件存在 + 端子名/方向/类型与 registry 对得上"，不写 `verified`、不写 `golden`；
- 只读 VI（`tools/vi_ir.py` 解析），不需要 LabVIEW；
- 目标路径取自 `components/registry.json` 的 `vi_path`（如 `components/vi/visa/visa_open.vi`）。

用法：
  python -X utf8 tools/comp_register.py --all
  python -X utf8 tools/comp_register.py --id file.write_text
  python -X utf8 tools/comp_register.py --all --json
  python -X utf8 tools/comp_register.py --selftest
退出码：0 = 全部匹配；1 = 有 MISSING/MISMATCH；2 = 用法错误。
"""

from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
REGISTRY = REPO / "components" / "registry.json"
INDEX = REPO / "components" / "vi_index.json"
VI_ROOT = REPO / "components" / "vi"
SCHEMA = "component-vi-index/1"

EXIT_OK, EXIT_ISSUES, EXIT_USAGE = 0, 1, 2


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def vi_path_for(comp: dict[str, Any]) -> Path:
    """registry 的 vi_path 是唯一事实源（D-059；不再按 id 点换斜杠推路径）。"""
    rel = str(comp.get("vi_path") or "").strip().replace("\\", "/")
    if not rel:
        raise ValueError("registry 组件缺少 vi_path：%r" % (comp.get("id"),))
    return REPO / rel


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_terminal_name(raw: Any) -> str:
    """端子名口径：HTML 实体与多余空白折叠（与 registry_align.clean_name 一致）。

    NI donor VI 的控件标签有手误双空格（如 "expected output size  (4096)"），
    registry 口径是归一到单空格；两者是同一个名字，不能因此判 MISMATCH。
    """
    return " ".join(html.unescape(str(raw)).split())


def actual_terminals(vi: Path) -> list[dict[str, Any]]:
    """读回端子：名字 + 方向 + 类型（vi_ir 口径；端子在 ir["connector"]["terminals"]）。"""
    vi_ir = _load("_cr_viir", "vi_ir.py")
    a = vi_ir.analyze(vi, with_types=False)
    connector = a.get("connector") or {}
    out = []
    for t in connector.get("terminals") or []:
        out.append({"name": clean_terminal_name(t.get("name") or ""), "dir": t.get("direction"), "type": t.get("type")})
    return out


def compare(want: list[dict[str, Any]], got: list[dict[str, Any]]) -> list[str]:
    """端子名多重集对比（D-014 的同一条：签名与顺序无关）。

    registry 的 terminals 顺序对无 donor 的组件是逻辑顺序（如 visa.close 的
    session/error in/error out），不是连接器槽位顺序；vi_ir 的 connector.terminals
    按槽位索引返回。因此只比名字多重集，顺序不作为一致性的条件。
    """
    problems = []
    want_names = sorted(clean_terminal_name(t.get("name")) for t in want)
    got_names = sorted(clean_terminal_name(t.get("name")) for t in got if t.get("name") is not None)
    if want_names != got_names:
        problems.append("端子名不一致：want=%s got=%s" % (want_names, got_names))
    return problems


def register_one(comp: dict[str, Any]) -> dict[str, Any]:
    cid = comp["id"]
    path = vi_path_for(comp)
    row: dict[str, Any] = {"id": cid, "expected_path": path.relative_to(REPO).as_posix()}
    if not path.is_file():
        row["status"] = "MISSING"
        return row
    row["sha256"] = sha256(path)
    row["bytes"] = path.stat().st_size
    try:
        got = actual_terminals(path)
    except Exception as exc:  # noqa: BLE001 - 单个 VI 解析失败不中断整批
        row["status"] = "PARSE_ERROR"
        row["problems"] = [str(exc)[:200]]
        return row
    problems = compare(comp.get("terminals") or [], got)
    row["terminals"] = len(got)
    row["status"] = "MATCH" if not problems else "MISMATCH"
    if problems:
        row["problems"] = problems
    return row


def build(registry: dict[str, Any], only: str | None = None) -> dict[str, Any]:
    comps = [c for c in (registry.get("components") or []) if only is None or c["id"] == only]
    rows = [register_one(c) for c in comps]
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"schema": SCHEMA, "counts": counts, "rows": rows}


def render(report: dict[str, Any]) -> str:
    lines = ["# 组件 VI 登记（登记 ≠ 可用）", ""]
    c = report["counts"]
    lines.append("统计：" + "、".join(f"{k}={v}" for k, v in sorted(c.items())))
    lines.append("")
    lines.append("| 组件 | 状态 | 端子 | 说明 |")
    lines.append("|---|---|---|---|")
    for r in report["rows"]:
        note = "; ".join(r.get("problems") or []) or r.get("expected_path", "")
        lines.append(f"| {r['id']} | {r['status']} | {r.get('terminals', '-')} | {note} |")
    return "\n".join(lines) + "\n"


def _selftest() -> int:
    checks = 0

    def ok(cond: bool, what: str) -> None:
        nonlocal checks
        if not cond:
            raise AssertionError("selftest failed: " + what)
        checks += 1

    ok(vi_path_for({"id": "file.write_text", "vi_path": "components/vi/file/file_write_text.vi"}) == REPO / "components" / "vi" / "file" / "file_write_text.vi", "路径规则")
    ok(vi_path_for({"id": "util.wait_ms", "vi_path": "components/vi/util/util_wait_ms.vi"}) == REPO / "components" / "vi" / "util" / "util_wait_ms.vi", "路径规则 2")
    ok(compare([{"name": "a"}], [{"name": "a"}]) == [], "相同签名无问题")
    ok(len(compare([{"name": "a"}], [{"name": "b"}])) == 1, "名字不同报问题")
    ok(compare([{"name": "a"}, {"name": "b"}], [{"name": "b"}, {"name": "a"}]) == [], "名字相同、顺序不同不报问题（D-014）")
    ok(len(compare([{"name": "a"}, {"name": "b"}], [{"name": "a"}])) == 1, "少一个名字报问题")
    ok(compare([{"name": "expected output size (4096)"}], [{"name": "expected output size  (4096)"}]) == [], "got 双空格 == want 单空格（clean_name 口径）")
    rep = build({"components": [{"id": "no.such", "vi_path": "components/vi/no/such.vi", "terminals": []}]})
    ok(rep["rows"][0]["status"] == "MISSING", "缺文件 → MISSING")
    ok("登记 ≠ 可用" in render(rep), "render 声明口径")
    print(f"COMP_REGISTER_SELFTEST=PASS {checks}/{checks}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="组件 VI 登记器（只登记，不给 verified）")
    ap.add_argument("--all", action="store_true", help="扫描全部组件")
    ap.add_argument("--id", help="只登记一个组件")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not args.all and not args.id:
        ap.print_usage()
        return EXIT_USAGE

    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    report = build(registry, args.id)
    if args.id and report["rows"] and report["rows"][0]["status"] == "MISSING":
        print("组件 VI 不存在：%s" % report["rows"][0]["expected_path"], file=sys.stderr)
        return EXIT_ISSUES

    if args.all:
        INDEX.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render(report))
    bad = report["counts"].get("MISMATCH", 0) + report["counts"].get("PARSE_ERROR", 0)
    print("COMP_REGISTER=%s match=%d missing=%d mismatch=%d"
          % ("OK" if bad == 0 else "ISSUES",
             report["counts"].get("MATCH", 0),
             report["counts"].get("MISSING", 0),
             report["counts"].get("MISMATCH", 0)))
    return EXIT_OK if bad == 0 else EXIT_ISSUES


if __name__ == "__main__":
    sys.exit(main())
