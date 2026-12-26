# COMP_BD_GAP_result：组件 BD 行为「造得出来吗」（task-29）

> **补记（wave-8，registry 14→19 后）**：`tools\comp_bd_gap.py` 已随 registry 扩到 **19 个组件**（`P0=9 P1=10`；`CAN_GENERATE_OFFLINE=2`、`CAN_CALL_VILIB=9`、`NEEDS_NEW_PRIM=4`、`NEEDS_HANDMADE=4`），`--check` 仍 `COMP_BD_GAP_EVIDENCE=OK`。新增 5 个 North Star 缺口组件的分档见本文 **§9**；下文 §0–§8 的 14 组件结论保持原样（历史记录，数值以 §9 为准）。

> 结论先行：**BD 行为不是全线卡死**——14 个组件里 2 个今天就能造（file 写/读 CSV 模板法）、7 个只差"通用 N 端子 vi.lib 调用"这一块能力、2 个必须先在 GUI 采样新原语（VISA Close、TCP 族）、3 个只能手工搭（任意文本读写、Timestamp 差值）。
> 也就是说：`COMP_FAB` 的"0/6 可离线造"卡在 **FP/连接器采样**；BD 这一侧，P0 的瓶颈**不是原语不够，而是"调用一个现成 vi.lib VI"的能力还没泛化**。

## 0. 摘要

- 逐组件判定（`tools/comp_bd_gap.py`，可执行、可复跑）：`total=14 p0=6 p1=8`
  - `CAN_GENERATE_OFFLINE=2`：`file.write_csv`、`file.read_csv`
  - `CAN_CALL_VILIB=7`：`util.wait_ms`、`python.exec_capture`、`python.exec_json`、`visa.open/write/read/query`
  - `NEEDS_NEW_PRIM=2`：`visa.close`、`net.tcp_send_recv`
  - `NEEDS_HANDMADE=3`：`file.write_text`、`file.read_text`、`util.elapsed_ms`
  - 证据核对：`COMP_BD_GAP_EVIDENCE=OK`（清单里声称的每个 prim/vi.lib VI/模板都实际存在，见 §6.2 输出）
- **对 Lead 两个猜测的裁决**：
  - `python.exec_capture` 走 System Exec：**方向对，但不是"离手即得"**。`vi.lib\Platform\system.llb\System Exec.vi` 确实存在且文件级可用（11 端子 / pattern `0x78` / conId 4815 / 依赖 0，`docs\review\VILIB_AUDIT_result.md:37`），但本仓库从未生成过"调用一个 11 端子 vi.lib VI"的 VI（`gen\scripts\subvi_gen.py` 只验过 3 端子全数值与 1 端子 vilib，`:140-143`、`:377-382`）。
  - `file.write_text` 走 `file_gen.py`：**证伪**。`file_gen` 的 write 模式写的是 **2D DBL 的 TAB 分隔表**，模板 callee 固定为 `Write Delimited Spreadsheet (DBL).vi`（`gen\extract\file_write_template\file_write_template.xml:109`、`gen\scripts\file_gen.py:5-9`），不是任意文本；任意文本写要 `Write File+ (string).vi` + Refnum 链（9 端子），本仓库无 Refnum/Path 常量能力 → `NEEDS_HANDMADE`。Lead 猜错的这半个，正确版本是 `file.write_csv`（见 §3 #2）。
- 排序后的"最可能先做出来"：**#1 `python.exec_capture`**（含 `exec_json`，同一张 BD）、**#2 `file.write_csv`/`file.read_csv`**（今天就成立，代价是语义被模板锁成 TAB）。

## 1. 方法与判定口径

### 1.1 四个结论的定义（重要：不是"能不能"，而是"差什么"）

| 结论 | 含义 | 前置条件 |
| --- | --- | --- |
| `CAN_GENERATE_OFFLINE` | 现有生成器**今天**就能拼出该 BD（无需新代码） | 无 |
| `CAN_CALL_VILIB` | BD = 若干已验原语 + **1 个 vi.lib VI 调用** | 需"通用 N 端子 vi.lib 调用"能力（iUse 克隆 + type_import 泛化） |
| `NEEDS_NEW_PRIM` | 所需功能只有 LabVIEW 原语、无对应 VI，且原语全仓无样本 | 需 GUI 采样新原语（+ 类型/常量） |
| `NEEDS_HANDMADE` | 无生成器路径（refnum 链 / Timestamp / 无样本类型） | 只能 GUI 手搭模板，再走 `file_gen` 式参数化 |

### 1.2 "现有覆盖"的证据分级

1. **`prim_lib 已验`**：`gen\scan\prim_lib.json` 的 `prims`（45 条，全部 `verified:true`）→ 可被 `prim_gen` 直接生成；
2. **`catalog 有样本`**：`gen\scan\catalog_{examples3,vilib2,seed3}.json` 共 181 个原语键（有原语实例、无名字）→ **不能**直接用，需先补 `prim_lib` 条目；
3. **`仅模板`**：行为被一张用户手搭 VI 锁定（`gen\extract\*_template`）→ 只能改名/换内部名，不能改类型与 callee；
4. **`全仓无`**：原语样本、FP 样本、生成器代码三者都没有 → 硬边界。

### 1.3 可执行清单（本次新增，防"报告写结论、代码不存在"）

`tools\comp_bd_gap.py` 把 14 个组件的 BD 需求写成声明式清单，再**动态核对**证据（`prim_lib[key].verified`、`<LabVIEW>/vi.lib/<rel>` 是否存在、`gen\extract\<rel>` 是否存在），任一缺失 → `COMP_BD_GAP_EVIDENCE=MISMATCH` + exit 4。这使本报告每个"有"都能被复跑验证，而不是手抄。

## 2. 逐组件表（P0 6 + P1 8）

> "BD 需要的节点"列是**精确名**（VI 名或 `resID_primIndex`）。结论列见 §1.1。

### 2.1 P0（6 个）

| 组件 | BD 需要的节点 | 现有覆盖 | 结论 | 证据 |
| --- | --- | --- | --- | --- |
| `util.wait_ms` | ① `High Resolution Polling Wait.vi`（3 端子：error out/in + seconds F64）② `1052_105 Multiply`（ms→s）③ 数值常量 0.001 | ① `CALLABLE`、② prim_lib 已验、③ 常量路径已验 | `CAN_CALL_VILIB` | ① `C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Utility\High Resolution Polling Wait.vi`（3 端子 / 12 槽，`docs\review\VILIB_AUDIT_result.md:37` 同批审计）；② `gen\scan\prim_lib.json`；③ `docs\review\B_history_and_mechanisms.md:137`（M8 ConstValue） |
| `file.write_text` | `Write File+ (string).vi`（9 端子，需 Refnum in/out 与 `Open File+`/`Close File+` 串联）+ Path 常量 | vi.lib 有该 VI；**Refnum/Path 常量与 Refnum 线全仓无** | `NEEDS_HANDMADE` | `vi.lib\Utility\file.llb\Write File+ (string).vi`（9/10 端子）；`gen\scripts\file_gen.py:105-149` 只改控件名不改行为；`gen\scripts\prim_gen.py:348-391` 接线只认数值端点 |
| `file.read_text` | `Read File+ (string).vi`（12 端子）+ 同款 refnum 链 | 同上 | `NEEDS_HANDMADE` | 同上；另 `Write/Read Characters From File.vi` 实测 **BLOCKED_MISSING_DEP**（缺 `General Error Handler.vi`），见 `docs\review\VILIB_AUDIT_result.md:37` |
| `util.elapsed_ms` | Timestamp 差值（`1051_104 Subtract` 或 `Get Date/Time In Seconds`） | **Timestamp：prim_lib 0 条、catalog 181 键 0 条、FP 样本 0 个、类型定义 ✗** | `NEEDS_HANDMADE` | `docs\review\COMP_FAB_result.md:66`（Timestamp 行 4 项全 ✗）、`:100`（唯一 4 项全 ✗ 的类型）、`:92`（双重阻塞） |
| `python.exec_capture` | `System Exec.vi`（11 端子，只接 5 条：command line / standard output / return code / error in / error out） | vi.lib 有且文件级可用；**N 端子 vi.lib 调用泛化缺** | `CAN_CALL_VILIB` | `vi.lib\Platform\system.llb\System Exec.vi`；`docs\review\VILIB_AUDIT_result.md:37`（11 端子 / 12 槽 / deps 0 / types 54）；`gen\scripts\subvi_gen.py:140-143`（现只支持 3 端子） |
| `python.exec_json` | 同 `exec_capture`（同一 VI，输出即 JSON 文本；组件不做 JSON 解析） | 同上 | `CAN_CALL_VILIB` | 同上 |

### 2.2 P1（8 个）

| 组件 | BD 需要的节点 | 现有覆盖 | 结论 | 证据 |
| --- | --- | --- | --- | --- |
| `visa.open` | `Easy VISA Open.vi`（4 端子） | vi.lib 有；VISA Open 原语无样本 | `CAN_CALL_VILIB` | `vi.lib\Instr\_easyvisa.llb\Easy VISA Open.vi`（4 端子 / 4 槽） |
| `visa.write` | `Easy VISA Write.vi` | vi.lib 有 | `CAN_CALL_VILIB` | 同目录 `Easy VISA Write.vi` |
| `visa.read` | `Easy VISA Read.vi`（7 端子） | vi.lib 有 | `CAN_CALL_VILIB` | 同目录 `Easy VISA Read.vi`（7/8） |
| `visa.close` | **无对应 VI**（VISA Close 只是原语） | 全仓无（`vi.lib\Instr` 只有 `serial.llb\Close Serial Driver.vi`，串口专用） | `NEEDS_NEW_PRIM` | `docs\review\VILIB_AUDIT_result.md:37` 的 Instr 组；`vi.lib\Utility\visa.llb` 仅 `Open Sessions.vi`/`Open VISA Session Monitor.vi` |
| `visa.query` | `Easy VISA Write & Read.vi`（写+读一次完成） | vi.lib 有 | `CAN_CALL_VILIB` | 同目录 `Easy VISA Write & Read.vi` |
| `file.write_csv` | `Write Delimited Spreadsheet (DBL).vi`（模板已参数化：数据 2D / 路径 / 追加 / 转置） | **`file_gen` 端到端已验证**（`batch_run` 27/27 含 `file_write`） | `CAN_GENERATE_OFFLINE` | `gen\scripts\file_gen.py:40-43`（SRC）、`:105-149`（build）；`gen\extract\file_write_template\file_write_template.xml:109`（callee） |
| `file.read_csv` | `Read Delimited Spreadsheet (DBL).vi`（模板已参数化） | 同上 | `CAN_GENERATE_OFFLINE` | `gen\scripts\file_gen.py:40-49`、`:73`（`_repair_read`） |
| `net.tcp_send_recv` | TCP Open Connection / Write / Read / Close（**全是原语**）+ U16 端口 + Refnum 链 | 全仓无（JSON 检索 `TCP Open Connection|TCP Write|TCP Read|TCP Close` = 0 命中） | `NEEDS_NEW_PRIM` | 全仓无（本报告 §6.2 的检索可复跑）；对照 `docs\review\COMP_FAB_result.md:71-81`（仅 5 种连接器组合采样，无一命中） |

## 3. 排序：最可能先做出来的 2 个 + 最小可行路径

### #1 `python.exec_capture`（`exec_json` 同时受益）

为什么排第一：BD 只有 **1 个节点**（System Exec）+ 5 条线，无 refnum、无循环、无结构；`System Exec.vi` 已确认文件级可用（11 端子，6 个输入有默认值，可以不接）。

最小可行路径（**全部离线可写**，只在 L3 需要 LabVIEW）：
1. `python -X utf8 tools\vi_ir.py "<System Exec.vi>" --types --json` 读出 11 端子表 + 54 个类型的闭包（`tools\vi_ir.py:221` `build_types`、`:813` `analyze`）；
2. 以 `gen\scan\refs\iuse3`（3 端子）为 donor，把 iUse 节点的 `termList` 扩到 11 项（按 `paramIdx` 对齐），按 M10 的后序遍历把 54 个 FlatTypeID 追加进 caller 的 VCTP（`docs\review\B_history_and_mechanisms.md:153`）；
3. 只接 5 条线：`command line`(idx11)←FP `command`、`standard output`(idx3)→`stdout`、`return code`(idx1)→`exit_code`、`error in`(idx8)←FP、`error out`(idx0)→FP；其余 6 个输入**不接线**（LabVIEW 用默认值：`expected output size`=4096、`wait until completion?`=T、`run minimized?`=F 等）；
4. 重建 + `normalize_vi` → L1 回提取（`uid_graph` 悬空=0/重复=0）→ L2 加载 → L3 运行。

三个必须正视的阻塞（都不是"写不出代码"，而是"没验证过"）：
- **类型闭包规模**：System Exec 的 VCTP 有 54 个类型，M10 的 `type_import` 只在 6 类型规模验证过；批量追加 + IndexShift 重编是否仍一致 **`[待验证]`**；
- **未接端子的合法性**：本仓库从未生成过"iUse 有端子但不接线"的 VI **`[待验证]`**（LabVIEW 语义允许，但 pylabview 侧 termList/信号表是否接受未测）；
- **error cluster 直通**：FP 侧 `error out` 指示器无样本（`docs\review\COMP_FAB_result.md:34`），属另一条线（采样），不解决则组件仍造不出成品。

### #2 `file.write_csv` / `file.read_csv`

为什么排第二：BD 侧**零新增代码**——`file_gen.py` 的 write/read 模板已是 `batch_run` 27/27 的一部分（`file_write`/`file_read` 用例）。

最小可行路径：
1. `python -X utf8 gen\scripts\vibe.py run --req "把数据写到文件"`（或直接 `file_gen.build("write", name=...)`）；
2. 走既有 GEN→RDX→UID→RUN 四段，L3 用 `verify_file_write.vbs`（该脚本支持 `<vi> <file path> <"1,2,3;4,5,6"> <append 0/1> <transpose 0/1>` 的字符串/数组传参，是现存唯一"非纯数值"驱动）；
3. 回填 registry `verified/golden`（需 G2）。

代价（必须在报告里说清）：**语义被模板锁死**——分隔符固定 TAB，`delimiter` 端子无法参数化；数据固定 2D DBL。若产品上接受"TAB-only 的 CSV 子集"，此项立即成立；否则退回 `NEEDS_HANDMADE`。

## 4. 四条硬边界

### 4.1 Timestamp：**真硬边界**（全仓四无）

`prim_lib` 0 条、`catalog` 181 键 0 条、FP 样本 0 个、VCTP 类型定义 ✗（`docs\review\COMP_FAB_result.md:66`、`:100`）。`util.elapsed_ms` 因此无解；建议产品决策改为 **I32 毫秒时间戳**（`Tick Count (ms)` 是 `prim_lib.json.unverified_catalog` 里的候选 `1300_131`，但仍是"未验"）。

### 4.2 Error Cluster：**半硬**（输入有、输出无；BD 可直通但从未接过）

- FP 侧：`error in`（输入）有样本、`error out`（输出指示器）**无样本**（`docs\review\COMP_FAB_result.md:34`）→ 组件成品造不出；
- BD 侧：同类型 Cluster 线可以直通（`docs\review\B_history_and_mechanisms.md` 的 wireTable 规则），但 `prim_gen` 的接线只认 `fp_in/prim_in/prim_out/fp_out` 数值端点（`gen\scripts\prim_gen.py:348-391`），**从未接过 Cluster**；iUse 两侧 Cluster 端子的类型闭包导入 **`[待验证]`**。

### 4.3 Path / Refnum：半硬（有原语样本，无生成器代码）

`catalog` 里有 Path/String 组合的原语样本（`1078_32`、`1419_193`/`1420_194`、`1426_201`），但 `prim_lib` 未验、`prim_gen` 无 Path 常量、无 Refnum 类型；`file.write_text` 的三段 refnum 链（Open→Write→Close）需要 3 次 type_import 叠加 —— 这是 `NEEDS_HANDMADE` 的根因，不是"原语缺失"。

### 4.4 String / I32 的隧道（结构内数据流）：硬边界

现有结构生成器（`loop_gen`/`while_gen`/`case_gen`/`nest_gen`）的隧道类型只验过 `NumFloat64`/`Boolean`/I32（`docs\review\B_history_and_mechanisms.md:129` M7、`:170` M12 的隧道 objFlags 模板）；**String 型数据隧道从未验证**。因此"循环里逐次 gather 字符串"这类 BD（例如批量 exec）目前不可行；`exec_capture` 只用顶层直线，恰好绕开了这条边界——这也是它排第一的隐性理由。

## 5. 与既有决策/机制的一致性

| 关联 | 结论 |
| --- | --- |
| D-014（`docs\DECISIONS.md:98-103`） | 本报告**不出**任何 `pattern/conId` 推断；`exec_capture` 等 5 端子签名的连接器仍缺采样（`COMP_FAB` 的 `NO_COMBO_SAMPLE`），需 G2 采样后按 D-016 登记 `components\samples.json` |
| D-016（`docs\DECISIONS.md:116-120`） | registry 的 `"4x2x2x4"` 只是容量声明，与本报告"BD 能不能造"正交 |
| M10 类型导入（`B_history_and_mechanisms.md:153`） | `CAN_CALL_VILIB` 的 7 个组件全部依赖它的泛化（每调用点 5 堆槽 / 后序遍历） |
| M11 polyIUse 6503（`B_history_and_mechanisms.md:161`） | 本报告**不走** polyIUse：文件能力用模板法，vi.lib 调用用 iUse（单态），避开 oMId 绑定问题 |
| `docs\skills\labview-verify`（G2 门禁） | `verified=true` 仍需 L1+L2+L3 三关，本报告的四个结论都只是"BD 可实现性"，**不等于**组件可用 |

## 6. 证据与复现

### 6.1 交付物

| 文件 | 行数 | 说明 |
| --- | --- | --- |
| `docs\review\COMP_BD_GAP_result.md` | 本文件 | 逐组件判定 + 排序 + 硬边界 |
| `tools\comp_bd_gap.py` | 430 | 声明式清单 + 证据动态核对，exit 0/2/4 |
| `tests\L0\test_comp_bd_gap.py` | 139 | 12 用例，`pytestmark = l0`，缺 vi.lib 时 skip |

### 6.2 复现命令与输出（原样）

```powershell
# 逐组件表（本报告 §2 的数据源）
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_bd_gap.py
# COMP_BD_GAP total=14 p0=6 p1=8 offline=2 vilib=7 new_prim=2 handmade=3 evidence=OK

# 只核证据（每个声称的 prim/vi.lib/模板是否真存在）
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_bd_gap.py --check
# COMP_BD_GAP_EVIDENCE=OK   （13 条 CHECK 全 ok）

# 测试与静态门禁
& gen\tmp\.venv\Scripts\python.exe -m pytest tests\L0\test_comp_bd_gap.py -q
# 12 passed
& gen\tmp\.venv\Scripts\python.exe -m ruff check tools\comp_bd_gap.py tests\L0\test_comp_bd_gap.py
# All checks passed!

# 反证：TCP 族全仓无样本
Select-String -Path gen\scan\*.json -Pattern "TCP Open Connection|TCP Write|TCP Read|TCP Close"
# 0 命中
```

### 6.3 本报告的 `[待验证]` / 假设清单

1. `[待验证]` iUse 节点"有端子但不接线"在本仓库生成链里是否合法（`exec_capture` 依赖默认值语义）；
2. `[待验证]` 54 类型闭包的 `type_import` 是否仍在 `IndexShift=3` 下自洽（M10 只在 6 类型规模验证）；
3. `[待验证]` `I32→F64` 自动强制转换点在 wireTable 侧是否被接受（`util.wait_ms` 的 ms→s 依赖）；
4. `[待验证]` `High Resolution Polling Wait.vi` 是忙等（polling），对 `wait_ms` 的语义是否可接受（也可改用未采样的 `Wait (ms)` 原语）；
5. `[假设]` `Easy VISA *` 系列 VI 在运行期可替代 VISA 原语（L3 未跑，且本机 `SysWOW64\visa32.dll` 缺失 → 运行期还会再卡一层，见 `docs\MASTER_PLAN_v2_zh.md:50`）；
6. `[假设]` `file_gen` 的 search/replace 式参数化能承载 `file.write_csv` 的组件包装（需在采样后实测一次 GEN）。

## 9. wave-8 增补：North Star 缺口 5 组件（registry 14→19）

task-38 把 North Star 演示所需缺口补进 `components\registry.json`，`tools\comp_bd_gap.py` 同步增补声明式清单，`--check` 仍为 `COMP_BD_GAP_EVIDENCE=OK`。

当前总数：`total=19 p0=9 p1=10`；`CAN_GENERATE_OFFLINE=2`、`CAN_CALL_VILIB=9`、`NEEDS_NEW_PRIM=4`、`NEEDS_HANDMADE=4`。

| 组件 | BD 行为所需 | 证据 | 判定 |
| --- | --- | --- | --- |
| `visa.measure` | `Easy VISA Write & Read.vi`（9 端子；query 一次）+ 循环 N 次累积 | `vi.lib\Instr\_easyvisa.llb\Easy VISA Write & Read.vi` 存在；9 端子混合类型需更大 donor（现最大 4 端子 exact） | `CAN_CALL_VILIB` |
| `parse.float_list` | Spreadsheet String to Array（String→`Dbl Array`） | 该原语无 prim_lib 条目、无 String 常量/隧道样本 | `NEEDS_NEW_PRIM` |
| `stats.mean` | `Mean (DBL).vi`（3 端子） | `vi.lib\Analysis\baseanly.llb\Mean (DBL).vi` 存在；`pattern 0x12/conId 4802` 与既有 3 端子 `0x10/4802` 不同族（D-014） | `CAN_CALL_VILIB` |
| `assert.compare` | Subtract + Abs + Less Or Equal 链 | `1051_104 Subtract` 已采样；Abs/LE 与 Bool 输出指示器无样本 | `NEEDS_NEW_PRIM` |
| `string.compare` | String 相等比较 + String 常量 | String 族入线/出线/扇出/常量全无样本 | `NEEDS_HANDMADE` |

要点：

- 5 个新增里 **2 个**（`visa.measure`、`stats.mean`）只是"通用 N 端子 vi.lib 调用"的新签名：前者需要 **9 端子** donor，后者需要 **pattern 0x12** 采样；都在 task-37 的采样/装配闭环内，不需要新原理。
- `parse.float_list` 与 `string.compare` 共用 **String 边界**（常量、线、扇出），一批采样可同时解锁。
- `assert.compare` 与 `string.compare` 的 Boolean 输出在 `tools\samples.py::TYPE_MAP` 里仍缺映射（D-017 登记下一波补）。
