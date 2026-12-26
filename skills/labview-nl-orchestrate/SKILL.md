---
name: labview-nl-orchestrate
description: '把中文/英文需求翻译成受 schema 约束的 LabVIEW 计划 JSON，再由 tools/plan_validate.py 本地裁决（禁止模型编造组件、禁止自称 PASS）时使用；触发词：编排、计划 JSON、plan.json、选组件、LLM 编排、自然语言转 VI、幻觉、编造组件、plan_validate、UNKNOWN_COMPONENT、SELF_CLAIMED_PASS、strict 门禁、AIXML、aixml、写AIXML、生成VI、lint、generate、export、roundtrip；English: LLM plan orchestration, plan schema, component selection, plan validation, hallucination guard, no self-claimed PASS, AIXML text-to-VI, aixml lint/generate/export/roundtrip.'
---

# LabVIEW 自然语言编排契约

> 分工：**LLM 只产出计划 JSON；本地校验器只裁决；门禁与真机决定能不能生成/算不算通过。**
> 字段全表与错误码见 `references\plan-schema.md`；组件白名单是 `components\registry.json`（以文件为准，当前 19 个）。
>
> **2026-12-13 起：生成侧曾被降级**；**2026-12-21 起新增 AIXML 路线**（文本方言 → 真 `.vi`，
> vendored Zuehlke/labview-mcp composer，见 `references\aixml.md` 与 `tools\aixml.py`）：
> 「写 AIXML → lint → generate → LOAD_OK 门禁 → vi_flow run 数值断言」可用于从零写新 VI；
> 已有 VI 的精确修改仍以 `labview-vi-read-modify`（读 → 改 → 真机读数验）为主。
> 旧的「一句话需求 → 组件计划 JSON」契约保留为历史参考，不再据此主动发起生成。

## 何时用

- 用户给一句话需求（"读 10 次电压求平均存 CSV"），要落成可执行的组件调用计划。
- 已经有 `plan.json`，要判断它是否合法（组件存在、端子接全、类型对、无环、不自称通过）。
- 模型输出被 `UNKNOWN_COMPONENT / UNWIRED_TERMINAL / TYPE_MISMATCH / CYCLIC_DEPENDENCY / SELF_CLAIMED_PASS` 拦下，要把错误回灌给模型重试。
- 有人问"能不能让大模型直接生成 VI"——答案：不行，只能生成计划；VI 字节由确定性生成器负责。

## 一页速查

| 步骤 | 命令/动作 | 通过判据 |
|---|---|---|
| 1 选组件 | 模型读 `components/registry.json` 的 id（或 `components.py list`） | 只用白名单 id |
| 2 出计划 | 模型输出单个 JSON 对象（见 references 的 schema） | 结构合法 |
| 3 本地裁决 | `python -X utf8 tools/plan_validate.py gen/tmp/plan.json --json` | `exit_code==0` |
| 4 回灌重试 | 把 `issues[]` 原样贴回模型，要求只改被点名处 | 最多 2 轮 |
| 5 仍失败 | 输出 `missing[]` + 人工升级 | 不猜、不造 |
| strict 门禁 | 同上加 `--strict`（D-010：verified + golden + VI 存在） | rc=0 才允许生成 |
| blocked 计划 | `verdict=blocked` + 缺口写进 `missing[]`（D-015） | rc=0 + `blocked_justified=true`，缺口降级为 warning |
| 自证阻塞 | 被引用组件全部 `verified=true` 却写 `blocked` | ❌ `SELF_CLAIMED_BLOCK`（rc=4） |

退出码（唯一权威）：`0` 合法（含 blocked_justified 的 blocked 计划）/ `2` 用法或 IO / `3` schema 非法 / `4` 语义问题。

## 三段提示模板

### 模板 A：需求 → 组件选择（只许输出 JSON）

```text
你在为 LabVIEW 生成器做「组件编排」，不是写代码。
输入需求：<用户原话>
可用组件白名单（只允许这些 id）：<粘贴 registry.json 的 id + terminals，或 components.py list 输出>
输出：一个 JSON 对象，字段按 references/plan-schema.md 的 labview-plan/v1。
硬约束：
1. 禁止发明组件 id/端子名；缺能力就写进 missing[]（{id, reason}），不要用别的组件硬凑。
2. 必连输入（required 且无 default）必须有 args 值或来自 wiring 的连线；`null` 等于没给，仍报 `UNWIRED_TERMINAL`。
3. wiring 只能 from 输出端子 → to 输入端子；禁止取名含点的实例（会破坏端点解析）。
4. verdict 只能是 plan_only / blocked / needs_human / draft；禁止 PASS/VERIFIED/OK/DONE。
5. 禁止自带 verified=true / pass=true / golden（gate 与真机才给）。
6. 只有 registry 证明缺口（组件 verified=false / golden=null / 缺组件写进 missing）时才用 verdict=blocked；不许拿 blocked 掩盖可修的错。
只输出 JSON，不要解释、不要 Markdown 代码围栏。
```

### 模板 B：校验失败 → 定点重试

```text
你的计划被本地校验器拒绝，报告如下（原样）：
<粘贴 plan_validate.py --json 的 issues[] 与 schema_errors[]>
要求：
1. 只修改报告点名的组件/端子/连线/verdict，其它内容一字不改。
2. 不得通过删组件、改 verdict、加 verified 来消除报错。
3. UNKNOWN_COMPONENT → 换成白名单 id 或移到 missing[]；UNWIRED_TERMINAL → 补 args 或连线；
   TYPE_MISMATCH → 按端子类型换值/换端点；CYCLIC_DEPENDENCY → 拆环（数据流只能单向）。
4. 重新输出完整 JSON（不是 patch）。
```

### 模板 C：失败 → 人工升级（G2 / 缺组件）

```text
该计划无法在本机自动完成，请按下面格式交接人工：
1. 缺什么：missing[] 逐条（缺组件 / 缺 VI / 缺 NI-VISA 运行时 / 缺 LabVIEW 宿主）。
2. 已确定的部分：components[] 顺序 + 每步的 args 来源（用户原话/默认值）。
3. 需要人做什么：G2 在 LabVIEW 2025 32 位按工单造 VI（tools/workorder.py 产物）→ 回填 registry → 再跑 strict。
不要输出「应该能跑」「已验证」这类结论。
```

## 红线（违反即拒）

- **禁止编造组件/端子**：一切 id 必须来自 `components/registry.json`；缺失写 `missing[]`。
- **禁止自称通过**：`PASS/VERIFIED/OK/DONE/SUCCESS/RUNNABLE/GREEN` 及 `verified/pass/golden` 会被判 `SELF_CLAIMED_PASS`。
- **禁止自证阻塞**：`blocked` 必须由 registry 证明（D-015）；组件都已就绪还写 blocked → `SELF_CLAIMED_BLOCK`。
- **连接器必须复用采样**（D-014）：不允许按端子数推断 Pattern/conId；GUI 造 VI 必须照工单的连接器要求。
- **模型不碰字节**：不输出 VI/RSC/XML 二进制，不写 `gen\scripts\`；只输出计划 JSON。
- **不得绕过 strict**：未过 D-010 门禁（verified + golden + VI 存在）不允许进入生成阶段。
- **离线**：本契约零 COM / 零网络；`labview.running` 只是提示，不作为通过依据。

## 标准操作流程

1. **看白名单**：`python -X utf8 tools\plan_validate.py --print-schema`（schema）与
   `python -X utf8 gen\scripts\components.py list`（14 行组件清单）。
2. **让模型出计划**：用模板 A；计划先落盘 `gen\tmp\plan.json`（UTF-8，无注释）。
3. **校验**：`python -X utf8 tools\plan_validate.py gen\tmp\plan.json --json` → `exit_code` 决策。
4. **rc=3**（结构）：按 `schema_errors` 修字段（多数是 verdict 值、wiring 形态、多余顶层键）。
5. **rc=4**（语义）：按 `issues[].code` 走模板 B；同一错误两轮内不消失 → 模板 C 交接。
6. **strict**：`--strict` 对真实 registry 必然 `GATE_BLOCKED`（当前 14 组件全未验证）；G2 造完 VI 并回填后才可能 rc=0。
7. **交接生成器**：rc=0 的计划交给后续"计划→VI"管线（M4-b）；不要手工改计划里的组件顺序来"碰运气"。

## 与北星编排器（task-25）的关系

`tools\northstar_orchestrate.py` 是**确定性**需求→计划器（无 LLM）；现产出 `verdict=blocked` + `args`（未知值写 `null` 占位）+ `missing[]`。
实测真实计划过本校验器：`plan_format=northstar`、`schema_errors=[]`、**rc=0 + blocked_justified=true**（缺口降级为 warning），但**不能生成**（strict 仍 rc=4）。
要生成：G2 造 VI、回填 registry、补 args 后跑 `--strict`；细节见 `docs\review\NL_ORCH_CONTRACT.md`。
