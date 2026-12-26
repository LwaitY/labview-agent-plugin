"""North Star CLI：``ref`` / ``compare`` / ``selftest`` 三个子命令的聚合入口。

一条命令自证（不需要 LabVIEW、不需要固定端口、不联网）：

    python -X utf8 tools/northstar_cli.py selftest

它做的是：起 ``sim_server``（端口 0 自动分配）→ 读 N 次 → 独立算参考值 →
写临时 CSV → ``compare`` 判定通过 → 再验证 5 类"应失败"的负例（值偏移/多行/
少行/表头错/文件缺失）→ 打印 ``NORTHSTAR_SELFTEST=PASS n/n``。
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import sys
import tempfile
import uuid
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (_REPO_ROOT, _REPO_ROOT / "gen" / "scripts"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

try:  # console_out 是 gen/scripts 下的既有工具；缺失时静默降级
    import console_out

    console_out.configure()
except Exception:  # noqa: BLE001 - 只为让 GBK 控制台不崩，失败不影响功能
    console_out = None  # type: ignore[assignment]

from tools.instr.sim_server import LineClient, SimServer  # noqa: E402
from tools.northstar import compare, ref  # noqa: E402

CSV_HEADER = "reading,value"


# ---------------------------------------------------------------- 临时文件
def _temp_path(suffix: str) -> Path:
    """在系统临时目录根下建唯一文件名（不用 mkdtemp：沙箱里其子目录不可写）。"""
    base = Path(tempfile.gettempdir())
    for _ in range(8):
        candidate = base / f"northstar_{os.getpid()}_{uuid.uuid4().hex[:8]}{suffix}"
        if not candidate.exists():
            return candidate
    raise RuntimeError("无法在临时目录里分配文件名")


def write_observations_csv(path: Path, readings: list[float], *, eol: str = "\n") -> Path:
    """按契约写观测 CSV（模拟 VI 侧导出的格式）。"""
    lines = [CSV_HEADER]
    for index, value in enumerate(readings, start=1):
        lines.append(f"{index},{value:.17g}")
    path.write_text(eol.join(lines) + eol, encoding="utf-8", newline="")
    return path


# ---------------------------------------------------------------- 子命令
def cmd_ref(args: argparse.Namespace) -> int:
    argv: list[str] = ["--n", str(args.n), "--seed", str(args.seed), "--scenario", args.scenario]
    argv += ["--low", repr(args.low), "--high", repr(args.high)]
    if args.readings:
        argv += ["--readings", args.readings]
    if args.out:
        argv += ["--out", args.out]
    return ref.main(argv)


def cmd_compare(args: argparse.Namespace) -> int:
    argv = ["--csv", args.csv, "--expect", args.expect, "--tol", repr(args.tol)]
    if args.exit_code is not None:
        argv += ["--exit-code", str(args.exit_code)]
    if args.stderr:
        argv += ["--stderr", args.stderr]
    if args.quiet:
        argv.append("--quiet")
    return compare.main(argv)


def _check(
    checks: list[tuple[str, bool, str]], name: str, condition: bool, detail: str = ""
) -> None:
    checks.append((name, bool(condition), detail))


def cmd_selftest(args: argparse.Namespace) -> int:
    checks: list[tuple[str, bool, str]] = []
    n = args.n
    temp_files: list[Path] = []
    try:
        config = ref.scenario_config(scenario=args.scenario, seed=args.seed, n=n)
        with SimServer(port=0, config=config) as server:
            _check(checks, "sim_server 起在空闲端口", server.port > 0, f"{server.host}:{server.port}")
            with LineClient(server.host, server.port, timeout=5.0) as client:
                identity = client.query("*IDN?")
                raw = [client.query(ref.QUERY) for _ in range(n)]
            snapshot = server.snapshot()
        _check(checks, "identity 正确", identity == "SIM,NORTHSTAR,1.0", identity)
        _check(checks, f"读到 {n} 个读数", len(raw) == n, str(raw))
        _check(checks, "查询计数与读数一致", snapshot["queries"] == n + 1, str(snapshot["queries"]))

        reference = ref.build_reference(raw, seed=args.seed, scenario=args.scenario)
        values = [float(text) for text in raw]
        _check(checks, "参考 readings 与应答一致", reference["readings"] == values, "")
        hand_mean = sum(values) / len(values)
        _check(checks, "mean 独立复算一致", abs(reference["mean"] - hand_mean) < 1e-12,
               f"{reference['mean']!r} vs {hand_mean!r}")
        hand_var = sum((value - hand_mean) ** 2 for value in values) / (len(values) - 1)
        _check(checks, "std 用样本标准差 n-1", abs(reference["std"] - hand_var**0.5) < 1e-12,
               f"{reference['std']!r}")
        population = (sum((value - hand_mean) ** 2 for value in values) / len(values)) ** 0.5
        _check(checks, "std 不是总体标准差 n（口径已区分）",
               abs(reference["std"] - population) > 1e-15 or len(values) == 1,
               f"sample={reference['std']!r} population={population!r}")

        ref_path = _temp_path(".json")
        temp_files.append(ref_path)
        ref.write_reference(reference, ref_path)
        reloaded = compare.load_expectation(ref_path)
        _check(checks, "参考 JSON 可回读", reloaded["n"] == n and reloaded["readings"] == values, "")

        csv_path = _temp_path(".csv")
        temp_files.append(csv_path)
        write_observations_csv(csv_path, values)
        observations = compare.read_observations(csv_path)
        _check(checks, "CSV 表头/行数符合契约",
               observations["header"] == compare.CONTRACT_HEADER
               and len(observations["rows"]) == n,
               f"header={observations['header']} rows={len(observations['rows'])}")
        result = compare.compare_observations(observations, reloaded, tol=args.tol)
        _check(checks, "compare 通过（tol 内）", result["ok"], str(result["diffs"])[:200])

        offset_path = _temp_path(".csv")
        temp_files.append(offset_path)
        write_observations_csv(offset_path, [value + 0.01 for value in values])
        offset_result = compare.compare_observations(
            compare.read_observations(offset_path), reloaded, tol=args.tol
        )
        _check(checks, "负例：值偏移被抓到", not offset_result["ok"],
               str(offset_result["diffs"][:1]))

        short_path = _temp_path(".csv")
        temp_files.append(short_path)
        write_observations_csv(short_path, values[:-1])
        short_result = compare.compare_observations(
            compare.read_observations(short_path), reloaded, tol=args.tol
        )
        _check(checks, "负例：少行被抓到且提示读行号",
               any(diff["code"] == "row_count" for diff in short_result["diffs"]),
               str(short_result["diffs"][:1]))

        bad_header_path = _temp_path(".csv")
        temp_files.append(bad_header_path)
        bad_header_path.write_text(
            "n,value\n" + "".join(f"{i},{value:.17g}\n" for i, value in enumerate(values, 1)),
            encoding="utf-8",
            newline="",
        )
        bad_header_result = compare.compare_observations(
            compare.read_observations(bad_header_path), reloaded, tol=args.tol
        )
        _check(checks, "负例：表头错被抓到",
               any(diff["code"] == "header" for diff in bad_header_result["diffs"]),
               str(bad_header_result["diffs"][:1]))

        missing_code = 0
        with contextlib.redirect_stdout(io.StringIO()):
            missing_code = compare.main(
                ["--csv", str(_temp_path(".csv")), "--expect", str(ref_path), "--quiet"]
            )
        _check(checks, "负例：观测缺失 → 退出码 78", missing_code == compare.EXIT_BLOCKED,
               f"rc={missing_code}")

        encode_path = _temp_path(".csv")
        temp_files.append(encode_path)
        encode_path.write_bytes("reading,value\n1,1.0\n读数,值\n".encode("gbk"))
        try:
            compare.read_observations(encode_path)
            gbk_ok = False
            gbk_detail = "未抛异常"
        except compare.CompareError as exc:
            gbk_ok = "UTF-8" in str(exc)
            gbk_detail = str(exc)[:120]
        _check(checks, "负例：非 UTF-8 CSV 被拒且有提示", gbk_ok, gbk_detail)

        cli_code = 0
        with contextlib.redirect_stdout(io.StringIO()):
            cli_code = compare.main(
                ["--csv", str(csv_path), "--expect", str(ref_path), "--tol", repr(args.tol), "--quiet"]
            )
        _check(checks, "CLI compare 退出码 0", cli_code == compare.EXIT_OK, f"rc={cli_code}")
    finally:
        for path in temp_files:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    passed = sum(1 for _name, ok, _detail in checks if ok)
    for name, ok, detail in checks:
        flag = "PASS" if ok else "FAIL"
        print(f"[{flag}] {name}" + (f" :: {detail}" if detail and not ok else ""))
    print(f"NORTHSTAR_SELFTEST={'PASS' if passed == len(checks) else 'FAIL'} {passed}/{len(checks)}")
    return 0 if passed == len(checks) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="northstar_cli.py",
        description="North Star 离线验收 Kit：参考实现 / CSV 对照 / 一条命令自证",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ref_parser = sub.add_parser("ref", help="生成参考 JSON（读数 + mean/std）")
    ref_parser.add_argument("--n", type=int, default=ref.DEFAULT_N)
    ref_parser.add_argument("--seed", type=int, default=ref.DEFAULT_SEED)
    ref_parser.add_argument("--scenario", choices=ref.SCENARIOS, default="random")
    ref_parser.add_argument("--low", type=float, default=ref.DEFAULT_LOW)
    ref_parser.add_argument("--high", type=float, default=ref.DEFAULT_HIGH)
    ref_parser.add_argument("--readings", default="", help="改用给定读数（逗号分隔）")
    ref_parser.add_argument("--out", default=None)
    ref_parser.set_defaults(func=cmd_ref)

    cmp_parser = sub.add_parser("compare", help="对照 VI 侧 CSV 与参考 JSON")
    cmp_parser.add_argument("--csv", required=True)
    cmp_parser.add_argument("--expect", required=True)
    cmp_parser.add_argument("--tol", type=float, default=compare.DEFAULT_TOL)
    cmp_parser.add_argument("--exit-code", type=int, default=None)
    cmp_parser.add_argument("--stderr", default=None)
    cmp_parser.add_argument("--quiet", action="store_true")
    cmp_parser.set_defaults(func=cmd_compare)

    self_parser = sub.add_parser("selftest", help="起假仪器跑全流程（含负例）")
    self_parser.add_argument("--n", type=int, default=ref.DEFAULT_N)
    self_parser.add_argument("--seed", type=int, default=ref.DEFAULT_SEED)
    self_parser.add_argument("--scenario", choices=ref.SCENARIOS, default="random")
    self_parser.add_argument("--tol", type=float, default=compare.DEFAULT_TOL)
    self_parser.set_defaults(func=cmd_selftest)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
