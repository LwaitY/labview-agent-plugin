# FP 控件克隆：文件级可行性（离线证据）

> 目标：回答"能不能不打开 LabVIEW，把 donor 前面已有的控件搬到 target 前面"，以及**如果现在还不行，缺的是什么**。
> 结论先说：**控件在文件里是三处协同的对象**，搬迁路径已经算得出来（`tools/fp_clone_probe.py`，自检 16/16），但**类型导入没实现**，所以本仓现在给不出能打开的 VI（`fp_construct` 仍为 false，D-018 不变）。
> 全部证据可离线复跑：`python -X utf8 tools/fp_clone_probe.py --selftest`。

## 1. 一个控件在 `.vi` 里到底有几处

以骨架 `gen/extract/skeleton/`（3 个 NumFloat64 控件、连接器空）与 `gen/extract/sub_add_template/`（3 端子 0x10/4802）为例：

| 位置 | 文件/行 | 内容 | 少写会怎样 |
|---|---|---|---|
| 前面板控件本体 | `skl_FPHb.xml:87` / `:241` / `:394` | `<SL__arrayElement class="fPDCO" uid="201|87|60">`：`objFlags`（66048 控件 / 66049 指示器）+ `typeDesc TypeID(k)` + 内嵌 `<ddo class="stdNum" uid>`（自带 `TypeID` 与 `StdNumMin/Max/Inc`）+ `partsList` 里的 `label/textRec/text` | 前面板上没这个控件；`textRec` 里的名字是 LV 私有编码，必须 `fixtext.decode_lv` 解（否则中文名永远是乱码，见 `tools/fp_clone_probe.py::_label_of`） |
| 计数 | `skl_FPHb.xml:7`（`ddoList elements="3"`）、`:86`（`zPlaneList elements="3"`） | 前面板对象数组长度 | 块加了、计数没加 → LabVIEW 读到越界/丢块 |
| 框图端子 | `skl_BDHb.xml:13`（`termList elements="3"`）+ `:5`（`zPlaneList`） | `<SL__arrayElement class="fPTerm" uid="62|89|203">`，其中 `<dco uid="201|87|60" />` **指回**前面板控件的 uid | 控件显示但**接不上线**（BD 里没有可连的端子） |
| 连接器端子 | `skl_FPHb.xml:552`（`conPane`）、`:554`（`<cons elements="12" />` 空） | `<ConnectionDCO uid=控件 uid>` + `conNum` | 作为子 VI 被调用时没有该端子（这就是 `gen/out` 里 29/31 个 VI 连接器为空的现状） |

> 关键关系：`fPTerm` 与 `fPDCO` **uid 不同**，靠 `dco uid=` 一对一引用；`cons` 里引用的是 `fPDCO` 的 uid。三处 uid 必须同一张表里分配，不能各分各的。

## 2. 现在能自动算出什么（已实现）

`tools/fp_clone_probe.py`（只读，零 COM，`SCHEMA="fp-clone-plan/1"`）：

```powershell
python -X utf8 tools\fp_clone_probe.py --donor-extract gen\extract\sub_add_template `
    --target-extract gen\extract\skeleton --pick "输入A" --pick "输入B" --pick "结果" --out gen\tmp\fp_clone
```

实测（真数据）：

| pick | 状态 | donor uid | new uid | TypeID(donor) |
|---|---|---|---|---|
| 输入A | CLONE_PLANNED | 72 | 217 | 5 |
| 输入B | CLONE_PLANNED | 124 | 233 | 3 |
| 结果 | CLONE_PLANNED | 164 | 249 | 1 |

- uid 分配：从 target 现有 max_uid（201）+1 起，**按上一块实际占用**递推；块内 uid 只做整体偏移（相对间距不变），已由测试 `test_cloned_xml_keeps_uids_relative_spacing` 与 `test_plan_assigns_uids_above_target_max_without_overlap` 钉住——uid 重复会让 LabVIEW 直接崩溃，不是报错。
- 计数：`zPlaneList`→5、`ddoList`→5 自动算出。
- 产物：`plan.json` + `PLAN.md` + 每个控件一份 `insert_<名字>.xml`（合法 XML，已用 `ET.fromstring` 回读断言）。

## 3. 还缺什么（硬前提，缺一不可）

1. **类型导入（最大的一块）**：`typeDesc TypeID(5)` 的 5 只在 donor 的 VCTP 里有意义。target 里必须把对应的扁平类型追加进去并重编号。仓库已有两块拼图但**没接起来**：
   - `tools/vi_ir.py --types` 导出 donor 的 types + `import_order`；
   - `tools/vi_type_remap.py::plan_remap()` 算 callee→caller 的复用/追加/交叉引用。
   还差"把选中类型的定义真正写进 target 的 VCTP 段并改所有 `typeDesc`"（`subvi_gen.collect_import_order` 只用来**导入整个 callee 的类型集**，不是单个控件）。
2. **BD 侧 `fPTerm`**：要给新控件在 `skl_BDHb.xml:13` 的 `termList` 里加一条 `fPTerm`（新 uid + `<dco uid=新fPDCO>`），并同步 `zPlaneList`/`termList` 两个计数。本工具目前**只报告**，没生成。
3. **连接器**：`cons` 现在 `elements="12"` 全空。要新增 `<ConnectionDCO uid=新控件>` + `conNum`；`pattern/conId` 必须从**同签名模板成对复制**（D-014/D-016，`pattern/conId` 不是端子数的函数——`tools/vilib_audit.py` 已实测 3 端子既有 `0x10/4802` 也有 `0x19/4803`）。
4. **保存规范化**：即便静态拼对，LabVIEW 加载时仍可能重排 wireTable/uid 表；生成物必须过 `save_vi.vbs` + 回提取对比（现有 `batch_run`/`golden` 流程）。这一步只能在真机日做。
5. **front-panel 几何**：`bounds` 直接抄 donor 会让控件叠在一起（donor 输入A 在 `(113,97,159,162)`）；是否重叠不影响功能，但影响"人看一眼就知道对不对"。建议按 target 已有控件的排布规则重排（暂未实现）。

## 4. 风险评估

| 风险 | 说明 | 缓解 |
|---|---|---|
| 高风险：类型表写错 | VCTP 是"唯一权威"，写错一个 FlatTypeID 就是 5005/6503 或直接崩 | 只在 `vi_type_remap` 的 `plan_remap` 输出上做增量；每次写盘前用 `vi_ir` 回读断言 types.count 与预期一致 |
| 高风险：uid 冲突 | 重复 uid → LabVIEW 崩溃（不是错误码），且 COM 假死约 1 分钟 | 断言全 VI uid 唯一（可复用 `uid_graph.analyze` 的 duplicates 字段） |
| 中：`conNum` 语义 | `conNum=-1` 是"未连接"，0/1/2 是端子序；写错会端子错位 | 端子序按 `fPDCO.conNum` 升序（见 `docs/skills/labview-vi-heap/references/connector-conpane.md`） |
| 中：布局/图片资源 | `partsList` 里有 `ImageResID`，跨 VI 是否通用未验证 | 优先用同 LV 版本的 donor；跨版本场景见 `backport.py` |
| 低：文本编码 | `textRec/text` 是私有编码 | 一律 `fixtext.decode_lv`/`encode_lv` 往返 |

## 5. 建议顺序（每条都能单独验收）

1. **先做类型导入工具**（`tools/vi_type_import.py`）：输入 target types + donor types + 选中索引，输出追加后的 types 段与新索引映射；纯函数 + 自检，不碰 VI。
2. **再做 `fPTerm` 生成**：给定新控件 uid 与 BD 坐标，产出要插入的 XML 片段（可先只做"数值控件"一种）。
3. **接起来做 `fp_construct`**：`fp_clone_probe` 的 plan → type import → FPHb/BDHb 文本级插入 → 写新目录（不覆盖源）。
4. **静态校验**：`vi_ir` 回读断言（控件数 +1、types 数 +N、uid 无重复、`cons` 数对）。
5. **真机验证**（唯一算数的一步）：G2 会话里对该 VI 跑 `save_vi.vbs` + 加载 + 跑一个常量驱动的测试用例。
6. 只有在第 5 步真的通过后，才把 `D-018` 的"`fp_construct` 恒 false"改掉——在那之前 `build_gate()` 不许放宽。

## 6. 与现有决策的关系

- **D-018**：登记 FP 证据 ≠ 能造控件。本工具只是把"要造什么"算清楚，`comp_fab.matrix` 的 `fp_construct` 保持 false。
- **D-014/D-016**：连接器 `(pattern, conId)` 只能采样/成对复制，不能按端子数推——本工具的计划里已把"连接器另算"写成单独一条，不混进 uid 计划。
- **D-035**：证据必须可回读；同理，本工具输出的每个 uid/type 索引都能回读到具体文件行（见 §1 表）。

## 7. 交付物

| 文件 | 说明 |
|---|---|
| `tools/fp_clone_probe.py` | 计划器：读两份 FPHb → 出 uid 重编号计划 + 计数 + blockers；`--selftest` 16 项 |
| `tests/L0/test_fp_clone_probe.py` | 15 例：中文标签解码、连接器读取、uid 不重叠、块内相对间距、计数、blockers、CLI 契约（rc 0/1/2/3）、产物为合法 XML |
