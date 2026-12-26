"""SCPI 命令层：构造、响应解析、IEEE-488.2 块分帧与读数统计（纯标准库、无 I/O）。

这是 A 轴（真实仪器 / 假仪器）共用的"命令层"：所有函数都是纯函数，不发网络、不碰文件，
所以可以离线单测，也可以同时被 ``sim_server`` 与未来的真机驱动复用。

- :func:`build`：把结构化参数渲染成 SCPI 命令，并做白名单校验（未知命令、未知参数、
  取值越界、缺必需参数都抛 :class:`ScpiError`）；
- :func:`parse_float_list`：解析 ``"1.0,2.0"`` / ``"1.0;2.0"`` / 科学计数法；空字段、
  非数字、``nan``/``inf`` 一律报错（宁可拒绝也不把脏数据算进统计）；
- :func:`to_csv`：读数行 → CSV 文本（``\\n`` 行结束，写文件组件直接可用）；
- :func:`encode_block` / :func:`decode_block` / :func:`ascii_limit`：IEEE-488.2
  *definite-length* 块分帧 ``#<位数n><长度n位><载荷>``，``decode_block`` 支持不完整缓冲
  （返回还需多少字节），供流式读使用；
- :func:`summary`：``n/mean/std/min/max``（样本标准差，n<2 时 std=0.0）。

约定（与 docs/review/A_AXIS_result.md 一致）：
- 命令大小写不敏感，统一转大写；不带前导 ``:`` 的命令按绝对命令补 ``:``；
- ``*`` 开头的是 IEEE-488.2 公共命令，不再补 ``:``；
- ``channel`` 渲染为 SCPI-99 的通道列表语法 ``(@n)``；
- ``unit`` 仅用于合法性校验，**不**拼进命令后缀（多数 DMM 的量程用基本单位数值）。
"""

from __future__ import annotations

import csv
import io
import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

DEFAULT_LIMIT = 1024
"""``ascii_limit`` 的默认分片字节数（沿用仓库里 ASCII 读数的习惯上限）。"""


class ScpiError(ValueError):
    """SCPI 命令/参数不合法。"""


class ScpiParseError(ScpiError):
    """仪器响应无法解析。"""


class BlockError(ScpiError):
    """IEEE-488.2 块前缀或长度字段非法。"""


@dataclass(frozen=True)
class Param:
    """一个命令参数的元数据。"""

    name: str
    kind: str
    required: bool = False


@dataclass(frozen=True)
class _Spec:
    """命令白名单条目：允许的参数名 + 渲染函数。"""

    params: tuple[str, ...]
    render: Callable[[Mapping[str, Any]], list[str]]


TRIGGERS = ("IMM", "BUS", "EXT", "INT", "TIM")
UNITS = ("V", "mV", "A", "mA")

_CHANNEL = Param("channel", "channel")
_RANGE = Param("range", "range")
_UNIT = Param("unit", "unit")
_AUTO = Param("auto", "auto")
_SOURCE = Param("source", "trigger", required=True)


def _as_int(value: Any, what: str) -> int:
    if isinstance(value, bool):
        raise ScpiError(f"{what} 需要整数，得到布尔值 {value!r}")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ScpiError(f"{what} 需要整数，得到 {value!r}") from None
    if isinstance(value, float) and not value.is_integer():
        raise ScpiError(f"{what} 需要整数，得到 {value!r}")
    return number


def _as_float(value: Any, what: str) -> float:
    if isinstance(value, bool):
        raise ScpiError(f"{what} 需要数值，得到布尔值 {value!r}")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ScpiError(f"{what} 需要数值，得到 {value!r}") from None
    if not math.isfinite(number):
        raise ScpiError(f"{what} 需要有限数值，得到 {value!r}")
    return number


def _channel(value: Any) -> str:
    number = _as_int(value, "channel")
    if not 1 <= number <= 99:
        raise ScpiError(f"channel 超出 1..99：{number}")
    return f"(@{number})"


def _range(value: Any) -> str:
    number = _as_float(value, "range")
    if number <= 0.0:
        raise ScpiError(f"range 必须为正数：{number:g}")
    if number > 1e12:
        raise ScpiError(f"range 过大（>1e12）：{number:g}")
    return f"{number:g}"


def _unit(value: Any) -> str:
    text = str(value).strip()
    found = {unit for unit in UNITS if unit.lower() == text.lower()}
    if not found:
        raise ScpiError(f"unit 只支持 {', '.join(UNITS)}，得到 {value!r}")
    return found.pop()


def _r_none(_params: Mapping[str, Any]) -> list[str]:
    return []


def _r_channel(params: Mapping[str, Any]) -> list[str]:
    if params.get("channel") is None:
        return []
    return [_channel(params["channel"])]


def _r_conf(params: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    if params.get("range") is not None:
        out.append(_range(params["range"]))
    if params.get("unit") is not None:
        out.append(_unit(params["unit"]))
    return out


def _r_sens_range(params: Mapping[str, Any]) -> list[str]:
    auto = params.get("auto")
    if isinstance(auto, bool) and auto:
        if params.get("range") is not None:
            raise ScpiError(":SENS:VOLT:DC:RANG 的 auto=True 与 range 不能同时给")
        return ["AUTO"]
    if params.get("range") is None:
        raise ScpiError(":SENS:VOLT:DC:RANG 需要 range，或 auto=True")
    return [_range(params["range"])]


def _r_trigger(params: Mapping[str, Any]) -> list[str]:
    text = str(params["source"]).strip().upper()
    if text not in TRIGGERS:
        raise ScpiError(f"source 只支持 {', '.join(TRIGGERS)}，得到 {params['source']!r}")
    return [text]


_SPECS: dict[str, _Spec] = {
    "*IDN?": _Spec((), _r_none),
    "*RST": _Spec((), _r_none),
    "*CLS": _Spec((), _r_none),
    ":MEAS:VOLT:DC?": _Spec((_CHANNEL.name,), _r_channel),
    ":MEAS:VOLT:AC?": _Spec((_CHANNEL.name,), _r_channel),
    ":MEAS:CURR:DC?": _Spec((_CHANNEL.name,), _r_channel),
    ":READ?": _Spec((_CHANNEL.name,), _r_channel),
    ":CONF:VOLT:DC": _Spec((_RANGE.name, _UNIT.name), _r_conf),
    ":SENS:VOLT:DC:RANG": _Spec((_RANGE.name, _AUTO.name), _r_sens_range),
    ":SENS:VOLT:DC:RANG?": _Spec((), _r_none),
    ":TRIG:SOUR": _Spec((_SOURCE.name,), _r_trigger),
    ":TRIG:SOUR?": _Spec((), _r_none),
    ":SYST:ERR?": _Spec((), _r_none),
}


def known_commands() -> tuple[str, ...]:
    """返回白名单里的全部命令（排序后，便于报错信息与文档引用）。"""
    return tuple(sorted(_SPECS))


def _normalize_head(command: str) -> str:
    if not isinstance(command, str):
        raise ScpiError(f"命令必须是字符串，得到 {type(command).__name__}")
    head = command.strip().upper()
    if not head:
        raise ScpiError("命令为空")
    if head.startswith("*"):
        return head
    if not head.startswith(":"):
        return f":{head}"
    return head


def build(command: str, **params: Any) -> str:
    """把结构化参数渲染成 SCPI 命令（带白名单校验）。

    >>> build(":MEAS:VOLT:DC?", channel=1)
    ':MEAS:VOLT:DC? (@1)'
    >>> build(":TRIG:SOUR", source="imm")
    ':TRIG:SOUR IMM'
    """
    head = _normalize_head(command)
    spec = _SPECS.get(head)
    if spec is None:
        raise ScpiError(
            f"不支持的命令 {head!r}；已知命令：{', '.join(known_commands())}"
        )
    unknown = sorted(set(params) - set(spec.params))
    if unknown:
        allowed = ", ".join(spec.params) if spec.params else "无"
        raise ScpiError(
            f"命令 {head} 不支持参数 {', '.join(unknown)}（支持：{allowed}）"
        )
    for name in spec.params:
        meta = _PARAM_META[name]
        if meta.required and params.get(name) is None:
            raise ScpiError(f"命令 {head} 缺少必需参数 {name!r}")
    tokens = [head, *spec.render(params)]
    return " ".join(tokens)


_PARAM_META: dict[str, Param] = {
    p.name: p for p in (_CHANNEL, _RANGE, _UNIT, _AUTO, _SOURCE)
}


def parse_float_list(
    response: str, separators: Sequence[str] = (",", ";")
) -> list[float]:
    """解析仪器返回的数值列表（逗号/分号/空白分隔，支持科学计数法）。"""
    if response is None:
        raise ScpiParseError("响应为 None")
    text = str(response).strip()
    if not text:
        raise ScpiParseError("响应为空字符串")
    body = text
    for separator in separators:
        body = body.replace(separator, ",")
    values: list[float] = []
    for index, fragment in enumerate(body.split(","), 1):
        item = fragment.strip()
        if not item:
            raise ScpiParseError(f"响应第 {index} 个字段为空（原文 {text!r}）")
        try:
            value = float(item)
        except ValueError:
            raise ScpiParseError(
                f"响应第 {index} 个字段不是数字：{item!r}（原文 {text!r}）"
            ) from None
        if not math.isfinite(value):
            raise ScpiParseError(f"响应第 {index} 个字段不是有限数值：{item!r}")
        values.append(value)
    return values


def to_csv(
    rows: Iterable[Mapping[str, Any] | Sequence[Any]],
    headers: Sequence[str] | None = None,
    *,
    lineterminator: str = "\n",
) -> str:
    """把读数行转成 CSV 文本；``rows`` 可为 dict 行或序列行。"""
    materialised = list(rows)
    if headers is None:
        if not materialised:
            raise ScpiError("to_csv 需要 headers 或至少一行数据")
        first = materialised[0]
        if isinstance(first, Mapping):
            headers = list(first.keys())
        else:
            headers = []
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator=lineterminator)
    if headers:
        writer.writerow(list(headers))
    for row in materialised:
        if isinstance(row, Mapping):
            writer.writerow([row.get(name, "") for name in headers])
        else:
            writer.writerow(list(row))
    return text.getvalue()


def summary(values: Iterable[float]) -> dict[str, float | int | None]:
    """读数统计：``n/mean/std/min/max``（样本标准差，n<2 时 std=0.0）。"""
    data = [float(value) for value in values]
    count = len(data)
    if count == 0:
        return {"n": 0, "mean": None, "std": None, "min": None, "max": None}
    return {
        "n": count,
        "mean": statistics.fmean(data),
        "std": statistics.stdev(data) if count > 1 else 0.0,
        "min": min(data),
        "max": max(data),
    }


def encode_block(payload: bytes | bytearray | str, encoding: str = "ascii") -> bytes:
    """把载荷编码成 IEEE-488.2 definite-length 块。"""
    if isinstance(payload, str):
        try:
            data = payload.encode(encoding)
        except UnicodeEncodeError as exc:
            raise BlockError(f"载荷无法用 {encoding} 编码：{exc}") from None
    else:
        data = bytes(payload)
    digits = str(len(data))
    if len(digits) > 9:
        raise BlockError(
            f"载荷 {len(data)} 字节的十进制位数 {len(digits)} 超过 IEEE-488.2 上限 9"
        )
    return b"#" + str(len(digits)).encode("ascii") + digits.encode("ascii") + data


def decode_block(buffer: bytes | bytearray) -> dict[str, Any]:
    """解码块的前缀，**容忍不完整缓冲**。

    返回 ``{"ok", "needed", "consumed", "payload"}``：
    - ``ok`` 为假时 ``needed`` 是完整帧的**总字节数**（已收到多少由长度差可得）；
    - ``ok`` 为真时 ``consumed == needed``，``payload`` 是载荷。
    """
    data = bytes(buffer)
    if not data:
        return {"ok": False, "needed": 1, "consumed": 0, "payload": b""}
    if data[0:1] != b"#":
        raise BlockError(f"块前缀应为 b'#'，实际 {data[0:1]!r}")
    if len(data) < 2:
        return {"ok": False, "needed": 2, "consumed": 0, "payload": b""}
    if data[1:2] == b"0":
        raise BlockError("不支持 indefinite-length 块（前缀 #0）")
    if not data[1:2].isdigit():
        raise BlockError(f"块长度位数非法：{data[1:2]!r}")
    digit_count = int(data[1:2])
    head_len = 2 + digit_count
    if len(data) < head_len:
        return {"ok": False, "needed": head_len, "consumed": 0, "payload": b""}
    digits = data[2:head_len]
    if not digits.isdigit():
        raise BlockError(f"块长度字段非法：{digits!r}")
    total = head_len + int(digits)
    if len(data) < total:
        return {"ok": False, "needed": total, "consumed": 0, "payload": b""}
    return {"ok": True, "needed": total, "consumed": total, "payload": data[head_len:total]}


def ascii_limit(
    payload: bytes | bytearray | str, limit: int = DEFAULT_LIMIT
) -> list[bytes]:
    """把 ASCII 载荷切成 ``limit`` 字节的块（造块/分帧前的准备步骤）。"""
    if limit < 1:
        raise ScpiError(f"limit 必须 >=1，得到 {limit}")
    if isinstance(payload, str):
        try:
            data = payload.encode("ascii")
        except UnicodeEncodeError as exc:
            raise ScpiError(f"ascii_limit 只接受 ASCII 载荷：{exc}") from None
    else:
        data = bytes(payload)
        try:
            data.decode("ascii")
        except UnicodeDecodeError as exc:
            raise ScpiError(f"ascii_limit 只接受 ASCII 载荷：{exc}") from None
    return [data[offset : offset + limit] for offset in range(0, len(data), limit)]


__all__ = [
    "DEFAULT_LIMIT",
    "TRIGGERS",
    "UNITS",
    "BlockError",
    "Param",
    "ScpiError",
    "ScpiParseError",
    "ascii_limit",
    "build",
    "decode_block",
    "encode_block",
    "known_commands",
    "parse_float_list",
    "summary",
    "to_csv",
]
