# VISA / 仪器互操作方案

> 证据：`docs\MASTER_PLAN_v2_zh.md` §2（行45-56 环境）、§4 A 系列（行79-118）、§7 S1（行165-186）、§10（风险）。本文件里的 SPIKE 步骤**尚未执行**（状态=【待验证】）。
> 本机现状一句话：**LabVIEW 32 位在，NI-VISA 只有 64 位 DLL** ⇒ VISA 节点现在填不出可用会话，必须先装 32 位 NI-VISA。

## 1. 资源名语法（LabVIEW `VISA Open` 的输入）

| 接口 | 资源字符串 | 备注 |
|---|---|---|
| TCP SOCKET（无 VISA 驱动也能用） | `TCPIP::127.0.0.1::5025::SOCKET` | 需设 `\n` 结尾 + 超时；不依赖 visa32.dll 的仪器驱动，但仍要 VISA 运行时 |
| RS-232 串口 | `ASRL1::INSTR` 或 `ASRLCOM3::INSTR` | 波特率/数据位/停止位/流控用 `VISA Configure Serial Port` |
| GPIB | `GPIB0::12::INSTR` | 需 GPIB 卡 + 驱动；本机未验证 |
| USB-TMC | `USB0::0x1234::0x5678::SN::INSTR` | 需厂商 USB 驱动 |
| 网口仪器（VXI-11/Hislip） | `TCPIP0::192.168.1.50::INSTR` | 需 NI-VISA 的 VXI-11 支持 |

- 判定资源是否可用：`VISA Find Resource` 或 NI MAX 的"设备和接口"。MAX 已装（`MASTER_PLAN_v2_zh.md:52`）。
- **不要**在没装 32 位 VISA 的情况下反复 `VISA Open`：LabVIEW 会连续报错并可能让会话层变脏。

## 2. SCPI 最小集（够做闭环）

| 命令 | 期望 | 用途 |
|---|---|---|
| `*IDN?` | `厂商,型号,序列号,版本` | 连通性判定（**首选通过标准**） |
| `*RST` | 无返回 | 复位 |
| `MEAS:VOLT:DC?` | 数字字符串 | 模拟测量 |
| `CONF:VOLT:DC` | 无返回 | 配置（可选） |
| `SYST:ERR?` | `0,"No error"` | 错误查询（真机建议每次读） |

- 结尾必须是 `\n`（SOCKET 模式）；`VISA Write` 前确保字符串带换行。
- 读超时建议 2000–5000ms；`VISA Read` 读到 `\n` 或用 `VISA Read` 的 count 上限 + 重试。

## 3. S1 spike：无硬件也能验证 VISA 链（【待验证】）

目标：证明 **LabVIEW 侧 VISA 代码正确**，与真仪器无关。

**Python 假仪器** `<repo>\tools\scpi_server.py`（**待建**，约 60 行）：
```python
# 监听 127.0.0.1:5025，按行处理
#   *IDN?          -> "LABVIEWAI,FAKE-DMM,0001,1.0\n"
#   MEAS:VOLT:DC?  -> f"{random.uniform(4.9, 5.1):.6f}\n"
#   SYST:ERR?      -> '0,"No error"\n'
# 其他           -> '0,"No error"\n' 或 -113,"Undefined header"
```
- 启动：`python <repo>\tools\scpi_server.py --port 5025`
- 自检：`python -c "import socket;s=socket.create_connection(('127.0.0.1',5025));s.sendall(b'*IDN?\n');print(s.recv(256))"`

**LabVIEW 侧组件 VI**（GUI 手搭，之后当模板）：`VISA Open` → `VISA Write("*IDN?\n")` → `VISA Read` → 字符串比较 → `VISA Close`（Open 的错误 out 串到 Close 的 error in，避免泄漏）。

**通过标准**（三条全满足才算过）：
1. 读回 IDN 与假仪器一致（去掉结尾空白比较）；
2. 连续 10 次 `MEAS:VOLT:DC?` 全部落在 4.9–5.1，写 CSV（`<repo>\gen\out\visa_spike.csv`）；
3. 拔掉服务后能明确报超时错误（而不是卡死）——错误码在 GUI 里读出来记录，**以 NI-VISA 错误表为准**（本机未装，无法预填具体码）。

**前置**：装 32 位 NI-VISA。装不上则改 **S1'**：用 TCP 原语（`prim_gen` 能生成）自己实现 `\n` 分隔 + 超时，验证"网络链路 + 协议解析"，不再声称"VISA 可用"。

## 4. 无硬件时的替代验证

| 手段 | 覆盖什么 | 不能覆盖什么 |
|---|---|---|
| Python SCPI server（上面） | VI 侧 VISA 调用/字符串/超时/错误串 | 真仪器的时序、驱动兼容 |
| NI MAX 模拟设备 | DAQmx/VISA 的配置层（需 DAQmx 驱动，本机未装） | 真实数据 |
| TCP 回环（S1'） | 网络收发与解析 | VISA 会话层 |
| 纯字符串单测 | 命令拼装/响应解析 | 任何 IO |

**报告纪律**：任何"联调通过"必须注明是"模拟仪器"还是"真机"；模拟通过不能写成"仪器可用"。

## 5. 常见失败与定位

| 症状 | 可能 | 处理 |
|---|---|---|
| `VISA Open` 报资源不存在 | 未装 32 位 VISA / 资源名错 / MAX 未识别 | 查 `System32` 与 `SysWOW64` 的 `visa32.dll`；用 MAX 扫描 |
| 打开成功但读超时 | 没发 `\n`；仪器要 `\r\n`；读超时太短 | 加换行；超时 3000ms 起 |
| 读到乱码/半包 | SOCKET 模式无消息边界 | 按 `\n` 分帧，循环读到终止符 |
| 只第一次能通 | 会话未 Close / 被复用 | 每次 Open/Close 成对；错误串成 error cluster |
| LabVIEW 挂了 | 32/64 位 DLL 混用（典型） | 见 `python-c.md` §5 位宽矩阵 |

## 6. 与本项目生成链的关系

- VISA/PythonNode/CLFN **不能靠 pylabview 字节级生成**（节点绑定在 LabVIEW 编辑期，参照 `labview-vi-heap` 的 M11 假设与 propNode 的 `oMId` 问题）。
- 正确路径：**GUI 手搭组件 VI（一次性）→ 参数化模板（`labview-template-extract`）→ 生成器只改槽位 → `labview-verify` L4 验证**。
- 仪器地址/波特率等**一律做成输入控件**，不要写死在框图里，否则每换一台设备就要重搭模板。

## 证据锚点（每条结论从哪来）

| 结论 | 证据 |
|---|---|
| LabVIEW 2025 是 32 位、25.1f0 | `docs\MASTER_PLAN_v2_zh.md:47`；B §M14（`docs\review\B_history_and_mechanisms.md:186`） |
| 本机 Python 全 64 位（3.12.10 / 3.14 / uv 3.12.13） | `docs\MASTER_PLAN_v2_zh.md:49` |
| `System32\visa32.dll` 19712B 存在、`SysWOW64\visa32.dll` 缺失 | `docs\MASTER_PLAN_v2_zh.md:50` |
| `vi.lib\Instr\` 有 `_visa.llb` / `serial.llb` / `_easyvisa.llb` / `_gpibsup.llb` | `docs\MASTER_PLAN_v2_zh.md:50` |
| MAX / LabVIEWCLI / LVCompare 已装；DAQmx、gRPC 未装 | `docs\MASTER_PLAN_v2_zh.md:51`、`:53` |
| S1 = VISA over TCP-SOCKET：`TCPIP::127.0.0.1::5025::SOCKET`，`*IDN?` / `MEAS:VOLT:DC?`，10 次 + CSV | `docs\MASTER_PLAN_v2_zh.md:169`-`172` |
| 无硬件可用 SCPI server / MAX 模拟设备 | `docs\MASTER_PLAN_v2_zh.md:51`（MAX 模拟设备）、`:186` |
| VISA/CLFN 节点不能字节级生成（编辑期绑定，同 polyIUse/oMId 类问题） | `docs\REPORT.md:938`；B §M11（`docs\review\B_history_and_mechanisms.md:161`，假设） |
| TCP 原语可由 prim_gen 生成 | `docs\MASTER_PLAN_v2_zh.md:88`（能力矩阵 A4） |
