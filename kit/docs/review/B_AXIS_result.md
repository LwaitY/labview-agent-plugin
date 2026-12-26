# B 轴离线 Kit 结果（task-16）

> 日期：2026-10-22 ｜ 执行者：tooling-scout ｜ 约束：全离线（未启动 LabVIEW / 未调 COM、VBS / 未联网 / 未装包 / 未 git 操作）
> 背景：D-003 定 B 轴 = LabVIEW **System Exec** 调 Python（不装 32 位解释器、不用 Python Node）。本任务先把 Python 侧契约、命令行、执行器、错误分类严格定义并测住，让 M4 造 `python.exec_capture` / `python.exec_json` 组件时只需填 VI 与 golden。

## 目录

1. [交付物](#1-交付物)
2. [契约 v1](#2-契约-v1)
3. [命令行构造与解析（cmdline）](#3-命令行构造与解析cmdline)
4. [执行器（runner）](#4-执行器runner)
5. [CLI 与退出码](#5-cli-与退出码)
6. [验收输出（实测）](#6-验收输出实测)
7. [组件端子草案：python.exec_capture / python.exec_json](#7-组件端子草案)
8. [LabVIEW System Exec 参数建议 + G2 待确认清单](#8-system-exec-参数建议)
9. [已知限制与风险](#9-已知限制与风险)
10. [文件清单与回归命令](#10-文件清单与回归命令)

## 1. 交付物

| 文件 | 行数 | 作用 |
| --- | ---: | --- |
| `tools\pybridge\__init__.py` | 19 | 包导出（contract / cmdline / runner / demo_ops） |
| `tools\pybridge\contract.py` | 324 | 契约 v1：请求/响应校验、编解码、错误码、截断、大小限制 |
| `tools\pybridge\cmdline.py` | 211 | Windows 命令行构造/解析（CRT 引号规则、8191 上限、`cmd` 模式、`--request-file`） |
| `tools\pybridge\runner.py` | 213 | 子进程执行：超时 + kill、强制 UTF-8、`BAD_JSON / TIMEOUT / NONZERO_EXIT` 分类 |
| `tools\pybridge\demo_ops.py` | 149 | 参考脚本（3 个 op：`add` / `read_text` / `stat_file`），给组件 `examples` 用 |
| `tools\pybridge_cli.py` | 474 | CLI：`run` / `emit-cmd` / `selftest`，GBK 安全输出与退出码映射 |
| `tests\L0\test_pybridge_contract.py` | 349 | L0 测试 55 例（契约 22 / cmdline 22 / runner 8 / CLI 3） |

全部只依赖 Python 标准库，**未引入任何第三方包**（含测试），因此在无 LabVIEW 的 CI 上可直接跑。

## 2. 契约 v1

请求与响应都是**单行 UTF-8 JSON**，通过 stdin/stdout 传输（与 LabVIEW 的 System Exec 字符串语义一致）。

### 请求

```json
{"v": 1, "op": "add", "args": {"a": 1, "b": 2}, "timeout_ms": 30000, "meta": {}}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `v` | int | 是 | 契约版本，当前只接受 `1` |
| `op` | str | 是 | 非空操作名；若脚本只有一个入口可用 `"main"` |
| `args` | object | 否 | 缺省 `{}`；类型错误报 `CONTRACT`，`path="request.args"` |
| `timeout_ms` | int > 0 | 否 | 缺省由 runner 的 30 000 ms / `PYBRIDGE_TIMEOUT_MS` 决定 |
| `meta` | object | 否 | 透传；未知字段一律拒绝（`path="request.<字段>"`） |

### 响应

```json
{"v": 1, "ok": true, "result": 3, "stdout": "", "stderr": "", "elapsed_ms": 202,
 "error": null, "meta": {"returncode": 0, "python": "D:\\...\\python.exe"}}
```

失败时 `ok=false`，`error = {code, message, path, traceback}`；`result` 为 `null`。

### 错误码全集（`ERROR_CODES`，可直接贴到组件 `error_code` 端子）

| code | 触发场景 | 建议组件端子映射 |
| --- | --- | --- |
| `TIMEOUT` | 执行超过 `timeout_ms`，已 kill 子进程 | `error_code=56`（待 G2 定号段） |
| `BAD_JSON` | stdout 不是合法契约响应 | 同上 |
| `NONZERO_EXIT` | 响应 `ok=true` 但进程退出码非 0 | 同上 |
| `MISSING_ARG` | 脚本内参数缺失/类型不符（含未知 `op`） | 同上，`path` 指到 `args.<名>` |
| `EXCEPTION` | 脚本抛异常（含脚本不存在、解释器启动失败） | 同上 |
| `TOO_LARGE` | 单行 JSON > 1 MiB（`MAX_JSON_BYTES`） | 同上 |
| `CONTRACT` | 版本/字段/类型不合法 | 同上 |

另有 cmdline 层两个错误码（不走契约）：`CMDLINE_TOO_LONG`（> 8191）、`UNSUPPORTED_CHAR`（`cmd` 模式含 `%`）。

### 限制与截断

- 单行 JSON 编解码均上限 **1 MiB**（`MAX_JSON_BYTES`）；传输超限时建议改用 `--request-file`（USE_STDIN）。
- `stdout` / `stderr` 各截断为 **头 4096 + 尾 4096** 字符，中间插 `…TRUNCATED n chars…`；避免 LabVIEW 字符串显示卡死。
- 编码约定：请求/响应 UTF-8（`ensure_ascii=False`，中文不转义）；子进程强制 `PYTHONIOENCODING=utf-8`、`PYTHONUTF8=1`、`PYTHONUNBUFFERED=1`。

## 3. 命令行构造与解析（cmdline）

关键判断：LabVIEW System Exec 把命令行字符串交给 **CreateProcess**，不是 shell，因此要遵循 `CommandLineToArgvW` / CRT 引号规则，而不是 cmd.exe 的 `^` 转义。

| 函数 | 说明 |
| --- | --- |
| `quote_arg(arg)` | 按 CRT 规则加引号：`"` 前补 `2n+1` 反斜杠，结尾补 `2n` 反斜杠再闭合 |
| `build_from_argv(argv, mode="direct")` | argv → 命令行；`mode="cmd"` 包 `cmd /d /s /c "…"` 并拒绝 `%` |
| `parse_command(command)` | 按 `CommandLineToArgvW` 拆回 argv |
| `python_argv(script, request_json, python_exe, request_file=False)` | `[python, -X utf8, script, <json 或 --request-file <path>>]` |
| `build_command(...)` | 单行命令；超 `MAX_CMDLINE_LEN=8191` 抛 `CMDLINE_TOO_LONG` + `USE_STDIN` 建议 |
| `build_command_report(...)` | 不抛异常版：`{ok, command, length, suggestion, code}`，供 `emit-cmd --json` |
| `round_trip_ok(...)` | `build → parse → build` 是否幂等（自检用） |

幂等性由 22 例参数化测试覆盖：空串、空格/制表符、内嵌 `"`、结尾反斜杠（`C:\my dir\`、`C:\`）、中文路径、`& | < > ^ % ( )` 等 shell 元字符、含换行的 JSON 转义值。

**长度策略**：8191 是保守取值（CreateProcess 的 `lpCommandLine` 实际上限 32767，但 cmd.exe 与多数调用方按 8191 处理；LabVIEW System Exec 的真实行为待 G2 确认）。超过建议 **USE_STDIN**：LabVIEW 先用「Write to Text File」写 UTF-8 请求文件，再执行 `python -X utf8 script.py --request-file <path>`。

## 4. 执行器（runner）

| 能力 | 实现 |
| --- | --- |
| 解释器解析 | `python_executable(explicit)`：显式参数 > 环境变量 `PYBRIDGE_PYTHON` > `sys.executable` |
| 超时与 kill | `Popen.communicate(timeout=…)` 超时 → `proc.kill()` → 再 `communicate(timeout=5)`；`TIMEOUT` 响应含 `pid` |
| 无窗口 | `creationflags=CREATE_NO_WINDOW`（非 Windows 为 0） |
| 强制 UTF-8 | `child_env()` 注入 `PYTHONIOENCODING/PYTHONUTF8/PYTHONUNBUFFERED` |
| 请求传输 | 请求 JSON 经 **stdin** 传入（`request_text + b"\n"`），不依赖命令行长度 |
| 默认超时 | `DEFAULT_TIMEOUT_MS = 30_000`；可被 `request.timeout_ms` / `PYBRIDGE_TIMEOUT_MS` 覆盖 |
| 能力快照 | `describe_device()` → `{platform, python, default_timeout_ms, create_no_window, utf8_forced}` |

错误分类顺序（避免把"脚本崩了"误报成"JSON 坏"）：

1. 请求不是合法契约 → `CONTRACT`（**不启动子进程**）
2. 脚本路径不存在 / 解释器起不来 → `EXCEPTION`（`path=script` / `python_exe`）
3. 超时 → `TIMEOUT`（先 kill）
4. stdout 解析失败 → `BAD_JSON`（附退出码与 stderr 尾部 800 字符提示）
5. 响应合法但退出码非 0 且 `ok=true` → `NONZERO_EXIT`
6. 其余：把 `returncode` / `python` 并入 `meta`，`elapsed_ms` 取实际耗时与子进程自报的较大者

## 5. CLI 与退出码

```text
python -X utf8 tools\pybridge_cli.py run       --script <py> --args '<json>' [--timeout-ms N] [--json]
python -X utf8 tools\pybridge_cli.py emit-cmd  --script <py> --args '<json>' [--mode direct|cmd] [--request-file PATH] [--json]
python -X utf8 tools\pybridge_cli.py selftest
```

| rc | 含义 |
| ---: | --- |
| 0 | 成功 |
| 2 | 用法错误（argparse） |
| 3 | 契约错误（`CONTRACT` / `MISSING_ARG` / `TOO_LARGE`） |
| 4 | `BAD_JSON` |
| 5 | `NONZERO_EXIT` |
| 6 | `TIMEOUT` |
| 7 | `EXCEPTION` |
| 8 | `CMDLINE_TOO_LONG` / `UNSUPPORTED_CHAR` |

退出码是**给 LabVIEW / CI 用的**；详细诊断看 stdout 的契约 JSON 与 stderr 的 `[pybridge]` 行。

## 6. 验收输出（实测）

`selftest`（21 例：契约 8 / cmdline 6 / runner 5 / demo 2）：

```text
[PASS] demo·read_text
PYBRIDGE_SELFTEST=PASS 21/21
rc=0
```

`run`（add 1+2）：

```json
{"v":1,"ok":true,"result":3,"stdout":"","stderr":"","elapsed_ms":202,
 "meta":{"returncode":0,"python":"D:\\labviewAI\\gen\\tmp\\.venv\\Scripts\\python.exe"}}
```

`run` 参数类型错误（rc=3）：

```json
{"v":1,"ok":false,"error":{"code":"MISSING_ARG","message":"参数 a 应为数值，实际 str","path":"args.a"},
 "stdout":"","stderr":"","elapsed_ms":172,"meta":{"returncode":0}}
```

`emit-cmd`（可直接粘进 System Exec）：

```text
python -X utf8 D:\labviewAI\tools\pybridge\demo_ops.py "{\"v\":1,\"op\":\"add\",\"args\":{\"a\":1,\"b\":2}}"
stderr: [pybridge] length=108 argv=5 round-trip=OK
```

`emit-cmd --request-file`（USE_STDIN 形态）：

```text
python -X utf8 D:\labviewAI\tools\pybridge\demo_ops.py --request-file gen/tmp/request.json
stderr: [pybridge] length=90 argv=6 round-trip=OK
        [pybridge] USE_STDIN：请先把请求写入 gen/tmp/request.json（UTF-8，单行）：{"v":1,"op":"add","args":{}}
```

超长请求（rc=8）：

```text
[pybridge] CMDLINE_TOO_LONG: 命令行 9106 字符 > 8191（USE_STDIN：把请求写成 UTF-8 文件，用 --request-file <path>）
```

测试与静态检查（`gen\tmp\.venv\Scripts\python.exe`，pytest 9.1.1 / ruff 0.17.1）：

```text
$ python -m pytest tests\L0\test_pybridge_contract.py -q
55 passed in 2.68s
$ python -m pytest -q                      # 全仓（含 M2 + task-12）
122 passed, 2 skipped in 4.50s
$ python -m ruff check tests tools gen\scripts\components.py
All checks passed!
```

## 7. 组件端子草案

### `python.exec_capture`（P0，返回原件）

| 端子 | dir | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | :---: | --- | --- |
| `python_exe` | in | 路径 | 否 | `""`（空=用 `python`） | 32 位 LV 里可指向 64 位 Python 的绝对路径 |
| `script` | in | 路径 | 是 | — | 目标 `.py` 绝对路径 |
| `args_json` | in | 字符串 | 否 | `"{}"` | 单行 JSON；组件内部包成 `{"v":1,"op":"main","args":…}` |
| `timeout_ms` | in | I32 | 否 | `30000` | 超时即 kill，返回 `TIMEOUT` |
| `stdout` | out | 字符串 | — | — | 截断后的 stdout（头尾各 4096） |
| `stderr` | out | 字符串 | — | — | 截断后的 stderr |
| `elapsed_ms` | out | I32 | — | — | 实际耗时 |
| `error_code` | out | I32 | — | `0` | 契约错误码到数字的映射表（G2 定号段） |
| `error_message` | out | 字符串 | — | `""` | 契约 `error.message` |

### `python.exec_json`（P0，返回解析后的结果）

在 `exec_capture` 基础上：

- 增加 `result_json`（out，字符串）：成功时为 `result` 的再序列化 JSON；失败时 `"null"`。
- 增加 `result_ok`（out，布尔）：契约 `ok`。
- 内部建议：LV 端直接用 **JSONtext/Unflatten From JSON** 解析 `stdout` 原串（契约本身是合法的 LV JSON），由组件统一处理 `ok=false` 的 `error` 对象，避免每个调用点各自解析。
- golden 测试思路：`examples` 里放 `{"op":"add","args":{"a":1,"b":2}}` → 期望 `result=3`；`{"op":"stat_file"…}` 断言文件大小；失败样例断言 `error_code` 非 0 且 `error_message` 含 `args.`。

## 8. System Exec 参数建议

System Exec（`system exec.vi`，位于 `vi.lib\platform\system.vi`）的可配项与建议（**全部待 G2 用真机确认**）：

| 项 | 建议 | 理由 / 待确认点 |
| --- | --- | --- |
| 命令行 | `python -X utf8 <script> <json>` 或 `--request-file <path>` | 引号按 CRT 规则；`-X utf8` 保证中文不乱码 |
| 工作目录（`cwd`） | 显式设为脚本目录或 `D:\labviewAI` | System Exec 默认继承 LV 的工作目录，不可靠 |
| 等待完成（`wait until completion`） | **开启**，超时由组件层控制 | 不等待会拿到空 stdout；等待时长受 LV 超时限制影响 |
| 超时 | 组件 `timeout_ms` 120 s 内，LV 侧另设兜底 | 契约 `TIMEOUT` 只能覆盖 Python 侧；LV 侧 System Exec 的真实超时行为待测 |
| stdout 还是 stderr | **两者都读**：stdout 解析契约，stderr 只做日志 | `BAD_JSON` 时 stderr 是唯一诊断来源 |
| 中文乱码对策 | `-X utf8` + `PYTHONIOENCODING=utf-8`（组件可在 `env` 里设） | System Exec 默认代码页 936；`x86` LV 调 64 位 python 时管道编码仍需实测 |
| 返回值 | 忽略 System Exec 的进程码，以 stdout 契约 JSON 为准 | CLI 的 rc 仅辅助诊断（LabVIEW 侧拿不到更细的进程码） |
| stdin | 不依赖（请求走 argv 或 `--request-file`） | System Exec 无法写 stdin，故契约的 stdin 通道只用于 Python↔Python/测试 |

### G2 才能确认的清单

- [ ] System Exec 的命令行长度上限实际是 8191 还是 32767（影响是否必须 USE_STDIN）
- [ ] 超时参数是否真的 kill 子进程；kill 后是否残留 `python.exe`
- [ ] stdout/stderr 在中文/emoji 下经 936 代码页是否仍能被 LV 正确还原
- [ ] 32 位 LV 调 64 位 Python 的 `CreateProcess` 是否受 WOW64 重定向影响
- [ ] 契约错误码 → LV `error_code` 的数字号段（`python.exec_*` 组件专用段）
- [ ] System Exec 返回的 `exit code` 是否等于 `python` 进程退出码

## 9. 已知限制与风险

- **kill 只杀直接子进程**：Windows 无进程组，若脚本再 spawn 子进程会残留；M4 可考虑 `taskkill /T`（需 G2 验证）。已在 `runner.py` 注释与测试 `test_runner_timeout_kills_child` 中记录。
- **8191 是保守上限**：真实 System Exec 上限待 G2；`build_command_report` 在 > 4095 时即给 `USE_STDIN` 建议。
- **契约层不校验业务语义**：`op` 是否存在、参数类型由目标脚本负责（`demo_ops` 演示了校验方式，返回 `MISSING_ARG` + `path`）。
- **`cmd` 模式是逃生舱**：仅当需要 shell 内建命令时用；`%` 会被环境变量展开，已显式拒绝。
- **未验证项**：真机 System Exec 行为、32/64 位混合、中文编码、超时 kill 语义（见上节清单）。
- **跨平台**：契约与 cmdline 是纯字符串逻辑，非 Windows 也能测；`CREATE_NO_WINDOW` 为非 Windows 时为 0，不影响 CI（CI 跑 Windows）。

## 10. 文件清单与回归命令

新增（本任务）：

```text
tools\pybridge\__init__.py
tools\pybridge\contract.py
tools\pybridge\cmdline.py
tools\pybridge\runner.py
tools\pybridge\demo_ops.py
tools\pybridge_cli.py
tests\L0\test_pybridge_contract.py
docs\review\B_AXIS_result.md（本文件）
```

未改动：`gen\`、`components\`、`.gitignore`、M2 既有测试与配置。

回归命令（离线，不需要 LabVIEW）：

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
& $py -X utf8 tools\pybridge_cli.py selftest
& $py -m pytest tests\L0\test_pybridge_contract.py -q
& $py -m pytest -q
& $py -m ruff check tests tools gen\scripts\components.py
```

M4-a 交接：本 Kit 已是 `python.exec_capture` / `python.exec_json` 的**完整离线实现**；G2 后只需（1）用 registry 的 `examples` 造 golden VI；（2）按第 8 节清单确认 System Exec 参数；（3）在 `components\registry.json` 里把两个组件的 `verified` 置 `true`、填 `golden`。
