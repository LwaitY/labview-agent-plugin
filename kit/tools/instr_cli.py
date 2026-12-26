"""A 轴命令行入口：``probe`` / ``sim`` / ``query``（统一走 ``gen/scripts/console_out.py``）。

示例::

    python -X utf8 tools/instr_cli.py probe            # 只读探测 VISA/位数，给人看的摘要
    python -X utf8 tools/instr_cli.py probe --json     # 完整 JSON
    python -X utf8 tools/instr_cli.py sim --selftest   # 委托 sim_server.selftest()
    python -X utf8 tools/instr_cli.py sim --config sim.json   # 前台起假仪器
    python -X utf8 tools/instr_cli.py query --cmd "*IDN?" --cmd ":MEAS:VOLT:DC?" --count 3

``console_out.configure()`` 在 import 时调用：GBK 控制台里打印 ``²``/``¬`` 不再崩
（P0-2 的同一套机制，幂等且不抛异常）。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = REPO_ROOT / "gen" / "scripts"
for _path in (str(REPO_ROOT), str(_TOOLS_DIR), str(_SCRIPTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import console_out  # noqa: E402
from instr import scpi, sim_server, visa_probe  # noqa: E402

console_out.configure()

DEFAULT_QUERIES = ("*IDN?", ":MEAS:VOLT:DC?")


def _cmd_probe(args: argparse.Namespace) -> int:
    data = visa_probe.probe()
    if args.out:
        Path(args.out).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"PROBE_JSON_WRITTEN {args.out}")
    print(json.dumps(data, indent=2, ensure_ascii=False) if args.json else visa_probe.render_text(data))
    return 0


def _cmd_sim(args: argparse.Namespace) -> int:
    if args.selftest:
        return sim_server.selftest()
    config = sim_server.load_config(args.config) if args.config else sim_server.SimConfig()
    host = args.host or config.host
    port = args.port if args.port is not None else config.port
    with sim_server.SimServer(host=host, port=port, config=config, verbose=args.verbose) as server:
        print(
            f"SIM_READY host={server.host} port={server.port} identity={config.identity}",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("SIM_STOPPED (Ctrl+C)", flush=True)
        finally:
            print(f"SIM_STATS {json.dumps(server.snapshot(), ensure_ascii=False)}", flush=True)
    return 0


def _cmd_query(args: argparse.Namespace) -> int:
    commands = args.cmd or list(DEFAULT_QUERIES)
    rows: list[dict[str, object]] = []
    try:
        with sim_server.LineClient(args.host, args.port, timeout=args.timeout) as client:
            for command in commands:
                for attempt in range(1, args.count + 1):
                    started = time.monotonic()
                    response = client.query(command)
                    elapsed_ms = (time.monotonic() - started) * 1000.0
                    rows.append(
                        {
                            "command": command,
                            "attempt": attempt,
                            "response": response,
                            "elapsed_ms": round(elapsed_ms, 3),
                        }
                    )
                    if not args.json:
                        print(f"{command} -> {response}  ({elapsed_ms:.1f} ms)")
    except (OSError, sim_server.SimError) as exc:
        print(f"QUERY_ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
    numeric = [
        float(row["response"]) for row in rows if _is_numeric(str(row["response"]))
    ]
    result = {"rows": rows, "summary": scpi.summary(numeric) if numeric else None}
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif result["summary"] is not None:
        print(f"SUMMARY {json.dumps(result['summary'], ensure_ascii=False)}")
    return 0


def _is_numeric(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="instr_cli.py", description="A 轴离线工具：VISA 探测 / 假仪器 / 查询")
    sub = parser.add_subparsers(dest="command", required=True)

    probe = sub.add_parser("probe", help="只读探测 VISA 运行时与 Python 位数")
    probe.add_argument("--json", action="store_true")
    probe.add_argument("--out", help="把 JSON 写到文件")
    probe.set_defaults(func=_cmd_probe)

    sim = sub.add_parser("sim", help="TCP 行协议假仪器（前台）")
    sim.add_argument("--config", help="应答脚本（JSON 或 YAML-lite）")
    sim.add_argument("--host", default=None)
    sim.add_argument("--port", type=int, default=None)
    sim.add_argument("--selftest", action="store_true", help="委托 sim_server.selftest()")
    sim.add_argument("--verbose", action="store_true")
    sim.set_defaults(func=_cmd_sim)

    query = sub.add_parser("query", help="向假仪器发查询")
    query.add_argument("--host", default=sim_server.DEFAULT_HOST)
    query.add_argument("--port", type=int, default=sim_server.DEFAULT_PORT)
    query.add_argument("--timeout", type=float, default=2.0)
    query.add_argument("--cmd", action="append", help="可重复；缺省 *IDN? 与 :MEAS:VOLT:DC?")
    query.add_argument("--count", type=int, default=1)
    query.add_argument("--json", action="store_true")
    query.set_defaults(func=_cmd_query)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "count", 1) < 1:
        print("--count 必须 >=1", file=sys.stderr)
        return 2
    try:
        return int(args.func(args))
    except sim_server.SimConfigError as exc:
        print(f"CONFIG_ERROR {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
