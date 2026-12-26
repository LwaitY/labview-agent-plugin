# B. 历史时间线与技术机制知识库

> 用途：下一位 agent 的上手圣经；同时作为总计划书"技术底座"章节的底稿。
> 编写方式：只读阅读 `docs\` 全部 8 份文档 + 外部 `labview-vibe\gen\` 的规划/交接文档，压缩重组；未运行任何 LabVIEW/VBS/COM 命令。
> 结论纪律：**已验证事实**（有 JSON/逐字节/运行向量为证）与**作者假设**（文中明确写"假设/推测/未验证"）严格区分。
> 快速上手直接跳 [§6 一页 primer](#6-一页-primer新-agent-10-分钟)。

## 目录

- [§0 一句话现状](#0-一句话现状)
- [§1 T1~T26 时间线表与演进拐点](#1-t1t26-时间线表与演进拐点)
- [§2 技术机制知识库（M1–M15）](#2-技术机制知识库m1m15)
- [§3 决策与理由（D1–D10）](#3-决策与理由d1d10)
- [§4 失败与教训（F1–F18）](#4-失败与教训f1f18)
- [§5 遗留债与未验证项](#5-遗留债与未验证项)
- [§6 一页 primer（新 agent 10 分钟）](#6-一页-primer新-agent-10-分钟)
- [§7 能力宣称 vs 证据强度](#7-能力宣称-vs-证据强度)
- [附录 A 错误码速查](#附录-a-错误码速查)
- [附录 B 参考文档与证据位置索引](#附录-b-参考文档与证据位置索引)

---

## §0 一句话现状

通道 A（Python 直写 `.vi` 二进制/XML + LabVIEW 规范化）已能全自动生成并**运行验证**表达式/For/While/数组/Case/嵌套/子VI/vi.lib 调用/文件读写/禁用结构。基线回归 **27/27**：`gen\verify\batch_20261021_225353.json`（本次实读：`total=27, pass=27`；注意 `ROADMAP_zh.md`/`PACKAGE_MANIFEST.md` 引用的 `batch_20261021_210533.json` **在便携包内不存在**，见 §7）。入口 `run.bat run --req "..."`（即 `gen\scripts\vibe.py`）。
通道 B（G-AI / MCP / VI Scripting 绑定敏感节点）**已冻结**，仅留档。
宿主：**LabVIEW 2025 (32 位)**，COM ProgID `25.1f0`；用户自开的 LabVIEW 2023 实例（曾 PID 50092）**禁止触碰**。

---

## §1 T1~T26 时间线表与演进拐点

| # | 主题 | 方法（手段/通道） | 结果 | 关键产出 |
|---|---|---|---|---|
| T1 | 原语库扫描与运行验证 | pylabview 扫描 1721 个 VI | 通过：181 种原语键 / 9040 实例；抽验 31 个 0 失败 | `gen\scan\prim_lib.json`、`T1_CATALOG.md` |
| T2 | wireTable 连线路径 | 手写线表编码 → 改为"LabVIEW 规范化" | 验收达成；**格式解码部分成功** | `t2_norm*`、`save_vi.vbs` |
| T3 | For 循环克隆 | 克隆 `add` 样本 forLoop 子树 + SR | 通过：N=100→4950 等 6/6 | `loop_gen.py` |
| T4 | JSON DAG 定稿 + 端子名索引 | flow_gen + terminals_index | 通过 | `terminals_index.json`（IN_A=62/IN_B=89/RESULT=203） |
| T5 | 骨架程序化（控件三件套） | 克隆 FPHb fPDCO + BD fPTerm + 类型槽 | 通过（仅两控件骨架） | `skeleton_gen.py`、`skeleton_io.vi` |
| T6 | 数值常量克隆 + 子VI/Case 侦察 | bDConstDCO + ConstValue | 常量通过；子VI/Case 侦察完成 | `plan_const`、扫描 refs |
| T6b | Case 结构（`select`） | 克隆 `scan\refs\case1` 子树 | 通过（布尔 2 帧） | `case_gen.py` |
| T6c | 子VI 调用（iUse + type_import） | 克隆 iUse donor + 建 LIvi/VIVI/IUVI | 通过：`(4,2)→102` 等 | `subvi_gen.py`、`type_import()` |
| T7a | 批量验证流水线 | GEN/RDX/UID/RUN 四段 | 12 用例 29.7s 全绿 | `batch_run.py`、`verify\batch_*.json` |
| T7b | 跨版本回退（backport） | 改 LVSR.Version + vers 段后重建 | 4 类 VI × 7 版本 = 28/28；**下限 15.0** | `backport.py` |
| T8 | 属性/调用节点侦察 | 克隆 propNode | **失败**：oMId 被规范化重置 → BadNode=1 → 6503 | 侦察记录、G-AI 发现 |
| T8a | VI Scripting 启用 + G-AI 通道 | COM 直调 G-AI tools | 打通：17/17 工具接口提取 | `scan\refs\gai_tools\` |
| A1 | 卡点重定性 | AB 错误列表读取装置 + 静态分析 | 排除"XNode 指纹损坏"；真缺失=DQMH | 诊断结论（`REPORT.md:1016`） |
| A1b | DQMH 部署 + MCP 根因 | 离线部署 vipc + 链上采样 | **部分**：Start Module RUN=0；IG 5 文件 5502 未解 | 根因链（`REPORT.md:1054`） |
| T9 | 数学原语扩展 | 扫 resID 1210 族 | 通过：13 原语，回归 15/15 | prim_lib 44 原语；**宿主迁 2025** |
| T10 | While 循环 | 克隆 whileLoop + SR | 通过：N=100→5151 | `while_gen.py`（**该节报告乱码**） |
| T11 | 数组求和 | 模板法（用户建模板） | 通过：SUM([1,2,3])=6 | `array_gen.py`（**该节报告乱码**） |
| T12 | 中文需求流水线 P4 | `vibe.py run --req` 路由 + 冒烟 | 通过：9/9 | `vibe.py` |
| T13 | 结构工具箱 S0 + Diagram Disable S1 | donor 清点 + 模板法 | 阶段达成（语义验证=禁用帧不参与编译） | `structure_kit.py`、`disable_gen.py` |
| T14 | 结构侦察补充 | 静态提取 + 重建 | 信息：层叠/平铺同为 `flatSequence`；Timed Loop 可行 | `structure_inventory.json` |
| T15 | 数组族扩展 | `array_gen --key` 换原语 | 通过：PRODUCT [1,2,3]=6 | resID 190x 族清单 |
| T16 | Array Max&Min（捷径） | 只换 key 保留 2 端子 | **失败**：端子角色反 + 4 出不可省 | 必需 4 输出模板的结论 |
| T17 | Array Max&Min（程序化） | 加类型槽 + 3 指示器 | 值正确但**控件命名阻塞**（后被 T20 解开） | `maxmin_gen.py` 早期版 |
| T18 | Array Max&Min（模板法） | 拷贝模板→改名→修复→规范化 | 通过：回归 20/20 | `array_maxmin_template.vi` |
| T19 | 参考工程"文件处理"逆向 | 复制后提取（只读原文件） | 结论：文件读写走 polyIUse | `tmp\file_probe\` |
| T20 | **程序化新增控件命名** | 受控实验定位名来源 → 双 heap 同 FT | 通过（解锁点） | `skeleton_gen` 修复 |
| T21 | `--out` 任意路径 + `vi_edit.py` 连线改写 | 提取→改 BDHb→重建→规范化 | 通过：A+A=6，证明改写生效 | `vi_edit.py` |
| T22 | `vi_edit.py add-prim` | 复用伙伴端子类型 + 分支感知接线 | 通过：(A+B)+A=11 | 同上 |
| T23 | 4 输入复杂表达式 | `skeleton4` + `prim_gen` 槽起点修复 | 通过：回归 21/21 | `skeleton4.vi`、`verify_multi.vbs` |
| T24 | 结构嵌套 For 内套 Case | **模板法**（路线 A） | 通过：N=0/1/2/5/10→0/1/2/8/18，22/22 | `nested_for_case_template.vi`、`nest_gen.py` |
| T25 | 嵌套参数化 + 子VI 写/接 | 改 BDHb 常量 + 3 端子子VI 模板法 | 通过：回归 24/24；`conn_gen.py`=失败实验 | `nest_gen.py --cond/--true/--false`、`call_gen.py` |
| T26 | vi.lib 调用 + 文件读写 | `<vilib>` 单端子 iUse；文件走模板法 | **部分**：vi.lib/读写通过（27/27）；**polyIUse 运行 6503 未解** | `subvi_gen.py --vilib`、`file_gen.py` |

**三个演进拐点**

1. **T2 末：从"自己编码线表"转向"让 LabVIEW 自己算"。** 发现不同几何可产生相同线表（`REPORT.md:436` 起 T2 节），说明线表只是路由提示，完整路径由布线算法推导 ⇒ 手写编码器不可行，规范化（`save_vi.vbs`，SaveInstrument 失败回退 Save）成为生产路径的唯一选择。
2. **T11 起：从"纯程序化克隆"转向"模板法"。** 每当卡在"必须由 LabVIEW 自己生成/分配"的东西（多输出原语、嵌套结构、连接器、文件 I/O、polyIUse）时，最终解法都是**用户在 GUI 建一个最小模板，管线只做克隆+改名+常量改写+规范化**。T16→T18、T24、T25-B、T26 文件能力都是这条路线。
3. **T8→T20：双通道设想的破产与回收。** 原本设想"通道 A 生成原语、通道 B(G-AI) 生成绑定敏感节点"，A1/A1b 证明通道 B 断在第三方 library 链接（DQMH/IG/`lv-msg-simple` VIM 签名）上，公开资源已到极限 ⇒ 冻结；通道 B 的本意（"让 LabVIEW 亲手建"）被"模板法"吸收 —— 人建一次，管线复用。

---

## §2 技术机制知识库（M1–M15）

> 统一模板：**机制** / **证据** / **正确做法** / **破坏后果（错误码）** / **验证方法**。
> 错误码注意：VBScript 侧 `Err.Number = 5500 + LabVIEW 错误码`（6503→1003、6890→1390、5502→2），看到 1003 先翻译回 6503（证据：`REPORT.md:1016` A1 节）。

### M1 类型系统的四级映射（最容易理解错的一条）

- **机制**：一个类型在文件里有四层身份：heap 里的 TypeID `n` → Consolidated 表第 `n+2` 项 → VCTP 的 TopLevel Index → FlatTypeID。骨架基线（`skeleton_io`）的 IndexShift=3，即 `TopLevel Index = heap TypeID + 2`。**`typeDesc` 里填的是 heap TypeID**，不是 TopLevel 也不是 FlatTypeID。
- **证据**：`docs\ROADMAP_zh.md:76`（8 条底座第①条）；`docs\REPORT.md:568`（T5）与 `:690`（T6c：一旦有子VI 类型导入，"系统条目数+1"就变了，IndexShift 不再恒为 3）。
- **正确做法**：只在**堆**里追加 typeDesc、用 heap TypeID；跨表改动必须连锁：`DTHP TypeDescSlice.Count`、VCTP TopLevel 行、Consolidated 表同步（T1 实验 2 的"TypeID 槽顺延"）。
- **破坏后果**：类型层级错位 → 控件名找不到（`GetControlValue` 报 **5005**）、类型分裂 → **6503**（VB 侧 1003）、极端情况 COM 假死。
- **验证**：回提取后比对四个表的条目数与映射；用 `GetControlValue("<名>")` 设值/读回，能读到值才算通。

### M2 控件名的唯一来源 = FlatTypeID 的 Label（T20 前最大陷阱）

- **机制**：VI Server 看到的控件名**只**由 `VCTP` 里 FlatTypeID 的 `<Label>` 决定。FPHb 里那个"可见标签"是另一回事。实验：只改可见标题 → 原名仍有效、新名 5005；只改 FlatTypeID 的 Label → 新名有效、原名失效。
- **证据**：`docs\REPORT.md:580`（T5 命名链）、`:1578`–`1603`（T20 受控实验与根因）。
- **正确做法**：改名 = 改 FlatTypeID 的 Label（并保证唯一）；不要指望改 FPHb 的 caption。
- **破坏后果**：`SetControlValue("温度")` → **5005**（控件不存在）。
- **验证**：`GetControlValue(name)` 能拿到默认值；`scan\extract\<skel>\fp_terms.json` 的名字与 uid 对得上。

### M3 新增控件必须占两个 heap（fPDCO + ddo），Count += 2

- **机制**：原骨架里每个控件对应**两个**堆对象：FPHb 的 `fPDCO` 一个、ddo（类型描述对象）一个，两者的 typeDesc 指向**同一个** FlatTypeID。只加 fPDCO 不加 ddo，则 ddo 的 typeDesc 仍指向别的控件的 FT → 类型分裂 → 新控件"有对象但没名字"。
- **证据**：`docs\REPORT.md:1590`–`1596`（T20 根因与修复）；`docs\ROADMAP_zh.md:79`（第②条）。
- **正确做法**：新增一个控件 = 分配两个 heap（fPDCO + ddo），两条 TopLevel 行映射到**同一个新 FlatTypeID**（Label=控件名），`TypeDescSlice.Count += 2`。
- **破坏后果**：新控件可加载但**名字不被认**（5005），且值设不进；早期表现为 broken 后 COM 假死。
- **验证**：`exp_add` 式受控实验——新旧控件名都能 `GetControlValue` 取到值（T20 证据：全 err=0）。

### M4 全局 uid 空间 + MUID：克隆对象必须从 MUID+1 起分配

- **机制**：FP 与 BD 共用**一个** uid 空间（BD 的 fPTerm/dco 直接引用 FP 的 fPDCO）。`MUID` 记全局最大 uid；克隆出的每个新对象都要取新 uid 并更新 MUID、`zPlaneList` 计数、bounds。
- **证据**：`docs\REPORT.md:76`–`103`（阶段 0 关键发现：add 样本 113/307、MUID=320）。
- **正确做法**：先读 MUID，按 `MUID+1, +2, …` 顺序发号，全部落地后把 MUID 更新为最大者。
- **破坏后果**：**重复 uid → LabVIEW 进程直接崩溃（RPC failed），不可恢复**；这是硬崩溃（`REPORT.md:150` 附加实验）。
- **验证**：重建后跑引用图检查（T7a 的 UID 段：悬空引用=0、重复定义=0，`batch_run.py` 会自动做）。

### M5 扇出 = 一条 signal 的 termList 多端点（不是新线）

- **机制**：同源多目的在文件里表现为**同一条 `<signal>` 的 `termList` 里追加一个端点**（elements 2→3）。另建一条 signal 共享同一源端子是**非法结构**。
- **证据**：`docs\REPORT.md:191`–`203`（实验 2：黄金样本 uid=272，3 端点）；反面证据 `:223`（H2/H3b/G3 全部崩溃）。
- **正确做法**：分支时定位已有 signal，`termList` 追加目标端子 uid、elements+1；同时给该 signal 配黄金路径线表。
- **破坏后果**：两个 signal 共享端子 → **LabVIEW 加载即崩溃**（不是报错，是崩）；3 端点仍用 2 点线表 → **broken（6503）**。
- **验证**：回提取比对信号端点集合与预期一致（`branch_signal.py` 做过 BDHb 字节级 identical）。

### M6 wireTable 用"黄金路径"，且只有 LabVIEW 规范化能算出完整路径

- **机制**：`compressedWireTable` 只是布线**提示**。2 端点简单线可用占位 `0208`（能加载能跑，但显示路径不自然）；**3+ 端点必须用黄金值 `07000800000500032B363D468640`**。已解码的部分：头部字节 + 单字节值序列、`0xFF + u16BE` 转义、简单 L 形 `值2≈Δx+25`、`值1≈Δy-6`；但**不同几何可产生相同线表**，完整路径由 LabVIEW 布线算法 + 端子位置 + 避障推导。
- **证据**：`docs\REPORT.md:436`–`470`（T2，含 `040800003E86…`、`040800001EC2 @py=530..570`）；`:411`（T1：3 端点用 0208 会 broken）。
- **正确做法**：生成时先写占位/克隆同形状线表 → **写盘后跑一次 LabVIEW 规范化**（`save_vi.vbs`）→ 用规范化后的文件作为交付物。不要试图在 Python 里精算线表。
- **破坏后果**：3 端点用 0208 → broken 6503；几何改动后沿用旧线表 → 线乱走/显示错，极端 broken。
- **验证**：规范化后文件能 OPEN_OK + 运行出正确值；`dump` 看信号端点。

### M7 循环出数据用移位寄存器（lSR/rSR），且必须登记 srDCOList

- **机制**：For/While 结构里出数据**不能用输出隧道**（通道 A 不支持，TunnelType 相关处理不稳），必须用左/右移位寄存器 `lSR`/`rSR`，并且把 rSR 的 dco 登记到结构的 `srDCOList`。
- **证据**：`docs\REPORT.md:473`（T3）、`:1169`（T10，乱码节但结构可读）、`docs\ROADMAP_zh.md:80`（第⑤条）、`docs\HANDOFF_NEST_PARAM_SUBVI.md:58`。
- **正确做法**：克隆含 SR 的 forLoop 子树 → 删掉样本自带的 auto-index 隧道 → 顶层放常量作 SR 初值 → 内层重接线 → `srDCOList` 登记。N/i 保持 NumInt32（DBL→I32 隐式强制可接受）。
- **破坏后果**：不登记 srDCOList → VI broken 或 **6503**；用输出隧道 → "数据类型不匹配"/broken；循环内端子悬空易 broken（T3 对照实验：asis/n 均 broken，ni 通过）。
- **验证**：N 向量（N=100→4950）全 PASS；`nest_check.py` 式静态核查未接线端子并人工判定是否合法悬空。

### M8 常量编码：ConstValue = 8 字节大端 IEEE754 + 尾随 00；I32 = 4 字节大端；cond=0 要归一为 -1

- **机制**：数值常量存于 `bDConstDCO` 的 `ConstValue`：DBL 为 8 字节大端 IEEE754 后跟 1 个 `00`；I32 为 4 字节大端。常量归属 BD 的 `sRN` termList（定义）+ `zPlaneList`（引用），**不进 nodeList**。参数化嵌套时三个常量 dco 固定为：阈值 `#350`、真分支 `#411`、假分支 `#439`。
- **证据**：`docs\REPORT.md:624`（T6）、`:1776`–`1790`（T25 参数化，含 `cond=0` 归一）。
- **正确做法**：用 `plan_const` 生成字节；改模板常量时按 dco uid 定位；**`--cond 0` 内部归一为 -1**（因 `i>=0`，`i<0` 与 `i<-1` 等价，日志会提示）。
- **破坏后果**：`cond=0` 重建出的 VI 在 LabVIEW 里损坏、保存报 **0x2**；标准差 `StdNum = -inf (0x...)` 文本未规范化 → 重建/加载失败。
- **验证**：生成后运行向量对 Python 期望值（`min(N,k)*true + max(N-k,0)*false`）；回提取读回 ConstValue 字节。

### M9 类型槽起点 = 骨架实际 `TypeDescSlice.Count + 1`（不能写死）

- **机制**：`prim_gen` 在骨架上追加新类型槽时，起点必须是骨架**实际**的 Count+1；早期写死 7，在有多余槽的 `skeleton4` 上会与已有槽冲突。
- **证据**：`docs\REPORT.md:1698`（T23 关键修复）、`:1170` 附近 T11 同结论；`docs\HANDOFF_NEST_FOR_CASE.md:81`。
- **正确做法**：从骨架 extract 读实际 Count，+1 起分配；同时顺序追加堆 typeDesc / Consolidated / TopLevel。
- **破坏后果**：槽位冲突 → 新增控件名失效、值设不进；严重时 broken/6503。
- **验证**：自定义骨架（skeleton4）上生成并运行，5 个控件都能命名与设值。

### M10 子VI：iUse/polyIUse + LIvi/VIVI + LIbd/IUVI，链接编号空间是 VCTP TopLevel Index

- **机制**：调用节点 `class="iUse"`（`polyIUse`=多态调用类）；被调 VI 的链接表在 `<LIvi><LVIN><VIVI>`（`LinkSaveQualName` + `LinkSavePathRef`），**相对引用** = `TpVal="1"` + `["", "文件名.vi"]`（被调 VI 放调用者同目录即可解析）；`<vilib>` 占位表示 vi.lib 路径。**每个调用点**占 5 个堆槽（4 端子类型 + 1 连接器 Function），FlatTypeID 层共享；`LIbd`/`IUVI` 每调用点一条（`LinkOffsetList` = 调用节点 uid 十六进制）。链接的类型编号空间是 **VCTP TopLevel Index**，不是 FlatTypeID / heap TypeID。
- **证据**：`docs\REPORT.md:673`–`714`（T6c，含 0x34=52 / 0xF7=247 实测）、`:690`（编号规律 CONP=1→LIvi 2..N→CPC2=N+1）、`:1837`（T26 `<vilib>`）。
- **正确做法**：`type_import` 从被调 VI 的 CONP 取 TypeID→TopLevel→FlatTypeID，**后序遍历**收集（叶子先、Function 后）追加 VCTP 尾部重编号；`collect_import_order()` 已有实现。**连接器不能在文件级新建/修改** —— 必须用带连接器的模板 VI 当 callee。
- **破坏后果**：编号错 → 端子绑定错位/broken 6503；手改 `CONP/CPC2/conPane/conNum` → pylabview 能重建，但 LabVIEW 打开即无法保存（**0x2** / RPC 失败，T25 明确失败实验 `conn_gen.py`）。
- **验证**：`call_add.vi` 3+5=8、7+2=9、0+0=0（`batch_20261020_223102.json` 24/24）；vi.lib 侧 `call_seconds.vi` 两次运行 1467.28→1467.50 递增。

### M11 polyIUse 运行 6503 —— 已知根因假设（未验证，重要）

- **机制/现象**：`polyIUse`（多态调用，如 `vi.lib\Utility\file.llb\Write Delimited Spreadsheet (DBL).vi`）的 16 端子克隆、`<vilib>` 链接、类型导入、LabVIEW 规范化**全部 OK**，但一运行就 **6503**。`connectorTM` 指向 `(DBL)` 连接器或 `PolyVI` 都 broken。
- **证据**：`docs\REPORT.md:1860`（T26 踩坑 4）；`docs\HANDOFF_SUBVI_NEXT.md`（状态："PolyVI 类型映射未解决"）。
- **根因假设（作者的，未验证）**：多态 VI 的"多态实例→具体类型实现"映射由 LabVIEW 在编辑期分配（类似 propNode 的 `oMId` 绑定），规范化时被重置/丢弃 ⇒ 调用点无具体实现 ⇒ 6503。**注意与 T8 的 propNode 阻塞同构**（都是"LabVIEW 编辑期内部绑定上下文"问题）。
- **正确做法（当前唯一可靠路线）**：文件 I/O 走**参数化模板法**（`file_write_template.vi` / `file_read_template.vi`，可变项做成输入控件），不要试图拼 polyIUse。
- **破坏后果**：能加载、能保存、不 broken，但 Run 报 **6503** —— 是最难排查的一类失败（静态全绿、运行时才炸）。
- **验证**：RUN_OK + 数值比对；不能用"加载成功"冒充"可用"。

### M12 Case（`select`）结构与隧道三处 objFlags

- **机制**：`select` 的 `termList` = 选择器 term（dco `caseSel`）+ 每个隧道一个 term（dco `selTun`）；`caseSel.termList` = 各帧内层选择器 term + 结构侧 term；`<tunnelList>` 引用 selTun 的 dco uid；`diagramList` 每帧一个 diag。布尔帧映射 `<SelectRangeArray32>`（0→diag0 假，1→diag1 真）+ `selString`。隧道输出三处 objFlags 固定：结构侧 term `4194368`、dco `2049`、帧内 term `4358144`。
- **证据**：`docs\REPORT.md:744`–`802`（T6b）；`:1757`（T24 嵌套结构核对：forLoop#141 帧内 select#230、selTun#499）。
- **正确做法**：整棵子树克隆（uid/TypeID 重映射）或用模板法；帧内常量走**该帧自己的** `sRN` termList + `zPlaneList`；根 `bounds` 取 `<shortCount>` 前最后一个 bounds；顶层容器用缩进感知定位；多对象插入先打哨兵 uid 再统一重映射。
- **破坏后果**：隧道 objFlags 错 → 结构 broken/6503；帧归属错 → 值算错但不报错（更危险）。
- **验证**：运行向量（case 布尔/比较阈值）+ 静态核对（帧内 zPlane/nodeList/信号）。

### M13 编码与文本纪律（每一条都真实咬过人）

- **机制**：`.vi` 内 XML 编码有 `textEncoding`（`mac_roman` 的官方 donor 写不进中文）；文件换行必须 LF；VBS 必须 CRLF + ANSI/UTF-16LE；`GetVIReference` 路径按 LabVIEW 进程 cwd 解析。
- **证据**：`docs\REPORT.md:160`（CRLF 致 460B 差）、`:1290`–`1320`（T13 mac_roman 坑）、`docs\HANDOFF_NEST_PARAM_SUBVI.md:65`、外部 `HANDOFF_2025_SESSION.md` §10.7（VBS 纪律）。
- **正确做法**：Python 统一 `newline="\n"`（`normalize_lf.py`）；中文控件名只写在**新建/可写的** FlatTypeID 上，模板法生成类 VI 时保持 ASCII；VBS 用 CRLF，变量名全局唯一（大小写不敏感），`GetVIReference` 传绝对路径；命令行内联 Python 一律写成脚本文件。
- **破坏后果**：换行错 → 重建报错/字节差；VBS 用 LF → cscript 报"语句未结束"且**行号误导**；相对路径 → 找不到文件。
- **验证**：`hold_lv.vbs` 的 stdout 显示 `version=25.1f0`；重建前后字节 diff（pylabview 往返应字节级一致或有已知差异清单）。

### M14 COM 纪律：32 位 cscript 长驻宿主 + 坏 VI 假死 1 分钟

- **机制**：唯一稳定通道是 32 位 `C:\Windows\SysWOW64\cscript.exe //Nologo` + VBS `CreateObject("LabVIEW.Application")`（**实例复用**：会附着已运行实例，多实例时用 `app.Version` 验证 `25.1f0`）。`GetActiveObject` 走 ROT 不可用（`MK_E_UNAVAILABLE` 0x800401E3，LabVIEW 不注册 ROT）；PowerShell `New-Object -ComObject` 不可用。加载到 broken VI 后 COM 会**假死约 1 分钟**（后续调用 `RPC failed`），自恢复。
- **证据**：`docs\REPORT.md:8`–`22`（阶段 0 通道验证）、`:1433`（T16 两次 broken 各引发 RPC 失败）、`:1016`（5500+code 映射）。
- **正确做法**：长驻宿主 `hold_lv.vbs` + `gen\verify\lv_hold.ready` 就绪轮询；**先静态校验（回提取/uid_graph/引用图）再碰 COM**；坏 VI 后等 ≥60s 并重启宿主；`batch_run.py --gen-retries N`（默认 1，等 60s 重试）；`FPWinOpen` 必须带参数（`t.FPWinOpen True`），`BDWinOpen`/`SaveAs`/`SaveInstrumentAs`/`VI.ConnectorPane` 在 COM 侧不可用（438）。
- **破坏后果**：连续操作坏 VI → 整个会话卡死；用 64 位/PS COM → 拿不到实例。
- **验证**：`setup_check.py` 全 PASS；`hold_lv.vbs` stdout / `probe_lv.vbs` 显示 `25.1f0`。

### M15 编辑一致性：三处登记 + 计数同步，否则解析越界

- **机制**：BD 里对象必须同时出现在 `nodeList`、`zPlaneList`，端子必须同时登记在所属 `sRN/termList` 与 dco；`elements`/`Count` 计数必须与列表实际长度一致。删块内元素**必须同步 termList/dcoList 的 elements**。
- **证据**：`docs\REPORT.md:904`–`940`（T8 崩机教训：删块内元素未同步计数 → LabVIEW 解析越界崩溃）；`:1670`（T22 `_term_type` 初版命中"引用元素"→ 改为跳过无 dco 的引用元素）。
- **正确做法**：任何编辑后做"结构自检"（重新解析 + 端点/计数比对）；正则编辑必须锚定完整块、拒绝贪婪匹配；引用元素（只有 uid 无 dco）不能当类型来源。
- **破坏后果**：计数不同步 → 直接崩溃；贪婪正则 → 误删相邻端子（`REPORT.md:264` 教训）。
- **验证**：`batch_run.py` 的 RDX（回提取字节/结构比对）+ UID（引用图）两段必须全 True 才能进 COM。

---

## §3 决策与理由（D1–D10）

| # | 决策 | 被放弃的备选 | 理由（为什么） | 证据 |
|---|---|---|---|---|
| D1 | 32 位 cscript + VBS + `CreateObject` 实例复用 | 64 位 COM、PowerShell COM、`GetActiveObject`、VI Server TCP 3363 | 只有 32 位 cscript 能拿到实例；ROT 无条目（`MK_E_UNAVAILABLE`）；TCP 备用通道未启用（23.1 版 TCP 原语静默失效） | `REPORT.md:8`–`22` |
| D2 | 线表交给 LabVIEW 规范化 | 自研 wireTable 编码器 | 不同几何可产生相同线表 ⇒ 线表只是路由提示，完整路径需复刻布线+避障算法，成本不可接受 | `REPORT.md:436`（T2） |
| D3 | 通道 B（G-AI/MCP）冻结；双通道收敛为"通道 A + 模板法" | 继续修 MCP/G-AI 链接 | 断在第三方库链接（SDK 2.4.4.0 与 lv-msg-simple VIM 签名不兼容、IG 5 文件 5502、DQMH 私有依赖），公开资源已到极限；GUI 调试是唯一深水路径，收益/成本比差 | `HANDOFF_2025_SESSION.md` §11–§12；`REPORT.md:1054` |
| D4 | 文件读写走参数化模板法 | polyIUse/`<vilib>` 直接拼文件 VI | polyIUse 静态全绿但运行 6503（M11），模板法当天可交付 | `REPORT.md:1848`–`1860` |
| D5 | 子VI 用带连接器的模板 VI 当 callee | 文件级新建/修改连接器 | 手改 CONP/CPC2/conPane 后 LabVIEW 打开无法保存（0x2/RPC 失败）；`VI.ConnectorPane` 438 | `REPORT.md:1793`–`1797` |
| D6 | 结构嵌套走模板法（路线 A） | 程序化把 case 子树插进 forLoop 帧（路线 B） | 路线 B 需 uid/TypeID 重映射 + 补布尔类型槽 + 分支接线，且真实嵌套 donor 子树 147 uid/39 TypeID 与标量骨架不匹配；模板法当天到 22/22 | `HANDOFF_NEST_FOR_CASE.md:47`–`75` |
| D7 | 只写 `gen\`，逆向参考 VI 先复制再提取 | 直接改用户 VI / 直接读原文件 | 用户 VI 是生产资产；复制后提取保证零风险（`tmp\file_probe\*_copy.vi` 先例） | 两个 SKILL.md 红线；`REPORT.md:1541` |
| D8 | 宿主迁到 LabVIEW 2025（COM 25.1f0） | 留在 2023 | 2023 的 TCP/UDP 原语静默失效（端口 bind 从不执行）且穷尽排查无解；2025 上 TCP Listen 立即成功 | `HANDOFF_STRUCT_ARRAY.md`；`HANDOFF_2025_SESSION.md` |
| D9 | 先静态校验再碰 COM | 生成后直接 `GetVIReference`+Run | broken VI 使 COM 假死约 1 分钟，连续操作会锁死会话；且 `GetVIReference` 对"能打开但 broken"**不报错**（静默），单靠加载结果无法判定 | `REPORT.md:121`（遗留风险表第 1 条）、`:1433`（T16 两次 broken 各引发 RPC 失败） |
| D10 | 生成后必做回提取闭环（RDX+UID+运行向量） | 只看"加载成功" | 加载成功 ≠ 可用（polyIUse 就是能加载却 6503）；且线表/名字/引用错误往往只在运行或规范化后暴露 | `REPORT.md:805`（T7a）、`QUICKSTART_zh.md` |

---

## §4 失败与教训（F1–F18）

| # | 症状 | 根因 | 修复/规避 | 复发预防 |
|---|---|---|---|---|
| F1 | LabVIEW 进程崩溃（RPC failed） | 克隆对象复用旧 uid | 无（不可恢复，需重启） | 从 MUID+1 发号（M4）；生成后查重复定义 |
| F2 | 加载即崩 | 两条 signal 共享同一端子 | 无（崩） | 扇出=一条信号多端点（M5） |
| F3 | broken 6503 | 3+ 端点线用 `0208` 线表 | 换黄金线表 `07000800000500032B363D468640` | 分支一律黄金路径；或直接规范化 |
| F4 | 崩溃 / 越界 | 删块内元素未同步 `termList`/`dcoList` 的 elements | 同步计数 | 编辑后结构自检（M15） |
| F5 | 新控件 5005 找不到 | 只加 fPDCO，未配 ddo 同 FT | 双 heap → 同 FlatTypeID，Count+=2 | T20 受控实验作回归 |
| F6 | 改可见标签无效 | 名在 FlatTypeID.Label | 改 Label | 记住 M2 |
| F7 | 自定义骨架上值设不进/名失效 | 新槽起点写死 7 | 用实际 `TypeDescSlice.Count+1` | 新骨架先读 Count |
| F8 | broken 且随后 COM 假死 | 指示器 ddo 的 typeDesc 与控件类型不一致（I32 指示器留 F64） | 类型对齐 | 克隆指示器时同步改 ddo typeDesc |
| F9 | broken | 搬运 auto-index 隧道后类型不一致 | 删除样本自带隧道 | 克隆循环子树先删隧道（M7） |
| F10 | 重建失败/VI 损坏 | `StdNum` 为 `-inf (0xFFF...)` 文本、bounds 写成双括号 | 规范化 StdNum；bounds 单括号 | 重建前扫异常文本；`does not match Rect definition` 是标志 |
| F11 | 字节差 460B / 加载异常 | Python `write_text` 默认 CRLF | `newline="\n"` | 统一 LF + `normalize_lf.py` |
| F12 | LOAD=5574（raw 结构破坏） | 试图等长填充或改短 LIvi/LIbd raw 段 | 放弃 raw 改写 | **raw 段不可写**，只走结构级重建（外部 `MASTER_PLAN.md` 明确"别再试"） |
| F13 | 打开即无法保存（0x2） | 手改连接器 CONP/CPC2/conPane | 用模板 VI 当 callee | 连接器不可程序化（D5） |
| F14 | 保存 0x2 / VI 损坏 | `--cond 0` 常量 | 归一为 -1 | 参数化时做边界值测试 |
| F15 | cscript "语句未结束" | VBS 用 LF | CRLF（+ANSI/UTF-16LE） | 写 VBS 时强制 CRLF |
| F16 | 找不到 VI | `GetVIReference` 相对路径按 LabVIEW cwd 解析 | 传绝对路径 | 所有脚本路径绝对化 |
| F17 | 运行 6503 但静态全绿 | polyIUse 多态映射丢失（假设） | 走模板法 | 不信"加载成功"，必跑数值（M11） |
| F18 | 误删相邻端子 | 贪婪正则跨块匹配 | 锚定完整块 + 结构校验 | 每次编辑都做 ET 重解析+端点比对 |

> 另两条跨项目教训：①**"子 VI 不存在"这类链接损坏，让用户在 GUI 里把正确 VI 拖到坏调用节点上（LabVIEW 会重写链接），一次成功** —— 比任何文件级修补都可靠（`MASTER_PLAN.md` §"金手指"）；②**私有成员报 1390 是正常保护，不是 bug；6503 才是真问题**。

---

## §5 遗留债与未验证项

| 条目 | 来源 | 当前状态判断 |
|---|---|---|
| polyIUse 运行 6503（多态文件 I/O / 任意库函数调用） | `REPORT.md:1860`、`HANDOFF_SUBVI_NEXT.md` | **未做**：静态全绿、运行失败；根因仅假设（M11） |
| 子VI 端子数扩展（2/4/5 端子） | `HANDOFF_SUBVI_NEXT.md` T-B | **未做**：现只有 3 端子模板（`sub_add_template.vi`），`conPane.cons=[164,124,72]` |
| iUse 显示标签仍是 donor 的 "Trim Whitespace.vi" | `HANDOFF_SUBVI_NEXT.md` T-A | **未做**（cosmetic，但会误导人） |
| 程序化新建/修改连接器 | `REPORT.md:1797`、`conn_gen.py` | **已判定不可行**（失败实验留档），勿再依赖 |
| `flatseq_template.vi`（平铺/层叠序列模板） | `QUICKSTART_zh.md` 模板表（"待建"） | **未做**：`structure_kit` 已侦察、`flatSequence` 类名已确认 |
| 序列/事件结构生成 | `REPORT.md:1347`（T14） | **未做**：只到"类名/可行性侦察"；事件结构完全没有 |
| 簇 / 枚举 / 字符串等非常规控件 | `REPORT.md:1611` | **未做**：T20 后仍只克隆数值输入控件 |
| 输入数上限 4（`skeleton4`） | `REPORT.md:1683`（T23） | **已达 4，未验证更多**；`verify_multi.vbs` 支撑任意变量集但骨架需另建 |
| 文件能力仅 TAB + 2D DBL；追加/转置参数未逐项运行验证 | `REPORT.md:1848`、`HANDOFF_FILE_PROCESSING.md` | **证据不足**：模板有参数控件，但报告只给了基础写/读向量 |
| 属性节点/调用节点（propNode 的 `oMId`） | `REPORT.md:904`–`940`（T8） | **阻塞未解**：规范化重置 oMId → BadNode=1 → 6503；与 M11 同构 |
| Timed Loop（`timeLoop`） | `REPORT.md:1364`（T14） | **仅可行性正**：重建 rc=0、COM 可加载；无生成器/无语义验证 |
| 通道 B（MCP / G-AI / VI Scripting 绑定） | `HANDOFF_2025_SESSION.md` §11–§12 | **冻结**：公开资源已到极限；改动任何第三方库前先看该文档的"已排除项"清单 |
| 文档债：T10/T11 两节在 REPORT.md 中是乱码（`?` 替换） | `REPORT.md:1169`、`1209` | **已损坏**：内容不可读，只能从代码/其他 HANDOFF 反推（本文件 M7/M9 已补） |
| 一个顶层调多个子 VI / 多级调用链 | `HANDOFF_SUBVI_NEXT.md` T-D | **未做**：现只验证单调用点 |
| "L4 成熟度" 的判定标准 | `ROADMAP_zh.md` 成熟度表 | **主观**：无量化验收口径（见 §7） |
| 环境依赖单一（32 位/LabVIEW 2025/COM 启用 ActiveX） | `PACKAGE_MANIFEST.md` | **约束非债**：换机器需重跑 `setup_check.py`，且 2025 新实例启动约需 100 秒 COM 才可用 |
| 便携包内仍有 6 处硬编码原项目绝对路径 | `gen\scripts\hold_lv.vbs:16`、`gai_probe.vbs:16/23`、`scan_prims.py:31`、`wire_dbg.py:8`、`wire_raw.py:12`（本次只读抽查发现） | **真实可迁移性缺陷**：`hold_lv.vbs` 的 `CreateTextFile` 在 `On Error Resume Next` 下**静默失败**；`scan_prims/wire_*` 仍指向旧 `pylabview` 目录而非 `lib\pylabview`。核心路径已统一走 `lvibe_config.py`（env > `config.json` > 探测），故属调试脚本级，但换机器会先撞上它 |
| `lv_hold.ready` 标记已成孤儿 | `docs\REPORT.md:33`、`gen\scripts\hold_lv.vbs:16` | **已过时**：只有生产方、没有消费方（全仓 grep 无读取），文档却仍把它列为验证证据之一 ⇒ 判据应改为 stdout/`OPEN_OK` |
| 基线证据文件引用断链 | `docs\ROADMAP_zh.md`、`docs\PACKAGE_MANIFEST.md` 引 `gen\verify\batch_20261021_210533.json`；包内实际只有 `batch_20261021_222056.json` / `_225353.json` | **需修**：两处引用的文件名不存在（应为 `_225353` 或 `_222056`）；不修则"27/27 有据"这个核心宣称在下一次审阅时会被判为无证据 |

---

## §6 一页 primer（新 agent 10 分钟）

**A. 环境前置（按序，缺一不可）**
1. LabVIEW **2025 32 位**已启动，`工具→选项→VI 服务器` 勾选"启用 ActiveX"。**不要动用户自己开的其他 LabVIEW 实例**（尤其 2023）。
2. `python setup_check.py` 应全 PASS（Python/pywin32/Pillow/pylabview/cscript/LabVIEW 目录/COM 25.1f0）。
3. 起长驻宿主：`cscript //Nologo gen\scripts\hold_lv.vbs`，stdout 出现 `holding LabVIEW, version=25.1f0` 即成功。**注意**：该脚本第 16 行把 ready 标记硬写到原项目绝对路径 `D:\Users\user\Documents\Default Project\labview-vibe\gen\verify\lv_hold.ready`（见 §5 便携性缺陷），且当前 Python 侧无任何脚本读取该标记 ⇒ **不要以 ready 文件为判据，以 stdout 为准**。
4. 确认版本：`cscript //Nologo gen\scripts\probe_lv.vbs`（或看 hold_lv 的 stdout）→ `25.1f0` = 2025。
5. 基线回归：`python gen\scripts\batch_run.py run` → 期望 27/27。
6. 一句话跑通：`run.bat run --req "计算 (3+5)*2"` → `VIBE_VERDICT=PASS`。

**B. 信任边界**
- **可信**：pylabview 往返重建（字节级）、LabVIEW 规范化、运行向量比对、`batch_run.py` 的 RDX/UID 段。
- **不可信**：①"加载成功"（≠ 可运行，见 polyIUse）；②作者对未验证根因的假设（本文件已标注）；③文字宣称的数字（一律找 JSON，见 §7）；④raw 段（LIvi/LIbd）可改写。

**C. 黄金路径（生成一个 VI 的标准流程）**
`选骨架/模板 → 提取(extract) → 改 BDHb XML → pylabview 重建 → LabVIEW 规范化(save_vi.vbs) → 回提取校验(RDX+UID) → COM 加载(OPEN_OK) → 设输入值运行 → 读回比对 → 入 batch_run`
- 分支：一条信号多端点 + 黄金线表；循环出数据：lSR/rSR + srDCOList；新控件：fPDCO+ddo 两 heap 同 FT；新槽：实际 Count+1。

**D. 禁用操作**
- 不碰用户原 VI / LabVIEW 安装目录 / 注册表；不改 `docs\` 原文档。
- 不手写 wireTable 编码器、不改 raw 段、不程序化建连接器、不拼 polyIUse（全是已证失败路线）。
- 不在 broken VI 上连续调 COM（会假死 1 分钟）；不并发两个 COM 会话；不重启用户实例。
- VBS 不用 LF、不用 PowerShell COM、不用相对路径、不内联 Python 命令行。

**E. 排错顺序（从便宜到贵）**
1. 字节/结构级：pylabview 往返 diff → 2. 引用图：悬空/重复 uid → 3. 静态结构：帧/端子/计数是否一致 → 4. 才能碰 COM：`GetVIReference` → `OPEN_OK` → `Run` → 读值 → 5. 报 broken 就用 `AB_Get_Detailed_BrokenVI_Message` 读详细错误（COM 传 VI 引用→Run→`GetControlValue("error out")` 变体数组→`Join(v,"|")`；第 2 元素=错误码、第 3 元素=详细文本）。
   错误码翻译：VBS `Err.Number - 5500` = LabVIEW 码。

**F. 三条最容易犯的错**
① 把"改名"改到 FPHb 的可见标签上（应改 FlatTypeID.Label）；② 扇出建了两条 signal（应追加 termList）；③ 用输出隧道从循环里取数据（应用移位寄存器）。

---

## §7 能力宣称 vs 证据强度

| 宣称 | 文档里的证据 | 强度 |
|---|---|---|
| 回归 **27/27** | `gen\verify\batch_20261021_225353.json`（本次实读：`total=27, pass=27`，含 `prim_add`/`flow_multi4`/`nest_param`/`subvi_call3`/`file_write` 等 27 案） | **强**（JSON 真实存在且自洽；但本次未重新执行） |
| 冒烟 **12/12** | `gen\verify\vibe_smoke_20261021_222001.json`（+12 个 `vibe_smoke_*_rebuild.log`） | **中**（产物齐全，本书未逐条核对 verdict） |
| 31 个原语 0 失败 | `REPORT.md:420` 文字 + `prim_lib.json` | **中**（有清单，验证细节只在正文） |
| 13 个数学原语 / 44 原语 | `REPORT.md:1131` 表 | **中**（编号表可信，运行覆盖未逐条列） |
| 跨版本 28/28，下限 15.0 | `REPORT.md:870`–`884`（4 类 × 7 版本矩阵） | **中**（有矩阵，但 ≤14.0 的 0x4A 只归因于 pylabview 旧分支） |
| L3 成熟度"基本达到" | `ROADMAP_zh.md` 自评 | **弱**（无量化口径、无对照基准，属作者判断） |
| "wireTable 格式已解码" | `REPORT.md:459` | **弱**（自身结论是"不同几何可产生相同线表"，即解码失败 → 该宣称不成立） |
| "polyIUse 16 端子克隆 OK" | `REPORT.md:1860` | **中**（"克隆 OK"与"运行 6503"同时成立 → 只能算半成品） |
| vi.lib 调用可用 | `call_seconds.vi` 1467.28→1467.50 | **强**（递增秒是硬证据） |
| 文件读写可用 | `REPORT.md:1852`–`1853`（写 `1.000<TAB>…`，读回 tuple 逐值比对） | **中**（有内容比对，但仅 1 组向量、单次运行） |
| 4 输入 + 多节点 DAG | `REPORT.md:1702`（sqrt(A²+B²)+C*D=15 等 3 组）；JSON 里 `flow_multi4` 向量 15/20 均 PASS | **强** |
| 子VI `(4,2)→102` | JSON `subvi_const` 案：`expect 102.0 / got 102.0` | **强** |
| 文档引用的基线证据文件存在性 | `ROADMAP_zh.md`/`PACKAGE_MANIFEST.md` 引 `batch_20261021_210533.json`，但 `gen\verify` 内**无此文件**（只有 `_222056`/`_225353`） | **弱/断链**：引用与实物对不上，需以现有 JSON 为准或重跑基线 |
| `setup_check.py` 全 PASS | `PACKAGE_MANIFEST.md` 文字 | **弱**（无落盘日志引用） |
| "通道 A T1–T8 全绿" | 外部 `MASTER_PLAN.md`（2026-10-02） | **过期**：已被 T9–T26 覆盖，不可再引用为当前状态 |
| "禁用帧不参与编译" | `REPORT.md:1304`（禁用帧放"Multiply 接字符串"，VI 仍 RUN_OK） | **强**（语义级反证，设计得很好） |

**结论**：可放心引用的硬指标只有 3 个 —— 27/27 回归（JSON 实读，可复跑）、vi.lib 秒数调用、4 输入/子VI 向量。其余应表述为"报告称"而非"已验证"。**另有一条独立的文档可信度告警**：`ROADMAP_zh.md`/`PACKAGE_MANIFEST.md` 引用的基线文件名与包内实物不符（见上表倒数第 2 行），说明"打包时的引用核对"环节缺失。

---

## 附录 A 错误码速查

| LabVIEW 码 | VBS `Err.Number` | 含义 / 典型触发 | 处理 |
|---|---|---|---|
| 6503 | 1003 | VI 坏 / 引用的子VI 或私有依赖找不到；**polyIUse 运行也报此码** | 静态校验→查引用→查类型映射；勿用"加载成功"自证 |
| 5574 | 74 | 文件 raw 结构破坏（多由改 LIvi/LIbd raw 段引起） | 放弃 raw 改写，改用结构级重建 |
| 5502 | 2 | VI 加载失败（IG HTTP Server 5 个 backport23 文件） | 换源文件版本；无法用 backport 修复 |
| 6890 | 1390 | 库私有成员被外部运行拒绝 —— **正常保护，不是 bug** | 在库上下文内原位测；不要修 |
| 438 / 458 | — | COM 方法不支持（`BDWinOpen`/`SaveAs`/`SaveInstrumentAs`/`VI.ConnectorPane`）；`FPWinOpen` 需带参数 | 改用文件复制 + `SaveInstrument`；FPWinOpen 传 True |
| 5005 | — | 控件名不存在（命名链/双 heap 错） | 见 M2/M3 |
| 0x2（保存失败） | — | 连接器手改、`cond=0` 常量等结构非法 | 见 F13/F14 |
| 0x4A（74） | — | 内存/数据结构损坏（backport 到 ≤14.0） | 目标版本 ≥15.0 |
| `MK_E_UNAVAILABLE` 0x800401E3 | — | `GetActiveObject`/ROT 不可用 | 用 `CreateObject` 附着实例 |
| -124003 | — | "请求处于待处理"（IG server state callbacks 未注册） | 通道 B 专属，冻结中 |
| RPC failed | — | 坏 VI 后 COM 假死（≈1 分钟）或 uid 重复导致进程崩溃 | 等 60s/重启宿主；查重复 uid |

## 附录 B 参考文档与证据位置索引

| 文档 | 内容 | 关键位置 |
|---|---|---|
| `docs\REPORT.md`（1868 行） | T1–T26 全过程记录 | 阶段0 `:1`；实验1 `:132`；实验2 `:177`；T1 `:391`；T2 `:436`；T3 `:473`；T4 `:513`；T5 `:568`；T6 `:624`；T6c `:673`；T6b `:744`；T7a `:805`；T7b `:855`；T8 `:904`；T8a `:964`；A1 `:1016`；A1b `:1054`；T9 `:1118`；T10 `:1169`（乱码）；T11 `:1209`（乱码）；T12 `:1250`；T13 `:1290`；T14 `:1347`；T15 `:1383`；T16 `:1433`；T17 `:1461`；T18 `:1505`；T19 `:1541`；T20 `:1578`；T21 `:1614`；T22 `:1653`；T23 `:1683`；T24 `:1730`；T25 `:1776`；T26 `:1837` |
| `docs\ROADMAP_zh.md`（146 行） | 8 条底座机制 + 成熟度自评 | 8 条机制 `:76`–`83`；短板表见同节 |
| `docs\QUICKSTART_zh.md`（119 行） | 用户手册：14 条路由、模板状态、环境纪律 | 能力矩阵、模板状态表 |
| `docs\PACKAGE_MANIFEST.md`（49 行） | 便携包内容、环境前提、已知限制 | 全文 |
| `docs\HANDOFF_FILE_PROCESSING.md`（48 行） | 文件能力两条路线（A 模板法 / B 子VI泛化） | §4 Route B |
| `docs\HANDOFF_NEST_FOR_CASE.md`（99 行） | 嵌套路线 A/B 对比、For 内部结构剖析、验收判据 | `:47`–`75`（路线 B 步骤）、`:77`–`84`（纪律） |
| `docs\HANDOFF_NEST_PARAM_SUBVI.md`（90 行） | 参数化方案 + 子VI 计划 + 机制清单 | `:37`–`47`（参数化）、`:57`–`65`（坑） |
| `docs\HANDOFF_SUBVI_NEXT.md`（94 行） | 当前状态、剩余任务 T-A~T-D、技术要点 | 全文 |
| 外部 `gen\MASTER_PLAN.md` | 通道 B 经验、"金手指"GUI 拖拽、raw 段不可改 | 坑清单 |
| 外部 `gen\HANDOFF_2025_SESSION.md`（327 行） | 通道 B 全部证据、"秒退"根因、VBS/ExecState 纪律 | §10–§12 |
| 外部 `gen\HANDOFF_STRUCT_ARRAY.md` | 迁 2025 的决策、ExecState 语义、工具索引 | 全文 |
| 外部 `gen\REBOOT_RESUME.md` | 23.1 TCP 失效的网络排查全景 | 全文 |
| 两个 `SKILL.md` | 主通道技能（红线）、通道 B 技能（已冻结标记） | 全文 |

> **阅读顺序建议**：本文件 §6 → `QUICKSTART_zh.md` → `REPORT.md` T1/T2/T3（机制地基）→ T20/T25/T26（当前边界）→ `ROADMAP_zh.md`（愿景与短板）。
