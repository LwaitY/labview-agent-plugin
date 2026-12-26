# LabVIEW Vibe Coding 项目：工作总结与未来计划书

> 生成日期：2026-10-21　项目根：`D:\Users\user\Documents\Default Project\labview-vibe\`
> 当前回归基线：**27/27 全绿**（`gen\verify\batch_20261021_210533.json`）
> 直接入口：`python gen\scripts\vibe.py run --req "中文需求"`；回归 `python gen\scripts\batch_run.py run`

---

## 一、项目目标与总体架构

**目标**：让 opencode 把"一句中文需求"变成**真实可运行、且经过自动验证的 LabVIEW VI**。

**两条通道**
- **通道 A（主线，已成熟）：文件级生成/编辑** —— 用 pylabview 直接读写 `.vi` 的 XML（组装→重建→LabVIEW 规范化），
  无需在 LabVIEW GUI 里操作。所有生成器、`vibe.py`、`vi_edit.py` 都基于它。
- **通道 B（冻结）：G-AI / MCP 深度操作** —— 依赖 LabVIEW 2023 + MCP 服务器，因 IG 异步循环"秒退"未解，
  且验证路径需人在 GUI 参与，**默认冻结**（详见 `HANDOFF_2025_SESSION.md`）。

---

## 二、工作总览（按报告 T1~T26 归纳）

| 阶段 | 主题 | 关键成果 |
|---|---|---|
| 阶段0/1 | 环境与克隆验证 | pylabview 往返提取/重建可用；克隆加法节点、连线、规范化 |
| T1 | 原语扫描 | 原语目录（catalog）、块样本、克隆框架 |
| T2 | wireTable/规范化 | 由 LabVIEW 保存重算线表；表达式雏形 |
| T3 | 循环结构 | **For 循环**（移位寄存器路线） |
| T4 | 表达式/DAG | 任意表达式编译为节点网络 |
| T5 | 骨架/FP 控件 | 程序化重命名/新增控件（控件"三件套"+类型槽） |
| T6 / T6b / T6c | 常量 / Case / 子VI | 数值常量；**Case 结构**；**子 VI 调用**（iUse + 类型导入） |
| T7a / T7b | 回归与跨版本 | 批量闭环流水线；**跨版本回退**（≥15.0） |
| T8 / A1 / A1b | 通道 B 诊断 | 定位到库作用域/DQMH/IG 异步循环；**冻结**记录 |
| T9 | 数学函数 | 13 个三角/指数/幂原语接入表达式 |
| T10 / T11 | While / 数组 | **While 计数循环**；**数组求和**（Add Array Elements） |
| **T12** | **中文流水线（P4）** | **`vibe.py`：一句话→路由→生成→验证**；两 SKILL.md 固化 |
| T13 | 结构工具箱 | `structure_kit.py`；**Diagram Disable** 生成器 |
| T14 | 结构侦察 | 序列/时间/事件结构可行性调研 |
| T15 | 数组乘积 | `1904_211` Multiply Array Elements；`array_gen --key` |
| T16/T17/T18 | 数组最值 | 4 输出 prim 打通→**模板法实现 值+索引** |
| **T19** | 文件处理逆向 | 参考 `找波长.vi` = `Write/Read Delimited Spreadsheet`（只读副本） |
| **T20** | **命名缺口破解** | **程序化新增控件可命名**（fPDCO+ddo 双 heap→同 FT） |
| T21 / T22 | VI 编辑器 | `vi_edit.py`：dump/wire/unwire/move/**add-prim**（连线改写） |
| T23 | 多输入表达式 | 4 输入骨架 + 多变量 DAG |
| T24 / T25 | 结构嵌套 | **For 内嵌 Case**；**参数化**（cond/true/false） |
| **T26** | vi.lib / 文件 | `vi.lib` 调用（High Resolution Relative Seconds）；**文件写/读**（模板法）；polyIUse 部分受阻 |

---

## 三、当前能力空间（能做什么）

### 3.1 一句话/命令能生成的 VI（27 个回归用例）
| 类别 | 能力 | 入口 |
|---|---|---|
| 数学表达式 | 加减乘除、括号、三角/指数/幂、max/min、常量；**最多 4 输入** | `flow_gen` / `vibe` |
| 单运算 | 加/减/乘/除 | `vibe` op |
| 循环 | For 累加、While 计数 | `loop_gen` / `while_gen` |
| 数组 | **求和 / 乘积 / 最值+索引** | `array_gen` / `maxmin_gen` |
| 结构 | Case（布尔）、**Diagram Disable**、**For 内嵌 Case（参数化）** | `case_gen` / `disable_gen` / `nest_gen` |
| 子 VI | 3 端子调用（模板法）、**vi.lib 调用**（`<vilib>` 链接，如 High Resolution Relative Seconds） | `call_gen` / `subvi_gen` |
| 文件 | **写/读分隔符文件**（TAB + 2D 数组；模板法） | `file_gen` |
| 其他 | 自定义骨架/IO、跨版本回退、任意路径另存 | `skeleton_gen` / `backport` / `vibe --out` |

### 3.2 验证方式（闭环、可信）
每个用例：**生成 → 回提取(pylabview) → UID 图检查 → LabVIEW 加载 → 写测试值运行 → 读回比对 PASS/FAIL**。
文件类额外做"**跑完读磁盘文件逐值比对**"；vi.lib 类做"两次运行递增"等语义断言。

### 3.3 编辑已有 VI（`vi_edit.py`）
`dump`（端子/连线）、`wire/unwire`（改/拆线、分支）、`add-prim`（加函数节点并接线）、`move`（另存）；
**只读源文件、输出新 VI**，每步重建+加载验证。

---

## 四、技术底座（已破译的关键机制）

1. **类型系统**：`Heap TypeID n → Consolidated n+2 → TopLevel Index → FlatTypeID`；控件名在 FlatTypeID 的 Label。
2. **新增控件命名（T20）**：每个控件 = **fPDCO + ddo 两个 heap → 同一新 FlatTypeID**，`Count += 2`（否则名失效）。
3. **原语槽位**：`prim_gen` 新槽起点 = 骨架**实际 Count+1**（否则自定义骨架冲突）。
4. **分支连线**：一条信号**多端点** + **黄金路径线表** `070008…`（`0208` 仅 2 点，会 broken）。
5. **循环出数据**：输出隧道不可用 → **移位寄存器 lSR/rSR** 且登记 `srDCOList`。
6. **常量编码**：`ConstValue` = 8 字节大端 IEEE754 + 尾随 `00`；I32 = 4 字节大端；`cond=0` 需归一为 `-1`（规避重建坏 VI）。
7. **子 VI**：`iUse/polyIUse` + `LIvi/VIVI`（相对 `TpVal=1` 或 `<vilib>`）+ `IUVI`；**连接器不能文件级新建/改**（新建 VI 连接器为空）。
8. **纪律**：坏 VI 会使 COM 短暂假死（约 1 分钟）；先静态校验再碰 COM；只写 `gen\`、不改用户原 VI。

---

## 五、短板与边界（工作的"空间"）

| 缺口 | 现状 | 影响 |
|---|---|---|
| **polyIUse（Write/Read Delimited Spreadsheet）** | 16 端子、链接/类型导入/规范化都 OK，**运行 6503** | 文件"直接调用 vi.lib 原函数"未通；现用模板法规避 |
| 子 VI 端子数 | 仅 **3 端子**模板法 + 少量 vi.lib 调用 | 任意端子数/任意 vi.lib 函数未泛化 |
| 结构类型 | For/While/Case/Disable/**For+Case 嵌套** | 缺 Flat/Stacked 序列、Event、Timed（用户暂不熟）、Case 套 For 等组合 |
| 复杂类型 | 标量/布尔/数组可用 | **簇/枚举**未做；公式节点、CLFN 未做 |
| 多输入 | 4 输入 | 更多输入/混合类型未做 |
| 通道 B | 冻结 | **不能改用户已有工程/GUI 级操作** |
| 文件格式 | TAB + 2D（模板法） | 逗号/二进制/INI/TDMS、横/列参数化待做 |

---

## 六、未来计划书（Roadmap）

### 阶段 1（近期收口，1~2 轮）
1. **polyIUse 6503 诊断**：确认是否缺 error cluster 接线 / refnum 初始化 / 连接器类型；否则**正式改用模板法**（用户建 Write/Read Delimited Spreadsheet 模板，已证明可行）。
2. **修 cosmetic**：子 VI 调用的 iUse 显示标签 = callee 名。
3. **文件能力参数化**：横/列（转置）、追加/覆盖、格式（`%.3f`）、分隔符；把 TAB→CSV 作为可选项。

### 阶段 2（子 VI 泛化，2~4 轮）
4. **任意端子数**：2/4/5 端子连接器模板 + `call_gen` 通用化。
5. **任意 vi.lib / polyIUse**：从 callee `CONP` 递归导入 + `<vilib>` 链接；目标"能调用任意 vi.lib 函数"。
6. **调用链**：一个顶层 VI 调多个子 VI（含错误线串联）。

### 阶段 3（结构扩展，2~3 轮）
7. Flat/Stacked **序列**；Case 套 For、While+Case 等组合；结构嵌套**方向/阈值/常量全参数化**。
8. 事件结构（先 Timeout 自治版）；Timed Loop（视用户意愿）。

### 阶段 4（复杂类型与函数）
9. **簇/枚举**（类型表 + FP 控件三件套 + BD 端子）；公式节点；CLFN（先纯声明级）。

### 阶段 5（收口与产品化）
10. **复杂 VI 编排**：多结构 + 子 VI + 文件 + IO 的"一句话→复杂 VI"流水线（扩展 `vibe.py` 路由/组合）。
11. 文档/手册/技能固化；`prim_lib` 补齐；回归持续扩容；CI（每次改动跑全量 27+）。

### 通道 B（可选，需用户在场）
12. GUI 高亮定位 fix3 崩溃点 → 复活 MCP（非自动化，默认不做）。

---

## 七、成熟度评估

- **L1 模板法**：✅ 已超越（多参数化生成器）。
- **L2 参数化**：✅ 达到（表达式/循环/数组/嵌套/子VI/文件）。
- **L3 领域全自动**：✅ 基本达到（数值/信号处理 + 常见结构，27 用例全自动生成+验证）。
- **L4 任意需求**：🚧 未达（复杂类型、任意 vi.lib、序列/事件、改写现有工程仍缺）。

---

## 八、资源索引

- 入口：`gen\scripts\vibe.py`、`gen\scripts\batch_run.py`
- 生成器：`flow_gen / loop_gen / while_gen / case_gen / nest_gen / array_gen / maxmin_gen / disable_gen / subvi_gen / call_gen / file_gen / prim_gen / skeleton_gen / backport`
- 编辑/审计：`gen\scripts\vi_edit.py`、`nest_check.py`、`structure_kit.py`
- 模板：`gen\templates\*`（skeleton_io/skeleton4/while/array_sum/array_maxmin/nested_for_case/sub_add/文件模板等）
- 报告：`gen\REPORT.md`（T1~T26）、`gen\QUICKSTART_zh.md`
- 交接：`gen\HANDOFF_*.md`（含 `HANDOFF_SUBVI_NEXT.md`、`HANDOFF_FILE_PROCESSING.md`）
- 验证：`gen\verify\batch_20261021_210533.json`（27/27）
