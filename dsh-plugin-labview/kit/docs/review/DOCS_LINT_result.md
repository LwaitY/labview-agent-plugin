# 文档索引 + 一致性巡检（DOCS_LINT）交付报告

> 任务：task-39。产出 `docs/INDEX.md`（文档地图 + 唯一事实源表）+ `tools/docs_lint.py`（四类自动检查）+ `tests/L0/test_docs_lint.py`。
> 纪律：只读仓库；未修改任何事实源文档（BASELINES / DECISIONS / MASTER_PLAN_v2 / NORTHSTAR_ACCEPTANCE / SESSION_PLAN）；未真删任何文件。

## 0. 一句话结论

仓库的**技术结论是健康的**，坏的是**入口文档的引用**：74 份 md（含新增 INDEX 与本报告）体检出 309 条 finding，其中 18 条阻塞**全部是笔误/过时入口**（registry 14→19、裸写 27/27、路径少一层/拼错），没有一条推翻既有机制结论；而"哪些能文件级生成、连接器为什么空、COM 崩机纪律"等核心结论经索引后都能指到唯一事实源。

- 阻塞密度：18 / 309 = 5.8%（其余 291 条为 INFO：历史快照、计划产物、已登记缺口）。
- 最贵的一条：`docs/QUICKSTART_zh.md`（新手第一入口）有 4 处失效引用 + 1 处过时数字。
- 最高风险的一条：`docs/BASELINES.md` 的 S1 段仍"待填"——**真机可信的全量回归至今没有产生**，但 5 份文档仍把 27/27 当现状读。

## 1. 交付物

| 文件 | 行数 | 作用 |
|---|---|---|
| `docs/INDEX.md` | 136 | §0 五分钟上手 / §1 文档地图（事实源、手册、技能、历史、已归档）/ §2 唯一事实源表（7 行）/ §3 状态快照（只写指针）/ §4 已登记不一致 / §5 可归档清单 / §6 维护规则 |
| `tools/docs_lint.py` | 702 | 四类检查 + 事实源解析 + 分类学 + `--json`/`--kind`/`--scope`/`--fix-quiet`；exit 0/1/2 |
| `tests/L0/test_docs_lint.py` | 340 | 26 例（合成仓库 + 真实仓库冒烟；不用 tmp_path，用 conftest 的 scratch） |
| 本报告 | 136 | 18 条阻塞逐条定位与修法 |

## 2. 工具怎么判（设计取舍）

**四类检查**（按需求限定，不做 Markdown 语法/渲染检查）：

| kind | 检查什么 | 判据 |
|---|---|---|
| `LINK_MISSING` | `[text](target)` 相对链接 | 目标文件不存在（排除 http/mailto/#/占位符） |
| `REF_MISSING` | 反引号里的仓库路径 | 路径不存在 → 先过占位符/计划产物/已登记缺口三道白名单 |
| `REF_PLANNED` | 计划中/派生产物 | `gen/out|tmp|extract`、`components/vi`、`sample_*` 等（README 里"将要生成"属预期） |
| `NUMBER_DRIFT` | 关键数字 | pytest 全量数、compile files、registry 条数、DECISIONS 上限、skills 个数 |
| `HISTORICAL_CLAIM` | 裸写 27/27 | 无"历史/期望/待/基线"等标记且不在 5 份授权文档内 |
| `DEPRECATED_REF` | 引用已取代文档 | 命中 `DEPRECATED` 表；索引/归档台账内出现旧名记 INFO（那是职责） |
| `LINE_NO_BASELINE` | skills 里 `path:line` | 未声明行号所属 commit（工作树 vs `0a562d1`） |

**严重度由文档分类决定**，不是由问题本身：

- `AUTHORITY`（8 份事实源）→ INFO：它们记录历史/被引用，不自我复检（`check_numbers` 对 BASELINES 直接跳过，避免自指噪声）。
- `active`（docs 根 + skills）→ MEDIUM；`archive`（review/REPORT/HANDOFF/旧计划）→ INFO。
- 结论：**同为笔误，写在新手入口就是阻塞，写进历史报告只是提示**——这正是"不追求零问题"的落地方式。

**事实源解析**（`parse_facts`，全场唯一"数字来源"）：

- BASELINES：`^## (S\d+(?:\.\d+)?)｜` 取最新**非"待填"**段 → 当前 S0.11（`docs/BASELINES.md:114`）。
- DECISIONS：`^## D-(\d{3})` 取最大 → 当前 D-017。
- registry：`components/registry.json` 的 `components` 数组长度 → 当前 19。
- skills：`docs/skills/` 子目录数 → 5；golden：`gen/verify/golden/*.sha256` → 28。

## 3. 18 条阻塞（逐条：位置 → 事实源 → 修法）

### A. registry 14 → 19（3 条，数字过时）

| 位置 | 症状 | 修法 |
|---|---|---|
| `docs/COMPONENT_AUTHORING_SOP.md:36` | "registry 14 条" | 改为"见 registry.json"（不写绝对值，避免二次漂移） |
| `docs/COMPONENT_AUTHORING_SOP.md:158` | 同上（缺口清单里） | 同上 |
| `docs/skills/labview-nl-orchestrate/SKILL.md:9` | "14 条组件" | 改为"19 条（以 registry 为准）"或删除数字 |

根因：task-38 把 registry 从 14 扩到 19（P0 6 + P1 8 + 新增 5），写死条数的文档没跟上。D-017 已决定 registry 作事实字段源——**文档不该复述条数**。

### B. 裸写 27/27（5 条，把历史记录当现状）

| 位置 | 症状 |
|---|---|
| `docs/QUICKSTART_zh.md:4` | "当前回归 27/27" |
| `docs/PACKAGE_MANIFEST.md:4`、`:18` | "全量回归 27/27 全绿" |
| `docs/skills/labview-verify/references/pipeline.md:71`、`:82` | 把 27/27 当门禁期望值 |

事实源：`docs/BASELINES.md:143` 的 S1 段仍是"待填"；27/27 是 S0 时代（2026-10-21）真机记录，证据文件 `gen/verify/batch_20261021_225353.json`。
修法：改写成「期望 `BATCH_RESULT=27/27`（待 G2）」；授权文档（G2_RUNBOOK / G2_DAY_CHECKLIST / NORTHSTAR_ACCEPTANCE / SESSION_PLAN / BASELINES）不受此限。

### C. 失效路径/链接（10 条，入口级笔误）

| 位置 | 症状 | 修法 |
|---|---|---|
| `docs/QUICKSTART_zh.md:106` | `gen/scripts/tmp/probe_version.vbs` 不存在（该脚本本就没有） | 改指 `hold_lv.vbs` 的 stdout 判据 |
| `docs/QUICKSTART_zh.md:119` | `gen/REPORT.md`、`gen/HANDOFF_T10_T11_NEXT.md` 不存在 | 真实位置 `docs/REPORT.md`；外部 HANDOFF 不进本包 |
| `docs/skills/labview-interop/references/system-exec-and-visa.md:4` | 链接 `../../DECISIONS.md` 少一层 | 应为 `../../../DECISIONS.md`（skills 比 docs 深一级） |
| 同文件 `:62` | `docs/review/T8` 不存在（是 REPORT 的小节号） | 改指 `docs/REPORT.md` 的 T8 节 |
| 同文件 `:86` | `tools/py_bridge/run_json.py` 拼写错 | 实际是 `tools/pybridge/` |
| `docs/skills/labview-template-extract/SKILL.md:49`、`references/workflow.md:67` | `gen/manifests/templates.json` 未建（M2 未做模板 registry） | 标"计划中"或改指 donor_index.json（已存在） |
| `references/workflow.md:29` | `docs/HANDOFF_STRUCT_ARRAY.md` 不存在（该文件只在外部 gen\） | 改指 `docs/review/SUBVI_GEN_NTERM_AUDIT.md` 或删引用 |
| `docs/COMPONENT_AUTHORING_SOP.md:112` | `gen/verify/golden/file_write_text.sha256` 尚不存在（组件未造成） | 标注"组件完成后生成"，或在计划产物白名单里补 `gen/verify/golden/` |

## 4. 三类"已知问题"的登记方式

1. **`gen/verify/batch_20261021_210533.json` 不存在（13 处引用）**：不进阻塞，进 `KNOWN_MISSING` 表并给出事实源 `docs/BASELINES.md:14` + 真实证据文件名。历史报告（B_history/C_verification/ROADMAP/SKILLS_result）**不要求改**——它们是快照；活跃文档改引真实文件即可。
2. **27/27 的口径**：两层处理——数字层走 `TWENTY_SEVEN_ALLOWED` 白名单；语义层要求在活跃文档里带"期望/待/基线"标记，否则记 `HISTORICAL_CLAIM`。
3. **skills 行号版本**：`docs/skills/**` 的 `path:line` 以**工作树**为准，冻结基线是 `0a562d1`；缺声明记 INFO，INDEX §4-3 固化了这条纪律。

## 5. 验收输出（真实）

```
$ gen\tmp\.venv\Scripts\python.exe -X utf8 tools\docs_lint.py
DOCS_LINT root=D:\labviewAI
FACTS baseline=S0.11 pytest=536 compile_files=143 golden=28 decisions=D-017 registry=19 skills=5
...
DOCS_LINT_RESULT=PROBLEMS blocking=18 total=309 rc=1

$ gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_docs_lint.py -q
26 passed in 1.62s

$ gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest -q
7 failed, 772 passed, 5 skipped in 151.00s
（7 条全部不属本任务文件，见 §7 归属）

$ gen\tmp\.venv\Scripts\ruff.exe check .
All checks passed!

$ gen\tmp\.venv\Scripts\python.exe -X utf8 tools\compileall_check.py
COMPILE_CHECK=PASS files=160 fails=0 broken=6（broken=6 是基线既有的 6 个坏 .vbs）
```

findings 分布（INFO 291 / MEDIUM 18 / HIGH 0）：`REF_PLANNED/INFO 91`、`REF_MISSING/INFO 82`、`NUMBER_DRIFT/INFO 54`、`HISTORICAL_CLAIM/INFO 35`、`LINE_NO_BASELINE/INFO 11`、`KNOWN_ISSUE/INFO 8`、`DEPRECATED_REF/INFO 7`、`LINK_MISSING/INFO 1`；MEDIUM 侧：`REF_MISSING 9`、`HISTORICAL_CLAIM 5`、`NUMBER_DRIFT 3`、`LINK_MISSING 1`。

## 6. 可删除 / 可归档（建议，未执行）

| 文件 | 建议 | 理由 | 风险 |
|---|---|---|---|
| `docs/MASTER_PLAN_zh.md` | 归档 | MASTER_PLAN_v2 §0.0 已覆盖 | 低 |
| `docs/ROADMAP_zh.md` | 归档但保留 | 8 条底座机制被 B 文档与 skills 引用 | 中：删了断引用 |
| 4 份 `HANDOFF_*.md` | 归档/删 | INDEX + REPORT 覆盖 | 低 |
| `review/M0/M1/M2_result.md` | 归档 | 已并入 BASELINES S0.5 | 低 |
| `review/SKILLS_result.md`、`SKILLS_v2_result.md` | 删 | 被 `SKILLS_v3_result.md` 取代 | 低 |
| `docs/QUICKSTART_zh.md`、`docs/PACKAGE_MANIFEST.md` | **重写而非删** | 是新手第一入口，但有 6 条过时/失效内容 | 中 |

## 7. 未做 / 未验证 / 归属

- **未修改任何被检出的问题**：18 条都在白名单之外的其他文档里（`docs/QUICKSTART_zh.md`、`docs/PACKAGE_MANIFEST.md`、skills 等），本任务写作用域只允许 4 个文件；每条已给修法，交 Lead 决定改谁。
- **未做**：标题锚点（`#section`）有效性、表格/图片渲染、CI 集成（适合进 `.github/workflows` 的 L0 步骤）、跨仓库（外部 `labview-vibe\gen`）文档。
- **非本任务红点（并发态，已判归属）**：全仓 `pytest -q` = `7 failed, 772 passed, 5 skipped`，7 条失败全部来自并行任务把 registry 从 14 扩到 19（task-38 新增 `visa.measure / stats.mean / parse.float_list / assert.compare / string.compare`）：
  - `tests/L0/test_comp_bd_gap.py` 4 条：其声明式清单缺这 5 个 id（`缺={...}`）；
  - `tests/L0/test_plan_validate.py` 3 条：用例把 `stats.mean`/`visa.measure` 硬写成 `in_registry: False`，现已在册。
  这两份测试与 `tools/docs_lint.py`、`docs/INDEX.md` 无耦合，本任务未改其任一文件。**修法**（交 Lead/并发任务）：把新 5 个 id 补进 comp_bd_gap 清单；把 plan_validate 用例改为动态取 registry。
- **未验证**：`docs_lint.py` 在 CI（Linux/无中文路径）下的行为；本机是 Windows + cp936 控制台，输出已全部走 ASCII 标签。
