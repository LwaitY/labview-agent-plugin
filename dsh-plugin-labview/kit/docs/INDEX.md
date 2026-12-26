# docs 索引（INDEX）——先读哪 3 份、数字以谁为准

> 用途：新接手者 5 分钟定位；出现"数字/结论冲突"时的唯一裁决入口。
> 本文件只做**地图 + 指针**，不复制事实；事实永远在 §2 指定的事实源里。
> 维护：见 §6。自动巡检：`python tools\docs_lint.py`（本文件也是它的检查对象）。
> 生成时间：2026-10-23（工作树为多任务并发态；行号以工作树为准，冻结基线见 §4-3）。

## 0. 5 分钟上手（按顺序读这 3 份）

1. **`docs/HANDOFF_2026-12-04_zh.md`**（交接文档，**最先读**）——现状、已验证/未验证清单、剩余任务、纪律与陷阱、新会话开场 60 分钟。
2. `docs/BASELINES.md` 的 **S1 段**（`docs/BASELINES.md` 最后的 S 段；真机 27/27 基线）——门禁到底多少；更早的 S0.x 是离线演进史。
3. `docs/ACCEPTANCE_STATUS_zh.md`（**生成物，勿手改**）——13 条 North Star 判据哪条 PASS / 哪条 BLOCKED、各自的复跑命令；判据定义在 `docs/NORTHSTAR_ACCEPTANCE_zh.md`。
4. `docs/DECISIONS.md`（D-001 起，append-only）——每个"我们为什么不那么做"。

> ⚠️ `docs/MASTER_PLAN_v2_zh.md` §0.0 停在 **wave-58**（2026-11-03），作为路线图仍有效，但**现状数字以交接文档 + S1 段为准**。


然后按角色挑：

| 你要做什么 | 读这份 |
|---|---|
| 今天开一次 LabVIEW 跑真机 | `docs/G2_DAY_CHECKLIST_zh.md` + `docs/SESSION_PLAN_zh.md` |
| 手工造 VI 采样（16 项，含耗时） | `docs/GUI_COLLECTION_ORDER_zh.md`（生成物，勿手改） |
| 造一个组件 VI | `docs/COMPONENT_AUTHORING_SOP.md` |
| 写/改用 .vi 堆结构、连接器 | `docs/skills/labview-vi-heap/SKILL.md` |
| 生成后怎么验、卡在哪一步 | `docs/skills/labview-verify/SKILL.md` |
| 查"当时怎么趟过来的" | `docs/REPORT.md`（唯一完整编年史，T1–T26） |

一句话现状（细节见 §3）：**离线门禁全绿；真机 G2 未跑（S1 待填，跑完用 python tools\after_g2.py 一条命令收尾）；组件 registry 19 条、0 条 verified。**

## 1. 文档地图

### 1.1 事实源（只读；本工具对它们的同类问题一律降级）

| 文档 | 一句话 | 什么时候读 |
|---|---|---|
| `docs/BASELINES.md`（977 行） | 门禁数字，append-only，S0 → S0.66（S1 为真机基线） | 任何"现在多少 passed / files" |
| `docs/DECISIONS.md`（536 行） | D-001 起（append-only），设计裁决 | 想知道"为什么选 A 不选 B" |
| `docs/MASTER_PLAN_v2_zh.md`（321 行） | §0.0 现状、§4 能力矩阵、§7 三条 spike、§9 里程碑 | 判断下一步做什么 |
| `docs/NORTHSTAR_ACCEPTANCE_zh.md`（66 行） | A/B/C/D 四级验收**判据定义**（状态看下一行） | 判断"算不算完成" |
| `docs/ACCEPTANCE_STATUS_zh.md`（34 行） | **生成物**：13 条判据的机器状态 + 证据 + 下一步（`tools/acceptance.py`） | 想知道"现在几条 PASS、为什么 blocked" |
| `docs/SESSION_PLAN_zh.md`（147 行） | 一次开机的 40–70 分钟顺序 | 约机器时间前 |
| `docs/G2_DAY_CHECKLIST_zh.md`（112 行） | 当天勾选单（T-3 → T+15） | 开 LabVIEW 当天 |
| `docs/COMPONENTS_SPEC.md`（162 行）+ `components/registry.json` | 组件契约与事实表 | 增删组件、改端子签名 |

### 1.2 操作手册（当天可执行）

| 文档 | 内容 |
|---|---|
| `docs/G2_RUNBOOK_zh.md`（151 行） | G2 五条主命令 + 失败码表 + "一次失败就停"铁律；**跑完一条命令收尾 `tools\after_g2.py`**；判红用 `tools\g2_triage.py` |
| `docs/G2_SAMPLING_WORKSHEET_zh.md`（506 行） | 6 张 GUI 采样页（每页含 slot 表/连接器/3 条离线命令/5 条断言） |
| `docs/GUI_COLLECTION_ORDER_zh.md`（487 行） | 16 项一次性采集工单，109 分钟，P0 最小集 42 分钟。**生成物**：改 `tools/gui_collection_plan.py` 后重生成 |
| `docs/COMPONENT_AUTHORING_SOP.md`（228 行） | 造组件九步（GUI 造 VI → 命名 → vi_ir 回读 → registry → golden → L1/L2/L3） |
| 从计划看"要装什么 / 缺什么 / 按什么顺序" | `python tools\plan_assemble.py gen/verify/acceptance_plan.json`（`ASSEMBLY=READY|BLOCKED`，缺口按解锁实例数排序；`--json` 的 `ready_path` 给"到 READY 还差几个动作"） |
| 现在卡在哪 / 下一步做什么 / 大概几分钟 | `python tools\next_action.py`（`NEXT_ACTION=g2|sampling|components|a4|demo`，逐阶段证据 + 可粘命令 + 粗估耗时；`--json` 给 `next-action/1`） | 下一轮/下一个人不必重新推理 |
| **一句话端到端演示（North Star 一条命令）** | `python tools\northstar_demo.py --req "读 10 次电压求平均并保存成 CSV"`（需求→计划→契约→证据→真机门禁→结论；末行 `DEMO=PASS|PASS_REGRESSION|FAIL|BLOCKED_EVIDENCE|BLOCKED_LV|PLAN_INVALID`；**`PASS` 需 A2/A3/A4 三条判据全 PASS，门禁绿但硬件轴未证只给 `PASS_REGRESSION`(rc=5)，见 D-022**；证据缺时直接给可粘命令清单） |
| G2 出红时"下一步做什么" | `python tools\g2_triage.py --dir gen\verify\g2_<时间戳>`（红步骤 → 诊断 + 下一步命令 + 文档锚点，写 `TRIAGE.md`，末行 `TRIAGE=...`；`blocked` 不算通过） |
| 造完组件 VI，判"能不能进组件库" | `python tools\component_intake.py --id <组件id>`（端子按名字对齐 registry / 采样是否 verified / golden 有没有；产 `INTAKE.md` + `REGISTRY_PATCH.json`，末行 `INTAKE=READY|BLOCKED`，**不置 verified**） |
| 把收货材料的 golden 安全写回 registry | `python tools\registry_patch.py apply --patch gen\tmp\intake\<id>\REGISTRY_PATCH.json [--dry-run]`（只写 `golden`，`verified` 一律不动；末行 `REGISTRY_PATCH=APPLIED|NOOP|REFUSED_*`） |
| `docs/QUICKSTART_zh.md`（188 行） | **当前入口速查**（wave-24 刷新）：三条命令、验证分级 L0–L4、G2 真机日流程、采样/组件/vi_edit、排障去哪 |
| `docs/PACKAGE_MANIFEST.md`（75 行） | 便携包清单与迁移：顶部「现在的入口」为准，其余为 S0 快照（原样保留作历史） |
| `docs/AGENT_BUNDLE_zh.md` | **交给别的 agent 的自装包**：`dist\agent-bundle-labview-v1.0.0.zip`（说明书 + 步骤表 + 三个安装器 + 自检 + 6 skill + 真机插件） |
| `docs/PLUGIN_CORE_zh.md` | 可迁移的真机插件 `dsh-plugin-labview-core`：7 个 `lvc_*` 工具、独立性证明、装法 |
| `docs/SKILL_PACK_zh.md` | 技能包 `labview-skill-pack`：打包 / 校验 / 安装 / 路径可移植 |

### 1.3 技能（`docs/skills/`，6 个；安装到用户 skills 目录后由 AI 按需自动加载）

| skill | 触发场景 | references |
|---|---|---|
| labview-vi-heap | VI 二进制/堆/类型表/连接器/子VI 链接 | blocks、connector-conpane、errors |
| labview-verify | 生成后验证、回归、失败排查 | pipeline、troubleshoot |
| labview-template-extract | 从现有 VI 提模板、参数化、登记 | workflow、templates、sample-registration |
| labview-interop | VISA/SCPI/串口/System Exec/Python 桥/位宽 | visa、python-c、system-exec-and-visa |
| labview-nl-orchestrate | 中文需求 → 计划 JSON → 本地裁决 | plan-schema |
| labview-vi-read-modify | 读已有 VI / 框图拓扑 / 连接器与类型树 / 改线拆线插原语 / 差分与真机验证 | ir-schema、edit-and-bridge、recipes |

安装：把 `docs\skills\*` 复制到 `C:\Users\user\.dsh\skills\`（目录名即 skill 名）。

### 1.4 历史与审查（`docs/review/`，40 份；只读快照）

- **机制类**（长期有效，被 skills 引用）：`B_history_and_mechanisms.md`、`A_codebase_audit.md`、`C_verification.md`、`R12_CONNECTOR.md`、`IR_result.md`、`IR_TYPES_result.md`、`IR_FEASIBILITY.md`、`SKELETON_NTERM.md`、`SUBVI_GEN_NTERM_AUDIT.md`、`VILIB_AUDIT_result.md`、`COMP_BD_GAP_result.md`。
- **里程碑类**（当时结论，数字不可引用）：`M0/M1/M2_result`、`M3A1/M3A2/M3A3`、`M4A_WORKORDER`、`NORTHSTAR_OFFLINE/ORCH`、`S1_RECORD`、`PREFLIGHT`、`A_AXIS/B_AXIS_result`。
- **交付报告类**：`SKILLS_v3_result.md`（最新；v1/v2 已取代）、`GUI_COLLECTION_result.md`、`SAMPLES_REGISTRY_result.md`、`COMPONENTS_SCAFFOLD_result.md`、`COMP_FAB_result.md`、`CALLPLAN_V2_result.md`、`NL_ORCH_CONTRACT.md`、`DOCS_LINT_result.md`。
- 共同纪律：**report 里的 "xx passed / 27 全绿" 是当时值**，引用请改指 BASELINES。

### 1.5 已归档 / 已被取代（不要再新增引用）

| 文档 | 被谁取代 |
|---|---|
| `docs/MASTER_PLAN_zh.md` | MASTER_PLAN_v2_zh §0.0 |
| `docs/ROADMAP_zh.md` | BASELINES（但其 8 条底座机制被 B 文档与 skills 引用，建议保留只读） |
| `docs/HANDOFF_SUBVI_NEXT.md` 等 4 份 HANDOFF | 本 INDEX + REPORT.md |
| `docs/review/M0_result.md` / `M1_result.md` / `M2_result.md` | BASELINES S0.5 |
| `docs/review/SKILLS_result.md` / `SKILLS_v2_result.md` | `SKILLS_v3_result.md` |

### 1.6 其他

- `docs/REPORT.md`（1869 行）：T1–T26 全开发与踩坑编年史，机制溯源第一来源。
- `docs/review/DOCS_LINT_result.md`：本索引配套体检报告（18 条阻塞问题的逐条定位与修法）。

## 2. 唯一事实源表（冲突时以此为准）

| # | 问题 | 以哪份为准 | 取法 | 不要用 |
|---|---|---|---|---|
| 1 | 门禁数字（pytest / compile / golden） | `docs/BASELINES.md` 最新非"待填" S 段 | 当前 S0.66，`docs/BASELINES.md` 的 S0.66 段（S1 之前） | review 里的"xx passed"、旧 S 段、MASTER_PLAN_zh |
| 2 | 决策与约束 | `docs/DECISIONS.md` | D-001 起（最新 D-031）；只 append | 各 report 里的"建议/应该" |
| 3 | 路线与完成度 | `docs/MASTER_PLAN_v2_zh.md` §0.0 | §0.0 表格 + 下一步六步 | `MASTER_PLAN_zh.md`（v1） |
| 4 | 验收状态（机器） | `docs/ACCEPTANCE_STATUS_zh.md` | **生成物**，`tools/acceptance.py`；`--check` 判过期 | 手写 ✅/❌、review 里"已达 L3"之类旧结论 |
| 5 | 验收判据（定义） | `docs/NORTHSTAR_ACCEPTANCE_zh.md` §1/§2 | A1–A8 / B1–B5 | 同上 |
| 6 | 当天操作顺序 | `docs/G2_DAY_CHECKLIST_zh.md` + `docs/SESSION_PLAN_zh.md` | 勾选单 + 节奏表 | 任何 report 的"以后要…" |
| 7 | 手工采集项与耗时 | `docs/GUI_COLLECTION_ORDER_zh.md` | 生成物；改源头 `tools/gui_collection_plan.py` | 手改生成物（下次重生成会覆盖） |
| 8 | 组件契约与清单 | `docs/COMPONENTS_SPEC.md` + `components/registry.json` | registry 当前 19 条、0 条 verified | SOP 正文里的旧条数（见 §4-4） |

> 机器可读：`python tools\docs_lint.py --json` 的 `facts` 字段就是上表 1/2/8 的实时解析结果。

## 3. 当前状态快照（只写指针，不复制数字）

- **真机日演练**：contract tests 钉住 G2 证据形状（`steps`+`exit_code`）；干跑绿证据 → `AFTER_G2=PASS`，红证据 → 自动 TRIAGE。
- **离线门禁**：BASELINES 最新 S 段（S0.61）；**37 步**离线门禁 PASS，各 selftest 全绿；端子规范 kind 已统一为 `Array<元素>`（D-017）；FP 控件采样通道已落地（D-018，登记≠可造）；North Star 的 `PASS` 需 A2/A3/A4 全 PASS（D-022）；S1 回填只强校验五个必需步骤，`skeleton` blocked/fail 只警告（D-024 修订）；组件前面板批量生成已落地但同 kind 多控件受限（D-052）
- **真机**：BASELINES 的 S1 段仍"待填"——可信的真机全量回归**尚未产生**；G2 按 D-001 由用户本人执行。
- **硬阻塞**：①G2 需 LabVIEW 2025 32 位在场 + VI 服务器 ActiveX；②A 轴按 D-019 走 LabVIEW TCP 直连假仪器（`visa.*` 需 32 位 NI-VISA，暂不装）；③组件采样与组件 VI 需 GUI 手工建（连接器 `samples.json` 0 条 verified、FP `fp_samples.json` 0 条 verified）。
- **免 GUI 采样**：`tools/donor_stage.py` 可把 10 个 donor 直接复制成采样件（只落 `gen/tmp`，D-033；复制≠验证）；`next_action` 的 sampling 阶段首条就是它。
- **组件库**：registry 19 条全部 `verified:false`（其中 10 条端子已对齐现成 vi.lib VI，D-032；9 条无 donor）；`gen/verify/golden/` 28 份快照；`components/vi/` 尚无真实组件 VI。
- **采集**：16 项 / 109 分钟；P0 最小集 5 项 / 42 分钟（Z1 → E1 → C1 → C2 → C3）。
- **文档体检**：`tools/docs_lint.py` 当前 **blocking=0**（total=321，INFO 为历史/计划产物；DOCS_FIX_result 记 18 条修法）。

## 4. 已登记的不一致（已知问题，不要重复排查）

1. **`gen/verify/batch_20261021_210533.json` 不存在**：13 处历史引用（MASTER_PLAN_zh、B_history、C_verification、SKILLS_result、ROADMAP_zh、verify skill 等）。真实回归证据是 `gen/verify/batch_20261021_225353.json`。历史报告不必改；活跃文档请改引真实文件。
2. **"27/27" 是 S0 时代真机记录，不是当前证据**。当前口径应写成「期望 BATCH_RESULT=27/27（待 G2）」。允许把它当门禁期望值写的只有：BASELINES、G2_RUNBOOK、G2_DAY_CHECKLIST、NORTHSTAR_ACCEPTANCE、SESSION_PLAN。
3. **行号有版本**：`docs/skills/**` 里的 `path:line` 以**工作树**为准；冻结基线是 commit `0a562d1`。核对历史行号用 `git show 0a562d1:<file>`。并行重构期间两者会漂移。
4. **registry 14 → 19（已修，wave-8）**：曾 3 处写 14（COMPONENT_AUTHORING_SOP 两处、nl-orchestrate SKILL 一处），已改为"以 registry.json 为准，当前 19"；再写新数字请先跑 docs_lint。
5. **13 组失效路径/链接（已修，wave-8）**：QUICKSTART 的 probe_version.vbs/gen/REPORT.md、interop 参考的 `../../DECISIONS.md` 层级、py_bridge 拼写、templates.json 未建、HANDOFF_STRUCT_ARRAY 外部目录、T8 指针等，已按 `DOCS_FIX_result.md` 逐条改为真实路径或标"历史归档/规划中"。（**wave-24**：`QUICKSTART_zh.md` / `PACKAGE_MANIFEST.md` 已整体刷新，旧路径口径清除）
6. **已知缺口登记**：`tests/schemas/manifest.schema.json`、`tests/L1/test_manifests.py` 是 D_tooling 的建议稿，从未落地。

## 5. 可删除 / 可归档清单（需 Lead 批准；本文件不执行）

| 文件 | 建议 | 理由 | 风险 |
|---|---|---|---|
| `docs/MASTER_PLAN_zh.md` | 归档 | v2 §0.0 已覆盖 | 低（v1 细节仅历史） |
| `docs/ROADMAP_zh.md` | 归档但保留 | 8 条底座机制被 B 文档引用 | 中：删掉会断引用 |
| 4 份 `HANDOFF_*.md` | 归档/删 | INDEX + REPORT 覆盖 | 低 |
| `review/M0_result` `M1_result` `M2_result` | 归档 | 并入 BASELINES S0.5 | 低 |
| `review/SKILLS_result` `SKILLS_v2_result` | 删 | 被 SKILLS_v3 取代 | 低 |
| `docs/QUICKSTART_zh.md` `docs/PACKAGE_MANIFEST.md` | **重写**（不是删） | 含失效命令与 S0 时代结论 | 中：新手第一入口 |
| `review/A_codebase_audit.md` `D_tooling.md` | 保留 | 唯一历史审计/工具设计记录 | — |

## 6. 维护规则

1. **新增文档**：放对目录 → 在 §1 加一行（一句话 + 何时读）→ 跑 `python tools\docs_lint.py --scope active`。
2. **写数字**：只在 BASELINES 新增 S 段时写绝对值；其他文档写"见 BASELINES S0.x"。
3. **废弃文档**：在 `tools/docs_lint.py` 的 `DEPRECATED` 表登记 + 本文件 §1.5 加一行。
4. **引行号**：明确写"工作树"或"冻结基线 0a562d1"，二者不混用。
5. **体检口径**：不追求 0 findings。INFO = 可接受的历史/计划产物；MEDIUM/HIGH 必须处理，或写进 §4 并给出事实源。
