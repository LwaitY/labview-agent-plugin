# COMP_FAB 结果：M4-a 六个 P0 组件的离线制造能力判定（task-24）

> **结论三行**
> 1. **0/6 可在当前仓库离线造出**：六个 P0 组件的端子类型组合**一个都没有**对应连接器采样，且 Error Cluster 输出、Timestamp 输入的前面板对象在仓库里没有任何样本 —— 按 D-006/D-014 的"不许猜"规则，全部判 `needs_gui_sample`，不造假候选件。
> 2. **但离线装配管线本身是通的**：用合成 spec（3 端子全 NumFloat64、复用 `gen/extract/sub_add_template`）已离线造出 4162 B 的候选 VI，`vi_ir` 自检 3 端子/方向/cons=3 全对，golden sha256 两次构建一致；`tools/comp_fab.py build` 是"采样一到位就能自动出候选件"的成品工具。
> 3. **G2 只需建 5 张采样 VI 即可解锁全部 6 个 P0**（`python.exec_capture` 与 `python.exec_json` 端子签名完全相同，共用一张）。§5 给了逐张的控件类型/方向/槽位/命名/保存路径/提取命令，可直接照做。

## 目录

- [0 摘要](#0-摘要)
- [1 方法与判定规则](#1-方法与判定规则)
- [2 类型能力矩阵（7 类 × 4 能力）](#2-类型能力矩阵7-类--4-能力)
- [3 逐组件判定（6 个 P0）](#3-逐组件判定6-个-p0)
- [4 离线装配能力：已用合成组件证明](#4-离线装配能力已用合成组件证明)
- [5 G2 采样清单（可直接照做）](#5-g2-采样清单可直接照做)
- [6 交付物与验收](#6-交付物与验收)
- [7 边界与风险](#7-边界与风险)
- [8 复现命令](#8-复现命令)

---

## 0 摘要

| 组件 | 端子数 | 判定 | 缺什么（封锁码） | 解锁方式 |
|---|---|---|---|---|
| `util.wait_ms` | 3（I32 in / Err in / Err out） | needs_gui_sample | `NO_COMBO_SAMPLE`、`NO_FP_SAMPLE`(Err out) | 采样 `sample_util_wait_ms.vi` |
| `file.write_text` | 4（Path in / String in / Err in / Err out） | needs_gui_sample | `NO_COMBO_SAMPLE`、`NO_FP_SAMPLE`(Err out) | 采样 `sample_file_write_text.vi` |
| `file.read_text` | 4（Path in / String out / Err in / Err out） | needs_gui_sample | `NO_COMBO_SAMPLE`、`NO_FP_SAMPLE`(Err out) | 采样 `sample_file_read_text.vi` |
| `util.elapsed_ms` | 4（Timestamp in / I32 out / Err in / Err out） | needs_gui_sample | `NO_COMBO_SAMPLE`、`NO_FP_SAMPLE`(Timestamp in、Err out) | 采样 `sample_util_elapsed_ms.vi` |
| `python.exec_capture` | 5（String in / String out / I32 out / Err in / Err out） | needs_gui_sample | `NO_COMBO_SAMPLE`、`NO_FP_SAMPLE`(Err out) | 采样 `sample_python_exec_capture.vi` |
| `python.exec_json` | 5（同 exec_capture） | needs_gui_sample | 同上 | **与 exec_capture 共用**那张采样 VI |

- 当前离线可用的连接器组合采样只有 **5 种**（见 §2.3），P0 组件的 5 种签名（含 3/4/4/4/5 端子）**没有一种命中**。
- 关键数字：`COMP_FAB=0/6 BUILT, 6 BLOCKED`（rc=3）；类型矩阵 7 类 × 4 能力中 `fp_construct` 全 0/7；前面板对象样本 **6/7 类**有至少一个方向（**缺 Timestamp 全部、Error Cluster 的输出方向**）。
- 候选件**未写成任何 P0 文件**（`components\candidates\` 未被创建），registry 与 `components\vi\` 全程只读（自测断言）。

## 1 方法与判定规则

### 1.1 一个组件"能离线造"必须同时满足四件事

1. **前面板对象（FP）可复用**：离线不能新建 `fPDCO`/`ddoList`/`conNum`（`gen\scripts\` 全仓无这类写入代码；M3-a1 也只能移植连接器，见 `gen\scripts\prim_gen.py:294` 的 `build(skeleton=...)` 复用已有骨架 FP）→ 每类类型+方向必须能在仓库已有提取件里找到同类型的**控件（control）或指示器（indicator）**样本。
2. **类型定义可声明**（`terminal_declare`）：VCTP 里能写出该类型的 TypeDesc（6/7 类可以；Timestamp 全仓无样本亦无定义，见 §2）。
3. **连接器可复制**（`connector_copy`）：存在一个"每端子 Type+方向完全相同"的 GUI 采样连接器，直接把 `(Pattern, conId)` 成对抄过来。**D-014 明令禁止按端子数推断**：实证反例 `3 端子` 既有 `(0x10, 4802)`（全 NumFloat64）也有 `(0x19, 4803)`（Complex+UInt8→String），`1 槽=(0x0,4800)`、`4 端子=(0x28,4805)`、`12 槽=(0x78,4815)`（`docs\DECISIONS.md:98-103`）。
4. **装配可行**：`comp_fab build` 复制同组合 donor 提取目录 → 改 VI 名 → 离线 `pylabview -c` 出 `.vi` → `vi_ir` 自检端子数/方向/`cons>0`。

任一不满足 → `status=needs_gui_sample`，`build` 返回 rc=3 且不写任何文件（**不许为了"造出来"降级类型**，这是任务明确要求）。

### 1.2 证据来源

- `components\registry.json`（14 个组件，其中 P0 6 个）。
- 提取件：`gen\extract\*`（73 个含 FP 对象的提取目录）+ `gen\scan\refs\*`（GUI 参考 VI：case1、distcallee、iuse1、iuse3、squares）。
- 类型/连接器解析：`tools\vi_ir.py`（`connector`/`types`）与 `lib\pylabview` 的 `-x` 提取。
- 结论数字全部来自 `tools\comp_fab.py probe --p0 --json` / `matrix --json` 的确定性输出（同一输入两次运行字节一致，自测断言 `deterministic`）。

## 2 类型能力矩阵（7 类 × 4 能力）

`fp_construct` = 能否离线新建该类型 FP 对象；`fp_sample` = 仓库是否已有该类型+方向的 GUI 样本；`tunnel` = 生成器是否已有该类型的隧道/节点代码；`terminal_declare` = VCTP 类型定义可写；`connector_copy` = 是否存在含该端子的连接器组合采样。

| 类型 | fp_construct | fp_sample | tunnel | terminal_declare | connector_copy |
|---|---|---|---|---|---|
| `I32`（NumInt32） | ✗ | ✓（ctrl `batch_disable` uid 214/240「X/Y」；ind uid 97「结果」） | ✗ | ✓ | ✗ |
| `NumFloat64` | ✗ | ✓（`backport_19_rdx` uid 60/87；`add` uid 307） | ✓（`loop_gen.py:27`、`while_gen.py:33`、`case_gen.py:35`、`prim_gen.py:52`） | ✓ | ✓（3 种） |
| `String` | ✗ | ✓（ctrl `case1` uid 775；ind `batch_file_read` uid 782） | ✗ | ✓ | ✗ |
| `Path` | ✗ | ✓（ctrl `batch_file_read` uid 73、`batch_file_write` uid 218） | ✗ | ✓ | ✗ |
| `Error Cluster` | ✗ | ✓ 仅**输入**方向（ctrl `case1` uid 527）；**输出方向无样本** | ✗ | ✓ | ✗ |
| `Timestamp` | ✗ | **✗（全仓 0 个样本）** | ✗ | ✗ | ✗ |
| `Boolean` | ✗ | ✓（ctrl `case1` uid 254；ind `batch_file_write` uid 243） | ✓（`case_gen.py:35`、`prim_gen.py:52`） | ✓ | ✗ |

**读法（重要）**：`terminal_declare ✓` 只代表"连接器函数类型的子项能指向该类型定义"，**不代表端子能落地** —— 端子在前面板必须有对应对象，且连接器的 `Pattern/conId` 必须来自同组合采样。所以除 NumFloat64 外，其余 6 类的 `connector_copy` 全是 ✗。

### 2.3 仓库现有 5 种连接器组合采样（`comp_fab` 扫到的全部）

| # | 端子组合（方向） | 采样来源 | 连接器 `(Pattern, conId)` | 槽位/已接 |
|---|---|---|---|---|
| 1 | `NumFloat64 out + Array in` | `gen\extract\add` | `(0x78, 4815)` | 12 槽 / 2 已接（**降级样本**：12 槽图案，端子只占 2 个） |
| 2 | `NumFloat64 out + NumFloat64 in + NumFloat64 in` | `gen\extract\sub_add_template`、`batch_subvi_call3_callee` | `(0x10, 4802)` | 3 / 3 |
| 3 | `NumFloat64 out`（单端子） | `gen\extract\batch_subvi_vilib_callee` | `(0x0, 4800)` | 1 / 1 |
| 4 | `NumInt16 out ×2 + NumInt16 in ×2` | `gen\scan\refs\distcallee` | `(0x28, 4805)` | 4 / 4 |
| 5 | `TypeDef out + NumUInt32 in + NumInt16 in ×2 + TypeDef in` | `gen\scan\refs\squares` | `(0x78, 4815)` | 12 槽 / 5 已接（**降级样本**） |

→ 与 P0 的 5 种签名**无一命中**；且 P0 需要的终端类型（I32/String/Path/Error Cluster/Timestamp）在当前组合采样里几乎不出现。

> 另一条由 #1/#5 暴露的隐患：`gen\extract\add` 与 `gen\scan\refs\squares` 的"组合采样"是**大图案多槽**（12 槽只接几格）。`comp_fab` 只按"端子组合签名"找 donor，若拿这种 donor 去装 2 端子组件，`vi_ir` 自检的 `terminal_count` 会对不上（12 ≠ 2）而判红。所以 §5 的采样要求"**最小标准图案**"，避免把降级样本带进组件库。

## 3 逐组件判定（6 个 P0）

### 3.1 端子级判定（`probe --p0` 原文摘要）

- **`util.wait_ms`**（3）：`ms` I32 in → `NumInt32`；`error in` ErrCluster in；`error out` ErrCluster out —— 后者的 `NO_FP_SAMPLE`："仓库内没有任何 GUI 采样的 ErrorCluster 输出 前面板对象"；三者全 `NO_COMBO_SAMPLE`（签名 `(NumInt32 in, ErrCluster in, ErrCluster out)`）。
- **`file.write_text`**（4）：`path` Path in、`text` String in、`error in`、`error out` → 4 端子签名无采样 + Err out 无 FP 样本。
- **`file.read_text`**（4）：`path` Path in、`text` String out、`error in`、`error out` → 同上（String 指示器本身有样本 `batch_file_read` uid 782，**不构成阻塞**，阻塞在组合与 Err out）。
- **`util.elapsed_ms`**（4）：`t0` Timestamp in（`NO_FP_SAMPLE` + `terminal_declare=False`，**双重阻塞**）、`elapsed_ms` I32 out、`error in`、`error out`。
- **`python.exec_capture` / `python.exec_json`**（5）：`command` String in、`stdout|json` String out、`exit_code` I32 out、`error in`、`error out` → 5 端子签名无采样 + Err out 无 FP 样本。

### 3.2 两条根因（都不是"生成器写不出来"，而是"输入知识不够"）

1. **D-014 生效**：连接器 `(Pattern, conId)` 与端子类型布局强相关，禁止按端子数查表 → P0 的 5 种组合都没有 GUI 采样，**必须新采**。
2. **FP 对象不能离线新建**：`gen\scripts\` 无 `fPDCO`/`ddoList`/`conNum` 写入代码（硬规则见 `tools\comp_fab.py:12-14`），因此 Timestamp 输入控件、Error Cluster 输出指示器这两类对象在仓库里根本不存在，连"复用骨架"都无骨架可复用。

> 附带发现（可直接给 M4 排期）：`Timestamp` 是**整个类型矩阵里唯一 4 项全 ✗ 的类型**（无样本、无类型定义、无隧道代码、无组合采样）；`util.elapsed_ms` 若不想被 Timestamp 卡住，可在 G2 采样时顺带确认"用 I32 毫秒时间戳替代 Timestamp 端子"是否可接受（属产品决策，不在本任务范围）。

## 4 离线装配能力：已用合成组件证明

> 目的：把"采样到位后能自动出候选件"这条链路先证明掉，避免"等 G2 再说"。

合成 spec（3 端子全 NumFloat64，复用 donor `gen\extract\sub_add_template`）：

```
CANDIDATE=selftest.three_numeric dir=...\gen\tmp\comp_fab_selftest\selftest.three_numeric
  SELFCHECK terminal_count           ok=True expected=3 actual=3
  SELFCHECK terminal:result          ok=True expected={'type':'NumFloat64','direction':'output'} actual=同
  SELFCHECK terminal:in_b            ok=True expected={'type':'NumFloat64','direction':'input'}  actual=同
  SELFCHECK terminal:in_a            ok=True expected={'type':'NumFloat64','direction':'input'}  actual=同
  SELFCHECK connector_non_empty      ok=True expected=cons_total>0 actual=3
COMP_FAB=1/1 BUILT
```

- 产物：`selftest.three_numeric.vi` **4162 B** + `candidate.json`（7000 B）+ `src/`（11 个提取件）；
- `candidate.json` 固定为 `status="candidate"`、`verified=false`、`needs="G2"`、`source_registry_sha`、`golden_sha256`（与 `.vi` 字节一致）、`connector_source.donor`（真实存在的 donor 目录）、`self_check.ok=true`；
- 两次构建 golden sha256 相同（确定性）；
- 负向：`build --id util.wait_ms` → rc=3 且**不创建目录**；未知 id → rc=2；`--out components\vi\...` → rc=2 且报"禁止写 components/vi/**"。

**能力边界（务必如实转述）**：
- 候选件 = **FP 对象 + 连接器 + 空 BD**，**没有行为逻辑**（`comp_fab` 只复制 donor 的 FP/连接器，不生成 BD）。组件的真实功能仍需后续用 `prim_gen`/`subvi_gen` 填 BD —— 这与 `components\registry.json` 里 `verified` 的语义一致：`fp+connector` 造出来只是 `candidate`，必须 G2 加载/运行/回归后才能 `verified=true`（D-010 双门禁亦要求 `golden` 非空）。
- 候选件的**控件名/标签来自 donor**。因此 §5 的采样清单要求"控件名直接写组件端子名"，这样 `comp_fab` 复制 donor 后名字天然正确，省掉一次离线重命名。

## 5 G2 采样清单（可直接照做）

### 5.1 必须新建的 5 张采样 VI

统一规则（每张都适用）：

- **控件名 = 组件端子名**（见下表 `name` 列，一字不差，含空格；连接器槽位从 0 开始按 `slot` 列从左到右）。
- 类型/方向按 `gui_control` 列建；**指示器用"显示控件"、输入用"输入控件"**（Error Cluster 输入用标准 Error In 控件；Error Out 指示器可直接从 `gen\scan\refs\case1` 复制 `错误` 控件的结构，别手搓簇）。
- 全部控件都要"显示为图标/连接器端子"（右键控件 → 显示为图标），连接器图案选**在 LabVIEW 里能容纳该端子数的最小标准图案**（3 端子→3 格图案；4 端子→4 格或 `4x2x2x4` 满格；5 端子→**LabVIEW 标准图案里没有 5 格**，请自定义并**记下实际给出的 `(Pattern, conId)`**）。
  - 说明：`components\registry.json` 里 P0 组件登记的 `connector: "4x2x2x4"` 是**容量声明**（12 槽上限），`comp_fab` 实际以 donor 的 `(Pattern, conId)` 为准；若采样时 LabVIEW 给的是 3/4 格图案，**建议顺手把 registry 的 `connector` 字段同步成实际图案名**，避免契约漂移（这属 G2 的 registry 维护动作，不在本任务写作用域内）。
- 保存路径 = `gen\templates\<sample_vi>`；BD 可为空（只要 FP 与连接器齐套），但**不要**放未连线控件以外的逻辑。
- 保存后立刻提取：`python -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\<sample_vi> -m gen\extract\<sample_dir>\<sample_dir>.xml`（`<sample_dir>` = 文件名去 `.vi`）。

| # | 采样 VI | 端子 layout（slot: name / type / dir） | 连接器 |
|---|---|---|---|
| 1 | `sample_util_wait_ms.vi` | 0: `ms` / I32 / input（数值输入控件）<br>1: `error in` / Error Cluster / input<br>2: `error out` / Error Cluster / output（错误输出指示器） | 3 端子 |
| 2 | `sample_file_write_text.vi` | 0: `path` / Path / input<br>1: `text` / String / input<br>2: `error in` / Error Cluster / input<br>3: `error out` / Error Cluster / output | 4 端子 |
| 3 | `sample_file_read_text.vi` | 0: `path` / Path / input<br>1: `text` / String / output（字符串显示控件）<br>2: `error in` / Error Cluster / input<br>3: `error out` / Error Cluster / output | 4 端子 |
| 4 | `sample_util_elapsed_ms.vi` | 0: `t0` / Timestamp / input<br>1: `elapsed_ms` / I32 / output<br>2: `error in` / Error Cluster / input<br>3: `error out` / Error Cluster / output | 4 端子 |
| 5 | `sample_python_exec_capture.vi`（**exec_json 共用**） | 0: `command` / String / input<br>1: `stdout`（exec_json 的端子名是 `json`，见下注）/ String / output<br>2: `exit_code` / I32 / output<br>3: `error in` / Error Cluster / input<br>4: `error out` / Error Cluster / output | 5 端子 |

> 注：`exec_json` 的端子名是 `command/json/exit_code/error in/error out`，与 `exec_capture` 仅第 2 槽控件名不同、**类型/方向完全相同**。两种做法二选一：(a) 建 `sample_python_exec_capture.vi`，`exec_json` 直接复用（端子名会对不上，需在 registry/生成层接受别名）；(b) 建两张（多花 1 分钟）。**建议 (b)**，命名成本低于后续别名维护。

### 5.2 采样后的离线流程（每张都要跑，全部离线）

```powershell
# 1) 提取采样 VI（pylabview，纯 Python，无 COM）
gen\tmp\.venv\Scripts\python.exe -X utf8 lib\pylabview\pylabview\readRSRC.py -x `
    -i gen\templates\sample_util_wait_ms.vi -m gen\extract\sample_util_wait_ms\sample_util_wait_ms.xml
# 2) 复判（期望 status=offline_fabricable）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id util.wait_ms
# 3) 造候选件（只写 components\candidates\<id>\）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --id util.wait_ms
```

### 5.3 采样完成后的预期

- `comp_fab probe --p0` 应从 `needs_gui_sample` 变为 `offline_fabricable`（6/6，前提是 5 张 VI 都按 §5.1 建对；`exec_json` 走 (b) 则 6 张）；
- `comp_fab build --p0` 应输出 `COMP_FAB=6/6 BUILT`，在 `components\candidates\<id>\` 生成 6 个候选 VI（仍是 `verified=false`）；
- 之后才轮到 **G2 门禁**：LabVIEW 加载候选 → 无 broken → 填 BD 逻辑 → 回提取 → golden snapshot → `verified=true`（D-010）。

## 6 交付物与验收

| 交付物 | 说明 |
|---|---|
| `tools\comp_fab.py`（675 行） | `probe`（逐端子判定 + `sampling_spec`）/ `matrix`（7 类 × 4 能力）/ `build`（同组合 donor → 候选件 + 自检）；退出码 0/2/3/4/5；`--json` 全部确定性；守卫：候选件只能写 `components\candidates` 或 `gen\tmp`，禁写 `components\vi\**`，不改 registry |
| `tools\comp_fab_selftest.py`（209 行） | **156/156 PASS**（rc=0）：probe/matrix 契约、证据路径真实存在、合成件装配、P0 阻断 rc=3、未知 id rc=2、禁写守卫、registry/components\vi 只读、重建确定性 |
| `tests\L0\test_comp_fab.py`（~340 行） | **23 passed**：6 个 P0 **各自一例**（`test_each_p0_component_needs_gui_sample`）+ candidate.json schema + `vi_ir` 自检 + 未知 id rc=2 + 禁写守卫 + registry/components\vi 只读 + 自测脚本全绿 |
| `docs\review\COMP_FAB_result.md` | 本文档 |

验收命令与结果：

```text
python -X utf8 tools\comp_fab_selftest.py      → COMP_FAB_SELFTEST=PASS 156/156   (rc=0)
python -m pytest tests/L0/test_comp_fab.py -q  → 23 passed
ruff check tools\comp_fab.py tools\comp_fab_selftest.py tests\L0\test_comp_fab.py → All checks passed!
python -X utf8 tools\compileall_check.py       → COMPILE_CHECK=PASS files=137 fails=0 broken=6（6 个均为既有 .vbs 编码问题）
python -m pytest -q（全量）                     → 458 passed, 2 skipped（跳过的是 L2 需 LabVIEW 的用例）
```

**只读性**：`components\registry.json` sha256 前后一致；`components\vi\` 文件列表前后一致；未创建 `components\candidates\`（P0 全被阻断，无候选件可写）。

## 7 边界与风险

| # | 风险 / 边界 | 影响 | 缓解 |
|---|---|---|---|
| R1 | 候选件只有 FP + 连接器，**没有 BD 行为** | 不能直接当"可用组件" | 后续用 `prim_gen`/`subvi_gen` 填 BD；`verified=false` 保证不会被误用（D-010 门禁） |
| R2 | `Pattern/conId` 只对"已采样组合"有效 | 端子类型稍变就得重采 | D-014 已是唯一允许做法；采样清单要求控件名=端子名，降低返工 |
| R3 | 5 端子图案无官方标准格 | 采样时 LabVIEW 可能给自定义 Pattern（历史上 `0x19/4803` 这类非直觉值存在） | 采样后**原样抄** `(Pattern, conId)`，绝不按数推断 |
| R4 | `Timestamp` 全矩阵 4 项 ✗ | `util.elapsed_ms` 采样成本最高（需新建 Timestamp 控件 + 该类型全仓无先例） | 采样时一并确认 Timer 控件（`Get Date/Time In Seconds` 的 Timestamp 输出）用法；必要时与 Lead 确认能否用 I32 毫秒替代（产品决策） |
| R5 | Error Cluster 输出指示器无样本 | 5 个组件的 `error out` 都依赖它 | 采样时从 `gen\scan\refs\case1` 复制 `错误` 控件结构后改为指示器 |
| R6 | `comp_fab` 不校验 BD/运行 | 造出的候选可能加载即 broken（连接器对但 BD 空仍是合法 VI，风险主要在后续填 BD） | 属 G2 门禁范围；本任务只对"文件级结构自洽"负责 |

## 8 复现命令

```powershell
# 判定（每组件逐端子理由 + sampling_spec）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --p0
# 类型能力矩阵
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py matrix
# 机器可读（确定性 JSON）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --p0 --json > gen\tmp\comp_fab_p0.json
# 合成件装配演示（不写 components\candidates）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --spec gen\tmp\spec_example.json --out gen\tmp\cand_demo
# 全量自测
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab_selftest.py
```
