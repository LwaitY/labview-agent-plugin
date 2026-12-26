"""North Star A4 证据记录器：把"硬件轴跑通了"记成一台机器可判的证据文件。

为什么需要它：A4（读 N 次 → 均值/标准差 → 落 CSV）以前只能人在 `docs\\ACCEPTANCE_STATUS_zh.md`
里手写 ✅。D-023 把 A4 改成读证据的判据：证据里必须有**仪器已知值**（假仪器的脚本值、或真机
SCPI 读数）与**VI 落盘的 CSV**；判据逐点比对两者，并按已知值独立重算均值/标准差。

证据文件（默认 `gen\\verify\\northstar\\a4.json`，schema `northstar-a4/1`）::

    {
      "schema": "northstar-a4/1",
      "req": "读 10 次电压求平均并保存成 CSV",
      "vi_path": "gen/out/northstar_hw.vi",
      "csv_path": "gen/verify/northstar/readings.csv",
      "instrument": {"kind": "sim_server_ramp", "values": [1.0, 1.5, ...]},
      "summary": {"mean": 3.25, "std": 1.514},
      "tolerance": 1e-6,
      "recorded_at": "2026-10-25T10:00:00+08:00",
      "notes": "…"
    }

`instrument.values` 是**独立事实**（仪器当时返回的值），所以 CSV 与它逐点一致才算"VI 真读回来了"。
`summary` 可选：给了就必须等于用 `instrument.values` 独立算出的均值/标准差（ddof=1）。

用法：
  python -X utf8 tools\\northstar_a4.py --vi gen\\out\\x.vi --csv gen\\verify\\northstar\\readings.csv \\
      --instrument-values "1.0,1.5,2.0" --record
  python -X utf8 tools\\northstar_a4.py --check          # 校验默认证据路径能否让 A4 判 PASS
退出码：0 = 记录/校验成功；2 = 用法错；3 = 证据缺失或不合契约；4 = 判据未 PASS。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DEFAULT_EVIDENCE = REPO / "gen" / "verify" / "northstar" / "a4.json"

SCHEMA = "northstar-a4/1"
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BAD = 3
EXIT_NOT_PASS = 4


class UsageError(Exception):
    """命令行/输入不合契约（rc=2）。"""


def _load_acceptance() -> ModuleType:
    path = TOOLS / "acceptance.py"
    spec = importlib.util.spec_from_file_location("northstar_a4__acceptance", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rel(path: Path | str) -> str:
    try:
        return str(Path(path).resolve().relative_to(REPO)).replace("\\", "/")
    except (ValueError, OSError):
        return str(path)


def parse_values(raw: str) -> list[float]:
    """把 `"1.0,1.5, 2"` 解析成 `[1.0, 1.5, 2.0]`；空串/坏数字抛 UsageError。"""
    items = [part.strip() for part in (raw or "").split(",") if part.strip()]
    if not items:
        raise UsageError("--instrument-values 不能为空（用逗号分隔仪器已知读数）")
    try:
        return [float(item) for item in items]
    except ValueError as exc:
        raise UsageError(f"--instrument-values 含非数字：{raw!r}") from exc


def build_evidence(
    *,
    vi_path: Path,
    csv_path: Path,
    values: list[float],
    tolerance: float,
    req: str,
    mean: float | None = None,
    std: float | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """按契约组装证据（**不含**任何由 CSV 反推出来的"期望值"）。"""
    acc = _load_acceptance()
    if not vi_path.is_file():
        raise UsageError(f"--vi 不存在：{vi_path}")
    if not csv_path.is_file():
        raise UsageError(f"--csv 不存在：{csv_path}")
    try:
        pairs = acc._read_csv_pairs(csv_path)
    except (ValueError, OSError) as exc:
        raise UsageError(f"CSV 不合契约：{exc}") from exc
    if len(pairs) != len(values):
        raise UsageError(f"CSV 有 {len(pairs)} 行读数，但 --instrument-values 给了 {len(values)} 个")
    doc: dict[str, Any] = {
        "schema": SCHEMA,
        "req": req,
        "vi_path": _rel(vi_path),
        "csv_path": _rel(csv_path),
        "instrument": {"kind": "operator-recorded", "values": values, "count": len(values)},
        "tolerance": tolerance,
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if mean is not None or std is not None:
        if mean is None or std is None:
            raise UsageError("--summary-mean 与 --summary-std 必须同时给或同时不给")
        doc["summary"] = {"mean": mean, "std": std}
    if notes:
        doc["notes"] = notes
    return doc


def check_evidence(path: Path) -> dict[str, Any]:
    """用 `acceptance.py` 的 A4 runner 判一次（判定规则只有一份）。"""
    acc = _load_acceptance()
    ctx = {"out_dir": str(REPO / "gen" / "verify"), "g2_dir": None, "a4_path": str(path)}

    def one(crit_id: str) -> dict[str, Any]:
        rows = acc.evaluate(acc._select(acc._criteria(), crit_id), ctx, run=True)
        return rows[0]

    row = one("A4")
    return {
        "status": row["status"],
        "evidence": row.get("evidence") or "",
        "next": row.get("next") or "",
        "pass_status": acc.PASS,
    }


def render_check(result: dict[str, Any]) -> str:
    return (
        f"A4 判据：{result['status']}\n"
        f"证据：{result['evidence']}\n"
        f"下一步：{result['next']}\n"
        f"NORTHSTAR_A4={result['status']}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="northstar_a4",
        description="记录/校验 North Star A4（硬件轴）证据：仪器已知值 + VI 落盘 CSV",
    )
    parser.add_argument("--vi", default="", help="跑硬件轴用的 VI 路径（记进证据）")
    parser.add_argument("--csv", default="", help="VI 落盘的读数 CSV（表头必须是 reading,value）")
    parser.add_argument(
        "--instrument-values",
        default="",
        help='仪器已知读数，逗号分隔（如 "1.0,1.5,2.0"）；不得从 CSV 反推',
    )
    parser.add_argument("--summary-mean", type=float, default=None, help="VI 报出的均值（可选；给了就会核对）")
    parser.add_argument("--summary-std", type=float, default=None, help="VI 报出的标准差（可选；给了就会核对）")
    parser.add_argument("--tolerance", type=float, default=1e-6, help="逐点比对容差（默认 1e-6）")
    parser.add_argument("--req", default="读 10 次电压求平均并保存成 CSV", help="证据对应的需求原文")
    parser.add_argument("--notes", default="", help="备注（写进证据）")
    parser.add_argument("--out", default=str(DEFAULT_EVIDENCE), help="证据路径（默认 gen\\verify\\northstar\\a4.json）")
    parser.add_argument("--record", action="store_true", help="写证据文件（不写就只做校验）")
    parser.add_argument("--check", action="store_true", help="校验 --out 指向的证据能否让 A4 判 PASS")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out = Path(args.out)
    if args.check:
        result = check_evidence(out)
        print(render_check(result))
        return EXIT_OK if result["status"] == result["pass_status"] else EXIT_NOT_PASS
    try:
        if not (args.vi and args.csv and args.instrument_values):
            raise UsageError("记录证据需要 --vi、--csv、--instrument-values 三个参数")
        values = parse_values(args.instrument_values)
        doc = build_evidence(
            vi_path=Path(args.vi),
            csv_path=Path(args.csv),
            values=values,
            tolerance=args.tolerance,
            req=args.req,
            mean=args.summary_mean,
            std=args.summary_std,
            notes=args.notes,
        )
    except UsageError as exc:
        print(f"ERROR：{exc}", file=sys.stderr)
        return EXIT_USAGE
    if not args.record:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        print(f"DRY_RUN=ok path={_rel(out)}（加 --record 才写盘）")
        return EXIT_OK
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"记录 A4 证据：{_rel(out)}（n={len(values)} 个已知读数）")
    result = check_evidence(out)
    print(render_check(result))
    return EXIT_OK if result["status"] == result["pass_status"] else EXIT_NOT_PASS


if __name__ == "__main__":
    sys.exit(main())
