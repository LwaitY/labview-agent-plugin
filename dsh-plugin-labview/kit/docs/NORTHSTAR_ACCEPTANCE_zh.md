# North Star 验收标准（客观判据，2026-10-22）

> 目的：把"项目做成了没有"从主观感觉变成可勾选的判据。
> 只有在本文 **全部 A 级判据** 满足、且每条都有落盘证据时，才允许把本目标标记为完成。
> 任何"看起来对/应该可以/用户说 OK"都不算证据（对应 D-015：不接受自证式通过）。
>
> **当前状态不要手写**：跑 `python -X utf8 tools\acceptance.py` 生成
> [`docs/ACCEPTANCE_STATUS_zh.md`](ACCEPTANCE_STATUS_zh.md)（机器判定的 ✅/❌/⛔ + 每条的复跑命令），
> `--check` 可直接判"状态文档是否过期"。本文只定义**判据**，状态以生成文档为准。

## 0. 目标定义

用户原话（m00268）：

> 能通过自然语言让 AI 在 LabVIEW 中做一些调用外部硬件，或者连接 Python 等其他编程语言，做一些子 VI 和函数、结构、文件的写入和调出即处理，以及基本的编程和整合功能，尽量贴近于现在 Python 或 C 语言那样的 vibe coding。

拆成四条能力轴：

| 轴 | 含义 | 当前状态 |
| --- | --- | --- |
| A 硬件 | VISA/SCPI/串口/TCP 真实或模拟仪器读写 | 🟡 离线 Kit 完成；`visa.*` 需 32 位 NI-VISA；TCP 直连可走 |
| B 跨语言 | LabVIEW → Python（System Exec 契约） | 🟡 契约 + runner 完成；VI 侧调用未生成 |
| C 编程构造 | 子VI/函数/结构/文件读写 | 🟡 单表达式/循环/Case/文件模板法可用；任意端子数调用未打通 |
| D 整合 | 一句话 → 计划 → 生成 → 自动验证 | 🟡 计划契约闭合（D-015）；生成侧受 C 轴阻塞 |

## 1. A 级判据（缺一不可）

| # | 判据 | 证据形态（必须落盘） | 验证命令 | 现状 |
| --- | --- | --- | --- | --- |
| A1 | 一句中文需求 → 计划 JSON，且**机器裁决**通过 | `gen\tmp\plan_*.json` + `plan_validate --json` 的 `verdict/blocked_justified/codes` | `python -X utf8 tools\plan_validate.py gen\tmp\plan_demo.json --json` | ✅ 已达成（rc=0，blocked_justified=true） |
| A2 | 计划 → 真实可加载 VI（无 6503/5574/0x2） | `gen\out\*.vi` + G2 日志 + `PASSBACK.md` | `g2.bat` 六步 | ⬜ 待 G2 |
| A3 | 生成的 VI **运行**并产出正确数值 | `gen\verify\g2_<ts>\batch.log` + batch summary `total=pass` | 同上 | ⬜ 待 G2；历史上 27/27 属旧基线 |
| A4 | 硬件轴端到端：读 10 次 → 均值/标准差 → 落 CSV | 生成 VI + 运行日志 + CSV 文件 + 数值比对 | `g2.bat` + `instr_cli.py sim` | ⬜ 需 C 轴 + G2 |
| A5 | 跨语言轴端到端：VI → System Exec → Python → JSON 回传 | 同上 + pybridge 契约字段（ok/result/error.code） | 待 `northstar` 计划可生成 | ⬜ 需 C 轴 + G2 |
| A6 | 失败可解释、不假绿：阻塞项必须列出可执行下一步 | `PREFLIGHT=BLOCKED`/`verdict=blocked` + `blocked_reasons[]` + 建议命令 | `tools\preflight.py --json` | 🟡 preflight 在本轮 task-33 |
| A7 | 全离线门禁一键可复跑且全绿 | `gen\verify\offline_<ts>\REPORT.md` | `python -X utf8 tools\offline_gate.py` | ✅ 15 步 PASS（2026-10-22 21:10） |
| A8 | 可复现：golden 快照校验 + 无人工步骤（除"打开 LabVIEW"） | `golden.py check` 结果 + BASELINES S1 段 | `python -X utf8 gen\scripts\golden.py check` | ✅ 28/28 快照；S1 已于 2026-11-04 回填（真机 G2，batch 27/27） |

## 2. B 级判据（L3 领域全自动，达成即"能用"）

| # | 判据 | 现状 |
| --- | --- | --- |
| B1 | 任意端子数（≥4）vi.lib 调用可规划 + 装配 | 🟡 plan 侧 task-31 / 装配侧 task-34 |
| B2 | 6 张采样 VI 登记进 `components\samples.json`，comp_fab 可自动装配 P0 组件 | ⬜ 需用户在 GUI 建样本 |
| B3 | String/Path/Error Cluster 隧道有样本并被验证 | ⬜ 硬边界（task-29/task-34） |
| B4 | 结构扩展：序列/事件/For+Case 嵌套全参数化 | ⬜ M5 |
| B5 | 组件库达 30 个且 ≥80% `verified=true` | ⬜ registry 现 0/14 |

## 3. 明确**不**作为验收项（避免无限扩张）

- 任意 LabVIEW 原生节点的字节级生成（已定战略为"组件库 + 胶水生成"，见 `docs\MASTER_PLAN_v2_zh.md` §1）。
- 改写用户已有工程/GUI 级操作（通道 B 冻结）。
- 不装 32 位 Python 情形下的 Python Node（已选 System Exec，D-003）。

## 4. 判定流程（谁来判）

1. 用户跑 `g2.bat` → 回贴 `PASSBACK.md` 6 行；
2. 用户照 `docs\G2_SAMPLING_WORKSHEET_zh.md` 建 6 张采样 VI → `tools\samples.py add/validate`；
3. Lead 跑 `tools\offline_gate.py` + `tools\preflight.py`，把数字填进 `docs\BASELINES.md` 的 S1；
4. 按本文 §1 逐条勾选；**任一条无落盘证据即视为未达成**。

## 5. 与目标（goal）的关系

本目标的完成条件 = §1 全部 A 级判据有证据 + §2 中 B1、B2 达成（即"任意 vi.lib 调用"这条 M3 主线可见）。
其余 B 级、M5/M6 属于"做得更好"，不阻塞目标完成。
