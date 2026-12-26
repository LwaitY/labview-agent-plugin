# M3-a 类型闭包：`vi_ir --types` 与 callee→caller 类型重映射

> 任务：task-11（M3-a 静态半程第二段）。目标是在**无 LabVIEW、无 COM** 的条件下，把 VI 的 VCTP 类型图完整导出，并给出「把 callee 的类型闭包接入 caller」的确定性映射计划（含新 FlatTypeID 分配与引用重编号），为后续 LabVIEW 写回阶段准备**可直接消费的数据**，而不触碰 `.vi` 文件。
>
> | 项 | 值 |
> |---|---|
> | 日期 | 2026-10-22（Asia/Shanghai） |
> | Python | `C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe` 3.12.10 (64-bit) |
> | LabVIEW | 25.1f0（**未运行**，全程未启 COM） |
> | 只读输入 | `gen\templates\*`、`gen\out\*`、`C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\*` |
> | 新增/修改 | `tools\vi_ir.py`(981 行)、`tools\vi_type_remap.py`(542 行)、`tools\vi_ir_selftest.py`(461 行)、本报告 |
> | 红线遵守 | 未跑 COM/VBS/生成器；未写 `gen\` 下任何文件；未写任何 `.vi`；未 git add/commit |
> | 编码 | 4 个 .md/.py 均 UTF-8 无 BOM、CR=0、U+FFFD=0 |

## 目录

1. [交付物与验收命令](#1-交付物与验收命令)
2. [`--types` 输出 schema](#2---types-输出-schema)
3. [实测：3 个 VI 的类型表](#3-实测3-个-vi-的类型表)
4. [与 `gen\scripts\subvi_gen.py` 的接口对齐](#4-与-genscriptssubvi_genpy-的接口对齐)
5. [`plan_remap` 算法](#5-plan_remap-算法)
6. [实测：4 组映射结果 + 自检 24 用例](#6-实测4-组映射结果--自检-24-用例)
7. [M3-a 写回阶段交接](#7-m3-a-写回阶段交接)
8. [偏差与未验证项](#8-偏差与未验证项)
9. [复现命令](#9-复现命令)
10. [结论](#10-结论)

---

## 1. 交付物与验收命令

| 交付物 | 状态 | 说明 |
|---|---|---|
| `tools\vi_ir.py` | 增量修改 | 新增 `build_types()`、`--types`、`--types-out`、`render_types_summary()`、`analyze(..., with_types=False)`；**原 CLI/输出/exit code 全部保持不变**（task-9 的 65 条断言仍全过） |
| `tools\vi_type_remap.py` | 新建 | `defs_from_types()` 适配层 + `plan_remap()` 纯函数 + `--selftest` + CLI |
| `tools\vi_ir_selftest.py` | 只加断言 | 新增 G8 组 10 条断言；总断言 65 → **75** |
| `docs\review\IR_TYPES_result.md` | 本文件 | — |

验收命令与实测结果（全部 exit 0）：

```text
D:\labviewAI> python -X utf8 tools\vi_ir_selftest.py
VI_IR_SELFTEST=PASS 75/75  (skipped 0, 4.5s)

D:\labviewAI> python -X utf8 tools\vi_ir.py "gen\templates\sub_add_template.vi" --types --json
（JSON 顶层含 types 键；types.count=6、types.types 非空；见 §3）

D:\labviewAI> python -X utf8 tools\vi_type_remap.py --selftest
VI_TYPE_REMAP_SELFTEST=PASS 24/24
```

分组断言数（`-v` 实测）：`g1=13, g2=9, g3=17, g4=12, g5=7, g6=2, g7=5, g8=10`，合计 75。
G8 = 「VCTP 类型表闭包（`--types`）+ subvi_gen 交叉验证」，其中 `count==VCTP 定义数` 的实测：`{'addrem': (16,16), 'degrad': (9,9), 'subadd': (6,6), 'call3': (7,7), 'callee': (6,6), 'ptd': (8,8)}`（元组为 `(--types 的 count, main.xml 里实际 FlatTypeID 定义数)`）。

全仓编译检查（既有脚本，只读）：

```text
COMPILE_CHECK=PASS files=95 fails=0 broken=6 (0.5s)   # rc=0
# broken=6 是 task-9 已记录的 6 个损坏 .vbs，属既有问题，不在本任务范围
```

---

## 2. `--types` 输出 schema

`analyze(vi, with_types=True)` 在原有 IR 之外增加一个 `types` 键；`--types-out FILE` 单独写出该对象。顶层键：

| 键 | 类型 | 语义 |
|---|---|---|
| `toplevel_index` | int | CONP 的 `<TypeDesc TypeID="n"/>` 所指 TopLevel Index（本机 4 个样例恒为 1） |
| `toplevel_table` | dict[str,str] | TopLevel 表 `{Index → FlatTypeID 十六进制}`，来自 `<TopLevel><TypeDesc Index="k" FlatTypeID="m"/>` |
| `connector_flat_type_id` | str | 连接器 Function 类型的 FlatTypeID（= `toplevel_table[toplevel_index]`） |
| `connector_pattern` | str\|null | 连接器 Pattern（`0x10` 3 端子 / `0x28` 4 槽 / `0x78` 12 槽 / `0x108`） |
| `roots` | list[str] | **默认映射根** = 连接器 children 中去掉 `Void` 的 FlatTypeID；Function 节点本身不在其中 |
| `roots_int` | list[int] | 同上，整数形式 |
| `import_order` | list[str] | 后序闭包（子先父后、去重）：按此顺序插入 VCTP 可保证引用先于被引用 |
| `import_order_int` | list[int] | 同上，整数形式 |
| `count` | int | 类型总数 = VCTP 中 FlatTypeID 定义数（与 `MainXml.defs` 数量一致，G8 断言） |
| `types` | list[dict] | 按 FlatTypeID 升序的类型条目 |

`types[]` 条目字段：

| 字段 | 示例 | 说明 |
|---|---|---|
| `flat_type_id` | `"0x05"` | `"0x%02X"` 格式（仓库实测最大 33，未跨越 0xFF） |
| `flat_type_id_int` | `5` | 便于直接索引 |
| `type` | `"NumFloat64"` / `"Array"` / `"Cluster"` / `"Function"` / `"Void"` / `"String"` / `"Path"` / `"Boolean"` / `"PolyVI"` / `"NumInt16"` … | LabVIEW 原始类型名（未做数值/容器归一化，理由见 §8） |
| `label` / `label_raw` / `label_decode_ok` | `"数据"` / `" ˝æ›"` / `true` | `label_raw` 是 RSRC 里 `Label="…"` 的原样文本（mac_roman 解码产物）；`label` 为 `encode('mac_roman').decode('gbk')` 还原值，与既有 `gen\scripts\fixtext.py:22` 规则一致 |
| `pattern` / `func_flags` / `has_thrall` | `"0x10"` / `"0x200"` / `"0"` | 仅 `Function` 类型有值，其余为 null |
| `attrs` | `{"Type":"Array","Format":"inline","Label":" ˝æ›"}` | 该 `<TypeDesc>` 的全部属性原样保留 |
| `children` | `[{"index":0,"flat_type_id":"0x04","flags":null,"type":"NumFloat64"}]` | **只取直接子 TypeDesc**；`index` 即元素在 children 中的序列位 |
| `children_count` | `1` | `len(children)`，便于快速判断叶子/Void |
| `dimension` | `{"Flags":"0x00FF","FixedSize":"0xFFFFFF"}` | 仅 `Array` 有（`<Dimension …/>`）；固定尺寸数组可取到 `FixedSize` |
| `raw_def.text` | `"<TypeDesc Type=\"Array\" Format=\"inline\" Label=\" ˝æ›\">\n  …</TypeDesc>"` | **纯元素文本**：从 `<TypeDesc` 起、到配对结束标签止；**不含** `<!-- FlatTypeID n -->` 注释 → 可直接深拷贝插入 caller 的 VCTP |
| `raw_def.comment` | `"<!-- FlatTypeID 5: Type Description -->"` | 该定义前的注释行 |
| `raw_def.line_count` | `7` | 原始段落行数，用于写回时对齐格式 |

`Function` 类型的 `children[].flags` 保留 `<TypeDesc TypeID="n" Flags="0x0900"/>` 的 flags（`0x0100` 位 = 输出方向，task-9 已交叉验证），写回阶段可据此复原端子方向。

---

## 3. 实测：3 个 VI 的类型表

### 3.1 `gen\templates\sub_add_template.vi`（LV 25.0.0，6 类型，3 roots）

```text
D:\labviewAI> python -X utf8 tools\vi_ir.py "gen\templates\sub_add_template.vi" --types
类型表(VCTP): 6 个  TopLevel Index=1  连接器 ft=0x03  pattern=0x10
  roots=0x00,0x01,0x02  import_order=0x00,0x01,0x02,0x03
  ft    type           ch  label / children
  0x00  NumFloat64     0   结果
  0x01  NumFloat64     0   输入B
  0x02  NumFloat64     0   输入A
  0x03  Function       3      [0x00,0x01,0x02]
  0x04  Function       3      [0x00,0x01,0x02]
  0x05  NumFloat64     0
```

`--types --json -o` 的 JSON 前 10 行（`vi`/`vi_name`/`source_sha256` 等顶层字段来自原 IR）：

```json
{
  "vi": "D:\\labviewAI\\gen\\templates\\sub_add_template.vi",
  "vi_name": "sub_add_template.vi",
  "source_sha256": "bb575bc3412aa4b77cdb2df75e06ba5324e2a8326f37bc88710e871788f6e3ef",
  "lv_version": "25.0.0",
  "lv_version_raw": {
    "Major": "25",
    "Minor": "0",
    "Bugfix": "0",
    "Stage": "release",
    "Build": "0"
  },
```

`--types-out` 写出的类型表 JSON 前 10 行：

```json
{
  "toplevel_index": 1,
  "toplevel_table": {
    "1": "0x03",
    "2": "0x04",
    "3": "0x00",
    "4": "0x00",
    "5": "0x01",
    "6": "0x01",
    "7": "0x02",
```

要点：`toplevel_table` 里 Index 1/2 指向两个 Function 副本（0x03 为连接器、0x04 为 `FuncFlags="0x0"` 的副本），Index 3..11 是各控件/指示器各自的引用槽；`roots` 只取 0x00/0x01/0x02 —— **这正是 subvi_gen 在写回时需要的三个端子类型**。

### 3.2 `gen\out\Point to Distance on Board.vi`（LV **23.0.0**，8 类型，4 roots）

```json
{
  "toplevel_index": 1,
  "toplevel_table": {
    "1": "0x04",
    "2": "0x05",
    "3": "0x02",
    "4": "0x02",
    "5": "0x03",
    "6": "0x03",
    "7": "0x01",
```

4 个端子类型为 `NumInt16`（0x00 结束像素、0x01 开始像素、0x02 方块大小、0x03 缩放后的值），连接器 `0x04`（pattern `0x28`）。该 VI 证明：**LV 2023 保存的旧 VI 与 LV 2025 产物在类型表结构上同构**，解析器无需版本分支（差异只在 `lv_version` 字段）。

### 3.3 `gen\templates\file_read_template.vi`（33 类型，**0 roots**）

```json
{
  "toplevel_index": 1,
  "toplevel_table": {
    "1": "0x01",
    "2": "0x02",
    "3": "0x03",
    "4": "0x03",
    "5": "0x05",
    "6": "0x06",
    "7": "0x06",
```

这是本任务最重要的**边界发现**：该模板连接器 12 槽**未接任何端子**（task-9 已记录 `conpane_no_assignments`），因此 `roots=[]`、`import_order=[]`、`plan_remap` 输出空计划。类型表本身仍完整（33 个定义，含 Array/Cluster/PolyVI，JSON 共 1188 行），容器条目样例：

```json
{"flat_type_id":"0x05","type":"Array","label":"数据","label_raw":" ˝æ›","children":[{"index":0,"flat_type_id":"0x04","flags":null,"type":"NumFloat64"}],"dimension":{"Flags":"0x00FF","FixedSize":"0xFFFFFF"},"raw_def":{"text":"<TypeDesc Type=\"Array\" Format=\"inline\" Label=\" ˝æ›\">...","comment":"<!-- FlatTypeID 5: ... -->"}}
```

→ 结论：**类型表提取与「端子是否接上」解耦**；对 0 端子 VI 做重映射必须由调用方显式传 `roots`（写进 §7 交接）。

---

## 4. 与 `gen\scripts\subvi_gen.py` 的接口对齐

`subvi_gen.py` **一行未改**。适配全在 `tools\vi_type_remap.py`：

| `subvi_gen` 消费的函数 | 它需要的结构 | `--types` 提供 | 适配方式 |
|---|---|---|---|
| `collect_import_order(defs, root)` | `defs`: 按 FlatTypeID 索引的 `list[str]`（原始定义文本） | `types[].raw_def.text` + `flat_type_id_int` | `defs_from_types()` 构造长度 `max_ftid+1` 的 list，缺号填 `None`（实测本批均无缺号，G8 断言） |
| `nested_typeids(raw)` | 从定义文本中取直接子 TypeID | `children[].flat_type_id` | 二者语义一致（Function/Array/Cluster 实测均为 FlatTypeID）；G8 用 `defs_from_types` + `nested_typeids` 反查全部子引用 |
| `collect_import_order` 的根 | 单个 FlatTypeID | `roots_int`（默认即端子类型集合） | 逐个 root 调用并合并，或对整体 roots 集合求闭包 |
| `vctp_def_spans(main_text)` | `[(start,end)]` 文本偏移 | `raw_def.comment` + `raw_def.text` | 生产路径不依赖偏移（改为结构化 types）；selftest 里仍用它独立复算做交叉验证 |
| `parse_toplevel(main_text)` | `{Index: FlatTypeID}` | `toplevel_table` | 同语义，仅编码为 `"0x.."` |
| `type_name(raw)` | `Type="..."` | `types[].type` | 同值 |
| `CONP_RE` | 严格 XML 文本形态 | `connector_flat_type_id` / `connector_pattern` | 已解析好，不再依赖正则 |

`--types` **新增**了 subvi_gen 没有的字段（写回阶段需要）：`attrs`（全属性原样）、`dimension`（数组维度）、`label/label_raw`（写回时保留控件名）、`raw_def.comment/line_count`（格式对齐）、`roots`、`toplevel_table`。

交叉验证实测（G8 断言「`import_order` == `subvi_gen.collect_import_order`（独立复算）」在 6 个样例上全过，含 33 类型的 `file_read_template.vi`）。

---

## 5. `plan_remap` 算法

签名（纯函数，无 I/O、无全局状态）：

```python
plan_remap(callee_types, caller_types, roots=None, match_labels=False) -> dict
```

输出字段：

| 字段 | 说明 |
|---|---|
| `roots` / `signature_mode` | 本次使用的根类型（hex）与签名模式（`structural` / `strict_labels`） |
| `import_order` | callee 侧的闭包顺序（hex，子先父后） |
| `assignments[]` | `{order, callee_ftid, caller_ftid, action(reuse\|append), action_source(caller_existing\|appended_this_plan\|new), callee_type, callee_label, children_map}`，按后序排列 |
| `cross_refs[]` | `{caller_ftid, referenced_by[], referenced_by_count}`：被复用的 caller 类型当前已被哪些 caller 父类型引用（写回时需同步改这些父引用） |
| `violations[]` | `{code, ...}`；实测 code：`cycle`、`missing_child`、`ambiguous_reuse` |
| `stats` | `reuse` / `append` / `new_types_append` 计数 |
| `next_ftid` | 本计划结束后的下一个可用 FlatTypeID（= caller 现有最大值 + 新增数 + 1） |

算法步骤：

1. **取根**：`roots = callee.roots`（默认）或调用方显式给定；根里剔除 `Void`。
2. **后序闭包**：对每个根做 DFS 后序（与 `collect_import_order` 同语义），得到 `import_order`；遇环记 `cycle` 并剪枝。
3. **等价签名**（默认 `structural`）：`sig(t) = (Type, extras(全部 attrs 去掉 Type/Format/Label), dimension, tuple(sig(children)))`。Label 默认**不参与**——Label 是 UI 元数据，不影响类型同一性；`match_labels=True` 时可切到严格模式（用于需要连控件名一起复用的场景）。
4. **查找**：在 **caller 全量类型表**（不只 roots）里按签名查找等价节点。
   - 命中 1 个 → `action=reuse`，`children_map` 记录 callee 子 → caller 子的映射（子节点已按后序先行确定）。
   - 命中多个 → 取最小 FlatTypeID，并记 `ambiguous_reuse` violation（不阻断）。
   - 未命中 → `action=append`，`caller_ftid = max(已分配)+1` 递增。
5. **计划内去重**：同一签名在 callee 中出现多次时，只 append 一次，其余 `reuse` 且 `action_source=appended_this_plan`（实测 ptd 的 4 个 `NumInt16` 端子 → 只新增 1 个类型）。
6. **稳定排序**：`assignments` 按后序（`order` 递增）；`cross_refs` 按 `caller_ftid` 升序；`violations` 按 `(code, callee_ftid)` 排序 → 同一输入两次运行输出**逐字节相同**（自检用例 F 断言）。
7. **根节点不参与等价**：Function 连接器节点本身永远不 append/reuse —— caller 有自己的连接器 Function 类型，复用它会把 caller 连接器改坏。因此 subadd(3×DBL) × prim_add 才能"全 reuse、0 append"。

复杂度：`O((|callee| + |caller|) × 平均子数)`，签名按 FlatTypeID 记忆化；实测规模见 §6，最大 33×7 类型耗时 0.1–0.2 ms。

---

## 6. 实测：4 组映射结果 + 自检 24 用例

### 6.1 真实复用（reuse 3、append 0）

```text
D:\labviewAI> python -X utf8 tools\vi_type_remap.py --callee "gen\templates\sub_add_template.vi" --caller "gen\out\batch_prim_add.vi"
签名模式: structural  roots=0x00,0x01,0x02  新类型起点=0x07
callee 类型 6 / caller 类型 7 → 复用 3、追加 0（实际新增 0 个类型）
  #   callee  caller  action  source                type
  0   0x00    0x03    reuse   caller_existing       NumFloat64
  1   0x01    0x03    reuse   caller_existing       NumFloat64
  2   0x02    0x03    reuse   caller_existing       NumFloat64
violations 1 条：
  - ambiguous_reuse: caller 里多个结构等价类型，取最小 FlatTypeID
```

### 6.2 合成 I32 callee × 仅 DBL caller（append 1）

| callee ftid | 类型 | caller ftid | action | 说明 |
|---|---|---|---|---|
| 0x00 | NumInt32 | 0x02 | append | caller 已有类型只到 0x01（`NumFloat64`），`next_ftid`=0x03 |

`reuse=0, append=1, new_types_append=1`，无 violation。

### 6.3 真实 append（ptd 4×NumInt16 × prim_add）

| # | callee | caller | action | source | type |
|---|---|---|---|---|---|
| 0 | 0x00 | 0x07 | append | new | NumInt16（结束像素） |
| 1 | 0x01 | 0x07 | reuse | appended_this_plan | NumInt16 |
| 2 | 0x02 | 0x07 | reuse | appended_this_plan | NumInt16 |
| 3 | 0x03 | 0x07 | reuse | appended_this_plan | NumInt16 |

`next_ftid=0x08`，`new_types_append=1`。

### 6.4 规模与耗时

| callee | caller | roots | order | reuse | append | new | next | 耗时 |
|---|---|---|---|---|---|---|---|---|
| sub_add_template（6 类型） | batch_prim_add（7） | 3 | 3 | 3 | 0 | 0 | 0x07 | 0.2 ms |
| Point to Distance（8） | batch_prim_add | 4 | 4 | 3 | 1 | 1 | 0x08 | 0.1 ms |
| Add or Remove File Extension（16） | batch_prim_add | 4（0x01–0x04，String） | 4 | 3 | 1 | 1 | 0x08 | 0.14 ms |
| file_read_template（33） | batch_prim_add | 0 | 0 | 0 | 0 | 0 | 0x07 | 0.1 ms |

`file_read_template` 一行为空计划，原因见 §3.3（0 端子）。addrem 一行的 append 是 `String`（caller 无 String 类型），其余 3 个 String 端子复用同一新 id。

### 6.5 `tools\vi_type_remap.py --selftest` = 24/24

| 用例 | 内容 | 结果 |
|---|---|---|
| A | subadd × `gen\out\batch_prim_add.vi`：真实 VI 间"全 reuse、0 append" | PASS |
| B | 合成 `NumInt32` callee × 仅 `NumFloat64` caller：append 1 个 I32（task 验收点） | PASS |
| C | ptd × prim_add：append 1、其余 3 条 `appended_this_plan` | PASS |
| D | `import_order` 与 `subvi_gen.collect_import_order` 逐项一致（subadd、file_read_template） | PASS |
| E | `defs_from_types`：长度 = max+1、无 `None`、`nested_typeids` 可解析全部定义 | PASS |
| F | 同一输入两次 plan JSON 逐字节相同（确定性） | PASS |
| G | 合成环 ft0→ft1→ft0：报 `cycle`、不挂死 | PASS |
| H | 严格模式（Label 不同）→ append 1、`signature_mode=strict_labels` | PASS |

---

## 7. M3-a 写回阶段交接

### 7.1 数据侧已就绪（本次交付）

对任意一对 callee/caller VI，已可一次性拿到写回所需的全部数据：

- callee 侧：`types[].raw_def.text`（可直接深拷贝的定义原文）、`import_order`（子先父后的插入顺序）、连接器端子类型。
- caller 侧：现有类型表 + `next_ftid`（新类型编号起点）、`children_map`（callee 子 → caller 子的重编号映射）、`cross_refs`（哪些 caller 父类型引用了被复用的类型，需要同步改）。
- 计划质量信号：`violations`（`cycle` / `missing_child` / `ambiguous_reuse`）、`stats`。

### 7.2 仍须 LabVIEW 介入（M3-a 后半程）

| 步骤 | 为什么不能纯静态做 |
|---|---|
| 真正修改并保存 `.vi` | pylabview 对 `VITS` 等块只能 raw 透传（task-9/项目历史已记录 `Parsed failed ... switched to raw`），写回后无法保证 RSRC 一致性；由 LabVIEW `Open→Save` 重排最可靠 |
| VCTP/`DTHP` heap 与 `TopLevel` 索引的全局重编号 | LabVIEW 保存时会重排类型表并重写 heap；纯文本插入类型定义但不同步 heap，可能得到"能解析但加载报错"的 VI |
| CONP 连接器重建 | 复用端子类型后连接器槽位与 DCO 引用需由 LV 侧重新绑定 |
| 回提取等价性验证 | 写回后需再跑 `readRSRC -x` 对比 IR（task-9 已有该能力） |

建议的后半程流水：`plan_remap` → 生成「VCTP 追加 + TypeID 重写」的中间表示（本报告 §2 schema 即为此设计）→ LabVIEW 侧脚本（VBS/COM，需 LabVIEW 运行）落地 → `vi_ir` 回提取比对。

### 7.3 已知接口前提（写回前必须满足）

1. `roots` 必须非空：对 0 端子 VI（如 `file_read_template.vi`），需显式传入要接入的端子类型，或先修模板接上连接器。
2. `ambiguous_reuse` 需要人工确认：caller 里等价类型多时默认取最小 FlatTypeID，但"取哪个"可能影响 caller 已有端子的类型名（如 caller 有 4 个 `NumFloat64` 时引用哪个都结构等价，但 Label 不同）。
3. `match_labels` 需按场景选：默认 `structural`（Label 不参与）；若要求写回后 callee 端子名保持原样，用 `strict_labels`，代价是可能多 append。

---

## 8. 偏差与未验证项

### 8.1 与 task 描述的偏差（实测）

| task 描述 | 实测 | 处理 |
|---|---|---|
| `sub_add_template.vi` 是"3 端子 **I32**" | 该模板端子是 **NumFloat64**（结果/输入B/输入A） | 报告如实记录；"append 1 个 I32" 用例改用**合成 types dict**（自检 B） |
| 仓库应有 I32 端子 VI | 全仓无任何 I32 端子的 VI（`file_read_template.vi` 有 `NumInt32` 但非端子类型） | 真实 append 用例改用 ptd 的 `NumInt16`（自检 C） |
| `type` 字段枚举含 "Numeric/Array/Cluster" 归类 | 输出为 LabVIEW 原始类型名（`NumFloat64`/`NumInt16`/`String`/`Path`/`Boolean`/`Array`/`Cluster`/`Function`/`Void`/`PolyVI`） | 保留原始名（写回需要精确类型名）；未做归一化映射，若消费方需要分类可另加派生字段 |

### 8.2 未验证项

| # | 未验证 | 原因/风险 |
|---|---|---|
| 1 | 写回链路（VCTP 插入、TypeID 重写、LV 保存） | 需 LabVIEW 与 RSRC 写入，本任务禁止 COM；且 VITS 块只能 raw 透传 |
| 2 | 大规模 VI（>33 类型 / 深递归） | 本批最大 33 类型，递归深度未压测；环检测已验证不爆栈 |
| 3 | 类型数 > 255 时的编号格式 | `"0x%02X"` 在 ≥256 时会变宽；LabVIEW 实际限制未查证（本批最大 33） |
| 4 | `PolyVI` 多态类型的具体语义 | 类型表能标出 `PolyVI`，但多态调用的重映射未实现（只映射类型，不改调用点） |
| 5 | Label 解码失败的样例 | 本批 `label_decode_ok` 100% true；GBK 不可解码时回退逻辑未在真实样例上验证 |
| 6 | 严格模式在真实 caller 上的端到端效果 | 自检只在合成类型上验证 H 用例 |
| 7 | 多根之间共享子类型的去重边界 | 已验证同签名去重，但不同 Label 的同构子树在 `structural` 模式下会合并（符合设计，未在真实写回中检验后果） |

---

## 9. 复现命令

```powershell
# 0) 固定解释器与 pycache 位置（沙箱要求）
$py = "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"
$env:PYTHONPYCACHEPREFIX = "$env:TEMP\pycache_lv"

# 1) 全部自检（75 条断言，含 G8 类型表交叉验证）
& $py -X utf8 tools\vi_ir_selftest.py

# 2) 单个 VI 的类型表（人读摘要）
& $py -X utf8 tools\vi_ir.py "gen\templates\sub_add_template.vi" --types

# 3) 类型表 JSON（注入 IR 输出）
& $py -X utf8 tools\vi_ir.py "gen\templates\sub_add_template.vi" --types --json -o "$env:TEMP\subadd_ir.json"

# 4) 只导出类型表
& $py -X utf8 tools\vi_ir.py "gen\out\Point to Distance on Board.vi" --types-out "$env:TEMP\ptd_types.json"

# 5) 重映射计划（人读表格）
& $py -X utf8 tools\vi_type_remap.py --callee "gen\templates\sub_add_template.vi" --caller "gen\out\batch_prim_add.vi"
& $py -X utf8 tools\vi_type_remap.py --selftest
```

所有命令均不启 COM、不写 `gen\`、不改 `.vi`；仅第 3/4 条在 `%TEMP%` 下写 JSON。

---

## 10. 结论

1. **类型图数据侧闭合**：`vi_ir --types` 可从任意 `.vi` 提取完整 VCTP 表（类型名/Label/容器子类型/数组维度/连接器 pattern/原始定义文本），6 个真实样例 `count` 与 VCTP 定义数逐一相等，且 `import_order` 与 `subvi_gen.collect_import_order` 独立复算完全一致（G8 断言）。
2. **重映射计划可用且确定性**：`plan_remap` 能区分 reuse/append、给出新 FlatTypeID、`children_map` 与 `cross_refs`，同输入两次输出逐字节相同；真实样例上「subadd → prim_add 全 reuse 0 append」「ptd → prim_add append 1 个 NumInt16」「addrem → prim_add append 1 个 String」均符合预期；环/递归/歧义均以 violation 形式报告而不静默。
3. **写回仍必须 LabVIEW**：本次只交付"数据 + 计划"；真正修改 `.vi`、重排 heap 与 CONP 需 LabVIEW（VITS raw 透传与 RSRC 一致性限制）。M3-a 后半程的输入已在 §7 明确到字段级。
