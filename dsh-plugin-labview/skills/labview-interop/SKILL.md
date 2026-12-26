---
name: labview-interop
description: 'LabVIEW 与外部硬件/语言互操作（VISA/SCPI、串口、GPIB、TCPIP SOCKET、System Exec、Python Node、ctypes/CLFN）时使用；触发词：VISA、SCPI、串口、GPIB、SOCKET、仪器、DAQmx、Python 桥、System Exec、Python Node、ctypes、CLFN、DLL、位宽；English: LabVIEW VISA serial GPIB TCPIP SOCKET, call Python from LabVIEW, System Exec, Python Node, ctypes CLFN interop, 32-bit bitness.'
---

# LabVIEW 互操作（VISA / Python / C）

> **本 skill 的两类内容必须分开看**：
> - 【已验证】= 本机环境事实，有 `path:line` 证据；
> - 【待验证】= 设计好的 spike（S1/S2/S3），**还没跑过**，不要当成既成事实对外承诺。
> **已定型的路线**（`docs\DECISIONS.md`）：A 轴走 VISA（**D-002**，有真机；无真机用 TCP-SCPI 假仪器）、B 轴走 **System Exec 调 Python**（**D-003**，不装 32 位 Python、不走 Python Node/gRPC）。
> 详细方案见 `references\visa.md`（仪器侧）、`references\python-c.md`（语言桥）、**`references\system-exec-and-visa.md`（两轴的组件契约 + 命令模板 + 待验证归因）**。

## 何时用

- 要让 LabVIEW 读仪器/串口/网口（SCPI、`*IDN?`、电压电流读取）。
- 要在 VI 里调 Python（numpy/scipy/pyvisa）或 C DLL。
- 要判断某条互操作路线**本机到底能不能走**（位宽、驱动、库是否装）。
- 要设计"没有真硬件也能验证"的方案。

## 一页速查

| 路线 | 推荐度 | 关键约束 | 状态 |
|---|---|---|---|
| **B1 System Exec**（VI 调外部进程，stdout 回 JSON） | ★★★★★ | 不受位宽限制，可用 64 位 Python；注意超时/输出编码/错误码 | 【待验证】S2 首选 |
| B2 Python Node（LabVIEW 原生） | ⭐ | **位宽必须匹配**：LabVIEW 2025 是 32 位 ⇒ 需要 32 位 Python；本机 Python 全 64 位 ⇒ **当前不可用** | 【已验证】环境事实 |
| B3 gRPC（LabVIEW gRPC/`ni-grpc`） | ⭐⭐ | 需 VIPM/NIPM 装包；`vi.lib` 无 gRPC 相关 | 【已验证】未装 |
| B4 CLFN 直调 DLL | ⭐⭐⭐ | 需要 C 头文件与调用约定；32/64 位与指针/字符串坑多 | 【待验证】S3 兜底 |
| B4' **ctypes 桥**（Python 调 DLL，VI 只调 Python） | ★★★★ | 成本约为 CLFN 的 1/10；仍受 B1 限制 | 【待验证】S3 首选 |
| A1 VISA 会话（serial/USB-TMC/GPIB/`TCPIP::…::SOCKET`） | ★★★★★ | **需先装 NI-VISA**：本机 `System32\visa32.dll` 有、`SysWOW64\visa32.dll` 缺 ⇒ 32 位 LabVIEW 现在用不了 | 【已验证】环境事实 |
| A4 裸 TCP/UDP | ★★★ | 不依赖 VISA；TCP 原语可由 `prim_gen` 生成 | 【已验证】prim 库有 |
| A2 DAQmx | ❌ 当前 | `vi.lib\DAQmx` 缺失 | 【已验证】未装 |

| 已装/未装（本机） | 事实 | 证据 |
|---|---|---|
| LabVIEW | 2025 **32 位** 25.1f0 | `MASTER_PLAN_v2_zh.md:47` |
| Python | 3.12.10 / 3.14 / uv 3.12.13，**全 64 位** | `MASTER_PLAN_v2_zh.md:49` |
| NI-VISA | `C:\Windows\System32\visa32.dll` = 19712B；`C:\Windows\SysWOW64\visa32.dll` **缺失** | `MASTER_PLAN_v2_zh.md:50` |
| `vi.lib\Instr\` | 有 `_visa.llb`、`serial.llb`、`_easyvisa.llb`、`_gpibsup.llb`（库里在，运行时缺 DLL） | `MASTER_PLAN_v2_zh.md:50` |
| MAX / LabVIEWCLI / LVCompare | 已装 | `MASTER_PLAN_v2_zh.md:52` |
| DAQmx / gRPC | 未装 | `MASTER_PLAN_v2_zh.md:51`、`:53` |

## 标准操作流程

**第 0 步：先定桥，再碰硬件。** 决策顺序：
1. 只需要"算个数/读文件"→ **B1 System Exec**（最省事）。
2. 需要"跟仪器说话"→ 先装 NI-VISA（32 位版），再 A1；装不上就先 A4 裸 TCP。
3. 需要"调已有 DLL"→ B4' ctypes 桥，VI 侧只留 B1。
4. 只有在 B1 完全不可接受（延迟/部署限制）时，才考虑 B2/B4 原生节点。

**第 1 步：环境核查（只读，不启动 LabVIEW）**
```powershell
python --version
Get-Item C:\Windows\System32\visa32.dll,C:\Windows\SysWOW64\visa32.dll -ErrorAction SilentlyContinue | Select FullName,Length
Test-Path "C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Instr\_visa.llb"
Test-Path "C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\DAQmx"
```

**第 2 步（B1）System Exec 组件**（【待验证】，按 `MASTER_PLAN_v2_zh.md:178` S2）
- Python 侧约定：命令行入参、**stdout 只输出一行 JSON**、非 0 退出码表示失败。
- VI 侧：用 `System Exec.vi`（`vi.lib\Utility\` … 具体路径在 GUI 里定位）执行 `python -c "..."` 或脚本，读 stdout 解析。
- 判定标准：能拿到结果 + 超时可控 + 错误码可区分（`{ok:true,data:…}` / `{ok:false,err:…}`）。

**第 3 步（A1）VISA over TCP-SOCKET**（【待验证】，S1，`MASTER_PLAN_v2_zh.md:169`）
- Python 假仪器：`scpi_server.py`（**待建**）监听 `127.0.0.1:5025`，实现 `*IDN?`、`MEAS:VOLT:DC?`（返回随机电压，`\n` 结尾）。
- LabVIEW：`VISA Open("TCPIP::127.0.0.1::5025::SOCKET")` → `VISA Write("*IDN?\n")` → `VISA Read` → `VISA Close`。
- 通过标准：IDN 一致；连续 10 次读取 → 统计 → CSV 落盘。
- 前置：装 NI-VISA；装不上就改 S1'（纯 TCP 原语 + 自己实现换行/超时）。

**第 4 步（S3）C 桥**（【待验证】，`MASTER_PLAN_v2_zh.md:183`）
- Python `ctypes` 调 `kernel32.GetTickCount` 拿时间戳 → 回 JSON；VI 只走 B1。
- 兜底：GUI 手搭一个原生 CLFN 组件 VI（一次性投入，之后当模板）。

**第 5 步：组件化与登记**：每条互操作能力最后收敛成"一个模板 VI + 一个 Python 脚本 + 一条 batch 用例"，走 `labview-verify` 的 L4 验证，登记到模板表。

## 红线

- **位宽**：LabVIEW 2025 是 32 位进程；Python Node/CLFN 的 DLL 必须 32 位。不要用 64 位 Python 去配 Python Node（必然失败，`MASTER_PLAN_v2_zh.md:49`）。
- **不要字节级生成 VISA/PythonNode/CLFN 节点**：这些节点依赖 LabVIEW 编辑期绑定（同 polyIUse/propNode 的 `oMId` 类问题），只能模板法（见 skill `labview-template-extract`）。
- 不要在未确认仪器地址/未装 VISA 时反复调用 COM/VISA —— 失败会叠加成"看起来像 LabVIEW 坏了"。
- 无真硬件时**不要编造"已联调"**：必须用 SCPI server / MAX 模拟设备 / 假 TCP 服务，并在报告里写"模拟"。
- 输出落到 `<repo>\gen\`；不要改用户原始 VI 与 LabVIEW 安装目录。

## 交叉引用

- `references\system-exec-and-visa.md`：**决策落地版**——A 轴 VISA 最小路径（32 位运行时缺失这个硬前提、资源串表、`visa.*` 组件端子）、B 轴 System Exec 命令模板与单行 JSON 契约（stdout/stderr/退出码/编码/引号坑）、S1/S2 判定标准、失败排查表、8 条 `[待验证]` 归因。
- `references\visa.md`：VISA 资源名语法、SCPI 最小集、S1 详细设计与通过标准、无硬件验证法、常见错误。
- `references\python-c.md`：B1–B4 四条桥的对比与取舍、System Exec 契约、Python Node 前提、ctypes 示例、CLFN 坑、位宽矩阵。
