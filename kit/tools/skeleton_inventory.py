#!/usr/bin/env python3
"""骨架库存：扫描仓库里的 VI 与读溪提取目录，汇总连接器端子数 / 形状 / 签名。

用途（task-36 Q1/Q4）：回答"离线现在到底能造哪几种端子数的可调用 VI"——
只有连接器真正分配了端子（conPane.cons 里有 ConnectionDCO）的 VI 才能当骨架。

数据来源两条：
  * `.vi` 文件：`tools/vi_ir.py` 的 `analyze()`（内部 readRSRC 回提取，纯 Python，无 COM）。
  * 已提取目录（含 `*.xml` + `*_FPHb.xml`）：`MainXml` + `FpHbXml` + `build_ir()`。

用法：
  python -X utf8 tools/skeleton_inventory.py                 # 人读表
  python -X utf8 tools/skeleton_inventory.py --json --out gen/tmp/spike/inventory.json
  python -X utf8 tools/skeleton_inventory.py --min-terms 2   # 只看 ≥2 端子
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import vi_ir  # noqa: E402

DEFAULT_SCAN_DIRS = ("gen/templates", "gen/out", "components/vi", "gen/extract")
EXTRACT_SUFFIXES = ("_FPHb.xml", "_BDHb.xml")


def signature(terminals: list[dict]) -> str:
    """`N:Type/dir|Type/dir...`，端子按连接器槽位顺序。"""
    parts = [f"{t['type']}/{t['direction']}" for t in terminals]
    return f"{len(parts)}:" + "|".join(parts)


def _connector_row(ir: dict, kind: str) -> dict:
    conn = ir.get("connector") or {}
    terminals = [
        {
            "index": t.get("index"),
            "name": t.get("name"),
            "type": t.get("type"),
            "direction": t.get("direction"),
            "flat_type_id": t.get("flat_type_id"),
        }
        for t in conn.get("terminals") or []
    ]
    return {
        "path": str(ir.get("vi")),
        "kind": kind,
        "lv_version": ir.get("lv_version"),
        "terminal_count": conn.get("terminal_count", 0),
        "pattern": conn.get("pattern"),
        "con_id": conn.get("con_id"),
        "cons_total": conn.get("cons_total"),
        "signature": signature(terminals),
        "terminals": terminals,
        "degradations": [d.get("reason", d.get("code")) for d in ir.get("degradations") or []],
    }


def row_from_vi(path: Path) -> dict:
    """一个 .vi → 库存行（内部回提取到临时目录，失败抛 vi_ir.ViIrError）。"""
    return _connector_row(vi_ir.analyze(path), "vi")


def find_main_xml(folder: Path) -> Path | None:
    """提取目录里主 XML 的候选：优先 skl.xml，其次 main.xml，最后任意非分段 XML。"""
    for name in ("skl.xml", "main.xml"):
        if (folder / name).exists():
            return folder / name
    for p in sorted(folder.glob("*.xml")):
        if not p.name.endswith(EXTRACT_SUFFIXES):
            return p
    return None


def row_from_extract(folder: Path) -> dict | None:
    """一个提取目录 → 库存行；没有主 XML 或 FPHb 时返回 None。"""
    main_xml = find_main_xml(folder)
    if main_xml is None:
        return None
    fphb_candidates = sorted(folder.glob("*_FPHb.xml"))
    if not fphb_candidates:
        return None
    try:
        main = vi_ir.MainXml(main_xml.read_text(encoding="utf-8"))
        fphb_text = fphb_candidates[0].read_text(encoding="utf-8")
        ir = vi_ir.build_ir(main_xml, main, fphb_text, [])
    except Exception:  # noqa: BLE001 - 提取目录可能来自旧版本，解析失败只跳过
        return None
    row = _connector_row(ir, "extract")
    row["path"] = str(folder)
    return row


def collect(scan_dirs: list[Path], min_terms: int = 0, include_extract: bool = True) -> list[dict]:
    rows: list[dict] = []
    for base in scan_dirs:
        if not base.exists():
            continue
        for vi_path in sorted(base.rglob("*.vi")):
            try:
                row = row_from_vi(vi_path)
            except Exception as exc:  # noqa: BLE001 - 单个坏 VI 不应中断全量扫描
                row = {"path": str(vi_path), "kind": "vi", "error": type(exc).__name__,
                       "terminal_count": 0, "signature": "0:"}
            rows.append(row)
    if include_extract:
        for folder in sorted((ROOT / "gen" / "extract").iterdir() if (ROOT / "gen" / "extract").exists() else []):
            if not folder.is_dir():
                continue
            row = row_from_extract(folder)
            if row is not None:
                rows.append(row)
    rows = [r for r in rows if int(r.get("terminal_count") or 0) >= min_terms]
    rows.sort(key=lambda r: (-int(r.get("terminal_count") or 0), r["path"]))
    return rows


def render_text(rows: list[dict]) -> list[str]:
    out = ["SKELETON_INVENTORY rows=%d" % len(rows)]
    header = f"{'terms':>5} {'pattern':>8} {'conId':>6} {'kind':<7} path"
    out.append(header)
    out.append("-" * len(header))
    for row in rows:
        if row.get("error"):
            out.append(f"{'ERR':>5} {'-':>8} {'-':>6} {row['kind']:<7} {row['path']} ({row['error']})")
            continue
        out.append(
            f"{row['terminal_count']:>5} {str(row.get('pattern') or '-'):>8} "
            f"{str(row.get('con_id') or '-'):>6} {row['kind']:<7} {row['path']}"
        )
        if row.get("terminals"):
            for t in row["terminals"]:
                out.append(
                    f"      slot {t['index']:<3} {str(t['direction']):<6} "
                    f"{str(t['type']):<14} {t['name']}"
                )
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="扫描仓库内 VI/提取目录的连接器端子数（离线，无 COM）")
    parser.add_argument("--scan-dir", action="append", default=None,
                        help=f"扫描目录，可重复（默认: {', '.join(DEFAULT_SCAN_DIRS)}）")
    parser.add_argument("--min-terms", type=int, default=0, help="只输出端子数 ≥N 的条目")
    parser.add_argument("--no-extract", action="store_true", help="不扫描 gen/extract 提取目录")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--out", type=Path, default=None, help="把结果写到文件（UTF-8 无 BOM，LF）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    scan_dirs = [Path(d) for d in (args.scan_dir or DEFAULT_SCAN_DIRS)]
    scan_dirs = [d if d.is_absolute() else ROOT / d for d in scan_dirs]
    rows = collect(scan_dirs, min_terms=args.min_terms, include_extract=not args.no_extract)
    if args.json:
        text = json.dumps({"schema": "skeleton-inventory/1", "count": len(rows), "rows": rows},
                          ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    else:
        text = "\n".join(render_text(rows)) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
        sys.stdout.write(f"SKELETON_INVENTORY_OUT={args.out} rows={len(rows)}\n")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
