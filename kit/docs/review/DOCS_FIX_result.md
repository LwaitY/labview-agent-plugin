# docs_lint 18 条 MEDIUM 阻塞修复报告（DOCS_FIX）

> 任务：task-41（看板 id `task-40`）。目标 `blocking` 18 → 0，且不改技术结论、不删文件、只动 `docs\`。
> 结果：**`DOCS_LINT_RESULT=OK blocking=0 rc=0`**；`ruff check .` 干净；`pytest -q` = 780 passed / 5 skipped（0 新增失败）。

## 0. 一句话结论

18 条阻塞**全部是入口文档的引用/数字**（不是技术结论），已用 18 处最小局部替换修掉：9 条改真实路径、3 条 registry 条数改为"以 registry.json 为准"，5 条裸写 27/27 加"S0 历史记录 + 以 BASELINES S1 为准"口径，1 条相对链接补层级。**没有删一行结论、没有删文件、没有碰任何事实源文档**（BASELINES / DECISIONS 未改）。

## 1. 最终体检数字

```
$ gen\tmp\.venv\Scripts\python.exe -X utf8 tools\docs_lint.py
FACTS baseline=S0.11 pytest=536 compile_files=143 golden=28 decisions=D-017 registry=19 skills=5
STATS docs=74 findings=292
DOCS_LINT_RESULT=OK blocking=0 total=292 rc=0
```

对比修复前：`blocking=18 total=310 rc=1` → **blocking 归零，总条数 -18（MEDIUM 全部消失，INFO 293→292 因改掉一处旧路径）**。

## 2. 18 条逐条（位置 → 旧 → 新 → 为什么）

### A. NUMBER_DRIFT：registry 14 → 19（3 条）

| # | 位置（原行号） | 旧 | 新 | 为什么 |
|---|---|---|---|---|
| 1 | `docs\COMPONENT_AUTHORING_SOP.md:36` | "`registry.json` 有 14 条（P0 6 + P1 8）" | "以 `components\registry.json` 为准（当前 19 条：P0 6 + P1 8 + wave-8 新增 5）" | task-38 扩到 19；写死条数必漂移，改为先指事实源再给当时值 |
| 2 | `docs\COMPONENT_AUTHORING_SOP.md:158` | 判据列 "JSON 可解析、14 条"；结论 "✅ 已验（14 条）" | "条数与 `components\registry.json` 一致（当前 19）"；"✅ 已验（19 条）" | 同上；判据本身应绑定事实源而非常量 |
| 3 | `docs\skills\labview-nl-orchestrate\SKILL.md:9` | "组件白名单是 `components\registry.json`（14 个）" | "（以文件为准，当前 19 个）" | 组件白名单是**运行时读取**的，数字只是提示 |

### B. HISTORICAL_CLAIM：裸写 27/27（5 条）

| # | 位置 | 旧 | 新 | 为什么 |
|---|---|---|---|---|
| 4 | `docs\PACKAGE_MANIFEST.md:4` | "**全量回归 27/27 全绿**（在本目录独立运行所得）" | 同句 + "（S0 历史记录，2026-10-21…；当前以 `docs\BASELINES.md` 的 S1 为准，S1 待 G2 回填）" | 27/27 是真机 S0 记录，不是当前门禁；不删结论，只加时间与事实源指针 |
| 5 | `docs\PACKAGE_MANIFEST.md:18` | "`batch_run.py run`：**27/27 PASS**（含…）" | 同句 + "（S0 历史记录…当前请以 S1 段为准）" | 同上 |
| 6 | `docs\QUICKSTART_zh.md:4` | "当前回归 **27/27**、冒烟 **12/12** 全绿" | "回归/冒烟口径以 `docs\BASELINES.md` 最新 S 段为准（27/27 与 12/12 均为 S0 历史记录；当前 S1 待 G2 回填）" | 新手第一入口必须给"去哪看真的数字"，避免把历史当现状 |
| 7 | `docs\skills\labview-verify\references\pipeline.md:71` | "## 4. 27 用例清单（`batch_20261021_225353.json`，27/27）" | "## 4. 27 用例清单（`gen\verify\batch_20261021_225353.json`，S0 历史记录 27/27；当前以 S1 为准）" | 顺手补全相对路径（该文件在 skills 里，裸文件名不可定位） |
| 8 | `docs\skills\labview-verify\references\pipeline.md:82` | `"27/27" 的证据强度` | `"27/27"（S0 历史记录，非当前证据）的证据强度` | 标题本身会让读者误以为是当前门禁 |

### C. REF_MISSING / LINK_MISSING：不存在的路径（9 条 + 1 条链接）

| # | 位置 | 旧 | 新 | 为什么 |
|---|---|---|---|---|
| 9 | `docs\COMPONENT_AUTHORING_SOP.md:112` | 快照落 `gen\verify\golden\file_write_text.sha256` | 快照落在 `gen\verify\golden\` 下、文件名 file_write_text.sha256（**尚未生成**——组件 VI 还没造） | 该快照属计划产物；保留路径形态但明确"未生成"，不再当既成事实 |
| 10 | `docs\QUICKSTART_zh.md:106` | 探针 `gen\scripts\tmp\probe_version.vbs` 应显示 version=… | 探针用 `cscript //Nologo gen\scripts\probe_lv.vbs`（期望 `OK version=25.1f0`），环境体检 `python tools\env_report.py` | `probe_version.vbs` 从未存在（T1 时代就漏记）；用真实探针脚本 + 环境报告替代 |
| 11 | `docs\QUICKSTART_zh.md:119` | 报告 `gen\REPORT.md` | 报告 `docs\REPORT.md` | 真实位置在 docs\，gen\ 下没有 REPORT.md |
| 12 | `docs\QUICKSTART_zh.md:119` | 交接 `gen\HANDOFF_T10_T11_NEXT.md` | "交接文档 HANDOFF_T10_T11_NEXT 属原项目历史归档（未纳入本包）" | 该文件只在原项目 gen\；本包不含，不能既指又说不存在 |
| 13 | `docs\skills\labview-interop\references\system-exec-and-visa.md:4` | 链接 `../../DECISIONS.md` | `../../../DECISIONS.md` | 文件在 `docs\skills\<skill>\references\`，到 docs 根是三层 |
| 14 | 同上 `:62` | "见 `docs\review\T8`" | "见 `docs\REPORT.md` 的 T8 节" | T8 是 REPORT.md 的小节号，不是文件 |
| 15 | 同上 `:86` | 入口脚本 `tools\py_bridge\run_json.py` **待建** | 入口 `tools\pybridge_cli.py`（子命令 run/emit-cmd/selftest），契约包 `tools\pybridge\`；早期 run_json.py 从未落地 | M4 实际落地的是 pybridge_cli + pybridge 包（拼写也变了），按现状改写 |
| 16 | `docs\skills\labview-template-extract\SKILL.md:49` | 建议 `gen\manifests\templates.json` | 建议在 `gen\manifests\` 下新建 templates.json（不再当既有路径） | 模板 registry 至今未建；"建议"不该写成路径引用 |
| 17 | `docs\skills\labview-template-extract\references\workflow.md:29` | 结论出处 `docs\HANDOFF_STRUCT_ARRAY.md` | "原始出处是原项目历史文档 HANDOFF_STRUCT_ARRAY.md（未纳入本包）；结论见 `docs\review\SUBVI_GEN_NTERM_AUDIT.md`" | 历史文档不在包内；换成仓内真实佐证 |
| 18 | `docs\skills\labview-template-extract\references\workflow.md:67` | ③（建议新建）`gen\manifests\templates.json` | ③（建议新建）`gen\manifests\` 下的 templates.json | 同 #16 |

## 3. 改动范围

| 文件 | 行数 | 改动处数 |
|---|---|---|
| `docs\COMPONENT_AUTHORING_SOP.md` | 194 | 3 |
| `docs\PACKAGE_MANIFEST.md` | 49 | 2 |
| `docs\QUICKSTART_zh.md` | 119 | 3 |
| `docs\skills\labview-interop\references\system-exec-and-visa.md` | 141（+1） | 3 |
| `docs\skills\labview-nl-orchestrate\SKILL.md` | 100 | 1 |
| `docs\skills\labview-template-extract\SKILL.md` | 63 | 1 |
| `docs\skills\labview-template-extract\references\workflow.md` | 92 | 2 |
| `docs\skills\labview-verify\references\pipeline.md` | 130 | 2 |
| **合计** | — | **18 处** |

纪律执行：
- **先 read 再 edit**：18 处全部用 edit 做局部替换，无整文件重写；与 task-37 重叠的文件未见内容冲突（若冲突按约定跳过，本次无需跳过）。
- **未改**：`docs\BASELINES.md`、`docs\DECISIONS.md`、`docs\INDEX.md`、`gen\`、`tools\`、`components\`、`tests\`、所有 review/ 报告正文。
- **未删**：任何文件与结论；旧表述均保留、只补时间与事实源。
- 本报告 §2 的"旧"列按需**原样引用**了那些不存在的路径/旧数字，因此 `docs_lint` 对本文件会新增若干 INFO（`REF_MISSING` / `NUMBER_DRIFT`）——这是引用现场，不是笔误；review/ 属归档分类，故只报 INFO、不进 blocking。

## 4. 未修项与理由

1. **`gen\verify\golden\` 与 `gen\manifests\` 的计划产物**（#9/#16/#18）：不是文档错误，是产品没做。文档已标注"尚未生成/建议新建"，等组件或模板落地后再改回引用。
2. **`tools\pybridge\` 的 CLI 用法细节**（#15）：只写了入口与契约包，没有把 `emit-cmd` 的完整参数表搬进 skill（属 `labview-interop` 正文范围，避免重复事实源）。
3. **`docs\skills\**` 的 `path:line` 与冻结基线 `0a562d1`**：仍是 INFO（11 处），不是 MEDIUM；按 INDEX §4-3 的纪律保留提示，不强行加免责句（会让 skill 变吵）。
4. **`REF_PLANNED / REF_MISSING INFO` 共 176 条**：均为历史报告快照与计划产物，按 task-39 的设计不追求零问题。

## 5. 复现

```powershell
cd D:\labviewAI
$py = "gen\tmp\.venv\Scripts\python.exe"
& $py -X utf8 tools\docs_lint.py                 # 期望 DOCS_LINT_RESULT=OK blocking=0 rc=0
& $py -X utf8 tools\docs_lint.py --kind REF_MISSING   # 只看路径类
& $py -X utf8 -m ruff check .
& $py -X utf8 -m pytest -q                       # 期望 780 passed, 5 skipped
```
