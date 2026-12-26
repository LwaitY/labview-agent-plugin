# task-38：M4-a1 registry 补齐 5 个 North Star 组件

> 目标：把 North Star 链路里 `plan_validate` 报的 `MISSING_COMPONENT` 归零（缺口数据补齐），
> 但**不放宽 schema**——`bd_path` / `signature` / 端子 `name_zh` 先落在本报告的契约表与
> `tests/L0/test_registry_northstar.py` 的数据驱动断言里，schema v2 留给 D-017。
>
> 约束：零 COM / 零 VBS / 零网络；只写 `components/registry.json`、
> `tests/L0/test_registry_northstar.py`、本报告；不 git add/commit。

## 0. 结论（先看这 5 条）

1. **5 条组件已入 registry**（14 → 19 条），`schema_version` 仍为 1、既有 14 条一字未改；
   `components.py list` 显示 19 条、新 5 条均为 `vi=MISSING`（D-010 门禁 blocked，符合预期）。
2. **`plan_validate` 的 `MISSING_COMPONENT` 归零**：同一份 `gen/tmp/plan_demo.json`，
   补 registry 前 `blocked_reasons` 有 3 条 `MISSING_COMPONENT`（`visa.measure` /
   `parse.float_list` / `stats.mean`），补后为 0 条，降级为 `NOT_VERIFIED: <id>`；
   `ok=true`、`exit_code=0`、`blocked_justified=true`、`issues=0`、`warnings=3` 全部不变
   ⇒ 计划仍被判"合法但 blocked"，只是阻塞理由从"registry 没有"变成"还没造/没验证"。
3. **bd_path 判定**：`vi_lib_direct` 2 个（`visa.measure`、`stats.mean`）、`NEW_PRIM` 2 个
   （`parse.float_list`、`assert.compare`）、`HANDMADE` 1 个（`string.compare`）。
   没有任何一个能"今天离线造出真实组件"，因为 5 个签名在 `components/samples.json` 里
   都没有同签名连接器采样（D-014/D-016），且 `components/vi/**` 仍为空。
4. **契约测试 39 passed / 4 skipped**（4 个 skip 全是 `tools/samples.py` 的 TYPE_MAP 口径
   未对齐：`DBL` 未映射、`Dbl Array` 映射成裸 `Array` 而非 `Array<NumFloat64>`，见 §6）；
   `ruff check tests/L0/test_registry_northstar.py` = All checks passed。
5. **真实瓶颈不是 registry 数据**：North Star 链的第一瓶颈是 `visa.measure` 的
   「VISA 会话时序 + N 次循环 + 数组累积」，其次是 N 端子 vi.lib 调用的装配与
   Boolean/Array/String 端子的生成能力（§4/§6）。

## 1. 交付物

| 文件 | 状态 | 说明 |
|---|---|---|
| `components/registry.json` | M（+5 条） | 新增 `visa.measure`/`parse.float_list`/`stats.mean`/`assert.compare`/`string.compare` |
| `tests/L0/test_registry_northstar.py` | A | 数据驱动契约测试（39 passed / 4 skipped，ruff 干净） |
| `docs/review/REGISTRY_NORTHSTAR_result.md` | A | 本报告（契约表 + bd_path 证据 + 前后对比 + D-017 输入） |
| `docs/G2_SAMPLING_WORKSHEET_zh.md` | M | **Lead 授权重跑生成器**（`tools/sampling_worksheet.py`，registry sha256 变化导致原文档漂移）；该文档覆盖 **P0 集合（6 张）**，不含本次新增 5 条，见下方映射口径 |
| `tests/L0/test_sampling_worksheet.py` | M | **Lead 授权**：写死页数断言改数据驱动（`len(P0_IDS)`），22 passed、ruff 干净 |

**采样工单页数 vs registry 19 条的映射口径**：生成器 `tools/sampling_worksheet.py` 只覆盖
`tools/comp_fab.py::P0_IDS`（当前 6 个 P0 组件：util.wait_ms / file.write_text / file.read_text /
util.elapsed_ms / python.exec_capture / python.exec_json），因此文档仍是 **6 页**；
本次新增 5 条（visa.measure 等）是 **P1**，不在工单里。它们要进工单的前置条件：
①`comp_fab` 的 P0 集合或其他采样清单显式纳入；②每个新签名在 `components/samples.json` 里
有同签名采样（D-014/D-016）。所以"19 条 registry ↔ 6 页工单"不矛盾，是覆盖范围不同。

`bd_path` / `signature` / 端子 `name_zh` **没有写进** `registry.json`：
`gen/scripts/components.py` 的 JSON Schema 当前 `additionalProperties: false`，加字段会让
`load_registry` 直接报错——这也是 D-017 要解决的问题。

## 2. 契约表（registry 事实；顺序即 registry 内端子顺序）

| id | 分类 | 端子（name / dir / schema 类型） | 必填 | 默认值 | bd_path | 规范签名（vi_ir kind） |
|---|---|---|---|---|---|---|
| `visa.measure` | visa | session VISA Refnum in；count I32 in；interval_ms I32 in；samples Dbl Array out；error in Cluster in；error out Cluster out | session, count | interval_ms=0 | `vi_lib_direct` | `Array<NumFloat64>:output\|ErrorCluster:input\|ErrorCluster:output\|NumInt32:input\|NumInt32:input\|Refnum:input` |
| `parse.float_list` | net | text String in；delimiter String in；values Dbl Array out；error in/out Cluster | text | delimiter="," | `NEW_PRIM` | `Array<NumFloat64>:output\|ErrorCluster:input\|ErrorCluster:output\|String:input\|String:input` |
| `stats.mean` | util | values Dbl Array in；mean DBL out；error in/out Cluster | values | — | `vi_lib_direct` | `Array<NumFloat64>:input\|ErrorCluster:input\|ErrorCluster:output\|NumFloat64:output` |
| `assert.compare` | util | actual DBL in；expected DBL in；tolerance DBL in；pass Bool out；error in/out Cluster | actual, expected | tolerance=1e-6 | `NEW_PRIM` | `Boolean:output\|ErrorCluster:input\|ErrorCluster:output\|NumFloat64:input\|NumFloat64:input\|NumFloat64:input` |
| `string.compare` | util | text String in；expected String in；case_sensitive Bool in；equal Bool out；error in/out Cluster | text, expected | case_sensitive=true | `HANDMADE` | `Boolean:input\|Boolean:output\|ErrorCluster:input\|ErrorCluster:output\|String:input\|String:input` |

分类的**临时映射**（Lead 裁决 m03018）：`visa.measure`→`visa`、`parse.float_list`→`net`、
`stats.mean`/`assert.compare`/`string.compare`→`util`。原因：`gen/scripts/components.py:60`
的 `CATEGORIES` 白名单只有 util/file/python/visa/net/daqmx/string/array/struct/timing/error，
且 `tests/L0/test_components.py:73` 断言 `components/vi/<category>` 目录必须存在——
本波不建目录、不改白名单。语义分类（parse/stats/assert/string 独立目录）进 **D-017**。

## 3. 三列类型映射真值表（schema 名 ↔ LabVIEW 类型名 ↔ vi_ir kind）

| registry `type` | LabVIEW 侧类型名（前面板对象/表示法） | vi_ir kind（`vi_ir --types`） | 备注 |
|---|---|---|---|
| `I32` | 数值（I32） | `NumInt32` | `tools/samples.py:86` |
| `U32` | 数值（U32） | `NumUInt32` | `samples.py:87` |
| `U16` | 数值（U16） | `NumUInt16` | `samples.py:88` |
| `DBL` | 数值（DBL/双精度） | `NumFloat64` | **`samples.py:85-99` 目前缺 `"DBL"` 映射**（见 §6） |
| `Bool` | 布尔 | `Boolean` | `samples.py:92`；`Boolean` 别名也映射到 `Boolean` |
| `String` | 字符串 | `String` | `samples.py:90` |
| `Path` | 路径 | `Path` | `samples.py:91` |
| `Dbl Array` | 双精度一维数组 | `Array<NumFloat64>` | **已统一**（wave-9 / task-41；D-017） |
| `VISA Refnum` | VISA 会话句柄（Refnum） | `Refnum` | `samples.py:95` |
| `Error Cluster` | 错误簇 | `ErrorCluster` | `samples.py:97` |
| `Timestamp` | 时间戳 | `Timestamp` | `samples.py:96` |
| `Cluster` | 簇 | `Cluster` | `samples.py:98` |

反向映射（`tools/samples.py:104-117` 的 `KIND_TO_TYPE`）目前是
`NumFloat64→NumFloat64`、`Array→Dbl Array`、`Refnum→VISA Refnum`、`Boolean→Bool`……
即 **schema 名与 kind 名是两套命名空间**，任何工具都得各写一份 TYPE_MAP——这是 §6 的根因，
也是 D-017 建议在 v2 里加 `lv_type` 字段的理由。

## 4. bd_path 判定与证据

| id | bd_path | BD 组装路径 | 证据（path:line / 实测） |
|---|---|---|---|
| `visa.measure` | `vi_lib_direct` | 单次 I/O 可直调 `Easy VISA Write & Read.vi`（9 端子）；但"读 N 次"需要 For 循环 + 数组累积 | `C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Instr\_easyvisa.llb\Easy VISA Write & Read.vi`（vi_ir 实测：9 端子 / pattern 0xD0 / conId 4826 / 10 槽）；`docs/review/COMP_BD_GAP_result.md:60-64`（visa.* = CAN_CALL_VILIB）；`gen/scripts/subvi_gen.py:140-143`（现只支持 3 端子） |
| `parse.float_list` | `NEW_PRIM` | LabVIEW 自带 `Spreadsheet String To Array` 原语，但全仓无样本；vi.lib\\String 下无对应 VI | `gen/scan/prim_lib.json` 45 条已验原语无字符串解析类（`Spreadsheet|Scan` 检索 0）；`gen/scripts/call_plan.py` 的 `KIND_SUPPORT` 中 String 的 `build=False` |
| `stats.mean` | `vi_lib_direct` | 一次 vi.lib 调用；error 端子是 I32 错误码，需要包装成 Error Cluster | `...\vi.lib\Analysis\baseanly.llb\Mean (DBL).vi`（vi_ir 实测：3 端子 = 0 X(Array in) / 1 mean(NumFloat64 out) / 2 error(NumInt32 out)，pattern 0x12 / conId 4802） |
| `assert.compare` | `NEW_PRIM` | `Subtract` + `Absolute Value` + `Less Or Equal?` 三原语网络 + 容差常量 | `gen/scan/prim_lib.json:45`（Absolute Value）、`:133`（Equal?）、`:149`（Less Or Equal?）均已验；`gen/scripts/prim_gen.py:51` 的 `FP_TERMS` 只覆盖 3 个数值控件，Boolean 端子无样本 |
| `string.compare` | `HANDMADE` | GUI 手搭 3–4 端子模板（`Equal?` 接 String + 可选 Trim/大小写） | `gen/scan/prim_lib.json:133`（Equal? 只有数值样本）；`call_plan.py` 的 `KIND_SUPPORT` 中 String `build=False` |

**为什么都不是"今天能造"**：`tools/comp_fab.py` 的 `probe` 判据是"同签名连接器采样"
（D-014/D-016）——5 个签名在 `gen/scan/refs`/`gen/extract` 的 33 个 donor 里都没有；
`components/samples.json` 当前覆盖 0 个组件。注意这 5 条在 `tools/samples.py` 里被列为
**P1**（`comp_fab` 的 `probe --p0` 只探 6 个 P0，故 `COMP_FAB=0/6` 数字不变），但按同一
D-016 判据同样"无采样可用"。`bd_path` 只是"G2 时 BD 该走哪条路"的预判，不是"已可造"。

## 5. 实测证据（命令 + 关键输出）

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
# 1) registry 数量/schema 校验（components.py 载入即跑 JSON Schema）
& $py -X utf8 gen\scripts\components.py list          # → 19 个组件，新 5 条 vi=MISSING
& $py -X utf8 gen\scripts\components.py validate visa.measure
#   → available=False blocked=True issues=1（MISSING_RUNTIME components/vi/visa/visa_measure.vi）

# 2) samples 缺口（D-016 视角）
& $py -X utf8 tools\samples.py validate
#   → registry：覆盖 0 个组件，缺采样 19 个（其中 P0 6 个）；退出码 3（离线预期）

# 3) plan_validate 前后对比（before 用临时 14 条 registry 副本，仓内 registry 不动）
& $py -X utf8 tools\plan_validate.py gen\tmp\plan_demo.json --json
```

| 观察点 | 补 registry 前（临时 14 条副本） | 补 registry 后（仓内 19 条） |
|---|---|---|
| `MISSING_COMPONENT` 条数 | **3**（visa.measure / parse.float_list / stats.mean） | **0** |
| 对应阻塞理由 | `MISSING_COMPONENT: visa.measure（registry 无此 id…）` 等 3 条 | `NOT_VERIFIED: visa.measure（registry verified=False）` 等 3 条 |
| `ok` / `exit_code` | true / 0 | true / 0（不变） |
| `blocked_justified` | true | true（不变） |
| `issues` / `warnings` | 0 / 3（UNWIRED_TERMINAL：n1.resource、n3.data、n3.path） | 0 / 3（完全一致） |
| `stats.components` / `wiring` | 4 / 5 | 4 / 5（不改计划本身） |

> 说明：`plan_demo.json` 本身是补 registry **之前**生成的（`missing[].in_registry` 恒为
> `false` 是 orchestrator 的既有行为），所以 before/after 用的是同一份计划文件、只换 registry；
> 重跑 `northstar_orchestrate.py --req "读 10 次电压求平均并保存成 CSV" --plan-out …` 后再
> `plan_validate`，`MISSING_COMPONENT` 同样为 0（7 条 `NOT_VERIFIED`）。

其它实测：

- `tools/workorder.py --id visa.measure --index` → rc=0，生成 `gen/tmp/workorders/visa.measure.md`
  （生成物目录 `gen/tmp/` 被 gitignore；INDEX.md 顺序变化会触发 `test_workorder` 的旧断言，见 §7）。
- `gen/tmp/plan_demo.json` 的 3 个 North Star 缺口 id 现在都能被 registry 解析：
  `visa.measure`/`parse.float_list`/`stats.mean`。

## 6. 其它发现（口径缺口；都不在本任务写作用域）

1. **`tools/samples.py` 的 TYPE_MAP 缺 3 个 registry 类型**：
   `DBL`（应为 `NumFloat64`）、`String Array`、`I32 Array`。
   现状下 `stats.mean`/`assert.compare` 的签名会出现 `DBL:input`/`DBL:output`，
   而 `samples.py:102-103` 的注释明确"禁止在签名里出现 `Bool` / `DBL` 这类旁支写法"；
   `stats.mean` 的签名因此对不上任何采样（G2 造完也匹配不到）。
   → 已按 Lead 指示转给 tooling-scout（它拥有 `samples.py`）。
2. **`Dbl Array` 映射成裸 `Array`**，与 Lead 要求的 `Array<NumFloat64>` 口径不一致
   （`samples.py:94`）；`KIND_TO_TYPE` 也回不到元素类型。→ 同属 tooling-scout 的口径统一。
   **（wave-9 / task-41 已解决：`samples.py`、`comp_fab.py`、`workorder.py`、`donor_index.py`、
   `gen/scripts/components.py` 的 `Dbl Array → Array<NumFloat64>` 已统一；`donor_index.json` 按
   D-017 重生成；对应 3 条 `pytest.skip` 已改为真断言，见 `docs/review/ARRAY_KIND_ALIGN_result.md`。）**
3. **`samples.py` 模块 docstring 与实现漂移**：docstring L14-16 写签名示例
   `3:NumFloat64(input),NumFloat64(input),NumFloat64(output)`，而 `signature_of`
   （L159-165）实际是 `kind:dir|kind:dir|…`。只影响可读性，建议顺手修。
4. **`tools/vi_ir.py` 端子名未反转义 XML 实体**：`Easy VISA Write & Read.vi` 的端子名输出为
   `write buffer (&quot;*IDN?&quot;)`（应显示 `write buffer ("*IDN?")`）。
5. **`vi_ir` 对部分 Refnum 端子 `direction=None`**：同一 VI 的 `resource name` 端子方向为
   `None`，会让 plan 的 signature 出现 `Refnum:None`。建议 G2 前修（影响 donor 匹配）。
6. **`registry.json` 的 `connector:"4x2x2x4"` 仍是容量声明**（D-016），5 条新组件沿用；
   真实 `(Pattern, conId)` 必须等采样，不按端子数推断（D-014）。

## 7. 对现有测试的影响（交付时已知红，全部在他人写作用域）

跑 `python -X utf8 -m pytest -q`（并发编辑期间数字会随别人提交浮动）。**交付时实测**：
`7 failed, 773 passed, 5 skipped`（7 条红全在 `test_comp_bd_gap`/`test_plan_validate`，
Lead 已认领；其余此前的红点已由 tooling-scout 数据驱动改造修好；采样文档漂移已由本任务
重跑生成器闭环）。`ruff check .` = `All checks passed!`。

| 失败测试 | 原因 | 建议 owner |
|---|---|---|
| `tests/L0/test_comp_bd_gap.py::test_registry_ids_all_covered` 等 4 条 | `tools/comp_bd_gap.py` 内置 14 条组件清单/证据表，新增 5 条后 `total=14→19`、覆盖不全 | Lead（m03018 已认领） |
| `tests/L0/test_plan_validate.py::test_blocked_plan_missing_declared_id_is_legal` 等 3 条 | 断言写死了"旧世界"的 `MISSING_COMPONENT: stats.mean/visa.measure`；本任务正是把它变成 `NOT_VERIFIED` | Lead（m03184 已认领） |
| `tests/L0/test_workorder.py` / `tests/L0/test_components.py` / `tests/L0/test_samples.py` | 已由 tooling-scout（task-37 数据驱动改造）修好，当前全绿 | tooling-scout |
| `tests/L0/test_sampling_worksheet.py::test_committed_doc_is_up_to_date` | 已修：Lead 授权重跑 `tools/sampling_worksheet.py`（registry sha256 变化）并把写死页数断言改数据驱动 → 22 passed | 本任务（已闭环） |

我**没有**改这些文件（写作用域只有 registry + 新测试 + 本报告 + Lead 授权的采样文档/测试）。

## 8. 给 D-017 的输入（`REGISTRY_JSON_SCHEMA` 是否升 v2）

建议 **升 v2**（本次 5 条数据的语义字段无处安放，只能漂在报告里），具体：

| 字段 | 层级 | 必填性 | 类型/取值 | 理由 |
|---|---|---|---|---|
| `bd_path` | component | **必填** | enum：`vi_lib_direct` / `NEW_PRIM` / `HANDMADE`（建议再加 `CAN_GENERATE_OFFLINE`，与 `docs/review/COMP_BD_GAP_result.md:25-27` 对齐） | 决定 G2 时 BD 怎么造；现在只活在报告里，工具读不到 |
| `signature` | component | **必填**（由 terminals 派生但存快照） | 规范串 `kind:dir|…`（排序多重集） | donor/采样/门禁三方共用；加校验"必须等于端子派生值"，防手改漂移 |
| `lv_type` | terminal | **可选** | LabVIEW 前端类型名（三列表第三列） | 避免每个工具各写一份 TYPE_MAP（§6 的 `DBL` 缺口根因） |
| 端子 `name_zh` | terminal | **可选** | 中文显示名，缺省回退 `name` | 工单/采样工单需要中文提示；不阻塞既有数据 |
| `probe_hint`（可选） | component | 可选 | 采样 VI 名/建议端子序 | 可先不建，等 G2 采样完再定向；避免为了占位改 19 条 |

其它建议：保留 `schema_version`（v2 时置 2），加载时按版本分派校验器（v1 校验器保留一版），
写回一律最新版；`generated_at` 保留；`connector` 保留但**在 v2 注释里明确"容量声明"**
（真实 `(Pattern, conId)` 属 `components/samples.json`，D-016）。

分类迁移（parse/stats/assert/string 独立目录）建议同批 D-017 做：
一次性迁移 5 条 + 建目录 + 改 `CATEGORIES`，避免逐个打补丁。

## 9. 复现命令

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
& $py -X utf8 -m pytest tests\L0\test_registry_northstar.py -q    # 39 passed, 4 skipped
& $py -X utf8 -m pytest -q                                        # 全量（见 §7 已知红）
& $py -X utf8 tools\plan_validate.py gen\tmp\plan_demo.json --json # MISSING_COMPONENT=0
& $py -X utf8 tools\samples.py validate                            # 缺采样 19（离线预期，rc=3）
& $py -X utf8 gen\scripts\components.py list                       # 19 个组件
& $py -X utf8 tools\sampling_worksheet.py --out docs\G2_SAMPLING_WORKSHEET_zh.md  # 重生成采样工单（6 页）
& $py -X utf8 tools\sampling_worksheet.py --check                  # WORKSHEET_CHECK=OK
& $py -X utf8 -m pytest tests\L0\test_sampling_worksheet.py -q     # 22 passed
uvx ruff check tests\L0\test_registry_northstar.py                 # All checks passed
```
