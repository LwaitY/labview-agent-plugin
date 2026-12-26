# 决策记录（append-only）

> 规则：每条决策含 **日期 / 决策 / 理由 / 影响面 / 谁拍板**。撤销的决策不删除，追加一条覆盖记录。
> 相关文档：[MASTER_PLAN_v2_zh.md](MASTER_PLAN_v2_zh.md)、[BASELINES.md](BASELINES.md)、[COMPONENTS_SPEC.md](COMPONENTS_SPEC.md)。

## D-057｜插件先于"能力完备"交付，但只卖已验过的能力

- 日期：2026-12-02（用户 m14512「现在先把做好的部分打包成一个插件，我需要先投入使用」）
- 决策：
  1. **发的是"能用"的子集，不是"全部计划"**。插件 `dsh-plugin-labview` v0.2.0 只暴露 8 个工具，其中 `lv_generate` 的 12 条路由都经过离线冒烟（`VIBE_SMOKE_OFFLINE=12/12`）与真机回归（27/27）验证；组件 VI、真机 VISA 等未完成能力**不假装在插件里**。
  2. **打包即体检**：`tools/pack_plugin.py` 出包前跑 `node --check` + `py_compile` + `files` 条目存在性；`package.json` 强制进包（裸 zip 不会像 `npm pack` 那样自动带上它，少了就装不上）。缺文件直接拒绝出包，不出残包。
  3. **门禁只 lint 入库文件**（`tools/lint_tracked.py` 取代 `ruff check .`）：仓库里长期躺着别处会话的一次性探针脚本，它们不该决定我们的门禁颜色；但也因此**新文件必须在 `git add` 之后才受 lint 保护**，这条写进工具注释。
  4. **插件不碰 harness 文件**（沿用用户 m14204 的约束）：只注册工具，靠 `repoRoot` 定位仓库；找不到就从插件目录往上探 `gen/scripts/vibe.py`，Python 配置值跑不动就回退 `python` → `py -3`。
- 理由：用户的诉求是"先投入使用"。一份装得上、能自证（`lv_doctor`）的最小插件，比一份功能齐全但装不上的包有用；而"卖未验证的能力"正是本项目此前反复吃亏的地方（27/27 的历史宣称、fpsane 崩溃）。
- 影响：`dist/dsh-plugin-labview-0.2.0.zip`（sha256 见 BASELINES S0.68）；插件版本号与仓库解耦，改插件必须同时跑 `pack_plugin --selftest` 与门禁的 `pack_plugin` 步。
- 谁拍板：用户（要求打包）+ Lead（口径：只卖已验证能力）。

## D-001｜G2 由用户本人在 LabVIEW GUI 里执行

- 日期：2026-10-22（用户回答 m00616）
- 决策：真机门禁（27/27 复核 + golden check + M3-a 骨架实验）**由用户自己开 LabVIEW 2025（32 位）跑**，把输出/JSON 路径贴回给 Lead；Lead 不通过 COM 拉起/关闭用户的 LabVIEW。
- 理由：COM 的 `Quit` 会连带关掉用户已开的会话（历史坑 F 系列）；且 GUI 在场时"肉眼能否打开 VI"是重要旁证。
- 影响：S1 基线记录与 M3-a 写回验证都挂在用户的一次 G2 会话上；Lead 侧只做离线门禁。

## D-002｜A 轴（外部硬件）按"有真实仪器"设计

- 日期：2026-10-22（用户回答 m00616）
- 决策：用户**有真实仪器**（GPIB/USB/串口/网口 SCPI）。A 轴按 VISA 主路径设计，同时保留 TCP-SCPI 模拟器作为无硬件调试通路。
- 理由：有真机就不必把 A 轴降级为 P2；但真机不能每轮都在场，模拟器仍是 CI/日常回归的唯一可行手段。
- 影响：`instr.*`/`visa.*` 组件优先级 P1（仅次于 P0 6 个）；需确认 **32 位 NI-VISA 运行时**是否已装（`SysWOW64\visa32.dll` 缺失 → 很可能未装）。

## D-003｜B 轴（连接其他语言）首选 System Exec + Python 脚本

- 日期：2026-10-22（用户回答 m00616）
- 决策：B 轴优先 **`System Exec` 调 Python**（`python.exec_capture` / `python.exec_json`），**不安装 32 位 Python，不走 Python Node**。
- 理由：零安装、32/64 位不受限、stdout JSON 契约简单且可被 pylabview 静态校验；Python Node 需 32 位解释器且位宽约束会长期锁死环境。
- 影响：`python.*` 组件用"脚本 + JSON 契约"实现；`vi.lib\Python` 与 Python Node 记为**备选**（若将来需要数组/大带宽数据再评估）。gRPC 不在路线内。

## D-004｜下一阶段主优先级 = M3（组件库 + 胶水生成）

- 日期：2026-10-22（用户回答 m00616）
- 决策：继续当前路线，先做 M3；R12 连接器攻坚作为 M3-a 的前置解阻塞项（不是独立里程碑）。
- 理由：四轴（硬件/语言/子VI·结构/编排）都依赖"可复用组件 + 胶水"这一底座；先做 M4 会在没有组件库时反复临时造 VI。
- 影响：M4-a/M4-b 顺延到 M3-b 之后；R12 的模板法结论直接决定 M3-a 是"文件级补连接器"还是"骨架模板库"。

## D-005｜交付节奏按"不定期、每次一个可验证增量"

- 日期：2026-10-22（用户回答 m00616，原文"不定期进行"）
- 决策：不按周排期承诺；每轮以"一个可离线验证的增量 + 一次提交 + 一份门禁输出"为交付单位。
- 理由：用户配合时间不定；把"轮次"而非"周"作为排期单位，避免里程碑空转。
- 影响：计划书 §6 的周数改为**轮次估算**（M3 ≈ 3–4 轮、M4 ≈ 3 轮、M5 ≈ 4 轮、M6 ≈ 4 轮）。

## D-006｜R12 结论：连接器走"骨架模板库"，文件级补丁降为 spike

- 日期：2026-10-22（依据 `docs/review/R12_CONNECTOR.md`）
- 决策：生成 VI 的连接器通过**带连接器的骨架模板**获得（`gen\templates\sub_add_template.vi` 即现成的 3 端子骨架，`prim_gen.build(skeleton=)` 可直接试），文件级 conPane 补丁（`tools/probe_conp_write.py`）仅作 G2 spike 备选。
- 理由：① 连接器空不是 `save_vi` 规范化洗掉的（GUI 模板副本经 `-c`+save 仍 3 端子）；② 真因是 FP 骨架自带空连接器（`conId=4815, cons 0/12, conNum=-1`）+ `gen/scripts` 对 connector 字段零命中；③ 文件级补齐虽只改 5 组字段、不动 uid/heap，但保存的 `0x2` 判据未知（T25 同族失败）。
- 影响：M3-a 拆成 M3-a1（骨架模板库 + `prim_gen.build(skeleton=)` 打通，零/低风险）与 M3-a2（类型递归导入，已由 task-11 备好 `plan_remap`）。

## D-007｜registry 的 `verified` 用 bool，证据放独立字段

- 日期：2026-10-22（tooling-scout 待决策 ①）
- 决策：`verified: true|false`（bool，门禁唯一判据）+ 可选 `verified_at`（ISO 时间）、`golden`（sha256 或 null）、`evidence`（路径数组）。
- 理由：门禁只需一个布尔；把 level/at/evidence 塞进 `verified` 会让 JS/JSON 消费方每次拆对象，且与 `place()` 门禁耦合。
- 影响：`gen/scripts/components.py::place()` 门禁 = `verified is True and golden`。

## D-008｜`visa.set_timeout` 并入 `visa.open` 的 `timeout_ms` 参数

- 日期：2026-10-22（tooling-scout 待决策 ②）
- 决策：不单列 `visa.set_timeout` 组件；`visa.open` 增加可选 `timeout_ms`（默认 2000）。SPEC §4.2 表格 8 项与 9 行不一致以本决策为准。
- 理由：超时是 open 的常见参数，单列会多一个几乎必调一次的组件，违反"上限 60 个"的克制原则。
- 影响：P1 组件数 8；若要动态改超时，后续加 `visa.configure`（P2）。

## D-009｜registry 的 `connector` 占位在 G2 用 vi_ir/CONP 回填

- 日期：2026-10-22（tooling-scout 待决策 ③）
- 决策：P0/P1 的 `connector` 现为占位（`4x2x2x4`），组件 VI 造出来后在 G2 用 `tools\vi_ir.py` 读 CONP/端子 + `pattern`/`conId` 回填，并置 `verified=true`。
- 理由：连接器只有在真 VI 上才有意义；提前硬编码会制造"看起来已验证"的假象。
- 影响：`components.py validate` 对占位 connector 输出 `MISSING_RUNTIME/blocked` 是**预期行为**。

## D-010｜`place()` 双门禁：`verified:true` 且 `golden` 非空

- 日期：2026-10-22（tooling-scout 待决策 ④）
- 决策：`place()`/`emit` 在 G2 实现时必须同时满足 `verified is True` 与 `golden` 非空，否则报 `MISSING_RUNTIME`（rc=6）。
- 理由：golden 是"生成物没被改坏"的唯一自动化证据；没有 golden 的组件一旦被生成器引用就失去回归保护。
- 影响：造组件的 SOP 里 `golden snapshot` 是 verified 的**前置**步骤（见 [COMPONENT_AUTHORING_SOP.md](COMPONENT_AUTHORING_SOP.md) S7）。
- **落地（2026-10-22 晚，Lead）**：已在离线代码里实现并纳入回归——`gen\scripts\components.py` 新增 `GateBlocked` / `gate()` / `require_gate()` / CLI `gate <id>`；`place()`/`emit()` 先过门禁再抛"仍需 G2"。门禁判据 5 条：组件存在 → `verified is True`（bool，不接受 `"true"`/`1`）→ `golden` 非空 → `golden` 文件存在 → 组件 VI 文件存在。**未过门禁 rc=7（新增 `EXIT_GATE`）**，与"门禁已过但仍需 G2"的 rc=6 分开——见 `tests\L0\test_components.py` 的 4 个 D-010 用例。

## D-011｜`python.exec_*` 的错误码先留在 JSON 层，不映射 LabVIEW error code 号段

- 日期：2026-10-22（tooling-scout 待决策 ①）
- 决策：Phase 1 的 pybridge 契约里 `error.code` 是**字符串枚举**（`TIMEOUT`/`BAD_JSON`/`NONZERO_EXIT`/`MISSING_ARG`/`EXCEPTION`/…），VI 侧只做"非空即失败 + 把 message 拼进 error cluster"；**不**把自定义号段写进 LabVIEW error code。
- 理由：号段（−8999 之类）一旦写进 VI 就是对外契约，改号等于改接口；且 G2 前无法验证 number→description 的显示效果。字符串码在 VI 里用 `Format Into String` 拼 message 即可，零号段风险。
- 影响：VI 侧 golden 只断言 `status=true/false` 与 message 前缀；若后期确需号段，另开 `python.exec_v2` 组件，不修改 v1。

## D-012｜System Exec 的 kill 只杀直接子进程，不做 `taskkill /T`

- 日期：2026-10-22（tooling-scout 待决策 ③）
- 决策：`runner.py` 超时后 `proc.kill()` 只杀直接子进程；**不**默认 `taskkill /T`。若 G2 中发现 Python 侧再 spawn 子进程导致残留，则以独立开关 `--kill-tree` 加在 CLI（不进默认路径）。
- 理由：默认 kill-tree 会杀掉用户可能正在观察的 GUI 子进程；且 Windows 下 `/T` 对已脱离进程组者仍无效，收益不确定。
- 影响：`docs\review\B_AXIS_result.md` §8 的 G2 待确认项之一；M4-a 造 VI 时按默认语义写 golden。

## D-013｜接受本轮 `%TEMP%\devpkgs` 的网络偏差，但不作为长期做法

- 日期：2026-10-22（env-verifier 偏差披露）
- 决策：env-verifier 为跑 pytest/ruff 从 PyPI 解包到 `%TEMP%\devpkgs`（未改仓库、未装系统、未建 venv）——**接受，不清理**（保留其可复跑能力）。
- 理由：仓库内已有 `gen\tmp\.venv` 承载 dev 依赖，该偏差无仓库副作用；已完成的产物（A 轴 Kit）质量未受影响。
- 影响：后续所有 teammate 统一用 `gen\tmp\.venv\Scripts\python.exe`，**不得再联网取包**；CI/文档里的命令一律走该 venv 或系统 Python + 已锁依赖。

## D-014｜连接器 (Pattern, conId) 不按端子数推断，只从"同类型组合"的 GUI 模板成对复制

- 日期：2026-10-22（history-analyst task-20 审计发现，Lead 采纳并落码）
- 决策：生成 VI 的连接器 `Function TypeDesc/@Pattern` 与 `conPane/@conId` **禁止**按端子数查表推断；必须从一个**端子类型组合与目标完全相同**的 GUI 模板 VI 成对复制。找不到同组合采样时，报"无采样"（`probe_conp_write.py` 的 `errors` + exit 1），**不许猜**。
- 理由（实证反例，见 [docs/review/VILIB_AUDIT_result.md](review/VILIB_AUDIT_result.md) §3 M4）：`3 端子` 既有 `(0x10, 4802)`（全 NumFloat64）也有 `(0x19, 4803)`（Complex+UInt8→String）；`1 槽 = (0x0, 4800)`、`12 槽 = (0x78, 4815)`、`4 端子 = (0x28, 4805)`。按端子数查表会写出类型/布局都不对的连接器，而这类错误只有加载时才暴露（R3 的"6503/5574"族）。
- 影响：① `tools\probe_conp_write.py` 的 `PATTERN_TABLE` 降级为"spike 已知样例"，plan 输出新增 `pattern_source=count-lookup-spike`、`pattern_warning`、`pattern_counterexamples`，禁止下游把它当事实；② [COMPONENT_AUTHORING_SOP.md](COMPONENT_AUTHORING_SOP.md) 的连接器登记要求从"端子数+方向"升级为"类型组合签名（每端子 Type + 方向）+ 采样模板路径"；③ R12 的"从模板复制"结论从"建议"升级为**唯一允许做法**。

## D-015｜计划 JSON 的唯一规范是 `labview-plan/v1`；`blocked` 计划合法但不等于通过

- 日期：2026-10-22（task-25 northstar 与 task-26 plan_validate 契约冲突，Lead 裁决）
- 背景：`tools\northstar_orchestrate.py` 产出 `intent` 为对象、`wiring.from/to` 为对象；`tools\plan_validate.py` 定义 `labview-plan/v1`（`intent` 为字符串、wiring 端点为字符串、verdict 词表 `plan_only/blocked/needs_human/draft`）→ 实测 rc=4，双方都没错，是缺少裁决。
- 决策：
  1. **`labview-plan/v1` 是唯一规范**（实现者 `tools\plan_validate.py`，文档 `docs\skills\labview-nl-orchestrate\references\plan-schema.md`）；其它生成端必须适配它，不许反向改。
  2. **`blocked` 计划是合法输入**：计划里 `verdict=blocked` 且阻塞理由能被 registry 证明（相关组件 `verified=false` 或 `golden=null`）时，未连端子/未定类型降级为 **warning**，校验器 exit 0 并输出 `verdict=blocked`。这与 D-010 一致——"没验证"不等于"通过"。
  3. **反滥用**：若计划自称 `blocked` 但 registry 显示相关组件全部 `verified=true`，判 `SELF_CLAIMED_BLOCK`（error，exit 4）。自证式通过/自证式阻塞都不允许。
  4. `args`/`values`（每个组件的实参）由**计划生成端**（northstar 或未来 LLM）补齐，校验器只校验"必填 args 是否齐"；缺失即 `UNWIRED_TERMINAL`。
- 影响：task-27（northstar 补 args + 适配规范）、task-28（plan_validate 实现 §2/§3）；`docs\review\NORTHSTAR_ORCH_result.md` §8 的差异表由此裁决闭合。
- **落地（2026-10-22 21:10，wave-7 完成）**：
  - `tools\plan_validate.py` 1116 行：`blocked` 合法化落地（降级 warning 的 5 类 registry 证据码 `NOT_VERIFIED / NO_GOLDEN / GOLDEN_MISSING / MISSING_RUNTIME / MISSING_COMPONENT`）、`SELF_CLAIMED_BLOCK` rc=4、`--list-codes`/`--catalog` 码表；顺带修 bug——`missing[kind=args]`（如 `n1.path` 待填）曾被误判 `UNKNOWN_COMPONENT`，现按 §4 只走 `UNWIRED_TERMINAL`。
  - `tools\northstar_orchestrate.py` 1295 行：默认 `--validate` 真跑校验器，校验失败如实 rc=4；`intent` 字符串、`wiring` 端点字符串、`components[].args` 三态（registry 默认值 / 需求常量 / 显式 `null` + `missing[kind=args]`）；verdict 映射 `BLOCKED_COMPONENTS→blocked`、`NEEDS_G2_VERIFY→plan_only`、`BLOCKED_LV→needs_human`、`NOT_UNDERSTOOD→draft`。
  - **实测闭环**（Lead 复跑）：`--req "读 10 次电压求平均并保存成 CSV"` → 编排器 `rc=1`（`VALIDATE=PASS rc=0 codes=[]`）；`plan_validate.py gen\tmp\plan_demo.json --json` → **rc=0**（warnings 3 条 `UNWIRED_TERMINAL`：`n1.resource`/`n3.path`/`n3.data`；`blocked_reasons` 7 条 = `NOT_VERIFIED`×4 + `MISSING_COMPONENT`×3：`visa.measure`/`parse.float_list`/`stats.mean`）；`--strict` → **rc=4**（合法但不可生成）。
  - 反滥用实测：合成"自称 verified/golden" → `SELF_CLAIMED_PASS` rc=4；编造组件 → rc=4 `[UNKNOWN_COMPONENT, SELF_CLAIMED_PASS]`。
  - 偏差（由 task-27 报告 §11 披露、Lead 接受）：原计划让 northstar 用 `intent_detail`/`wiring[].meta`/`reason_code` 存细节，但 schema 是 `additionalProperties:false` → 细节改走 `notes` + `--details`（stderr），**不放松 schema**（保持"唯一规范"）。

## D-016｜`components\registry.json` 的 `connector` 只是容量声明，真实 (Pattern, conId) 单独登记

- 日期：2026-10-22（code-auditor task-24 建议，Lead 采纳）
- 决策：registry 里 `connector: "4x2x2x4"` 一类字段仅表"容量/布局意图"，**不得**被当成 LabVIEW 连接器事实；真实 `(Pattern, conId)` 与端子序必须在 G2 阶段采样后登记到 `components\samples.json`（每项：`signature`（每端子 Type+方向多重集）、`pattern`、`conId`、`sample_vi`、`source`、`verified_at`）。
- 理由：task-24 实测 6 个 P0 组件 **0/6 可离线造**，两条根因之一就是"全仓 5 种采样无一命中 P0 的端子签名"；容量声明与实际图案没有对应关系（D-014 反例已证）。把两者混在一个字段里，会让下游误以为"registry 写了就能用"。
- 影响：`comp_fab` 的 `probe` 结论以"有无同签名采样"为准（已有实现）；G2 采样清单见 [docs/review/COMP_FAB_result.md](review/COMP_FAB_result.md) §5；`util.elapsed_ms` 的 `Timestamp` 端子**不降级**为 I32（语义要求真实时间戳），列为必须新建的采样之一。

## D-017｜registry schema 升 v2（事实字段入库）+ 签名口径统一为 vi_ir kind 名（分两步落地）

- 日期：2026-10-22（task-38 撞到 schema 冲突，Lead 裁决）
- 背景：North Star 缺 5 个组件（`visa.measure` / `parse.float_list` / `stats.mean` / `assert.compare` / `string.compare`），它们需要 `bd_path`（BD 实现路径分档）、`signature`（签名串）、端子 `name_zh` 三类**事实**字段；但 `gen\scripts\components.py:119-167` 的 `REGISTRY_JSON_SCHEMA` 对 component 级是 `additionalProperties: false`，端子只允许 `name/dir/type/required/default`，`tests\L0\test_components.py:101` 又用该 schema 做 jsonschema 校验。若为 5 条数据当场放宽 schema，`components.py validate` 的语义会变软（正是要避免的假绿）。
- 决策（两步走）：
  1. **本波（wave-8）不改 schema**：task-38 新增的 5 条按现有 schema 写死（`dir=in/out`、类型映射到白名单 `DBL`/`Dbl Array`/`Error Cluster` 等）；`bd_path`/`signature`/端子中文名**只写进** `tests\L0\test_registry_northstar.py` 的数据驱动断言与报告契约表。分类暂借既有目录（`visa.measure→visa`、`parse.float_list→net`、`stats.mean`/`assert.compare`/`string.compare→util`），**不**新建目录、不改 `CATEGORIES`。
  2. **下一波（schema v2）**：由 registry/schema 的 owner 一次性改 `REGISTRY_JSON_SCHEMA` + `test_components.py` + 目录白名单，迁移所有条目，并加 `schema_version` 字段。v2 字段规格（暂定，落地前可微调）：
     - component 级新增 **必填** `bd_path` ∈ `vi_lib_direct|NEW_PRIM|HANDMADE`（对应 `COMP_BD_GAP` 的分档）与 **必填** `signature`（见下）；新增 **选填** `depends_on`（数组）、`risks`（数组）。
     - 端子级新增 **选填** `name_zh`（中文显示名，控件名仍用 `name`）、`default`（已有）。
     - 顶层新增 `schema_version: "registry/v2"`；缺该字段视为 v1，迁移脚本负责补默认值（`bd_path=HANDMADE` 不许自动补，必须人工确认后填）。
     - 分类白名单一次性扩为 `util/file/python/visa/net/parse/stats/assert/string`，并把既有条目按语义重挂（迁移与目录创建同一次提交完成）。
- **签名口径（同时是 samples.json / call_plan / registry v2 的唯一口径）**：只允许 vi_ir kind 名 —— `NumFloat64 / NumInt32 / Boolean / String / Path / ErrorCluster / Array<...>`；格式 `kind:dir|kind:dir|…`（按排序多重集拼接，`dir` ∈ `input|output`），实现者 `tools\samples.py::signature_key()`。禁止 `Bool`/`DBL` 等旁支写法出现在签名里；`DBL` 这类 schema 名只允许出现在 registry 的 `type` 字段，且必须与 kind 有双向映射表（`NumFloat64↔DBL`、`Array<NumFloat64>↔Dbl Array`、`ErrorCluster↔Error Cluster`、`Boolean↔Bool`）。
- 理由：分层＝"schema 管契约形状，签名管类型事实"。把两者混成一个字段，会让 `signature` 在 registry 与 samples 之间出现两套写法（task-38 已实测 `samples.py TYPE_MAP` 缺 `"Bool": "Boolean"`，新组件 Bool 输出会生成 `Bool:output`），而下游 `comp_fab`/`workorder` 靠字符串对拍，一有旁支写法就会静默匹配不上。
- 影响：task-37（不改 schema，只接线）、task-38（按 A 方案交付）、下一波 schema v2 迁移任务；`tests\L0\test_components.py` 的 `EXPECTED_COMPONENTS=14` 等硬编码数量断言同时改为数据驱动（task-37 负责 `test_comp_fab.py`/`test_samples.py`，Lead 负责 `test_comp_bd_gap.py`）。
- **落地（wave-8，2026-10-22 22:13）**：
  - 第一步已完成：registry 14→19 未放宽 schema；`tools\samples.py::TYPE_MAP` 已补 `Bool→Boolean`、`DBL→NumFloat64`；canonical kind 只认 vi_ir 名（旧写法被 `check_samples` 拒绝）；4 处硬编码数量断言（`test_components`/`test_comp_fab`/`test_samples`/`test_workorder`）已改数据驱动；`test_comp_bd_gap.py`/`test_plan_validate.py` 的旧清单断言由 Lead 改为数据驱动（前者 `COMPONENTS` 增补 5 条、P0 断言改为"最小集必须包含 + 计数与清单一致"）。
  - 第二步（schema v2）**尚未开始**：`REGISTRY_JSON_SCHEMA`、`test_components.py`、分类白名单、`schema_version` 字段与迁移脚本都留待下一波（M4-a 期间），因为它会一次性改所有条目，必须单独一次提交。
  - 口径提醒：`samples.py validate` 当前仍报 `Array<NumFloat64>` 规范化差异（3 条显式 skip，非失败）；schema v2 时一并收敛。
  - **落地（wave-9，2026-10-22 22:50，task-41）**：数组 kind 已统一为 `Array<元素>`。`tools\vi_ir.py` 端子级/控件级记录改用 `kind_name()`（`_terminals`/`_fp_lists`；`types.types[*].type` 仍保留结构名 `Array`）；`tools\samples.py`/`tools\comp_fab.py`/`tools\workorder.py`/`tools\donor_index.py`/`gen\scripts\components.py` 的 `Dbl Array→Array<NumFloat64>` 映射同步；`gen\scan\refs\donor_index.json` 已按新口径重生成（33 donors / 75 extracts / 最大 16 端子不变）；`test_registry_northstar.py::test_signature_matches_samples_module` 的 3 条 skip 改为真断言。`gen\scripts\call_plan.py` 的 `terminal_kind()` 本就是 `KIND_MAP` 前缀匹配，`Array<...>` 自动归 `array`，未改代码。

## D-018｜FP 控件采样与连接器采样**分表**：登记只是证据，绝不放宽 build

- 日期：2026-10-22（wave-9，tooling-scout 停在收尾前，Lead 接手定口径）
- 背景：`tools\comp_fab.py` 的 `probe`/`matrix` 需要"某类型的前面板对象样本"（Timestamp、Error Cluster、I32/String/Path 等）来判断 P0 组件能否离线装配；而 `components\samples.json`（D-016）记的是**连接器** (Pattern, conId) 事实，两者形状、来源、验证门槛都不同。混在一张表里会让"登记了一个 FP 控件"被误读成"这个组件可以造了"。
- 决策：
  1. 新建 `components\fp_samples.json`，schema `labview-fp-samples/v1`，条目字段＝`kind / direction / control_name / fp_index / sample_vi / source / lv_version / host_lv_version / verified_at / notes`；`kind` 只认 vi_ir 规范名（数组写 `Array<元素>`，禁止 `DBL`/`Bool`），`source` ∈ `gui|extract`。
  2. `tools\fp_samples.py` 是唯一写者（`list/add/lookup/validate`，零 COM）：`add` 先用 `vi_ir` 打开采样 VI 校验"该控件确实存在且 kind/方向/下标一致"才写；写入按 (kind,direction,control_name,sample_vi) 幂等；`validate` 逐条回打开 VI 复核（`missing_file`/`mismatch`）。
  3. **登记 ≠ 可造**：登记表只增加"有样本可抄"这一证据；`gen\scripts\` 里没有任何 fPDCO/ddoList/conNum 写入代码，所以 `comp_fab.matrix` 的 `fp_construct` 依旧全 `false`。`build_gate()` 仍只认连接器采样 `verified`（D-014/D-016 不因本决策放宽），红线测试见 `tests\L0\test_fp_samples.py::test_build_gate_not_relaxed_by_fp_registry`。
  4. `tools\comp_fab.py` 里登记条目的 `source` 字段语义＝**仓库内真实存在的路径**（现为 `components/fp_samples.json`，`comp_fab_selftest` 会断言其存在）；登记来源另放 `origin:"registry"` + `sample_source`，别改回"登记表路径"以外的含义。
  5. `verified_at` 只在 G2 真机采样确认后填；初始表只许写真实提取到的样本（`source:"extract"`），禁止编造 Timestamp/Error Cluster 条目。
- 理由：连接器事实与前面板事实的**失败模式不同**（前者错 pattern/conId 会 6503/崩溃，后者错控件只是装配不出），验证门槛必须分开；分表还能让"采样缺口"在两个维度上分别可数（连接器 19 个待采 vs FP 5 类待采）。
- 影响：`comp_fab.probe/matrix` 的 `fp_sample` 证据＝登记表优先、提取件兜底；`tools\workorder.py` §3.5 仍以 samples.json 为权威（FP 登记只在 `comp_fab` 侧体现）；Z1 `fp_control_zoo.vi` 采到后按本决策登记。

## D-019｜A 轴仪器通道：先走 LabVIEW 原生 TCP 直连假仪器，32 位 NI-VISA 暂不引入

- 日期：2026-10-23（用户拍板："先不装，用 LabVIEW 原生 TCP 直连假仪器"）
- 背景：本机只有 64 位 VISA（System32\visa32.dll 8.0.7331.0 PE=x64），SysWOW64\visa32.dll 缺失、IVI\VISA\WinNT\Bin 为空；LabVIEW 2025 是 **32 位**，所以 isa.* 现在不可用。A 轴的验证目标是"读数→均值/标准差→CSV"这条链路，不必须绑死 VISA。
- 决策：
  1. **不装 NI-VISA 32 位 Runtime**（用户已决定）；A 轴先在 LabVIEW 侧用**原生 TCP**（TCP Open/Read/Write + 字符串）连假仪器验证读数链路。
  2. 假仪器用 	ools\instr\sim_server.py --serve --port 5099（TCP-SCPI，6 应答模式、4 类错误注入），命令行侧冒烟用 	ools\instr_cli.py query --host 127.0.0.1 --port 5099。
  3. 	ools\instr\scpi.py / isa_probe.py / 	ools\instr_cli.py 的离线实现**保留**（已过 L0 测试），等用户日后决定装 Runtime 再启用 isa.* 路径；VISA-over-TCPIP（TCPIP0::127.0.0.1::5099::SOCKET）留作备选，不做默认。
  4. 验收口径：A4（硬件轴）可以"LabVIEW 原生 TCP 直连假仪器"通过；文档与 docs\ACCEPTANCE_STATUS_zh.md 必须**显式标注真 VISA 未验证**，不得把 TCP 通过写成 VISA 通过。
- 理由：先证明"VI 能对外部通道读写、数值能回读比对"，这是 North Star 的关键；VISA 只影响仪器寻址方式，换成 32 位 Runtime 属可后置的运行时安装项。
- 影响：docs\MASTER_PLAN_v2_zh.md A 轴 spike（S1）改为 TCP 直连优先；docs\GUI_COLLECTION_ORDER_zh.md / SESSION_PLAN_zh.md 里"A 轴假仪器"阶段按本条执行；	ools\instr\visa_probe.py 仍可用于"装没装的探测"。

## D-020｜组件收货走「L1 机械核对 + 绝不置 verified」：端子**按名字**即契约，golden 只覆盖语义结构

- 日期：2026-10-24（wave-18）
- 背景：组件 VI 必须在 GUI 里造（D-014/D-018），但**造完之后的核对是纯机械的**——端子在不在、名字/方向/类型对不对、采样是否 verified、golden 有没有。此前没有工具，真机日只能"造完再看能不能进组件库"，返工成本最高；而计划（`labview-plan/v1`）是**按端子名**接线的，名字错一个就装配不上。
- 决策：
  1. 新增 `tools\component_intake.py` 作为唯一收货入口（零 COM）：读 registry 条目 + VI（`vi_ir.analyze`）+ `components\samples.json` + golden 目录，产出 `INTAKE.md` / `intake.json` / `REGISTRY_PATCH.json`，判定 `READY` / `BLOCKED` / `UNKNOWN_COMPONENT`（rc 0/3/4，用法错 2）。
  2. **端子按名字对齐**（不按下标）：缺 `TERMINAL_MISSING`、多 `TERMINAL_EXTRA`、方向 `DIRECTION_MISMATCH`、类型 `KIND_MISMATCH`、重名 `TERMINAL_NAME_DUPLICATE`、空连接器 `CONNECTOR_EMPTY` 一律 error；`UNKNOWN_KIND`（kind 不在规范集合）只是 warn。
  3. 类型先过 `samples.TYPE_MAP` 归一后再比（`I32`→`NumInt32`、`Error Cluster`→`ErrorCluster`、`Dbl Array`→`Array<NumFloat64>`），与 D-017 同一套 kind。
  4. 采样证据只认 `samples.lookup()` 的 verified（`verified_at` 非空，D-016）；golden 证据只认 `gen\verify\golden\components\<id>.json` 存在，指纹＝连接器 + 端子表（含 conNum）+ 前面板控件名 + 子VI 调用名，**不含 uid / heap 偏移**（语义指纹，可跨保存复现）。
  5. **本工具绝不写 registry、绝不置 verified**：`REGISTRY_PATCH.json` 只是登记材料；L2 MassCompile / L3 测试台证据只能真机拿（D-010）。`--apply` 只写 golden，且同一 VI 语义未变则指纹不变（幂等）。
- 理由：把"造完 VI → 能不能用"从人眼核对变成可复跑判定，并与 `workorder.py`（造前工单）、`comp_fab.py`（离线装配候选）、`components.py::gate`（放行门禁）串成闭环；不置 verified 是为了不让 L1 证据冒充 L2/L3。
- 影响：`docs\GUI_COLLECTION_ORDER_zh.md` 与 `docs\COMPONENT_AUTHORING_SOP.md` 的收货步骤指向本工具；离线门禁第 15 步（`COMPONENT_INTAKE_SELFTEST 16/16`）；registry 的 `verified` 仍只能由真机证据改。

## D-021｜registry 写回只允许「golden」：verified 是人的证据，不是工具的副作用

- 日期：2026-10-24（wave-19）
- 背景：`component_intake.py` 产出 `REGISTRY_PATCH.json`（含 `golden_rel`），但 registry 的 `golden` 字段仍要手抄；而 `components.py::gate`（D-010）判的是 **registry.golden 非空 + 文件存在**。不写回就会出现"intake=READY 但 gate 仍报 NO_GOLDEN"的自相矛盾状态（wave-18 落地当天实测到）。
- 决策：
  1. 新增 `tools\registry_patch.py` 作为**唯一写回入口**：`apply --patch <REGISTRY_PATCH.json> [--registry ...] [--dry-run] [--json]`；退出码 0 = APPLIED/NOOP、2 = 用法、3 = `REFUSED_*`、4 = `INVALID_*`；末行标记 `REGISTRY_PATCH=<action>`（`--json` 时标记走 stderr，stdout 保持纯 JSON）。
  2. **白名单只允许改 registry 条目的 `golden` 字段**（候选＝`patch.golden_rel` 或 `gen/verify/golden/components/<id>.json`）；`verified` / `terminals` / `vi_path` / `connector` 一律不许由本工具改写。patch 携带 `verified` 非假 → `REFUSED_VERIFIED_FORBIDDEN`（D-010：verified 只能来自真机 L2/L3 证据）。
  3. **契约守卫**：`patch.terminal_signature` 必须等于 registry 现算签名（方向/类型先过 `samples.TYPE_MAP` 归一、按 (方向,类型) 多重集排序、名字不参与）→ 不等即 `REFUSED_TERMINAL_DRIFT`（不许用 patch 改契约，D-020）；`vi_path` 不一致 → `REFUSED_VI_PATH_DRIFT`；组件已 `verified` 且已有 golden → `REFUSED_VERIFIED_GUARD`（不自动改写已放行组件）。
  4. **写盘方式＝文本级单行替换**：只改该组件块内的 `"golden":` 行；替换前后各做一次 JSON 解析校验，并断言其它组件逐字段不变、组件集合不变；保留 registry 的紧凑端子行格式（diff 只有一行）；幂等（已相等 → `NOOP` 不写盘）。
  5. `component_intake` 的 `REGISTRY_PATCH` 增补 `terminal_signature` / `golden_rel` / `golden_exists` / `verified:false` / `apply_cmd`，`next_steps` 给出写回命令。
- 理由：gate 放行条件里的"golden 非空"是**文件事实**，必须能从收货材料机械写回；但 verified 是**人的证据**，绝不能由离线工具写。把可机械的部分自动化，把判断留在边界外。
- 影响：离线门禁 20 → **21 步**（新增 `registry_patch` 步）；`docs\BASELINES.md` S0.23；`docs\COMPONENT_AUTHORING_SOP.md` 收货段；`tests\L0\test_registry_patch.py` 的端到端用例 `test_e2e_intake_patch_then_gate_loop` 证明「intake READY → 写回 golden → gate 只剩 NOT_VERIFIED → 模拟真机置 verified → gate 放行」。

## D-022｜North Star 的「PASS」必须是 A2/A3/A4 三条判据全 PASS；回归绿只叫 PASS_REGRESSION

- 日期：2026-10-24（wave-21）
- 背景：`tools\northstar_demo.py`（wave-21）原本把"门禁绿"直接当 `DEMO=PASS`。但门禁绿（G2 六步全 PASS + 批回归 n/n + 第二例读数正确）只证明 **A2（生成 VI 加载）/A3（运行读数正确）**；North Star 还要求 **A4 硬件轴**（读 10 次 → 均值/标准差 → CSV）。把回归绿叫"达成"是自证式通过，违反 D-010/D-015 的「未验证≠通过」。
- 决策：
  1. `northstar_demo` 结论扩到 **6 值**：`PASS`(0) 仅当门禁绿 **且** 验收判据 `NORTHSTAR_CRITERIA=("A2","A3","A4")` 全 `PASS`；`PASS_REGRESSION`(**5**) = 门禁绿但至少一条判据未 PASS；其余 `FAIL`(1)/`PLAN_INVALID`(4)/`BLOCKED_EVIDENCE`(3)/`BLOCKED_LV`(78) 不变。
  2. **交叉核对不许自造判定**：`crosscheck_acceptance(gate_dir)` 用 `importlib` 加载 `tools\acceptance.py`，复用其 `_criteria()` / `_select()` / `evaluate()` / `collect_metrics()`，把 `ctx.g2_dir` 指向本次门禁证据目录——判定规则只有一份，改判据只改 `acceptance.py`。
  3. **失败可解释、不崩**：交叉核对异常 → `{"checked": false, "error": "<type>: <msg>"}`，上层转 `PASS_REGRESSION`（rc=5）并给出手动命令；**绝不允许因为"核对失败"而报 PASS**。
  4. 报告渲染新增「验收判据（A2/A3/A4）」段（✅/❌/⛔/⏭ + evidence + 未 PASS 的下一步），`DEMO.md` 里能直接看出"差哪一条"。
- 理由：`PASS` 这个名字一旦能靠"回归绿"拿到，后面所有里程碑的"完成"都会失去可信度；宁可多一个 `PASS_REGRESSION` 状态把话说准。
- 影响：`tools\northstar_demo.py`（`EXIT_REGRESSION=5`、`NORTHSTAR_CRITERIA`、`crosscheck_acceptance`、render 新段、selftest 18→24）；`tests\L0\test_northstar_demo.py` 18→20 例（`test_ready_with_green_gate_is_pass_regression`、2 例坏证据降级）；离线门禁 `demo` 步的标记仍是 `NORTHSTAR_DEMO_SELFTEST=PASS`，无需改门禁结构。

## D-023｜A4 判据必须读「机器可核对的证据」，不许手工打勾

- 日期：2026-10-25（wave-23）
- 背景：D-022 把 `PASS` 收紧到 A2/A3/A4 全 PASS，但当时 `tools\acceptance.py` 里 **A4 是 `runner=None` + 静态 `blocked`** ——这条判据永远不可能变 PASS，`northstar_demo` 的 `PASS` 也就永远不可达（只能 `PASS_REGRESSION`）。结构死点，得补上"证据从哪来"。
- 决策：
  1. **A4 由 `acceptance.py` 自己的 runner 判**（`runner_northstar_a4`），证据是单文件 JSON `northstar-a4/1`，默认路径 `gen\verify\northstar\a4.json`，可用 `--a4-path` 或环境变量 `NORTHSTAR_A4_EVIDENCE` 覆盖。
  2. **证据里必须有两类互相独立的真值**：`instrument.known_values`（仪器设定/说明书值，**不许从 CSV 反推**）+ 生成 VI 跑出来的 `readings.csv`；判据 = 行数一致 + 逐点一致（容差 1e-6）+ 均值/标准差与 CSV 独立算出的相符（`summary` 若给出）。`vi_path` 必须指向真实存在的 VI，证明"是生成的 VI 跑出来的"。
  3. **读证据 ≠ 造证据**：`tools\northstar_a4.py` 只负责"记"（`--record`）和"查"（`--check`，直接调 `acceptance.evaluate` 判 A4，不复制判定规则）；证据里的 `recorded_at` 是时间戳，`--check` 不信任任何"自称 PASS"。
  4. **缺证据 = BLOCKED（不是 FAIL、更不是 PASS）**；证据格式错/契约不符 = FAIL。与 D-010/D-015/D-022 一致。
- 理由：A4 是 North Star 唯一"软"的一条（需要真机/真数据），最容易变成"人说自己过了"；把它压成 `{已知值, VI, CSV}` 三件可机械核对的东西，才能让 `PASS` 这个名字可审计。
- 影响：`tools\acceptance.py`（`A4_SCHEMA`/`A4_DEFAULT`/`A4_MIN_SAMPLES`/`a4_evidence_path`/`_read_csv_pairs`/`runner_northstar_a4`/`--a4-path`，A4 改 runner、`_blocked_evidence` 删 A4 分支）；新增 `tools\northstar_a4.py`（record/check）；`tests\L0\test_acceptance.py` 21→28 例（A4 7 例）、新增 `tests\L0\test_northstar_a4.py` 7 例；`tests\L0\test_northstar_demo.py` 新增"绿门禁 + A4 证据 → PASS rc=0"。

- 日期：2026-10-25（wave-28，G2 前演练发现）
- 背景：`tools\s1_record.py` 的契约是"**六步**全 `pass` 才写 S1"，但 `tools\g2_gate.py` 里 `skeleton` 步是 `required=False`（E1 连接器迁移实验，本机无 LabVIEW 时恒 `blocked` rc=78）。G2 演练（合成绿证据 + `after_g2 --dry-run`）实测：`after_g2.classify` 判 **PASS**，紧接着 `s1_record` 报 `S1_RECORD=REJECT rc=3 … skeleton: blocked` —— 真机日会出现"判定通过却回填不了 S1"。
- 决策：
  1. **S1 必需步骤 = `setup / list / batch / golden / vibe` 五步**（`REQUIRED_STEPS`），`skeleton` 降为可选步骤（`OPTIONAL_STEPS`）。
  2. 必需步骤 `fail/blocked/missing` 或 `exit_code≠0` → 仍 `rc=3` 拒写（不变）。
  3. `skeleton` 的 **`blocked`/`missing` 只警告不阻写**（stderr `[S1][warn]`，说明"属实验项，不计入 S1 阻写"）；`skeleton` 的 **`fail`/`error` 仍拒写**（fail 是"验证失败"，与"未验证"不同，与 D-010/D-015 一致）。
  4. `tools\after_g2.py::classify` 的语义不变（skeleton blocked 只记理由）——两个工具的"阻塞边界"从此一致。
- 理由：S1 记录的是"可信 27/27"，由前五步证明；skeleton 是连接器迁移实验，本机无 LabVIEW 时**必然** blocked，把它当硬门会让 S1 永远写不进去（或逼人手工改 BASELINES，违反 D-021 的"唯一写入口"精神）。
- 影响：`tools\s1_record.py`（`REQUIRED_STEPS`/`OPTIONAL_STEPS`/`GATE_STEPS`/`STATUS_FAIL`/`STATUS_ERROR`/`gate_warnings()`）、`tests\L0\test_s1_record.py`（20→**25 例**：缺 `vibe` 拒写替代"缺 skeleton 拒写"；新增 skeleton blocked/缺步放行 + fail 拒写 3 例）、`docs\G2_DAY_CHECKLIST_zh.md` §4/§5 措辞。

---

## D-025｜采样日登记器 `sample_register`：按签名匹配组件，登记 ≠ 可造（2026-10-25 wave-29）

**背景**：采样日要在 `gen\templates\` 下造 4~6 个采样 VI（`docs\GUI_COLLECTION_ORDER_zh.md`），
然后对每个 VI 手工跑 `tools\samples.py add --vi ... --id ...`——id 要记对、签名对不对得等工具拒。
漏一个、记错一个，都会在门禁/G2 之后才暴露。

**决定**：
1. 新增 `tools\sample_register.py`：`scan --from gen\templates` 扫 `sample_*.vi`，用
   `tools\vi_ir.py` 解析 → 得签名 → **与 registry 组件签名精确比对**（`samples.component_signature`，
   D-016 口径）→ 唯一匹配才登记；多个匹配报 `AMBIGUOUS` 要求 `--map` 显式指定，**绝不猜**；
   零匹配报 `UNMATCHED`。
2. 登记前复算签名、写盘前跑 `samples.check_samples()`；**不写 registry、不改 `verified`**
   （登记 ≠ 可造，D-010/D-016 不变）。
3. 幂等：同 `sample_vi` 同 `verified_at` → `ALREADY_REGISTERED`，不重复写、不改字节；
   无可写内容时不写盘（不创建空 `samples.json`）。
4. `--verified-at` 仍必须由 G2 当天人工给出：工具不会自己"发通过"。
5. 单条登记的唯一规范仍是 `tools\samples.py add`；本工具只做"批量 + 自动对 id"一层，
   判定逻辑全部复用 `samples.py`（不在第二处复制）。

**理由**：D-014 要求连接器 `(Pattern, conId)` 只能从同类型组合的 GUI 模板成对复制；本工具从
**采样 VI 本体**读回 Pattern/conId，等价于把"复制"这一步机器化，比手抄更不易错。
签名匹配是唯一能自动确定"这 VI 该登记给哪个组件"的机械依据（端子名不是契约，D-016）。

**影响**：`tools\sample_register.py`（新增，`selftest` 11 项）、`tests\L0\test_sample_register.py`
（13 例）、`tools\offline_gate.py`（23→**24 步**）、
`docs\skills\labview-template-extract\references\sample-registration.md`（加"一条命令登记全部"）。

**边界**：不判断 VI 是否"真能跑"（G2/C 轴的事）；不替代 `samples.py validate`；
`gen\templates\` 里不叫 `sample_*.vi` 的文件不会被扫到（命名即契约）。

## D-026｜（2026-10-25）`plan_assemble.build()` 的采样表绑定：显式传 `default_gate` 也必须带上 `samples_path`

**背景**：`tools\plan_assemble.py::build()` 的签名是
`build(plan, *, registry, samples_doc, fp_doc, root=REPO, gate_fn=None, plan_path=..., samples_path=None)`。
`gate_fn` 缺省时它构造 `lambda reg, cid: default_gate(reg, cid, samples_path)`；但调用方若**显式**传
`gate_fn=default_gate`（很自然：想在装配层复用默认门禁），旧代码 `gate_fn = gate_fn or (...)` 就会跳过闭包，
`default_gate` 内部回落到仓库默认 `components/samples.json` —— 于是"传了 `samples_path` 却不生效"，
采样日刚登记完仍报 `SAMPLE_MISSING`（wave-30 测试 `test_sample_register_then_assembly_ready` 实际抓到）。

**决定**：
1. `build()` 的绑定条件改为 `if gate_fn is None or gate_fn is default_gate:` 都绑定本次 `samples_path`；
   传自定义 `gate_fn` 时仍完全交给调用方（不越权）。
2. 采样日链路必须有端到端测试（`tests\L0\test_sampling_chain.py`）：真实采样 VI → `sample_register` →
   `plan_assemble` 判 **READY**；这是"登记生效"的唯一机器证据。
3. 测试里 `plan_validate` 的类型名用 registry 旧名（`DBL`），计划 `verdict` 用 `plan_only`（`blocked` 会被
   `SELF_CLAIMED_BLOCK` 拦）；这些是**契约事实**，不是测试妥协。

**理由**：`samples_path` 是"这次用哪张采样表"的唯一权威（D-016）；被静默忽略会让工具给出与证据相反的结论，
比直接报错危险得多。

**影响**：`tools\plan_assemble.py`（绑定条件 + 注释）、`tests\L0\test_sampling_chain.py`（新增 5 例）。

**边界**：不改 `gen\scripts\components.py::gate` 的判据；不放宽 `verified`（D-010/D-016 不变）。


### D-028：LabVIEW 在场性"问不出"时必须判 blocked（未验证），不许折算成"不在场"或"在场"

- **规则**：`tools/g2_gate.py::host_snapshot()` 现在返回 `labview_probe ∈ {ok, denied, unavailable}`
  与 `labview_probe_detail`；`labview_processes` 在探测不可信时为 `None`。
  `labview_step_blocked()` 在 `probe != "ok"` 时同样闸住（blocked + rc=78），标记改为
  `BLOCKED_UNKNOWN=…（含 --force-lv-steps 建议）`。
- **为什么**：DSH 沙箱是 Low IL 受限令牌。实测（2026-10-25）：
  `Get-Process` 只能看到 36 个**同级及更低**完整性进程，LabVIEW（Medium IL）不可见；
  `tasklist /FI "IMAGENAME eq LabVIEW.exe"` 直接 `Access denied`；`Get-CimInstance Win32_Process` 拒绝访问。
  也就是说 `labview_processes == 0` 在受限环境里**证明不了"没开"**，只是"问不到"。
  若按"0 = 没开"处理，会把有人值守的 G2 误判成 blocked；若按"0 = 没开也无所谓"处理，
  正常环境又会漏跑。两者都会让 D-010/D-015「没验证 ≠ 通过」失效。
- **取舍**：宁可判"未验证"也不猜。确认已开 LabVIEW 时加 `--force-lv-steps` 真跑本步。
- **证据**：selftest 25 → **34** 项；`tests/L0/test_g2_gate.py` 新增
  `test_unreliable_labview_probe_is_blocked_not_failed`、`test_labview_probe_classification`；
  实测 `g2_gate --only setup` 在探测被拒时 **0.8s** 返回 `rc=78 / BLOCKED_UNKNOWN`（不再空等 30~60s 判红）。

### D-027：`g2_gate` 的 setup 步在 LabVIEW 不在场时判 blocked（未验证），不判 FAIL

- **规则**：`tools/g2_gate.py` 的步骤声明 `needs_labview`（目前仅 `setup`）；运行时若 `host_snapshot()["labview_processes"] == 0`，该步**不执行**，直接记 `status=blocked`、`rc=78`、`marker="BLOCKED_LV=LabVIEW.exe 不在场（未启动）"`。`--force-lv-steps` 可强制真跑一遍（想看真实报错时用）。
- **为什么**：`setup_check.py` 在 COM 不可用时只能 `RESULT=FAIL`/rc=1，它分不清"环境坏了"与"LabVIEW 根本没开"。若 `g2_gate` 原样转发成 FAIL，`after_g2.classify` 会判 `FAIL`（像回归坏了），而真相是**整场未验证**——违反 D-010/D-015「没验证 ≠ 通过、也不等于失败」。
- **其余步骤**不靠这道闸：`batch_run.py` / `vibe.py` / `exp_skeleton_connector.py` 各自有 `guard_labview()`，无宿主时自报 `BLOCKED_LV`/rc=78 或 rc=0+BLOCKED 标记，判定逻辑仍归各自工具所有（本闸不替它们判通过）。
- **实测**（2026-10-25，本机无 LabVIEW）：全量 `g2_gate` → `setup` blocked 0.0s、`list` pass、`batch` blocked 0.7s、`golden` pass、`vibe` blocked、`skeleton` blocked，`exit=3`（有 blocked 无红）**共 3.3s** 而不是干等 30 秒；`after_g2.classify` → `BLOCKED`。
- **附带修正**：`tools/after_g2.py::classify(gate_dir)` 接受 `str`（内部先 `Path(...)`），避免其他工具传字符串时 `str / "summary.json"` 抛 TypeError。

### D-029：G2 的 COM 步骤必须在**普通用户令牌**下执行；受限令牌（沙箱）下 COM 不可用是预期

- **事实**（2026-10-25 实测，本机 LabVIEW 2025 32 位）：
  - ActiveX 自动化服务器的 CLSID `{9A872070-0A06-11D1-90B7-00A024CE2744}` **只注册在 32 位视图**
    （`HKLM\SOFTWARE\WOW6432Node\Classes\CLSID\…\LocalServer32` =
    `C:\Program Files (x86)\National Instruments\LabVIEW 2025\LabVIEW.exe /Automation`），
    64 位视图没有该 CLSID → 64 位 Python 用 `win32com` 永远创建不出来（同机实测 46.8s 后
    `-2146959355 服务器运行失败`）。
  - 仓库里正确的桥是 **`C:\Windows\SysWOW64\cscript.exe`（32 位）** + `GetObject("", "LabVIEW.Application")`，
    `setup_check.py`、22 个 `.vbs`、`gen\scripts\lvibe_config.py::cscript()` 都走这条；Python 侧只做文件级 VI 操作。
  - 即使在 32 位视图下，从 DSH 沙箱（Low IL）里跑 `setup_check.py` 的 COM 探针仍失败：
    `FAIL=429 ActiveX 部件不能创建对象`（30s 后）。同时 `tasklist`/`CIM` 被拒、`Get-Process` 只见同级进程
    → 受限令牌下**无法**可靠完成 COM 激活。
- **规则**：G2（`g2.bat` / `tools\g2_gate.py`）必须由用户在自己的普通 PowerShell/资源管理器里启动；
  Agent 侧只在离线步骤（setup 的静态部分、list、golden、after_g2 的证据判读）介入。
  不要把"沙箱里 COM 失败"当成环境故障写进证据；`g2_triage` 的 `COM_NOT_AVAILABLE` 只有在
  **普通令牌**跑出来的证据上才算问题。
- **影响**：`docs\G2_RUNBOOK_zh.md`/`docs\SESSION_PLAN_zh.md` 的“谁在跑”必须写清楚：**用户跑 G2，Agent 读证据**。

## D-030 真实 G2 证据的保留策略：判定摘要入库，日志不入库（2026-10-25，wave-35）

**背景**：`.gitignore` 原先整目录忽略 `gen/verify/g2_*/`。这带来一个隐患——S1 基线的唯一证据来源
（`summary.json` 的六步状态 + `PASSBACK.md` 的 6 行回贴材料）永远不会进 git，`docs/BASELINES.md` 的 S1
只剩一段人写文字，事后无法用仓库自证"那天真的跑过 27/27"。

**裁决**：
1. `gen/verify/g2_*/summary.json` 与 `gen/verify/g2_*/PASSBACK.md` **入库**（体积小、判定唯一出处）。
2. 逐步日志（`setup.log`/`batch.log`/…）、`TRIAGE.md`、批次产物仍**不入库**（可重跑、体积大）。
3. 规则写法：必须先 `gen/verify/g2_*/*`（忽略目录内容）再 `!` 反转两个文件；**不能**写 `gen/verify/g2_*/`
   （整目录被忽略时 `!` 反转不生效，git 不会下探）。
4. 假证据只许写 `gen/tmp/`；另加 `gen/verify/g2_*fake*/` 兜底忽略，防止演练脚本误写进真证据目录。
5. 规则本身用 `tests/L0/test_gitignore_policy.py`（`git check-ignore --no-index`）钉住——测的是**仓库真实规则**，
   不在测试里复制规则表。

**影响**：真机日之后 `git add` 会自动带上那两份证据；commit 时人只挑"是否要留这一跑的证据"，不再需要手抄 sha256。
**未验证**：真实 G2 证据从未产生，规则只在合成路径上验过（`git check-ignore` + 一次真实文件 `git status`）。

## D-031 采样与组件实现优先复用现成 VI（donor-first），签名以现成 VI 为准（2026-10-25，wave-37）

**背景**：采样日要在 GUI 里手画 5~13 张采样 VI（估 42 分钟），组件还要再做 4 张（估 80 分钟）。
wave-37 的 `tools/donor_finder.py` 实测了一个此前没量过的事实：把 `vi.lib` 里**现成**的 VI 用
`vi_ir` 读出来，就能直接得到 `(Pattern, conId)` 与端子表——也就是说"连接器证据"完全可以来自
NI 已发布、已能加载的 VI，而不必先自己画一张。

**实测（`vi.lib\Instr` 全量 33 个可读 VI，对照 19 个组件签名）**：精确命中 **0**，近似 16，无 donor 3。
原因是那 19 个签名是我们**自己发明**的 API 形状；而现成 VI 的真实形状是：
`0x10/4802`(3 端子 F64)、`0x28/4805`(4 端子)、`0x42/4808`(5 端子)、`0x78/4815`(5 端子)、`0x108/4833`(14 端子)、
`System Exec.vi` 11 端子、`Easy VISA Write & Read.vi` 9 端子 `0xD0/4826`。

**裁决（原则，不是立刻改表）**：
1. 采样一律先跑 `tools/donor_finder.py`：有 `EXACT_DONOR` 就复制 donor 当采样件并登记（`copy_command` 已给全命令）；
   `NEAR_ONLY` **不得**当采样证据（签名不同，D-014/D-016），只能做"重对齐"的参考。
2. 组件的最终签名应尽量**对齐到可复用的现成 VI**（这样组件实现 = 复制/薄包装，避免 80 分钟 GUI 制作）；
   但改 registry 的 19 条签名会牵动 golden、`acceptance` 的 A4、`plan_validate` 的类型名与已写测试，
   **属于用户可见的契约变更，须先获用户确认**（本轮只出证据与工具，不擅自改表）。
3. 在获得确认前，`registry.json` 保持现状；采样日按 `docs/GUI_COLLECTION_ORDER_zh.md` + `donor_finder` 结果执行。

**影响**：如果第 2 条获批，P0 组件可从"GUI 造 4 张 VI"变成"复制 4 个现成 VI + 跑 `component_intake` / `registry_patch`"，
人类 GUI 时间预计从 ~122 分钟降到 ~15 分钟（G2 12 分钟 + 复制验证）。**未验证**：复制来的 vi.lib VI 放进
`components/vi/` 后 `gate`/`comp_fab` 是否能放行（需要一次真机加载确认）。

---

## D-032 组件签名对齐到真实 donor VI（D-031 第 2 条执行记录）

**日期**：2026-10-25（wave-38）｜**依据**：D-031 第 2 条，用户已批准"把 P0/P1 组件签名对齐到现成 vi.lib VI"。

**做了什么**：新增 `components/donor_map.json`（19 个组件逐条 `donor` / `no_donor`，含 `dir_overrides`、`required_overrides` 与理由）
与 `tools/registry_align.py`（零 COM：读 donor 的 `vi_ir` 端子表 → 重写 `registry.json` 的 `terminals`，并写入
`implementation{kind:vilib_copy, donor_vi, pattern, con_id, terminal_count}`）。`--apply` 只做文本级单块替换，
写盘前 `json.loads` 自检并断言 `verified`/`golden` 未被改动。

**已对齐的 10 个**（real donor → 真实端子数 / `(Pattern, conId)`）：
`python.exec_capture`·`python.exec_json` → `System Exec.vi` 11 端子 `0x78/4815`；
`visa.open` → `Easy VISA Open.vi` 4 端子 `0x28/4805`；`visa.write` → `Easy VISA Write.vi` 6 端子 `0x60/4812`；
`visa.read` → `Easy VISA Read.vi` 7 端子 `0x60/4812`；`visa.query` → `Easy VISA Write & Read.vi` 9 端子 `0xD0/4826`；
`file.write_text` → `Write Characters To File.vi` 5 端子 `0x50/4810`；`file.read_text` → `Read Characters From File.vi` 8 端子 `0xA0/4820`；
`file.write_csv` → `Write Delimited Spreadsheet (DBL).vi` 10 端子 `0x108/4833`；`file.read_csv` → `Read Delimited Spreadsheet (DBL).vi` 14 端子 `0x108/4833`。

**未对齐的 9 个**（保持自研形状，逐条写理由）：`visa.close`（`_visa.llb` 里只有基元节点）、`net.tcp_send_recv`（TCP Write/Read 各 12 端子且单向，无单一 donor）、
`util.wait_ms`/`util.elapsed_ms`（基元节点无 donor）、`visa.measure`/`stats.mean`（组合语义，`Mean (DBL).vi` 缺标准差）、`parse.float_list`/`assert.compare`/`string.compare`（组合逻辑）。

**口径（必须遵守）**：
1. **端子名 = donor 端子名**，原样保留（含默认值括号，如 `file path (dialog if empty)`、`timeout (10sec)`、`write buffer ("*IDN?")`）。不再用我们发明的短名。
2. `type` 仍用 registry 旧词表（`DBL`/`Dbl Array`/`I32`/`U32`/`U16`/`String`/`Path`/`Bool`/`Timestamp`/`Error Cluster`/`VISA Refnum`），
   由 `samples.KIND_TO_TYPE` 反查；vi_ir 的 `Cluster` **仅当端子名以 `error` 开头**时写成 `Error Cluster`（不猜普通簇）。
3. `required` 由 `required_overrides` 显式给（关键输入必填、开关/默认值/error cluster 一律可选），不做启发式发明。
4. 对齐的可信度上限：`REGISTRY_ALIGN` 只证明"端子表与 donor 的 `vi_ir` 读数一致"，**不等于**组件 VI 已存在或可加载——那仍要 `component_intake` + G2。

**连带影响（本轮一并处理）**：`tools/workorder.py` 增 `U32`、`tools/comp_fab.py::_gui_control_name` 增 U32/U16、
`tools/sampling_worksheet.py` 改按 `error` 前缀识别错误端子；`tools/northstar_orchestrate.py` 的端子名匹配需从短名改为
"归一化 + 别名"；`gen/verify/acceptance_plan.json`、`docs/G2_SAMPLING_WORKSHEET_zh.md`、相关 47 个测试夹具需按真实形状重生成/更新。

**收益**：真机日 GUI 工作从"手画 4 张组件 VI（约 80 分钟）"变成"复制 4 个现成 vi.lib VI"，采样也可直接复制同签名 donor；
**未验证**：复制进 `components/vi/` 的 vi.lib VI 能否被 `gate`/`comp_fab` 放行、`call_plan` 生成的调用是否 6503 干净——都要一次真机确认。

---

## D-033｜免 GUI 采样：把"现成 vi.lib VI 复制成采样件"（wave-39）

**背景**：D-031 让 19 个组件里的 10 个签名直接等于现成 vi.lib VI。既然采样件的唯一用途是"提供
一条真实 (签名 → Pattern/conId/端子序) 证据"，那么这 10 个最便宜的采样件就是**那些 VI 本身**，
不必再让人在 GUI 里手画一遍。

**决策**：

1. 新增 `tools/donor_stage.py`：读 `components/donor_map.json` + `components/registry.json`，
   把 10 个 donor 复制到 `gen/tmp/<stage_dir>/sample_<id>.vi` 并给出 `samples.py add` 命令。
   末行 `DONOR_STAGE_PLAN=OK stageable=<n> already=<n> no_donor=<n> donor_missing=<n>`。
2. **许可证边界（硬约束，写在代码里）**：NI vi.lib 内容只允许落在 `gen/tmp/`（gitignored，不入库、
   不分发）；`--stage` 必须显式 `--allow-ni-copy`，目标越出 `gen/tmp/` 一律
   `REFUSED_OUTSIDE_GEN_TMP`（rc=3）。`gen/templates/` 仍只放自建/提取模板。
3. **复制 ≠ 验证**：`--check` 只核对"复制后端子数与 donor 一致"；`samples.py add` 仍要求
   `--verified-at`，`components.registry` 的 `verified` 仍只由 G2 后的 `component_intake` 翻转，
   `gate`/`comp_fab` 不放宽（D-010/D-016 不变）。"省事"只省 GUI 时间，不省验证。
4. 采样队列（`tools/next_action.py` 的 sampling 阶段）**先**跑 `donor_stage.py`：能免 GUI 的直接
   登记，剩 9 个无 donor 的组件（`visa.close`/`net.tcp_send_recv`/`util.wait_ms`/`util.elapsed_ms`/
   `visa.measure`/`parse.float_list`/`stats.mean`/`assert.compare`/`string.compare`）才走 GUI 工单。

**实测（本机）**：`DONOR_STAGE_PLAN=OK stageable=10 already=0 no_donor=9 donor_missing=0`；
`--stage --allow-ni-copy --check` → `DONOR_STAGE=APPLIED staged=10 failures=0`、
`DONOR_STAGE_CHECK=PASS ok=10 fail=0 missing=0 skip=9`。

**违背/坑**：`tempfile.mkdtemp()` 在沙箱里建的目录后续 `mkdir` 报 `WinError 5`（0700 ACL 与沙箱
冲突）→ 统一改用 `gen/tmp/` + uuid 后缀 + 普通 `mkdir`；`xcopy` 在 PowerShell 下会被别名成
`Copy-Item`（不吃 `/Y`）→ 文档只给 PowerShell 写法。

**未验证**：复制来的 vi.lib VI 能否被 `component_intake`/`call_plan` 真正加载运行（要真机）；
`gen/tmp` 里的 NI 副本是否会被 `.gitignore` 之外的工具带出去（分发前须 `--check` 扫一次）。

### 落实（同日第二段：真的登记了 14 条证据）

**关键发现：不必复制**。`tools/samples.py add --vi "<LabVIEW 根>/vi.lib/.../XXX.vi"` 直接就能读，
登记出来的 `sample_vi` 是 NI 安装目录的绝对路径——证据在 NI 那边，仓库里不需要任何 NI 副本。
于是 `donor_stage` 的复制能力降级为"离线/无安装环境时的备用"，主路径变成"直接引用"。

实测登记（本机 LabVIEW 2025 32 位）：

| 类别 | 数量 | 来源 |
|---|---|---|
| 连接器采样（samples.json） | 10 | `System Exec.vi`、`Write\|Read Characters To\|From File.vi`、`Write\|Read Delimited Spreadsheet (DBL).vi`、`Easy VISA Open\|Write\|Read\|Write & Read.vi` |
| FP 控件采样（fp_samples.json） | 4（新增） | `Easy VISA Open.vi` 的 `resource name`/`VISA refnum`/`error in (no error)`/`error out` |

结果：`samples.py validate` → 覆盖 **10/19** 组件（其余 9 个无 donor）；`fp_samples.py validate` →
`total=6 verified=0 problems=0`；装配报告里 visa.* 的 FP 证据从 `missing` 变成 `unverified`
（差的就是 G2 那一次真机确认，没被绕过）。

**为了登记成功，修了两处真实口径 bug（都是"同一件事三套判定"）**：

1. `tools/samples.py`：`sample_from_vi()` 原来直接用 vi_ir 的原始类型名，于是
   `Cluster`（error 簇）与 registry 的 `ErrorCluster` 对不上、引用类端子方向是 `None`。
   改为 `_canon_kind()`（error 前缀 → `ErrorCluster`）+ 新增 `dir_hints` 参数（只补 `None`，
   绝不覆盖 vi_ir 读数），`cmd_add` 用组件声明的方向兜底。
2. `tools/fp_samples.py`：同样问题（FP 里的 error 簇被写成 `Cluster`），加 `canon_fp_kind()`
   并在 `find_fp` / `collect_fp_objects` / `validate_doc` 三处统一使用。
3. 顺带修 `samples.validate_samples` 的 `priority`：原来只认硬编码 `P0_IDS`（6 个），
   现在**registry 有 `priority` 就以 registry 为准**，没有才兜底。

**测试口径修正（3 条）**：`tests/L0/test_samples.py` 里三条"针对真实仓库采样条数"的断言改成数据驱动
（覆盖集合、`samples_needed`、P0 计数），并把"空仓 lookup"改用 `fs_empty_samples()` 夹具体，
不再依赖仓库当前有多少条采样。

**仍未验证**：`sample_vi` 为 NI 安装绝对路径 → 换机/换 LabVIEW 大版本后这些路径可能失效
（`samples.py validate` 不校验文件存在性，靠 `fp_samples.validate` 与 G2 真机读回兜底）；
`verified_at` 仍全为 null，`gate`/`build_gate` 仍不放行。

**落实（同日第三段：把"多套判定"收敛到 vi_ir 一处）**——登记 14 条证据时撞到第 3、4 处同源分歧，
根因不在样本侧而在 IR 侧，故修 IR：

1. `tools/vi_ir.py`：复杂 CONP（Refnum 端子常见）读不出连接器子槽位 `Flags` 时方向原为 `None`；
   现用 `fPDCO.objFlags` 的指示器位兜底判方向，并留 `direction_from_objflags` degradation 供审计。
   实测 `Easy VISA Open.vi` 的 `VISA refnum`：`None` → `output`（与 registry 声明一致）。
2. `gen/scripts/call_plan.py`：签名原样用 vi_ir 原始类型名 → 与 `samples.json` 的 `ErrorCluster`
   不同构。新增 `canonical_kind()`（error 前缀 Cluster → ErrorCluster），并让 `build_plan()`
   在算签名前补 `name`（terminals 只有 `label` 时名字为空会退化回 `Cluster`）。
3. 效果：`samples.json` 的 10 条连接器采样与 `call_plan` 现算签名逐字节一致
   （`tests/L0/test_call_plan_v2.py::test_samples_json_signature_alignment` 转绿）；
   `tests/L0/test_workorder.py` 的"注册数=0"陈旧断言改为数据驱动。

教训（备查）：同一概念在多个工具里各自判定，迟早漂移；类型/方向的唯一权威是 `tools/vi_ir.py`，
其余工具只做**映射**（名字可以不同，规则必须只有一份）。

## D-035｜2026-11-02 wave-40：采样证据必须回读（文件还在 + 签名未漂移）

**问题**：`components/samples.json` 的 `sample_vi` 允许直接指向 NI 安装目录的绝对路径
（D-033：不复制入库）。`samples.py validate` 只比签名、从不打开文件 → 换机、升级 LabVIEW、
清理 `gen/tmp` 之后，证据会**静默失效**，而报告仍说"覆盖 10/19"，人以为证据在。

**裁决**：

1. `validate` 默认逐条回读采样 VI（`--check-files` 默认开，`--no-check-files` 可关）：
   `ok` / `missing_file` / `unreadable` / `signature_mismatch`（含 `conId` 漂移），输出
   `证据文件回读：problems=N（ok=…）` 与逐条 `✗`。
2. **退出码分层**：缺证据＝预期（rc=3，离线常态）；**证据烂了＝事故（rc=1）**。
   两者不能混为一谈——一个是"还没做"，一个是"做过的坏了"。
3. 回读**绝不写盘**、绝不动 `verified_at`（`test_verify_entries_never_touches_verified_at` 锁死）。
4. `fp_samples.py validate` 早已有 `missing_file` 检查，口径对齐；连接器侧此前是缺口，现补齐。

**实测**：`samples.py validate` → `证据文件回读：problems=0（ok=11）`，其余 9 个组件仍缺采样（rc=3）。
**未验证**：换机/换 LabVIEW 版本后的路径失效场景，只用"人为改路径"的测试模拟过。

**遗留（已知、未修）**：`samples.py add --json` 目前不输出 JSON（`cmd_add` 忽略该开关，
只打印日志行）；测试与脚本一律读回写盘文件，不依赖它。要修就改成"json 模式日志走 stderr"，
属行为变更，留待与 `--json` 全家桶一起统一。

## D-036｜2026-11-02 wave-42：FP 控件克隆先做"计划器"，不做"构造器"

- 日期：2026-11-02（wave-42）
- 背景：M4-a 造组件 VI 需要前面板有 `String/Path/Boolean/Array/Cluster/Refnum` 控件，现状只有 NumFloat64 骨架 + GUI 手工。想离线搬控件，必须先知道"控件在文件里是几处"。
- 决策：
  1. **先固化事实**：一个控件是**三处协同对象**——前面板 `<fPDCO>`（`gen/extract/skeleton/skl_FPHb.xml:87`，内含 `ddo`/`partsList`/`label`）、框图 `<fPTerm>`（`skl_BDHb.xml:13` 的 `termList`，靠 `<dco uid=…>` 指回 fPDCO）、连接器 `<ConnectionDCO>`（`skl_FPHb.xml:554` 现为空）。三者 uid 必须同一张表分配，**只搬其一必坏**。
  2. **只交付计划器**：`tools/fp_clone_probe.py` 输出 uid 重编号计划（按上一块实际占用递推，块内相对间距不变）+ 计数增量 + `blockers`；**不写 .vi**。`ready` 在 `NEEDS_TYPE_IMPORT` 存在时恒为 false。
  3. **类型导入是硬前置**：`typeDesc TypeID(k)` 是每 VI 自己的 VCTP 索引；不实现"选中类型写进 target 并重编号"，任何克隆产物都打不开。因此 `fp_construct` 保持 false（D-018），`build_gate()` 不放宽。
  4. **顺序**：类型导入工具 → `fPTerm` 生成 → 拼装 `fp_construct` → 静态回读断言 → 真机 `save_vi` + 加载 + 跑一例，最后才改 D-018。
- 理由：只搬 `<fPDCO>` 会得到"前面板有控件、框图上没端子、连接器也空"的半成品，而这类半成品在 LabVIEW 里表现为 5005/6503 甚至崩溃（uid 重复直接崩），无法用离线门禁区分"我搬错了"和"类型没导"。
- 实测：`FP_CLONE_SELFTEST=PASS 16/16`；`sub_add_template → skeleton` 计划出 uid 217/233/249、计数 3→5、blockers=`[NEEDS_TYPE_IMPORT]`。
- 影响：离线门禁 27 → **28 步**（新增 `fp_clone` 步）；`docs\BASELINES.md` S0.45；`docs\review\FP_CLONE_FEASIBILITY.md`；`tests\L0\test_fp_clone_probe.py` 15 例。
- 未验证：`partsList` 里的 `ImageResID` 跨 VI 是否通用；控件 `bounds` 直接抄 donor 会重叠（不影响功能，影响"人看一眼"）。

### 落实（wave-43）：类型导入计划器 `tools/vi_type_import.py`

第 4 条的第 1 步已落地（**仍不写 .vi**）：

- 接口：`load_types(vi)`（走 `vi_ir.analyze(with_types=True)`）、`type_signature(defn)`/`type_key(defn)`（结构指纹 + `Label`）、`plan_import(target, donor, picks)`、`rewrite_type_descs(text, mapping)`、`render_types_xml(appended)`；CLI `--target-vi --donor-vi --pick/--pick-all --apply-to --json --out --selftest`，末行 `VI_TYPE_IMPORT=READY|BLOCKED picks= closure= reuse= append= new_count=`。
- 口径（三条，都是"宁可少做也不静默错"）：
  1. **闭包优先、父类型在前**：`picks` 的传递闭包（按 donor 表顺序）全部导入，否则子类型索引悬空。
  2. **同指纹才复用**：指纹 = `Type + 归一化 attrs（去 Label）+ 子类型列表`，**外加 Label**。`FlatTypeID.Label` 就是控件名，标签不同却复用 = 把控件静默改名。
  3. **子类型 TypeID 就地改写**：追加的 `TypeDesc` 文本里 `TypeID="k"` 按映射重写；`--apply-to` 能把任意 XML 片段里的 `TypeID(k)` 一起改（下一步 `fp_construct` 拼 FPHb/BDHb 片段要用）。
- 实测（真模板）：`skeleton_io.vi`（6 类型）× `sub_add_template.vi`（6 类型）→ 三个 connector roots 全**复用**（0→3、1→4、2→5），零追加，`READY`。这正是"两个模板控件类型相同"的真相，也说明**追加分支必须靠合成用例覆盖**——自检里已加 5 条合成断言（子 TypeID 1→5 改写、标签不同不复用、新索引接在 target 之后、计数、闭包含子）。
- 自检 `VI_TYPE_IMPORT_SELFTEST=PASS 19/19`；`tests\L0\test_vi_type_import.py` 11 例；离线门禁 28 → **29 步**（新增 `type_import` 步）。

### 落实（wave-44）：组装器 `tools/fp_assemble.py`（第 2、3 步）

- 三处对象现在能拼成一份可回读的产物：`fPDCO`（uid 信 `fp_clone_probe` 的计划，不再二次偏移）+ `fPTerm`（新分配 uid，`<dco uid>` 指回新面板控件）+ `TypeID` 按 `vi_type_import` 映射改写；插入 `zPlaneList`/`ddoList`/`termList` 并同步 `elements`。
- **回读断言是这一步的价值所在**：`check()` 检查 uid 定义唯一、跨 FPHb·BDHb 定义不撞号、三处计数等于实际子元素数、每个 `fPTerm.dco` 有对端、`ddoList` 引用存在、`TypeID` 全在已知集合。拼错了在这里红，不必等真机。
- 口径修正：`uid=` 有定义与引用两种用法（`<dco uid>`、列表项 `<SL__arrayElement uid="N" />` 是引用），**不能**把引用算成重复定义——首版就是这么误报的。
- 仍不写 .vi：产物是 XML 片段；写进 .vi / 重打 RSRC 属 `fp_construct`，验收仍是"真机 `save_vi` 回读一致"（第 4 步）。

## D-037｜类型号跨 VI 搬运要两次换算（wave-47）

**背景**：`fp_assemble` 原来把 donor 的 `TypeID(k)` 当成 FlatTypeID 直接映射成 target 的
FlatTypeID 写回去。这是错的：块里的 `k` 是**各自 VI 的 TopLevel Index**，donor 与 target
的 TopLevel 表毫无关系。

**决定**：
1. 跨 VI 搬运必须做两次换算：`donor TL(k) → donor FlatTypeID（查 donor 的 toplevel_table）→
   target TopLevel Index（按类型指纹 `signature` 在 target 的 TopLevel 表里找，找不到就新分配）`。
2. 复用判据只看 **signature**，不看 FT 的 `Label`——实测模板里 FT 标签与控件名不对应
   （`skeleton_io` 的“输入A”控件两条引用落到 `Label="输入B"` 的 FT4）。
3. 新分配的 TopLevel 条目要单独产出 `toplevel.xml`（`<TypeDesc Index=.. FlatTypeID=0x.. />`），
   与 `types.xml` 一起交给 `fp_construct`；`DTHP` 的 `shift+count` 必须同步满足
   `== |TopLevel| + 1`（见 `docs/review/VCTP_TYPE_REFS.md`）。
4. 写回块里之后要**自证**：重新解析改写后的块，逐槽位比对计划号；不一致直接 `AssembleError`
   （这类错 `check()` 不一定抓得到——号在表里、只是槽位不对）。

**仍未定论（禁止据此下结论）**：两条引用（浅缩进=`fPDCO`、深缩进=`ddo`）到底哪条是端子类型、
哪条是数据类型。`sub_add_template` 的控件两条都指向同一个 `NumFloat64`；而 `skeleton_io`
的“结果”控件两条指向 `Function`。两种样本互相矛盾，需在真机上用"改一个控件类型看 LabVIEW 反应"
来定，**在此之前不要基于槽位语义做批量生成**。

## D-038｜写回闭环的验收口径：结构归一化，不是字节相等（wave-48）

**做了什么**：`tools\fp_construct.py` 打通 D-036 的最后一步——目标 VI 提取 → 用
`fp_assemble` 的 patched 块覆盖 → `readRSRC -c` 重建 `.vi` → **再提取** → 比对。

**决定**：
1. 比对用**归一化结构**（忽略缩进、属性顺序、文本首尾空白），不用字节。实测 readRSRC
   写回时会重排缩进（我们拼的块 8 空格、它自己一套），字节必然不同；用字节判会把
   **正确**的产物判红。假红比漏红更伤——它让人开始不信门禁。
2. `OK` 的准确含义只有一句：**pylabview 能把我们拼的 XML 原样写进去、原样读回来**
   （结构逐节点一致 + 计数/uid/控件不丢）。它**不证明 LabVIEW 能加载**——加载只能真机。
3. 需要追加类型条目（`toplevel_appended` 非空）时判 **BLOCKED**，不硬写：那要改主 XML 的
   VCTP/TopLevel/DTHP，而槽位语义（D-037）还没定论。
4. 写回过程会改两处元数据（不影响块，但要记）：主 XML 的 `Version Build` 会从
   `276` 变成 `316`（pylabview 写入时的默认版本戳），以及各 Section 的 `File=` 前缀按新
   文件命名改写。

**已知边界**：`fp_construct` 只写"控件+端子+类型引用"，不写连线；控件位置直接抄 donor 的
`bounds`，与目标现有控件可能重叠（观感问题，非功能问题）。

## D-039｜"四则运算"不等于"调 Python"：新增 generator 路由（wave-49）

**发现的错**：`tools\northstar_orchestrate.py` 的 `python_compute` 意图把"算""计算"当关键词，
于是项目门口的那句演示需求 `算一下 (7+3)*(7-3)` 被路由成"调 Python 计算"——要装配
`python.exec_capture` 组件、过 D-010 门禁、还需要 LabVIEW。而它其实是 **M0–M2 早就做通的
单表达式生成**，一条 `vibe.py run --req ...` 即可，离线就能生成。

**决定**：
1. `python_compute` 的关键词收窄为"python / 脚本 / 子进程 / 命令行 / stdout"——**不再吃"算/计算"**。
2. 新增意图 `expr_eval`（`(四则运算|表达式|算一下|计算一下|加减乘除)`），带 `route="generator"`：
   不产出 `labview-plan/v1`、不跑 `plan_validate`，直接给命令（`vibe.py run --req`）+ 真机验证命令。
3. 退出码沿用既有语义：generator 路由返回 **1**（"计划有了但真机步骤没做"），不是 0。
4. 命令必须是**能跑的**：`flow_gen.py expr` 只吃 `--expr/--name`（不吃 `--req`），所以给的命令
   是 `vibe.py run --req "..."`——测试里显式断言这一点，防止有人凭记忆写回错命令。

**为什么值得单独记一条**：这是"自然语言入口"和"已经做通的能力"之间的一次错接。工具越多，
这种错接越容易发生；把它变成一条带回归测试的路由规则，比在下游解释"为什么这个简单需求需要
装配组件"划算。

## D-040｜写回路径的基线从"一个样本"扩到"全部模板"（wave-50）

**背景**：`fp_construct` 的验收建立在"readRSRC 写回忠实"这个假设上，而它此前只在
`skeleton_io.vi` 一个文件上验过。模板库里有 15 个 VI（LV23 回退样本、文件读/写、子 VI、
While/For/Case 骨架、含中文文件名的 `未命名 4.vi`），只要有一类文件的写回路径不稳，
"写回即正确"就不成立。

**做法**：`tools/rsrc_roundtrip.py` 对每个模板跑"提取 → 重建 → 再提取"，
只比各 Section 块（FPHb/BDHb/VITS/ICON…）的归一化结构，不比主 XML（`File=` 前缀与
`Version Build` 会被改写）。

**结果（可复跑）**：`gen/templates/*.vi` 共 **15 个文件，15 PASS，0 FAIL**；且每个文件的
两个块**字节也完全一致**（不只是结构一致）——这比结构一致更强，说明对未改动的文件，
pylabview 的写回是逐字节忠实的。

**决定**：
1. 把这件事固化成一个门禁步骤（离线第 33 步），任何"写回坏了"的回归都会立刻变红。
2. `fp_construct` 的"字节不同"只发生在**我们改过**的块上（缩进被重排），未改动的块应字节
   相同——以后排查写回问题时，先用这条基线区分"我们改的"与"写回丢的"。
3. 模板库变动（新增/替换模板 VI）后必须重跑这一步，不允许默认它仍然成立。

## D-041｜`--offline`：可以只生成，但**不许**冒充 PASS（wave-51）

**问题**：M1 加"宿主不在场就阻断"以后，`vibe.py run` 连**生成**也被拦了（rc=78）。
可生成是纯文件级操作（pylabview 写盘，不需要 COM），于是项目丢掉了唯一一个"用户现在就能
跑、几秒看到产物"的入口——而这正是当初最容易让人相信"这套东西能用"的那条路。

**决定**：
1. `vibe.py run --offline`：跳过宿主校验、强制 `normalize=False`，生成后用 `vi_ir` 做
   静态校验（能被 pylabview 解析、前面板有控件/指示器），输出
   `VIBE_VERDICT=GENERATED_OFFLINE`（**不是** `PASS`），退出码 0/5。
2. 离线模式的验证结论只有一句：「生成了可解析的 VI」。运行/读数比对仍需 LabVIEW，
   命令行会显式打这一句，防止下游把它当通过。
3. 离线模式必须**掐掉所有读数入口**：`flow_gen._build_and_test` 与 `prim_gen.run_read`
   都会启动 cscript 并等 LabVIEW，不替换它们，一次离线生成会白等约 60 秒（实测 61.2s →
   0.9s）。这是"离线"能不能真的离线测出来的关键，不是优化。
4. 默认行为不变：不带 `--offline` 时仍然先查宿主、缺宿主直接 78。

**为什么值得单列**：这是"防假绿"与"可用性"之间的一次正面冲突。防假绿的目的是**不把未验证
的东西说成已验证**，不是"什么都不许做"。把两者分开（生成=/=验证），比把入口整体关掉更有用。

## D-042｜离线冒烟要覆盖全部路由，且不许依赖 `gen/tmp`（wave-52）

**问题（两个，都是"新克隆/换机就跑不通"）**：
1. `disable` 路由的模板写死 `gen/tmp/seq_probe/disable`——那是上一轮实验的临时目录，
   从未入库。于是 `vibe.py` 的 12 条冒烟在这台机器上是 11/12，在别人的机器上是 10/12。
2. 生成器把提取写到 `gen/extract/<name>/`，而 `tools/donor_index.py` 扫描同一目录：
   离线试跑几次，`donor_index --check` 就报 `DRIFT`（"调现成 vi.lib"的依据变脏）。

**决定**：
1. `vibe.py smoke --offline`：12 条路由全部生成 + 静态校验，输出
   `VIBE_SMOKE_OFFLINE=n/12`（**不含** `VIBE_SMOKE=n/12` 的 PASS 口径），rc 0/1。
   离线冒烟的意义是"12 条路由在这台机器上都能产出可解析的 VI"，不是"12 条都算对了"。
2. 模板类依赖必须有已入库的兜底：`disable_gen.template_dir()` 依次找
   `gen/tmp/seq_probe/disable` → `gen/extract/batch_disable`。**任何 `gen/tmp` 依赖都不许是唯一路径**。
3. 离线模式收尾要清场：删本次的提取目录、`gen/out/<name>.vi`（`run` 保留用户要的那个 VI）、
   把重建日志与冒烟报告重定向到 `gen/tmp/offline/`。理由：这些目录/文件已入库或会被扫描，
   离线试跑不该改变仓库状态。
4. **不要**用"重定向模块级 `GEN_DIR`"来实现隔离：生成器既用 `GEN_DIR` 写产物，也用它读
   donor 提取（`gen/extract/case_bool_rdx` 等），整体重定向会让 case/subvi 直接失效（本轮踩过）。

**教训**：隔离"写"与隔离"读"是两件事。图省事改一个共享常量，会同时切断两条路径。

## D-043｜`comp_fab.matrix` 的 `fp_construct` 必须是能力位，不是一句过期断言（wave-53）

**问题**：`tools/comp_fab.py::matrix()` 里 `fp_construct.ok` 一直是写死的 `False`，证据写着
"gen/scripts/ 无 fPDCO/ddoList/conNum 写入代码"。这句话在 wave-44/48 之后已经**不成立**：
`tools/fp_assemble.py`（克隆 fPDCO + fPTerm + 类型导入）和 `tools/fp_construct.py`
（readRSRC 写回真 .vi → 再提取 → 归一化结构比对）都已经能跑，`rsrc_roundtrip.py` 还验了
15/15 模板写回不失真。于是矩阵在**低估自己**，而 `next_action` 的排队时间又按它算。

**决定（三条能力位，缺一不可）**：
1. `fp_construct.ok = donor 控件样本存在 && 写回链齐备 && 骨架类型表里已有该类型`。
   - 写回链 = `fp_clone_probe.py` / `vi_type_import.py` / `fp_assemble.py` / `fp_construct.py`
     四个工具都在 + `gen/extract/skeleton/skl_FPHb.xml` 与 `skl_BDHb.xml` 都在。
   - 骨架类型表由 `tools/vi_ir.py --types gen/templates/skeleton_io.vi` **实测**得出
     （进程内 `lru_cache`，只跑一次），不是写死清单。
2. `reason` 必须说清为什么不能造，三者之一：
   `NO_FP_SAMPLE_FOR_KIND`（没有这个 kind 的控件样本）/
   `NEEDS_TYPE_APPEND`（有样本，但骨架类型表里没有该类型，`fp_construct` v0 会返回
   `NEEDS_MAIN_XML_PATCH`）/ `TOOLCHAIN_INCOMPLETE`。
3. **追加类型仍然不放行**：`fp_construct.ok` 不会因为"有计划"变成 true。要变 true，得先
   真机证明"追加类型后的 VI 能被 LabVIEW 加载"，否则就是 D-018 说的"登记≠可造"。

**伴随交付**：`tools/type_append.py`（离线、只读）把"补主 XML"拆成可审阅计划——每个类型要
往 `VCTP` 追加哪条 `<TypeDesc>`（从 donor 原样照抄、剥掉 `Label`）、`TopLevel` 索引取多少、
是否需要 `DTHP` 堆条目（String/Path/Cluster）、是否引用子类型（PtrTo 这类需要先追加子类型）。
实测骨架 × `System Exec.vi`：`Boolean/NumInt32/NumUInt32/Ptr` 可追加，
`String/Path` 需堆条目，`Cluster/PtrTo` 需子类型，`missing=0`。

**更正（round 73，实测推翻上面这句话）**：上面说"Boolean 可追加、String/Path 需堆条目"是**按类型名猜**的，
错的。把 donor 的 `TopLevel` 与 `DTHP` 一起数出来才看到真形状：

- `TopLevel` 是 `Index → FlatTypeID` 的映射，**一个控件类型占 2 个 TopLevel 索引**（骨架里
  `NumFloat64` 的三个控件对应索引 3–8，共 6 条）；
- `DTHP` 的堆记录是**按 TopLevel 索引**逐条给的（骨架 8 条 TopLevel / 6 条堆记录 + `TypeDescSlice Count="6"`），
  `Void`/`Function` 这类才没有堆记录；
- 所以除 `Ptr`（无堆、无子类型，且它不是控件类型）以外，**每个能当控件的类型都要 2 条 TopLevel 索引 + 2 条堆记录**：
  `Boolean`（2/2）、`NumInt32`（2/2）、`NumUInt32`（2/2）、`String`（2/2）、`Path`（2/2）；
  `Cluster/PtrTo` 还要先追加子类型（4/4）。

计划器已改为**从 donor 数**（`toplevel_map()` / `dthp_count()` / `donor_shapes()` 的
`toplevel_indices`、`heap_entries`），并输出 `counts.heap_entries_to_add` / `toplevel_entries_to_add` /
`target_dthp_count`；`HEAP_KINDS` 名单不再参与判断。结论落到排期上：
**"追加一个 Boolean 控件"不是两行 XML，而是 VCTP 1 条 + TopLevel 2 条 + DTHP 2 条 + 改 `Count`**，
G2 当天值得做的最小实验是 `Boolean`（数据最简单、堆记录内容可从 donor 照抄）。

**为什么只出计划不写 .vi**：追加类型后能否被 LabVIEW 加载，离线无法证明（离线只能证明
"XML 能重建、vi_ir 能读回"，那正是 `T20 新增控件命名` 踩过的坑）。所以先把它变成 G2 当天
的一次性实验，而不是让生成器在黑箱里改类型表。

---

## D-044｜类型追加可以在离线试写（`DTHP` 里没有字节）；但"能加载"仍只能真机验（wave-55）

**决定**：把"往类型表追加一个控件类型"从"只出计划"推进到**离线在副本上试写并读回**，
新增 `tools/type_append_apply.py`；对外口径固定为 `TYPE_APPEND_APPLY=WRITTEN`，
**禁止**出现 `PASS`/`OK`/`可加载` 之类已验证语气。

**依据（round 74 实测，纠正 D-043 里"堆字节离线看不见"的猜测）**：

- `<DTHP>` 段里**没有任何二进制**，只有一张映射说明：
  `<TypeDescSlice IndexShift="3" Count="6" />` 表示"堆 TypeID 1..6 ↔ Consolidated TypeID 3..8"，
  即 `Count = 最大 TopLevel 索引 - IndexShift + 1`（骨架 8 条 TopLevel → 6 条；donor 72 条 → 70 条，都自洽）；
- 所以追加类型**不需要写堆字节**，只需：`VCTP` 1 条 + `TopLevel` N 条（按 donor 数出，控件类型是 2 条）
  + `DTHP` 改 `Count`（并补注释）；
- 实测（`gen\templates\skeleton_io.vi` × `System Exec.vi`，追加 `Boolean`）：
  新 TopLevel 索引 9、10，`DTHP Count 6 → 8`，重建出的 `skeleton_io_patched.vi` 用
  `tools/vi_ir.py --types` 读回 **类型条目 6 → 7、`toplevel_table` 8 → 10、`Boolean` 在表内、原三个控件类型与标签都没丢**。

**边界（写进工具输出与文档）**：

1. 只写 `gen/tmp/` 的副本；仓库模板 sha256 前后一致（测试里断言）。
2. 读回成功 ≠ LabVIEW 能加载：加载仍是 `docs/review/TYPE_APPEND_EXPERIMENT.md` 的 G2 实验。
   `tools/comp_fab.py` 的 `fp_construct.ok` **不因此变 true**（D-018 不放宽）。
3. 只支持"叶子/有堆"两类（`APPENDABLE` / `NEEDS_HEAP_ENTRY`）；`NEEDS_CHILD_TYPES`（Cluster/PtrTo）
   仍拒绝——子类型闭包没有 donor 实测支撑。

**教训**：连续两轮我都是"按名字猜机制"（`HEAP_KINDS` 名单、堆字节假设），两次都被实测推翻。
以后凡涉及二进制结构，先写"读数脚本"再写"结论"，不要先写名单。

**落实（wave-58）：全新类型控件链路打通，但只在离线语义上成立**

1. **控件名住在类型表里**：`vi_ir` 的 `controls[].name` 取自 `FlatTypeID.Label`（`tools/vi_ir.py:497`/`:775`），
   前面板块的 `<text>` 只是显示文本。改名必须写类型条目的 `Label`（用 `gen/scripts/fixtext.py::encode_lv` 编码），
   只改块文本读回仍是 donor 名。
2. **FPHb 的 `TypeID(k)` 是 consolidated 号**（`k + IndexShift - 1` → TopLevel），写 TopLevel Index 会
   `fp_object_type_unresolved`。
3. **XML 字符串带双引号**：`<text>"…"</text>`，裸写会被 pylabview 判 `bad String value`。
4. 覆盖：只有 `Boolean` 端到端跑通；`String/Path/NumUInt32` 未跑通、`NumInt32` donor 缺样本（不列出）、
   `Cluster` 未测。自检 5/5 只覆盖 `Boolean` 一条路。
5. 仍然**不证可加载**，`build_gate()` 与 `components/registry.json` 一律不动。

## D-046｜call_plan 的 kind 支持矩阵改为"静态表 + 真实登记"（wave-59）

- **问题**：`gen/scripts/call_plan.py::KIND_SUPPORT` 是手写静态表，boolean/string/path/cluster 的
  `fp_sample`/`build` 一直写死 False，理由是"骨架只有 3 个 NumFloat64"。D-018（84 条 FP 控件证据）
  与 D-044（`fp_newkind_chain` 能造 Boolean/String/Path/NumUInt32）之后，这条理由已失效，
  但矩阵仍在报 `NEEDS_FP_CONTROL_SAMPLE`——**假阻塞**，会让人误判"必须先去 GUI 采控件"。
- **改法**：`support_for(kind)` 在静态表之上叠加两层真实证据：
  ① `fp_sample`：读 `components/fp_samples.json` 里该 kind 是否已登记（`FP_KIND_ALIASES` 做
  `numeric→NumFloat64/NumInt32/NumUInt32/NumUInt16`、`cluster→ErrorCluster/Cluster` 等映射）；
  ② `build`：仅对 `FP_BUILDABLE={numeric,boolean,string,path}` 且已登记样本才置真
  （cluster 已登记 ErrorCluster 样本，但 `fp_newkind_chain` 未验证 cluster 构造 → **build 仍为 False**）。
- **不放宽**：缺文件/坏 JSON 时 `fp_sample_kinds()` 返回空集（退回旧口径）；`build` 只在链式工具
  真验证过的 kind 上开；`evidence` 行会写明依据（"components/fp_samples.json 已登记…"）。
- **实测效果**（`System Exec.vi`，11 端子）：blockers 从 6 条降到 3 条，剩下的全是**真**阻塞——
  `NEEDS_DONOR`（本仓无 11 端子 iUse donor）、`UNSUPPORTED_LAYOUT`（call_gen 仅支持 1 输出或 1 输出+2 输入）、
  `NEEDS_FP_CONTROL_SAMPLE`（cluster 未验证构造）。

## D-047｜Timestamp/U16 的 vi.lib donor 边界（wave-60，实测）

- **实测**：扫 vi.lib 名字相关的 **1194 + 244** 个 VI，`NumUInt16` 命中 5 条（全在 analyzer addon，类型可用、语义无关），
  `Timestamp` **0 条**。→ "免 GUI 拿 Timestamp 控件"不可行，非工具缺陷。
- **U16 路径**：`fp_samples` 可对 vi.lib 原 VI 直接登记（D-033），`fp_newkind_chain --label` 可改控件名，
  技术上可解决 `net.tcp_send_recv` 的端口控件。
- **Timestamp 路径**：二选一（暂不执行，需用户拍板）——① GUI 建 2 分钟采样 VI；② 改 `util.elapsed_ms`
  输出为 `NumFloat64` 毫秒（属改契约，须在 D-016 追加说明，不得静默改）。
- **纪律**：不因"图省事"把缺样本的 kind 标成可造；`build_gate()` 不放宽。
- **补记（同日验证）**：U16 样本已从 analyzer VI 登记成功（`total=85`），但 `fp_newkind_chain` 构造该 VI 的控件
  → `FP_NEWKIND=FAIL`（`REBUILD_FAILED` + `ParseError: mismatched tag`）。→ U16 的构造路径不能照搬 numeric
  家族假设，需先比对该 VI 与 `sub_add_template` 的 FP 块差异；`build` 仍 False。

## D-048｜真机 G2 首跑暴露的两个"我方假红"（wave-62）

2026-11-04 首次真机 G2（`gen/verify/g2_20261104_124619`）：setup PASS（COM 25.1f0）、list PASS（27 行），
`batch` **16/27**。逐条拆开看，26/27 的 GEN/RDX/UID/**RUN 全 True**，只有 GOLD 红；另有 1 条 `disable` 是 GEN=False。
两个都不是 LabVIEW 的问题：

- **A. golden 把 LabVIEW 自己重算的属性也算进快照**：27 条判红的 `main.xml` 与 HEAD 版本相比，
  唯一差异是 `Instrument@Signature`、`Unknown@Field50Hash`、`Unknown@Field78Hash`（同一台机器两次保存都会变）。
  证据：把这 28 条逐条做"归一化后比较"——**27 条旧新哈希完全相等**，只有 `subvi_call3` 真的变了。
  → `gen/scripts/golden.py` 新增 `normalize_main_xml()`/`block_bytes()`：只对 `main.xml` 抹掉这三个属性值再哈希，
  `BDHb/FPHb` 照旧逐字节比（结构性差异仍会被抓，已加测试）。随后用同一归一化重建 28 份快照，
  `golden.py check` → **28/28 PASS**。
- **B. 离线清理删掉了入库资产**：`disable` 的 GEN=False 报"模板提取不存在 `gen/extract/batch_disable`"，
  而该目录**在 git 里**——是某次 `vibe.py smoke --offline` 的清理把它整个删了。
  → `vibe.py` 新增 `_extract_dir_is_tracked()`（`git ls-files --error-unmatch`，判定失败时保守保留），
  `_cleanup_offline()` 只删未入库的提取目录。恢复后 `vibe.py smoke --offline` → **12/12**。
- **C. donor_index 必须真机跑后重生成**：真机跑改写了 `gen/extract/**` 的 26 个目录，`donor_index --check` 报 DRIFT。
  已重生成（33 donors / 75 extracts）。**观察（不掩盖）**：`subvi_call3` 那条 caller 的 iUse label 从
  `batch_subvi_call3_callee.vi` 变成 `sub_add_template_caller_callee.vi`，与它 golden 真变是同一件事，
  但该用例 RUN=True（读数正确）→ 记入待查，不在此处下结论。
- **纪律不变**：GOLD 归一化只针对**已证明**易变的三个属性；不因为"跑不过就放宽"而扩大归一化范围。

## D-049｜2026-11-04 wave-63：模板与输出目录同路径时**原地改写**，绝不可删模板

**现象**：真机第二次 G2（`gen\verify\g2_20261104_153102`）跑出 **26/27**，唯一红点是 `disable` 用例：
`FileNotFoundError: [WinError 3] … gen\extract\batch_disable`。

**根因**：`gen\scripts\disable_gen.py::build()` 里 `out_dir = GEN_DIR/extract/<name>`，
而 `template_dir()` 的兜底候选**也是** `GEN_DIR/extract/batch_disable`。用例名恰好是 `batch_disable`
时两者同一 → `shutil.rmtree(out_dir)` 先删掉模板，再 `copytree(template, out_dir)` 找不到源。
wave-52 把 `disable` 的模板从 `gen/tmp/seq_probe/disable` 换成已入库的 `gen/extract/batch_disable` 时
引入了这个自毁路径（当时只验了 `smoke --offline`，而那次 `gen/tmp/seq_probe/disable` 还在，走的是非原地分支）。

**决定**：
1. `build()` 先用 `is_in_place(template, out_dir)` 判定；同一则**只原地改写、不 rmtree 不 copytree**，并打日志说明。
2. `is_in_place()` 单独成函数（`resolve()` 比较，`OSError` 保守返回 False），便于单测。
3. 新增 `tests/L0/test_disable_template.py` 4 例：同路径判定、不同路径、`template_dir()` 兜底、`build()` 之后模板文件**一个不少**。

**教训（可复用）**：任何 `rmtree(输出目录)` 之前都要问一句“输出目录会不会就是我的输入”。
同类风险点：`gen\scripts\batch_run.py:307`（删 rdx）、`gen\scripts\diff_regress.py:451`。

## D-050｜2026-11-04 wave-64：North Star 真机 27/27 达成；skeleton 的 E2 红点根因已定位

**里程碑**：`gen\verify\g2_20261104_160157` —— 五个必需步骤全 PASS：
`setup` PASS（COM 25.1f0）、`list` PASS（27 行）、**`batch` 27/27**、`golden` 28/28、`vibe` PASS。
对应 `gen\verify\batch_20261104_160237.json`（total=27 / pass=27）。

**唯一的红点**：`skeleton` 步 `EXP_SKELETON_CONNECTOR=FAIL E2`。根因不是连接器构造，而是
`gen\scripts\prim_gen.py::build()` 只 `out_dir.mkdir(parents=True)`，**没建 `out_root/out/`**；
正常路径下 `gen/out/` 早就存在所以从未暴露，而 E2 用自定义 `out_root=gen\tmp\m3a1` →
`readRSRC -i` 报 `FileNotFoundError: gen\tmp\m3a1\out\m3a1_add.vi`。
已修：`out_vi.parent.mkdir(parents=True, exist_ok=True)`。

**决定**：
1. 这条修复**不改变**任何判据：E2 仍需真机复验（LabVIEW 现已关闭，`--with-lv` 返回 `BLOCKED_LV`）。
2. S1 的正式写入仍走 `tools\after_g2.py`（D-024：skeleton fail 阻写）。本轮**不绕过**该规则，
   只在 `docs\BASELINES.md` 记一条 **S1 候选**并注明“待 skeleton 复验”。
3. 教训：`mkdir` 只建目标目录不建父链，是这套代码反复出现的同一类 bug（前有 `fp_construct` 的 cwd、
   后有 `disable_gen` 的原地改写）→ 所有“写文件前”的路径都要显式建父目录。

## D-055｜组件 VI 走 GUI 工单 + 登记器（M4-a 落地形态）

**背景**：D-054 证明文件级自动造前面板在真机崩溃（fpsane 0x1A7102DF），组件 VI 必须由 GUI 产出。

**两个新工具**：
- `tools/component_workorder.py` → 生成 `docs/COMPONENT_GUI_ORDER_zh.md`（418 行）：19 个组件逐页给出"打开哪个 vi.lib VI → 另存到 `components/vi/<路径>.vi` → 回来跑哪条登记命令"，附端子表（名字逐字一致）；`--check` 校验文档与 registry 一致（不一致 rc=1），`--only <id>` 单页。
- `tools/comp_register.py` → 扫描 `components/vi/**`，用 `vi_ir` 读回端子并与 registry 比对，写 `components/vi_index.json`（`component-vi-index/1`），`MATCH/MISSING/MISMATCH/PARSE_ERROR` 四态。

**口径（不放宽）**：登记只证"文件在、端子名/顺序对得上"；**不写 `verified`、不写 `golden`**，`build_gate()` 仍按 D-010/D-018 只认 `verified is True && golden 非空`。所以登记成功 ≠ 可用。

**为什么不复用 samples 通道**：samples 登记的是"连接器证据"（采样 VI），这里登记的是"组件 VI 本体"；两者用途不同，混在一张表会让 `verified` 语义再次模糊（D-018 的教训）。

**验收**：`COMPONENT_WORKORDER_SELFTEST=PASS 9/9`、`COMP_REGISTER_SELFTEST=PASS 7/7`、`tests/L0/test_component_workorder.py` 6 例；门禁 38→**40 步**。

## D-054｜"pylabview 读回通过"不等于"LabVIEW 能打开"（wave-69，真机反证）

**事实**：用户在 LabVIEW 2025 里打开 `gen\tmp\comp\fwt\file_write_text_fp.vi`（`component_fp` 的 3/5 产物，离线判 `COMPONENT_FP=PARTIAL` 且每一步 `FP_NEWKIND=OK`）→ **弹"严重错误"、VI 打不开**。

**含义**：`fp_construct` / `fp_assemble` / `fp_newkind_chain` 的判据（readRSRC 重建成功 + `vi_ir` 读回控件名/类型）**只证明"我们的解析器能读回"，不证明"LabVIEW 能加载"**。此前 wave-58 起的所有 `FP_NEWKIND=OK` 都缺这一层真机确认，必须降级为"离线自洽"。

**立即要做的判定**（三条，按顺序）：
1. 单控件链路产物（`gen\tmp\nk_*` 或 `component_fp` 的 `work\s01_*\final.vi`）能否打开 → 区分"多控件聚合坏"还是"写回路径整体坏"；
2. 若单控件也打不开 → 问题在 `fp_construct` 的 readRSRC 写回（与 D-038 的"归一化结构比较"无关，那是我们的口径）；
3. 若单控件能打开 → 问题在 `component_fp` 的多次串联（每次写回都在前一次产物上再写一次）。

**口径修订**：任何 `fp_*` 工具的 OK 只能写成"离线自洽（未加载）"，直到有真机 `GetVIReference`/打开成功证据；`COMPONENTS_SPEC` 的组件门禁 L2（MassCompile）从此不可省略。

**真机证据（2026-11-04，用户提供）**：打开 `gen\tmp\comp\fwt\file_write_text_fp.vi` → 弹窗
`严重内部错误 0x1A7102DF: "fpsane.cpp", 行 569 / LabVIEW版本25.1f0`，点确定后 **LabVIEW 直接退出**。
`fpsane.cpp` 是前面板"健全性检查"代码 —— 说明我们写出的 FPHb 在 LabVIEW 看来是**结构性损坏**，不是"格式细节不对"，而是**崩溃级**。

**决策（本轮起生效）**：
1. **暂停"文件级自动造前面板控件"路线**（`fp_assemble` / `fp_construct` / `fp_newkind_chain` / `component_fp` 的产物）——它们**不得**再被当作可交付物，只能留在 `gen/tmp` 做解析器回归；任何"OK"必须标注"离线自洽（真机崩溃：fpsane 0x1A7102DF）"。
2. 组件 VI 的前面板改走 **GUI 模板路线**（R12 定案）：一张组件一张手工模板，或"复制现成 vi.lib VI 的前面板"由用户在 GUI 里另存（D-032 已对齐签名，复制即得正确控件）。
3. 产品主线不变：**M3 调用能力（任意 vi.lib 调用）+ 组件库 + 胶水生成**，这些不依赖自动造控件。

**复盘（教训）**：wave-58 起 11 轮把"我们的解析器能读回"当成了"结构正确"，中间没有任何一次真机加载。今后任何写 `.vi` 的路径，**第一条验收必须是真机打开成功**，否则不进基线。

## D-053｜`fp_assemble` 需要"指定第几条同签名条目"（设计稿，待真机验证）

**问题**：D-052 实验证明，同一 kind 的第二条类型条目能写进 VCTP，但新克隆的 FP 块仍解析到**第一条**——`fp_assemble` 现在按 kind 找条目（`heap_map`），没有"第几条"的概念。

**设计（不改默认行为，加显式参数）**：
1. `assemble(..., pick_ordinal: dict[str, int] | None = None)`：`pick_ordinal={"Boolean": 2}` 表示"用该 kind 的第 2 条类型条目"；
2. 解析顺序：先按 kind 收集所有同签名条目的 `(consolidated 号, 原始索引)`，按 VCTP 出现顺序编号，取第 N 条；越界即 `ORDINAL_OUT_OF_RANGE`（报错，不回落）；
3. 写进 FP 块的 `TypeID(k)` 用**该条目的 consolidated 号**（D-046 口径），BD 侧 `fPTerm` 仍用 TopLevel 索引；
4. 自证：读回必须出现**两条不同名**控件；只有一条或同名 → `FAIL`。

**为什么必须真机**：LabVIEW 是否接受"两个控件指向同签名的不同条目"，以及保存后是否重排/合并类型表，只有 GUI 保存一次才知道。验证脚本判据：保存后 `vi_ir` 读回两个不同名控件 + 无 `fp_object_type_unresolved` + 再次保存类型表不再变化（幂等）。

**不做的事**：不修改 `fp_assemble` 的现有默认行为（不传 `pick_ordinal` 时与今天完全一致），以免动摇 38 步门禁里已绿的 `fp_assemble`/`fp_construct`/`fp_newkind`。

## D-052｜组件 VI 前面板批量生成只做到"多控件不同型"（wave-67）

**结论**：`tools/component_fp.py` 能把 registry 一条组件的端子逐个变成前面板控件（每端子一次 `fp_newkind_chain`：追加类型 → 克隆 donor 控件 → 写回 → 读回），但**同一组件里两个同 kind 的端子做不出来**——`tools/type_append_apply.py` 在目标已存在该 kind 时判 `ALREADY_PRESENT`，拒绝再追加一条同名类型。

**证据**：`file.write_text`（5 端子：Bool/Path/Bool/String/Path）→ `COMPONENT_FP=PARTIAL ok=3/5`，失败两条正是第二个 `Boolean`（`append to file? (new file:F)`）与第二个 `Path`（`file path (dialog if empty)`）；单跑链路报 `没有可追加的类型（全部 ALREADY_PRESENT / NEEDS_CHILD_TYPES / MISSING）`。

**为什么不当场强推**：D-036 规定"控件名在 `FlatTypeID.Label`，指纹含 Label 才复用"——两个同 kind 控件要两个类型条目（各自 Label）。是否允许追加"签名相同、Label 不同"的重复类型条目，**必须由 LabVIEW 实测**（追加后保存/加载是否接受），不能靠猜。

**边界（写进工具文档与报告）**：产物是"前面板齐了的候选 VI"，**不含连接器、不含框图调用节点**；R12/E3 已证文件级补连接器后仍可能不可被调用（6503/5574），所以本工具不宣称可加载、不宣称可作子 VI。

**下一步**（按性价比）：① 真机验证"重复类型条目"是否被接受（一次 GUI 保存即可判定）→ 若接受，`type_append_apply` 加 `--allow-duplicate-type`；② 连接器补齐走 GUI 模板复制（R12 结论），不走文件级补丁。

**实验（wave-68）：重复类型条目写进去了，但控件仍解析到旧条目。**
新增 `tools/type_append_dup.py`（`force_appendable()`，字段只从 `type_append.donor_shapes()` 的实测值补，缺则拒绝）+ `--allow-duplicate-type` 开关（默认关，`type_append_apply.apply_append` / `fp_newkind_chain.run` / `component_fp.build` 三处透传）。

实测 `file.write_text --allow-duplicate-type`：类型表 10 → **12**（两条 Boolean/Path 条目确实写进去了），但**读回出现两个同名控件** `convert eol? (no:F)` —— 新克隆的 FP 块仍解析到**已存在的那条**类型条目，而不是新追加的重复条目（`fp_assemble` 的 `heap_map` 按 kind 找到第一条就停）。

结论：**文件级"重复类型条目"这条路不通**（不是写不进去，而是 FP 块 → 类型条目的指认是"按类型找第一条"，没有稳定的第二条选择规则）。要支持同 kind 多控件，只能：① 改 `fp_assemble` 让它能指定"用第几条同签名条目"（需真机验证 LabVIEW 是否接受这种指认）；② 走 GUI 模板（一个组件一张手工模板）。

因此 `--allow-duplicate-type` 保留为**实验开关、默认关**，`component_fp` 的对外口径仍是"同 kind 多控件的组件做不出来（3/5）"。

## D-051｜2026-11-04 wave-65：M4-a 前面板就绪矩阵；I32 打通；两处工具缺陷

**结论**：`tools/fp_newkind_chain.py` 已能离线造出 `Boolean`/`String`/`Path`/`NumUInt32`/`NumInt32` 五类控件
（`NumFloat64` 骨架原生）。19 个组件里凡是「标量+字符串+路径+布尔」的组合，前面板已可离线生成；
剩余全部卡在三类控件：**error 簇、数组控件、Refnum/U16/Timestamp**。详见 `docs/review/M4A_READINESS.md`。

**I32 的关键**：donor 必须有 I32 **控件**。`System Exec.vi` 不行（I32 是指示器/端子），
`Utility/file.llb/Read Characters From File.vi` 行（`start of read offset (chars.:0)`、
`number of characters (all:-1)`）。已加入 `_DONOR_CANDIDATES`，`--kind NumInt32` 无需手动 `--donor`。

**两处工具缺陷**：
1. `fp_newkind_chain` 复用同一 `--out` 重跑时，上一轮提取产物残留 → `ERROR 找不到唯一的 FPHb XML（候选 2 个）`。
   修：`run()` 每轮先清自己的 `donor/typed/asm` 子目录。
2. `tools/donor_index.py` 把**易变目录**（实验/试跑产物 `m3a1_*`、离线生成的 `vibe_*`）也算进索引 →
   每次运行后 `--check` 必 DRIFT，门禁假红。修：新增 `VOLATILE_PREFIXES`，扫描时跳过（索引只描述稳定 donor 集）。

**口径**：这些都不改变 `build_gate()`/`gate()` 的判据——登记 ≠ 可造，可造 ≠ 可加载（仍需 G2）。

### D-024 修订（wave-66，2026-11-04）：skeleton 的任何状态都不阻写 S1

**原规则**：skeleton 为可选步骤，`blocked`/`missing` 放行，`fail`/`error` **阻写** S1。

**为什么改**：真机第二次跑（`gen\verify\g2_20261104_172732`）里五个必需步骤全绿，
但 skeleton 从 E2 红推进到 E3 红（E2 已修好，E3 暴露的是"文件级补齐连接器后仍不可被调用"）——
这是一个**研究 spike 的进展**，不是交付物的回归。用它把正式基线（S1）堵住，等于让
"实验没成功"冒充"产品没验证"，与 D-010/D-015 的"没验证 ≠ 通过、实验失败 ≠ 交付失败"不一致。

**新规则**：
1. S1 的阻写条件只看五个必需步骤（`setup/list/batch/golden/vibe`）与 batch 全绿。
2. `skeleton` 的 `blocked`/`missing`/`fail`/`error` 一律走 `gate_warnings()`：打到 stderr、不阻写，
   但必须在 S1 的"与 S0 的差异"里写明（人读得见，不会被静默吞掉）。
3. `g2_gate` 的 `exit_code` 不再单独决定判定：`after_g2.classify` 与 `s1_record` 都改成
   "必需步骤全 pass → PASS，即使 exit_code 非 0（红点来自可选实验项）"；必需步骤有红仍 FAIL。

**代价与护栏**：`skeleton` 的失败现在只以文字形式存在——所以 `docs/review/` 里必须留证据
（本轮 `gen\verify\g2_20261104_172732\skeleton.log` 已随提交入库），且 `docs/ACCEPTANCE_STATUS_zh.md`
不因它改变。

## D-058｜MCP 生成的采样可作采样证据（2026-12-23 用户改口径）

**背景**：2026-12-23 用户指示“改成MCP生成”（m01426）。此前 D-016/D-018 的采样来自
GUI 建/另存 VI 或仓库提取件，`verified_at` 只在 G2 真机确认后填；本轮已实测 Zuehlke
`LabVIEWMCP.exe`（3.9.7，`pylabview` 后端）的 `lvai_generate_vi` 能离线生成带实测连接器的
样本 VI，`lvai_connector_pane` 可量出 pattern/槽位并做 NI 风格检查，生成的 VI 又能被真
LabVIEW 2025 通过 `lv_bridge.py load` 打开。

**新规则**：
1. 采样 VI 可以由 MCP（AIXML → `lvai_generate_vi` / pylabview，零 COM）生成。连接器采样须同时
   满足：① `samples.sample_from_vi()` 读出的签名与目标组件一致；② MCP `lvai_connector_pane`
   实测无风格违规；③ 在运行中的 LabVIEW 里成功加载（`lv_bridge.py load` 返回 `ok:true`）。
   满足即可填 `verified_at`（用确认时刻的 ISO 时间），`source` 记为
   `mcp:aixml-pylabview+LabVIEW-load`，并在 `host_lv_version` 写宿主版本。
2. FP 采样登记表的 `source` 枚举扩为 `gui | extract | mcp`（`tools/fp_samples.py`）；MCP 样本
   VI 的 FP 对象用 `fp_samples.py add-all --source mcp --verified-at <ISO> --host-version <host>`
   登记，`validate` 单独计数 `mcp=`。
3. 判据本身不变：仍只认 `verified_at` 非空（D-016/D-018），`build_gate()` 仍只认连接器采样
   verified（D-014/D-018）；签名匹配仍是唯一自动归属依据；不推 (Pattern, conId)——样本里的
   pattern/conId 仍是从 VI 实测出来的值；D-054（禁止文件级造带连接器的前面板）不变。
4. 产物只在 `gen/tmp`，不提交；`verified_at` 只对真正满足上述 ①②③ 的样本置位，其余仍为 null。

**本轮证据**（2026-12-23）：11 张 MCP 采样 VI（7 个原缺签名：`util.elapsed_ms`、
`net.tcp_send_recv`、`visa.measure`、`parse.float_list`、`stats.mean`、`assert.compare`、
`string.compare`；4 个连接器签名：`file.write_csv`、`visa.query`、`visa.close`、`visa.open`）
全部签名匹配 + 加载 OK；`components/samples.json` 34 条（verified 11），
`components/fp_samples.json` 148 条（verified 63）；`next_action.py` 的 `sampling` 阶段转
`done`，当前阶段 = `components`（23 动作）。

## D-059｜组件路径与端子名以 registry 为准、比较前归一（2026-12-24）

**背景**：登记 19 个组件后出现两处口径分裂：`registry.json` 的 `vi_path` 是
`components/vi/<category>/<category>_<verb>.vi`（`visa/visa_open.vi`），而
`comp_register` / `component_workorder` 曾按 `<category>/<verb>.vi` 拼（`visa/open.vi`），
`vi_index.json` 与 `COMPONENT_GUI_ORDER_zh.md` 因此写错路径；另外 3 个 donor 端子名带双空格
（`expected output size  (4096)`、`max characters/row`），而 registry 与
`registry_align.clean_name()`（`" ".join(html.unescape(raw).split())`）都是单空格，
`comp_register --all` 报 MISMATCH。

**新规则**：
1. 组件目标路径唯一来源 = `registry.components[].vi_path`；`tools/comp_register.py` 的
   `vi_path_for(comp)` 与 `tools/component_workorder.py` 的 `target_path(comp)` 只读该字段，
   不再自行拼路径。`vi_index.json` 与 `docs/COMPONENT_GUI_ORDER_zh.md` 已按此重生成。
2. 端子名比较前统一 `clean_terminal_name(raw) = " ".join(html.unescape(str(raw)).split())`：
   `comp_register` 的已测端子名、`component_intake` 的期望/实测端子都归一后比较；不改源 VI
   的控件标签，也不改 registry 的显示名。
3. `registry_align.py --apply` 只处理 DRIFT（ALIGNED 不动）；DRIFT 组件若 `verified=true`
   则拒绝落盘；写后复核只比 DRIFT 项的 `verified`/`golden` 未变。

**结果**：`comp_register --all` → `COMP_REGISTER=OK match=19 missing=0 mismatch=0`
（selftest 9/9）；`component_intake` 对 visa.query（含 `write buffer ("*IDN?")`）READY，
四组件 golden 写入 `gen/verify/golden/components/*.json`。

## D-060｜North Star A4 证据走 AIXML 原生 TCP VI（2026-12-24，D-019 落地）

**背景**：本机无 32 位 NI-VISA（`SysWOW64` 与 IVI `WinNT\Bin` 无 `visa32.dll`，仅 64 位），
D-019 决定 A 轴走 LabVIEW 原生 TCP。`northstar_a4.py` 只认 `gen/verify/northstar/a4.json`。

**做法**：用 vendored Zuehlke composer（`tools/aixml.py generate --default-pane 4815`）从
`gen/tmp/northstar/northstar_hw.xml` 生成 `gen/verify/northstar/northstar_hw.vi`：TCP Open
→ For Loop 10 次（TCP Write + TCP Read + Fract/Exp String To Number + Format Into String +
Concatenate Strings）→ TCP Close → Write to Text File。**关键坑**：Standard 模式的 TCP Read
会等满 `bytes to read`(256) 或 25 s 超时；把 `mode` 枚举常量设为 index 3=`Immediate` 才按行
返回。假仪器 `instr/sim_server.py --serve --port 5099 --config gen/tmp/northstar/sim_config.json`
（sequence 1.0..5.5）；读出 10 值写 `gen/verify/northstar/readings.csv`；
`tools/northstar_a4.py --record` 记 `a4.json`（n=10 mean=3.25 std=1.51383 tol=0.001）
→ `tools/acceptance.py` 判 A4 PASS（PASS 8 / BLOCKED 5）。

**边界**：该 VI 用原生 TCP，不是 visa.*；`visa.open/visa.query/visa.close` 仍因无 32 位 VISA
无法 L3 verified，`next_action` components 阶段仍 pending 3、`northstar_demo` 仍
BLOCKED_EVIDENCE；D-019 的“真 VISA 未验证必须明写”不变。

## D-061｜North Star A5 跨语言轴：python.* 组件 verified + a5 证据（2026-12-24）

**背景**：A5「VI → System Exec → Python → JSON 回传」原为静态 BLOCKED（无 runner）。
`python.exec_capture` / `python.exec_json` 已由 D-058 MCP 采样覆盖连接器签名，但组件 VI 尚未
verified，B 轴没有落盘证据。

**做法**：
1. 复用 11 端子组件：`components/vi/python/python_exec_capture.vi`、`python_exec_json.vi`
   （复刻 `System Exec.vi` 端子；L1 `component_intake --apply` READY + golden；L2 MassCompile
   必须用**系统 Python** 调 32 位 cscript，venv 会 429；日志 `gen/verify/l2_masscompile_20261224.log`）；
   L3 `gen/tmp/lvmcp_probe/l3_verify_python.py` 三例：add `{"a":1,"b":2}` → 契约 `ok=true result=3`；
   缺参 → `ok=false error.code=MISSING_ARG`；`sys.exit(3)` → 返回码 3；日志
   `gen/verify/l3_python_exec_capture_20261224.log` 末尾 `L3_PYTHON_EXEC=PASS`。
   `components/registry.json` 两组件写 `verified=true`、`verified_at=2026-12-24T13:12:00+08:00`、
   `evidence=[INTAKE.md, golden, l2 log, l3 log]` → registry verified 6/19。
2. `tools/acceptance.py`：A5 改 `runner_northstar_a5(ctx)`，读 `gen/verify/northstar/a5.json`
   （schema `northstar-a5/1`：`vi_path`、`log_path`、`vi_sha256`、`cases` 三例契约）；校验 log 存在且含
   `L3_PYTHON_EXEC=PASS`、每个 vi 的 sha256 与当前文件一致、三例契约字段（ok=true/result=3、
   error.code=MISSING_ARG、return_code=3）→ PASS；缺失 → BLOCKED；任一不符 → FAIL。
   新增 `--a5-path` / `ctx["a5_path"]` / env `NORTHSTAR_A5_EVIDENCE`；A5 在 `LIVE_IDS`。
3. 新增 `tools/northstar_a5.py`：`parse_log/build_evidence/check_evidence/selftest`；
   `--record` 生成 `gen/verify/northstar/a5.json`；`--selftest` `NORTHSTAR_A5_SELFTEST=PASS 4/4`。

**结果**：`acceptance.py --quiet` → PASS 10 / FAIL 0 / BLOCKED 3（B3/B4/B5），A5 evidence 串
`契约 v=1 ok=true result=3；错误 code=MISSING_ARG；非零退出 rc=3`；samples 39（verified 16）、
fp 148（verified 63）。
**边界**：A5 PASS 由本机真实 L3（LabVIEW 加载并执行两个 python 组件）支撑；B3/B4/B5 与其余 13 个组件
verified 仍未做。A4/A5 的真机证据分别为 `a4.json` / `a5.json`，二者均可由 `acceptance.py` 复核。

## D-062｜P0 四组件 util.wait_ms / util.elapsed_ms / file.write_text / file.read_text 真实 BD + verified（2026-12-24）

**背景**：P0 六件中 `util.wait_ms`、`util.elapsed_ms` 只有端点骨架（无 BD），`file.write_text`、
`file.read_text` 是 donor 逻辑拷贝但未验证；B2 之后需要把这 4 件补成可运行、可验证的组件。

**做法**：
1. `util.wait_ms`：`gen/tmp/lvmcp_probe/ir_p0/util_wait_ms.xml` 使用原生 `Wait (ms)`（prim 1302，
   inputs `milliseconds to wait`，outputs `millisecond timer value`）；`ms`(int32, conIdx 11) +
   error in(8)→error out(0) 直通；`tools/aixml.py generate --default-pane 4815 --validate`
   生成并覆盖 `components/vi/util/util_wait_ms.vi`（旧骨架备份在 `gen/tmp/lvmcp_probe/ir_p0/backup/`）。
2. `util.elapsed_ms`：`Get Date/Time In Seconds`(1303) → `Subtract`(1051, x=now_ts, y=t0) →
   `Multiply`(1052, ×1000) → `To Long Integer`(1142, 32bit integer) → `elapsed_ms`(int32, conIdx 3)；
   **坑**：1303 输出类型是 Timestamp（终端名 "seconds since 1Jan1904" 有误导），`To Time Stamp`(5560)
   只接受数字，Timestamp 接入它会 broken 6503；Timestamp 控件无法用 VBScript `SetControlValue` 直接设，
   L3 用 `CDate`/`DateAdd`。生成并覆盖 `components/vi/util/util_elapsed_ms.vi`。
3. `file.write_text` / `file.read_text` 沿用 donor 逻辑（无 error 端子）；`file.write_text` 的
   `convert eol?` 为 True 时 LF→CRLF，`file.read_text` 各参数行为按 IR 端子逐一核对。
4. 4 件 `component_intake --apply` READY → golden `gen/verify/golden/components/*.json`；
   `registry_patch.py apply` 落盘；`comp_register.py` 校验通过；系统 Python 跑 MassCompile
   （`MASS_COMPILE_OK`，`gen/verify/l2_masscompile_20261224.log`）；L3 脚本
   `gen/tmp/lvmcp_probe/l3_verify_p0.py`：用 `vi.Run False` 阻塞等待（`vi.Run True` 立即返回，
   实测 wait_ms 400ms 只耗时 23.4ms；`Run False` 为 421.9ms），4 件 PASS，日志
   `gen/verify/l3_util_wait_ms_20261224.log`、`l3_util_elapsed_ms_20261224.log`、
   `l3_file_write_text_20261224.log`、`l3_file_read_text_20261224.log`。
   registry 4 条写 `verified=true`、`verified_at=2026-12-24T20:54:50+08:00`、`evidence=[INTAKE.md,
   golden, l2 log, l3 log]` → registry verified 10/19。
5. `tests/L0/test_components.py` 与 `test_registry_patch.py` 里 3 处把「未验证组件」样例
   从 `util.wait_ms` 换成仍未验证的 `parse.float_list`（产品逻辑未动）。

**结果**：`comp_fab.py probe --p0 --json` 6/6 `offline_fabricable`、blockers []；
`acceptance.py --quiet` PASS 10 / BLOCKED 3（B3/B4/B5 仍为静态 blocked）。
**边界**：其余 9 组件（visa.write、visa.read、visa.measure、file.read_csv、net.tcp_send_recv、
parse.float_list、stats.mean、assert.compare、string.compare）未 verified；B3/B4/B5 仍未做。

## D-063｜visa.write / visa.read / file.read_csv 三组件 verified（2026-12-24）

**背景**：B5「组件库 30 组件且 ≥80% verified」仍缺；先推进已有 VI、尚未 verified 的 3 个组件。

**做法**：
1. 连接器采样：`gen/tmp/donor_samples/sample_visa_write.vi`、`sample_visa_read.vi`、
   `sample_file_read_csv.vi` 用系统 Python 经 `lv_bridge.load` 在 LabVIEW 25.1f0 载入成功；
   `samples.py add --vi … --id … --source "donor:vi.lib-staged+LabVIEW-load"
   --verified-at "2026-12-24T22:06:00+08:00" --host-version 25.1f0` 更新这 3 条采样为 verified
   （samples.json 39 条，verified 19）。
2. `component_intake --apply` 3 件全 READY（connector_ok/sample_ok/golden_ok）；`registry_patch.py apply`
   3 个 OK_UPDATE；`comp_register.py --all` → `COMP_REGISTER=OK match=19 missing=0 mismatch=0`；
   系统 Python 跑 `gen/tmp/lvmcp_probe/run_mc_full.py` → MassCompile 成功
   （`gen/verify/l2_masscompile_20261224.log` 149 B，22:06:57，Starting/Finished 无错误）。
3. L3（系统 Python + `lv_bridge._run_vbs`，`vi.Run False`）：
   - `components/tests/visa_write_read_bench.vi`（VISA Open 5099 SOCKET → Write `*IDN?\n` →
     Read 12 B → Close）：WRITE_COUNT=6、READ_COUNT=12、READ_BUFFER=`SIM,DMM,1.0`；
     open/write error status False、code 0；read/close error status False、code 1073676294（warning，
     非错）。写入 `gen/verify/l3_visa_write_20261224.log`、`l3_visa_read_20261224.log`（均 PASS）。
   - `components/tests/file_read_csv_bench.vi`：原 bench 6503 的根因是 `all rows` 实际为 **2D**
     `array{double}` 却接到 1D 指示器（VI 直接坏），且 VBScript `GetControlValue` 返回的 LabVIEW
     数组安全数组不能 `r(i)` 索引（报 `13|类型不匹配`）。重建 bench：加两个 `Array To Spreadsheet
     String`（prim 1540：`delimiter (Tab)`/`array`/`format string`，format "%.3f"）→ `first row text`
     / `all rows text` 两个字符串指示器 + csv error/csv eof。实跑：FIRST_ROW=`1.500,2.500,3.500<CR><LF>`、
     ALL_ROWS=`1.500,2.500,3.500<CR><LF>4.500,5.500,6.500<CR><LF>`、ERR_STATUS=False、ERR_CODE=0、
     EOF=False → 写入 `gen/verify/l3_file_read_csv_20261224.log`（PASS）。
4. registry 3 条写 `verified: true`、`verified_at: "2026-12-24T22:09:30+08:00"`、
   `evidence: [INTAKE.md, golden, l2 log, l3 对应日志]` → registry verified **13/19**。

**结果**：`acceptance.py --quiet` → PASS 10 / FAIL 0 / BLOCKED 3（B3/B4/B5）。
**边界**：仍未 verified 的 6 个组件 `net.tcp_send_recv`、`visa.measure`、`parse.float_list`、
`stats.mean`、`assert.compare`、`string.compare` 均为骨架（1 个节点/0 信号），需补 BD + L3；
B5 还要求扩充到 30 个组件（当前 19）。

## D-064｜剩余六组件真实 BD verified，registry 19/19（2026-12-24）

**背景**：D-063 后 registry 13/19 verified；剩 6 个骨架组件。AIXML 生成真实 BD：
1. `stats.mean`：Add Array Elements（1903）→ Divide（1053）除 Array Size（1809）；error in→error out。
2. `assert.compare`：Subtract（1051）→ Absolute Value（1054）→ Less Or Equal?（1104）
   （composer 原型不支持 Floating Point Equal 23064）；判 |actual-expected| <= tolerance。
3. `string.compare`：Equal?（1102）两次 + To Lower Case（1189）两次 + Select（1516）按
   case_sensitive 选结果；error in→error out。
4. `parse.float_list`：Spreadsheet String To Array（1539），array type 常量 `array{double}`，
   format "%f"，delimiter 端子控件；节点 error 端子→error out。
5. `net.tcp_send_recv`：TCP Open → Write → Read（mode Immediate）→ Close 串接，timeout 5000 ms。
6. `visa.measure`：For Loop（`maxin="<count>"` 才是 N；`count` 是 i 网！写错成 count 网会被当
   循环计数来源 → bench 6503）；Shift Register 传 error，visa_write.vi 写 `:MEAS:VOLT:DC?\n` →
   visa_read.vi 读 4 B → Fract/Exp String To Number（1187）→ Wait (ms)（1302）；samples 自动索引出
   数组。VISA warning 1073676294（VI_SUCCESS_MAX_CNT）按非错处理；仿真的读字节数必须 4。

6 件 `component_intake --apply` READY、golden 写入、registry_patch OK_UPDATE、`comp_register --all`
OK、系统 Python MassCompile 成功（`gen/verify/l2_masscompile_20261224.log`），L3 日志
`gen/verify/l3_{net_tcp_send_recv,visa_measure,parse_float_list,stats_mean,assert_compare,string_compare}_20261224.log`
全部 PASS；registry 6 条 `verified=true`、`verified_at=2026-12-24T23:14:00+08:00`、evidence 4 份
→ **verified 19/19**。

## D-065｜全 verified 后编排器配方更新，A1 恢复（2026-12-24）

**背景**：19/19 verified 后 `acceptance.py` A1 变红（plan_validate rc=4）：`northstar_orchestrate.py`
仍用旧配方（visa.query 单次查询 + missing 里列 visa.measure/parse.float_list/stats.mean 等缺口），
plan_validate 见 blocked 无 registry 理由 → SELF_CLAIMED_BLOCK。

**做法**：`tools/northstar_orchestrate.py`：
- measure_to_csv 组件改为 visa.open → visa.measure → stats.mean → file.write_csv → visa.close，missing=()；
  python_compute 与 file_text_roundtrip 的 missing 置空。
- 新增 RE_COUNT；literals 加 count/text；默认值：resource="TCPIP0::127.0.0.1::5099::SOCKET"、
  path="gen/verify/northstar/measure_to_csv.csv"、file_text 默认 text="hello"、
  path="gen/tmp/northstar_file_roundtrip.txt"；TERMINAL_ALIASES 加 "text": {"character string"}；
  _value_for_terminal 支持 count/text。
- 同步 run_selftest 与 `tests/L0/test_northstar_orchestrate.py`（37 passed），
  `ORCH_SELFTEST=PASS 28/28`；`acceptance.py --quiet` → ACCEPTANCE=PASS pass=10 fail=0 blocked=3。


## D-066｜19/19 verified 后测试适配（2026-12-25）

D-064 让出厂组件全部 verified 后，离线门禁 pytest 出现 12 个红点（1529 passed / 12 failed）：
- 7 个 `test_plan_validate.py` 的「缺口可证明阻塞」用例直接用真实 registry 中的 parse.float_list
  （已 verified → 无 NOT_VERIFIED 缺口 → blocked 不再可证明 / 不降级 warning）。
- `test_components.py` 2 个（parse.float_list 过门禁后 place 进 NotImplementedError→rc6，而非期望 rc7/4）、
  `test_registry_northstar.py` 1 个（NORTHSTAR_MISSING_IDS 全已 verified，NOT_VERIFIED 理由消失）、
  `test_registry_patch.py` 1 个（verified 组件 dry-run 被 REFUSED_VERIFIED_GUARD 拒）、
  `test_plan_assemble.py` 1 个（acceptance_plan.json 现为 needs_human，plan_report.blocked_justified=False）。

**做法**（只改测试，不改产品代码）：各测试文件加 `unverified(registry, *ids)` / `_unverified_registry(*ids)`
深拷贝真实 registry 把指定组件退回 `verified=False, golden=None` 的副本并传递给 API 或 CLI
（`--registry` 临时文件）；`test_plan_assemble` 当前断言 `plan_report.blocked_justified is False`
且 `blocked_reasons == []`（19/19 verified、计划 needs_human 的真实状态）。

**结果**：相关 7 文件 228 passed（含 docs_lint 26）；`ruff check tools tests` 全过；
`acceptance --quiet` PASS 10/0/3；`docs_lint` OK blocking=0 total=367 rc=0；`status_page.py` OK。
2026-12-25 00:23 全量离线门禁（`--out gen\verify\offline_20261225_0003`）→ **OFFLINE_GATE=PASS rc=0**，
45/45 步全 pass；pytest 1541 passed / 2 skipped（1063s）；docs_lint blocking=0 total=368 rc=0；
acceptance PASS 10 fail 0 blocked 3 skip 0。


