# M3-a 静态半程：`tools/vi_ir.py` 接口 IR 提取结果报告

> 任务：task-9（M3-a 静态半程）· 日期：2026-10-22 · 仓库：`D:\labviewAI`
> 环境：Windows + LabVIEW **2025（25.0.0）已安装但未启动**；Python 3.12.10（64 位）；
> 全程 **未调用 COM / 未运行任何 VBS / 未运行任何生成器**，只读 `.vi` 并把 RSRC 解包到 `%TEMP%`。

## 目录

- [0. 一句话结论](#0-一句话结论)
- [1. 目标与非目标](#1-目标与非目标)
- [2. 方法：从 `.vi` 到 JSON 的四段解析链](#2-方法从-vi-到-json-的四段解析链)
- [3. 实测证据](#3-实测证据)
  - [3.1 命令与退出码](#31-命令与退出码)
  - [3.2 六个样例的 IR 摘要](#32-六个样例的-ir-摘要)
  - [3.3 依赖表：`batch_subvi_call3.vi`](#33-依赖表batch_subvi_call3vi)
  - [3.4 三个 VI 的 JSON 前 10 行](#34-三个-vi-的-json-前-10-行)
  - [3.5 IR 字段契约](#35-ir-字段契约)
- [4. 关键发现](#4-关键发现)
  - [4.1 两层接口模型：连接器端子（L-A）与前面板控件（L-B）](#41-两层接口模型连接器端子l-a与前面板控件l-b)
  - [4.2 项目生成物 29/31 是空连接器："端子"不能当调用契约](#42-项目生成物-2931-是空连接器端子不能当调用契约)
  - [4.3 `cons elements` 是槽位数，不是数组长度](#43-cons-elements-是槽位数不是数组长度)
  - [4.4 依赖表：LIvi / LIbd 双写，按 (name, path) 合并](#44-依赖表livi--libd-双写按-name-path-合并)
  - [4.5 版本兼容：LV 23 旧文件与 LV 25 同法可解](#45-版本兼容lv-23-旧文件与-lv-25-同法可解)
  - [4.6 `.llb` 在本机是目录 → 明确降级为 exit 3](#46-llb-在本机是目录--明确降级为-exit-3)
- [5. 自检：65/65 通过](#5-自检6565-通过)
  - [5.1 断言结构（G1–G7）](#51-断言结构g1g7)
  - [5.2 与 `subvi_gen.py` 的独立复算交叉验证（同一份真相）](#52-与-subvi_genpy-的独立复算交叉验证同一份真相)
  - [5.3 与 docs 的人工记录对照](#53-与-docs-的人工记录对照)
  - [5.4 实测输出（原样粘贴）](#54-实测输出原样粘贴)
- [6. 覆盖与限制](#6-覆盖与限制)
- [7. 降级码与退出码字典](#7-降级码与退出码字典)
- [8. 复现命令](#8-复现命令)
- [9. M3-a 后半程交接（callee → caller 类型递归导入）](#9-m3-a-后半程交接callee--caller-类型递归导入)
- [10. 未验证项清单](#10-未验证项清单)
- [11. 与 task-9 描述的偏差（如实记录）](#11-与-task-9-描述的偏差如实记录)
- [附录 A 全部端子表（6 个样例）](#附录-a-全部端子表6-个样例)
- [附录 B 全量扫描统计](#附录-b-全量扫描统计)

---

## 0. 一句话结论

`tools/vi_ir.py` 在不启动 LabVIEW 的前提下，把任意 `.vi` 解析成
**连接器端子表（位置/名称/类型/方向/uid）+ 前面板控件与指示器 + 子 VI 依赖表**；
6 个样例（2 个 vi.lib、1 个模板、3 个项目产物）全部解析成功，
`tools/vi_ir_selftest.py` **65/65 断言通过（4.4s）**，其中端子表与
`gen/scripts/subvi_gen.py` 的类型图算法 + `docs/` 三处人工记录逐项一致。

但同一批实测暴露了一个**必须写进 M3-b 设计前提的事实**：
`gen/out` 的 31 个 VI 里 **29 个连接器上没有接任何端子**（`conPane` 有 12 个槽位但 0 个
`ConnectionDCO`），它们的"接口"只能从**前面板控件名**（L-B 层）得到。
换句话说：静态 IR 能证明"这个 VI 有哪些控件、依赖谁"，不能证明"生成器真把控件接上了连接器"。

---

## 1. 目标与非目标

| 目标（本任务已做） | 非目标（留给 M3-b，需 LabVIEW） |
|---|---|
| 任意 `.vi` → 端子/依赖 JSON，**零 COM** | 校验端子顺序是否等于运行期 `paramIdx` |
| 类型/名称/方向可复算，并有交叉验证 | 校验连接器图案（4×2×2×4 等）在编辑器里是否可加载 |
| 无 LabVIEW 的机器上可跑、可 CI | 新建/修改连接器（文件级不可写，见 `MASTER_PLAN_zh.md:77`） |
| 失败形态显式降级，不静默给错值 | 运行 VI 取真实输出、对比基线 |

红线（遵守情况）：未跑 COM/VBS/生成器；未写 `gen/` 下任何文件；未 `git add/commit`；
未改 `tools/` 里他人文件（`compileall_check.py` / `env_report.py` / `gbk_console_test.py` 未动）。
本次产出只有 3 个文件：`tools/vi_ir.py`、`tools/vi_ir_selftest.py`、本报告。

---

## 2. 方法：从 `.vi` 到 JSON 的四段解析链

```
.vi ──[readRSRC.py -x]──> main.xml / main_FPHb.xml（%TEMP%，只读、退出即删）
        │
        ├─(1) LVSR            → VI 名、保存版本（25.0.0 / 23.0.0）
        ├─(2) CONP → TopLevel → VCTP Type="Function" 节点
        │        └─ 子 <TypeDesc TypeID=n Flags=0x..../> 顺序 = 连接器槽位
        ├─(3) FPHb: <conPane><cons elements=N> → ConpaneConnection[index] → ConnectionDCO[uid]
        │        └─ fPDCO[uid]: objFlags(bit0=指示器) / typeDesc(heap TypeID) / conNum(槽位)
        │        └─ DTHP 注释 "Heap TypeID n = Consolidated TypeID m" → heap→Index→FlatTypeID
        └─(4) LIvi(VIVI) + LIbd(IUVI/PUPV) → 依赖的 qual name / 相对路径 / 调用点 Offset
```

三个容易踩的细节（全部由实测确定）：

1. **名称编码**：LabVIEW 中文版按 GBK 存控件名，pylabview 用 `mac_roman` 解码转 UTF-8 XML，
   所以 `Label` 要 `encode("mac_roman").decode("gbk")` 还原（与 `gen/scripts/fixtext.py:22` 同规则）。
   例：`Label="\xa0‰»ÎB"` → `输入B`，`Label="Ω·π˚"` → `结果`。
2. **方向判定**：连接器子槽 `Flags` 的 `0x0100` 位 = 输出；用 `fPDCO.objFlags` 的 bit0（指示器）
   做第二信号交叉验证（本次 10 个端子全部一致）。
3. **槽位 vs 下标**：`cons elements=N` 是**槽位数**；`SL__arrayElement` 数组只序列化**已接的**槽，
   并带 `index=` 属性 → 必须按 `index`/`conNum` 读，不能按数组下标（见 4.3）。

---

## 3. 实测证据

### 3.1 命令与退出码

```powershell
$py = "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"
$env:PYTHONPYCACHEPREFIX = "$env:TEMP\pycache_lv"      # 不往仓库写 .pyc

& $py -X utf8 tools\vi_ir.py "gen\templates\sub_add_template.vi"          # 人读摘要, exit 0
& $py -X utf8 tools\vi_ir.py "<vi>" --json -o "$env:TEMP\ir.json"         # 完整 JSON
& $py -X utf8 tools\vi_ir.py "...\vi.lib\Utility\File.llb"                # exit 3 (UNSUPPORTED)
& $py -X utf8 tools\vi_ir_selftest.py                                     # 65/65
```

单文件解包+解析耗时实测 **688–759 ms**（6 个样例），自检总耗时 **4.4 s**。
退出码：`0` 成功 · `2` 输入/解析错误 · `3` 输入形态不可静态解析（`.llb` 目录等）。

### 3.2 六个样例的 IR 摘要

| 样例 | 来源 | 保存版本 | conId / pattern | 槽位 | **已接端子** | 控件/指示器 | 依赖 | 降级码 |
|---|---|---|---|---|---|---|---|---|
| `Add or Remove File Extension.vi` | vi.lib/Utility | 25.0.0 | 4815 / `0x78` | 12 | **4** | 2 / 2 | 0 | `vits_raw`, `cons_total_ne_items` |
| `Degrees to Radians (Scalar DBL).vi` | vi.lib/Utility/AngleManip | 25.0.0 | 4805 / `0x28` | 4 | **2** | 1 / 1 | 0 | `vits_raw`, `cons_total_ne_items` |
| `sub_add_template.vi` | `gen/templates` | 25.0.0 | 4802 / `0x10` | 3 | **3** | 2 / 1 | 0 | `vits_raw` |
| `batch_subvi_call3.vi` | `gen/out` | 25.0.0 | 4815 / `0x78` | 12 | **0** | 2 / 1 | **1** | `vits_raw`, `conpane_no_assignments` |
| `batch_subvi_call3_callee.vi` | `gen/out` | 25.0.0 | 4802 / `0x10` | 3 | **3** | 2 / 1 | 0 | `vits_raw` |
| `Point to Distance on Board.vi` | `gen/out` | **23.0.0** | 4805 / `0x28` | 4 | **4** | 2 / 2 | 0 | `vits_raw` |

`sub_add_template.vi` 的端子表（sha256 `bb575bc3412aa4b7…`）：

| index | child | 方向 | 类型 | 名称 | DCO uid | flags |
|---|---|---|---|---|---|---|
| 0 | 0 | output | NumFloat64 | 结果 | 164 | 0x0900 |
| 1 | 1 | input | NumFloat64 | 输入B | 124 | 0x0800 |
| 2 | 2 | input | NumFloat64 | 输入A | 72 | 0x0800 |

与文档记录**逐项一致**：`docs/HANDOFF_SUBVI_NEXT.md:24`（0=结果出、1=输入B、2=输入A）、
`docs/REPORT.md:1801`（`Pattern=0x10`、`conId=4802`）、
`docs/skills/labview-template-extract/references/templates.md:78`（`cons=[164,124,72]`）。

`Add or Remove File Extension.vi`（sha256 `24ba9e9ce4fa63f3…`）是最有价值的反例：
12 个槽位里只有 4 个接了端子，且位置是 **1 / 3 / 9 / 11**：

| index | 方向 | 类型 | 名称 |
|---|---|---|---|
| 1 | output | String | Without extension |
| 3 | output | String | With extension |
| 9 | input | String | File extension with period |
| 11 | input | String | File name with or without extension |

### 3.3 依赖表：`batch_subvi_call3.vi`

`gen/out/batch_subvi_call3.vi` 的 IR 中 `subvi_refs` 恰好 1 条（LIvi 与 LIbd 两处链接对象被合并）：

```json
{"name": "batch_subvi_call3_callee.vi", "kinds": ["IUVI", "VIVI"],
 "path": ["", "batch_subvi_call3_callee.vi"], "path_kind": "relative",
 "call_sites": ["0x00CD"], "type": "Function", "type_index": 2, "flat_type_id": 5,
 "kind": "subvi_call"}
```

含义：调用点在 BD 堆偏移 `0x00CD`；`path[0]==""` 是相对路径的"根"标记（空串是合法分量，不能丢）；
`type=Function` 说明链接到的是被调 VI 的连接器类型。`vi.lib` 的 PUPV（多态调用）样例
（`file_read_template.vi`）解析出 `<vilib>/Utility/.../file.llb/Read Delimited Spreadsheet.vi` 形态的
`path_kind=vilib`。

### 3.4 三个 VI 的 JSON 前 10 行

`sub_add_template.vi`：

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
```

`Add or Remove File Extension.vi`（vi.lib）：

```json
{
  "vi": "C:\\Program Files (x86)\\National Instruments\\LabVIEW 2025\\vi.lib\\Utility\\Add or Remove File Extension.vi",
  "vi_name": "Add or Remove File Extension.vi",
  "source_sha256": "24ba9e9ce4fa63f3fdf3f30951bc65e19378c3f4297dcc30dcd2e84c518e43cd",
  "lv_version": "25.0.0",
  "lv_version_raw": {
    "Major": "25",
    "Minor": "0",
    "Bugfix": "0",
    "Stage": "release",
```

`Point to Distance on Board.vi`（LV 23 保存的旧文件）：

```json
{
  "vi": "D:\\labviewAI\\gen\\out\\Point to Distance on Board.vi",
  "vi_name": "Point to Distance on Board.vi",
  "source_sha256": "22df39ce8e5699e9e1d3cb0193d24cde18337c891a01efc701d2ba55f938ced1",
  "lv_version": "23.0.0",
  "lv_version_raw": {
    "Major": "23",
    "Minor": "0",
    "Bugfix": "0",
    "Stage": "release",
```

---

### 3.5 IR 字段契约

顶层键（自检 G7 断言"字段齐备 + JSON 往返一致"）：

| 字段 | 含义 | 来源 / 可能为 null |
|---|---|---|
| `vi` / `vi_name` | 绝对路径 / VI 内记录的文件名 | 入参；`vi_name` 取自 `LVSR` |
| `source_sha256` | 输入文件指纹（只读证据） | 提取前计算 |
| `lv_version` / `lv_version_raw` | 保存版本（`25.0.0`，`{Major,Minor,Bugfix,Stage}`） | `<Version>` 段 |
| `rsrc.type` / `format_version` / `text_encoding` | `LVIN` / `3` / `mac_roman` | `<RSRC>` 属性 |
| `connector.conPane_uid` / `con_id` | FPHb 里 `conPane` 的 uid / `conId`（连接器图案 id） | FPHb；无 `conPane` 时为 null |
| `connector.conp_index` / `connector_flat_type_id` | `CONP` 的 TypeID（=TopLevel Index）/ 解析后的连接器 FlatTypeID | main.xml |
| `connector.pattern` | 连接器图案，如 `0x10`(3 槽) / `0x28`(4) / `0x78`(12) | 连接器 Function 定义 |
| `connector.cons_total` / `slot_count` / `terminal_count` | 声明槽位数 / 类型图子槽数 / 实际已接端子数 | 三者可不等（见 4.3） |
| `connector.terminals[]` | 已接端子，按槽位 `index` 升序 | 见下 |
| `controls[]` / `indicators[]` | 全部前面板对象（含未上连接器的） | `objFlags` bit0 分方向 |
| `subvi_refs[]` | LIvi/LIbd 合并后的依赖 | 见 3.3 |
| `degradations[]` | 降级/告警（`{code, detail}`） | §7 |
| `source_changed_after_extract` | 提取前后输入哈希是否变化（应恒 false） | 自检位 |
| `status` | `OK` | 仅成功路径返回 |

端子对象：

| 字段 | 含义 |
|---|---|
| `index` | 槽位号（来自 `ConpaneConnection @index`，缺失时取 `conNum`，再退化为枚举位置） |
| `child` | 连接器 `Function` 子 `<TypeDesc>` 的序号（= 调用方 `paramIdx` 的静态对应物） |
| `name` / `name_raw` | GBK 还原后的控件名 / XML 原始 `Label`（核对编码用） |
| `type` | `FlatTypeID` 定义的 `Type=`（`NumFloat64` / `String` / `NumInt16` / …） |
| `direction` | `output`（`Flags & 0x0100`）或 `input` |
| `flags` | 子槽 `Flags` 原文（`0x0900` / `0x0800` / …） |
| `type_id` / `flat_type_id` | `fPDCO.typeDesc` 的 heap TypeID / 解析后的 FlatTypeID |
| `dco_uid` / `conNum` | `ConnectionDCO` uid / 对象 `conNum`（0 被序列化省略） |
| `direction_crosscheck` | 与 `fPDCO.objFlags` bit0 的第二信号是否一致（null=缺一侧） |

依赖对象：`name`、`path`（路径分量列表，`path[0]==""` 表示相对根）、`path_kind`
（`relative`/`vilib`/`absolute`）、`kinds`（`VIVI`/`IUVI`/`PUPV` 全集）、`kind`
（`subvi_call`/`poly_subvi_call`/`vi_ref`）、`call_sites`（`LinkOffsetList` 的 `Offset`，十六进制原文）、
`type_index`/`flat_type_id`/`type`（链接到的类型）。

---

## 4. 关键发现

### 4.1 两层接口模型：连接器端子（L-A）与前面板控件（L-B）

同一份 VI 里存在两套"接口"，vi_ir 同时输出：

| | L-A 连接器端子 | L-B 前面板控件/指示器 |
|---|---|---|
| 数据来源 | `FPHb.conPane.cons` → `ConnectionDCO` → `fPDCO.conNum` | `FPHb` 全部 `class="fPDCO"` 对象 |
| 何时可信 | 只有 **控件被拖上连接器** 后才有 | **永远可得**（生成器必然创建控件） |
| 包含未接控件 | ❌ | ✅（`on_connector: false`, `terminal_index: null`） |
| 本仓库现状 | 生成物几乎为空（见 4.2） | 是 batch_run / vibe 的**实际调用契约**（按控件名 `SetControlValue`） |

`conpane_no_assignments` 降级码就是这两层的分界线：**0 端子 ≠ 没有连接器**，
只说明"连接器图案存在、但没有任何控件被连上去"。反过来 `no_conpane` 才是"FPHb 里没有 conPane 段"。

### 4.2 项目生成物 29/31 是空连接器："端子"不能当调用契约

对 `gen/out` 31 个 VI + `gen/templates` 15 个 VI 的全量扫描（`vi_ir.analyze`）：

| 目录 | VI 数 | 有端子的 VI | 空连接器（`term=0` 且 `slots=12`） |
|---|---|---|---|
| `gen/out` | 31 | 2（`Point to Distance on Board.vi` 4 端子、`batch_subvi_call3_callee.vi` 3 端子） | **29** |
| `gen/templates` | 15 | 3（`sub_add_template.vi` 3、`Test-SubVI-Add.vi` 2、`Test-SubVI-Multiply.vi` 2） | 12 |

即：生成器沿用了骨架的 `conPane`（12 槽、conId 4815、pattern `0x78`），但**没有把控件接到端子上**；
真正带连接器的是"模板法"造出来的少数 VI（`sub_add_template.vi` 及其拷贝）。
这一点与 `MASTER_PLAN_zh.md:77` 的判断一致（连接器不能文件级新建，只能复用模板），
也解释了为什么 `subvi_gen.py` 的类型导入必须从**被调 VI 的 CONP** 出发，而不能从调用者的端子表出发。

**结论**：M3-b 若要用"端子"做接口契约，必须先让生成链路把控件接上连接器（或改为显式声明）——
否则静态 IR 会诚实地返回 0 端子，而调用方仍在按控件名接线，两者语义不对齐。

### 4.3 `cons elements` 是槽位数，不是数组长度

`Add or Remove File Extension.vi`：`<cons elements="12" />`，但 `SL__arrayElement` 只序列化了 4 项，
且带 `index=1/3/9/11`。`Degrees to Radians`：`elements=4`、2 项（`index=1/3`）。
按数组下标读会把 4 个端子错配到 0..3；按 `index` 读才与连接器 `Function` 子槽位对上。
vi_ir 先按 `index`（缺失时按 `conNum`）定位，再用 `FlatTypeID` 校验，不一致时记 `slot_realigned`。

### 4.4 依赖表：LIvi / LIbd 双写，按 (name, path) 合并

同一个被调 VI 在 `LIvi`（VI 引用，`VIVI`）与 `LIbd`（IUse 调用，`IUVI`）里各有一个链接对象，
两者的 qual name / 相对路径相同，但 `TypeDesc` 与 `LinkOffsetList` 不同（前者是类型引用，后者带调用点）。
vi_ir 按 `(name, path)` 合并为一条、`kinds` 记录全部来源、`call_sites` 取并集：
`batch_subvi_call3.vi` 的 1 条依赖即由此而来；若按块计数会得到 2 条重复。

### 4.5 版本兼容：LV 23 旧文件与 LV 25 同法可解

`Point to Distance on Board.vi` 是 **LV 23.0.0** 保存的旧文件（`<Version Major="23">`），
在 LV 25 的 vendored `pylabview` 下同样解析出 4 个端子（`conPane uid=219`、`conId=4805`），
说明这套解析链对"跨版本存量 VI"可用。已知副作用：所有样例的 `VITS` 段都触发
`Block b'VITS' section 0 parse exception ... left in raw form`，vi_ir 记为 `vits_raw` 降级——
该段与端子/依赖无关（VITS 是 VI 历史/注释类段），不影响 IR 的正确性，但**不能据此声称 XML 全保真**。

### 4.6 `.llb` 在本机是目录 → 明确降级为 exit 3

`C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Utility\File.llb` 实测是**目录**，
`readRSRC.py` 不接受（`IsADirectory`）。vi_ir 直接抛 `Unsupported` 并给提示：

```text
UNSUPPORTED: 无法解析 .llb 容器（本机 LabVIEW 2025 的 .llb 是目录；请传入目录内的单个 .vi 文件）；
该目录内的 VI 例如: Application Directory.vi, cfis_Get File Extension Without Changing Case.vi, ...
```

CLI 退出码 **3**（区别于输入错误 2），CI 可据此跳过而不是误报失败。

---

## 5. 自检：65/65 通过

```powershell
PS> & $py -X utf8 tools\vi_ir_selftest.py
VI_IR_SELFTEST=PASS 65/65  (skipped 0, 4.4s)
```

### 5.1 断言结构（G1–G7）

| 组 | 内容 | 断言数 |
|---|---|---|
| G1 | vi.lib 复杂连接器：12 槽 4 端子、index=[1,3,9,11]、名称/方向/类型/`conId=4815`/pattern=`0x78` + subvi_gen 交叉验证 | 13 |
| G2 | vi.lib 简单连接器：4 槽 2 端子（含 `conId=4805`）+ 交叉验证 | 9 |
| G3 | 3 端子模板：name/dir/uid、`pattern=0x10`、`conId=4802`、`cons=[164,124,72]`、控件 uid 72/124、指示器 164、**subvi_gen 独立复算**、**docs 三处人工记录** | 17 |
| G4 | 0 端子产物：slots=12、`conpane_no_assignments`、依赖 1 条（name/kinds/path_kind/call_sites/path）、L-B 控件名 | 12 |
| G5 | 模板拷贝一致性（callee=模板）、LV23 旧文件 4 端子、方向交叉一致 + 交叉验证 | 7 |
| G6 | `.llb` → `Unsupported` + CLI exit 3 | 2 |
| G7 | JSON 字段齐备/往返一致、只读性（hash 不变、`source_sha256` 重算一致） | 5 |

### 5.2 与 `subvi_gen.py` 的独立复算交叉验证（同一份真相）

自检不复用 vi_ir 的解析结果，而是调用 `gen/scripts/subvi_gen.py` 的纯函数
（`CONP_RE`、`vctp_def_spans`、`parse_toplevel`、`nested_typeids`，其 import 无 COM 副作用）
从同一份 `main.xml` 独立复算连接器子槽位，逐项与 vi_ir 输出比对：
4 个样例（addrem/degrad/subadd/ptd）的 **槽位数、FlatTypeID 顺序、名称、类型全部一致**。
`Add or Remove File Extension.vi` 的 12 槽里有 8 个 `Void` 占位，两套算法给出的非 Void 槽位同为 `[1,3,9,11]`。

### 5.3 与 docs 的人工记录对照

`HANDOFF_SUBVI_NEXT.md`（0=结果出、1=输入B、2=输入A）、`REPORT.md`（`Pattern=0x10`、`conId=4802`、
0=结果(输出)）、`templates.md`（`cons=[164,124,72]`）三处文本均被断言覆盖——
这样即使将来解析器"改对了但改错了"，也能被文档里的历史观测值抓到。

---

### 5.4 实测输出（原样粘贴）

```text
vi_ir_selftest: repo=D:\labviewAI
  vi_ir   = D:\labviewAI\tools\vi_ir.py
  subvi_gen = D:\labviewAI\gen\scripts\subvi_gen.py
  LabVIEW = C:\Program Files (x86)\National Instruments\LabVIEW 2025
  [ok] addrem   Add or Remove File Extension.vi          端子=4 槽位=12 依赖=0
  [ok] degrad   Degrees to Radians (Scalar DBL).vi       端子=2 槽位=4 依赖=0
  [ok] subadd   sub_add_template.vi                      端子=3 槽位=3 依赖=0
  [ok] call3    batch_subvi_call3.vi                     端子=0 槽位=12 依赖=1
  [ok] callee   batch_subvi_call3_callee.vi              端子=3 槽位=3 依赖=0
  [ok] ptd      Point to Distance on Board.vi            端子=4 槽位=4 依赖=0

G1  vi.lib 复杂连接器（12 槽 4 端子，index 非 0..3）
G2  vi.lib 简单连接器（4 槽 2 端子）
G3  项目模板 3 端子 + subvi_gen 交叉验证 + docs 对照
G4  生成物：0 端子（未接连接器）+ 调用依赖表
G5  产物一致性（模板拷贝 / LV23 旧文件）
G6  .llb 目录降级
G7  JSON schema + 只读性

------------------------------------------------------------------------
VI_IR_SELFTEST=PASS 65/65  (skipped 0, 4.4s)
```

`-v` 模式会逐条打印断言明细（`g1 13 / g2 9 / g3 17 / g4 12 / g5 7 / g6 2 / g7 5`）。

---

## 6. 覆盖与限制

**已验证（本次实测）**

- 6 个样例（vi.lib 2 + 模板 1 + 项目产物 3）的端子表、控件/指示器表、依赖表；
- 3 种连接器图案（`0x10` 3 槽 / `0x28` 4 槽 / `0x78` 12 槽）；
- 空连接器（0 端子但 12 槽）与"未上连接器的控件"的区分；
- 名称为 GBK 中文、String、NumFloat64、NumInt16 四类；
- LV 23 旧文件与 LV 25 新文件；
- 只读性（提取前后输入 sha256 不变）。

**不能验证（需要 LabVIEW / M3-b）**

- 端子顺序是否等于运行期 `paramIdx`：只能依赖"连接器子槽顺序 + index/conNum"这一静态证据；
- 连接器图案在编辑器中是否可加载/可连（`0x78` 是否 = 4×2×2×4 需编辑器确认）；
- 生成物连接器为空是"生成器缺陷"还是"故意只走 L-B"——这要 M3-b 的生成/加载闭环来判定；
- `VITS` 等未解析段的语义（pylabview 回退 raw，本工具不解释）；
- 运行行为与数值（27/27 基线属于既有链路，本任务未复跑）。

---

## 7. 降级码与退出码字典

| 降级码 | 含义 | 处理建议 |
|---|---|---|
| `vits_raw` | `VITS` 段违反 LV8+ 版本约束，pylabview 回退 raw | 与端子/依赖无关，可忽略 |
| `cons_total_ne_items` | `cons elements=N` 与序列化项数不符（正常：只序列化已接端子） | 按 `index`/`conNum` 读 |
| `conpane_no_assignments` | 有 `conPane` 与槽位数，但 0 个 `ConnectionDCO` | **0 端子 ≠ 无连接器**；看 L-B 控件表 |
| `no_conpane` | FPHb 无 `conPane` 段 | 该 VI 没有连接器 |
| `complex_conp_no_conpane` | 有 `CPC2`（复杂连接器）但未解析 | 降级：端子表为空，不要当 0 端子 |
| `connector_unresolved` | CONP 指向的类型不是 `Function` 或不在 TopLevel | 报告，不猜 |
| `type_unresolved` / `fp_object_type_unresolved` | heap TypeID 无法映射到 FlatTypeID | 报告，不猜 |
| `label_decode_failed` | `Label` 非 GBK 可解码 | 保留 `name_raw` |
| `slot_realigned` | index/conNum 与子槽位不一致，按 FlatTypeID 对齐 | 关注，可能序列化形态变化 |
| `direction_disagree` | `Flags 0x0100` 与 `objFlags` bit0 判定不一致 | 取 `Flags`，但要查 |
| `dco_missing` | `ConnectionDCO` 指向的 fPDCO 不存在 | XML 损坏 |
| `ref_type_unresolved` | 依赖的 `TypeDesc TypeID` 不在 TopLevel | 报告 |
| `pylabview_warning` | 其它 pylabview 告警（已过滤 vendored 的 `SyntaxWarning`） | 视内容处理 |

退出码：`0` OK · `2` 输入/解析错误（`ViIrError`）· `3` UNSUPPORTED（`.llb` 目录/非 VI 后缀）。

---

## 8. 复现命令

```powershell
# 1) 自检（无需 LabVIEW；65 断言，约 5 秒）
& $py -X utf8 tools\vi_ir_selftest.py

# 2) 单个 VI 摘要 / JSON
& $py -X utf8 tools\vi_ir.py "gen\templates\sub_add_template.vi"
& $py -X utf8 tools\vi_ir.py "gen\out\batch_subvi_call3.vi" --json -o "$env:TEMP\call3.json"

# 3) vi.lib 样例（用环境变量指向别的 LabVIEW 版本）
$env:LABVIEW_DIR = "C:\Program Files (x86)\National Instruments\LabVIEW 2025"
& $py -X utf8 tools\vi_ir.py "$env:LABVIEW_DIR\vi.lib\Utility\Add or Remove File Extension.vi"

# 4) 全量扫描（示例：gen/out 里哪些 VI 有端子）
& $py -X utf8 -c "import sys,glob;sys.path.insert(0,r'tools');import vi_ir;print([(p.split(chr(92))[-1], vi_ir.analyze(p)['connector']['terminal_count']) for p in sorted(glob.glob(r'gen\out\*.vi'))])"
```

---

## 9. M3-a 后半程交接（callee → caller 类型递归导入）

`subvi_gen.py` 现有的做法是"从 callee 的 CONP 出发 → `TopLevel` → 连接器 `Function` 定义 →
后序收集嵌套类型 → 深拷贝到 caller 的 VCTP 尾部并重编号"。要把这条路从"仅 3 端子模板"
泛化到任意 callee，前半程（本任务）已经提供了下面这些静态数据：

| 数据项 | 用途 | vi_ir 现状 | 后半程还需做什么 |
|---|---|---|---|
| callee 连接器入口 `conp_index` / `connector_flat_type_id` / `pattern` | 定位要导入的类型图根 | ✅ 直接给 | — |
| 连接器子槽顺序 `terminals[].child/flat_type_id/flags` | = 调用方 `paramIdx` 的静态对应物 | ✅ 按槽位升序 | 与 caller 侧 `iUseDCO.paramIdx` 对齐（需 LabVIEW） |
| 子槽名称/类型/方向 | 生成 `SetControlValue`/接线计划 | ✅ 已解析 | — |
| **嵌套类型图闭包** `FlatTypeID → {Type, Label, Flags, children[]}` 的**原始定义块** | `collect_import_order(defs, root)` 的输入，决定深拷贝顺序与重编号 | ❌ **只有解析后的类型名，没有原始 defs** | vi_ir 增加 `--types` 导出（`raw` 可选） |
| callee 链接身份：qual name + 路径分量 + `vilib` 标记 | 写 caller 的 `LIvi(VIVI)` / `LIbd(IUVI)` | ✅ `subvi_refs` 已有 | 反向构造链接块（文本级） |
| caller 侧插入点（BD 堆偏移、uid 分配、TopLevel 行、`TypeDescSlice IndexShift`） | 落位与重编号 | ❌ 不在接口 IR 范围 | M3-b（或复用 `subvi_gen` 的 donor 克隆法） |

**必须 LabVIEW 介入的部分（无法纯静态完成）**

1. **写回 `.vi` 容器**：`pylabview` 只读（`readRSRC` 不支持回写 BD/FPHb）；现有链路靠
   `cscript` + `save_vi.vbs` 让 LabVIEW 重建并规范化（`normalize_vi`），需要 LabVIEW 进程运行。
2. **连接器赋值/图案**：`conPane` 的对象赋值无法文件级新建（`MASTER_PLAN_zh.md:77`），
   只能复用已接好端子的模板 VI，或在编辑器里手工接。
3. **运行期验证**：`paramIdx` 的真实语义、调用能否执行、输出是否等于基线 → 必须 COM（gate G2 之后）。

**建议的下一步（最小增量）**：给 `vi_ir.py` 加 `--types`（导出 VCTP 的 FlatTypeID 图 + 原始定义块），
用它与 `subvi_gen.parse_toplevel/nested_typeids` 交叉验证后，在 `tools/` 下离线实现
"callee 类型图 → caller 类型图"的重编号映射（纯文本），再交给 M3-b 用 LabVIEW 落地。

---

## 10. 未验证项清单

| # | 未验证项 | 原因 | 何时可验 |
|---|---|---|---|
| 1 | 端子顺序是否等于运行期 `paramIdx` | 需要运行期映射（COM） | M3-b |
| 2 | `pattern=0x78` 等图案的槽位编号与编辑器 UI 的对应（4×2×2×4?） | 需 LabVIEW 编辑器 | M3-b / 人工 |
| 3 | 生成物连接器为空是"生成器缺陷"还是"故意只走 L-B" | 需生成/加载闭环判定 | M3-b |
| 4 | `CPC2`/`CPD2` 复杂连接器解析 | `pylabview LVblock.py:1454` 起注明未解析；vi_ir 只降级 | 上游支持或自写解析器 |
| 5 | `VITS` 等未解析段的语义 | pylabview 回退 raw，本工具不解释 | 需要时另写 |
| 6 | 多态 `PUPV` 的完整类型链 | 只列出名字/路径，未做类型匹配 | M3-b |
| 7 | 老式 `.llb` **文件**内的 VI | 本机 `.llb` 都是目录，未遇到真容器文件 | 换机/换版本 |
| 8 | 本 IR 与 27/27 运行基线的交叉一致性 | 本任务未复跑基线（需 LabVIEW） | M3-b |
| 9 | 生成器"应当"把控件接上连接器的期望 | 无规格文档；本报告只陈述实测现状 | 由 Lead 决策 |

---

## 11. 与 task-9 描述的偏差（如实记录）

1. task 写 `gen\templates\sub_add.vi`，**实际文件是 `gen\templates\sub_add_template.vi`**
   （4156 B，mtime 2026/10/20 22:28:24，3 端子）；按实际文件验证，并与
   `gen\out\batch_subvi_call3_callee.vi`（模板拷贝）做一致性断言。
2. `.llb` 内 VI：本机 LabVIEW 2025 的 `.llb` 是**目录**（`vi.lib\Utility\File.llb` 为目录），
   故按任务允许的分支明确报 `UNSUPPORTED`（exit 3），未尝试解析老式 LLB 文件。
3. 自检断言 65 条（任务要求"至少 4 组"）：覆盖了任务点名的 4 组，并额外加了
   产物一致性、`.llb` 降级、只读性、JSON schema 四类。

---

## 附录 A 全部端子表（6 个样例）

`Add or Remove File Extension.vi`（12 槽 / 4 端子，`conId=4815`）：

| index | child | 方向 | 类型 | 名称 | uid |
|---|---|---|---|---|---|
| 1 | 1 | output | String | Without extension | 222 |
| 3 | 3 | output | String | With extension | 207 |
| 9 | 9 | input | String | File extension with period | 168 |
| 11 | 11 | input | String | File name with or without extension | 189 |

`Degrees to Radians (Scalar DBL).vi`（4 槽 / 2 端子，`conId=4805`）：

| index | child | 方向 | 类型 | 名称 | uid |
|---|---|---|---|---|---|
| 1 | 1 | output | NumFloat64 | angle (rad) | 100 |
| 3 | 3 | input | NumFloat64 | angle (deg) | 60 |

`Point to Distance on Board.vi`（4 槽 / 4 端子，`conId=4805`，LV 23.0.0）：

| index | child | 方向 | 类型 | 名称 | uid |
|---|---|---|---|---|---|
| 0 | 0 | output | NumInt16 | 结束像素 | 119 |
| 1 | 1 | output | NumInt16 | 开始像素 | 135 |
| 2 | 2 | input | NumInt16 | 方块大小 | 185 |
| 3 | 3 | input | NumInt16 | 缩放后的值 | 163 |

`batch_subvi_call3_callee.vi`（3 槽 / 3 端子，与 `sub_add_template.vi` 完全一致：uid 296 / conId 4802 /
164-124-72）——说明"模板 → 生成物"的拷贝没有丢连接器。

`batch_subvi_call3.vi`（12 槽 / **0 端子**）：L-B 控件 `输入A`(60)、`输入B`(87)，指示器 `结果`(201)，
均 `on_connector=false`；依赖 1 条（见 3.3）。

---

## 附录 B 全量扫描统计

扫描命令见 8-(4)（48 个 VI：`gen/out` 31 + `gen/templates` 15 + vi.lib 2）。

| 分类 | 数量 | 说明 |
|---|---|---|
| `gen/out` 有端子 | 2 | `Point to Distance on Board.vi`(4)、`batch_subvi_call3_callee.vi`(3) |
| `gen/out` 空连接器 | 29 | 全部 `term=0 slots=12 cons=12` + `conpane_no_assignments` |
| `gen/templates` 有端子 | 3 | `sub_add_template.vi`(3)、`Test-SubVI-Add.vi`(2)、`Test-SubVI-Multiply.vi`(2) |
| `gen/templates` 空连接器 | 12 | 其中 `Drop-Add-Function-Inside-While-Loop.vi` / `while_template.vi` 连控件都为 0（纯结构/装饰） |
| 有子 VI 依赖的 VI | `gen/out` 6 个 | `file_read`/`file_write` 各 2、`call3`/`const`/`param`/`vilib` 各 1 |

> 备注：`Test-SubVI-Add.vi` / `Test-SubVI-Multiply.vi` 的 `cons elements=12` 但只接了 2 个端子，
> 因此同时报 `cons_total_ne_items`（12 vs 2）。
