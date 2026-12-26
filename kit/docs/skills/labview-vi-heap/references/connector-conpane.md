# 连接器（conPane / ConnectionDCO / CONP / CPC2 / CPD2 / TypeDesc）参考

> 一句话：**连接器是分层的**——RSRC 的 `CONP` 只存一个指向 `Function` 类型的 2 字节 TypeID，真正的"哪个控件占哪个端子位"在 FPHb 的 `conPane.cons` 里；而连接器**无法文件级新建/改**，只能复用已接好端子的模板（`docs\REPORT.md:1795-1797`）。
>
> 标注：**[实测]**= 有可复现命令或输出；**[待验证]**= 只是推断，见 §6 逐条归因。

## 1. 何时用

- 判断某个 VI 能不能"被当子 VI 调用"（有前面板控件 ≠ 有连接器端子，见 §3.5）。
- `tools\vi_ir.py` 报 `conpane_no_assignments` / `no_conpane` / `complex_conp_no_conpane` / `slot_realigned`，需要知道它到底缺什么。
- 做 labview-verify 的 G2 门禁前，先确认组件/callee 的连接器是"真有端子"还是"12 空槽"。
- 想**程序化改连接器**：先读 §3.7 与 §4.2，这条路已被证死。

## 2. 三层对象模型

| 层 | 所在段 | 对象 | 存什么 | 实测证据 |
|---|---|---|---|---|
| 类型层 | RSRC `main.xml` | `<CONP>` → `<TypeDesc TypeID="k"/>` | `k` = VCTP `TopLevel` 的 Index → FlatTypeID，其定义 `Type="Function"`，children = 各端子类型 | [实测]`lib\pylabview\pylabview\LVblock.py:1429-1437`、`tools\vi_ir.py:17` |
| 绑定层 | FPHb | `<conPane class="conPane" uid=…>` + `<conId>` + `<cons elements="N">` → 每项 `<ConpaneConnection index="k"><ConnectionDCO uid="u"/>` | `index`=**槽位号**，`elements`=**槽位总数**，序列化项=已接端子 | [实测]`docs\review\IR_FEASIBILITY.md:25-37`、`tools\vi_ir.py:26-29` |
| 控件层 | FPHb | `class="fPDCO"` 控件/指示器对象 | `typeDesc`(heap TypeID)、`objFlags` bit0=方向、`conNum` | [实测]`docs\review\IR_result.md:262-244`、`tools\vi_ir.py:344-370` |

链路：

```text
conPane.cons[i] --ConnectionDCO uid--> fPDCO(控件)  --typeDesc--> heap TypeID
                                                    --DTHP-->  Consolidated = TopLevel Index --> FlatTypeID (类型/名称)
CONP.TypeID (=TopLevel Index) --> VCTP "Function" 定义 --> children 顺序 = 连接器子槽 = paramIdx 的静态对应物
```

`vi_ir.py` 输出字段：`connector.{conPane_uid,con_id,conp_index,connector_flat_type_id,pattern,cons_total,slot_count,terminal_count,terminals[]}`；
`terminals[]` 每项 `{index, child, name, type, direction, flags, type_id, flat_type_id, dco_uid, conNum, direction_crosscheck}`（契约见 `docs\review\IR_result.md:212-250`）。

## 3. 关键事实（区分实测与推断）

### 3.1 CONP 只存"一个 TypeID"，不是端子表 [实测]
`LVblock.py:1443-1455`：`isSingleTDIndex()` = 文件不是 LLB → 只读 2 字节大端整数；LLB 的复杂形式**未实现**（`NotImplementedError`）。
`InitializeWithXML` 只接受一个 `<TypeDesc TypeID>`（`LVblock.py:1476-1485`），导出同理（`:1487-1495`）。
→ 所以**改连接器 != 改 CONP**；CONP 改对了端子也不会出现，还要 conPane + fPDCO 绑定 + Function 类型图。

### 3.2 `cons elements=N` 是槽位数，不是数组长度 [实测]
`Add or Remove File Extension.vi`：`elements="12"` 但只序列化 **4** 项，`index=1/3/9/11`；
`Degrees to Radians (Scalar DBL).vi`：`elements=4`、2 项（`index=1/3`）（`IR_FEASIBILITY.md:29-37`、`IR_result.md:287-292`）。
→ **必须按 `index`（缺失时按 `conNum`）读**；按数组下标读会把 4 个端子错配到 0..3（`vi_ir.py:29`）。

### 3.3 连接器图案 pattern 与槽位数 [实测]
| VI | 槽位 | 端子 | index | conId | pattern |
|---|---|---|---|---|---|
| `vi.lib\Utility\Add or Remove File Extension.vi` | 12 | 4 | 1/3/9/11 | 4815 | `0x78` |
| `vi.lib\...\Degrees to Radians (Scalar DBL).vi` | 4 | 2 | 1/3 | 4805 | — |
| `gen\templates\sub_add_template.vi` | 3 | 3 | 0/1/2 | 4802 | `0x10` |
| `gen\out\Point to Distance on Board.vi`（LV23 旧文件） | 4 | 4 | — | 4805 | — |

（12 槽里 8 个是 `Void` 占位、非 Void 槽位恰为 `[1,3,9,11]`：`docs\review\IR_result.md:334-348`。）

### 3.4 3 端子模板的连接器事实（模板法的唯一可靠来源）[实测]
`sub_add_template.vi`：端子顺序 **0=结果（输出）、1=输入B、2=输入A**（`conPane.cons=[164,124,72]`：164=指示器、124/72=控件）；
`pattern=0x10`、`conId=4802`（`docs\review\IR_result.md:336`、`:350-354`；人工记录来自 `HANDOFF_SUBVI_NEXT.md` 与 `REPORT.md`）。
→ 给子 VI 调用生成器传端子时必须用这个顺序，不能按"输入A、输入B、结果"直觉排。

### 3.5 两层接口：L-A 连接器端子 vs L-B 前面板控件 [实测]
同一 VI 有两套"接口"：`conPane.cons`（只有控件被拖上连接器才有）与 FPHb 全部 `fPDCO`（永远可得）。
本仓库现状：`gen\out` 31 个生成 VI 里 **29 个连接器为空**（12 槽、0 个 ConnectionDCO）→ 不能当子 VI 调用，
真实调用契约是**控件名**（`SetControlValue`）；只有模板法产物（`sub_add_template.vi` 及拷贝）有 3 端子
（`docs\review\IR_result.md:270-285`、`docs\BASELINES.md:56`）。
⇒ `terminal_count==0` **不等于没有连接器**：看 `slot_count/cons_total` 与 FPHb 控件表；`no_conpane` 才是真没有。

### 3.6 连接器不能文件级新建/改 [实测，已证死]
- 手改 `CONP/CPC2/conPane/conNum` 后 pylabview 能重建，但 **LabVIEW 打开即无法保存**（`0x2` / RPC 失败）；把现成 4 端子 VI 改成 3 端子同样失败（`docs\REPORT.md:1795-1796`）。
- `VI.ConnectorPane` 在本机 LabVIEW 2025 上不可用（**438**）（`docs\REPORT.md:1797`）。
- 结论：**唯一路径=复制已接好端子的模板/VI，再改内部逻辑**（`docs\MASTER_PLAN_zh.md:77`、`:219`）。
  CONP 的用途是"读"——从 callee 的连接器出发做类型递归导入（`subvi_gen.collect_import_order`），不是"写"。

### 3.7 CPC2 / CPD2 是 CONP 的复杂变体，pylabview 只解析简单形态 [实测]
- `class CPC2(CONP)`：Connector Pane Content Type v2；docstring 明写"所指向类型还用于计算 **Block Diagram 密码的 salt**"（`LVblock.py:1516-1527`，salt 句在 `:1524-1525`）。
- `class CPD2(CONP)`：Connector Pane DI v2，"Type Descriptor 与 CONP/CPC2 相关"（`LVblock.py:1539-1548`）。
- LV7.1 旧名：`CPTM`/`CPCT`/`CPDI`（`LVblock.py:1508`、`:1531`、`:1551`）。
- 三处 `# TODO currently we do not know how to parse complex form of CONP block`（`LVblock.py:1454`、`:1465`、`:1493`）；另有 `:4370` 关于 CPC2 TypeDesc 未标记的 TODO。
- 遇到 `complex_conp_no_conpane` 时**不要当 0 端子**，降级为"端子表为空、需人工/编辑器确认"（`docs\review\IR_result.md:417`）。

## 4. 正确做法

1. **读连接器（不需要 LabVIEW）**：
   ```powershell
   & "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 <repo>\tools\vi_ir.py "<repo>\gen\templates\sub_add_template.vi" --json -o "$env:TEMP\subadd.json"
   ```
   判据：`connector.terminal_count==3`、`slot_count==3`、`pattern=="0x10"`、`terminals[].name/direction/type` 与预期一致；出现 `degradations[]` 就先看 §5 表。
   vi.lib 样例：`$env:LABVIEW_DIR="C:\Program Files (x86)\National Instruments\LabVIEW 2025"` 后再跑（`IR_result.md:441-443`）。
2. **要一个带新端子的 VI** → 复制模板（`gen\templates\sub_add_template.vi`、`gen\templates\skeleton*.vi`）或用户 GUI 新建，**不要手改 XML 造端子**。
3. **要在生成物里出现"可被调用"的接口** → 走模板法（模板自带 conPane 绑定），而**不是**给生成的骨架补控件；
   生成器沿用的骨架 conPane 是 12 空槽（`IR_result.md:279-280`）。
4. **要扩端子数（2/4/5…）** → 让用户/编辑器做出目标端子数的模板 VI，再用 `vi_ir.py` 回读登记；
   callee 类型递归导入（M3-a 后半程）仍卡在"缺 VCTP 原始 defs"（`IR_result.md:457-476`）。
5. **每次都验**：`vi_ir.py` 回读 + `readRSRC -x` 回提取 + `uid_graph`（`dangling==0 && duplicates==0`）→ 再交 labview-verify。

## 5. 破坏它会看到什么

| 现象/码 | 含义 | 处置 |
|---|---|---|
| `conpane_no_assignments` | 有 conPane、有槽位、但 0 个 ConnectionDCO | 连接器图案在、没控件接上去；看 L-B 控件表，别当 0 端子 |
| `no_conpane` | FPHb 无 conPane 段 | 该 VI 真没有连接器 |
| `complex_conp_no_conpane` | 有 CPC2 但未解析 | 降级：端子表为空，需人工确认 |
| `slot_realigned` | index/conNum 与子槽位不一致 | 按 FlatTypeID 对齐，记录；可能序列化形态变化 |
| `dco_missing` | ConnectionDCO 指向的 fPDCO 不存在 | XML 损坏，重新提取 |
| `connector_unresolved` | CONP 指向类型不是 `Function` 或不在 TopLevel | 报告，不猜 |
| LabVIEW 打开即无法保存（`0x2`）/ RPC 失败 | 手改了 CONP/CPC2/conPane/conNum | 回退，改走模板法（§3.6） |
| 调用时 `6503`（cannot locate / broken） | 端子数/类型/paramIdx 对不上，或 callee 链接不完整 | 先 `vi_ir` 对端子，再看 `LIvi/VIVI` 链接（B §M10） |
| `VI.ConnectorPane` → `438` | 该 COM 属性在本机不可用 | 不要靠 COM 改连接器 |

退出码（`vi_ir.py`）：`0` OK · `2` 输入/解析错误 · `3` UNSUPPORTED（`.llb` 是目录/非 VI 后缀）（`IR_result.md:427`）。

## 6. [待验证] 清单（每条归因）

| # | 待验证项 | 归因 |
|---|---|---|
| 1 | `pattern` 数值（`0x10/0x28/0x78`）与编辑器 UI 端子布局（如 4×2×2×4）的对应关系 | 需 LabVIEW 编辑器或人工；`IR_result.md:485` [待验证] |
| 2 | 端子 `index` 顺序是否等于运行期 `paramIdx` | 需 COM 运行期映射；`IR_result.md:484` [待验证] |
| 3 | CPC2/CPD2 复杂连接器的完整解析 | 上游 pylabview 未实现（`LVblock.py:1454`）；`IR_result.md:487` [待验证] |
| 4 | 生成物连接器为空是"生成器缺陷"还是"故意只走 L-B" | 需生成/加载闭环；`IR_result.md:486` [待验证] |
| 5 | 多态 `PUPV` 的完整类型链是否影响连接器端子解析 | 只列名字/路径，未做类型匹配；`IR_result.md:489` [待验证] |
| 6 | `conNum==0` 被序列化省略 → 首个槽位的读法（vi_ir 用 index 缺失回退 conNum，再回退枚举位置） | 推断自 `IR_result.md:244`、[假设]，未用"首槽 conNum=0"的样例验证 |
| 7 | CPC2 类型参与 BD 密码 salt 的实际算法 | pylabview 注释（`LVblock.py:1524-1525`）陈述，未复现[假设] |

## 7. R12 定案（2026-10-22 落地，取代本节原先的待办框架）

`docs\review\R12_CONNECTOR.md`（133 行）已落地，结论进入 `docs\DECISIONS.md` 的 **D-006**。本节把 R12 与本文的交叉点固定下来；**§6 的 `[待验证]` 一条不删**（R12 解了 #3 的一半与 #4 的成因；#1/#2/#5/#6/#7 仍未解）。

### 7.1 R12 的四条结论

1. **空连接器不是"规范化洗掉"**：GUI 模板副本经 `pylabview -c` + `save_vi.vbs` 后仍 3 端子；而 `gen\scripts` 58 个 `.py` 对 `conNum|conPane|CONP|ConnectionDCO` **零命中** → 生成器从来不写连接器（`R12_CONNECTOR.md` §2）。
2. **空连接器形态固定**：`conPane uid=21 conId=4815 Pattern=0x78 slots=12 端子数=0`、所有 `fPDCO.conNum=-1`、`objFlags 0x000001/0/0`；即骨架自带空连接器 + `conpane_no_assignments`（R12 §0）。
3. **连接器只由 FP 骨架决定，不随 donor/BD 传入**：`gen\out\batch_subvi_call3.vi` 的 donor `iuse1` 带 3 端子，生成物仍 0 端子（R12 §2 反例）。
4. **文件级补齐结构上成立但未经真机验证**：只需改 5 组字段 + 2 个标量（VCTP 两个 Function TD 的 `Pattern`/children、`conPane.conId`/`cons`、`fPDCO.conNum`、`objFlags` 的 `0x010000` 位、有 DFDS 时 `DSInit[12]`），**不新增 uid/heap、不重编号 FlatTypeID、不碰 raw 段** → 理论上不触发 6503/5574/5005；唯一未知是保存报 `0x2` 的判据（`docs\REPORT.md:1793-1797` 有同族失败）→ 只能当 G2 spike（R12 §3-§4）。

### 7.2 与本文件原待办（上一版 §7 的 4 项）逐条比对

| 原待办 | R12 的结论 | 判定 |
|---|---|---|
| 1. `elements=N` 语义与 `index` 读法 | 一致：`elements` 是槽位数，空槽不序列化，按 `index`（缺失回退 `conNum`）读 | ✅ 一致 |
| 2. `CONP` 单 TypeID、CPC2/CPD2 未解析 | 一致；R12 补一条：CPC2 指向的 flat TD #2 与 #1 的 `Pattern` 必须同步 | ✅ 一致（有增量） |
| 3. "连接器不可文件级新建/改，只能模板法" | **部分修正**：不能"新建空连接器"、不能靠 COM（`438`）；在既有 CONP 上补 `cons` 结构上可行，但保存判据 `0x2` 未解码 | ⚠️ 精确化，不推翻"生产路径走模板" |
| 4. `29/31` 空连接器的统计口径 | 一致：`gen\out` 32 个 `.vi` = 31 生成 + 1 源副本；29 空；2 个非空都是 GUI 模板字节副本 | ✅ 一致 |

### 7.3 R12 带来的两条新机制（本文 §3 未覆盖）

- **端子顺序 = `fPDCO.conNum` 升序**：`lib\pylabview\pylabview\modRSRC.py:7509-7545` 按 `conNum` 排序重建 `cons`；`conNum` 缺省=0、`-1`=未上连接器（`modRSRC.py:730-734`）。写补丁时不要按 XML 出现顺序。
- **`Pattern` 与 `conId` 必须成对**，已采样：1 端子 `(0x0,4800)`、3 端子 `(0x10,4802)`、4 端子 `(0x28,4805)`、12 槽空图样 `(0x78,4815)`；**5/6 端子无 GUI 采样**。children `Flags` 输出 `0x0900`、输入 `0x0800`，但 4 端子 GUI VI（`gen\scan\refs\distcallee`）出现 `0x0D03/0x1200`（含类型类别位）→ 合成 flags 只对数字型控件安全（R12 §1）。

### 7.4 D-006 决策（生产路径）

**连接器走骨架模板库**：GUI 一次性造 3/4/5/6 端子骨架（含 `gen\templates\sub_add_template.vi` 这个 3 端子现成件）→ `prim_gen.build(..., skeleton=<骨架>)`；类型槽追加时 TypeDesc 插在 `<TopLevel>` 之前（`gen\scripts\prim_gen.py:486-491`）、`TypeDescSlice` 顺延（`:475-484`），既有 flat 编号不变。
文件级补丁 `tools\probe_conp_write.py`（dry-run/`--emit` 只出 XML）只作 **G2 spike 备选**，不进生产链。

### 7.5 仍然待验证（归因）

| 项 | 归因 |
|---|---|
| U1 `objFlags 0x010000` 是否= "控件已上连接器" | R12 只证明 4/4 相关、非因果；需 GUI 对照实验（用户，D-001 期间顺手做） |
| U2 非数字控件（String/Path/Bool/Refnum）的 children `Flags` 合成 | 只有数字型采样；需 GUI 采样 2 个非数字端子 VI |
| U3 保存 `0x2` 的真实判据（raw 段 / LVSR 缓存） | 需 G2 spike S5（`save_vi.vbs` 读回码） |
| U4 `Pattern` 位域语义、5/6 端子 `(Pattern,conId)` 对 | 需 GUI 采样 |

### 7.6 一句话修正

本文 §3.6"连接器不能文件级新建/改"的**准确表述**：不能凭空创建连接器、不能用 COM 改（`438`）；在已有 CONP/conPane 上补齐 `cons` + `conNum` + `Pattern/conId` 在结构上是自洽的，但**保存判据未解码**，因此生产路径仍走骨架模板（D-006）。

## 8. 证据索引

- `docs\review\IR_FEASIBILITY.md:3-4`（结论）、`:20-37`（CONP/conPane 实测 + 样例 XML）、`:41-43`（三条推论）、`:55-56`（`--print-map` 不支持 CONP；`LVblock.py:1454` 限制）。
- `docs\review\R12_CONNECTOR.md`（§0 事实基线、§1 三件套逐段对比、§2 三条独立证据、§3 补丁与 `0x2` 风险、§4 S1–S6 实验、§5 方案对比、§7 U1–U4）；`docs\DECISIONS.md` D-006（定案）。
- `lib\pylabview\pylabview\modRSRC.py:730-734`（`conNum` 语义）、`:7509-7545`（按 `conNum` 重建 `cons`）。
- `docs\review\IR_result.md:256-292`（两层接口模型、29/31、elements）、`:334-354`（G1/G3 断言与 subvi_gen 交叉验证）、`:409-447`（降级码/退出码/复现命令）、`:451-492`（M3-a 交接与未验证项）、`:508-556`（6 样例端子表）。
- `lib\pylabview\pylabview\LVblock.py:1429-1499`（CONP）、`:1516-1549`（CPC2/CPD2）、`:1454/1465/1493`（TODO）。
- `tools\vi_ir.py:17-29`（解析链说明）、`:80-91`（正则）、`:315-321`（连接器类型图）、`:344-370`（conPane 解析）、`:409-421`（降级判定）。
- `docs\REPORT.md:1793-1797`（模板法与"文件级改连接器不可行"、"ConnectorPane 438"）；`docs\MASTER_PLAN_zh.md:77`、`:219`（决策与"不要重复踩坑"）。
- `docs\BASELINES.md:56`（29/31 关键发现）、`:60-73`（G2 真机门禁）。

## 9. 交叉引用

- 同 skill：`references\blocks.md`（M1/M2/M9/M10 类型四层、控件名、类型槽、子 VI 链接）、`references\errors.md`（6503/5574/0x2 诊断树）。
- 其它 skill：`labview-verify`（G2 门禁与 L1/L2 验证）、`labview-template-extract`（模板→参数化槽位）、`labview-interop`（组件化调用）。
- 组件制作流程：`docs\COMPONENT_AUTHORING_SOP.md`（本参考是其中"回读接口"一步的依据）。
