# LabVIEW Vibe Coding —— 总计划书 v1（审查结论 + 工程地基）

> ⚠️ **目标与能力路线已由 v2 取代**：`docs\MASTER_PLAN_v2_zh.md`（以"自然语言驱动硬件/互操作/子VI/文件"为终态重新排序路线）。本文件保留为**工程地基依据**（M0–M2、审查结论、风险登记），v2 的 M0–M2 直接引用本文。

> 编制：2026-10-21（Asia/Shanghai）｜项目根：`D:\labviewAI`｜宿主：LabVIEW 2025（32 位，COM `25.1f0`）
> 依据：`docs\review\A_codebase_audit.md`（代码审计）、`B_history_and_mechanisms.md`（历史与机制）、`C_verification.md`（环境与可验证性）、`D_tooling.md`（工具链），以及 Lead 亲自复核的仓库/主机事实。
> 本文件是"给下一位执行者（人/AI agent）看的作战计划"，不是进度汇报。

---

## 0. 一句话结论

**资产是真的、机制是真破译的、27/27 也是真跑出来的；但"可维护、可复现、可信"这三件事还没有——所以下一步不是继续加功能，而是先止血、再把回归变可信、然后才重构与扩能力。**

三个必须先纠正的认知偏差：

| 你可能以为 | 实测事实 | 证据 |
|---|---|---|
| 27/27 全绿 = 回归可靠 | 回归里 `absent`（核心块缺失）被判为通过；2 个用例的期望值来自被测自身 | `gen\scripts\diff_regress.py:160-161,166`（Lead 已亲自复核）；`gen\scripts\vibe.py:319-327`；`gen\scripts\batch_run.py:57-67` |
| 打包成便携包就"换机即可跑" | VBS 侧 6 处写死原项目绝对路径；`hold_lv.vbs` 静默失败；`gen_verify_vbs.py` 已损坏（GBK/丢字节）；默认 GBK 控制台下 `batch_run.py run` 会崩在第 7 例 | `C_verification.md §1`、`§3.4`；`A_codebase_audit.md §3.2` |
| 项目"缺的是功能" | 功能确实缺（子VI泛化/序列/簇），但更缺的是工程地基：无 git、无测试、无 lint、无 CI、无 provenance | `A_codebase_audit.md §6` P0-01；`C_verification.md §4` |

---

## 1. 审查结论摘要（按四个维度）

### 1.1 代码资产（A）
- 规模：**58 个 .py + 22 个 .vbs，Python 共 10,018 行**；`.vi` 全库只有 47 个（含 templates）。
- 结构真相：真正被复用的只有 **5 个枢纽**——`diff_regress`（22 处 import）、`prim_gen`（20）、`clip_add_prim`（16，名为"实验脚本"实为 XML SDK）、`lvibe_config`（15）、`fixtext`（7）；**38/58 脚本不可达**，但其中 22 个承载"代码里重建不出来"的领域知识。
- 亮点（要保留）：`lvibe_config.py` 的配置抽象是对的；全仓 Python 侧只有 1 处硬编码绝对路径（`lvibe_config.py:19`，属默认值可覆盖）；无裸 `except`。
- 债务：`GEN_DIR` 复制 16 处、`CSCRIPT` 14 处、cscript 封装 14 份（唯一无 timeout 的恰是核心 `diff_regress.py:35`）；`gen\scan` 3.16 MB 是**不可再生**资产（生成脚本路径已失效、源 VI 不在库）。

### 1.2 历史与机制（B）
- T1~T26 全部有据可查，机制已写成 15 条可执行条目（M1–M15）、10 条决策（D1–D10）、18 条失败教训（F1–F18）。
- 技术底座的核心（也是最贵的资产）：四层类型系统、新增控件 fPDCO+ddo 双 heap、分支=单信号多端点+黄金线表、常量大端编码、子VI iUse/polyIUse 链接、坏 VI 会让 COM 假死约 1 分钟。
- 关键提醒：这些知识目前**只存在于少数几个脚本和 100KB 的 REPORT.md 里**，没有变成"测试 + 模板 + skill"，这是最大的人才/资产单点。

### 1.3 环境与证据（C）
- 环境无硬伤：Python 3.12.10、pywin32 312、Pillow 12.2.0、lxml 6.1.1、LabVIEW 25.1f0、32 位 cscript 全部就位；**`requirements.txt` 漏了 lxml，且无版本锁**。
- 27/27 是真实执行（mtime 22:53:11–22:53:52 顺序推进、0 次重试、与上一轮 26/27 逐值一致），但**证据链缺 provenance**（没记 host/Python/LabVIEW/pylabview 版本），且 4/27 用例的 extract 目录是模板旧目录。
- 三个 P0 级坏点：`gen_verify_vbs.py` 损坏导致 `compileall` 失败；GBK 控制台下批量命令崩溃；文档引用的 `batch_20261021_210533.json` 根本不存在。
- **离线可跑的最低验证级 = L1**（已实测：对已生成 VI 重新 readRSRC 提取 + uid_graph 分析，objects=57/dangling=0/duplicates=0）；生成阶段（GEN）必须 LabVIEW 在跑，不可离线。

### 1.4 工具链（D）
- pylabview 是 **MIT**（不是 LGPL），许可不是阻塞项。
- **`LabVIEWCLI.exe`（25.1.0f405，含 RunVI/MassCompile/RunUnitTests/RunVIAnalyzer/CloseLabVIEW）与 `LVCompare.exe` 已经装在本机** `C:\Program Files (x86)\National Instruments\Shared\` 下——这意味着"加载校验/运行/VI 比对"可以不依赖自写 VBS。
- 工程化改造最小闭环约 **1.5 人日**（git 0.5 / ruff 0.25 / tests 0.5 / pre-commit 0.1 / CI 0.25 / 日志 0.1）。

---

## 2. 项目定位与终态目标（重新定义"做完"）

**终态（L4 定义，可验收）**：
> 用户说一句中文（例如"读一个 2D 文本文件，按列求均值并写成 CSV，用 3 组数据验证"）→ 系统自动产出**真实可运行**的 `.vi`，自动加载运行、断言结果，并把过程记录成可复现证据；失败时能给出**可定位的失败点**（哪一步/哪个机制），而不是"COM 假死"。

拆成 5 条可验收标准（缺一不算 L4）：

| # | 标准 | 当前状态 |
|---|---|---|
| G1 | 覆盖：常见结构/类型/子VI/文件 IO 都能生成 | 🚧 部分（表达式/循环/数组/Case/嵌套/3端子子VI/vi.lib 单端子/TAB 文件） |
| G2 | 可信：每个能力都有**独立断言**的回归用例，不假绿 | ❌ 未达（详见 P1） |
| G3 | 可复现：任意机器按文档 30 分钟内复跑基线，并带 provenance | 🚧 部分（便携包存在，但 VBS 硬路径/损坏脚本/GBK 崩溃） |
| G4 | 可维护：分层代码 + 测试 + lint + CI，新能力以插件方式加入 | ❌ 未达（单体脚本 + 无网） |
| G5 | 可交互：自然语言 → 任务计划 → 生成 → 验证 → 失败解释 闭环 | 🚧 部分（仅正则路由，无计划器、无失败解释） |

---

## 3. 关键判断与战略选择（10 条，含理由）

| # | 判断 | 理由 / 影响 |
|---|---|---|
| J1 | **继续走通道 A（pylabview 文件级），通道 B（G-AI/MCP/GUI）维持冻结** | A 已产出可验证成果；B 的失败模式（IG 异步循环秒退 + 必须人在 GUI）是结构性阻塞，投入产出比极差。B 只在"必须改用户已有工程"时才重启。 |
| J2 | **先修"可信回归"再重构** | 现在 27/27 是假绿，任何重构都没有护栏；必须先让断言独立、`absent→fail`、带 golden 快照。 |
| J3 | **把"生成器脚本集合"重构成 `lvibe` 包** | 58 个平铺脚本 + 5 个事实枢纽 → 包结构；否则每加一个能力就多一份 cscript 封装和路径常量。 |
| J4 | **用 LabVIEWCLI / LVCompare 逐步替换自写 VBS** | 22 个 VBS 里 11 个无人引用；自写 VBS 无超时、无错误码映射、跨机路径写死。CLI 是 NI 官方稳定入口。先做"并存"，验证等价后再切换。 |
| J5 | **polyIUse 6503 给 2 天时间盒，不通过就正式转模板法** | 该问题根因至今只是假设（多态映射 oMId 绑定丢失）；模板法已能覆盖文件读写需求。用时间盒避免无底洞。 |
| J6 | **子VI 泛化的第一优先级是"从 callee CONP 递归导入"，而不是先做 N 种端子模板** | 连接器不能文件级新建/改，模板法只能到 3 端子；真正的泛化点是"复用已有 VI 的连接器 + 按 CONP 建链接"。 |
| J7 | **路由从正则升级为"LLM 计划器 + 受限 schema"** | 现在 `detect_route` 是关键字正则，顺序敏感（"调用"会吞掉其他路由），无法覆盖长尾需求；vibe coding 的核心价值在"自然语言→结构化计划"。 |
| J8 | **数据资产与源码分离（`data/` + `build/cache/`）** | `gen\scan` 不可再生却混在源码树；`gen\extract` 可再生却 3.61 MB 入库会污染 git。 |
| J9 | **先加 3 个 DSH skill，再做 MCP** | skill 成本 1 小时/个，直接把 M1–M15 机制与验证手册固化；MCP 是锦上添花（需要长期维护的进程与权限边界）。 |
| J10 | **所有"能力宣称"必须附证据三元组**（命令 + 产物 JSON + 环境快照） | 项目已出现"文档引用不存在文件""skill 引用不存在脚本"的问题，必须用机制而不是自觉来保证。 |

---

## 4. 成熟度重估与目标

| 级别 | 定义 | 原自评 | 本次审查后重估 | 依据 |
|---|---|---|---|---|
| L0 | 能手工生成 VI | — | ✅ | 通道 A 已通 |
| L1 | 模板法（改参数） | 已超越 | ✅ | 13 个生成器 |
| L2 | 参数化生成（表达式/循环/数组/嵌套） | 达到 | ✅（但断言不可信） | 27 用例 |
| L3 | 领域全自动（数值/信号 + 常见结构，自动验证） | 基本达到 | 🚧 **L2.5**：能力面达到 L3，证据面只到 L2（假绿 + 无 provenance） | A P0-02/03；C §4 |
| L4 | 任意需求（复杂类型、任意 vi.lib、序列/事件、改已有工程） | 未达 | ❌ 未达（差距同原 ROADMAP，且多一条工程化差距） | — |

**结论**：一年期的真实坐标是 **"能力 L3 / 工程 L0"**。所以计划的资源分配是：**前 30% 修工程，50% 补能力，20% 做智能编排与产品化**。

---

## 5. 总体路线图（M0–M6）

> 时间以"有效工作日"计；每阶段末尾必须有可回归证据（见 §8），否则不算完成。

```
M0 止血(0.5-1d) → M1 可信回归(1-2d) → M2 工程化地基(2-4d) → M3 能力收口(5d)
                                                              ↓
                          M6 持续运营 ← M5 智能编排(5-10d) ← M4 结构与复杂类型(5-10d)
```

### M0 止血与冻结（0.5–1 天）｜不碰功能代码
| 任务 | 内容 | 验收 |
|---|---|---|
| M0-1 | `git init` + `.gitignore`（`gen/out`、`gen/verify`、`gen/tmp`、`gen/extract`、`__pycache__`、`*.vi.bak*`）+ 首次提交（含全部 .py/.vbs/templates/docs） | `git log --oneline` 有 1 个 commit；`git status` 干净 |
| M0-2 | 基线冻结：把 `gen\verify\batch_20261021_225353.json` 复制到 `docs\baselines\` 并记 sha256，写入 `docs\BASELINE.md` | 文件存在 + 哈希可校验 |
| M0-3 | 修 `gen\scripts\gen_verify_vbs.py` 编码损坏（重写为 UTF-8 或删掉并归档） | `python -m compileall gen\scripts` exit=0 |
| M0-4 | 修 GBK 控制台崩溃（统一输出层：`sys.stdout.reconfigure(encoding="utf-8", errors="replace")` 或包一层 `console.py`） | 在 `chcp 936` 下 `batch_run.py run` 不崩（可用 `--only prim_add` 先验） |
| M0-5 | 环境快照工具 `tools\env_report.py`：记录 OS/Python/LabVIEW 版本/pylabview/依赖版本/时间 | 产出 `gen\verify\env_*.json`，被 batch 报告引用 |

**需要用户在场**：M0 不需要（M1-4 需要打开 LabVIEW）。

### M1 可信回归（1–2 天）｜这是整个计划的"地基混凝土"
| 任务 | 内容 | 验收 |
|---|---|---|
| M1-1 | `diff_regress.py:166` 把 `absent` 判为 fail；`rdx` 段从"main.xml 存在"升级为"关键块齐套（BDHb/FPHb/CONP 等）" | 故意删块 → 用例变红（负向测试） |
| M1-2 | 期望值独立化：删除来自 `t6c_baseline.json` 的自引用期望；每个用例期望值写成**解析式常量**（如 `(4,2)→102` 用注释说明公式） | 期望值不再读被测产物 |
| M1-3 | golden 快照：为 27 用例记录 BDHb/FPHb 的 sha256 到 `verify/golden/`；改动后差异需显式接受 | `--only` 单跑即可比对 |
| M1-4 | **开 LabVIEW 复跑全量 27/27 + smoke 12**，产出带 provenance 的新基线 `batch_<ts>.json`（含 env_report 引用） | 新基线 ≥27/27 且含 provenance 字段 |
| M1-5 | 现有 4 个 extract 旧目录的用例改为真实提取 | 报告里 gen.extract 目录时间戳与当次一致 |

**DoD**：新基线可复现、期望值独立、负向测试能变红 → 之后所有重构才有护栏。

### M2 工程化地基（2–4 天）
| 任务 | 内容 | 验收 |
|---|---|---|
| M2-1 | `pyproject.toml`（项目元数据、ruff、pytest）+ `requirements-dev.txt`；`requirements.txt` 补 `lxml`、锁版本 | `pip install -e .` 可装；`ruff check` 0 error（先只 check 不 format） |
| M2-2 | 包结构落地 `lvibe/{config,core,knowledge,generators,verify,cli}`（先搬配置/超时/编码三类共性，不动 heap） | 27/27 保持 |
| M2-3 | 唯一 cscript 封装 `lvibe/verify/runner.py`（timeout/编码/错误码映射/返回 dataclass），替换 14 份 | `grep -c "cscript" gen\scripts\*.py` 只剩 1 处 |
| M2-4 | 数据资产迁移：`gen\scan`→`data\catalog\`（入 git + MANIFEST + sha256），`gen\extract`→`build\cache\`（gitignore） | 迁移后 27/27 仍绿 |
| M2-5 | pytest：L0/L1 用例（无 LabVIEW 可跑）≥15 个：`detect_route`、`numbers`、`compute_expr`、常量字节编码、readRSRC 提取、uid_graph 断言、manifest jsonschema | `pytest -q` 全绿 |
| M2-6 | pre-commit（ruff + 编码检查 + 禁止写死 `D:\Users\user`）+ Windows CI 只跑 L0/L1 | CI 绿灯 |
| M2-7 | 统一日志（`logging` + `[vibe]`/`[batch]` 前缀 + `--verbose`） | 日志可落文件 |

### M3 能力收口（约 5 天）
| 任务 | 内容 | 验收 |
|---|---|---|
| M3-1 | **polyIUse 6503 结案（时间盒 2 天）**：按"缺 error cluster / refnum 初始化 / 连接器类型 / 规范化"逐项排除；不通过则正式把 `file_gen` 模板法写成官方路径并在文档标注 | 要么运行成功，要么有书面结案记录 |
| M3-2 | 文件能力参数化：分隔符（TAB/逗号）、横/列（转置）、追加/覆盖、格式（`%.3f`）、路径参数化 | 4 个新回归用例 |
| M3-3 | 子VI 泛化 A：任意端子数模板（2/4/5 端子）+ `call_gen` 通用化 | ≥3 个新用例 |
| M3-4 | 子VI 泛化 B：从 callee `CONP` 递归导入 + `<vilib>` 链接，支持任意 vi.lib 函数 | 2 个 vi.lib 用例（如 Spreadsheet String to Array） |
| M3-5 | 调用链：一个顶层 VI 调多个子VI（含 error 线串联、iUse 显示标签修复） | 1 个回归用例 |

### M4 结构与复杂类型（5–10 天）
| 任务 | 内容 | 验收 |
|---|---|---|
| M4-1 | Flat/Stacked 序列（`flatseq_template.vi` 待建 → `seq_gen.py`） | 1 个用例 |
| M4-2 | 结构组合参数化：Case 套 For、While+Case、嵌套方向/阈值全参数化 | 2 个用例 |
| M4-3 | Event 结构（先 Timeout 自治版）；Timed Loop 视用户意愿 | 1 个用例 |
| M4-4 | 簇/枚举：类型表 + FP 控件三件套 + BD 端子；Path/数组/簇控件克隆（T5 遗留） | 2 个用例 |
| M4-5 | 公式节点 / CLFN（先纯声明级，不保证运行） | 1 个用例或标注"仅生成" |

### M5 智能编排与产品化（5–10 天）
| 任务 | 内容 | 验收 |
|---|---|---|
| M5-1 | **LLM 计划器**：中文需求 → JSON 计划（`{goal, blocks[], values{}, verify{}}`，受限 schema）→ 现有生成器编排；正则路由降级为 fallback | 20 条自然语言用例 ≥18 条正确落到计划 |
| M5-2 | 失败解释器：把 VERDICT/错误码/日志归一成"失败阶段 + 可能原因 + 下一步命令" | 人为制造 5 类失败，均给出可操作提示 |
| M5-3 | 一句话→复杂 VI 编排（多结构 + 子VI + 文件 + IO） | 3 个复合用例端到端 PASS |
| M5-4 | 文档/手册/DSH skill 固化；回归扩容到 50+；CI 全量 | 文档与代码一致（链接检查脚本） |

### M6 持续运营
- 每轮"能力宣称"必须附证据三元组；每季度复核一次 LabVIEW 版本兼容（32 位退场风险）、依赖版本、CI 绿灯率。

---

## 6. 插件与工具链方案（用户问题"需要哪些插件"的直接回答）

分四层，按"对本项目的杠杆率"排序。完整细节与命令见 `D_tooling.md`。

### 6.1 第一层：我们自己的 AI 能力（DSH skill，本周就能做，最划算）

| 插件 | 作用 | 为什么需要 | 成本 | 何时 |
|---|---|---|---|---|
| `labview-vi-heap`（skill） | VI 二进制/heap/block/RSRC 知识 + 错误码速查（6503/5574/6890→1390/5005） | 目前这些知识只在 REPORT.md 与几个脚本里；新 agent 每轮都要重新挖 | 2–3 h | M0/M1 |
| `labview-verify`（skill） | 生成→回提取→UID→加载→运行→读回的**操作手册 + 判定表 + 失败排查树** | 验证是最高频动作，也最容易做错（假绿） | 2 h | M1 |
| `labview-template-extract`（skill） | 从已有 VI 提取模板的标准流程（readRSRC→挑块→改名→修复→规范化） | 每次扩能力都要用；旧 SKILL.md 已过期 | 1–2 h | M2 |
| `labview-file-io`（可选 skill） | 文件读写模板法 + polyIUse 现状 | 对应 M3-1/M3-2 | 1 h | M3 |
| 现有 `diagnose-windows-sandbox-acl` | 已在本地解决过 DSH 写 `docs\` 被拒的问题（本机已验证） | 环境类故障复用 | 0 | 随时 |
| 现有 `reverse-engineer-anything` | 逆向 LabVIEW 产物/CLI 行为的一次性任务 | 边缘有用，不作主力 | 0 | 按需 |

> 迁移动作：把 `C:\Users\user\.config\opencode\skills\labview-vibe-coding\SKILL.md` 与旧项目的 `labview-vibe\SKILL.md` 合并重写，落到 `C:\Users\user\.dsh\skills\labview-vibe\SKILL.md`（旧文里的 `labview_vibe.py`、`gen\REPORT.md` 路径均已失效）。

### 6.2 第二层：LabVIEW 侧自动化（替代自写 VBS，收益最大但需实测）

| 工具 | 现成？ | 用途 | 备注 |
|---|---|---|---|
| **LabVIEWCLI.exe**（25.1.0f405） | ✅ 已装 `Shared\LabVIEW CLI\` | `MassCompile` 做"能否加载"的静态校验；`RunVI` 做执行；`RunUnitTests` 后续接测试框架；`CloseLabVIEW` 清理 | 可替代一半 VBS；**参数需实测**（D 文档有 13 处"待核实"） |
| **LVCompare.exe**（1.0） | ✅ 已装 `Shared\LabVIEW Compare\` | 生成 VI 与 golden VI 的**可视化/命令行差异**，比字节 sha256 更懂语义 | 用于 M1-3 之后 |
| VI Server（ActiveX，32 位 cscript） | ✅ 现有 | 读写前面板值、运行 VI | 保留，但收敛到唯一封装 |
| VI Tester / JKI Caraya | ❌ 未装 | 在 VI 内部做断言（长期） | 暂缓，依赖 NI 包管理与许可确认 |
| 自建 **LabVIEW MCP**（9 工具：status/launch/open/run/read_fp/save/compare/close/quit） | ❌ | 让 AI 直接操作 VI，替代 VBS 往返 | 暂缓到 M5；设计原则：白名单、只读优先、audit、先 `--dry-run` |

### 6.3 第三层：仓库工程化（无 LabVIEW 也能跑，M2 必做）

| 工具 | 作用 | 安装 | 备注 |
|---|---|---|---|
| **git** | 版本控制（当前完全没有） | 已有 `D:\Claude\Git\cmd\git.exe` | 本地 init 即可，远端另议 |
| **ruff** | lint（替代 pyflakes/flake8/isort） | `pip install ruff` | 先只 `check` 不 `format`，exclude `lib/pylabview` |
| **pytest** | L0/L1 离线回归（现在的"回归"必须开 LabVIEW） | `pip install pytest` | M2-5 的 15 个用例 |
| **pre-commit** | 提交前跑 ruff + 编码 + 禁止写死路径 | `pip install pre-commit` | 防回归腐蚀 |
| **jsonschema** | 校验 `gen\manifests\*.json`、catalog schema | 已随 lxml 环境可用 | 数据资产治理 |
| **GitHub Actions（windows-latest）** | CI 只跑 L0/L1（无 LabVIEW 的子集） | 0 成本 | CI 永不跑 L2（需要 LabVIEW 许可） |
| pyright / mypy | 类型检查 | 可选 | 现有代码大量 `Any`/动态 XML，先不上 |
| typer / pydantic-settings | CLI/配置现代化 | 可选 | 现有 `argparse` + `lvibe_config` 已够用，**不建议**先换 |

### 6.4 明确"不要引入"清单
- **Docker/Linux CI 跑 LabVIEW**：LabVIEW 不支持容器化运行 32 位 COM，徒增复杂度。
- **把 pylabview 换成别的库**：市面上没有等价能力，pylabview（MIT）就是这个项目的地基。
- **直接用 LabVIEW NXG / gRPC**：NXG 已停止维护，与本项目文件格式不兼容。
- **pywinauto / UI Automation 做 GUI 拖拽**：脆弱且与"绕过 GUI"的初衷冲突，只在通道 B 复活时作为最后手段。
- **numpy**：当前完全未使用（D 已核实），不要为了"看起来专业"引入。
- **重写 CONP/连接器为文件级新建**：已验证不可行（B 机制 M9），不要重复踩坑。

---

## 7. 验证策略（贯穿全计划）

### 7.1 L0–L4 验证梯度（来自 C §7）

| 级 | 做什么 | 需要 LabVIEW？ | 成本 | CI 可用 | 覆盖用例 |
|---|---|---|---|---|---|
| L0 | 语法/编码/import/静态 schema（`compileall`、ruff、jsonschema、golden sha256） | ❌ | 秒级 | ✅ | 全部 |
| **L1** | **离线结构验证**：readRSRC 回提取 + `uid_graph`（dangling/duplicates）+ 关键块齐套 | ❌（已实测可行） | 1–3 s | ✅ | 全部 27 |
| L2 | LabVIEW 加载（加载即校验，不运行） | ✅ | 2–5 s | ❌ | 全部 |
| L3 | 运行 + 读回断言（含文件类读盘、vi.lib 语义） | ✅ | 1–3 s/例 | ❌ | 全部 |
| L4 | golden 语义 diff（LVCompare）+ 跨版本回退验证 | ✅ | 5–10 s | ❌ | 关键 5–10 例 |

**落地要求**：`pytest -m "not labview"` 必须覆盖 L0/L1；`batch_run.py` 覆盖 L2/L3；每次改动至少给 L0/L1 绿灯 + 相关 L3 用例绿灯。

### 7.2 证据三元组（每次"能力宣称"必须附）

1. **命令**（可复制，含参数）；
2. **产物**（JSON/报告文件路径 + sha256）；
3. **环境快照**（`env_report.py` 输出：OS/Python/LabVIEW/pylabview/依赖版本/时间）。

---

## 8. 风险登记册

| ID | 风险 | 概率/影响 | 触发信号 | 缓解 |
|---|---|---|---|---|
| R1 | 回归假绿 → 重构破坏语义而不自知 | 高/高 | 改代码后 27/27 依旧全绿但 VI 打开异常 | M1 全部任务：`absent→fail`、期望独立、golden 快照、负向测试 |
| R2 | `gen\scan` 等不可再生资产丢失 | 中/高 | `gen\scan\*.json` 缺失或 sha256 变化 | M0 冻结 + M2-4 入 git + MANIFEST |
| R3 | 环境单点（Win + LabVIEW 2025 32 位 + 用户机器） | 高/中 | 换机/升级 LabVIEW 后 COM 版本不匹配 | L0/L1 离线门禁 + env_report + CI；LabVIEW 侧只依赖 CLI/VIServer 稳定接口 |
| R4 | 坏 VI 让 COM 假死 1 分钟，拖垮批量 | 中/中 | 批量耗时突增、`RPC 失败` | 先静态校验（L1）再碰 COM；runner 统一 timeout；每次只提交一个 VI 到宿主 |
| R5 | polyIUse 6503 无解，时间黑洞 | 中/中 | 2 天内无新证据 | 时间盒 + 模板法正式化（M3-1） |
| R6 | 重构改坏 heap 语义 | 中/中 | golden 快照 diff 大面积变化 | 分批 B0–B6、先修断言、每批全量回归 |
| R7 | LLM 计划器不可控/幻觉生成错误计划 | 中/中 | 计划 JSON 校验失败率 >20% | 受限 JSON schema + 生成器能力白名单 + 校验失败回退正则路由 |
| R8 | NI 许可/条款（vi.lib 模板内含 NI 内容、MCP 自动化） | 低/中 | 分发模板/打包给他人 | `gen\templates` 只含自建骨架；vi.lib 调用走链接不复制；MCP 暂缓 |
| R9 | 时间预算不足（个人项目） | 高/中 | M0/M1 未按时完成 | 严格优先级：M0/M1/M2 不可跳过；M4/M5 可延后 |
| R10 | 文档与代码漂移（已发生 4 处） | 高/低 | 文档链接失效 | 链接检查脚本进 CI；文档改动与代码同 PR |
| R11 | 本机 DSH 沙箱写入限制（`gen\` 无 Low 完整性标签，confined 写被拒） | 中/低 | `UnauthorizedAccessException` 写 `gen\...` | 已记录修复命令（ACL 脚本 + `icacls /setintegritylevel`）；涉及 `gen\` 的写操作先授权 |
| R12 | 证据链断（引用不存在的基线文件，已发生） | 高/低 | 文档引用路径 Test-Path=False | 基线归档到 `docs\baselines\` + M6 复核 |

---

## 9. 项目治理（防止"越做越乱"）

1. **分支/提交**：trunk 分支 + `feat/<能力>`；提交信息 `[Mx-y] 动词 + 对象`；每批改动 = 1 个 commit + 回归证据。
2. **目录标准**（M2 后）：
   ```
   lvibe\            # 运行时代码（包）
   tools\            # 一次性侦察/诊断脚本，不进运行时
   data\             # 不可再生知识资产（catalog/donors），带 MANIFEST+sha256
   gen\templates\    # 自建模板 VI（入 git）
   gen\out|verify|tmp|extract   # 运行产物（gitignore）
   docs\             # 文档；docs\review\ 审查；docs\baselines\ 基线；docs\rounds\ 每轮报告
   tests\            # pytest L0/L1
   ```
3. **每轮交接模板**（`docs\rounds\R<date>_<topic>.md`）：目标 / 改了什么 / 证据三元组 / 遗留 / 下一轮第一步。
4. **文档一致性**：所有文档里的命令与路径由 `tools\check_docs_links.py` 校验（进 CI）。

---

## 10. 需要你（用户）拍板的 6 件事

| # | 决策 | 选项 | 我的建议 |
|---|---|---|---|
| D-1 | git 与远端 | 本地 init / 私有远端（GitHub/Gitee）/ 不做 | **本地 init 立刻做**，远端可选 |
| D-2 | 允许安装开发依赖（pytest/ruff/pre-commit） | 允许 / 只用标准库 | **允许**（无它们就没有离线回归） |
| D-3 | LabVIEW 复跑窗口 | 你指定时间 / 我列命令你执行 | M1-4 需要你开 LabVIEW，至少 30 分钟 |
| D-4 | polyIUse 6503 | 2 天时间盒 / 直接转模板法 | **2 天时间盒**，到期即转模板法 |
| D-5 | 自建 LabVIEW MCP | 做（1–2 天）/ 暂缓 | **暂缓到 M5**，先做 3 个 skill |
| D-6 | 是否允许修改过期文档/旧 SKILL | 允许（展示 diff）/ 只新增 | **允许**（与代码同 PR，diff 可查） |

---

## 11. 下一步（本周执行顺序，按天）

| 天 | 动作 | 产物 |
|---|---|---|
| D1 上午 | M0-1 M0-2 M0-5：git init + 基线冻结 + env_report | 首个 commit、`docs\BASELINES.md`、`env_*.json` |
| D1 下午 | M0-3 M0-4：修损坏脚本 + GBK 输出 | `compileall` 绿；`--only prim_add` 在 GBK 控制台通过 |
| D2 | M1-1 M1-2 M1-3：断言加强 + 期望独立 + golden | 负向测试变红；golden 目录 |
| D2 晚 | M1-4 M1-5：开 LabVIEW 复跑全量 | 带 provenance 的新基线 |
| D3–D4 | M2-1 M2-2 M2-3：pyproject/包结构/runner 统一 | 27/27 保持 + ruff 0 error |
| D5 | M2-4 M2-5 M2-6：数据迁移 + pytest + pre-commit/CI | `pytest -q` 绿、CI 绿 |
| 周末 | 3 个 DSH skill 落地（labview-vi-heap / labview-verify / labview-template-extract） | `C:\Users\user\.dsh\skills\` 下 3 个目录 |

> M3 之后按 §5 推进；每完成一个 M，按 §9.3 写一轮报告，并把"能力宣称"换成"证据三元组"。

---

## 附录 A：命令速查（当前可用）

```powershell
# 环境自检（需 LabVIEW 已开）
cd D:\labviewAI ; python setup_check.py

# 一句话生成 + 验证
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONUTF8='1'
python gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"

# 全量回归（27 用例，需 LabVIEW）
python gen\scripts\batch_run.py run            # 建议先 chcp 65001 或经 run.bat 包装

# 单用例
python gen\scripts\batch_run.py run --only prim_add

# 离线静态检查（无需 LabVIEW，M0 后可用）
python -m compileall -q gen\scripts
cd lib\pylabview ; python readRSRC.py -x -n -v <vi>   # 必须在其目录执行
```

## 附录 B：证据索引

| 主题 | 文档 | 关键位置 |
|---|---|---|
| 代码结构/重复/重构方案 | `docs\review\A_codebase_audit.md` | §1.2、§2.1、§5.3、§6 P0 |
| 机制知识（M1–M15） | `docs\review\B_history_and_mechanisms.md` | §2、附录 A 错误码 |
| 27/27 证据解剖 | `docs\review\C_verification.md` | §4.1–4.7、§7 |
| 工具链/命令/模板 | `docs\review\D_tooling.md` | §2、§5、§6 |
| 项目原计划 | `docs\ROADMAP_zh.md` | §六 阶段 1–5 |
| 开发全过程 | `docs\REPORT.md` | 按 T 编号检索 |

## 附录 C：术语

- **通道 A**：pylabview 直接读写 `.vi`（RSRC/XML/heap）生成 VI。
- **通道 B**：G-AI / MCP / VI Scripting 在 LabVIEW GUI 内操作（已冻结）。
- **规范化（normalize）**：生成后让 LabVIEW 保存一次，重算线表等派生数据。
- **RDX/UID/RUN**：回提取 / UID 图检查 / 运行读数三段验证。
- **golden**：经人工确认的正确 VI 或关键块哈希，用于回归比对。
