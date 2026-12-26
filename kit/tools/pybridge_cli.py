#!/usr/bin/env python3
"""pybridge 命令行：契约自检 + 本机执行 + System Exec 命令行生成（B 轴，D-003）。

子命令::

    python -X utf8 tools/pybridge_cli.py selftest
    python -X utf8 tools/pybridge_cli.py run --script tools/pybridge/demo_ops.py \
        --args '{"op":"add","args":{"a":1,"b":2}}'
    python -X utf8 tools/pybridge_cli.py emit-cmd --script tools/pybridge/demo_ops.py \
        --args '{"op":"add","args":{"a":1,"b":2}}' [--json]

退出码：0 OK / 2 用法 / 3 契约无效 / 4 BAD_JSON / 5 NONZERO_EXIT / 6 TIMEOUT / 7 EXCEPTION /
8 命令行超长（USE_STDIN）。GBK 控制台安全（优先复用 gen/scripts/console_out.py，缺省 reconfigure）。
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import traceback
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
REPO = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from pybridge import cmdline, contract, runner  # noqa: E402

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_CONTRACT = 3
EXIT_BAD_JSON = 4
EXIT_NONZERO_EXIT = 5
EXIT_TIMEOUT = 6
EXIT_EXCEPTION = 7
EXIT_CMDLINE = 8

_CODE_TO_EXIT = {
    "BAD_JSON": EXIT_BAD_JSON,
    "NONZERO_EXIT": EXIT_NONZERO_EXIT,
    "TIMEOUT": EXIT_TIMEOUT,
    "EXCEPTION": EXIT_EXCEPTION,
    "MISSING_ARG": EXIT_CONTRACT,
    "TOO_LARGE": EXIT_CONTRACT,
    "CONTRACT": EXIT_CONTRACT,
    "CMDLINE_TOO_LONG": EXIT_CMDLINE,
}

DEMO_SCRIPT = TOOLS_DIR / "pybridge" / "demo_ops.py"
SCRATCH_ROOT = REPO / "gen" / "tmp" / "pybridge_selftest"


class UsageError(Exception):
    """命令行用法错误（→ rc=2）。"""


def _configure_console() -> None:
    """GBK 控制台下中文/箭头符号不崩：优先用 env-verifier 的 console_out，否则就地 reconfigure。"""
    scripts = REPO / "gen" / "scripts"
    if scripts.is_dir() and str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        import console_out  # type: ignore[import-not-found]

        console_out.configure()
        return
    except Exception:  # noqa: BLE001 - 缺文件/装不上都不该影响主流程
        pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


# --------------------------------------------------------------------------- 参数


def _parse_args_json(raw: str) -> dict:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UsageError(f"--args 不是合法 JSON：{exc.msg}（第 {exc.lineno} 行第 {exc.colno} 列）") from exc
    if not isinstance(value, dict):
        raise UsageError("--args 必须是 JSON 对象，如 '{\"op\":\"add\",\"args\":{\"a\":1}}'")
    return value


def split_op_args(payload: dict) -> tuple[str, dict]:
    """`{"op":"add","args":{...}}` → (op, args)；未带 op 时视为 `op="main"` 且整个对象是 args。"""
    if "op" in payload:
        op = payload["op"]
        if not isinstance(op, str) or not op:
            raise UsageError("payload.op 应为非空字符串")
        args = payload.get("args", {})
        if not isinstance(args, dict):
            raise UsageError("payload.args 应为 JSON 对象")
        return op, args
    return "main", payload


def build_request(payload: dict, timeout_ms: int | None = None) -> dict:
    op, args = split_op_args(payload)
    return contract.make_request(op, args, timeout_ms)


def _exit_code_for(response: dict) -> int:
    if response.get("ok") is True:
        return EXIT_OK
    error = response.get("error") or {}
    return _CODE_TO_EXIT.get(str(error.get("code", "")), EXIT_EXCEPTION)


# --------------------------------------------------------------------------- run


def cmd_run(args: argparse.Namespace) -> int:
    payload = _parse_args_json(args.args)
    request = build_request(payload, args.timeout_ms)
    response = runner.run_request(
        request,
        script=args.script,
        python_exe=args.python,
        cwd=args.cwd,
    )
    if args.json:
        print(contract.encode_response(response))
    else:
        code = _exit_code_for(response)
        if response.get("ok") is True:
            print(f"[pybridge] ok=True  result={json.dumps(response['result'], ensure_ascii=False)}")
            print(f"[pybridge] elapsed_ms={response['elapsed_ms']}")
        else:
            error = response.get("error") or {}
            print(f"[pybridge] ok=False code={error.get('code')} path={error.get('path')}")
            print(f"[pybridge] message: {error.get('message')}")
            if response.get("stderr"):
                print(f"[pybridge] stderr: {contract.truncate_middle(response['stderr'])[-800:]}")
        if code != EXIT_OK:
            return code
    return _exit_code_for(response)


# --------------------------------------------------------------------------- emit-cmd


def cmd_emit_cmd(args: argparse.Namespace) -> int:
    payload = _parse_args_json(args.args)
    request = build_request(payload, args.timeout_ms)
    request_json = contract.encode_request(request)
    if args.request_file:
        # USE_STDIN 方案：LabVIEW 先用「Write to Text File」把 request_json 写成 UTF-8 文件，
        # 命令行只带文件路径，长度与特殊字符都退化成普通路径问题。
        target = args.request_file
        report = cmdline.build_command_report(
            args.script,
            target,
            args.python,
            request_file=True,
            mode=args.mode,
        )
        report["request_json"] = request_json
        report["request_file"] = target
    else:
        report = cmdline.build_command_report(
            args.script,
            request_json,
            args.python,
            request_file=False,
            mode=args.mode,
        )
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    elif report["ok"]:
        print(report["command"])
        parsed = cmdline.parse_command(report["command"])
        print(f"[pybridge] length={report['length']} argv={len(parsed)} round-trip=OK", file=sys.stderr)
        if args.request_file:
            print(
                f"[pybridge] USE_STDIN：请先把请求写入 {args.request_file}（UTF-8，单行）："
                f"{request_json}",
                file=sys.stderr,
            )
        if report["suggestion"]:
            print(f"[pybridge] 提示：{report['suggestion']}", file=sys.stderr)
    else:
        print(f"[pybridge] {report['code']}: {report['suggestion']}", file=sys.stderr)
    return EXIT_OK if report["ok"] else EXIT_CMDLINE


# --------------------------------------------------------------------------- selftest

_SELFTEST_SCRIPTS: dict[str, str] = {
    "bad_json.py": "print('this is not json')\n",
    "nonzero.py": (
        "import json, sys\n"
        "sys.stdout.write(json.dumps({'v': 1, 'ok': True, 'result': 1, 'stdout': '',"
        " 'stderr': '', 'elapsed_ms': 0}) + '\\n')\n"
        "sys.exit(3)\n"
    ),
    "timeout.py": "import time\nprint('{\"v\":1,\"ok\":true,\"result\":null,\"stdout\":\"\",\"stderr\":\"\",\"elapsed_ms\":0}', flush=True)\ntime.sleep(5)\n",
    "utf8.py": (
        "import json, sys\n"
        "sys.stdout.write(json.dumps({'v': 1, 'ok': True, 'result': '中文 OK ℃', 'stdout': '',"
        " 'stderr': '', 'elapsed_ms': 0}, ensure_ascii=False) + '\\n')\n"
    ),
}


def _scratch() -> Path:
    try:
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        probe = SCRATCH_ROOT / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return SCRATCH_ROOT
    except OSError:
        return Path(tempfile.gettempdir()) / "pybridge_selftest"


def _write_scripts() -> dict[str, Path]:
    base = _scratch()
    paths: dict[str, Path] = {}
    for name, body in _SELFTEST_SCRIPTS.items():
        path = base / name
        path.write_text(body, encoding="utf-8")
        paths[name] = path
    return paths


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def selftest_cases() -> list[tuple[str, object]]:
    """返回 (用例名, 无参函数)；函数返回 None 视为 PASS，抛异常视为 FAIL。"""
    py = runner.python_executable()
    scripts = _write_scripts()

    def case_request_roundtrip() -> None:
        request = {"v": 1, "op": "add", "args": {"a": 1, "b": 2}, "timeout_ms": 5000}
        _check(contract.decode_request(contract.encode_request(request)) == request, "请求往返不一致")

    def case_response_ok() -> None:
        response = contract.ok_response({"sum": 3}, stdout="hello", elapsed_ms=5)
        _check(contract.decode_response(contract.encode_response(response)) == response, "ok 响应往返不一致")

    def case_response_error() -> None:
        response = contract.error_response("MISSING_ARG", "缺参数", path="args.a")
        decoded = contract.decode_response(contract.encode_response(response))
        _check(decoded["error"]["path"] == "args.a", "error.path 丢失")

    def case_version_enforced() -> None:
        try:
            contract.validate_request({"v": 2, "op": "x"})
        except contract.ContractError as exc:
            _check(exc.code == "CONTRACT" and exc.path == "request.v", f"版本错误未定位：{exc}")
            return
        raise AssertionError("v=2 未被拒绝")

    def case_bad_json() -> None:
        try:
            contract.decode_request("not json")
        except contract.ContractError as exc:
            _check(exc.code == "BAD_JSON", f"BAD_JSON 分类错：{exc.code}")
            return
        raise AssertionError("非法 JSON 未报错")

    def case_field_path() -> None:
        try:
            contract.validate_request({"v": 1, "op": "x", "args": []})
        except contract.ContractError as exc:
            _check(exc.path == "request.args", f"字段路径错：{exc.path}")
            return
        raise AssertionError("args=[] 未报错")

    def case_too_large() -> None:
        big = {"v": 1, "op": "x", "args": {"blob": "a" * (contract.MAX_JSON_BYTES + 10)}}
        try:
            contract.encode_request(big)
        except contract.ContractError as exc:
            _check(exc.code == "TOO_LARGE", f"超限分类错：{exc.code}")
            return
        raise AssertionError("超 1 MB 未报 TOO_LARGE")

    def case_truncate() -> None:
        text = "A" * 5000 + "B" * 5000
        cut = contract.truncate_middle(text)
        _check(cut.startswith("A" * 4096) and cut.endswith("B" * 4096), "截断保留首尾失败")
        _check("TRUNCATED" in cut and len(cut) < len(text), "截断标记缺失")

    def case_quote_space() -> None:
        _check(cmdline.quote_arg("a b") == '"a b"', "空格参数未加引号")
        _check(cmdline.quote_arg("plain") == "plain", "普通参数被多余加引号")

    def case_quote_quote() -> None:
        _check(cmdline.quote_arg('a"b') == '"a\\"b"', f"内嵌引号转义错：{cmdline.quote_arg('a"b')}")

    def case_trailing_backslash() -> None:
        quoted = cmdline.quote_arg("C:\\my dir\\")
        parsed = cmdline.parse_command(quoted)
        _check(parsed == ["C:\\my dir\\"], f"结尾反斜杠解析错：{parsed}")

    def case_unicode() -> None:
        request_json = contract.encode_request(contract.make_request("echo", {"名": "中文 ℃"}))
        command = cmdline.build_command("脚本.py", request_json, py)
        parsed = cmdline.parse_command(command)
        _check(parsed[-1] == request_json, "中文参数往返丢失")
        _check("中文" in command and "中文" in parsed[-1], "中文未保持 UTF-8")

    def case_roundtrip_idempotent() -> None:
        request_json = contract.encode_request(contract.make_request("add", {"a": 1, "b": 2}))
        command = cmdline.build_command("a b.py", request_json, py)
        parsed = cmdline.parse_command(command)
        _check(cmdline.build_from_argv(parsed) == command, "build→parse→build 不幂等")

    def case_parse_known() -> None:
        argv = ["python", "-X", "utf8", "x.py", '{"v":1}']
        _check(cmdline.parse_command(cmdline.build_from_argv(argv)) == argv, "已知 argv 往返失败")

    def case_too_long() -> None:
        big = "x" * (cmdline.MAX_CMDLINE_LEN + 100)
        try:
            cmdline.build_command("s.py", big, py)
        except cmdline.CommandLineError as exc:
            _check(exc.code == "CMDLINE_TOO_LONG" and "USE_STDIN" in exc.message, f"超长提示错：{exc}")
            return
        raise AssertionError("超 8191 字符未报错")

    def case_runner_add() -> None:
        response = runner.run_python(DEMO_SCRIPT, {"a": 1, "b": 2}, op="add", python_exe=py)
        _check(response.get("ok") is True, f"runner add 失败：{response.get('error')}")
        _check(response.get("result") == 3, f"result 应为 3，实际 {response.get('result')}")

    def case_runner_bad_json() -> None:
        response = runner.run_python(scripts["bad_json.py"], {}, python_exe=py)
        _check(response["error"]["code"] == "BAD_JSON", f"BAD_JSON 分类错：{response['error']}")

    def case_runner_nonzero() -> None:
        response = runner.run_python(scripts["nonzero.py"], {}, python_exe=py)
        _check(response["error"]["code"] == "NONZERO_EXIT", f"NONZERO_EXIT 分类错：{response['error']}")

    def case_runner_timeout() -> None:
        response = runner.run_python(scripts["timeout.py"], {}, timeout_ms=300, python_exe=py)
        _check(response["error"]["code"] == "TIMEOUT", f"TIMEOUT 分类错：{response['error']}")

    def case_runner_utf8() -> None:
        response = runner.run_python(scripts["utf8.py"], {}, python_exe=py)
        _check(response.get("ok") is True, f"UTF-8 脚本失败：{response.get('error')}")
        _check(response.get("result") == "中文 OK ℃", f"UTF-8 结果错：{response.get('result')!r}")

    def case_read_text_op() -> None:
        target = _scratch() / "hello.txt"
        target.write_text("你好 pybridge", encoding="utf-8")
        response = runner.run_python(
            DEMO_SCRIPT, {"path": str(target)}, op="read_text", python_exe=py
        )
        _check(response.get("ok") is True, f"read_text 失败：{response.get('error')}")
        _check(response["result"]["text"] == "你好 pybridge", "read_text 内容错")

    return [
        ("契约·请求往返", case_request_roundtrip),
        ("契约·成功响应往返", case_response_ok),
        ("契约·错误响应往返", case_response_error),
        ("契约·版本强制", case_version_enforced),
        ("契约·BAD_JSON", case_bad_json),
        ("契约·字段路径", case_field_path),
        ("契约·TOO_LARGE", case_too_large),
        ("契约·截断首尾", case_truncate),
        ("命令行·空格加引号", case_quote_space),
        ("命令行·内嵌引号", case_quote_quote),
        ("命令行·结尾反斜杠", case_trailing_backslash),
        ("命令行·中文 UTF-8", case_unicode),
        ("命令行·build→parse→build 幂等", case_roundtrip_idempotent),
        ("命令行·已知 argv 解析", case_parse_known),
        ("命令行·超 8191 → USE_STDIN", case_too_long),
        ("runner·add→result 3", case_runner_add),
        ("runner·BAD_JSON", case_runner_bad_json),
        ("runner·NONZERO_EXIT", case_runner_nonzero),
        ("runner·TIMEOUT+kill", case_runner_timeout),
        ("runner·UTF-8 中文", case_runner_utf8),
        ("demo·read_text", case_read_text_op),
    ]


def cmd_selftest(_args: argparse.Namespace) -> int:
    passed = 0
    failed: list[str] = []
    cases = selftest_cases()
    for name, func in cases:
        try:
            func()
        except Exception as exc:  # noqa: BLE001 - 自检要报全部失败项
            failed.append(f"{name}: {exc}")
            print(f"  [FAIL] {name}: {exc}")
        else:
            passed += 1
            print(f"  [PASS] {name}")
    total = len(cases)
    if failed:
        print(f"PYBRIDGE_SELFTEST=FAIL {passed}/{total}")
        for item in failed:
            print(f"  - {item}")
        return 1
    print(f"PYBRIDGE_SELFTEST=PASS {passed}/{total}")
    return 0


# --------------------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pybridge_cli.py",
        description="LabVIEW ↔ Python 契约 v1：自检 / 本机执行 / System Exec 命令行生成（D-003）",
    )
    sub = parser.add_subparsers(dest="cmd")

    run_p = sub.add_parser("run", help="用 runner 执行脚本并输出契约响应")
    run_p.add_argument("--script", required=True)
    run_p.add_argument("--args", default="{}", help='请求载荷 JSON；带 op 时形如 {"op":"add","args":{...}}')
    run_p.add_argument("--timeout-ms", type=int, default=None)
    run_p.add_argument("--python", default=None, help="python.exe 路径（默认 PYBRIDGE_PYTHON 或当前解释器）")
    run_p.add_argument("--cwd", default=None, help="子进程工作目录")
    run_p.add_argument("--json", action="store_true", help="输出契约响应单行 JSON")
    run_p.set_defaults(func=cmd_run)

    emit_p = sub.add_parser("emit-cmd", help="打印可直接粘贴进 LabVIEW System Exec 的命令行")
    emit_p.add_argument("--script", required=True)
    emit_p.add_argument("--args", default="{}")
    emit_p.add_argument("--timeout-ms", type=int, default=None)
    emit_p.add_argument("--python", default="python", help="目标机上的解释器（默认 python.exe on PATH）")
    emit_p.add_argument("--mode", choices=("direct", "cmd"), default="direct")
    emit_p.add_argument(
        "--request-file",
        default=None,
        metavar="PATH",
        help="USE_STDIN 方案：改为 `--request-file <PATH>`（路径进命令行，请求 JSON 由 LabVIEW 写文件）",
    )
    emit_p.add_argument("--json", action="store_true")
    emit_p.set_defaults(func=cmd_emit_cmd)

    test_p = sub.add_parser("selftest", help="契约/命令行/runner 自检（离线，不需 LabVIEW）")
    test_p.set_defaults(func=cmd_selftest)
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return EXIT_USAGE
    try:
        return int(args.func(args))
    except UsageError as exc:
        print(f"[pybridge] 用法错误：{exc}", file=sys.stderr)
        return EXIT_USAGE
    except contract.ContractError as exc:
        print(f"[pybridge] {exc}", file=sys.stderr)
        return EXIT_CONTRACT
    except Exception as exc:  # noqa: BLE001 - CLI 最外层兜底，避免栈泄到 LabVIEW
        print(f"[pybridge] 未预期异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)
        return EXIT_EXCEPTION


if __name__ == "__main__":
    sys.exit(main())
