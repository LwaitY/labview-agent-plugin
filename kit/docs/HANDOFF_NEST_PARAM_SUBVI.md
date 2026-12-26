# 交接（续）：结构嵌套已完成 → 下一步「参数化 + 子 VI」——新对话专用

> **状态（2026-10-20）：两项均已完成。** `nest_gen.py` 已参数化（cond/true/false）；
> 子 VI 走模板法（`sub_add_template.vi` 3 端子连接器）+ `call_gen.py`，端到端验证 3+5=8；
> 回归 **24/24**（详见 REPORT T25）。文件级改连接器（`conn_gen.py`）为失败实验，勿再依赖。

> **新对话开场白（直接复制）**：
> 读 `D:\Users\user\Documents\Default Project\labview-vibe\gen\HANDOFF_NEST_PARAM_SUBVI.md`，
> 继续任务：**(1) 把 For+Case 嵌套生成器参数化；(2) 打通"写/接子 VI"能力**。
> 每步闭环验证+实测证据汇报；重大决策先问我；宿主 LabVIEW 2025，**不要动用户自开的 LabVIEW 2023 实例**。

---

## 0. 一句话现状
**结构嵌套（For 里套 Case）已完成并通过独立复核**：回归 **22/22**，`nest_for_case` 5/5 PASS，
结构审计确认真实嵌套。当前实现是**模板法**，`nest_gen.py` 只"克隆模板+改名"，**尚未参数化**；**子 VI 能力仍待做**。

## 1. 已完成（含独立复核证据）
- 模板：`gen\templates\nested_for_case_template.vi`
  - For(N=输入N) + Case(选择器 `i<2`) + 真分支常量1/假分支常量2 + 移位寄存器累加 → 结果。
  - 公式：`结果 = min(N,2)*1 + max(N-2,0)*2`。
- 脚本：`gen\scripts\nest_check.py`（静态核查）、`nest_fix.py`（补"右SR→结果"一处信号）、`nest_gen.py`（克隆模板→改名→重建→规范化；`run` 复用 `verify_multi.vbs`）。
- 回归接入：`batch_run.py` 新增 `nest_for_case`（runner=`nest`，5 向量）。
- 报告：`REPORT.md` **T24**。

### 复核结论（另一位 AI 已独立验证，属实）
- `verify\batch_20261018_182311.json`：total 22 / pass 22，无 FAIL；`audit_full_20261018.log` FAIL=0。
- 单项复跑：`batch_run.py run --only nest_for_case` → PASS。
- 逐值复跑：**N=0→0、1→1、2→2、5→8、10→18** 全 PASS。
- 结构审计：`select#230` 在 `forLoop#141` 帧内（`diag#149`），Case 2 帧各含常量（#439/#411），`srDCOList=['475']` → **真实嵌套**。

## 2. 已知限制（下一步要解决）
1. **`nest_gen.py` 未参数化**：不能改条件阈值（现固定 `i<2`）、不能改真假分支常量（现 1/2）、不能换方向（Case 里套 For）。
2. 模板**左移位寄存器初值未接线**（LabVIEW 默认 0，运行合法）；`nest_fix.py` 对模板做过一处信号修补。
3. `nest_gen` 每次 build 都重新提取模板（稳，但稍慢）。

## 3. 下一步任务 A：把 `nest_gen.py` 参数化
目标：一条命令即可改变嵌套逻辑，且仍闭环验证。
建议参数：
- `--cond <k>`：条件阈值（`i < k`），默认 2；
- `--true <v>` / `--false <v>`：真/假分支常量（默认 1 / 2）；
- `--name`；
- 期望值按 `N` 自动算：`sum_{i=0..N-1} (i<k ? true : false) = min(N,k)*true + max(N-k,0)*false`。
实现思路（二选一）：
- **改模板的常量/阈值**：模板提取后，用 `plan_const`/直接改 `bDConstDCO` 的 `ConstValue`（8 字节大端 IEEE754 + 尾随 00），阈值常量同理；
- 或**用户建更多模板**（每种嵌套一个）——不推荐，参数化更通用。
验收：`--cond 3 --true 5 --false -1` 等组合，多个 N 向量与 Python 计算值全 PASS；并入 batch 全量回归绿（现 22/22）。

## 4. 下一步任务 B：子 VI（写/接）
现状：`gen\scripts\subvi_gen.py` 只支持**固定 donor/callee**（`Point to Distance on Board.vi`，相对链接，iUse 克隆 + `type_import`）。
要做"任意子 VI 调用链"：
1. **先小实验**：把一条 `iUse` 调用（简单数值连接器）泛化到另一个 VI，验证 type_import + LIvi 相对链接可用。
2. 再扩 **`polyIUse`（多态调用，如 `vi.lib\Utility\file.llb\Write Delimited Spreadsheet`）+ `<vilib>` 链接** → 这是"文件读写/常用函数/调用链"的关键（见 `gen\HANDOFF_FILE_PROCESSING.md` §4 Route B）。
3. 最终支持"一个顶层 VI 调多个子 VI、按需拼装"的复杂 VI。
> 用户明确：结构嵌套这步过了之后，**需要你帮助写/接子 VI**。

## 5. 关键机制 / 坑（务必遵守）
1. **结构内出数据不能用输出隧道**（通道 A 不可用）→ 用**移位寄存器**（lSR/rSR）并登记 `srDCOList`。
2. **分支**：同源扇出必须"一条信号多端点"，线表用**黄金路径** `07000800000500032B363D468640`（`0208` 只适用 2 点，会 broken）。
3. **新增控件命名**（T20）：每个新增控件要 **fPDCO + ddo 两个 heap → 同一新 FlatTypeID（Label=控件名）**，`TypeDescSlice.Count += 2`。
4. **`prim_gen` 新槽起点 = 骨架实际 `TypeDescSlice.Count + 1`**（已修复）。
5. **Less 等比较原语别按端口号猜语义**：以运行向量为准（T24 踩坑：`常量→in1、i→in2` 才是 `i<2`）。
6. 坏结构会让 LabVIEW COM **短暂假死约 1 分钟自恢复**；先静态校验（回提取/uid_graph）再碰 COM。
7. 生成物只写 `gen\`；**不动用户原始 VI**（参考时先复制再提取）。
8. VBS：UTF-16LE/ANSI + CRLF；`GetVIReference` **必须传绝对路径**。

## 6. 环境与命令速查
```powershell
# 宿主确认（应显示 version=25.1f0）
cscript //Nologo gen\scripts\tmp\probe_version.vbs
# 全量回归 / 单项
python gen\scripts\batch_run.py run
python gen\scripts\batch_run.py run --only nest_for_case
# 嵌套生成/单项运行
python gen\scripts\nest_gen.py build --name batch_nest_for_case
python gen\scripts\nest_gen.py run --vi gen\out\batch_nest_for_case.vi --n 5 --expect 8
# 结构审计
python gen\scripts\nest_check.py --vi gen\out\batch_nest_for_case.vi
```

## 7. 相关文档
- `gen\REPORT.md`（T1~T24；T24=嵌套）
- `gen\HANDOFF_NEST_FOR_CASE.md`（本模块的"起始"交接，已被本文档续接）
- `gen\HANDOFF_FILE_PROCESSING.md`（文件处理/子 VI 泛化的前期调研）
- `gen\QUICKSTART_zh.md`（用户手册）

## 8. 建议执行顺序
1. 先做 **任务 A（参数化 nest_gen）**——改动小、收益直接、可立刻验证。
2. 再做 **任务 B（子 VI）**——先数值连接器小实验，再 polyIUse/vi.lib 泛化。
3. 每步：改 → 生成 → 回提取/UID → 运行数值验证 → 入 batch → 全量回归绿。
