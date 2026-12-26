# 交接：结构嵌套（For 里套 Case）—— 新对话专用

> **状态（2026-10-18）：已完成。** 路线 A 模板法已落地：`gen\templates\nested_for_case_template.vi`、
> `nest_check.py` / `nest_fix.py` / `nest_gen.py`，回归 **22/22**（详见 REPORT T24）。
> 本文档保留作为过程记录；下一任务见 §8 子 VI 泛化。

> **新对话开场白（直接复制）**：
> 读 `D:\Users\user\Documents\Default Project\labview-vibe\gen\HANDOFF_NEST_FOR_CASE.md`，
> 继续任务：**结构嵌套（For 循环里套 Case）**。按本文档 §4 执行；每步闭环验证+实测证据汇报；
> 重大决策先问我；宿主 LabVIEW 2025，**不要动用户自开的 LabVIEW 2023 实例**。

---

## 0. 一句话现状
本项目（通道 A：pylabview 文件级生成）已能全自动生成并验证 **表达式/循环/数组/Case/子VI/禁用结构**，
回归 **21/21**、冒烟 12/12。**本轮目标**：在 For 循环的帧内**嵌套一个 Case 结构**（程序化或模板法，见 §3/§4）。
**尚未开始**嵌套实现，仅完成 recon 与方案。

## 1. 项目位置与环境
- 根目录：`D:\Users\user\Documents\Default Project\labview-vibe\`
- 生成工作区：`gen\`（脚本 `gen\scripts\`、产物 `gen\out\`、模板 `gen\templates\`、提取 `gen\extract\`、报告 `gen\verify\`）
- 宿主：**LabVIEW 2025**（COM `25.1f0`）。探针：`gen\scripts\tmp\probe_version.vbs`
- 回归：`python gen\scripts\batch_run.py run`（21 用例；`--only <名>` 单跑）
- 中文一句流水线：`python gen\scripts\vibe.py run --req "..."`
- 报告：`gen\REPORT.md`（T1~T23）；用户手册 `gen\QUICKSTART_zh.md`

## 2. 与嵌套最相关的既有能力/资产
| 资产 | 说明 |
|---|---|
| `gen\scripts\loop_gen.py` | For 循环生成器（蓝本；克隆 `add` 样本 forLoop + 移位寄存器） |
| `gen\scripts\case_gen.py` | Case 生成器（克隆 `scan\refs\case1` 的 `select#162`，布尔 2 帧；帧内常量 + selTun） |
| `gen\scripts\while_gen.py` | While（移位寄存器路线，参考） |
| `gen\scripts\vi_edit.py` | 通用 VI 编辑：`dump`/`wire`/`unwire`/`move`/`add-prim`（文件级改 XML，只读源文件） |
| `gen\scan\refs\case1\` | Case donor（`select#162` 布尔 2 帧） |
| `gen\extract\add\` | For 循环 donor（forLoop + SR） |
| `gen\tmp\nest_probe\loop_sum\` | **`batch_loop_sum.vi` 的提取**（For 循环内部结构，供设计嵌套） |
| `gen\tmp\nest_probe.py` / `nest_analyze.py` | 嵌套 donor 探测 / forLoop 内部结构分析脚本 |

## 3. Recon 结论（已做）
### 3.1 现有 For 循环内部结构（`batch_loop_sum`，`forLoop#205`）
- `termList`(3)：`term 206`=N(lMax#207)、`term 209`=右SR(rSR#210)、`term 213`=左SR(lSR#212)。
- `diag#215`（帧内）：`zPlane=[prim#216(Add), uid#223]`、`nodeList=[sRN#224, uid#216]`、
  3 条内层信号（226/227/228）。
- `loopIndexDCO=lCnt#225`（迭代 i，内层 term 223）；`srDCOList=[210]`。
- 根节点：`zPlane=[…,forLoop#205,…]`、`nodeList=[sRN#7, uid#205]`；顶层信号：`输入A→N`、`const0→lSR`、`rSR→结果`。

### 3.2 项目中存在的"真实嵌套" donor
- `gen\tmp\while_probe\tunnelmodes`：**Case 里套 For**（`select#493` 内含 `forLoop#563`，还有 forLoop 套 forLoop）。
  - `select#493` 子树 **65KB / 147 uid / 39 TypeID**，类型为数组/引用等，与骨架标量 IO 不匹配 → 直接克隆很重。
- `gen\tmp\while_probe\ptbypt`：**While 里套 Case**（`select#203` 在 `whileLoop#867` 内）。
- `timedloop`、`case1`：无嵌套。

## 4. 推荐路线（二选一）
### 路线 A（推荐，最快最稳）：**嵌套模板法**
用户在 LabVIEW 里建一个最小嵌套模板（就像之前的 `while_template.vi`、`array_*_template.vi`），
再由本管线"拷贝模板 → 改内部名 → 重建 → 规范化 → 数值验证"。

**模板规格 `gen\templates\nested_for_case_template.vi`**：
- 前面板：数值输入 **`输入N`**；数值指示器 **`结果`**。
- 框图：
  1. **For 循环**（`输入N` 接计数端子，循环 N 次）。
  2. 循环内放 **Case 结构**；选择器 = **`i < 2`**（`i` 接"小于?"的 x，常量 `2` 接 y）。
  3. 真分支常量 **`1`**、假分支常量 **`2`**，都接 Case 的**输出隧道**。
  4. **移位寄存器**（初值 0）+ **加**：`SR值 + Case输出 → SR`；**右 SR → `结果`**。
- **预期**：`结果 = min(N,2)*1 + max(N-2,0)*2`（N=0→0、1→1、2→2、5→8、10→18）。
- 建好后：提取核对（控件名/帧/端子）→ 写 `nest_gen.py`（模板法）→ 验证上述向量 → 接入 batch。

### 路线 B（程序化，硬骨头，多步/有风险）
从 `loop_gen` 的 forLoop 出发，把 `case1` 的 `select` 子树插进**帧内 diag**：
1. 克隆 `select#162` 子树（uid/TypeID 重映射）。
2. 插入帧 `diag#215` 的 `zPlaneList`/`nodeList`，并把其端子加入**内层 `sRN#224`**。
3. 补 **Boolean 类型槽**（参考 `case_gen` 加 FT6 的做法）。
4. 接线：`lSR 值 → Case 输入隧道`、`Case 输出 → Add.in`、选择器 ← `i < 2`（Less 原语）。
   - **分支**必须"一条信号多端点"，线表用**黄金路径** `07000800000500032B363D468640`（`0208` 只适用 2 点，会 broken）。
5. 重建 + 加载验证；再跑数值向量。

## 5. 关键纪律 / 踩过的坑（务必遵守）
1. **结构嵌套易 broken → LabVIEW COM 短暂假死（约 1 分钟自恢复）**；先静态校验（回提取/uid_graph）再碰 COM。
2. **分支用一条信号多端点 + 黄金路径线表**；同源两条信号会 broken。
3. **新增控件命名**（T20 已解决）：每个新增控件要 **fPDCO + ddo 两个 heap → 同一个新 FlatTypeID（Label=控件名）**，`TypeDescSlice.Count += 2`。
4. **`prim_gen` 新槽起点 = 骨架实际 `TypeDescSlice.Count + 1`**（本会话已修复；否则自定义骨架槽冲突）。
5. 输出隧道在通道 A 不可用 → 循环内出数据用**移位寄存器**；结构内端子全部接线。
6. 生成物只写 `gen\`；**不要动用户其它 VI**；参考用户 VI 时先复制再提取（`gen\tmp\file_probe\` 已有先例）。
7. VBS：UTF-16LE/ANSI + CRLF；变量名唯一；结果写文件；路径含空格加引号。

## 6. 验收判据（本模块）
- 生成含 **For+Case 嵌套**的 VI，`OPEN_OK` / 规范化 OK；
- 运行向量 **N=0,1,2,5,10 → 0,1,2,8,18** 全 PASS；
- 加入 `batch_run.py`（新 runner）后**全量回归全绿**（当前基线 21/21，新增后 22/22）。

## 7. 下一步（新对话从这里开始）
1. 用户选定 **路线 A（建模板）** 或 **路线 B（程序化）**。
2. 路线 A：等 `nested_for_case_template.vi` → 提取核对 → `nest_gen.py` → 验证 → 入 batch。
3. 路线 B：按 §4 分步实现（先克隆→插帧→加载；再接选择器/计算；每步验证）。
4. 完成后：REPORT 续写（T24）、更新 `QUICKSTART_zh.md`。

## 8. 子 VI（后续）
本模块过了之后，用户还需要"**写/接子 VI**"的能力（生成调用链）。现有 `subvi_gen.py` 仅支持固定 donor/callee（相对链接）；
泛化到任意 `vi.lib`/`polyIUse` 调用是后续任务（见 `HANDOFF_FILE_PROCESSING.md` §4 Route B 相关经验）。
