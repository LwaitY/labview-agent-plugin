"""North Star 观测 vs 参考 的对照器（离线验收的判定核心）。

契约（写进报告 §CSV 契约，LabVIEW 侧必须按此导出）：

- 文件：UTF-8（允许 BOM），逗号分隔，行尾 LF 或 CRLF；
- 表头**恰好**是 ``reading,value``（小写、逗号、无空格）；
- 每行两列：``reading`` = 1 起始的连续整数；``value`` = 读数（十进制浮点）；
- 行数 = 参考 JSON 的 ``n``（读 N 次 → N 行），允许文件末尾单个换行。

用法：

    python -X utf8 tools/northstar/compare.py --csv out.csv --expect ref.json --tol 1e-9
    python -X utf8 tools/northstar/compare.py --csv out.csv --expect ref.json --exit-code 0

退出码：0 = 通过；1 = 有差异；2 = 用法/参考 JSON 非法；78 = 观测 CSV 缺失（blocked，未验证）。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

CONTRACT_HEADER = ["reading", "value"]
CONTRACT_DELIMITER = ","
DEFAULT_TOL = 1e-9

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 78


class CompareError(ValueError):
    """用法/参考 JSON 非法（退出码 2）。"""


class ObservationMissing(CompareError):
    """观测文件缺失（退出码 78，视作 blocked/未验证）。"""


def load_expectation(path: str | Path) -> dict[str, Any]:
    """读参考 JSON 并做最小校验（readings/mean/std 必须齐备）。"""
    target = Path(path)
    if not target.is_file():
        raise CompareError(f"参考 JSON 不存在：{target}")
    try:
        data = json.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CompareError(f"参考 JSON 无法解析：{target}（{exc}）") from None
    if not isinstance(data, dict):
        raise CompareError("参考 JSON 顶层必须是对象")
    readings = data.get("readings")
    if not isinstance(readings, list) or not readings:
        raise CompareError("参考 JSON 缺少非空 readings 列表")
    for index, item in enumerate(readings, start=1):
        if not isinstance(item, (int, float)) or isinstance(item, bool):
            raise CompareError(f"参考 JSON 第 {index} 个读数不是数字：{item!r}")
    for key in ("mean", "std"):
        if not isinstance(data.get(key), (int, float)) or isinstance(data.get(key), bool):
            raise CompareError(f"参考 JSON 缺少数值字段 {key!r}")
    if "n" in data and data["n"] != len(readings):
        raise CompareError(f"参考 JSON 自相矛盾：n={data['n']} 但 readings 长度={len(readings)}")
    return data


def read_observations(path: str | Path) -> dict[str, Any]:
    """读 VI 侧导出的 CSV；结构问题不抛异常，作为 diffs 返回（便于人看差异）。"""
    target = Path(path)
    if not target.is_file():
        raise ObservationMissing(f"观测 CSV 不存在：{target}（VI 侧尚未导出，视为 blocked）")
    try:
        text = target.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise CompareError(
            f"观测 CSV 不是 UTF-8：{target}（LabVIEW 侧不要用 GBK/系统 ANSI 写文件）"
        ) from None
    lines = text.splitlines()
    rows: list[dict[str, Any]] = []
    diffs: list[dict[str, str]] = []
    header: list[str] = []
    if not lines:
        diffs.append({"code": "header", "message": "文件为空，缺少表头 reading,value"})
    else:
        header = [field.strip() for field in next(csv.reader([lines[0]]))]
        if header != CONTRACT_HEADER:
            diffs.append(
                {
                    "code": "header",
                    "message": (
                        "表头不符合契约：期望 "
                        f"{CONTRACT_DELIMITER.join(CONTRACT_HEADER)}，实际 "
                        f"{CONTRACT_DELIMITER.join(header)}"
                        f"（第 1 行原文：{lines[0]!r}）"
                    ),
                }
            )
        for lineno, raw in enumerate(lines[1:], start=2):
            fields = [field.strip() for field in next(csv.reader([raw]))]
            if not fields or fields == [""]:
                diffs.append({"code": "blank_row", "message": f"第 {lineno} 行是空行"})
                continue
            if len(fields) != len(CONTRACT_HEADER):
                diffs.append(
                    {
                        "code": "columns",
                        "message": f"第 {lineno} 行有 {len(fields)} 列（应为 2 列）：{raw!r}",
                    }
                )
                continue
            reading_text, value_text = fields
            try:
                reading = int(reading_text)
            except ValueError:
                diffs.append(
                    {
                        "code": "reading_index",
                        "message": f"第 {lineno} 行 reading 不是整数：{reading_text!r}",
                    }
                )
                reading = None
            try:
                value = float(value_text)
            except ValueError:
                diffs.append(
                    {
                        "code": "value",
                        "message": f"第 {lineno} 行 value 不是数字：{value_text!r}",
                    }
                )
                value = None
            rows.append({"line": lineno, "reading": reading, "value": value, "raw": raw})
    return {"path": str(target), "header": header, "rows": rows, "diffs": diffs}


def _diff_abs(actual: float, expected: float) -> float:
    return abs(float(actual) - float(expected))


def compare_observations(
    observations: dict[str, Any],
    expectation: dict[str, Any],
    *,
    tol: float = DEFAULT_TOL,
    exit_code: int | None = None,
    stderr_text: str | None = None,
) -> dict[str, Any]:
    """对照观测与参考，返回结构化结果（ok/diffs/checks/summary）。"""
    diffs: list[dict[str, str]] = list(observations.get("diffs", []))
    checks: list[str] = []
    expected_readings = [float(value) for value in expectation["readings"]]
    rows = observations.get("rows", [])
    expected_count = len(expected_readings)

    if observations.get("header") == CONTRACT_HEADER:
        checks.append("表头 reading,value 符合契约")

    if len(rows) != expected_count:
        detail = f"行数不一致：期望 {expected_count} 行，实际 {len(rows)} 行"
        if len(rows) < expected_count:
            missing = expected_count - len(rows)
            detail += f"（缺少末尾 {missing} 行，首个缺失 reading={len(rows) + 1} 期望值 {expected_readings[len(rows)]!r}）"
        else:
            extra = rows[expected_count:]
            detail += f"（多出 {len(rows) - expected_count} 行，首个多出第 {extra[0]['line']} 行：{extra[0]['raw']!r}）"
        diffs.append({"code": "row_count", "message": detail})
    else:
        checks.append(f"行数一致（{expected_count} 行）")

    for index, row in enumerate(rows[:expected_count]):
        expected_value = expected_readings[index]
        if row.get("reading") != index + 1:
            diffs.append(
                {
                    "code": "reading_index",
                    "message": (
                        f"第 {row['line']} 行 reading 期望 {index + 1}，实际 {row.get('reading')!r}"
                    ),
                }
            )
        actual_value = row.get("value")
        if actual_value is None:
            continue
        delta = _diff_abs(actual_value, expected_value)
        if delta > tol:
            diffs.append(
                {
                    "code": "value",
                    "message": (
                        f"第 {row['line']} 行读数不一致：期望 {expected_value!r}，"
                        f"实际 {actual_value!r}（Δ {delta:.3e} > tol {tol:.1e}）"
                    ),
                }
            )

    values = [float(row["value"]) for row in rows if row.get("value") is not None]
    if values and len(values) == len(expected_readings):
        observed_stats = _stats(values)
        checks.append("由观测重算的统计量与观测值自洽")
        for key in ("mean", "std"):
            if key not in expectation:
                continue
            delta = _diff_abs(observed_stats[key], float(expectation[key]))
            if delta > tol:
                diffs.append(
                    {
                        "code": key,
                        "message": (
                            f"{key} 不一致：期望 {float(expectation[key])!r}，"
                            f"由 CSV 重算 {observed_stats[key]!r}（Δ {delta:.3e} > tol {tol:.1e}）"
                        ),
                    }
                )
            else:
                checks.append(f"{key} 在 tol 内（Δ {delta:.3e}）")
    elif values:
        diffs.append(
            {
                "code": "stats",
                "message": f"无法重算统计量：有效读数 {len(values)} 个，期望 {expected_count} 个",
            }
        )

    expected_exit = int(expectation.get("exit_code", 0))
    if exit_code is not None and exit_code != expected_exit:
        diffs.append(
            {
                "code": "exit_code",
                "message": f"VI 退出码不一致：期望 {expected_exit}，实际 {exit_code}",
            }
        )
    elif exit_code is not None:
        checks.append(f"VI 退出码一致（{exit_code}）")

    if stderr_text:
        first = [line for line in stderr_text.splitlines() if line.strip()][:3]
        if first:
            checks.append("VI stderr 摘要：" + " | ".join(first))

    return {
        "ok": not diffs,
        "diffs": diffs,
        "checks": checks,
        "expected": {
            "n": expected_count,
            "mean": expectation.get("mean"),
            "std": expectation.get("std"),
        },
        "observed": {
            "rows": len(rows),
            "mean": values and _stats(values)["mean"],
            "std": values and _stats(values)["std"],
        },
    }


def _stats(values: list[float]) -> dict[str, float]:
    count = len(values)
    mean = sum(values) / count
    if count > 1:
        std = (sum((value - mean) ** 2 for value in values) / (count - 1)) ** 0.5
    else:
        std = 0.0
    return {"mean": mean, "std": std}


def render_report(result: dict[str, Any], *, quiet: bool = False) -> list[str]:
    """把对照结果渲染成人能读的行。"""
    lines: list[str] = []
    if not quiet:
        for check in result["checks"]:
            lines.append(f"[OK] {check}")
    for diff in result["diffs"]:
        lines.append(f"[MISMATCH] {diff['message']}")
    expected = result["expected"]
    observed = result["observed"]
    lines.append(
        "SUMMARY "
        f"ok={result['ok']} diffs={len(result['diffs'])} "
        f"n={observed['rows']}/{expected['n']} "
        f"mean={observed['mean']!r}/{expected['mean']!r} "
        f"std={observed['std']!r}/{expected['std']!r}"
    )
    lines.append("NORTHSTAR_COMPARE=" + ("PASS" if result["ok"] else "FAIL"))
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="compare.py",
        description="North Star 对照器：VI 侧导出的 CSV vs 参考 JSON（样本标准差口径）",
    )
    parser.add_argument("--csv", required=True, help="VI 侧观测 CSV 路径")
    parser.add_argument("--expect", required=True, help="参考 JSON 路径（ref.py 生成）")
    parser.add_argument("--tol", type=float, default=DEFAULT_TOL, help=f"绝对容差（默认 {DEFAULT_TOL}）")
    parser.add_argument("--exit-code", type=int, default=None, help="VI 侧返回的错误码（可选）")
    parser.add_argument("--stderr", default=None, help="VI 侧 stderr 文件（可选，仅作上下文展示）")
    parser.add_argument("--quiet", action="store_true", help="只打印差异与摘要")
    args = parser.parse_args(argv)

    try:
        expectation = load_expectation(args.expect)
        observations = read_observations(args.csv)
    except ObservationMissing as exc:
        print(f"[BLOCKED] {exc}")
        print("NORTHSTAR_COMPARE=BLOCKED")
        return EXIT_BLOCKED
    except CompareError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return EXIT_USAGE

    stderr_text = None
    if args.stderr:
        stderr_path = Path(args.stderr)
        if stderr_path.is_file():
            stderr_text = stderr_path.read_text(encoding="utf-8-sig", errors="replace")
        else:
            print(f"[WARN] stderr 文件不存在：{stderr_path}", file=sys.stderr)

    result = compare_observations(
        observations,
        expectation,
        tol=args.tol,
        exit_code=args.exit_code,
        stderr_text=stderr_text,
    )
    for line in render_report(result, quiet=args.quiet):
        print(line)
    return EXIT_OK if result["ok"] else EXIT_MISMATCH


if __name__ == "__main__":
    raise SystemExit(main())
