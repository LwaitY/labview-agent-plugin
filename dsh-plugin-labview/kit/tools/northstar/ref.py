"""North Star 离线参考实现：从假仪器取读数、独立算统计量、输出参考 JSON。

North Star 演示（docs/MASTER_PLAN_v2_zh.md §0）：
    连 SCPI 仪器读 N 次电压 → 算 mean/std → 写 CSV → 返回错误码。

本模块是**期望值一侧**的参考实现：

- 读数序列**复用的就是** ``tools/instr/sim_server.py``（同一份应答脚本/算法），
  不复制、不重写，保证"参考实现"和"离线替身"天然一致；
- 统计量**自己算**（不 import ``tools/instr/scpi.summary``），公式写死为
  **样本标准差（n-1，即 statistics.stdev / LabVIEW "Sample Standard Deviation"）**；
- 输出 JSON 供 ``compare.py`` 与 LabVIEW 侧观测对照。

用法：

    python -X utf8 tools/northstar/ref.py --n 10 --seed 42
    python -X utf8 tools/northstar/ref.py --n 10 --out ref.json
    python -X utf8 tools/northstar/ref.py --readings 1.0,1.5,2.0   # 真机录制回放

口径（写死，勿改；LabVIEW 侧必须一致）：

- ``std_ddof = 1``：``std = sqrt(sum((x - mean)^2) / (n - 1))``，n=1 时 std = 0.0；
- ``mean = sum(x) / n``；
- 读数按仪器应答原始十进制字符串解析成 DBL，不做四舍五入。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:  # 脚本直跑 / pytest 两种方式都能 import
    sys.path.insert(0, str(_REPO_ROOT))

from tools.instr.sim_server import LineClient, SimConfig, SimServer  # noqa: E402

SCHEMA = "northstar-ref/1"
QUERY = ":MEAS:VOLT:DC?"
STD_DDOF = 1  # 样本标准差（n-1）——与 LabVIEW 侧约定，见报告 §统计口径
SCENARIOS = ("random", "increment", "sequence")
DEFAULT_N = 10
DEFAULT_SEED = 42
DEFAULT_LOW = 1.0
DEFAULT_HIGH = 5.0


class RefError(ValueError):
    """参考实现参数错误（退出码 2）。"""


def parse_readings(text: str) -> list[float]:
    """把 ``"1.0,1.5,2.0"`` 这类逗号/分号分隔文本解析成 float 列表。"""
    values: list[float] = []
    for index, field in enumerate(text.replace(";", ",").split(","), start=1):
        field = field.strip()
        if not field:
            raise RefError(f"第 {index} 个读数为空")
        try:
            value = float(field)
        except ValueError:
            raise RefError(f"第 {index} 个读数不是数字：{field!r}") from None
        if not math.isfinite(value):
            raise RefError(f"第 {index} 个读数不是有限值：{field!r}")
        values.append(value)
    if not values:
        raise RefError("读数序列为空")
    return values


def stats(readings: list[float]) -> dict[str, Any]:
    """独立实现的统计量（样本标准差 n-1）。"""
    values = [float(value) for value in readings]
    count = len(values)
    if count == 0:
        raise RefError("读数序列为空，无法计算统计量")
    mean = math.fsum(values) / count
    if count > 1:
        variance = math.fsum((value - mean) ** 2 for value in values) / (count - STD_DDOF)
        std = math.sqrt(variance)
    else:
        std = 0.0
    return {
        "n": count,
        "mean": mean,
        "std": std,
        "min": min(values),
        "max": max(values),
        "std_ddof": STD_DDOF,
    }


def scenario_config(
    scenario: str = "random",
    seed: int = DEFAULT_SEED,
    low: float = DEFAULT_LOW,
    high: float = DEFAULT_HIGH,
    n: int = DEFAULT_N,
) -> SimConfig:
    """构造与 North Star 场景对应的假仪器配置（复用 sim_server 的应答模式）。"""
    if scenario not in SCENARIOS:
        raise RefError(f"未知场景 {scenario!r}，可选 {SCENARIOS}")
    if scenario == "random":
        if not low < high:
            raise RefError(f"random 场景要求 low < high，实际 low={low} high={high}")
        spec: dict[str, Any] = {"mode": "random", "low": low, "high": high}
    elif scenario == "increment":
        spec = {"mode": "increment", "start": low, "step": (high - low) / max(n - 1, 1)}
    else:
        spec = {"mode": "sequence", "values": [low + (high - low) * i / max(n - 1, 1) for i in range(n)]}
    return SimConfig(
        identity="SIM,NORTHSTAR,1.0",
        seed=seed,
        responses={QUERY: spec},
    )


def read_readings(server: SimServer, n: int, query: str = QUERY) -> list[str]:
    """从已启动的假仪器读 n 次（返回原始应答字符串，保留仪器端格式）。"""
    if n <= 0:
        raise RefError(f"--n 必须 > 0，实际 {n}")
    with LineClient(server.host, server.port, timeout=5.0) as client:
        return [client.query(query) for _ in range(n)]


def build_reference(
    readings: list[str] | list[float],
    *,
    seed: int | None = DEFAULT_SEED,
    scenario: str | None = "random",
    query: str = QUERY,
    identity: str | None = "SIM,NORTHSTAR,1.0",
) -> dict[str, Any]:
    """把读数（字符串或 float）整理成参考 JSON（含独立计算的统计量）。"""
    raw = [str(item) for item in readings]
    values: list[float] = []
    for index, text in enumerate(raw, start=1):
        try:
            value = float(text)
        except ValueError:
            raise RefError(f"第 {index} 个读数不是数字：{text!r}") from None
        if not math.isfinite(value):
            raise RefError(f"第 {index} 个读数不是有限值：{text!r}")
        values.append(value)
    reference: dict[str, Any] = {
        "schema": SCHEMA,
        "query": query,
        "identity": identity,
        "readings": values,
        "readings_raw": raw,
    }
    if scenario is not None:
        reference["scenario"] = scenario
    if seed is not None:
        reference["seed"] = seed
    reference.update(stats(values))
    return reference


def collect(
    n: int = DEFAULT_N,
    seed: int = DEFAULT_SEED,
    scenario: str = "random",
    low: float = DEFAULT_LOW,
    high: float = DEFAULT_HIGH,
) -> dict[str, Any]:
    """起一个临时假仪器（端口 0 自动分配）→ 读 n 次 → 关掉 → 算参考值。"""
    config = scenario_config(scenario=scenario, seed=seed, low=low, high=high, n=n)
    with SimServer(port=0, config=config) as server:
        raw = read_readings(server, n)
        snapshot = server.snapshot()
    reference = build_reference(raw, seed=seed, scenario=scenario)
    reference["server"] = {"host": snapshot["host"], "port": snapshot["port"]}
    return reference


def dumps(reference: dict[str, Any]) -> str:
    """稳定、无 BOM 的 JSON 文本（浮点用 repr 全精度）。"""
    return json.dumps(reference, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def write_reference(reference: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dumps(reference), encoding="utf-8", newline="\n")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ref.py",
        description="North Star 参考实现：生成读数序列与 mean/std（样本标准差 n-1）",
    )
    parser.add_argument("--n", type=int, default=DEFAULT_N, help=f"读数个数（默认 {DEFAULT_N}）")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"random 场景种子（默认 {DEFAULT_SEED}）")
    parser.add_argument("--scenario", choices=SCENARIOS, default="random", help="读数场景（默认 random）")
    parser.add_argument("--low", type=float, default=DEFAULT_LOW, help="取值下界（默认 1.0）")
    parser.add_argument("--high", type=float, default=DEFAULT_HIGH, help="取值上界（默认 5.0）")
    parser.add_argument("--readings", default="", help="改用给定读数（逗号分隔，跳过假仪器；真机录制回放用）")
    parser.add_argument("--out", default=None, help="把参考 JSON 写到文件（默认打印到 stdout）")
    args = parser.parse_args(argv)

    try:
        if args.readings.strip():
            reference = build_reference(parse_readings(args.readings), seed=None, scenario=None)
        else:
            reference = collect(
                n=args.n,
                seed=args.seed,
                scenario=args.scenario,
                low=args.low,
                high=args.high,
            )
    except RefError as exc:
        print(f"REF_ERROR: {exc}", file=sys.stderr)
        return 2

    text = dumps(reference)
    if args.out:
        path = write_reference(reference, args.out)
        print(f"REF_OK n={reference['n']} mean={reference['mean']!r} std={reference['std']!r} -> {path}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
