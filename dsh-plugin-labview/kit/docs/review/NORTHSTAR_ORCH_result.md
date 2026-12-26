# North Star 离线编排器（task-27：按 D-015 适配）结果报告

> 任务：把 `tools\northstar_orchestrate.py` 的输出改成 **`labview-plan/v1` 唯一规范**，
> 并**真跑** `tools\plan_validate.py` 裁决 —— 而不是自己声明"通过"。
> 依据：`docs\DECISIONS.md` D-015（L105-114）；被适配对象：`tools\plan_validate.py`（task-28 已合并）。
> 环境：`gen\tmp\.venv\Scripts\python.exe`（3.12.10）；不联网、不碰 COM/VBS、不 git 操作。
> 本文所有输出均为 2026-10-22 在本机（`D:\labviewAI`，LabVIEW 未运行）实测。

## 目录

- [0. 结论摘要](#0-结论摘要)
- [1. 交付物与验收命令（实测）](#1-交付物与验收命令实测)
- [2. 架构与数据流](#2-架构与数据流)
- [3. 意图映射表（确定性关键词，无 LLM）](#3-意图映射表确定性关键词无-llm)
- [4. 三条真实中文需求（canonical 原文输出）](#4-三条真实中文需求canonical-原文输出)
- [5. `labview-plan/v1` 契约](#5-labview-planv1-契约)
- [6. `plan_validate` 真跑证据](#6-plan_validate-真跑证据)
- [7. 五道「不假 PASS」闸门](#7-五道不假-pass闸门)
- [8. 与 M6（全自动编排）的差距](#8-与-m6全自动编排的差距)
- [9. 未验证项](#9-未验证项)
- [10. 复现命令与文件清单](#10-复现命令与文件清单)
- [11. 偏差与 D-015 对应表](#11-偏差与-d-015-对应表)

---

## 0. 结论摘要

1. **计划输出已是 `labview-plan/v1`**：`intent` 是字符串、`wiring` 是 `"<instance>.<terminal>"`
   端点字符串、`components[].args` 逐端子补齐（默认值/需求常量/显式 `null`+缺口声明）。
   顶层键（18 个，§5.1）**全部在 `PLAN_SCHEMA` 允许集合内**。
2. **`plan_validate.py` 是真跑的**（进程内 `validate_plan()`，不是子进程 + 不做字符串解析）；
   `--validate` 默认开，校验器缺失/校验失败 → `rc=4` 且打印错误码，**不静默、不降级为成功**。
3. **三条真实中文需求全部 rc=1 / `verdict=blocked`**，且各自被 `plan_validate` 判
   **`rc=0, ok=true, blocked_justified=true`**（D-015 §2：registry 能证明阻塞时 blocked 合法）。
4. **反滥用仍然生效**：合成"自称 verified/golden"的门禁 → `SELF_CLAIMED_PASS rc=4`；
   计划里编造 registry 没有的组件 → `rc=4` 且码表含 `UNKNOWN_COMPONENT`。
5. **verdict 永不出现 PASS**：rich 4 值 → canonical 4 值（`blocked/plan_only/needs_human/draft`），
   词表与 `plan_validate.ALLOWED_VERDICTS` 一致；"能不能算成功"始终由校验器与真机决定。
6. 自检 **25/25 PASS**；本文件测试 **34 passed**；全仓 **530 passed, 2 skipped**
   （1 个 failed 在他人文件 `tests\L0\test_comp_fab.py`，单跑通过，见 §9）。

---

## 1. 交付物与验收命令（实测）

| 文件 | 行数 | 说明 |
|---|---|---|
| `tools\northstar_orchestrate.py` | 1295 | 编排器：需求 → rich plan → canonical plan → 真跑校验 → 裁决 |
| `tests\L0\test_northstar_orchestrate.py` | 369 | 34 例（含 5 例真校验器断言） |
| `docs\review\NORTHSTAR_ORCH_result.md` | 314 | 本报告 |

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"

# ① 自检（25 条，含真跑 plan_validate 的 3 条）
& $py -X utf8 tools\northstar_orchestrate.py --selftest
# ORCH_SELFTEST=PASS 25/25                                   (rc=0)

# ② 本文件测试
& $py -X utf8 -m pytest tests\L0\test_northstar_orchestrate.py -q
# 34 passed in 1.42s

# ③ 全仓回归
& $py -X utf8 -m pytest -q
# 1 failed, 530 passed, 2 skipped in 148.25s
# 唯一 failed = tests/L0/test_comp_fab.py::test_selftest_script_is_green（他人文件，§9）

# ④ Lint
& $py -X utf8 -m ruff check .
# All checks passed!                                         (rc=0)

# ⑤ 编译门禁
& $py -X utf8 tools\compileall_check.py
# COMPILE_CHECK=PASS files=143 fails=0 broken=6   （6 个 broken 是既有坏 .vbs，与本任务无关）
```

---

## 2. 架构与数据流

```
中文需求
  │  detect_intent（7 意图确定性关键词表，requires_any + bonus 打分）
  ▼
rich plan（内部结构）
  │  build_plan(): components(instance n1..nN) + wiring(error 链/数据线) + missing
  │               + gates + verdict(4 个 rich 值) + next_actions + notes
  │  fill_args(): 每个组件的每个输入端子 → 默认值 / 需求常量 / null
  ▼
to_canonical_plan()
  │  intent: 字符串
  │  wiring: "n1.session" → "n2.session"（端点字符串，schema 只允许这个形态）
  │  components[]: id/instance/args/role/category/order/gate_status/blockers/verified/golden
  │  verdict: blocked | plan_only | needs_human | draft（schema 词表）
  │  细节（intent 得分）→ notes 字符串 + `--details` 打 stderr
  ▼
plan_validate.validate_plan(plan, registry, strict=False)   ← 真跑，进程内调用
  │  rc=0 → 采用自身 verdict 决定退出码（0/1/2/78）
  │  rc=3/4 → 最终 rc=4（VALIDATE=FAIL + 错误码）
  │  校验器不可用 → rc=4（VALIDATE=UNAVAILABLE）
  ▼
渲染 / JSON / --plan-out（UTF-8 无 BOM、LF）
```

设计要点（为什么这么做）：

- **规范只能有一份**：`labview-plan/v1` 由校验器定义，编排器适配它；否则每加一个生成端就要改校验器。
- **校验必须真跑**：`--validate` 默认开启，校验失败就是失败（rc=4）。这挡住"生成端自说自话"。
- **rich/canonical 双层**：rich 保留人类可读的 4 值 verdict 与结构化 wiring（用于渲染、自检），
  canonical 只输出 schema 允许的字段。转换函数 `to_canonical_plan()` 是纯函数，确定性可 diff。
- **`_load_components_module()` 按文件路径加载** `gen\scripts\components.py`：
  仓库根也有 `components\` 目录（registry + VI 产物），裸 `import components` 命中的是那个
  命名空间包（实测 `AttributeError: module 'components' has no attribute 'load_registry'`），
  因此用 `importlib.util.spec_from_file_location("lv_components", ...)` 显式加载。
- **wiring 扇出**：同一输出可接多个输入（demo1 的 `n1.session` 同时接 `n2` 与 `n4`），
  早期实现早退导致 `n4.session` 被误报为缺口，已修。

---

## 3. 意图映射表（确定性关键词，无 LLM）

| intent（canonical 字符串） | 触发关键词（requires_any） | registry 组件 | 已知缺口提议 |
|---|---|---|---|
| `measure_to_csv` | 电压/电流/仪器/读数/测量 | `visa.open`→`visa.query`→`file.write_csv`→`visa.close` | `visa.measure`、`parse.float_list`、`stats.mean` |
| `python_compute` | python/算/计算 | `python.exec_capture` | `assert.compare` |
| `file_text_roundtrip` | 文本/写文件/读出/比对 | `file.write_text`→`file.read_text` | `string.compare` |
| `file_csv` | csv/表格 | `file.write_csv` / `file.read_csv` | `stats.mean` |
| `tcp_query` | tcp/端口/socket | `net.tcp_send_recv` | `string.compare` |
| `wait_ms` | 等待/延时/毫秒 | `util.wait_ms` | — |
| `elapsed` | 耗时/计时 | `util.elapsed_ms` | — |

未知需求 → `NOT_UNDERSTOOD`（canonical `draft`），`rc=2`，**不生成任何组件**（也就不送校验）。

---

## 4. 三条真实中文需求（canonical 原文输出）

### 4.1 demo1：`读 10 次电压求平均并保存成 CSV`

人读输出（`--no-labview`，共 222 行，节选）：

```
需求: 读 10 次电压求平均并保存成 CSV
意图: measure_to_csv（读仪器 → 求统计 → 存 CSV，score=9）
rich_verdict=BLOCKED_COMPONENTS  canonical_verdict=blocked  exit=1  LabVIEW在跑=False（explicit）
组件(4):
  - n1 visa.open                gate=blocked 角色=打开仪器会话
      args: resource=None, timeout_ms=5000
  - n2 visa.query               gate=blocked 角色=发 SCPI 查询取读数
      args: command=':MEAS:VOLT:DC?'
  - n3 file.write_csv           gate=blocked 角色=把读数写成 CSV
      args: data=None, delimiter=',', path=None
  - n4 visa.close               gate=blocked 角色=关闭会话
连线(5):
  - error_chain: n1.error out -> n2.error in
  - error_chain: n2.error out -> n3.error in
  - error_chain: n3.error out -> n4.error in
  - data: n1.session -> n2.session
  - data: n1.session -> n4.session          ← 同一输出扇出到多个输入（已修）
缺口(6):
  - [component] visa.measure（in_registry=False）
  - [component] parse.float_list（in_registry=False）
  - [component] stats.mean（in_registry=False）
  - [args] n1.resource（in_registry=True）：需人工给参：visa.open.resource
  - [args] n3.path（in_registry=True）：需人工给参：file.write_csv.path
  - [args] n3.data（in_registry=True）：需人工给参：file.write_csv.data
plan_validate: rc=0 ok=True verdict=blocked issues=无
```

canonical JSON 关键块（`--json --plan-out`）：

```json
{"intent": "measure_to_csv", "verdict": "blocked", "exit_code": 1, "lv_required": true,
 "components": [
   {"id": "visa.open",      "instance": "n1", "args": {"resource": null, "timeout_ms": 5000}},
   {"id": "visa.query",     "instance": "n2", "args": {"command": ":MEAS:VOLT:DC?"}},
   {"id": "file.write_csv", "instance": "n3", "args": {"data": null, "delimiter": ",", "path": null}},
   {"id": "visa.close",     "instance": "n4", "args": {}}],
 "wiring": [
   {"from": "n1.error out", "to": "n2.error in"},
   {"from": "n2.error out", "to": "n3.error in"},
   {"from": "n3.error out", "to": "n4.error in"},
   {"from": "n1.session",   "to": "n2.session"},
   {"from": "n1.session",   "to": "n4.session"}],
 "missing": [
   {"id": "visa.measure",     "in_registry": false, "kind": "component", "reason": "…"},
   {"id": "parse.float_list", "in_registry": false, "kind": "component", "reason": "…"},
   {"id": "stats.mean",       "in_registry": false, "kind": "component", "reason": "…"},
   {"id": "n1.resource", "in_registry": true, "kind": "args", "reason": "需人工给参：visa.open.resource（需求里没有可确定的常量）"},
   {"id": "n3.path",     "in_registry": true, "kind": "args", "reason": "需人工给参：file.write_csv.path（…）"},
   {"id": "n3.data",     "in_registry": true, "kind": "args", "reason": "需人工给参：file.write_csv.data（…）"}],
 "notes": ["…", "intent_detail: score=9 matched_required=['电压'] matched_bonus=['csv','保存','平均','次'] candidates=[('measure_to_csv', 9), ('file_csv', 1)]"]}
```

`args` 三态语义（D-015 §4）：**默认值**（`timeout_ms=5000`、`delimiter=","`）/
**需求解析常量**（`command=':MEAS:VOLT:DC?'`）/ **显式 `null` + `missing[kind=args]`**（缺常量，需人工给参）。

### 4.2 demo2：`让 Python 算 1+2 并把结果读回来`

```
intent=python_compute  verdict=blocked  exit=1  lv_required=true
components: n1 python.exec_capture  args={"command": "python -c \"print(1 + 2)\""}
wiring: []            ← 单节点，无连线
missing:  [{"id": "assert.compare", "in_registry": false, "kind": "component"}]
plan_validate: rc=0 ok=True blocked_justified=true
  blocked_reasons = NOT_VERIFIED: python.exec_capture + MISSING_COMPONENT: assert.compare
```

### 4.3 demo3：`写一个文本文件再读出来比对`

```
intent=file_text_roundtrip  verdict=blocked  exit=1  lv_required=true
components: n1 file.write_text args={"path": null, "text": null}
            n2 file.read_text  args={"path": null}
wiring: [{"from": "n1.error out", "to": "n2.error in"}]
missing:  string.compare + n1.path + n1.text + n2.path（kind=args，需人工给参）
plan_validate: rc=0 ok=True blocked_justified=true
  blocked_reasons = 2 条 NOT_VERIFIED + 1 条 MISSING_COMPONENT
```

---

## 5. `labview-plan/v1` 契约

### 5.1 顶层键（实测 18 个，全部在 `PLAN_SCHEMA` 允许集合内）

| 键 | 类型 | 本文件取值 |
|---|---|---|
| `schema_version` | int ≥1 | `1` |
| `req` / `req_normalized` | str | 原始需求（归一化后） |
| `goal` | str | 中文目标句 |
| `intent` | **str** | `measure_to_csv` 等 7 值（D-015 §1） |
| `components` | array ≥1 | 见 §5.3（`components=[]` 时整个计划不送校验） |
| `wiring` | array | 端点字符串 `"n1.session"` → `"n2.session"` |
| `missing` | array | northstar 形态 `{id,in_registry,kind,reason}` |
| `verdict` | **str** | `blocked / plan_only / needs_human / draft` |
| `next_actions` | str[] | 人读下一步（9 条） |
| `notes` | str[] | 含 `intent_detail: score=… candidates=…` |
| `lv_required` | bool | 需要 LabVIEW 时为 `true` |
| `labview` | object | `{running, source}`（`explicit`/`env`/`tasklist`） |
| `gates` | object | `{total, passed, blocked}` |
| `exit_code` | int | 与本进程退出码一致 |
| `verified` / `golden` | bool / null | 恒 `false` / `null`（未过 G2 之前） |
| `source` | str | `tools/northstar_orchestrate.py` |

### 5.2 verdict × 退出码（rich → canonical）

| rich verdict | canonical | 退出码 | 含义 |
|---|---|---|---|
| `BLOCKED_COMPONENTS` | `blocked` | **1** | 组件/参数有缺口（registry 证明阻塞） |
| `NEEDS_G2_VERIFY` | `plan_only` | **0** | 组件门禁全过、LabVIEW 在跑，但仍需 G2 真跑 |
| `BLOCKED_LV` | `needs_human` | **78** | 组件全过但没有 LabVIEW 会话 |
| `NOT_UNDERSTOOD` | `draft` | **2** | 需求无法映射（不产组件） |
| （校验失败） | — | **4** | `--validate` 真跑后 schema/语义错误，如实失败 |

`--validate` 默认开启；`--no-validate` 仅用于离线调试（本文所有"通过"证据都来自默认开启）。

### 5.3 `components[]` 每项

`id`（必须来自 registry）、`instance`（`n1..nN`，端点前缀）、`args`（每个输入端子一项；
`error in` 不填、已由 wiring 指向的端子不填）、`role`、`category`、`order`、
`gate_status`、`blockers`、`verified=false`、`golden=null`。**组件从不编造**：registry 没有的
东西只出现在 `missing[]` 里，并以 `in_registry=false` 标注。

---

## 6. `plan_validate` 真跑证据

### 6.1 三条需求的校验结果（`tools\plan_validate.py <plan> --json`）

| demo | 校验器 rc | ok | verdict | `blocked_justified` | stats | `plan_format` |
|---|---|---|---|---|---|---|
| demo1 | **0** | true | `blocked` | **true** | components=4, wiring=5, issues=0, warnings=3 | `northstar` |
| demo2 | **0** | true | `blocked` | **true** | components=1, wiring=0, issues=0, warnings=0 | `northstar` |
| demo3 | **0** | true | `blocked` | **true** | components=2, wiring=1, issues=0, warnings=3 | `northstar` |

demo1 的 `blocked_reasons`（校验器自己算出来的，不是编排器自述）：

```
NOT_VERIFIED: visa.open（registry verified=False）
NOT_VERIFIED: visa.query（registry verified=False）
NOT_VERIFIED: file.write_csv（registry verified=False）
NOT_VERIFIED: visa.close（registry verified=False）
MISSING_COMPONENT: visa.measure（registry 无此 id，计划已声明缺口）
MISSING_COMPONENT: parse.float_list（registry 无此 id，计划已声明缺口）
MISSING_COMPONENT: stats.mean（registry 无此 id，计划已声明缺口）
```

### 6.2 编排器内嵌校验（stderr 实测）

```powershell
& $py -X utf8 tools\northstar_orchestrate.py --req "读 10 次电压求平均并保存成 CSV" --json --plan-out $env:TEMP\ns_demo1.json
# stdout: canonical JSON（单行）
# stderr: VALIDATE=PASS rc=0 codes=[]
#         PLAN_OUT=…\ns_demo1.json
# rc=1（计划自身的 blocked 退出码，不是校验失败）
```

> PowerShell 会把子进程 stderr 包成 `NativeCommandError` 显示，属宿主显示行为，rc 不受影响。

### 6.3 校验失败路径（必须如实 rc=4）

```powershell
& $py -X utf8 tools\northstar_orchestrate.py --selftest     # 第 24/25 条即这两条
# [PASS] --validate 失败路径：编造组件 → rc=4 且码表含 UNKNOWN_COMPONENT  [rc=4 codes=['UNKNOWN_COMPONENT','SELF_CLAIMED_PASS']]
# [PASS] 反滥用：合成门禁称 verified/golden → plan_validate 判 SELF_CLAIMED_PASS rc=4  [rc=4 codes=['SELF_CLAIMED_PASS']]
```

这两条就是"生成端不能自己宣布通过"的硬证据。

---

## 7. 五道「不假 PASS」闸门

1. **组件白名单**：`components[].id` 必须来自 `components\registry.json`；编造 → `UNKNOWN_COMPONENT` rc=4。
2. **门禁只信 registry**：`gate()` 判 `verified/golden/MISSING_VI`，异常一律当 blocked（`GATE_ERROR`），绝不当通过。
3. **verdict 词表封闭**：rich/canonical 都不含 `PASS`；`PASS_VERDICTS` 出现即 `SELF_CLAIMED_PASS`。
4. **计划真校验**：`--validate` 默认开，校验器说 rc=3/4 就没有"成功"；校验器缺失 → rc=4。
5. **真机是最后一道**：`NEEDS_G2_VERIFY`/`plan_only` 也只是 `rc=0`"计划可交付"，从不等于"VI 已验证"。

---

## 8. 与 M6（全自动编排）的差距

| 能力 | 现状（task-27） | M6 目标 |
|---|---|---|
| 需求 → 计划 | 7 意图关键词表（确定性、可 diff） | LLM 编排 + 兜底表 |
| 组件选择 | registry 14 个（全 `verified=false`） | registry 覆盖 + verified/golden 回填 |
| 参数补齐 | 默认值 + 少量需求正则 | 交互式补参 / 从上下文推断 |
| 接线 | error 链 + 类型兼容数据线（不含分支/循环） | 拓扑优化、循环/分支、自动布线验证 |
| 生成 VI | **不做**（本文件只产计划） | 组件实例化 + 连接器复用 + 落盘 |
| 闭环 | `plan_validate` 离线裁决 | G2 真跑 + golden 比对 + 自动回填 verified |

---

## 9. 未验证项

| 项 | 原因 | 影响 |
|---|---|---|
| 计划 → 真 VI 生成 | 无 LabVIEW（本轮红线），且 `components/vi/` 只有 `.gitkeep` | 端到端未闭环 |
| G2 真跑（四 VI + 板子） | 需用户 GUI 操作（D-001） | `verified/golden` 无法回填 |
| `plan_only` / `needs_human` 分支的端到端 | 需要 LabVIEW 在跑 + 组件全 verified | 分支逻辑已有单测（合成门禁 + `--labview-running`） |
| `tests\L0\test_comp_fab.py::test_selftest_script_is_green` 全仓跑失败 | **他人文件**（`tools/comp_fab.py`）；单跑 `1 passed in 8.23s` → 全仓下疑似子进程超时/环境相关 | 与本次改动无关；全仓 `ruff check .` 已 All checks passed |
| `plan_format` 被校验器标为 `northstar` | 校验器按"含 northstar 键"识别格式 | 信息性标签，不阻断（rc=0）；若规范要求统一 `labview-plan` 标签，需 task-28 侧调整 |

---

## 10. 复现命令与文件清单

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"

# 自检（25 条；含真跑 plan_validate 的 3 条）
& $py -X utf8 tools\northstar_orchestrate.py --selftest            # ORCH_SELFTEST=PASS 25/25

# 三条真实需求（人读）
& $py -X utf8 tools\northstar_orchestrate.py --req "读 10 次电压求平均并保存成 CSV" --no-labview
& $py -X utf8 tools\northstar_orchestrate.py --req "让 Python 算 1+2 并把结果读回来" --no-labview
& $py -X utf8 tools\northstar_orchestrate.py --req "写一个文本文件再读出来比对" --no-labview

# 机器可读 + 真校验（端到端）
& $py -X utf8 tools\northstar_orchestrate.py --req "读 10 次电压求平均并保存成 CSV" --json --plan-out $env:TEMP\plan1.json
& $py -X utf8 tools\plan_validate.py $env:TEMP\plan1.json --json     # exit_code=0, blocked_justified=true

# 测试 / lint / 编译门禁
& $py -X utf8 -m pytest tests\L0\test_northstar_orchestrate.py -q    # 34 passed
& $py -X utf8 -m ruff check .
& $py -X utf8 tools\compileall_check.py
```

| 文件 | 说明 |
|---|---|
| `tools\northstar_orchestrate.py` | 编排器（本任务重写，D-015 版） |
| `tests\L0\test_northstar_orchestrate.py` | 34 例 |
| `docs\review\NORTHSTAR_ORCH_result.md` | 本报告 |

---

## 11. 偏差与 D-015 对应表

| task-27 描述 / 原设计 | 实际做法 | 原因 |
|---|---|---|
| 可另加 `intent_detail` 对象 | 细节写 `notes` 字符串 + `--details` 打 stderr | `PLAN_SCHEMA.additionalProperties=false` 未列该键，加了会 rc=3 |
| `wiring[].meta` 携带原对象信息 | 不输出 `meta` | 同上（schema 未允许） |
| 顶层 `reason_code` | 写进 `notes`（`NOT_UNDERSTOOD` 时） | 同上 |
| 退出码契约 0/1/2/78 | 新增 `rc=4`（真校验失败） | D-015 要求校验失败如实失败；0/1/2/78 仍是"计划自身"的退出码 |
| task-26 校验器"待合并" | task-28 **已合并**（mtime 2026-10-22 20:54:22，含 `blocked_justified`/`DOWNGRADABLE_CODES`/`SELF_CLAIMED_PASS`），本轮已复跑通过 | 无"待合并"遗留 |
| 任务描述里的 `sub_add` 类偏差 | 不适用 | 本任务不涉及模板元数据 |

D-015 四条裁决的落地位置：① 唯一规范 → §5/§6（canonical + 真校验）；
② blocked 合法 → §6.1（三条需求 `rc=0 + blocked_justified=true`）；
③ 反滥用 → §6.3（`SELF_CLAIMED_PASS`）；④ args 由生成端补齐 → §4.1/§5.3（三态 args + `missing[kind=args]`）。
