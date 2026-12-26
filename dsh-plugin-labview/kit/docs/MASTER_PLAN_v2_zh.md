# LabVIEW Vibe Coding —— 总计划书 v2（目标：自然语言驱动的 LabVIEW 工程开发）

> 编制：2026-10-21/v2 修订：2026-10-22｜项目根：`D:\labviewAI`｜宿主：LabVIEW 2025（**32 位**，COM `25.1f0`）
> **v2 变更**：用户明确终态为"自然语言让 AI 在 LabVIEW 里做硬件调用、跨语言互操作、子VI/函数/结构/文件、基本编程整合，体验贴近 Python/C 的 vibe coding"。本版据此**重新排列能力优先级**，新增"三条技术路线选型""能力矩阵""三条链路 spike""North Star 演示"；v1 的工程地基结论（M0–M2）保留且仍是最前置条件。
> 依据：`docs\review\A_codebase_audit.md`（代码）、`B_history_and_mechanisms.md`（机制）、`C_verification.md`（环境证据）、`D_tooling.md`（工具链）；本版新增的宿主事实由 Lead 于 2026-10-22 实测。

---

## 0.0 实施状态（滚动快照，截至 2026-12-20）

> **读法**：本文件保留路线、能力矩阵与里程碑定义。**当前完成度、已验证能力与下一步行动以 `docs\HANDOFF_2026-12-04_zh.md`（§10–§12 的最新追加）和 `docs\ACCEPTANCE_STATUS_zh.md`（由 `tools\acceptance.py` 生成）为准。** 历史演进见 `docs\DECISIONS.md`、`docs\BASELINES.md`（S0 时代）与 `docs\review\`。

**已真机验证（2026-12-20）**

- 回归：`BATCH_RESULT=47/47`（`gen\verify\batch_20261220_233948.json`；27 → 47 例，新增 20 条数学原语用例）。
- 生成侧：一句话路由 + `gen\scripts\vibe.py` + 原语生成（Add/Multiply 等）真机 LOAD / RUN 通过。
- 读改侧（当前主线，见 `docs\skills\labview-vi-read-modify\SKILL.md`）：`tools\vi_ir.py` / `tools\vi_flow.py` / `gen\scripts\vi_edit.py`
  - 读：连接器、控件、子 VI、类型树、框图拓扑 `diagram`、常量解析（Num / Boolean / String）；
  - 改：`rewire`、`wire`（端点描述）、`unwire`、`add-prim`（语义名/参数）、`remove-prim`、`set-const`、批量 `apply`、`move`；
  - 验：`lv_gate`（LOAD_OK）、`vi_flow run --set/--expect`（数值级）、前后差分回读；所有写回经 LabVIEW 规范化并保留回滚产物。
- 插件：`dsh-plugin-labview` v0.4.0，`lv_*` 9 个工具（含 `lv_flow`）；`dsh-plugin-labview\index.js`，本机 profile 走 junction。

**仍需人工（或 GUI 采样）才能解锁**

- G2 真机日 / GUI 采样（`docs\GUI_COLLECTION_ORDER_zh.md`，`tools\next_action.py` 当前 `NEXT_ACTION=sampling pending=17`）/ 组件 VI 制造（需先有 verified 采样）。
- B4 结构模板（Flat/Stacked Sequence、For+Case 嵌套、Event Timeout）：缺 GUI donor 模板，不以伪造 XML 代替采样。
- T5（回归扩容）与 T6（文档收敛）已在本轮完成；T5 详见 HANDOFF 同日条目，T6 即本 §0.0 改写。

**运行提示（环境约束）**

- 仓库内跑 pytest / ruff / docs_lint 用 `gen\tmp\.venv\Scripts\python.exe`。
- 涉及 LabVIEW COM 的脚本（batch_run / vi_flow 的 --verify / lv_gate）用系统 Python：`C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe`（venv Python 的 tasklist 看不到 LabVIEW 进程会误判 `BLOCKED_LV`）。

---

## 0. 把"终态"翻译成可验收的产品定义

**核心句**：用户用中文描述要做什么，AI 在 LabVIEW 里**从零搭出能跑的 VI**，并自己验证结果；遇到硬件/外部语言，就调用正确的接口，而不是编造。

**North Star 演示（最终验收样例，1 条命令级别）**：

> "写一个 VI：通过 VISA 连 127.0.0.1:5025 的模拟万用表，读 10 次电压，算平均值和标准差，把原始数据存成 CSV 到 `D:\data\`，出错时返回错误码。"

期望：AI 输出 VI（含 VISA Open/Write/Read/Close、For 循环、数组统计、文件写入、error cluster 串联）→ 自动加载 → 运行 → 断言平均值/CSV 内容 → 全绿，并给出证据三元组。

**四条能力主轴**（对应你列的四件事）：

| 轴 | 能力 | 关键依赖 |
|---|---|---|
| **A 硬件 IO** | VISA（串口/USB-TMC/GPIB/TCP-SOCKET）、DAQmx、仪器驱动、裸 socket | **任意 vi.lib 子VI 调用** + refnum/error 类型 |
| **B 跨语言** | Python（System Exec / Python Node / gRPC）、C（CLFN / ctypes 桥）、.NET/ActiveX（可选） | 同上 + 少量新节点类型或组件库 |
| **C 代码构件** | 子VI/函数、结构（For/While/Case/序列/事件）、数组/簇/枚举、文件读写处理 | 现有生成器 + 模板法扩展 |
| **D 工程整合** | 多 VI 调用链、错误处理、lvproj/lvlib、自动测试 | 编排层 + 组件库 |

---

## 1. 一句话结论（战略）

**不要追求"任意节点都从字节级生成"。** LabVIEW 的节点种类由 NI 驱动决定（VISA、DAQmx、Python Node、CLFN、.NET），每类节点都要逆向一套 heap 语义，单价 1–2 周，且随版本漂移——投入产出比极差。

**正确姿势：组件库 + 胶水生成 + 智能编排。**
- **组件库**：约 30–60 个"能力单元 VI"（VISA 读写、Python 调用、CLFN 壳、文件 IO、缓冲区、统计…），每个只做一次（手工搭或半自动），并登记到 registry；
- **生成层**：AI 生成的是**接线、结构、参数、错误处理、前后面板**——也就是 LabVIEW 编程里真正繁琐、vibe coding 收益最大的部分；
- **编排层**：自然语言 → 结构化计划（JSON IR）→ 生成 → 验证 → 失败解释 → 迭代。

这恰好对应 Python/C 的 vibe coding 形态：AI 写的是**调用标准库的胶水代码**，不是重写编译器。

---

## 2. 宿主环境实测（决定路线选择的硬约束）

| 事实 | 实测结果 | 对目标的影响 |
|---|---|---|
| LabVIEW 版本/位宽 | 2025，`25.1f0`，**32 位** | 决定 Python/驱动/内存上限 |
| Python Node 原生支持 | ✅ `vi.lib\Python\`（Open Anaconda/Venv/Virtual Environment Session）+ `examples\Connectivity\Python\` 14 个例子（含 NumpyMatmul、信号去噪） | 原生 Python 互操作可用 |
| **Python 位宽** | 本机只有 64 位：3.12.10、3.14、uv 3.12.13（`py -0p`） | **Python Node 必须匹配 LabVIEW 位宽**（[NI 文档](https://www.ni.com/en/support/documentation/supplemental/18/installing-python-for-calling-python-code.html)："Ensure that the bitness of Python corresponds to the bitness of LabVIEW"）→ 现装 Python 全部**不能**被 Python Node 使用 |
| NI-VISA 运行时 | `C:\Windows\System32\visa32.dll` 存在（19712B）；`SysWOW64\visa32.dll` **缺失**；`IVI Foundation\VISA` 目录在；`vi.lib\Instr\` 有 `_visa.llb`、`serial.llb`、`_easyvisa.llb`、`_gpibsup.llb` | 32 位 VISA 调用很可能要**先装 NI-VISA**（免费）→ 待装后实测 |
| DAQmx | ❌ `vi.lib\DAQmx` 缺失、`NI-DAQ` 下只有 `docs` | 想调 NI 采集卡需装 NI-DAQmx；无卡时可用 **MAX 模拟设备**（MAX 已装） |
| MAX / LabVIEWCLI / LVCompare | ✅ 均已安装 | 可做设备配置、批量编译校验、VI 语义比对 |
| gRPC / LabVIEW Python Integration | ❌ `vi.lib` 无相关目录 | 走 gRPC 需 VIPM/NIPM 装包（可选路线） |
| 现有生成能力 | 表达式/运算/For/While/Case/嵌套/数组统计/乘积/最值/3 端子子VI/单端子 vi.lib 调用/TAB 文件读写/vi_edit | 是 M4–M6 的地基 |

**结论**：A 轴的真正门槛不是"硬件"，而是**能不能可靠地调用 `vi.lib` 里的多端子子VI（VISA/System Exec/DAQmx 都是这个形态）**；B 轴的门槛是**位宽**与**桥的选择**。

---

## 3. 三条技术路线对比与选型

| | 路线 A：全量生成 | **路线 B：组件库 + 胶水生成（选它）** | 路线 C：Python 主导反向调用 |
|---|---|---|---|
| 做法 | VISA/PythonNode/CLFN 每个节点都从字节级逆向生成 | 难点节点固化成组件 VI；AI 生成接线/结构/参数/错误处理 | 主体用 Python，LabVIEW 只做被调方（gRPC/Python Node/System Exec） |
| 达成"硬件+互操作"的速度 | 慢（每类节点 1–2 周 × N） | **快**（组件一次性，之后无限复用） | 快，但**偏离"在 LabVIEW 里做"** |
| 与 vibe coding 的贴近度 | 像"手写汇编" | **像"调用标准库"** | 像"写 Python 脚本，LabVIEW 只是被调服务" |
| 技术风险 | 高且随 NI 版本漂移 | 中（组件质量可控、可回归） | 低，但产品定位偏移 |
| 结论 | ❌ 不作为主线 | ✅ **主线** | ✅ 作为硬件场景的**补充**（当 Python 生态有现成驱动时） |

**选型理由**：
1. 组件库把"一次性逆向成本"和"高频复用"解耦——这也是 Python 标准库、C 头文件的角色；
2. 生成层仍是通用能力（结构+接线+参数+错误处理），与你现有 T1–T26 资产完全兼容；
3. 遇到实在做不出来的节点（Python Node 的 heap），组件库可以用"手工搭一次"兜底，**不影响项目可行性**。

**兜底方案（必须写下来）**：若"M3 任意 vi.lib 调用"在 2 周内未打通，则改为**手工组件库**（GUI 里搭 30 个组件 VI，一次 2–3 天）+ 生成层只做接线与结构——仍能达成目标的大部分，且不依赖 heap 逆向。

---

## 4. 能力矩阵（你的需求 → 依赖 → 现状 → 方案 → 里程碑）

### A 轴：调用外部硬件

| ID | 能力 | 技术依赖 | 现状 | 难度 | 方案 | 里程碑 |
|---|---|---|---|---|---|---|
| A1 | VISA 会话（serial/USB-TMC/GPIB/**TCPIP::…::SOCKET**）+ SCPI 读写 | 调用 `_visa.llb` 的 VISA Open/Write/Read/Close/Set Attribute（多端子 + refnum + error cluster） | 仅"vi.lib 单端子调用"可用 | 中 | ①M3 打通任意 vi.lib 调用；②registry 登记 4 个 SCPI 组件；③生成器按组件生成接线 | M4 |
| A2 | DAQmx 采集（模拟/数字/计数器） | NI-DAQmx 驱动 + 任务 refnum + 多端子 API | ❌ 驱动未装 | 中高 | 先装 NI-DAQmx + MAX 模拟设备做回归；组件化 DAQmx Read/Start | M5 |
| A3 | 仪器驱动（Plug&Play / IVI） | 厂商驱动 + 大量 VI | 无 | 高 | 让 AI 调用驱动面板中的 VI（组件化每台仪器 2–3 个） | M5（按需） |
| A4 | 裸串口 / TCP / UDP | `serial.llb` 或 LabVIEW TCP 原语 | TCP 原语可由 prim_gen 生成 | 低 | 作为**无 VISA 环境**的验证通道优先做 | M4 |

### B 轴：连接其他语言

| ID | 能力 | 技术依赖 | 难度 | 推荐度 | 方案 |
|---|---|---|---|---|---|
| B1 | **Python 经 System Exec**（推荐 MVP） | 调 `vi.lib\Utility\System Exec.vi`（或直接 TCP）+ 字符串/文件约定 | 低–中 | ★★★★★ | 无需新节点类型，**不受位宽限制**；可用 64 位 Python 全生态（numpy/scipy/pyvisa）；stdout 用 JSON 回传 |
| B2 | Python Node（原生、低延迟） | 新节点类型逆向 + 会话 refnum + 类型映射 + **32 位 Python** | 高 | ★★★ | 先做"组件库预制"（手工搭 2 个调用 VI，AI 只填脚本路径/参数）；需要装 32 位 Python |
| B3 | gRPC（LabVIEW Python Integration） | 装 NI 包 + 服务端进程 | 中 | ★★ | 若 M5 后需求变重再上；不受位宽限制 |
| B4 | C/DLL（CLFN） | CLFN 节点 + 参数类型/结构体 | 高 | ★★★ | 先用 **Python ctypes 桥**（B1 的变体，成本 1/10）；CLFN 组件壳按需手工做 |
| B5 | .NET / ActiveX | 对应节点类型 | 高 | ★ | 暂不做；ActiveX 已用于 VI Server 验证 |

### C 轴：子VI/函数/结构/文件

| ID | 能力 | 现状 | 方案 | 里程碑 |
|---|---|---|---|---|
| C1 | 任意端子数子VI 调用（2/4/5/…） | 仅 3 端子模板 | 模板扩充 + 从 callee `CONP` 递归导入 + `iUse` 显示标签修正 | M3 |
| C2 | 任意 vi.lib 函数调用（含 `<vilib>` 链接、递归依赖） | 仅单端子 | **M3 的核心**（A1/B1 全依赖它） | M3 |
| C3 | 结构扩展：Flat/Stacked 序列、Case 套 For、While+Case、Event Timeout | 仅基础 For/While/Case | 新增模板 VI + 生成器参数化 | M5 |
| C4 | 数组/簇/枚举/类型 | 数组基本可用，簇/枚举未做 | 类型表 + FP 控件三件套 + 分支类型 | M5 |
| C5 | 文件读写处理（格式/转置/追加/编码） | 仅 TAB+2D | 参数化：分隔符、行列、追加/覆盖、数值格式、CSV/二进制 | M3 |

### D 轴：工程整合

| ID | 能力 | 现状 | 方案 | 里程碑 |
|---|---|---|---|---|
| D1 | 多 VI 调用链 + error cluster 串联 | 单层调用 | 生成器支持"子VI 嵌套调用 + 错误线" | M3 |
| D2 | 自动测试（每个生成的 VI 自带 test bench） | 27 用例手工登记 | 生成时同时产出 `*_test.vi` 或 FP 注入断言（等价 pytest） | M4 |
| D3 | 项目/库文件（`.lvproj`/`.lvlib`） | 无 | 文本级生成 + LabVIEWCLI 校验 | M6（可选） |
| D4 | 打包/部署 | 无 | 不做（给出 CLI 指引即可） | — |

---

## 5. 目标架构（三层 + 两个数据库）

```
用户中文需求
   │
   ▼
[L3 编排层]  planner.py     自然语言 → 计划 JSON(IR)：{goal, components[], wiring, values, tests}
   │                         校验：组件必须来自 registry（防幻觉）
   ▼
[L2 生成层]  generators/    结构+接线+参数+错误处理+面板；产出 BuildResult
   │         （复用现有 flow/loop/case/nest/array/file/subvi 生成器）
   ▼
[L1 组件层]  components/    30–60 个能力单元 VI + registry.json（能力/端子/参数/示例/测试）
   │         VISA读写、Python调用、CLFN壳、文件IO、统计、缓冲…
   ▼
[底座]      lvibe 包      pylabview(heap/RSRC) + LabVIEW 规范化 + L0–L4 验证 + git
```

两个数据库（决定 AI 能不能"不看代码就正确调用"）：
1. **组件 registry**（`components/registry.json`）：每个组件的能力描述、端子表、参数范围、依赖、示例、golden；
2. **机制知识库**（由 B 文档 M1–M15 + 新逆向结果持续追加）：heap/类型/错误码/失败模式。

---

## 6. 修订后的路线图（M0–M6）

> v1 的 M0–M2 是**前置条件**（没有可信回归和 git，后面每一步都不可回滚、不可判断对错），原样保留但压缩表述。

| 阶段 | 内容 | 工作量 | 完成标准（DoD） |
|---|---|---|---|
| **M0 止血** | git init + `.gitignore`；冻结 `batch_20261021_225353.json` 并记 sha256；修 `gen_verify_vbs.py` 编码损坏；修 GBK 控制台崩溃；`tools\env_report.py` 环境快照 | 0.5–1 天 | `compileall` 绿；GBK 控制台下批量命令不崩；首个 commit |
| **M1 可信回归** | `diff_regress.py:166` 的 `absent→fail`；期望值去自引用；golden（BDHb/FPHb sha256）；开 LabVIEW 复跑 27/27 带 provenance | 1–2 天 | 负向测试能变红；新基线含环境快照 |
| **M2 工程地基** | pyproject/ruff/pytest(L0+L1)/pre-commit/CI；`lvibe` 包骨架；唯一 cscript 封装（带 timeout）；`gen\scan`→`data\`（不可再生资产入 git）；补 `lxml` 依赖 | 2–4 天 | `pytest -q` 绿；27/27 保持；数据资产有 MANIFEST |
| **M3 调用能力（keystone）** | ①任意端子子VI 调用（模板+CONP 递归）；②**任意 vi.lib 调用**（VISA/System Exec 都用它）；③组件库骨架 + registry；④文件参数化；⑤调用链+error cluster | 5–7 天 | 生成一个"调 `vi.lib` 的 VI"并跑通；组件 registry 可被生成器读取；≥6 个新回归用例 |
| **M4 互操作 MVP** | ①System Exec 调 Python（JSON 回传、超时、编码、错误路径）；②TCP 原语通道；③C 经 Python ctypes 桥；④VISA 组件化（SCPI 4 件套）；⑤每 VI 自带 test bench | 5–7 天 | S1/S2 两条链路端到端 PASS；North Star 的"读电压+统计+存 CSV"子集跑通 |
| **M5 硬件与结构扩展** | DAQmx（含模拟设备）、仪器驱动组件；序列/事件/组合结构；簇/枚举/类型扩展 | 7–10 天 | 硬件类 ≥3 个用例（其中 1 个可无真硬件复现）；结构类 ≥4 个用例 |
| **M6 智能编排与产品化** | LLM 计划器（IR + 校验 + 失败解释）、North Star 全自动、lvproj、CI 全量、文档/skill 固化 | 7–10 天 | North Star 一条命令全自动 PASS；计划器在 20 条中文需求上 ≥18 条正确 |

**总计**：约 **6–8 周（业余时间）** 到 North Star；若只做 M0–M4，约 3–4 周即可获得"能调 Python + 能调 VISA + 能写文件处理"的可用产品。

**关键排序理由**：M3 是**唯一的关键节点**——A1（VISA）、B1（System Exec）、C1/C2（任意子VI/vi.lib）全部由它解锁。M4 先做"无硬件也能验证"的链路（SOCKET/System Exec），把硬件风险隔离到 M5。

---

## 7. 三条链路的最小可行性验证（spike，先做，1–3 天）

> 目的：用最少时间证明/证伪路线，避免在 M3 之后才发现走不通。

### S1｜VISA over TCP-SOCKET（无需真实仪器，验证 A1）
1. Python 写 `scpi_server.py`：监听 `127.0.0.1:5025`，实现 `*IDN?`、`MEAS:VOLT:DC?` 返回随机电压（新行结尾）；
2. LabVIEW 侧（先手工，后由生成器产出）：`VISA Open("TCPIP::127.0.0.1::5025::SOCKET")` → `VISA Write("*IDN?\n")` → `VISA Read` → `VISA Close`；
3. **通过标准**：读回 IDN 字符串一致；连续 10 次读取 → 统计 → CSV 落盘。
- 前置：装 NI-VISA（免费）；若无 VISA，改用 S1'（纯 TCP 原语）。

### S2｜Python 互操作三选一（验证 B1，1 天内）
| 通道 | 试法 | 判定 |
|---|---|---|
| System Exec（推荐） | LV 调 `System Exec.vi` 执行 `python -c "..."`，stdout 回 JSON | 能拿到结果 + 超时可控 + 错误码可区分 |
| TCP 回环 | LV TCP 连本地 Python socket | 同上，且不依赖 vi.lib |
| Python Node | 装 32 位 Python → Open Python Session → 调脚本 | **预计失败**（无 32 位 Python）；装好后复测 |

### S3｜C/DLL（验证 B4，半天）
1. 用 Python `ctypes` 调 `kernel32.GetTickCount` 并回传（证明"任意 C API"可由 Python 桥实现）；
2. 若后续需要原生 CLFN：手工搭一个 CLFN 组件 VI（`kernel32.GetTickCount`），登记 registry，作为"组件库兜底"的样板。

**spike 决策点**：S1 通过 → M4 走 VISA 组件化；S1 失败（VISA 运行时不可用）→ M4 先做 TCP 原语 + Python 桥，硬件能力延后。

---

## 8. 对齐"Python/C 式 vibe coding"必须补的 7 件事

| # | 特性 | 现状 | 目标 | 落地 |
|---|---|---|---|---|
| 1 | **秒级反馈** | 生成一次要 LabVIEW 规范化，秒级到十秒级 | 目标 <10 s/次；L1 离线（1–3 s）先筛 | M1/M2 |
| 2 | **增量编辑** | 只有整文件生成 + `vi_edit.py` 的 dump/wire/unwire/add-prim | 支持"改这个循环的阈值""把常量换成控件"等结构化编辑 | M3/M4（扩展 vi_edit） |
| 3 | **测试即代码** | 27 个用例手工登记，期望值自引用 | 生成 VI 时同时生成 test bench/断言；期望值独立 | M1 + M4-D2 |
| 4 | **标准库心智** | 无组件概念 | registry：AI 只能调用已登记组件（防幻觉）+ 每个组件带示例与 golden | M3 |
| 5 | **失败可解释** | "COM 假死"/"RPC 失败" | 失败阶段 + 可能原因 + 下一步命令 | M6 |
| 6 | **版本控制** | 无 git；VI 是二进制 | git + 每次生成记录 spec/IR + golden 快照；VI 可分解为 XML 文本 diff | M0 + M2 |
| 7 | **自然语言计划器** | 关键字正则路由（顺序敏感） | LLM → IR（受限 schema）→ 校验 → 生成；正则作 fallback | M6 |

---

## 9. 工具与插件（v2 更新）

### 9.1 本周必做
| 项 | 作用 | 备注 |
|---|---|---|
| git + `.gitignore` | 一切的前提 | `D:\Claude\Git\cmd\git.exe` |
| pytest + ruff + pre-commit | L0/L1 离线回归 + lint | 允许安装（待你拍板） |
| `tools\env_report.py` | 记录环境快照（含 LabVIEW/驱动/Python 版本） | 硬件/互操作排障的必需品 |

### 9.2 硬件/互操作侧
| 工具 | 用途 | 现状 |
|---|---|---|
| **NI-VISA**（免费） | VISA 会话（serial/USB/GPIB/TCP-SOCKET） | 很可能需安装（`SysWOW64\visa32.dll` 缺失） |
| **NI-DAQmx**（免费） | DAQ 采集 | 未装；无卡可用 MAX 模拟设备 |
| MAX | 设备配置/模拟设备/自检 | ✅ 已装 |
| **pyvisa + 自写 SCPI server** | **无硬件**时验证整条 VISA 链路 | 需 `pip install pyvisa`（可选） |
| 32 位 Python 3.12（若走 Python Node） | Python Node 位宽匹配 | 需下载安装；注意 32 位 wheel 生态较小 |
| LabVIEWCLI / LVCompare | 批量编译校验 / VI 语义比对 | ✅ 已装 |
| gRPC（LabVIEW Python Integration） | 64 位 Python 原生 RPC | 需 VIPM/NIPM 装包，暂缓 |

### 9.3 DSH skill（把知识变成可调用资产，仍是最划算的投资）
`labview-vi-heap`（heap/类型/错误码）、`labview-verify`（生成→验证手册+失败排查树）、`labview-template-extract`（提模板流程）、新增建议 `labview-interop`（VISA/Python/CLFN 组件用法与坑）。

### 9.4 明确不做
Docker 跑 LabVIEW；换掉 pylabview；NXG/gRPC-only 架构；pywinauto 拖拽；从字节级生成 VISA/PythonNode/CLFN 节点本身（用组件库代替）；numpy 直接进 Python 侧（不经桥）。

---

## 10. 风险登记（v2 新增项标 ★）

| ID | 风险 | 概率/影响 | 缓解 |
|---|---|---|---|
| ★R1 | **位宽不匹配**（32 位 LV + 64 位 Python）导致 Python Node 不可用 | 已发生/高 | 默认走 System Exec / TCP / gRPC；Python Node 需装 32 位 Python 后才启用 |
| ★R2 | NI-VISA 运行时缺失/版本不匹配，VISA 调用直接 6503 或超时 | 中/高 | 先装 NI-VISA 并用 S1 spike 验证；保留纯 TCP 通道作兜底 |
| ★R3 | 无真实仪器 → 无法端到端验证硬件路径 | 高/中 | SCPI 服务器 + MAX 模拟设备 + 虚拟串口，把"验证"与"硬件"解耦 |
| ★R4 | 任意 vi.lib 调用（CONP 递归）做不出来 | 中/高 | 兜底：手工组件库（GUI 搭 30 个 VI）+ 只做接线生成 |
| ★R5 | 组件库膨胀失控（每个需求加一个组件） | 中/中 | registry 评审 + 组件粒度规范（能力级，不超过 ~60 个） |
| R6 | 回归假绿（v1 P0-02/03） | 高/高 | M1 全部任务 |
| R7 | 不可再生资产丢失（`gen\scan`） | 中/高 | M0 冻结 + M2 迁 `data\` + sha256 |
| R8 | 重构破坏 heap 语义 | 中/中 | golden 快照 + 分批 + 每批全量回归 |
| R9 | polyIUse 6503 时间黑洞 | 中/中 | 2 天时间盒；文件读写继续走模板法 |
| R10 | 时间预算不足 | 高/中 | 严格排序：M0–M2 不可跳；M3 后按 spike 结果裁剪 |
| R11 | 文档/证据漂移（已发生断链） | 高/低 | 证据三元组 + 链接检查进 CI |

---

## 11. 需要你确认的信息（影响 M4/M5 的具体做法）

| # | 问题 | 为什么重要 | 我的默认假设（可改） |
|---|---|---|---|
| Q1 | **你手上有哪些硬件/仪器？**（串口设备、USB 仪器、GPIB、NI 采集卡、PLC/Modbus、还是暂时没有？） | 决定 A 轴先做 VISA 还是 TCP/串口；决定是否需要 DAQmx | 假设当前无真硬件 → 走 SCPI server + MAX 模拟设备验证 |
| Q2 | **Python 互操作首选哪条？** ①System Exec（64 位 Python 全生态，最稳）②Python Node（原生低延迟，需 32 位 Python）③gRPC（工程化最好，要装包） | 决定是否要装 32 位 Python、是否引入 gRPC 依赖 | 默认 ①，②③ 作为后续增强 |
| Q3 | **优先级排序**：先硬件、先跨语言、还是先"子VI/结构/文件"补齐？ | 决定 M4/M5 的先后与 North Star 的拆法 | 默认：先跨语言（Python）→ 再 VISA → 再结构/类型 |
| Q4 | **每周可投入时间**（决定 6–8 周估算的可行性） | 时间紧则只做 M0–M4 | 默认按业余 8–10 h/周估算 |

---

## 12. 本周动作（在等你回答 Q1–Q4 的同时可先做）

1. **M0**：git init + 冻结基线 + 修 `gen_verify_vbs.py` + GBK 输出 + `env_report.py`（半天到一天）；
2. **M1**：断言加强（`absent→fail`、期望独立、golden）——这是所有后续能力的护栏；
3. **S2 spike（不依赖硬件）**：用 System Exec 调 Python 输出 JSON，先证明"跨语言"这条最短路径通不通；
4. **装 NI-VISA**（若 Q1 有仪器）并跑 S1 spike；
5. **M2**：pyproject + pytest L0/L1 + 组件 registry 骨架（先登记 3 个 VISA/SystemExec/文件组件）。

---

## 附录：与 v1 计划的差异

| v1 | v2 |
|---|---|
| 路线图按"特征能力"排列（子VI → 结构 → 复杂类型 → 编排） | 重新排序为"**调用能力 → 互操作 → 硬件 → 结构/类型 → 编排**" |
| 把子VI 泛化当普通能力项 | 升级为 **keystone（M3）**：VISA/System Exec/DAQmx 全依赖它 |
| 无环境硬约束分析 | 新增：32 位 LabVIEW、无 32 位 Python、VISA 运行时可疑、DAQmx 未装 |
| 无路线选型 | 新增三条路线对比 + 组件库兜底方案 |
| 无硬件验证方案 | 新增 SCPI server / MAX 模拟设备 / TCP 原语三条"无硬件验证"路径 |
| 目标"L4 任意需求" | 目标改为 **North Star 演示 + 四轴能力**（可验收） |
