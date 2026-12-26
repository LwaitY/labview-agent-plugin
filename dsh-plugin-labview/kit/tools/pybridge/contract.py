"""LabVIEW ↔ Python JSON 契约 v1（D-003：System Exec 调 Python，不装 32 位解释器、不用 Python Node）。

设计约束（来自 task-16 与 docs/DECISIONS.md D-003）：
- **一行 JSON**：LabVIEW 侧用 Read from Text File / Scan String 都能一次读完，不用处理行分隔；
- 请求从 **stdin** 进（LabVIEW System Exec 无法写 stdin → 退化为 argv[1] 或 `--request-file`）；
- 响应从 **stdout** 出，Diagnostics（Python 自身报错）走 stderr，二者互不污染；
- 所有错误都带**具体字段路径**（如 `args.a`），方便生成层直接贴到组件 `error_code` 端子。

契约全文见 `docs/review/B_AXIS_result.md` §2。
"""

from __future__ import annotations

import json
from typing import Any

CONTRACT_VERSION = 1

#: 单行 JSON 上限（超限 → TOO_LARGE）。1 MB 足够传脚本参数与结果，同时不会撑爆 LabVIEW 字符串显示。
MAX_JSON_BYTES = 1024 * 1024

#: stdout/stderr 截断策略：保留首尾各 4 KB（中间插标记），避免异常长日志撑爆单行 JSON。
TRUNCATE_HEAD = 4096
TRUNCATE_TAIL = 4096

#: 契约规定的 error.code 全集（生成层据此映射到组件 error_code 端子）。
ERROR_CODES = (
    "TIMEOUT",
    "BAD_JSON",
    "NONZERO_EXIT",
    "MISSING_ARG",
    "EXCEPTION",
    "TOO_LARGE",
    "CONTRACT",
)

REQUEST_KEYS = ("v", "op", "args", "timeout_ms", "meta")
RESPONSE_KEYS = ("v", "ok", "result", "stdout", "stderr", "elapsed_ms", "error", "meta")
ERROR_KEYS = ("code", "message", "traceback", "path")

_TRUNCATE_MARK = "\n…[TRUNCATED {n} chars]…\n"


class ContractError(Exception):
    """契约层错误：`code` 属于 ERROR_CODES，`path` 指向出问题的字段（如 `args.a`）。"""

    def __init__(self, code: str, message: str, path: str | None = None):
        self.code = code
        self.message = message
        self.path = path
        suffix = f" @ {path}" if path else ""
        super().__init__(f"{code}: {message}{suffix}")

    def as_error(self) -> dict[str, Any]:
        """转成响应里的 `error` 对象（含可选 `path`，契约允许）。"""
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.path:
            error["path"] = self.path
        return error


# --------------------------------------------------------------------------- 基础工具


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, list):
        return "list"
    return type(value).__name__


def _fail(message: str, path: str | None = None, code: str = "CONTRACT") -> None:
    raise ContractError(code, message, path)


def _require_dict(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(f"应为 JSON 对象，实际 {_type_name(value)}", path)
    return value


def _require_str(value: Any, path: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        _fail(f"应为字符串，实际 {_type_name(value)}", path)
    if not allow_empty and not value:
        _fail("不应为空字符串", path)
    return value


def _require_int(value: Any, path: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(f"应为整数，实际 {_type_name(value)}", path)
    if minimum is not None and value < minimum:
        _fail(f"应 >= {minimum}，实际 {value}", path)
    return value


def _require_bool(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        _fail(f"应为 true/false，实际 {_type_name(value)}", path)
    return value


def _check_keys(obj: dict[str, Any], allowed: tuple[str, ...], path: str) -> None:
    for key in obj:
        if key not in allowed:
            _fail(f"未知字段 {key!r}（契约 v1 允许：{', '.join(allowed)}）", f"{path}.{key}")


def truncate_middle(text: str, head: int = TRUNCATE_HEAD, tail: int = TRUNCATE_TAIL) -> str:
    """超长文本保留首尾、中间插标记；未超长原样返回。"""
    if not isinstance(text, str):
        _fail(f"应为字符串，实际 {_type_name(text)}", "text")
    if len(text) <= head + tail:
        return text
    removed = len(text) - head - tail
    return text[:head] + _TRUNCATE_MARK.format(n=removed) + text[-tail:]


def _dumps(obj: Any) -> str:
    # 单行：separators 去掉空白；ensure_ascii=False 保证中文不被转义（UTF-8 链路）。
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _check_size(text: str, path: str) -> None:
    size = len(text.encode("utf-8"))
    if size > MAX_JSON_BYTES:
        raise ContractError(
            "TOO_LARGE",
            f"单行 JSON {size} 字节 > 上限 {MAX_JSON_BYTES} 字节（改用 --request-file 或拆分参数）",
            f"{path}.<size>",
        )


def _loads(raw: str | bytes, path: str) -> Any:
    if isinstance(raw, bytes):
        if len(raw) > MAX_JSON_BYTES:
            raise ContractError("TOO_LARGE", f"输入 {len(raw)} 字节 > 上限 {MAX_JSON_BYTES}", path)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ContractError("BAD_JSON", f"输入不是 UTF-8：{exc}", path) from exc
    else:
        text = raw
        _check_size(text, path)
    stripped = text.strip()
    if not stripped:
        raise ContractError("BAD_JSON", "输入为空（期望一行 JSON）", path)
    try:
        return json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ContractError(
            "BAD_JSON", f"JSON 解析失败：{exc.msg}（第 {exc.lineno} 行第 {exc.colno} 列）", path
        ) from exc


# --------------------------------------------------------------------------- 请求


def make_request(op: str, args: dict[str, Any] | None = None, timeout_ms: int | None = None) -> dict:
    """构造合法请求对象（不做字符串化）。"""
    request: dict[str, Any] = {"v": CONTRACT_VERSION, "op": op}
    if args:
        request["args"] = args
    if timeout_ms is not None:
        request["timeout_ms"] = timeout_ms
    return validate_request(request)


def validate_request(request: Any) -> dict[str, Any]:
    """严格校验请求对象；错误信息带字段路径。返回规范化后的副本（args 缺省补 {}）。"""
    obj = _require_dict(request, "request")
    _check_keys(obj, REQUEST_KEYS, "request")
    if "v" not in obj:
        _fail("请求缺少必填字段 v", "request.v")
    version = _require_int(obj["v"], "request.v", minimum=1)
    if version != CONTRACT_VERSION:
        _fail(f"契约版本不支持：{version}（本实现只支持 v={CONTRACT_VERSION}）", "request.v")
    if "op" not in obj:
        _fail("请求缺少必填字段 op", "request.op")
    op = _require_str(obj["op"], "request.op")
    normalized: dict[str, Any] = {"v": version, "op": op}
    if "args" in obj:
        normalized["args"] = _require_dict(obj["args"], "request.args")
    else:
        normalized["args"] = {}
    if "timeout_ms" in obj:
        normalized["timeout_ms"] = _require_int(obj["timeout_ms"], "request.timeout_ms", minimum=1)
    if "meta" in obj:
        normalized["meta"] = _require_dict(obj["meta"], "request.meta")
    return normalized


def encode_request(request: Any) -> str:
    """请求对象 → 单行 JSON 文本（校验失败抛 ContractError）。"""
    text = _dumps(validate_request(request))
    _check_size(text, "request")
    return text


def decode_request(raw: str | bytes) -> dict[str, Any]:
    """单行 JSON 文本 → 校验后的请求对象。"""
    return validate_request(_loads(raw, "request"))


# --------------------------------------------------------------------------- 响应


def ok_response(
    result: Any,
    *,
    stdout: str = "",
    stderr: str = "",
    elapsed_ms: int = 0,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构造成功响应（stdout/stderr 自动截断）。"""
    response: dict[str, Any] = {
        "v": CONTRACT_VERSION,
        "ok": True,
        "result": result,
        "stdout": truncate_middle(stdout),
        "stderr": truncate_middle(stderr),
        "elapsed_ms": int(elapsed_ms),
    }
    if meta:
        response["meta"] = meta
    return validate_response(response)


def error_response(
    code: str,
    message: str,
    *,
    path: str | None = None,
    traceback: str | None = None,
    stdout: str = "",
    stderr: str = "",
    elapsed_ms: int = 0,
) -> dict[str, Any]:
    """构造失败响应；`code` 必须是 ERROR_CODES 之一。"""
    error: dict[str, Any] = {"code": code, "message": message}
    if path:
        error["path"] = path
    if traceback:
        error["traceback"] = traceback
    response: dict[str, Any] = {
        "v": CONTRACT_VERSION,
        "ok": False,
        "error": error,
        "stdout": truncate_middle(stdout),
        "stderr": truncate_middle(stderr),
        "elapsed_ms": int(elapsed_ms),
    }
    return validate_response(response)


def validate_response(response: Any) -> dict[str, Any]:
    """严格校验响应对象（ok=true 要 result/stdout/stderr/elapsed_ms；ok=false 要 error）。"""
    obj = _require_dict(response, "response")
    _check_keys(obj, RESPONSE_KEYS, "response")
    if "v" not in obj:
        _fail("响应缺少必填字段 v", "response.v")
    version = _require_int(obj["v"], "response.v", minimum=1)
    if version != CONTRACT_VERSION:
        _fail(f"契约版本不支持：{version}（本实现只支持 v={CONTRACT_VERSION}）", "response.v")
    if "ok" not in obj:
        _fail("响应缺少必填字段 ok", "response.ok")
    ok = _require_bool(obj["ok"], "response.ok")
    for key in ("stdout", "stderr"):
        if key not in obj:
            _fail(f"响应缺少必填字段 {key}", f"response.{key}")
        _require_str(obj[key], f"response.{key}", allow_empty=True)
    if "elapsed_ms" not in obj:
        _fail("响应缺少必填字段 elapsed_ms", "response.elapsed_ms")
    _require_int(obj["elapsed_ms"], "response.elapsed_ms", minimum=0)
    if ok:
        if "result" not in obj:
            _fail("成功响应缺少 result 字段（允许 null，但不能缺）", "response.result")
        if "error" in obj:
            _fail("成功响应不应含 error 字段", "response.error")
    else:
        if "error" not in obj:
            _fail("失败响应缺少 error 字段", "response.error")
        error = _require_dict(obj["error"], "response.error")
        _check_keys(error, ERROR_KEYS, "response.error")
        if "code" not in error:
            _fail("error 缺少 code", "response.error.code")
        code = _require_str(error["code"], "response.error.code")
        if code not in ERROR_CODES:
            _fail(f"未知 error.code {code!r}（允许：{', '.join(ERROR_CODES)}）", "response.error.code")
        if "message" not in error:
            _fail("error 缺少 message", "response.error.message")
        _require_str(error["message"], "response.error.message", allow_empty=True)
        if "traceback" in error:
            _require_str(error["traceback"], "response.error.traceback", allow_empty=True)
        if "path" in error:
            _require_str(error["path"], "response.error.path", allow_empty=False)
    if "meta" in obj:
        _require_dict(obj["meta"], "response.meta")
    return obj


def encode_response(response: Any) -> str:
    """响应对象 → 单行 JSON 文本（校验失败抛 ContractError）。"""
    text = _dumps(validate_response(response))
    _check_size(text, "response")
    return text


def decode_response(raw: str | bytes) -> dict[str, Any]:
    """单行 JSON 文本 → 校验后的响应对象。"""
    return validate_response(_loads(raw, "response"))
