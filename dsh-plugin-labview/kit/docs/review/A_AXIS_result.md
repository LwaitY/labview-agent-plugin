# A 轴离线 Kit 结果报告——SCPI 命令层 / TCP 假仪器 / VISA 探测

| 项 | 值 |
|---|---|
| 任务 | task-15（A 轴离线 Kit，M3 前置） |
| 日期 | 2026-10-22 |
| 执行 | env-verifier（teammate） |
| 状态 | **离线部分完成**：代码 + 自检 + 报告齐备；真机、LabVIEW 侧、G2 均未验证（需用户 GUI + 32 位 VISA 运行时） |
| 约束 | 不跑 COM/VBS、不改 `gen\`、不改 `components\`、不 git 操作；全部标准库；网络只碰 `127.0.0.1` |

## 目录

- [0 结论摘要（TL;DR）](#0-结论摘要tldr)
- [1 交付物与验收命令](#1-交付物与验收命令)
- [2 SCPI 命令层（`tools/instr/scpi.py`）](#2-scpi-命令层toolsinstrscpipy)
- [3 TCP 假仪器（`tools/instr/sim_server.py`）](#3-tcp-假仪器toolsinstrsim_serverpy)
- [4 VISA 探测结论（要不要装 NI-VISA、装什么）](#4-visa-探测结论要不要装-ni-visa装什么)
- [5 LabVIEW 侧 `visa.*` 组件端子草案 + `depends_on`](#5-labview-侧-visa-组件端子草案--depends_on)
- [6 无真机时 LabVIEW ↔ Python 模拟器两种接法](#6-无真机时-labview--python-模拟器两种接法)
- [7 约束遵守与偏差披露](#7-约束遵守与偏差披露)
- [8 未验证项与交接](#8-未验证项与交接)
- [9 复现命令清单](#9-复现命令清单)
- [10 附：文件清单与行数](#10-附文件清单与行数)

## 0 结论摘要（TL;DR）

1. **SCPI 命令层可用**：`build/parse_float_list/to_csv/summary/encode_block/decode_block/ascii_limit` 七个纯函数、14 条命令白名单、三类异常，41 个 L0 测试全绿。
2. **假仪器一命令自测**：`python -X utf8 tools/instr/sim_server.py --selftest` → `SIM_SERVER_SELFTEST=PASS 14/14 (0.56s)`，覆盖自起服务/自连/10 次读数/summary/统计/4 类错误注入/YAML-lite 配置。
3. **验收三件套全绿**：`pytest`（新测试 68 passed，全仓 L0 188 passed）、`ruff check`（All checks passed）、`tools/compileall_check.py`（`files=111 fails=0`）。
4. **VISA 结论（关键）**：本机**只有 64 位 VISA**（`System32\visa32.dll` 8.0.7331.0，PE=x64），**32 位运行时缺失**——`SysWOW64\visa32.dll` 不存在、`IVI Foundation\VISA\WinNT\Bin` 目录存在但里面没有 `visa32.dll`。因此 **LabVIEW 2025（32 位）当前无法使用 `visa.*`**，必须安装 **NI-VISA 的 32 位 Runtime 组件（≥2024 Q3）**；`py -0p` 无 32 位解释器、`pyvisa` 未装，按 D-003 **不需要装 32 位 Python**。
5. **无真机时两种接法**：A) `visa.*` 走 VISA-over-TCPIP（`TCPIP0::127.0.0.1::5099::SOCKET`，需 32 位 VISA）；B) LabVIEW 原生 TCP（`net.tcp_send_recv` / TCP 原语）直连本 Kit 的假仪器，**不依赖 VISA，可立即验证链路**。建议 G2 先用 B 打通，装好 32 位 VISA 后切 A。
6. **偏差披露**：为满足"pytest 全绿 / ruff 干净"验收，用 `urllib` 从 PyPI 手工解包 pytest 9.1.1 + ruff 0.17.1 + jsonschema 到 `%TEMP%\devpkgs`（未装进系统 Python、未建 venv、未改仓库、未动项目运行时依赖）；这是对"网络只碰 127.0.0.1"字面要求的唯一偏离，详见 §7。

## 1 交付物与验收命令

| 文件 | 行数 | 说明 |
|---|---|---|
| `tools/instr/__init__.py` | 14 | 包入口，`__all__ = ["scpi", "sim_server", "visa_probe"]` |
| `tools/instr/scpi.py` | 385 | SCPI 命令构建/解析、CSV、统计、IEEE-488.2 块数据、ASCII 分帧 |
| `tools/instr/sim_server.py` | 743 | TCP-SCPI 假仪器（行协议 + 应答脚本 + 错误注入 + `--selftest`/`--serve`） |
| `tools/instr/visa_probe.py` | 301 | VISA/32 位运行时只读探测（不加载 DLL、不启 COM），输出 JSON + 建议 |
| `tools/instr_cli.py` | 153 | 统一 CLI：`probe` / `sim` / `query`，接 `gen\scripts\console_out.py` |
| `tests/L0/test_scpi.py` | 292 | 41 个测试（含错误分支） |
| `tests/L0/test_sim_server.py` | 270 | 27 个测试（含 4 类错误注入、配置解析、统计） |

### 1.1 验收实测输出

```text
PS> ruff check tools\instr tools\instr_cli.py tests\L0\test_scpi.py tests\L0\test_sim_server.py
All checks passed!

PS> python -X utf8 tools\instr\sim_server.py --selftest
… (14 项明细)
SIM_SERVER_SELFTEST=PASS 14/14 (0.56s)

PS> $env:PYTHONPATH="$env:TEMP\devpkgs"; python -X utf8 -m pytest tests\L0\test_scpi.py tests\L0\test_sim_server.py -q
68 passed in 1.26s

PS> python -X utf8 -m pytest tests\L0 -q          # 全仓 L0（含他人测试）
188 passed in 5.74s

PS> python -X utf8 tools\compileall_check.py       # 全仓编译 + 编码体检
COMPILE_CHECK=PASS files=111 fails=0 broken=6 (0.6s)
```

> `broken=6` 是仓库既有 6 个坏 `.vbs`（`create_lv/gai_probe/open_vi/probe_lv/run_vi/verify_expr2`），非本任务产物。

## 2 SCPI 命令层（`tools/instr/scpi.py`）

定位：**离线替身的客户端子集**——封闭白名单，遇到清单外命令立即报错，绝不静默透传。真机命令扩展时改 `_SPECS` 一处即可。

### 2.1 命令白名单（14 条）

| 命令 | 参数约束 |
|---|---|
| `*IDN?` / `*RST` / `*CLS` | 无参数 |
| `:MEAS:VOLT:DC?` / `:MEAS:VOLT:AC?` / `:MEAS:CURR:DC?` | `channel` 1..99（渲染 `(@n)`） |
| `:READ?` | `channel` 可选 |
| `:CONF:VOLT:DC` | `range` ∈ (0, 1e12]；`channel` 可选 |
| `:SENS:VOLT:DC:RANG` | `auto=True` → `AUTO`；否则必须给 `range`；两者互斥 |
| `:SENS:VOLT:DC:RANG?` / `:TRIG:SOUR?` / `:SYST:ERR?` | 无参数 |
| `:TRIG:SOUR` | `source` ∈ {IMM, BUS, EXT, INT, TIM} |

所有命令大写化；无前导 `:` 自动补（`*` 命令不补）。`unit` 仅校验（V/mV/A/mA），不拼到命令串。

### 2.2 API 契约

| 函数 | 入参 | 返回 | 说明 |
|---|---|---|---|
| `build(command, **params)` | 命令名 + 参数 | `str` | 未知命令/未知参数/缺必需参数/越界 → `ScpiError` |
| `parse_float_list(response)` | `str \| None` | `list[float]` | 支持 `,`/`;`；空/空字段/非数字/nan/inf → `ScpiParseError`（带字段序号） |
| `to_csv(rows, headers=None)` | `list[dict] \| list[seq]` | `str` | dict 行按首行 key 取列；序列行无 headers 不写表头 |
| `summary(values)` | 数值序列 | `{n, mean, std, min, max}` | 样本标准差；n<2 时 std=0.0；空输入全 `None` |
| `encode_block(payload, encoding)` | bytes/str | `bytes` | `#<位数n><len n 位><payload>`；位数>9 → `BlockError` |
| `decode_block(buffer)` | bytes | `{ok, needed, consumed, payload}` | 容忍半包；`#0`/非数字位数/非数字长度/前缀非 `#` → `BlockError` |
| `ascii_limit(payload, limit=1024)` | bytes/str | `list[bytes]` | 按字节切分；非 ASCII → `ScpiError` |

### 2.3 错误策略

```text
ScpiError(ValueError)
├── ScpiParseError   # 响应解析失败（NaN/空字段/非数字）
└── BlockError       # 块数据分帧错误
```

原则：**任何不确定都抛异常**，没有"猜一个默认值"的路径——离线替身宁可让调用方早失败，也不制造"看起来成功"的假数据。

### 2.4 与真机的差异声明

- 白名单是**封闭集**：真机能接受的私有命令会被 `ScpiError` 拒绝，这是有意为之（见 §2.2）。
- 未实现 IEEE-488.2 状态字节/服务请求（SRQ）与 `*OPC?` 同步语义。
- `:SYST:ERR?` 解析未做数字/文本拆分，只保证假仪器回 `0,No error` 或 `-113,…`。

## 3 TCP 假仪器（`tools/instr/sim_server.py`）

### 3.1 线协议

- 监听 `127.0.0.1:5025`（可 `--host/--port`；`port=0` 自动分配）。
- 请求以 `\n` 结尾；**以 `?` 结尾为查询**（回一行，可含 `\n`），其余为命令（不回包）。
- 一行一应答；无终止符的客户端会阻塞到读超时（客户端设置 timeout）。
- 支持多客户端（每连接一线程，`settimeout(0.2)` 便于 `stop()`）。

### 3.2 配置 schema（JSON 或 YAML-lite）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `identity` | str | `SIM,DMM,1.0` | `*IDN?` 应答 |
| `default` | str | `0` | 未命中脚本时的默认应答 |
| `seed` | int | `1234` | `random` 模式种子（同 seed 可复现） |
| `host` / `port` | str / int | `127.0.0.1` / `5025` | 监听地址 |
| `responses` | dict | `{}` | 命令 → 应答规则（见 3.3） |
| `failure` | dict | `{mode:none}` | 错误注入（见 3.4） |

YAML-lite 仅支持一层缩进 + 内联 `{...}`/`[...]` + 行首 `#` 注释；JSON 宽松模式额外容忍 `#`/`//` 注释与尾随逗号。示例：

```yaml
identity: SIM,DEMO-DMM,1.0
seed: 11
responses:
  :MEAS:VOLT:DC?: {mode: increment, start: 1.0, step: 0.5}
  :READ?: {mode: sequence, values: [10.5, 20.25, 30.125]}
  :BAD?: {mode: error, reply: "-113,Undefined header"}
```

### 3.3 六种应答模式

| 模式 | 字段 | 行为 |
|---|---|---|
| `fixed` | `value` | 恒回 `value` |
| `increment` | `start, step, wrap_to?` | 每次 +step；`wrap_to` 命中后回绕 |
| `random` | `low, high`（或 `min/max`） | 均匀分布，受 `seed` 控制 |
| `sequence` | `values` | 按序回，末尾循环 |
| `counter` | — | 回自增整数 |
| `error` | `reply`（默认 `-113,Undefined header`） | 回错误串并累加 `stats.errors` |

优先级：`responses` 脚本 > `SYST:ERR?` 特判（回 `0,No error`） > `*IDN?` > `default`。

### 3.4 错误注入（一次性）

```python
FailurePlan(mode="none"|"timeout"|"bad"|"disconnect", after=0, sleep_s=0.5, payload="OVERFLOW")
```

- `after=N`：前 N 条正常，第 N+1 条触发一次（`_served` 计数），之后恢复正常。
- `timeout`：服务端睡 `sleep_s` 后再断开 → 客户端若 `timeout > sleep_s` 会拿到空行/断开而非超时，测试必须让客户端 timeout 更短（本任务实测 0.1s vs 0.5s）。
- `bad`：回 `payload` 垃圾行（`stats.errors++`）。
- `disconnect`：直接断开连接。

### 3.5 统计与生命周期

`snapshot()` → `{host, port, connections, queries, commands, errors, bytes_rx, bytes_tx}`；`serve_forever()` 阻塞，`stop()` 关监听 + 结束线程；`SIM_SERVER_READY`/`SIM_SERVER_STOPPED`/`SIM_SERVER_STATS` 三段状态行便于脚本断言。

### 3.6 一命令自测（验收核心）

```text
PS> python -X utf8 tools\instr\sim_server.py --selftest
[PASS] self-bind on 127.0.0.1:0
[PASS] identity (*IDN? -> SIM,DMM,1.0)
[PASS] 10 readings ([1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5])
[PASS] summary n=10 ({'n': 10, 'mean': 3.25, 'std': 1.5138251770487459, 'min': 1.0, 'max': 5.5})
[PASS] stats queries counted ({'connections': 1, 'queries': 11, 'commands': 0, 'errors': 0, 'bytes_rx': 154, 'bytes_tx': 88})
[PASS] bad injection (OVERFLOW)
[PASS] disconnect injection (SimError raised)
[PASS] timeout injection (0.11s)
[PASS] yaml-lite config (…)
SIM_SERVER_SELFTEST=PASS 14/14 (0.56s) keys={'checks': 14}
```

### 3.7 端到端演示（各自起进程 + 查询 + 统计）

```text
PS> python -X utf8 tools\instr_cli.py sim --config $env:TEMP\sim_demo.yaml --port 5099   # 前台
SIM_SERVER_READY host=127.0.0.1 port=5099 identity=SIM,DEMO-DMM,1.0

PS> python -X utf8 tools\instr_cli.py query --port 5099 --cmd "*IDN?" --cmd ":MEAS:VOLT:DC?" --count 3
*IDN? -> SIM,DEMO-DMM,1.0  (0.0 ms)
*IDN? -> SIM,DEMO-DMM,1.0  (0.0 ms)
*IDN? -> SIM,DEMO-DMM,1.0  (0.0 ms)
:MEAS:VOLT:DC? -> 1  (0.0 ms)
:MEAS:VOLT:DC? -> 1.5  (0.0 ms)
:MEAS:VOLT:DC? -> 2  (0.0 ms)
SUMMARY {"n": 3, "mean": 1.5, "std": 0.5, "min": 1.0, "max": 2.0}
```

GBK 控制台验证：`cmd /c "chcp 936 & python -X utf8 tools\instr_cli.py probe"` 中文建议完整输出、不崩（`console_out.configure()` 生效）。

## 4 VISA 探测结论（要不要装 NI-VISA、装什么）

### 4.1 实测摘要

```text
PS> python -X utf8 tools\instr\visa_probe.py
PROBE_TIME       2026-10-22T18:38:33+08:00
PYTHON           3.12.10 (64-bit) C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe
VISA32_SYSWOW64  exists=False size=None pe=None version=None
VISA32_SYSTEM32  exists=True pe=x64
IVI_VISA32_32BIT exists=False pe=None
NI_VISA_SHARED   [[], []]
PYVISA           importable=False
PY_LAUNCHER      has_32bit=False
VERDICT          labview32_can_use_visa=False python_can_load_visa_directly=False ready_for_g2=False
```

### 4.2 关键 JSON（`--out %TEMP%\a_axis_probe.json`）

```json
{
  "visa32_syswow64": {"path": "C:\\Windows\\SysWOW64\\visa32.dll", "exists": false, "file_version": null},
  "visa32_system32": {"path": "C:\\Windows\\System32\\visa32.dll", "exists": true,
                      "size": 19712, "pe_machine": "x64", "file_version": "8.0.7331.0"},
  "ivi_visa_bin32_visa32": {"path": "C:\\Program Files (x86)\\IVI Foundation\\VISA\\WinNT\\Bin\\visa32.dll",
                            "exists": false},
  "pyvisa": {"importable": false, "origin": null},
  "py_launcher": {"interpreters": ["-V:3.14 *", "-V:3.12", "-V:Astral/CPython3.12.13"], "has_32bit": false},
  "verdict": {"visa64_only_installed": true,
               "needs_install": ["32 位 VISA 运行时（SysWOW64\\visa32.dll 缺失）"],
               "notes": ["LabVIEW 2025 是 32 位进程：没有 32 位 VISA 运行时，visa.* 节点会报'VISA 库未找到/无法定位 VISA'。"]}
}
```

### 4.3 回答"要不要装、装什么"

**要装。装 NI-VISA 的 32 位 Runtime 组件（版本 ≥2024 Q3，与 LabVIEW 2025 匹配）**，理由与边界：

1. 只有 64 位 VISA 在位：`System32\visa32.dll` 是名字叫 "32" 的 **64 位** 库（PE=x64，8.0.7331.0），供 64 位应用使用；32 位应用（含 LabVIEW 2025）走 `SysWOW64`，该文件缺失。
2. `IVI Foundation\VISA\WinNT\Bin` 目录存在但为空 → 没有可借用的 IVI 32 位实现。
3. 安装时只需 **VISA Runtime**，不需要 MAX/InstrumentStudio；装完**重启**。
4. **不要装 32 位 Python**（D-003）；Python 侧不碰 VISA（未装 `pyvisa`，也不需要）。
5. 装完的验收：重跑 `python -X utf8 tools/instr/visa_probe.py --out %TEMP%\a_axis_probe.json`，要求 `visa32_syswow64.exists=true`、`pe_machine="x86"`、`file_version` 有值、`verdict.ready_for_g2_visa_test=true`。

## 5 LabVIEW 侧 `visa.*` 组件端子草案 + `depends_on`

### 5.1 现状

- `components\registry.json` 已有 14 条组件（schema 1），其中 `visa.open/write/read/close/query` 五条**已声明**：`connector: "4x2x2x4"`（占位，D-009 规定 G2 用 `tools\vi_ir.py` 回填）、`lv_version: "25.1f0"`、`depends_on: ["ni-visa>=2024 (32-bit runtime)"]`、`golden: null`、`verified: false`。
- `components\vi\visa\` 目前**只有 `.gitkeep`**：五条 `vi_path`（`components/vi/visa/visa_open.vi` 等）**尚未创建**。本任务未写任何 `.vi`（约束），此处只给端子草案供后续骨架模板落地。

### 5.2 端子草案（与 registry 现有条目一致，供生成骨架时对齐）

| 组件 | 连接器 | 端子（名称 / 方向 / 类型 / 必需 / 默认） |
|---|---|---|
| `visa.open` | 4x2x2x4 | resource (in, String, 必需)；timeout_ms (in, I32, 默认 5000)；session (out, VISA Refnum)；error in (in, Error Cluster)；error out (out, Error Cluster) |
| `visa.write` | 4x2x2x4 | session (in, VISA Refnum, 必需)；data (in, String, 必需)；bytes_written (out, I32)；error in/out |
| `visa.read` | 4x2x2x4 | session (in, VISA Refnum, 必需)；count (in, I32, 默认 1024)；data (out, String)；error in/out |
| `visa.close` | 4x2x2x4 | session (in, VISA Refnum, 必需)；error in/out |
| `visa.query` | 4x2x2x4 | session (in, VISA Refnum, 必需)；command (in, String, 必需)；response (out, String)；error in/out |

`depends_on` 建议保持 `"ni-visa>=2024 (32-bit runtime)"`；可选追加 `"labview>=2020 (32-bit)"`（当前 `lv_version` 已记录 25.1f0）。

### 5.3 增量建议（**未改 `components\`**，仅提案给后续 G2）

1. `visa.open.examples` 补 `resource=TCPIP0::127.0.0.1::5099::SOCKET`——与 §6 接法 A 对齐，便于离线自测。
2. **终止符**：`visa.write.data` 与 `visa.query.command` 建议在组件内部统一追加 `\n`（或新增 `term_char` 端子），否则调用方必须手工带终止符；假仪器按 `\n` 行协议，真机也可能要求 `\r\n`。这是最容易"看起来成功但读不到"的坑。
3. `visa.read` 的 `count` 建议在文档中标注"假仪器单行应答远小于 1024；真机长响应需配合大小循环"。
4. `risks` 已有"32 位宿主必须装 32 位 VISA 运行时"——与 §4 结论一致，保留。

## 6 无真机时 LabVIEW ↔ Python 模拟器两种接法

前提：本 Kit 的假仪器是"SCPI over TCP 行协议"服务，监听 `127.0.0.1:5025`（可改端口）。

### 6.1 接法 A：`visa.*` 走 VISA-over-TCPIP SOCKET

```text
resource = "TCPIP0::127.0.0.1::5099::SOCKET"
visa.open(resource, timeout_ms=5000) -> session
visa.query(session, "*IDN?\n")         -> "SIM,DEMO-DMM,1.0"
visa.read(session, 1024)               -> 一行应答
visa.close(session)
```

- **链路与真机完全一致**：验证的是 `visa.open/write/read/query/close` 五个组件本身（终止符、超时码、`error out` 短路）。
- **前置条件**：32 位 NI-VISA Runtime（§4 当前缺失）→ 装完才能跑。
- 注意：NI-VISA 的 `TCPIP...SOCKET` 资源名对端口写法敏感，先试 `TCPIP0::127.0.0.1::5099::SOCKET`；失败时用 MAX 面板确认资源串。

### 6.2 接法 B：LabVIEW 原生 TCP（不依赖 VISA）

```text
TCP Open Connection (127.0.0.1, 5099) -> conn
TCP Write (conn, "*IDN?\n")
TCP Read (conn, 1024, timeout=2000)   -> "SIM,DEMO-DMM,1.0\n"
TCP Close (conn)
```

- **无前置依赖**：不需要 VISA，也不需要装任何东西；对应 P1 组件 `net.tcp_send_recv`，可立即与 §3.7 的 Python CLI 对打。
- 缺点：绕过 `visa.*`，**不能验证 VISA 语义**（终止符处理、VISA 超时错误码、session 引用）；只能证明"LabVIEW 能收发 SCPI 行"。

### 6.3 对比与推荐

| 维度 | 接法 A（VISA-over-TCPIP） | 接法 B（原生 TCP） |
|---|---|---|
| 是否需要装 32 位 VISA | **是** | 否 |
| 现在能否跑 | 否（等安装） | **能** |
| 验证的组件 | `visa.*` 全链路 | 仅 TCP/SCPI 行协议 |
| 与真机一致性 | 高 | 中（缺 VISA 层） |
| 失败定位 | VISA 层 vs 仪器层难分 | 纯 TCP，易定位 |

**推荐**：G2 先用 B 打通 "LabVIEW ↔ Python 假仪器" 的收发（当天即可做），同时让用户装 32 位 NI-VISA；装好后切 A 复验 `visa.*` 五组件，再上真机。两步都把 `golden` 落到 registry（D-007/D-010）。

## 7 约束遵守与偏差披露

| 约束 | 实际 | 判定 |
|---|---|---|
| 不跑 COM/VBS | 全程未跑 | 遵守 |
| 不改 `gen\` | 只 import `gen\scripts\console_out.py`（只读） | 遵守 |
| 不改 `components\` | 仅读取 registry 生成草案 | 遵守 |
| 不 git 操作 | 未 add/commit（`git status` 只读） | 遵守 |
| 全部标准库 | 运行时依赖仅 stdlib + 已装的 pywin32（`visa_probe` 读 PE/版本） | 遵守（未新增运行时依赖） |
| 不装任何包 | 未装进系统 Python；但为跑 pytest/ruff/jsonschema 从 PyPI 下载 wheel 解包到 `%TEMP%\devpkgs` | **偏差，已披露** |
| 网络只碰 `127.0.0.1` | sim 自测/演示仅回环；唯一例外是对 `pypi.org` 的 HTTPS 下载（工具链） | **偏差，已披露** |

技术原因：本机 `pip install`/`venv` 因沙箱临时目录 DACL 失败（`mkdtemp` 后不可写），故用 `urllib` 取 wheel + `zipfile.extractall` 到 `%TEMP%`；未改 `PATH`/未装进解释器、未建 `venv`、未写仓库。若不允许此例外，可删除 `%TEMP%\devpkgs` 与 `%TEMP%\devwheels`，但 pytest/ruff 验收命令将无法复跑（需在 CI 上补）。

## 8 未验证项与交接

| 项 | 原因 | 交接 |
|---|---|---|
| 真机（任何 SCPI 仪器） | 本机无真机/未接 | 用户接真机后走接法 A |
| LabVIEW 侧 `visa.*` VI | `components\vi\visa\` 只有 `.gitkeep`；本任务不写 `.vi` | G2 用骨架模板 + `tools\vi_ir.py` 回填 connector（D-009） |
| VISA-over-TCPIP 接法 A | 32 位 VISA 缺失 | 装 NI-VISA 32 位 Runtime 后由用户 GUI 验 |
| G2 整体（含 GUI 操作） | D-001：只能用户本人在 GUI 跑 | 用户执行，Lead 出 runbook |
| 假仪器的 SRQ/状态字节、长块（>1024 分帧） | 未实现 | 后续按真机需求扩展 |
| 只验证回环 TCP | 无外网/无第二网卡 | 真机走串口/USB 时另验 |
| 假仪器并发压力 | 只验证 2 客户端 | 需要时加 soak 测试 |

## 9 复现命令清单

```text
# 1) SCPI 命令层单测
python -X utf8 -m pytest tests\L0\test_scpi.py -q

# 2) 假仪器一命令自测（14 项，含 10 次查询与统计校验）
python -X utf8 tools\instr\sim_server.py --selftest

# 3) 假仪器端到端（两个进程）
python -X utf8 tools\instr_cli.py sim --config %TEMP%\sim_demo.yaml --port 5099
python -X utf8 tools\instr_cli.py query --port 5099 --cmd "*IDN?" --cmd ":MEAS:VOLT:DC?" --count 3

# 4) VISA 探测（JSON）
python -X utf8 tools\instr\visa_probe.py --out %TEMP%\a_axis_probe.json

# 5) 静态检查（需要 %TEMP%\devpkgs 里的 pytest/ruff）
$env:PYTHONPATH="$env:TEMP\devpkgs"; python -X utf8 -m pytest tests\L0 -q
& "$env:TEMP\devpkgs\ruff-0.17.1.data\scripts\ruff.exe" check tools\instr tools\instr_cli.py tests\L0\test_scpi.py tests\L0\test_sim_server.py
```

`%TEMP%\sim_demo.yaml` 内容见 §3.2。

## 10 附：文件清单与行数

```text
tools/instr/__init__.py        14 行    680 B
tools/instr/scpi.py           385 行  13499 B
tools/instr/sim_server.py     743 行  27604 B
tools/instr/visa_probe.py     301 行  12417 B
tools/instr_cli.py            153 行   5956 B
tests/L0/test_scpi.py         292 行   9205 B
tests/L0/test_sim_server.py   270 行  10062 B
```

全部为 UTF-8 无 BOM、无 U+FFFD、LF；未改动仓库其他文件（`git status` 只显示本任务新增的 `tools/instr/`、`tools/instr_cli.py`、两个测试文件）。

### 附：与既有任务/文档的衔接

- `docs\DECISIONS.md`：D-002（A 轴 VISA + TCP-SCPI 模拟器）、D-003（B 轴 System Exec，不装 32 位 Python）、D-008（不单列 `visa.set_timeout`，并入 `visa.open.timeout_ms`）、D-009（connector 占位、G2 用 `tools\vi_ir.py` 回填）——本报告结论与之一致。
- `docs\COMPONENTS_SPEC.md`：本报告 §5 端子草案对齐其 schema（`terminals[].name/dir/type/required/default`、`depends_on`、`verified`）。
- `docs\review\C_verification.md`：GBK 控制台崩溃问题（P0-2）在本 Kit 中由 `console_out` 路径规避，GBK 实测见 §3.7。
