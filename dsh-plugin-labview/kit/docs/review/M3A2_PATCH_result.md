# M3-a2 静态半程结果：vi.lib 调用点类型写回（离线管道）

- 任务：task-18（M3-a2 静态半程）
- 交付日期：2026-10-22
- 结论一句话：**"把 callee 的类型闭包写回 caller 的 iUse 调用点"这件事已经可以不启 LabVIEW 完成并自我验证；但"LabVIEW 是否接受这份 XML"仍只能在 G2 判定。**

---

## 0. 结论摘要

1. 新增 `tools/vi_call_patch.py`（plan/apply/verify 三子命令，纯标准库 + 仓库只读输入），**零 COM、零 cscript、零 .vi 写入**：apply 只产出**新目录**，写盘留给 G2。
2. 复用 `tools/vi_type_remap.py::plan_remap`（类型等价/追加/重编号）与 `tools/vi_ir.py::MainXml`（VCTP/TopLevel/DTHP/CONP 解析），没有重写解析器；`subvi_gen.py` **一行未改**。
3. 可静态证明的四件事全部有机器证据：**计划确定性**、**apply 不碰原目录**、**调用点端子类型 == callee 端子类型（含 Pattern/方向 Flags）**、**FlatTypeID 闭包完整 + uid 无悬空/重复**。反例（篡改）全部能被 verify 判红。
4. 二进制往返已实测：patch 后的提取目录用 `pylabview readRSRC.py -c`（纯 Python create）重新出 `.vi`，再回提取，**调用点类型/Pattern/Flags 逐项保持不变**（下文 §4.3）——说明补丁至少不破坏 pylabview 的结构假设。
5. 边界：本工具只改**调用点**（iUse 端子类型 + call-site Function 类型），**不改 caller 自己的连接器**（空连接器仍是 R12 结论里的模板法范畴），也不负责 normalize/save。端子数不一致（增/删 term 对象）直接拒绝出补丁（rc=3），留 G2。

---

## 1. 交付物

| 文件 | 规模 | 作用 |
| --- | --- | --- |
| `tools/vi_call_patch.py` | 984 行 / 45,320 B | plan / apply / verify 三子命令 |
| `tools/vi_call_patch_selftest.py` | 371 行 / 16,424 B | 纯离线自测，**37 条断言** |
| `tests/L0/test_vi_call_patch.py` | 261 行 / 10,906 B | pytest，**15 例**（markers=`l0`） |
| `docs/review/M3A2_PATCH_result.md` | 本文件 | 能力边界、G2 命令、风险 |

写作用域之外未修改任何文件（`gen/scripts/*`、`tests/conftest.py`、`components/`、`docs/BASELINES.md`、`docs/DECISIONS.md` 均未动）。

---

## 2. 数据模型：写回到底改哪几处

caller 的 `main.xml` 有三个互相独立的编号空间（实测自 `gen/extract/batch_subvi_call3/skl.xml`）：

| 空间 | 载体 | 语义 |
| --- | --- | --- |
| FlatTypeID | `<VCTP>` 内 `<TypeDesc>` 序列 | 类型定义本体，数组下标即编号；Function 类型的 children 用 `TypeID=flat` + `Flags` 表达端子类型与方向（`0x0100` 位=输出） |
| TopLevel Index | `<VCTP><TopLevel><TypeDesc Index=… FlatTypeID=…>` | 供堆块引用的"外部编号"，每个被引用类型占 2 个相邻 Index |
| Heap TypeID | `<DTHP>` 注释 `Heap TypeID n = Consolidated TypeID m` + `<TypeDescSlice IndexShift=4 Count=N>` | **堆块里 `TypeID(n)` 用的就是它**；映射 `Consolidated = heap + IndexShift - 1` |

因此写回 = 在 caller 里保证四件事同时成立：

1. callee 连接器 Function 类型（Pattern + 各端子 `TypeID`/`Flags`）在 caller VCTP 中存在（复用或追加，`plan_remap` 决定）；
2. 各端子类型（NumFloat64 / Cluster / PtrTo…）在 caller VCTP 中存在（同样是复用或追加）；
3. `<TopLevel>` 为新增类型补 Index 行（每类型 2 行）；
4. `BDHb` 里每个 `iUseDCO` 的 `<typeDesc>TypeID(h)</typeDesc>` 与 `iUse` 末尾 `<connectorTM>TypeID(h2)</connectorTM>` 指向新的 heap 编号，DTHP 的 Count 同步。

对应 `apply` 的 5 种 op：`append_vctp_def` / `replace_vctp_def` / `append_heap_rows` / `rewrite_bdhb_typeid` / `set_dthp`（见 `tools/vi_call_patch.py:502-607`）。**DTHP 注释与 Count 由本工具显式重算，不依赖 pylabview 的 DTHP_Fix**（`modRSRC.py:1710-1719` 在 create 时要求 DTHP 已自洽，否则 `NotImplementedError`）。

---

## 3. 三子命令与判定项

```text
plan   --caller <提取目录> (--types <vi_ir --types JSON> | --callee-extract <目录>)
       [--roots] [--match-labels] --out <plan.json> [--json]
apply  --plan <plan.json> --caller <提取目录> --out <新目录> [--force] [--json]
verify --extract <apply 产物目录> --plan <plan.json> [--json]
```

- 计划 schema：`vi_call_patch.plan/v1`；计划含 `caller`（连接器基线、文件名）、`callee`（来源）、`expected`（`term_flats` / `connector_pattern` / `connector_child_flags`）、`ops`、`violations`、`warnings`，**同输入逐字节确定性**（selftest 有断言）。
- 退出码：`0` 成功；`2` 用法错误（含 apply 目标=源目录、目标已存在）；`3` 输入/计划不成立（缺 callee types、caller 漂移、`TERM_COUNT_MISMATCH`）；`4` verify 判红。
- verify 的 7 项（`tools/vi_call_patch.py:847-989`）：`connector-unchanged`（CONP flat/pattern + conId + cons 总数 + ConnectionDCO 列表）、`flattypeid-closure`、`dthp-consistency`、`call-site-terminal-types`、`call-site-connector`（Pattern + children Flags）、`uid-dangling`、`uid-duplicates`。失败会打印 code（`CONNECTOR_CHANGED` / `MISSING_TYPE` / `TYPE_MISMATCH` / `DTHP_INCONSISTENT` / `MISSING_FILE` / `UID_*`）。

---

## 4. 实测证据

### 4.1 自测与 pytest

```text
python -X utf8 tools/vi_call_patch_selftest.py   -> SELFTEST=37/37        (rc=0)
python -m pytest tests/L0/test_vi_call_patch.py -q -> 15 passed in 1.31s  (rc=0)
ruff check tools/vi_call_patch.py tools/vi_call_patch_selftest.py tests/L0/test_vi_call_patch.py
                                                  -> All checks passed!
```

37 条断言覆盖：计划 rc/schema/ops、确定性（两次同字节）、`TERM_COUNT_MISMATCH` rc=3、缺 types rc=3、无 `--types` rc=2、`vi_ir --types` 文件直通、apply 必须新目录（原地/已存在 rc=2）、caller 未被改动、caller 漂移 rc=3、verify 干净 PASS、**三类篡改判红**（改 term 的 typeDesc→`TYPE_MISMATCH`、改 call-site Pattern→`TYPE_MISMATCH`、删一个 VCTP 定义→`MISSING_TYPE`、破坏 DTHP→`DTHP_INCONSISTENT`）、缺文件 `MISSING_FILE`。

### 4.2 三组真实样例（`gen/tmp/m3a2/rpt/`）

| caller × callee | ops | violations | verify |
| --- | --- | --- | --- |
| `batch_subvi_vilib` × `batch_subvi_vilib_callee`（1 端子，幂等复用） | 3（`replace_vctp_def` 0x07 + `rewrite_bdhb_typeid` + `set_dthp`） | 0（1 warning `ambiguous_reuse`） | `VERIFY_RESULT=PASS 7/7` |
| `batch_subvi_call3` × `sub_add_template`（3 端子，全类型复用） | 6（`replace_vctp_def` 0x09 + `append_heap_rows` + 3×`rewrite_bdhb_typeid` + `set_dthp`） | 0（1 warning） | `VERIFY_RESULT=PASS 7/7` |
| `batch_subvi_const` × `batch_subvi_vilib_callee`（1 vs 4 端子） | 3 | **1 `TERM_COUNT_MISMATCH`**（callee 1 / caller 4） | 拒绝出补丁，rc=3 |

> 现有 extract 样例里"追加全新类型"的机会很少（caller 基本都自带 NumFloat64），`append_vctp_def` 路径由 selftest 的合成 caller 覆盖；真实样例走的是"复用 + replace + heap 重编号"。

### 4.3 pylabview create → 回提取往返（纯 Python，无 LabVIEW）

```text
PYTHONPATH=lib/pylabview python -X utf8 lib/pylabview/pylabview/readRSRC.py \
    -c -m gen/tmp/m3a2/applied_call3/skl.xml -i gen/tmp/m3a2/created_call3.vi
```

产物 `created_call3.vi` 4,465 B、`created_vilib.vi` 4,485 B（rc=0；仅有已知无害的 `VITS` 解析告警）。再 `-x` 回提取后比对：

| 检查项 | call3 样例 | vilib 样例 |
| --- | --- | --- |
| iUse 端子 heap TypeID | `[1, 2, 11]` → flat `['0x03','0x03','0x03']`（=期望） | `[1]` → `['0x03']`（=期望） |
| call-site Function | `pattern=0x10`，Flags `0x0900/0x0800/0x0800`（=期望） | `pattern=0x0`，Flags `0x0900`（=期望） |
| caller 自身连接器 | 不变：`0x78 / conId 4815 / cons=12` | 同 |

说明：**pylabview 写盘→回提取没有丢弃/改写写回的类型信息**；同时确认 caller 自身连接器不受影响（空连接器问题是 R12 范畴，模板法解决，不在本工具职责内）。

### 4.4 负向能力（selftest 内即证据）

- 删掉一个 VCTP 定义 → verify `MISSING_TYPE`（rc=4）；
- 把某个 iUse 端子的 `<typeDesc>` 改成别的 heap 编号 → `TYPE_MISMATCH`；
- 把 call-site Pattern 从 `0x10` 改成 `0x0` → `TYPE_MISMATCH`；
- 把 DTHP 的 Count 改小 → `DTHP_INCONSISTENT`；
- 删掉 `<caller>_FPHb.xml` → `MISSING_FILE`。

---

## 5. 能力边界：静态可证 vs 必须 G2

| 断言 | 现在（离线） | G2 才能判定 |
| --- | --- | --- |
| 类型闭包完整、TopLevel/DTHP 自洽 | ✅ verify | — |
| 调用点端子类型/方向 == callee 签名 | ✅ verify（语义比对） | — |
| caller 连接器不被改动 | ✅ verify | — |
| uid 无悬空/重复 | ✅ verify（只读复用 `gen/scripts/uid_graph.py`） | — |
| apply 不原地改、计划确定性 | ✅ selftest | — |
| pylabview 能把它写成 `.vi` | ✅ create 往返（§4.3） | — |
| **LabVIEW 能打开/保存该 `.vi`（不报 0x2/RPC）** | ❌ | ✅ E3 门禁 |
| **LabVIEW normalize 后语义不变（VCTP 重排后仍等价）** | △ 只证明"重排不改变语义"的设计假设 | ✅ 回提取 + verify |
| **端子数变化（增/删 term 对象/堆对象）** | ❌ 明确拒绝（rc=3） | ✅ 需堆级新增 |
| **运行时真的调通 callee（无 6503/5574）** | ❌ | ✅ LabVIEW 跑一次 |
| caller 自身连接器（空连接器） | ❌ 不在本工具范围 | 见 `docs/review/R12_CONNECTOR.md` / D-006 模板法 |

---

## 6. 与 `gen/scripts/subvi_gen.py` 三端子实现的关系

- `subvi_gen.py` 走的是"**callee 已定 + term_map 常量**"路线：`sg.build(..., term_map={"out":0,"in_a":2,"in_b":1})`（`gen/scripts/subvi_gen.py` 内），端子类型/顺序是**代码里写死的 3 端子假设**；`call_gen.py` 同理（`DEFAULT_CALLEE = gen/templates/sub_add_template.vi`，`term_map={"out":0,"in_a":2,"in_b":1}`）。
- 本工具走的是"**任意 callee 签名 → 从 callee 提取目录推导闭包 → 写回 caller 调用点**"：callee 端子数、类型、方向全部来自数据（`--callee-extract`），不假设 3 端子；对 1 端子（vilib 样例）与 3 端子都验证过，5+ 端子理论同路径（类型闭包与端子数解耦）。
- 关系定位：`subvi_gen` 是**生成新 caller**（连 callee 一起搭）；`vi_call_patch` 是**修既有 caller 的调用点**（例如 caller 由旧流程生成、或 callee 换了签名）。二者不冲突，M3-a2 之后可以把 `subvi_gen` 的 `term_map` 常量替换为 `plan_remap` 的输出，但**本次任务按约束未改 `gen/scripts/*`**。

---

## 7. G2 验 E3 的一条命令

离线段（现在就能跑，约 3 s）：

```powershell
$py='gen\tmp\.venv\Scripts\python.exe'; $env:PYTHONPATH='D:\labviewAI\lib\pylabview';
& $py -X utf8 tools\vi_call_patch.py plan  --caller gen\extract\batch_subvi_call3 --callee-extract gen\extract\sub_add_template --out gen\tmp\m3a2\g2\plan.json;
& $py -X utf8 tools\vi_call_patch.py apply --plan gen\tmp\m3a2\g2\plan.json --caller gen\extract\batch_subvi_call3 --out gen\tmp\m3a2\g2\caller_patched --force;
& $py -X utf8 tools\vi_call_patch.py verify --extract gen\tmp\m3a2\g2\caller_patched --plan gen\tmp\m3a2\g2\plan.json;
& $py -X utf8 lib\pylabview\pylabview\readRSRC.py -c -m gen\tmp\m3a2\g2\caller_patched\skl.xml -i gen\tmp\m3a2\g2\caller_patched.vi
```

G2 段（LabVIEW 在场时接在这条后面；三条都要 `SAVED`/无 `SAVE_ERR=0x2`）：

```powershell
cscript //nologo gen\scripts\save_vi.vbs gen\tmp\m3a2\g2\caller_patched.vi
& $py -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\tmp\m3a2\g2\caller_patched.vi -m gen\tmp\m3a2\g2\re\main.xml
& $py -X utf8 tools\vi_call_patch.py verify --extract gen\tmp\m3a2\g2\re --plan gen\tmp\m3a2\g2\plan.json   # 需先把 re\main_* 改名为 skl_*（回提取命名差异）
```

判定：`save_vi.vbs` 输出无 `SAVE_ERR=`/`SAVE2_ERR=`（即 0x2/RPC 未出现）**且** 回提取后 verify `7/7 PASS` ⇒ E3 静态+落盘闭环成立；若 0x2，则记 G2 失败并把 VCTP/TopLevel 差异归档（届时优先怀疑 DTHP 注释/`IndexShift` 与 LabVIEW 期望不一致）。

---

## 8. 风险与限制

1. **DTHP 是手写注释**：本工具按 `IndexShift=4` 规律重算 `Heap TypeID → Consolidated`，若将来遇到 `IndexShift≠4` 的 VI（不同 LV 版本/复杂类型），映射可能错；`verify` 的 `dthp-consistency` 只能查自洽，查不出"与 LabVIEW 内部规则不符"。G2 应至少覆盖一个 `IndexShift≠4` 的样本（例如 `gen/out/Point to Distance on Board.vi` 系 LV23 产物）。
2. **VCTP 追加位置的假设**：新增定义统一追加在 VCTP 末尾、TopLevel 行追加在 TopLevel 末尾。LabVIEW 保存时会重排（`subvi_vilib_rdx` 实测重排），因此**不能依赖 index 稳定**；下游只能按语义（类型签名）消费。
3. **ambiguous_reuse**：caller 里存在多个结构等价类型时取最小 FlatTypeID，属"可能不是作者本意"的情况（selftest 里 WARNING 可见）。若 G2 发现 LabVIEW 因复用导致 Label/绑定异常，改用 `--match-labels`。
4. **只处理单一 iUse 调用点**：`parse_iuse` 取 BDHb 中第一个 `iUse` 节点；一个 caller 调多个子 VI 时需要逐个调用点独立 plan（未来可加 `--iuse-uid`）。多调用点场景目前只能"单点回归"，不能整体重写。
5. **不新增 heap 对象**：端子数不一致（增/删 term）明确拒绝，这是与"任意子 VI 调用"目标之间的最后一段距离；见 `docs/COMPONENTS_SPEC.md` M3-a 描述。
6. **二进制往返只证明"pylabview 可写"**：`readRSRC -c` 的 VITS 告警无害，但不代表 LabVIEW 可加载；`created_*.vi` 未经过 LabVIEW 打开验证。

---

## 9. 复现命令清单

```powershell
$py='gen\tmp\.venv\Scripts\python.exe'
& $py -X utf8 tools\vi_call_patch_selftest.py
& $py -m pytest tests\L0\test_vi_call_patch.py -q
# 三组样例（产物在 gen\tmp\m3a2\rpt\）
& $py -X utf8 tools\vi_call_patch.py plan --caller gen\extract\batch_subvi_vilib --callee-extract gen\extract\batch_subvi_vilib_callee --out gen\tmp\m3a2\rpt\plan_vilib.json
& $py -X utf8 tools\vi_call_patch.py apply --plan gen\tmp\m3a2\rpt\plan_vilib.json --caller gen\extract\batch_subvi_vilib --out gen\tmp\m3a2\rpt\app_vilib --force
& $py -X utf8 tools\vi_call_patch.py verify --extract gen\tmp\m3a2\rpt\app_vilib --plan gen\tmp\m3a2\rpt\plan_vilib.json
```
