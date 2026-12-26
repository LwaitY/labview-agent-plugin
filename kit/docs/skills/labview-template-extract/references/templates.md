# 模板与 donor 清单

> 目录：`<repo>\gen\templates\`（15 个 `.vi` + 2 个说明文档 + 1 个未命名文件）
> 提取物：`<repo>\gen\extract\<tag>\`（每模板一目录；含 `<tag>.xml`、`<tag>_BDHb.xml`、`<tag>_FPHb.xml`、`fp_terms.json` 等）
> 状态说明：✅=有生成器且回归覆盖；⏳=结构已验证但无模板/无生成器；❌=缺

## 1. 模板清单

| 模板 | 大小 | 结构 / 用途 | 生成器 | 状态 |
|---|---|---|---|---|
| `skeleton_io.vi` | 4007B | 标量骨架：输入A/输入B/结果 三控件 | `prim_gen.py` / `flow_gen.py` / `skeleton_gen.py` | ✅ |
| `skeleton4.vi` | 4169B | 4 输入骨架（多常量/多原语） | `flow_gen.py`（flow_multi4） | ✅ |
| `skeleton_array.vi` | 4218B | 数组控件骨架（数组入/标量出） | `array_gen.py` | ✅ |
| `while_template.vi` | 3986B | While + `lCnt/lTst` + 内部 Add(i,1)/Less(_,5) + lSR/rSR | `while_gen.py` | ✅ |
| `array_sum_template.vi` | 4292B | 数组归约（1 数组入 → 1 标量出） | `array_gen.py` | ✅ |
| `array_maxmin_template.vi` | 4745B | Array Max & Min（4 输出：max/idx/min/idx） | `maxmin_gen.py` | ✅ |
| `nested_for_case_template.vi` | 5164B | For 套 Case（阈值/真/假三常量 dco #350/#411/#439） | `nest_gen.py` | ✅ |
| `sub_add_template.vi` | 4156B | 3 端子子VI（Pattern=0x10、conId=4802、cons=[164,124,72]） | `subvi_gen.py` | ✅ |
| `file_write_template.vi` | 6003B | Write Delimited Spreadsheet（TAB、2D 数据、Path、追加、转置） | `file_gen.py` | ✅ |
| `file_read_template.vi` | 6090B | Read Delimited Spreadsheet（Path → 2D 数据） | `file_gen.py` | ✅ |
| `Test-SubVI-Add.vi` | 5868B | 加法子VI（被调用方样本） | `subvi_gen.py`（callee） | ✅ |
| `Test-SubVI-Multiply.vi` | 5853B | 乘法子VI（被调用方样本） | `subvi_gen.py` | ✅ |
| `t5_custom3.vi` | 4098B | T5 命名验证用自定义骨架 | 实验用 | — |
| `Drop-Add-Function-Inside-While-Loop.vi` | 22931B | 官方教程说明图（**没有真实 whileLoop**，不能当 donor） | — | ❌ 不可用 |
| `flatseq_template.vi` | — | 平铺/层叠序列（共用 `flatSequence`） | 待建 | ❌ **缺** |
| `未命名 4.vi` | 4292B | 手工残留（与 array_sum 同尺寸，来源不明） | — | 清理候选 |
| `HOWTO_build_templates.md` | 9664B | 人搭模板的说明（见 §4） | — | 文档 |
| `文件模板_简明搭建指南.md` | 3210B | 文件读写模板的简明步骤 | — | 文档 |

## 2. 相关数据与产物

| 路径 | 内容 | 可再生性 |
|---|---|---|
| `gen\extract\` | 800 文件 / 3.61MB，每模板的 XML 与块提取 | **可**：`readRSRC.py -i -x <template.vi>` |
| `gen\out\` | 32 个生成的 `.vi` | 可（重跑生成器） |
| `gen\manifests\` | 14 个 json（11 个 `batch_*.json` + 3 个 `vibe_*`），**无 templates registry** | — |
| `gen\scan\structure_inventory.json` | 结构清点（15KB） | 半可重建（`structure_kit.py inventory`） |
| `gen\scan\refs\{case1,distcallee,iuse1,iuse3,squares}` | donor 引用块样本（原 .vi 已不在库内） | 半可重建 |
| `gen\verify\batch_20261021_225353.json` | 27/27 唯一质量证据（35.5KB） | **不可再生**，必须保留 |

## 3. 结构类名与关键字段（搭模板时对照）

| 结构 | class | 关键子元素 |
|---|---|---|
| For 循环 | `forLoop` | `diagram`、`i`/`N` 端子、`lSR`/`rSR` + `srDCOList`、`tunnelList` |
| While 循环 | `whileLoop` | `lCnt`/`lTst`、`conditional` 端子、`srDCOList` |
| 条件结构 | `select` | `caseSel` + 每隧道 `selTun`、`<tunnelList>`、`diagramList`、`<SelectRangeArray32>`+`selString` |
| 平铺/层叠序列 | `flatSequence` | `sequenceList` → `sequenceFrame` → `termList`(term 包 `seqTun`) + `tunnelList` + `diagramList` |
| Diagram Disable | `commentNode` | `commentTun` + 2 帧 `diagramList` + `activeDiag` + `commentMode=True` + `commentSelInfoArray` |
| Feedback Node | `conditionalFeedbackDCO` | `leftFeedback`/`rightFeedback`/`hiddenFBNode` |
| 子VI 调用 | `iUse`（多态 `polyIUse`） | `iUseDCO`（`paramIdx`=连接器序号）、`<LIvi>`/`<VIVI>`、`<LIbd>`/`<IUVI>` |
| 属性节点 | `propNode` | 4 固定端子 + N 个 `propItem` + `dcoList` + `permDCOList` + **`oMId`** |
| 调用节点 | `invokeNode` | 类似 propNode，`ival` 参数列表 |

## 4. `HOWTO_build_templates.md` 结构（人搭模板时按这个写文档）

| 行 | 内容 |
|---|---|
| 1 | 标题与适用范围 |
| 7 | **通用注意**：模板须独立可运行；控件标签精确；保存为独立 `.vi`；不入工程/库；文件名 ASCII 固定；变量全部来自输入控件 |
| 16 | `flatseq_template.vi` 搭建步骤（平铺/层叠） |
| 47 | `timedloop_template.vi` 搭建步骤 |
| 92 | §三 `array_maxmin_template.vi`（4 输出端子角色对齐） |
| 122 | §四 `file_write` / `file_read` 模板（TAB 分隔、Path/追加/转置槽位） |

## 5. 现有能力边界（模板法的真实上限）

- 已覆盖：标量运算/表达式 DAG、For/While 累加、数组归约（Sum/Product/Max&Min）、Case、For+Case 嵌套、3 端子子VI、vi.lib 单端子调用、文件读写（TAB）。
- 缺：序列（待建）、事件结构、簇/枚举、>3 端子子VI、任意化多态调用、文件"读回任意列宽/多 sheet"、Timed Loop 落地。
- 只要目标不在"已覆盖"列表里，正确动作就是**新搭一个模板**，而不是扩展 Python 拼接逻辑。

## 证据锚点（每条结论从哪来）

| 结论 | 证据 |
|---|---|
| 模板清单与状态（skeleton_io / while / array_sum / array_maxmin / flatseq 待建 …） | `docs\QUICKSTART_zh.md:88`-`100` |
| 各模板字节大小 | 实测 `<repo>\gen\templates\` 目录列表 |
| `sub_add_template` 3 端子（0=结果 / 1=输入B / 2=输入A、conId=4802、cons=[164,124,72]） | `docs\HANDOFF_SUBVI_NEXT.md`；`docs\REPORT.md:673` |
| `array_sum_template` 可换 prim 做乘积（1903_210 / 1904_211 / 1907_203） | `docs\REPORT.md:1383`-`1430`、`:1461` |
| 平铺/层叠共用 `flatSequence`；Timed Loop 可行；Disable=`commentNode` | `docs\REPORT.md:1290`-`1382` |
| `gen\extract\` 800 文件 / 3.61MB 可重建 | `docs\review\A_codebase_audit.md:366`-`399` |
| `batch_20261021_225353.json` 是唯一质量证据、不可再生 | `docs\review\A_codebase_audit.md:521`（§11 回归证据）；`docs\review\C_verification.md:29` |
| 文件读写实为 polyIUse 调 vi.lib、TAB 分隔 | `docs\REPORT.md:1541`-`1575` |
| 模板须独立可运行、文件名 ASCII 固定 | `gen\templates\HOWTO_build_templates.md:7` |
| NI 随附示例不要进公开仓库 | `docs\review\D_tooling.md:453`（§8 版本与许可风险） |
