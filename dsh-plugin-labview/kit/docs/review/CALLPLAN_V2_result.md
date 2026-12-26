# M3-a3 v2：call-plan 泛化（签名匹配 donor + ≥4 端子 + 支持矩阵）

> 任务：task-31。零 COM、零 VBS、不启动 LabVIEW；`plan` 纯离线，`build` 仍然
> `BLOCKED_LV`（rc=78），不在本任务解除。
> 交付：`gen/scripts/call_plan.py`（v2）、`tools/donor_index.py`（新）、
> `gen/scan/refs/donor_index.json`（构建产物）、`gen/scripts/call_gen.py`（适配）、
> `tests/L0/test_call_plan_v2.py`（新）、`tests/L0/test_call_plan.py`（v1 断言升级）。

## 0. 结论（5 条）

1. **donor 选择改为「类型签名多重集」**：签名 = 每端子 `(类型名, direction)` 排序
   多重集，与 `tools/samples.py::signature_key()` / `components/samples.json`
   逐字节同串；另保留 `(kind, direction)` 粗粒度签名 `signature_kind` 用于
   partial 差异明细。**不再按端子数猜**（D-014）。
2. **≥4 端子在 plan 层已可达**：4 端子 `Point to Distance on Board.vi` 选到
   exact donor（`gen/extract/batch_subvi_const`，pattern=0x28/conId=4805）；
   11 端子 `System Exec.vi` 诚实报 `NEEDS_DONOR`（本仓确实没有 11 端子 donor）。
3. **plan 能力与 build 需要分离**：`plan_ready` / `build_ready` / `call_gen_ready`
   三个布尔 + 分阶段 blocker（`phase=plan|build`）。5 个新/明确码：
   `NEEDS_DONOR`、`NEEDS_CONNECTOR_SAMPLE`（D-016 采样）、
   `NEEDS_FP_CONTROL_SAMPLE`、`UNSUPPORTED_LAYOUT`、`DONOR_PARTIAL`（warning）。
4. **`NUMERIC_ONLY` 改为按 kind 的支持矩阵**（12 kind × plan/donor/fp_sample/build，
   带证据）：只有 `numeric` 的 build=True；其余 kind 的 plan/donor 多数为真，
   但骨架缺 FP 控件样本 → build=False。
5. **v1 字段不改名**（向后兼容），v2 只新增字段；schema 升为 `call_plan/v2`。
   15 个模板普查：1 个可直连（`sub_add_template.vi`），其余空连接器或需要
   采样/骨架扩展 —— 与 M4-a 的 0/6 结论一致。

## 1. 背景：v1 为什么不够

v1（`git show HEAD:gen/scripts/call_plan.py`，去注释约 509 行）的瓶颈有三处：

| 瓶颈 | v1 代码 | 后果 |
|---|---|---|
| donor 表写死端子数 | `DONORS = {1: iuse1, 3: iuse3}` | 5/6/11 端子 callee 只能 `NEEDS_DONOR` |
| 只放数值类型 | `NUMERIC_ONLY = True` → 一律 `UNSUPPORTED_TERMINAL_TYPE` | Python/System Exec 端子（Cluster/Refnum/String/Path）全红 |
| 无槽位映射 | term_map 只按 1 出/1 出 2 入枚举 | 5 端子 callee 的稀疏槽位 `[0,3,8,10,11]` 无法表达 |

证据：`docs/review/M3A3_CALLGEN_result.md`（三个 callee 实测）、
`docs/review/COMP_BD_GAP_result.md`、task-31 描述。

## 2. 签名口径（Lead 裁决 m02785）

- **canonical（跨文件）**：`NumFloat64:input|NumFloat64:input|NumFloat64:output`
  —— 每端子 `(LabVIEW 类型名, direction)` 排序多重集，与
  `components/samples.json::signature` 同串，可逐串对拍。
  实现：`gen/scripts/call_plan.py::signature_canonical()`；
  `tools/donor_index.py` 的 `signature` 字段也用这个串（`--check` 可重生成校验）。
- **kind 口径（粗粒度分桶）**：`numeric:input|numeric:input|numeric:output`
  —— 保留为 `signature_kind`，只用于 `DONOR_PARTIAL` 的差异明细
  （`missing_in_donor` / `extra_in_donor`）与支持矩阵。
- exact 判等用 canonical；partial = 同端子数但 canonical 不等（details 用 kind）。
  D-014 的禁令（不得按端子数推断 Pattern/conId）在代码里体现为：
  donor 的 `pattern` 来自**该 donor 调用点**（`connectorTM` → VCTP Function），
  没有同签名 donor 就只报 `NEEDS_CONNECTOR_SAMPLE`，不猜。

## 3. donor 索引（构建产物，可重生成）

`tools/donor_index.py`（403 行）扫 `gen/scan/refs/**` 与 `gen/extract/**` 中含
`iUse`/`polyIUse` 的提取目录，产出 `gen/scan/refs/donor_index.json`
（schema `donor_index/v1`，约 124 KB）：

| 指标 | 值 |
|---|---|
| donor 数 | 33 |
| 扫描提取目录 | 75 |
| 最大端子数 | 16 |
| 端子数直方图 | 1:3, 3:3, 4:6, 5:1, 8:1, 10:2, 12:11, 16:6 |

每条 donor 记录：`donor_id/donor_dir/main_xml/bdhb_xml/fphb_xml/con_id/
iuse_uid/label/term_count/terms[]`（order/param_idx/kind/type/flat/flags/
direction）/`signature`/`signature_kind`/`call_site{pattern,...}`/`source_vi`。

CLI：裸跑=重写索引；`--json`=打到 stdout；`--check`=与仓内索引比对（漂移 rc=1）；
`--root` 可重复。`tests/L0/test_call_plan_v2.py::test_donor_index_check_no_drift`
保证索引不会悄悄漂移。

**诚实边界**：本仓没有 11 端子 donor（最大 16 端子 donor 的签名与 System Exec
不匹配），所以 `System Exec.vi` 只到 `plan_ready=yes` + `NEEDS_DONOR`。

## 4. call_plan v2 计划 schema（`call_plan/v2`）

保留的 v1 字段（一个不改名）：`callee/connector/terminals/caller/type_import/
link/donor/blocker_codes/call_gen_ready`。

新增字段：

| 字段 | 含义 |
|---|---|
| `signature` | canonical 签名 `{count, items, key}` |
| `signature_kind` | kind 口径签名（分桶/差异用） |
| `donor_fit` | `exact` / `partial` / `none` |
| `donor_candidates` | 同端子数候选（exact 优先；带 `diff`，最多 10 条） |
| `slot_map` | callee 端子 → donor 端子（`donor_param_idx`/`donor_term_order`/`exact_type`） |
| `support` | 每个出现的 kind 一行能力（plan/donor/fp_sample/build + evidence） |
| `capabilities` | 汇总三布尔 + `build_reasons` |
| `plan_ready` / `build_ready` | 分离：plan 能规划 / build 需要的东西齐了 |
| `plan_blocker_codes` / `build_blocker_codes` | 分阶段 blocker 码列表 |
| `donor_index` | 索引来源 `{path, schema, donors, missing}` |

blocker 码（全部带 `phase`）：`NO_TERMINALS`、`MISSING_TYPE`、
`UNSUPPORTED_TERMINAL_TYPE`（未知 kind，plan 阶段就红）、`NEEDS_DONOR`、
`NEEDS_CONNECTOR_SAMPLE`、`NEEDS_FP_CONTROL_SAMPLE`、`UNSUPPORTED_LAYOUT`；
`DONOR_PARTIAL` 只进 `warnings`（不判红，但报告里点名 donor 与差异）。

## 5. 支持矩阵（`call_plan.py matrix` 实测）

```
TERMINAL_SUPPORT_MATRIX=1（plan/donor/fp_sample/build）
  numeric  plan=True  donor=True  fp_sample=True  build=True
  boolean  plan=True  donor=True  fp_sample=False build=False
  string   plan=True  donor=True  fp_sample=False build=False
  path     plan=True  donor=True  fp_sample=False build=False
  refnum   plan=True  donor=True  fp_sample=False build=False
  cluster  plan=True  donor=True  fp_sample=False build=False
  void     plan=True  donor=True  fp_sample=False build=False
  array    plan=True  donor=True  fp_sample=False build=False
  typedef  plan=True  donor=True  fp_sample=False build=False
  picture  plan=True  donor=True  fp_sample=False build=False
  ptr      plan=True  donor=False fp_sample=False build=False
  other    plan=False donor=False fp_sample=False build=False
```

证据行（写在 `KIND_SUPPORT[...]["evidence"]` 里，报告只摘关键）：
- numeric 的 build=True：骨架 `gen/extract/skeleton/skl_FPHb.xml:87/241/394`
  有 3 个 NumFloat64 控件；`prim_gen.py:52`（FLATTYPE）、
  `loop_gen.py:27`/`while_gen.py:33`/`case_gen.py:35` 也是数值隧道。
- boolean donor 证据：`donor_index.json` 的 `iuse3/uid760` 等条目含
  `boolean:input`；但骨架无 Boolean 控件 → fp_sample=False。
- string：`iuse3/uid922`（Trim Whitespace：string:input+string:output+typedef:input）；
  骨架无 String 控件。
- path：`iuse1/uid1012`（Application Directory）为 path:output；
  `gen/extract/batch_file_read` uid 73 有 Path 控件（但不在骨架里）。
- cluster：`iuse1/uid43` 含 cluster:input/cluster:output；
  `gen/scan/refs/case1` uid 527 有 Error Cluster 输入控件（不在骨架里）。
- refnum：`iuse3/uid319` 含 refnum:input/refnum:output。
- typedef/picture：`iuse3/uid455`（Get Method）、`squares/uid329`（Picture to Pixmap）。
- ptr：类型闭包里出现（vilib callee 的 PtrTo），但本仓无 ptr 端子 donor。
- other：`KIND_MAP` 未收录 → 规划层直接红，不冒充成功。

## 6. 实测（5 个 callee，2026-10-22 本机）

| callee | 端子 | 签名（canonical） | donor_fit | plan_ready | build_ready | key blockers |
|---|---|---|---|---|---|---|
| `gen/templates/sub_add_template.vi` | 3 | NumFloat64×3 | exact | yes | **yes** | — |
| vi.lib `Utility/High Resolution Relative Seconds.vi` | 1 | NumFloat64:output | exact | yes | **yes** | — |
| vi.lib `Python/Open Venv Python Session.vi` | 5（槽 0,3,8,10,11） | Cluster/Refnum/String/Path/Cluster | partial | yes | no | NEEDS_CONNECTOR_SAMPLE, NEEDS_FP_CONTROL_SAMPLE×4, UNSUPPORTED_LAYOUT |
| vi.lib `Platform/system.llb/System Exec.vi` | 11（槽 0,1,2,3,5,6,7,8,9,10,11） | Boolean×2/Cluster×2/NumInt32/NumUInt32/Path/String×4 | none | yes | no | NEEDS_DONOR, NEEDS_FP_CONTROL_SAMPLE×4, UNSUPPORTED_LAYOUT |
| `gen/out/Point to Distance on Board.vi` | 4（槽 0..3） | NumInt16×4 | exact | yes | no | UNSUPPORTED_LAYOUT |

关键输出片段：

```
CALL_PLAN=OK (plan_ready=yes build_ready=yes)
CALLEE=sub_add_template.vi source=local terminals=3 slots=3 pattern=0x10 conId=4802
SIGNATURE=NumFloat64:input|NumFloat64:input|NumFloat64:output
DONOR_FIT=exact
DONOR=batch_subvi_call3 uid=205 term_count=3 pattern=0x10 dir=gen/extract/batch_subvi_call3
BLOCKERS=NONE
```

```
CALL_PLAN=BLOCKED (plan_ready=yes build_ready=no)
CALLEE=System Exec.vi source=vilib terminals=11 slots=12 pattern=0x78 conId=4815
SIGNATURE=Boolean:input|Boolean:input|Cluster:input|Cluster:output|NumInt32:output|NumUInt32:input|Path:input|String:input|String:input|String:output|String:output
DONOR_FIT=none
BLOCKERS=NEEDS_DONOR,NEEDS_FP_CONTROL_SAMPLE,UNSUPPORTED_LAYOUT
```

**15 个模板普查**：`gen/templates/*.vi` 里 15 个 VI，只有 `sub_add_template.vi`
`call_gen_ready=yes`；13 个是空连接器（`NO_TERMINALS`），2 个是
`Test-SubVI-Add/Multiply`（2 端子、槽 2/10、Array+NumFloat64 → `NEEDS_DONOR` +
`NEEDS_FP_CONTROL_SAMPLE` + `UNSUPPORTED_LAYOUT`）。

## 7. 能力边界（能 / 不能）

**能（纯离线、本任务已验证）**
- 读任意 callee（本地/vi.lib）的连接器：端子数、稀疏槽位、每端子类型/方向、
  端子名（含中文显示名）、连接器 `(Pattern, conId)`、类型闭包（vi_ir）。
- 按 canonical 签名选 donor；给 exact/partial/none 三档 + 差异明细 + 候选排序。
- 给 `slot_map`（含 `donor_param_idx`，对应 iUse term 的 `paramIdx`）与
  `term_map`（1 出 / 1 出 2 入的旧约定；其他布局不给假 term_map）。
- 按 kind 判定阻塞点，并明确「plan 缺什么 / build 缺什么」。
- 2/4/5/11 端子 plan 均可输出（不因端子数崩）。

**不能（诚实边界）**
- `build` 仍只支持 **1 输出** 或 **1 输出+2 输入** 且全 numeric 的骨架布局
  （`UNSUPPORTED_LAYOUT` 明示）——这是 `call_gen`+`subvi_gen` 的骨架能力，
  不是 plan 的锅。
- 骨架缺 Cluster/Path/Refnum/String/Boolean 等 FP 控件样本
  （`NEEDS_FP_CONTROL_SAMPLE`）→ 需要 D-016 采样。
- 无同签名 donor → `NEEDS_CONNECTOR_SAMPLE`，不按端子数猜 Pattern/conId（D-014）。
- `vi.lib` 递归类型（Error Cluster、PtrTo 等）的 build 期 type_import 仍由
  `subvi_gen.py` 既有实现承担（本任务未改 `subvi_gen.py`）。
- `build` 需 LabVIEW（`BLOCKED_LV`）；本任务未跑 G2。

## 8. 与 `components/samples.json`（D-016）的接口

| samples.json 字段 | 对接口径 |
|---|---|
| `signature` | canonical 串，与 `plan.signature.key` / `donor.signature.key` 逐字节相同 |
| `pattern` / `conId` | 与 donor 的 `call_site.pattern` / `donor.con_id` 同义（整数 conId） |
| `con_num` | 稀疏槽位列表（如 `[0,3,8,10,11]`），对应 `terminals[].slot` |
| `term_order` | 端子名列表（按槽位顺序），对应 `controls[].zh` |
| `sample_vi` / `source` / `verified_at` / `lv_version` | 采样来源与验证状态 |

**已实现的对齐点**：
- `call_plan.signature_canonical()` 与 `tools/samples.py::signature_key()` 同串；
  `tests/L0/test_call_plan_v2.py::test_samples_json_signature_alignment` 直接
  读 `components/samples.json` 逐条对拍（当前 2 条都通过）。
- donor 索引的 `signature` 也用同串，`tools/donor_index.py --check` 保证
  `donor_index.json` 与「类型名:方向」口径一致。

**G2 后的闭环**（采样 → 知识 → plan 绿）：
1. GUI 采样 `gen/templates/sample_<id>.vi`（按 `docs/G2_SAMPLING_WORKSHEET_zh.md`）；
2. `readRSRC -x` 提取到 `gen/extract/sample_<id>/`；
3. `python tools/donor_index.py`（重建索引，新增 donor 条目）→ `--check` 通过；
4. `python gen/scripts/call_plan.py plan --callee <callee> --json`：
   `NEEDS_CONNECTOR_SAMPLE` / `NEEDS_FP_CONTROL_SAMPLE` 应消失；
5. `sample_vi`/`pattern`/`conId`/`con_num` 登记进 `components/samples.json`；
6. 仍会剩 `UNSUPPORTED_LAYOUT`（骨架布局能力）——那是 M3 后续（多 out/多 in 骨架）。

## 9. G2 后一条验证命令

```
gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py plan --callee "C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Python\Open Venv Python Session.vi" --vilib --strict
```

期望：rc=0（当前 rc=3），且输出不再含 `NEEDS_CONNECTOR_SAMPLE` /
`NEEDS_FP_CONTROL_SAMPLE`；若仍含 `UNSUPPORTED_LAYOUT` 属正常（骨架布局限制）。

## 10. 复现命令与门禁

```
# 1) 重建 donor 索引并校验（构建产物，可重生成）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py --check     # rc=0

# 2) 支持矩阵
gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py matrix

# 3) 三个关键 callee 的 plan（无 LabVIEW 也能跑）
gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py plan --callee gen\templates\sub_add_template.vi
gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py plan --callee "C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Utility\High Resolution Relative Seconds.vi" --vilib
gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py plan --callee "C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Python\Open Venv Python Session.vi" --vilib

# 4) 契约测试
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_call_plan.py tests\L0\test_call_plan_v2.py -q

# 5) 全量门禁（2026-10-22 实测）
uvx ruff check .                                  # All checks passed!
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest -q   # 619 passed, 2 skipped
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\compileall_check.py  # COMPILE_CHECK=PASS files=151 fails=0 broken=6（既有 .vbs）
```

## 11. 风险与遗留

1. **donor 的签名来自调用点（connectorTM→VCTP），不是 callee 连接器**：
   两者在正常 VI 里一致（生成器写回后由 LV 或 pylabview 规范化）；若历史
   donor 的调用点与 callee 连接器漂移，exact 可能选到“看起来匹配但实际不一致”
   的 donor —— G2 需用 `vi_call_patch.py verify` 的 `call-site-terminal-types`
   再验一遍。
2. **`signature` 用类型名精确匹配**：TypeDef/枚举/簇名不同的等价类型不会判
   exact（这是 D-014 想要的方向：连接器图案取决于精确类型组合），但会表现成
   `NEEDS_CONNECTOR_SAMPLE`，需要采样而不是猜。
3. **`UNSUPPORTED_LAYOUT` 是 build 的主要剩余瓶颈**：call_gen 的骨架只有
   `skeleton`（3 数值端子）与 `sub_add_template`（3 数值端子），多 out/多 in
   的骨架尚未做（`docs/review/SUBVI_GEN_NTERM_AUDIT.md` 记录过同向问题）。
4. **`build` 未在 G2 重新跑**：本任务只做离线 plan；`build` 的 BLOCKED_LV
   语义与 v1 相同（rc=78）。
5. **`call_gen.build()` 的 donor staging**：当 donor 是 `gen/extract/*`（`skl.*`
   命名）时会先复制到 `gen/tmp/<name>_donor/` 并改名为 `main.*`（`sg.build`
   只认 `main.xml`/`main_BDHb.xml`）；这是 G2 才走到的路径，未真机验证。

## 12. 变更清单（路径:行级）

| 文件 | 变更 |
|---|---|
| `gen/scripts/call_plan.py` | 509→940 行；新增 `signature_canonical`/`signature_kind`/`slot_map`/`support`/分阶段 blocker/`matrix` 子命令/donor 索引加载（`LVIBE_DONOR_INDEX` 可覆盖） |
| `gen/scripts/call_gen.py` | 163→277 行；删 `DONORS`/`IUSE*`/`DONOR_UID` 写死表；`_donor_for` 改读 `plan.donor.extract_dir`；新增 `_stage_donor`（skl.*→main.* staging）；`plan/build` 透传 `--donor-index/--no-donor-index` |
| `tools/donor_index.py` | 新增 403 行（扫描/索引/`--check`/确定性排序） |
| `gen/scan/refs/donor_index.json` | 新增构建产物（33 donors/75 extracts，schema `donor_index/v1`） |
| `tests/L0/test_call_plan_v2.py` | 新增 277 行，15 例（schema/签名/采样对齐 3 档 fit/候选排序/slot_map/4 端子/11 端子/支持矩阵/blocker 分阶段/控件名/索引无漂移/确定性/无索引即阻断） |
| `tests/L0/test_call_plan.py` | v1 断言升级到 v2（schema、donor 名/uid、blocker 码、donor 表覆盖） |
