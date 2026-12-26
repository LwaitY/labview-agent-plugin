"""给 LabVIEW System Exec 用的 Windows 命令行构造/解析（D-003 链路的关键一环）。

背景
----
LabVIEW 的 System Exec 把「命令行」字符串交给 Windows **CreateProcess** 执行（不是 shell），
所以参数必须满足 `CommandLineToArgvW` / CRT 的引号规则，而不是 cmd.exe 的 `^` 转义规则。
本模块实现：

- `quote_arg` / `build_from_argv` / `build_command`：把 argv 拼成合法命令行（超 8191 字符给 `USE_STDIN` 建议）；
- `parse_command`：按 CRT 规则拆回 argv，保证 `build → parse → build` **幂等**；
- `mode="cmd"`：仅在必须用 shell 内建命令时使用，`cmd /d /s /c "<inner>"`，并明确限制（`%` 不展开）。

术语
----
`USE_STDIN` = 命令行太长时的替代方案：LabVIEW 先用「Write to Text File」把请求 JSON 写成 UTF-8 文件，
再跑 `python script.py --request-file <path>`（runner/demo_ops 都支持）。
"""

from __future__ import annotations

import sys

#: Windows 命令行上限（CreateProcess 的 lpCommandLine 实际可用 32767，但 cmd.exe 与多数调用方按 8191 处理；
#: LabVIEW System Exec 实测行为待 G2 确认，这里保守取 8191）。
MAX_CMDLINE_LEN = 8191

_WS = " \t\n\v"
_SPECIAL = _WS + '"'
#: cmd 模式下的 shell 元字符（direct 模式下它们对 CreateProcess 无特殊含义，无需转义）。
SHELL_META = "&|<>^()"


class CommandLineError(Exception):
    """命令行构造错误；`code` ∈ {CMDLINE_TOO_LONG, UNSUPPORTED_CHAR}。"""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


def _needs_quoting(arg: str) -> bool:
    return arg == "" or any(ch in _SPECIAL for ch in arg)


def quote_arg(arg: str) -> str:
    """按 CRT 规则给单个参数加引号（处理 `"` 与结尾反斜杠）。"""
    if not isinstance(arg, str):
        raise TypeError(f"命令行参数必须是 str，实际 {type(arg).__name__}")
    if not _needs_quoting(arg):
        return arg
    # 规则：`"` 前补 2n+1 个反斜杠；参数结尾补 2n 个反斜杠再闭合引号。
    out: list[str] = ['"']
    backslashes = 0
    for ch in arg:
        if ch == "\\":
            backslashes += 1
            continue
        if ch == '"':
            out.append("\\" * (2 * backslashes + 1))
            out.append('"')
            backslashes = 0
            continue
        out.append("\\" * backslashes)
        out.append(ch)
        backslashes = 0
    out.append("\\" * (2 * backslashes))
    out.append('"')
    return "".join(out)


def build_from_argv(argv: list[str], *, mode: str = "direct") -> str:
    """argv → 命令行字符串。`mode="cmd"` 时包一层 `cmd /d /s /c`。"""
    if not argv:
        raise ValueError("argv 不能为空")
    inner = " ".join(quote_arg(str(arg)) for arg in argv)
    if mode == "direct":
        return inner
    if mode != "cmd":
        raise ValueError(f"未知 mode {mode!r}（可选 direct / cmd）")
    for arg in argv:
        if "%" in arg:
            raise CommandLineError(
                "UNSUPPORTED_CHAR",
                "cmd 模式下 % 会被环境变量展开；请改用 mode='direct' 或 --request-file",
            )
    return f'cmd /d /s /c "{inner}"'


def parse_command(command: str) -> list[str]:
    """按 CommandLineToArgvW 规则把命令行拆回 argv（本模块构造的命令行可 100% 还原）。"""
    if not isinstance(command, str):
        raise TypeError(f"命令行必须是 str，实际 {type(command).__name__}")
    args: list[str] = []
    i = 0
    n = len(command)
    while i < n:
        while i < n and command[i] in _WS:
            i += 1
        if i >= n:
            break
        current: list[str] = []
        in_quotes = False
        if command[i] == '"':
            in_quotes = True
            i += 1
        while i < n:
            ch = command[i]
            if ch == "\\":
                backslashes = 0
                while i < n and command[i] == "\\":
                    backslashes += 1
                    i += 1
                if i < n and command[i] == '"':
                    current.append("\\" * (backslashes // 2))
                    if backslashes % 2 == 1:
                        current.append('"')
                        i += 1
                    else:
                        in_quotes = not in_quotes
                        i += 1
                else:
                    current.append("\\" * backslashes)
                continue
            if ch == '"':
                in_quotes = not in_quotes
                i += 1
                continue
            if ch in _WS and not in_quotes:
                break
            current.append(ch)
            i += 1
        args.append("".join(current))
    return args


def python_argv(
    script: str,
    request_json: str,
    python_exe: str = "python",
    *,
    request_file: bool = False,
    utf8_mode: bool = True,
) -> list[str]:
    """构造 `[python, -X utf8, script, <json 或 --request-file <path>>]`。"""
    argv = [python_exe]
    if utf8_mode:
        argv.extend(["-X", "utf8"])
    argv.append(script)
    if request_file:
        argv.extend(["--request-file", request_json])
    else:
        argv.append(request_json)
    return argv


def build_command(
    script: str,
    request_json: str,
    python_exe: str = "python",
    *,
    request_file: bool = False,
    mode: str = "direct",
) -> str:
    """单行命令（可直接粘进 LabVIEW System Exec 的「命令行」）。

    超过 `MAX_CMDLINE_LEN` 抛 `CommandLineError(CMDLINE_TOO_LONG)`，提示改用 `--request-file`（USE_STDIN）。
    """
    command = build_from_argv(
        python_argv(script, request_json, python_exe, request_file=request_file), mode=mode
    )
    if len(command) > MAX_CMDLINE_LEN:
        raise CommandLineError(
            "CMDLINE_TOO_LONG",
            f"命令行 {len(command)} 字符 > {MAX_CMDLINE_LEN}（USE_STDIN：把请求写成 UTF-8 文件，"
            "用 --request-file <path>）",
        )
    return command


def build_command_report(
    script: str,
    request_json: str,
    python_exe: str = "python",
    *,
    request_file: bool = False,
    mode: str = "direct",
) -> dict:
    """不抛异常的版本：返回 `{ok, command, length, suggestion}`，供 CLI `emit-cmd --json`。"""
    try:
        command = build_command(
            script, request_json, python_exe, request_file=request_file, mode=mode
        )
    except CommandLineError as exc:
        return {"ok": False, "command": None, "length": None, "suggestion": exc.message, "code": exc.code}
    suggestion = ""
    if len(command) > MAX_CMDLINE_LEN // 2:
        suggestion = "接近 8191 上限：建议改用 --request-file（USE_STDIN）"
    return {"ok": True, "command": command, "length": len(command), "suggestion": suggestion}


def round_trip_ok(script: str, request_json: str, python_exe: str = "python") -> bool:
    """`build → parse → build` 是否幂等（测试/自检用）。"""
    command = build_command(script, request_json, python_exe)
    parsed = parse_command(command)
    return build_from_argv(parsed) == command


def current_platform_note() -> str:
    """给报告/自检用的一句话说明（非 Windows 上只做纯字符串运算，不调用系统）。"""
    return f"platform={sys.platform}；System Exec 只在 Windows 2009+ 的 LabVIEW 上使用本命令"
