# NL_ORCH_CONTRACT：自然语言 → 计划 → 本地裁决（M4 编排契约）

> 一句话：**LLM 只产出受 schema 约束的计划 JSON，本地校验器（零 COM / 零网络）判合法性；
> 通过与否由 gate + 真机决定，模型不得自称 PASS。**
> 组件白名单：`components\registry.json`（14 个）。配套 skill：`docs\skills\labview-nl-orchestrate\`。

## 1 边界（这个契约解决什么、不解决什么）

| 问题 | 本契约的回答 |
|---|---|
| 模型能不能直接生成 VI？ | **不能**。模型只出计划；VI 字节由确定性生成器/模板负责（A 轴 pylabview / B 轴 pybridge）。 |
| 模型编造组件/端子怎么办？ | 一切 id 必须来自 registry；`UNKNOWN_COMPONENT` / `UNKNOWN_TERMINAL` 直接拦下。 |
| 模型说"我验证过了/能跑"怎么办？ | verdict 的 PASS 类、`verified=true`、`pass=true`、自带 `golden` 全部判 `SELF_CLAIMED_PASS`。 |
| 计划能不能绕过门禁先跑？ | 不能。`--strict` 镜像 D-010：verified + golden 文件 + VI 存在 + 无 missing，缺一即 rc=4。 |
| 缺组件/缺 VI 时模型该怎样？ | 写进 `missing[]` 并给 `blocked*` verdict；不许用别的组件硬凑、不许猜连接器参数（D-014）。 |

**不解决**：需求理解的自然语言质量、多轮对话状态、VI 内部布局/布线细节、真机性能——这些分别归 LLM 侧提示工程、M4-b 生成管线与 G2 真机。

## 2 交付物

| 文件 | 行数 | 作用 |
|---|---|---|
| `tools\plan_validate.py` | 1116 | schema + 语义 + strict 门禁 + blocked 合法化 + 码表（CLI：`--json` / `--strict` / `--print-schema` / `--catalog`） |
| `docs\skills\labview-nl-orchestrate\SKILL.md` | 100 | 给 agent 用的编排 SOP：三段提示模板 + 红线 + 流程 |
| `docs\skills\labview-nl-orchestrate\references\plan-schema.md` | 193 | 字段全表、wiring 形态、错误码、类型兼容、示例、§7.1 blocked 合法化 |
| `tests\L0\test_plan_validate.py` | 771 | 46 例 L0（含 northstar 兼容 9 例 + D-015 blocked 合法化 13 例） |
| `docs\review\NL_ORCH_CONTRACT.md` | 本文件 | 设计理由、兼容矩阵、验收实录、待拍板 |

## 3 系统位置

```text
用户原话
  │  (模板 A：只许输出 JSON)
  ▼
LLM ──► plan.json ──► tools\plan_validate.py ──rc=0──► [M4-b 计划→VI 管线]
                        │  rc=3 结构错          └─strict─► D-010 双门禁(gate)
                        │  rc=4 语义错
                        └──► 模板 B 回灌重试（≤2 轮）──► 仍失败 ──► 模板 C 人工升级
                                                   （missing[] + 工单 tools/workorder.py）
另一路：tools\northstar_orchestrate.py（确定性、无 LLM）──► 同形状 plan.json ──► 同一校验器
```

## 4 流程与退出码

| rc | 含义 | 处理 |
|---|---|---|
| 0 | 合法（strict 时门禁全过；含 `blocked_justified=true` 的合法 blocked 计划） | 交给生成管线 |
| 2 | 用法/文件不存在/JSON 解析失败 | 修路径或 JSON，不重试模型 |
| 3 | schema 非法 | 按 `schema_errors[]` 定点修（模板 B） |
| 4 | 语义问题（含 strict 门禁、SELF_CLAIMED_BLOCK） | 按 `issues[].code` 修（模板 B）；两轮不收敛 → 模板 C |

重试上限 **2 轮**（写进 skill 模板 B/C）；每轮只回灌报告原文，不许"顺手重构"整个计划。

## 5 schema 关键决定（与理由）

1. **必填只有 3 个**：`req`、`components`、`verdict`。其余全可选——降低模型"为填字段而编造"的概率。
2. **`additionalProperties: false`**：顶层与组件对象都拒绝未知键。幻觉字段（例如 `"result": "ok"`）在结构层就爆，而不是混进语义层。
3. **实例名不得含点**：端点格式 `instance.terminal` 用 `rpartition('.')` 解析；带点的实例名会让解析歧义（`a.b.c` 无法判断哪段是端子）。重名/多实例必须显式 `instance`。
4. **`values` 与 `args` 等价**：MASTER_PLAN §5 的 IR 用 `{instance.terminal: value}`；两种写法都接受，归一后进同一套字面量检查。
5. **类型兼容窄口径**：数值四类互转 + `String→Path`，其余必须同名。宁可多报 `TYPE_MISMATCH` 也不让"看起来能连"的线混过。
6. **组件级 `verified/golden` 只有与 registry 不一致才算自称**：northstar 会如实回显 registry 的 `verified=false`；若一刀切禁止回显，G2 之后北星的合法回显会被误杀。
7. **`missing[]` 不参与白名单**：它是"承认缺口"的通道，允许出现未造组件；但 strict 下非空即 `BLOCKED_COMPONENT`。
8. **verdict 白名单含北星四值**：`BLOCKED_LV / BLOCKED_COMPONENTS / NEEDS_G2_VERIFY / NOT_UNDERSTOOD` 合法；`NEEDS_G2_VERIFY` 不是 PASS（不在 PASS 集合里）。

## 6 错误码

核心 5 类（任务要求）：

| code | 触发 |
|---|---|
| `UNKNOWN_COMPONENT` | id 不在 registry（禁止编造） |
| `UNWIRED_TERMINAL` | 必连输入（required 且无 default）无 args/values/连线 |
| `TYPE_MISMATCH` | 字面量类型不符 / 连线方向错 / 类型不兼容 |
| `CYCLIC_DEPENDENCY` | wiring 数据流有环（报告给环路径） |
| `SELF_CLAIMED_PASS` | verdict 属 PASS 类，或 `verified/pass=true`，或自带 `golden`，或组件回显与 registry 不一致 |

扩展码（为了"报告可定位到具体病灶"，非任务要求）：
`UNKNOWN_TERMINAL`（端子名错）、`DUPLICATE_INSTANCE`（多实例未命名）、`INVALID_WIRING`（端点缺 `.`/实例未声明/北星 node 无法映射/terminal=null）、`UNKNOWN_VERDICT`、`GATE_BLOCKED`（仅 strict）、`BLOCKED_COMPONENT`（仅 strict）、`SELF_CLAIMED_BLOCK`（D-015 反滥用：自称 blocked 但组件已就绪）。

`issues[]` 统一形状：`{code, message, severity, component?, instance?, terminal?}` + 顶层分类 `blocked_components[]`、`external_deps[]`（NI-VISA 等运行时只提示、离线不校验）。
D-015 后：`severity` 恒出现（`error` / `warning`）；`issues[]` 只放 error，降级的进 `warnings[]`；报告另有 `blocked_justified` / `blocked_reasons[]`。
码表可自检：`python -X utf8 tools\plan_validate.py --catalog`（或 `--list-codes`；`--json` 可机器读）。

## 7 strict 与 D-010

`--strict` 对 components[] 每个 id 依次检查：

1. registry `verified is True`（D-007：证据在 `verified_at/golden/evidence`，不重复校验证据形状）；
2. `golden` 非空且文件存在；
3. `vi_path` 文件存在；
4. `missing` 为空。

任一失败 → `GATE_BLOCKED`（或 `BLOCKED_COMPONENT`）rc=4。
当前 14 组件全 `verified=false`、`golden=null`，所以 **strict 对真实计划必然失败**——这是设计意图，不是 bug：
先有 G2 真机数据，再谈自动生成。`rc=7`（EXIT_GATE）仍由 `gen\scripts\components.py gate|place|emit` 使用，两处判据一致（D-010）。
**D-015 不豁免 strict**：blocked 合法计划 rc=0 只表示"合法地承认缺口"，`--strict` 仍 rc=4。

## 8 离线能保证 / 不能保证

- **保证**：schema 合法、组件存在、端子名存在、连线方向/类型、无环、必连输入有来源、不自称通过、strict 门禁状态——全是纯文件检查，无 COM、无网络、无 LabVIEW。
- **不能保证**：VI 真能加载（L3）、真能跑出期望值（L4）、连接器样板正确（D-014 需采样比对）、NI-VISA 运行时存在。报告必须把 L2+ 标"未验证"。

## 9 与 northstar_orchestrate（task-25）的兼容矩阵

| 维度 | northstar 输出 | 校验器处理 |
|---|---|---|
| 顶层字段 | `req_normalized / lv_required / labview / gates / exit_code / notes` | schema 已收录；`plan_format="northstar"` |
| `intent` | 对象（candidates/label/score…） | 允许 string \| object |
| `components[]` | 富字段 `role/category/order/gate_status/blockers` | 允许；白名单仍查 `id` |
| `components[].verified/golden` | 如实回显 `false/null` | 不算自称通过（与 registry 一致） |
| `wiring[]` | `{from:{node,terminal,type}, to:{node,terminal,type}, kind,status,note}` | 允许；`node nK` 按 components[] 顺序映射实例 |
| `wiring[].terminal=null`（status=blocked） | 缺生产者（如 `visa.measure`） | `INVALID_WIRING`，message 带 `status=blocked` |
| `missing[]` | `{id, in_registry, kind, reason}` | 允许；`id` 归一进 `blocked_components` |
| `verdict` | 四值大写（task-27 起真实输出为 `blocked`） | 允许；`NEEDS_G2_VERIFY` 不判 PASS |
| `args` / `values` | task-27 起携带 `args`，未知值写 `null` 占位 | `null` = 没给参 → `UNWIRED_TERMINAL`（D-015 §4） |

**结论**（D-015 后实测）：结构 100% 兼容，`schema_errors=[]`、`plan_format=northstar`；真实计划（`verdict=blocked` + null args + missing 三个未登记组件）
得 **rc=0 + `blocked_justified=true`**，3 条 `UNWIRED_TERMINAL` 降级为 warning，4 个组件 `NOT_VERIFIED` + 3 个 `MISSING_COMPONENT` 作为阻塞理由列出。
即：**计划合法、不可生成**（strict 仍 rc=4）；生成要等 G2 打样与 registry 回填。

## 10 为什么不做"自由文本 → VI 字节"

- 直接让模型写 VI 字节 = 结构化二进制 + 校验链路全部失效：无法判断端子是否接全、类型是否对、连接器是否合法（6503 就是这么来的）。
- 计划 JSON 是可审计的中间层：人能读、diff 友好、可回灌报错、可缓存、可单测。
- 生成器是确定性的，同一计划 → 同一 VI（可做 golden/回归）；LLM 只负责"意图→组件选择"这一层不确定性。

## 11 接 LLM 的最小改动点（后续 M4-b）

1. **提示装配**：模板 A 的 registry 摘要可由 `gen\scripts\components.py list --json` 自动生成（别把 280 行 registry 原样塞 prompt）。
2. **回灌循环**：`plan_validate.validate_plan()` 返回的 `issues[]` 直接作为下轮用户消息；循环上限 2 次，靠 `exit_code` 退出。
3. **通过判据**：只认 `exit_code==0`（strict 时才认 `--strict` 的 0）；LLM 自述、`verdict`、`notes` 一概不作数。
4. **0 依赖**：不要为编排引入新库（无 langchain/pydantic-ai）；`jsonschema` 已在 dev 依赖里，运行时用它的 `Draft202012Validator`。

## 12 验收实录（2026-10-22 实测，venv python 3.12.10 + jsonschema 4.26.0）

```text
$ python -X utf8 tools\plan_validate.py gen/tmp/pv_demo/valid.json
[plan] verdict_ok=True strict=False components=2 wiring=1
[plan] 格式：canonical
[plan] 结果：OK（rc=0）

$ python -X utf8 tools\plan_validate.py gen/tmp/pv_demo/unknown.json
[plan] 语义问题 1 处（rc=4）：
  - UNKNOWN_COMPONENT：组件 'stats.mean' 不在 registry（禁止编造组件 id） [stats.mean]
[plan] 结果：INVALID（rc=4）

$ python -X utf8 tools\plan_validate.py gen/tmp/pv_demo/schema.json
[plan] schema 错误 2 处（rc=3）：
  - <root>：'components' is a required property
  - <root>：'verdict' is a required property

$ python -X utf8 tools\plan_validate.py gen/tmp/pv_demo/bad.json      → rc=2（JSON 解析失败：第 1 行第 2 列）
$ python -X utf8 tools\plan_validate.py gen/tmp/pv_demo/nope.json     → rc=2（文件不存在）
$ python -X utf8 tools\plan_validate.py                               → rc=2（用法）
$ python -X utf8 tools\plan_validate.py --print-schema                 → rc=0（合法 JSON schema）

# 北星真实计划（tools\northstar_orchestrate.py 产出，req="读 10 次电压求平均并保存成 CSV"）
$ python -X utf8 tools\plan_validate.py gen/tmp/northstar_plan.json
[plan] 格式：northstar
[plan] 语义问题 5 处（rc=4）：
  - INVALID_WIRING：wiring[4] 端点未解析（status=blocked）：节点 n2 没有可直接产出 Dbl Array 的输出端子…
  - UNWIRED_TERMINAL：必连端子没有输入：visa.open.resource（type=String）
  - UNWIRED_TERMINAL：必连端子没有输入：visa.query.command（type=String）
  - UNWIRED_TERMINAL：必连端子没有输入：file.write_csv.data（type=Dbl Array）
  - UNWIRED_TERMINAL：必连端子没有输入：file.write_csv.path（type=Path）
[plan] 计划内标记 blocked：parse.float_list, stats.mean, visa.measure
[plan] 结果：INVALID（rc=4）
```

- `python -m pytest tests\L0\test_plan_validate.py -q` → **45 passed**；
- 全仓 `python -m pytest -q` → **532 passed, 2 skipped**（2 skipped 为 L2，`LV_AVAILABLE` 未设，CI 同样跳过）；
- `python -m ruff check .` → **All checks passed!**

### 12.1 D-015 追加实录（task-28 实测）

```text
# 1) blocked 计划 + registry 缺口 → 合法（rc=0）；warning 与阻塞理由全部打印，不静默
$ python -X utf8 tools\plan_validate.py gen/tmp/blocked.json
[plan] 计划：…\gen\tmp\blocked.json
[plan] verdict_ok=True strict=False components=2 wiring=0
[plan] 格式：canonical
[plan] 降级为 warning 1 处（blocked 计划 + registry 可证明缺口，不阻断）：
  - UNWIRED_TERMINAL（warning）：必连端子没有输入：n1.text（type=String） [n1.text]
[plan] blocked_justified=true：2 条阻塞理由由 registry 证明：
  - NOT_VERIFIED: file.write_text（registry verified=False）
  - NOT_VERIFIED: util.wait_ms（registry verified=False）
[plan] 结果：OK（rc=0）

# 2) 自证阻塞（被引用组件 verified=true 且 golden 非空）→ rc=4
$ python -X utf8 tools\plan_validate.py gen/tmp/selfblock.json --registry gen/tmp/fake_ready_registry.json
[plan] 语义问题 1 处（rc=4）：
  - SELF_CLAIMED_BLOCK：计划自称 blocked，但 registry 显示被引用组件全部 verified=true 且 golden 非空（test.echo）：自证阻塞被拒绝
[plan] 结果：INVALID（rc=4）

# 3) 北星真实计划（task-27 起：verdict=blocked + args 用 null 占位 + missing 含组件/参数两类缺口）
$ python -X utf8 tools\plan_validate.py gen/tmp/ns_plan.json --json
rc=0  schema_errors=[]  plan_format=northstar  verdict=blocked  blocked_justified=true  issues=[]
warnings=[UNWIRED_TERMINAL ×3：n1.resource / n3.data / n3.path]
blocked_components=[visa.measure, parse.float_list, stats.mean]
blocked_reasons=7 条 = [NOT_VERIFIED ×4：visa.open/visa.query/file.write_csv/visa.close,
                       MISSING_COMPONENT ×3：visa.measure/parse.float_list/stats.mean]

# 4) 码表（只读，供 G2 与未来 LLM 提示使用）
$ python -X utf8 tools\plan_validate.py --catalog        → rc=0（12 个 error 码 + 3 个可降级码 + 退出码 0/2/3/4）
$ python -X utf8 tools\plan_validate.py --catalog --json → rc=0（键：schema / codes / downgradable / exit_codes）
```

> 实现细节：北星 `missing[]` 混有 `kind=args`（"n1.path / n3.data" 这类"参数待填"占位）。校验器只把
> `kind!=args` 当组件缺口，参数缺口交给 `UNWIRED_TERMINAL`（D-015 §4），因此不会误报"registry 无此 id"。

## 13 测试覆盖（46 例）

| 组 | 例数 | 覆盖 |
|---|---|---|
| 合法路径 | 3 | 最小计划 / default 满足 required / 带连线的两组件计划 |
| 核心语义 | 12 | UNKNOWN_COMPONENT、UNWIRED_TERMINAL、TYPE_MISMATCH（字面量/连线/方向）、CYCLIC_DEPENDENCY、UNKNOWN_TERMINAL、DUPLICATE_INSTANCE、SELF_CLAIMED_PASS×3、UNKNOWN_VERDICT |
| schema | 3 | 缺必填 → rc3、多余顶层键 → rc3、`--print-schema` 合法 |
| strict | 4 | 真实 registry 必 GATE_BLOCKED、临时 gated registry 放行、missing → BLOCKED_COMPONENT、复合严格计划 |
| CLI | 2 | 0/2/3/4 全路径 + `--json` 报告键 |
| northstar 兼容 | 9 | 真实形状结构通过、四 verdict、回显不算自称、missing id 形态、blocked wiring、node 映射、坏端点不冒 traceback、CLI 不出 rc3 |
| D-015 blocked 合法化 | 13 | blocked+缺口 rc=0、warning 全打印、strict 不豁免、未知组件不豁免、missing 声明 id 可证明、`kind=args` 不算组件缺口、SELF_CLAIMED_BLOCK、plan_only 不降级、TYPE_MISMATCH/INVALID_WIRING 降级、args=null→UNWIRED、北星真实形态 rc=0、`--catalog` 文本/JSON |

## 14 待拍板 / 后续

1. **北星计划 args 取值**：task-27 起北星已带 `args`（未知值 `null`），结构不再是问题；剩下的是 M4-a/G2 用真实用例补值。谁补（北星默认值表 vs LLM 填）留待生成器可用后再定。
2. ~~blocked 计划是否放宽必连检查~~ → **已由 D-015 裁决**：允许"合法地承认缺口"（rc=0 + `blocked_justified=true`），但 `--strict` 另判、仍 rc=4，且不引入 `plan_ready` 标志（生成器入口统一用 strict）。
3. **`instance` 命名校验**：当前只在解析端点时暴露带点实例名的歧义；若模型常犯，可前移成 schema 层 `pattern`。
4. **`tools` 与 `gen\scripts` 边界**：`plan_validate.py` 属 tools（不依赖 gen/scripts），错误码与 `gen\scripts\components.py`（EXIT_* / gate）保持同义；将来把 gate 判定逻辑提到共享模块时再统一。
5. **`SELF_CLAIMED_BLOCK` 收紧与否**：当前只在"被引用组件全部 verified=true + golden 非空"时拒绝；混合计划（部分 ready）走降级路径。等 G2 有真实数据后再看是否改成"任一 ready 组件即拒"。

## 15 D-015 落地对照

| D-015 条款 | 实现 | 证据 |
|---|---|---|
| ① `labview-plan/v1` 唯一规范，northstar 适配本校验器 | 校验器不因 `plan_format=northstar` / 四值 verdict / rich wiring 报 schema 错；北星侧 task-27 改输出形状 | §12.1 #3：`schema_errors=[]` |
| ② blocked 计划合法化：每个阻塞理由可由 registry 证明时，`UNWIRED_TERMINAL`/`INVALID_WIRING`/`TYPE_MISMATCH` 降级 warning、exit 0、输出 `verdict=blocked` + `blocked_justified=true` | `_apply_blocked_legalization()`；`_registry_gap()` 证 NOT_VERIFIED / NO_GOLDEN / MISSING_COMPONENT；`_missing_ids()` 允许 `missing[].id` 自证未登记；warning 与 error 分列打印 | §12.1 #1、#3；测试 12 例 |
| ③ 反滥用 `SELF_CLAIMED_BLOCK`（error, rc=4）：自称 blocked 但被引用组件全部 `verified=true` 且 golden 非空 → 拒绝 | `SELF_CLAIMED_BLOCK` 码 + `severity=error`；同时保留 `SELF_CLAIMED_PASS`（自称 PASS） | §12.1 #2；`codes()` 快照 |
| ④ `args` 缺失/`null` 仍算 `UNWIRED_TERMINAL`（不得当"已知值"） | `python_value_matches(None, ...)` 恒 False；`_check_literal` 对 `None` 视为未给 | `test_args_null_is_unwired` |
| ⑤ 码表自检 `--list-codes` / `--catalog` | `CODE_CATALOG` + `main` 早返回；文本与 `--json` 两形态 | §12.1 #4 |

**给 task-27 的答复**：北星真实计划（当前）过本校验器应得 **rc=0**（`verdict=blocked` + `blocked_justified=true`，3 条 `UNWIRED_TERMINAL` 降级为 warning、4 条 NOT_VERIFIED + 3 条 MISSING_COMPONENT 为阻塞理由）；
但 `--strict` 仍 **rc=4**，即"合法、不可生成"，直到 G2 打样并回填 registry。
