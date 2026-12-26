# plan-schema：计划 JSON 契约（labview-plan/v1）

> 权威实现：`tools\plan_validate.py` 的 `PLAN_SCHEMA`（可 `--print-schema` 打印）。
> 本文件是给模型/人看的速查；两者冲突时以代码为准（并更新本文件）。

## 1 顶层字段

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `req` | string | ✅ | 用户原话/需求（非空） |
| `components` | array | ✅ | ≥1，见 §2 |
| `verdict` | string | ✅ | 只能是 §6 允许值（PASS 类 → SELF_CLAIMED_PASS） |
| `schema_version` | int | — | 1 |
| `intent` | string \| object | — | 我们的字符串，或北星的意图对象 |
| `goal` / `source` | string | — | 说明性 |
| `wiring` | array | — | 见 §3 |
| `values` | object | — | `{"<instance>.<terminal>": 字面量}`（见 §4） |
| `tests` | array of object | — | 期望值/用例记录（不校验内容） |
| `missing` | array | — | 见 §5 |
| `next_actions` | string[] | — | 人工交接动作 |
| `verified` / `pass` | bool \| null | — | **必须缺省或 false/null**；true → SELF_CLAIMED_PASS |
| `golden` | string \| null | — | 同上 |

北星兼容顶层字段（可同时出现，校验器只做展示/审计）：
`req_normalized`(string)、`lv_required`(bool|null)、`labview`(object)、`gates`(object)、`exit_code`(int|null)、`notes`(string|string[])。
出现 `gates` 或组件带 `role` 时报告 `plan_format="northstar"`。其余未知顶层键 → schema 错误（rc=3）。

## 2 components[]

两种写法等价（单实例用字符串最省）：

```json
["util.wait_ms", {"id": "util.wait_ms", "args": {"ms": 100}}]
```

对象字段：`id`(必填，白名单)、`instance`(多实例唯一名，**不得含点**)、`args`(object，端子名→字面量)、
`depends_on`(string[])、`verified`/`golden`(仅作回显，与 registry 不一致才报 SELF_CLAIMED_PASS)。
北星兼容字段：`role`、`category`、`order`、`gate_status`、`blockers[]`。

规则：
- 同一 id 出现多次必须显式 `instance`，否则 `DUPLICATE_INSTANCE`。
- id 不在 `components/registry.json` → `UNKNOWN_COMPONENT`。
- `args` 的键必须是该组件的输入端子 → 否则 `UNKNOWN_TERMINAL`；输出端子写字面量 → `TYPE_MISMATCH`。
- 必连端子 = `dir=="in"` 且 `required` 且无 `default`；未在 args/values/wiring 中出现 → `UNWIRED_TERMINAL`。
- `args` 值为 `null` 视为**没给参**（北星用 `args:{...: null}` 占位）：不算提供了值，必连端子仍报 `UNWIRED_TERMINAL`（D-015 §4）。

## 3 wiring[]

三种形态：

```json
["n1.error out", "n2.error in"]
{"from": "n1.error out", "to": "n2.error in"}
{"from": {"node": "n1", "terminal": "error out", "type": "Error Cluster"},
 "to":   {"node": "n2", "terminal": "error in", "type": "Error Cluster"},
 "kind": "error_chain", "status": "suggested", "note": "..."}
```

- 端点格式：`<instance>.<terminal>`，实例必须已在 components[] 声明。
- 北星形态的 `node`（`n1`..`nN`）按 components[] 的**数组顺序**映射为实例；映射不到 → `INVALID_WIRING`。
- 北星 `terminal: null`（`status: "blocked"`，即生产者缺失）→ `INVALID_WIRING`，message 带 `status=blocked`。
- 源端子必须 `dir=="out"`、目标必须 `dir=="in"`，类型需兼容（§9）→ 否则 `TYPE_MISMATCH`。
- 数据流成环 → `CYCLIC_DEPENDENCY`（报告里给环路径）。

## 4 values

```json
{"values": {"util.wait_ms.ms": 100, "file.write_text.path": "gen/tmp/a.txt"}}
```

等价于把字面量放进对应组件 args；键的实例必须已声明，否则 `INVALID_WIRING`；端子/类型检查同 §2。

## 5 missing[]

```json
[{"component": "file.read_csv", "reason": "VI 未造", "blocked_by": "G2"}]
[{"id": "stats.mean", "in_registry": false, "kind": "component", "reason": "..."}]
```

`missing` 表示"计划承认的能力缺口"，不参与组件白名单校验；报告汇总到 `blocked_components`。
`--strict` 下 `missing` 非空 → `BLOCKED_COMPONENT`（缺口未补不许生成）。

## 6 verdict

| 值 | 含义 | 结果 |
|---|---|---|
| `plan_only` | 仅计划、未执行 | ✅ 合法 |
| `blocked` | 有阻塞项（配合 missing） | ✅ 合法；理由被 registry 证明时 rc=0 + `blocked_justified=true`（见 §7.1） |
| `needs_human` | 需人工/G2 | ✅ 合法 |
| `draft` | 草稿 | ✅ 合法 |
| `BLOCKED_LV` / `BLOCKED_COMPONENTS` / `NEEDS_G2_VERIFY` / `NOT_UNDERSTOOD` | 北星四值 | ✅ 合法（`NEEDS_G2_VERIFY` **不是** PASS） |
| `PASS`, `VERIFIED`, `OK`, `DONE`, `SUCCESS`, `RUNNABLE`, `GREEN` | 自称通过 | ❌ `SELF_CLAIMED_PASS` |
| 其它（含大小写变体） | 未知 | ❌ `UNKNOWN_VERDICT` |

## 7 错误码与触发条件

| code | 触发 | 严重度 |
|---|---|---|
| `UNKNOWN_COMPONENT` | id 不在 registry | 阻断生成 |
| `UNWIRED_TERMINAL` | 必连输入没有 args/values/连线 | 阻断生成 |
| `TYPE_MISMATCH` | 字面量/连线类型不兼容、方向不对 | 阻断生成 |
| `CYCLIC_DEPENDENCY` | wiring 数据流有环 | 阻断生成 |
| `SELF_CLAIMED_PASS` | verdict/verified/pass/golden 自称通过 | 阻断生成 |
| `UNKNOWN_TERMINAL` | 端子名不存在 | 扩展码，阻断 |
| `DUPLICATE_INSTANCE` | 多实例未命名/重名 | 扩展码，阻断 |
| `INVALID_WIRING` | 端点缺 `.`/实例未声明/北星 node 映射失败/terminal=null | 扩展码，阻断 |
| `UNKNOWN_VERDICT` | verdict 不在 §6 允许集 | 扩展码，阻断 |
| `GATE_BLOCKED` | `--strict` 下 D-010 门禁未过（NOT_VERIFIED / NO_GOLDEN / GOLDEN_MISSING / MISSING_RUNTIME） | 仅 strict |
| `BLOCKED_COMPONENT` | `--strict` 下计划带 missing | 仅 strict |
| `SELF_CLAIMED_BLOCK` | 自称 `blocked`，但被引用组件在 registry **全部** `verified=true` 且 golden 非空 | 阻断（D-015 反滥用） |

**严重度（D-015）**：上表默认全是 `error`（rc=4）。仅当 `verdict="blocked"` 且阻塞理由被 registry 证明（`blocked_justified=true`）时，
`UNWIRED_TERMINAL` / `TYPE_MISMATCH` / `INVALID_WIRING` 降级为 `warning`：issue 进报告 `warnings[]` 且 `severity="warning"`，
不改变 rc=0；warning 仍**全部打印**（人读输出有"降级为 warning"段），不许静默。

### 7.1 blocked 计划合法化（D-015 §2/§3）

`verdict="blocked"` 的计划不是"通过"，而是"合法地承认现在造不出来"。判定顺序：

1. **收集可证明的阻塞理由**（`blocked_reasons[]`）：
   - 被引用组件 `verified is not True` → `NOT_VERIFIED: <id>`；
   - `golden` 为空 → `NO_GOLDEN: <id>`；golden 文件不存在 → `GOLDEN_MISSING`；`vi_path` 不存在 → `MISSING_RUNTIME`；
   - `missing[]` 里的 id 不在 registry → `MISSING_COMPONENT: <id>（计划已声明缺口）`。
2. `blocked_justified = verdict=="blocked" and reasons 非空`。为真时按上面的严重度规则降级，rc=0，
   报告 `verdict="blocked"`、`blocked_justified=true`、`blocked_reasons[...]`、`warnings[...]`（`issues[]` 只留 error）。
3. **反滥用**：若 `referenced 组件非空 and reasons 为空` → `SELF_CLAIMED_BLOCK`（error，rc=4）。
   自证阻塞与自证通过一样不允许："blocked 由 registry 证明，不由模型自称"。
4. 未声明为 `missing` 的编造组件仍是 `UNKNOWN_COMPONENT`（error，不因 blocked 豁免）；`args:null` 仍是 `UNWIRED_TERMINAL`。
5. `--strict` 与 blocked 合法化**不叠加**：strict 下照样 `GATE_BLOCKED` / `BLOCKED_COMPONENT`（rc=4）。

码表自检：`python -X utf8 tools\plan_validate.py --catalog`（人读）或 `--catalog --json`（机器读，
键：`schema / codes[{code,severity,meaning}] / downgradable[{code,note}] / exit_codes`）；`--list-codes` 是别名。

## 8 退出码

| rc | 含义 | 典型 |
|---|---|---|
| 0 | 合法（strict 时含门禁全过；含 `blocked_justified=true` 的合法 blocked 计划） | 可交给生成器 / 交人工补 VI |
| 2 | 用法/文件不存在/JSON 解析失败 | 修路径或 JSON |
| 3 | schema 非法（结构） | 按 `schema_errors` 修 |
| 4 | 语义问题（含 strict 门禁、SELF_CLAIMED_BLOCK） | 按 `issues` 修/重试/升级 |

`--json` 输出键：`ok, exit_code, strict, verdict, blocked_justified, schema_errors, issues[], warnings[], blocked_reasons[], stats{components,wiring,issues,warnings}, blocked_components, external_deps, instances, plan_format`。
`issues[]` 只放 error；`warnings[]` 是 blocked 合法计划里降级的码（形状相同，多一个 `severity:"warning"`）。

## 9 类型兼容（`type_compatible`）

| 源 → 目标 | 允许 | 说明 |
|---|---|---|
| 数值 I32/U32/U16/DBL 互连 | ✅ | LV 隐式强转 |
| `String` → `Path` | ✅ | 路径字面量常写作字符串 |
| 其它（含 Error Cluster/VISA Refnum/Dbl Array 等） | 仅同名 | 不做宽泛转换 |

字面量类型检查（`python_value_matches`）：I32/U32/U16 要 int（且范围内）、DBL 要 int/float、String/Path 要 str、Bool 要 bool、Dbl Array 要数值列表、Timestamp 要 str、其余保守放行。

## 10 示例

最小合法：

```json
{"req": "等待 100ms", "components": [{"id": "util.wait_ms", "args": {"ms": 100}}], "verdict": "plan_only"}
```

带连线（error 簇串联）：

```json
{"req": "先等再写文件", "components": [
  {"id": "util.wait_ms", "instance": "wait", "args": {"ms": 50}},
  {"id": "file.write_text", "instance": "save", "args": {"path": "gen/tmp/a.txt", "text": "hi"}}
], "wiring": [{"from": "wait.error out", "to": "save.error in"}], "verdict": "plan_only"}
```

北星形态（`verdict=blocked` + args 用 null 占位 + missing 声明缺口 → rc=0，缺口降级为 warning）：

```json
{"req": "读电压存 CSV", "verdict": "blocked",
 "components": [{"id": "visa.open", "order": 1, "gate_status": "blocked", "verified": false,
                 "args": {"resource": null, "timeout_ms": 5000}}],
 "wiring": [], "missing": [{"id": "stats.mean", "in_registry": false}],
 "gates": {"blocked": 1, "passed": 0, "total": 1}, "labview": {"running": false}}
```

## 11 strict 模式（镜像 D-010 双门禁）

`--strict` 对 components[] 里每个 id 依次要求：
1. registry `verified is True`；
2. `golden` 非空且文件存在；
3. `vi_path` 文件存在；
4. `missing` 为空。

任一不满足 → `GATE_BLOCKED` / `BLOCKED_COMPONENT`（rc=4）。当前 14 个组件全 `verified=false`，
所以 strict 对真实计划**必然失败**——这是设计意图：G2 造完 VI、数据回填后才可能 rc=0。
**注意**：§7.1 的 blocked 合法化只影响 rc 与 issue 严重度，**不豁免 strict**——`--strict` 对 blocked 计划仍 rc=4。
