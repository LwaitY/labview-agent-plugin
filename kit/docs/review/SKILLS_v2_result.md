# task-13 交付报告：知识固化 v2（连接器参考 + G2 门禁 + 组件 SOP）

> 作者：history-analyst｜2026-10-22｜对应 task-13（revision 2→3）
> 全部为文档产物；**未跑 COM/VBS、未改 `gen\`、未写 `.vi`、未做 git 操作**。行号以冻结基线 `0a562d1` 为准。

## 0. 一句话结论

"造一个 `verified=true` 的组件"此前只存在于 `COMPONENTS_SPEC.md` 的表格里，缺三块可执行知识：**连接器到底长什么样**（静态可读但不可写）、**离线能验到哪一步 / 真机门禁怎么判绿**（`BLOCKED_LV=78`）、**从 GUI 造 VI 到置真的九步动作**。本次把三块补齐为：1 篇连接器参考（进 `labview-vi-heap`）、`labview-verify` 的 G2 门禁小节、1 份九步 SOP。仍缺的硬能力是 **M3-a 后半程的类型递归导入**（`IR_result.md:457-476`）——没有它，组件能被 `vi_ir` 读懂，但还不能被生成器实例化。

## 1. 交付清单

| 文件 | 类型 | 行数 | 字符 | 说明 |
|---|---|---|---|---|
| `docs\skills\labview-vi-heap\references\connector-conpane.md` | 新增 | 146 | 8741 | CONP/CPC2/CPD2/conPane/ConnectionDCO/两层接口 |
| `docs\skills\labview-verify\SKILL.md` | 增补 | 98 | 6388 | 新增「G2 真机门禁」小节；修过期表述 |
| `docs\skills\labview-verify\references\pipeline.md` | 增补 | 130 | 6445 | 新增 §7 G2 门禁表 + `BLOCKED_LV=78` 契约 |
| `docs\COMPONENT_AUTHORING_SOP.md` | 新增 | 177 | 9539 | 九步 SOP（S1–S10）+ `file.write_text` 全样例 |
| 本报告 | 新增 | — | — | 证据与缺口 |

行数口径：`[System.IO.File]::ReadAllText` 数 LF（本环境 `Get-Content` 统计不可靠）。

## 2. 三个交付物各解决了什么

**2.1 连接器参考**（`connector-conpane.md`，9 节）
- §2 三层对象模型：`LIvi/VIVI`（链接身份）≠ `CONP`（连接器类型引用）≠ `conPane/cons/ConnectionDCO`（实例与槽位）。
- §3.1 `CONP` 只含一个 `<TypeDesc TypeID>`，端子明细**不在 CONP 里**（`IR_FEASIBILITY.md:20-23`）；查端子读 `FPHb.conPane`。
- §3.2 `cons elements="12"` 是**槽位数**不是数组长度，4 端子 VI 只序列化 index=1/3/9/11（`IR_result.md:287-292`）；按 `index`（缺失按 `conNum`）读，绝不可按数组下标。
- §3.4 唯一可靠的"3 端子"事实来源：`sub_add_template.vi`，`pattern=0x10`、`conId=4802`、`cons=[164,124,72]`、0=结果出/1=输入B/2=输入A（`IR_result.md:330-340`、`docs\REPORT.md:1800-1802`）。
- §3.5 两层接口 L-A/L-B：`conpane_no_assignments`（0 端子 ≠ 没有连接器）vs `no_conpane`（真没有），这是 SOP 里"端子 0 但控件都在"的判据。
- §3.6 已证死：连接器不能文件级新建/改，`VI.ConnectorPane` 在 2025 报 438（`docs\REPORT.md:1795-1797`）。
- §3.7 + §6：CPC2/CPD2 复杂形态 pylabview 未解析（`lib\pylabview\pylabview\LVblock.py:1454`），故 `[待验证]` 全部归因到上游实现缺位。

**2.2 G2 门禁**（`SKILL.md:54-73`、`pipeline.md:100-129`）
- 顺序：`python setup_check.py` → `python gen\scripts\batch_run.py list` → `batch_run.py run` → `python gen\scripts\golden.py check` → `python gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"` → 全绿才写 `docs\BASELINES.md` 的 S1 行（`BASELINES.md:60-82`）。
- 判绿契约：无 LabVIEW 时三个入口都返回 `BLOCKED_LV=78`，**不等于 PASS**；`batch_run.py:632-637`、`diff_regress.py:60/347/400`、`vibe.py:499/547`、`regress_selftest.py:185-186` 均已断言（`tools\regress_selftest.py:229` 断言 CI 侧 `rc_host == 78`）。
- 顺手修掉 task-8 的过期判断：`gen\verify\expectations\` 已落地 6 份，只有 6/27 用例走它（`batch_run.py:135/142/237/245/253`），其余仍内联——原文"未落地、直跑整片判红"已不成立。

**2.3 组件 SOP**（`COMPONENT_AUTHORING_SOP.md`，S1–S10）
- S1 GUI 造 VI（最稳，文件级新建控件双向可行但连接器不行）→ S2 端子命名/方向（名字=FlatTypeID 的 Label，改可见标题无效，`docs\REPORT.md:1588`）→ S3 保存到 `components\vi\<category>\` → S4 `vi_ir.py` 回读（离线第一道门禁）→ S5 写 `registry.json` → S6 L1 回提取 + uid 图 → S7 golden sha256 → S8 L2 MassCompile（`[未执行]`）→ S9 L3 test bench（`[未执行]`）→ S10 才置 `verified=true`。
- 每步给真实命令、期望输出、判失败依据；样例用 P0 的 `file.write_text`（`registry.json` 中已有条目，`verified:false`）。

## 3. YAML frontmatter 校验（实际输出）

命令：`python -X utf8 -c "yaml.safe_load(frontmatter)"`（PyYAML 6.0.3、Python 3.12.10）

```
labview-interop          name=labview-interop         dir_match=True  desc40=LabVIEW 与外部硬件/语言互操作（VISA/SCPI、串口、GPIB、TC
labview-template-extract name=labview-template-extract dir_match=True desc40=从已有 VI 提取结构、搭模板、做参数化并登记复用时使用；触发词：模板、temp
labview-verify           name=labview-verify          dir_match=True  desc40=生成 VI 后的验证与回归（L0–L4 分级、batch_run 用例、失败排查
labview-vi-heap          name=labview-vi-heap         dir_match=True  desc40=读写 LabVIEW .vi 的二进制/XML 堆结构（RSRC/BDHb/FP
```
4/4 解析通过、4/4 `name` 与目录同名。新增参考文件 `connector-conpane.md` **按惯例不带 frontmatter**（与既有 8 篇 references 一致，首行是 `# 标题`）；其机器可读性由 `vi_ir.py --json` 承担，不靠 YAML。

## 4. `[待验证]` 清单（8 处，逐条归因）

| # | 位置 | 内容 | 归因 |
|---|---|---|---|
| 1 | `connector-conpane.md:5` | 图例行（定义 `[待验证]` 语义） | 定义，非结论 |
| 2 | `connector-conpane.md:111` | §6 标题 | 索引，非结论 |
| 3 | `connector-conpane.md:115` | `pattern` 数值与编辑器 UI 布局的对应 | 需 GUI/人工；`IR_result.md:485` |
| 4 | `connector-conpane.md:116` | 端子 `index` 顺序是否 = 运行期 `paramIdx` | 需 COM 映射；`IR_result.md:484` |
| 5 | `connector-conpane.md:117` | CPC2/CPD2 完整解析 | 上游未实现 `LVblock.py:1454`；`IR_result.md:487` |
| 6 | `connector-conpane.md:118` | 生成物空连接器是缺陷还是"只走 L-B" | 需生成/加载闭环；`IR_result.md:486` |
| 7 | `connector-conpane.md:119` | 多态 `PUPV` 类型链是否影响端子解析 | 只列名字未做类型匹配；`IR_result.md:489` |
| 8 | `COMPONENT_AUTHORING_SOP.md:174` | VBS 对 Path/String 的 `SetControlValue` 变体传参 | task-13 不跑 COM，未实测 |

另：SOP 中 `[未执行]` 12 处（S8/S9 两节 + 表格行），标注"需要 LabVIEW 在场"的动作一律未执行；连接器参考中 `[实测]` 10 处、`[假设]` 2 处（明确标注而非混写）。

表内短名的全路径：`connector-conpane.md` = `docs\skills\labview-vi-heap\references\connector-conpane.md`；`SKILL.md`/`pipeline.md` = `docs\skills\labview-verify\` 下同名文件；`LVblock.py` = `lib\pylabview\pylabview\LVblock.py`。

## 5. 与 `R12_CONNECTOR.md` 的一致性核对

**核对结果：无法核对——`docs\review\R12_CONNECTOR.md` 在本次写作结束时（2026-10-22）仍不存在**（`os.path.exists()` 为 `False`；`docs\review\` 下只有 A/B/C/D/IR_FEASIBILITY/IR_result/M0/M1/M2_result/SKILLS_result）。
留给 code-auditor 的比对清单（已写进 `connector-conpane.md:123-131`）：
1. `CONP` 是否= "一个 TypeID 的引用"（本文按 `IR_FEASIBILITY.md:20-23` 与 `LVblock.py:1429-1495` 断言）。
2. `elements="12"` 的语义（槽位数 vs 序列化项数）。
3. `cons` 的 index 空间是否等于 `conNum`（含 `slot_realigned` 场景）。
4. `CPC2/CPD2` 是否真的只在 LLB 形态出现（`isSingleTDIndex`）。
5. 生成物 29/31 空连接器的归因（缺陷 vs 设计）。

## 6. 引用完整性（每条锚点均已打印原文核对，不是按"章节+偏移"推的）

| 锚点 | 断言 | 核对 |
|---|---|---|
| `docs\REPORT.md:1795-1797` | 连接器不能文件级新建/改，`VI.ConnectorPane`=438 | ✅ 原文一致 |
| `docs\REPORT.md:1588` | VI Server 名 = FlatTypeID 的 `Label` | ✅ |
| `docs\COMPONENTS_SPEC.md:18-31` | `components\` 目录规划与门禁 | ✅ |
| `docs\review\IR_result.md:457-476` | 后半程缺 VCTP 原始 defs / caller 插入点 | ✅ |
| `docs\review\IR_result.md:484-489` | 5 条未验证项 | ✅ |
| `docs\review\IR_FEASIBILITY.md:20-23` | CONP 只含一个 TypeDesc | ✅ |
| `lib\pylabview\pylabview\LVblock.py:1454` | 复杂 CONP 未解析 | ✅ 三处 TODO |
| `docs\BASELINES.md:60-82` | G2 操作单与 S1 填写位置 | ✅ |
| `gen\scripts\batch_run.py:72-78` | expectations 为唯一期望源 | ✅ |
| `gen\scripts\diff_regress.py:60/347/400` | `EXIT_BLOCKED=78` 与 `--require-labview` | ✅ |
| `gen\scripts\vibe.py:499/547` | `BLOCKED_LV=` 输出 | ✅ |

引用密度（含 `path:line` 的行 / 总行）：连接器参考 37/146 = 25.3%（去重引用 41）、`verify\SKILL.md` 11/98 = 11.2%（15）、`pipeline.md` 16/130 = 12.3%（16）、SOP 19/177 = 10.7%（20）；四文件合计 551 行 / 31,113 字符 / 去重引用 81。

**全量审计**（可复现）：对上述 4 文件 + 本报告共 5 个文件，抽出 **70 条完整路径形 `path:line` 引用**，逐条检查"文件存在 + 行号 ≤ 文件行数"，输出 `checked=70 bad=0`。审计只覆盖带目录的完整路径；表内短名（见 §4 脚注）不在其中。

## 7. 顺带发现的既有文档缺陷（已修 / 待 Lead 决策）

1. **已修**：`labview-verify\SKILL.md` 原文称 "`gen\verify\expectations\` 未落地、直跑 batch_run 会整片判红"——实际 6 份已落地（M1 产出），已改为"6/27 走 expectations，其余内联"。
2. **已修**：`pipeline.md` 无 `BLOCKED_LV` 契约，CI 会把"没装 LabVIEW"误读成失败/成功；已补 §7。
3. **已修**：`BLOCKED_LV`、`golden.py`、`expectations/` 都是冻结基线 `0a562d1` **之后**（M1）的产物——基线里 `batch_run.py` 搜不到 `BLOCKED_LV`（`git show 0a562d1:gen/scripts/batch_run.py | Select-String BLOCKED_LV` → 0 命中）。原 skill 红线"行号以基线为准"与引用 G2 代码产生矛盾，已在 `SKILL.md:67` 与 `pipeline.md:102` 标注"本节行号=工作树"。
4. **待决策**：golden 实际落 `gen\verify\golden\`（28 份），SPEC 规划的 `components\golden\` 未建；两套位置并存会再次造成"证据找不到"。
5. **待决策**：`tools\vi_ir.py` 已 781 行、65/65 自检通过，但**不是 skill**；是否把它提升为 `labview-verify` 的官方第一步，需要 Lead 拍板（我只在 SOP S4 引用，未改 `tools\`）。

## 8. 缺口（诚实清单）

1. M3-a 后半程未做：callee 类型图 → caller 类型图的递归导入/重编号（`IR_result.md:457-476`），因此**组件目前无法被生成器实例化**。
2. S8/S9 全部 `[未执行]`：G2 真机门禁仍等 LabVIEW 2025 在场（`BASELINES.md:41` 记为"仍未验证"）。
3. 组件资产目录未建（`components\vi|golden|tests|README.md` 均不存在，只有 `registry.json` 14 条 14/14 `verified:false`）。
4. 通用 L3 驱动脚本缺失：`verify_multi.vbs` 只支持数值（`SetControlValue name, CDbl(value)`），字符串/Path 目前只有 `verify_file_write.vbs` 一个特例。
5. `R12_CONNECTOR.md` 缺失导致一致性核对未完成（见 §5）。
6. 未做"安装到 `C:\Users\user\.dsh\skills\` 后触发词实测"（沙箱不可写该目录，需 Lead 复制）。
