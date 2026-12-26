"""demo_ops：`python.exec_json` 组件的参考脚本（3 个 op，供 registry examples 使用）。

调用方式（与 `tools/pybridge/runner.py`、LabVIEW System Exec 的命令行约定一致）::

    python -X utf8 tools/pybridge/demo_ops.py '{"v":1,"op":"add","args":{"a":1,"b":2}}'
    python -X utf8 tools/pybridge/demo_ops.py --request-file gen/tmp/request.json

三个 op：
- `add`       args: {"a": number, "b": number}            → result: a+b
- `read_text` args: {"path": str, "encoding": str?}       → result: {"text": str, "bytes": int, "path": str}
- `stat_file` args: {"path": str}                          → result: {"exists": bool, "size": int, "is_file": bool, "is_dir": bool}

约定：所有错误走契约 `ok=false` + `error.code`（`MISSING_ARG`/`BAD_JSON`/`EXCEPTION`），并尽量带字段路径。
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

try:  # 作为包内模块（runner 用 `python -X utf8 <script>` 直接执行时 sys.path[0]=tools/pybridge）
    from . import contract
except ImportError:
    import contract  # type: ignore[no-redef]


def _args_dict(request: dict) -> dict:
    args = request.get("args") or {}
    return args if isinstance(args, dict) else {}


def _need(args: dict, key: str, path: str = "args") -> object:
    if key not in args:
        raise contract.ContractError("MISSING_ARG", f"缺少必填参数 {key}", f"{path}.{key}")
    return args[key]


def _need_number(args: dict, key: str) -> float:
    value = _need(args, key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise contract.ContractError(
            "MISSING_ARG", f"参数 {key} 应为数值，实际 {type(value).__name__}", f"args.{key}"
        )
    return value


def _need_str(args: dict, key: str) -> str:
    value = _need(args, key)
    if not isinstance(value, str) or not value:
        raise contract.ContractError(
            "MISSING_ARG", f"参数 {key} 应为非空字符串", f"args.{key}"
        )
    return value


def op_add(args: dict) -> object:
    return _need_number(args, "a") + _need_number(args, "b")


def op_read_text(args: dict) -> dict:
    path = Path(_need_str(args, "path"))
    encoding = args.get("encoding") or "utf-8"
    if not isinstance(encoding, str):
        raise contract.ContractError("MISSING_ARG", "encoding 应为字符串", "args.encoding")
    if not path.is_file():
        raise contract.ContractError("EXCEPTION", f"文件不存在：{path}", "args.path")
    text = path.read_text(encoding=encoding)
    return {"text": contract.truncate_middle(text), "bytes": path.stat().st_size, "path": str(path)}


def op_stat_file(args: dict) -> dict:
    path = Path(_need_str(args, "path"))
    exists = path.exists()
    return {
        "exists": exists,
        "size": path.stat().st_size if exists else 0,
        "is_file": path.is_file(),
        "is_dir": path.is_dir(),
        "path": str(path),
    }


#: op 名 → (实现, 说明)；说明会出现在 `--help` 与报告里。
OPS = {
    "add": (op_add, "a+b（数值）"),
    "read_text": (op_read_text, "读 UTF-8 文本（结果含 text/bytes/path）"),
    "stat_file": (op_stat_file, "文件存在性/大小"),
}


def dispatch(request: dict) -> object:
    op = request["op"]
    if op not in OPS:
        raise contract.ContractError(
            "MISSING_ARG", f"未知 op {op!r}（可用：{', '.join(sorted(OPS))}）", "request.op"
        )
    func, _doc = OPS[op]
    return func(_args_dict(request))


def _read_raw(argv: list[str]) -> str:
    if len(argv) >= 2 and argv[0] == "--request-file":
        return Path(argv[1]).read_text(encoding="utf-8")
    if argv:
        return argv[0]
    return sys.stdin.readline()


def main(argv: list[str] | None = None) -> int:
    raw = _read_raw(list(sys.argv[1:] if argv is None else argv))
    try:
        request = contract.decode_request(raw)
    except contract.ContractError as exc:
        sys.stdout.write(
            contract.encode_response(
                contract.error_response(exc.code, exc.message, path=exc.path)
            )
            + "\n"
        )
        return 0
    try:
        result = dispatch(request)
    except contract.ContractError as exc:
        sys.stdout.write(
            contract.encode_response(
                contract.error_response(exc.code, exc.message, path=exc.path)
            )
            + "\n"
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - 契约要求把任何异常转成 EXCEPTION 响应
        sys.stdout.write(
            contract.encode_response(
                contract.error_response(
                    "EXCEPTION",
                    f"{type(exc).__name__}: {exc}",
                    traceback=traceback.format_exc(),
                )
            )
            + "\n"
        )
        return 0
    sys.stdout.write(contract.encode_response(contract.ok_response(result)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
