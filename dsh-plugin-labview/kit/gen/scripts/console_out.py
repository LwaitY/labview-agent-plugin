#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""console_out — 统一控制台输出（幂等、不抛异常）

背景：本机 chcp=936、Python sys.stdout.encoding=gbk，而仓库日志/用例描述里有
`² ¬ → ≤` 等非 GBK 字符。`print()` 遇到这类字符会抛 UnicodeEncodeError 并让
脚本在"打印进度"这一步直接中止（真实复现：`python gen\\scripts\\batch_run.py list`
在第 7 个用例的 `sqrt(A²+B²)+C·D` 描述处崩溃，exit 1）。

本模块只做一件事：在进程启动早期把 stdout/stderr 调整成"写得出去"的状态。
策略（按优先级）：
  1) 重定向/管道输出 → 直接切 utf-8 + errors='backslashreplace'（落盘日志是干净的 UTF-8）
  2) 真控制台 → 先尝试 SetConsoleOutputCP(65001)；成功则用 utf-8（显示正常）
     失败则保留原编码，仅把 errors 改为 'backslashreplace'（字符降级为 \\xb2，不再崩）
  3) 任何一步失败都静默跳过：绝不因为"输出美化"把业务流程弄挂

用法（入口脚本最小侵入，2 行）：
    try:
        import console_out
        console_out.configure()
    except Exception:  # noqa: BLE001
        pass

注意：configure() 幂等；重复调用返回首次的结果。
"""
from __future__ import annotations

import sys

_APPLIED = False
_REPORT = {"configured": False, "streams": {}, "console_cp": None, "notes": []}

_CP_UTF8 = 65001
_ERRORS = "backslashreplace"


def _is_tty(stream):
    try:
        return bool(stream is not None and stream.isatty())
    except Exception:
        return False


def _kernel32():
    import ctypes

    return ctypes.windll.kernel32


def get_console_cp():
    """当前控制台输出代码页；无控制台时返回 None"""
    try:
        return int(_kernel32().GetConsoleOutputCP())
    except Exception:
        return None


def set_console_cp(cp):
    """切控制台代码页（输出+输入）；失败返回 False，绝不抛异常"""
    try:
        k = _kernel32()
        ok_out = bool(k.SetConsoleOutputCP(cp))
        ok_in = bool(k.SetConsoleInputCP(cp))
        return ok_out and ok_in
    except Exception:
        return False


def _reconfigure(stream, encoding, errors):
    """给 TextIOWrapper 换编码/错误策略；不支持 reconfigure 的流返回 False"""
    if stream is None or not hasattr(stream, "reconfigure"):
        return False
    try:
        if encoding:
            stream.reconfigure(encoding=encoding, errors=errors)
        else:
            stream.reconfigure(errors=errors)
        return True
    except Exception:
        # 退一步：只改错误策略（保留原编码也不至于崩）
        try:
            stream.reconfigure(errors=errors)
            return True
        except Exception:
            return False


def configure(force_utf8=None, set_cp=True):
    """把 stdout/stderr 调成可安全输出的状态。幂等、不抛异常，返回 dict 报告。

    force_utf8: None=自动（管道→utf8；控制台看 CP 能否切 65001）
                True=强制 utf-8；False=保留原编码只改 errors
    set_cp:     真控制台时是否尝试切 CP65001
    """
    global _APPLIED, _REPORT
    if _APPLIED:
        return dict(_REPORT)
    try:
        cp0 = get_console_cp()
        _REPORT["console_cp"] = cp0
        tty = _is_tty(sys.stdout)
        cp_ok = False
        if tty and set_cp:
            cp_ok = set_console_cp(_CP_UTF8)
            if cp_ok:
                _REPORT["console_cp"] = get_console_cp()

        if force_utf8 is None:
            want_utf8 = (not tty) or cp_ok          # 管道：utf8；控制台：看 CP 是否切成
        else:
            want_utf8 = bool(force_utf8)

        for stream, name in ((sys.stdout, "stdout"), (sys.stderr, "stderr")):
            enc0 = getattr(stream, "encoding", None)
            enc = "utf-8" if want_utf8 else enc0
            ok = _reconfigure(stream, enc, _ERRORS)
            _REPORT["streams"][name] = {
                "ok": ok,
                "encoding_before": enc0,
                "encoding_after": getattr(stream, "encoding", None),
                "errors_after": getattr(stream, "errors", None),
                "isatty": _is_tty(stream),
            }
        if tty and not cp_ok:
            _REPORT["notes"].append(
                "控制台代码页未能切到 65001，保留原编码并用 backslashreplace 降级")
        _REPORT["configured"] = any(v["ok"] for v in _REPORT["streams"].values())
    except Exception as exc:  # noqa: BLE001
        _REPORT["notes"].append("configure() 内部异常已忽略: %r" % (exc,))
        _REPORT["configured"] = False
    _APPLIED = True
    return dict(_REPORT)


def safe_write(stream, text):
    """写一段文本，任何编码/IO 错误都吞掉（供日志兜底用）"""
    try:
        stream.write(text)
        stream.flush()
        return True
    except Exception:
        return False
