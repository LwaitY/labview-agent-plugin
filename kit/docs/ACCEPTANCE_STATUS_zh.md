# 验收状态（由 `tools/acceptance.py` 生成，勿手改）

> 生成时间：2026-12-25T00:23:59+08:00　|　判据定义：`docs/NORTHSTAR_ACCEPTANCE_zh.md`
> 汇总：✅ PASS 10　❌ FAIL 0　⛔ BLOCKED 3　⏭ SKIP 0

复跑：`python -X utf8 tools\acceptance.py`（生成离线证据）；`--no-run` 只看静态事实；`--check` 校验本文档是否过期。

| 判据 | 内容 | 状态 | 证据（命令 / 数值） | 下一步 |
|---|---|---|---|---|
| **A1** | 一句中文需求 → 计划 JSON，且机器裁决通过 | ✅ PASS | `D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 tools/plan_validate.py gen/verify/acceptance_plan.json --json` → ok=True verdict=needs_human blocked_justified=False blocked_reasons=0 | —（离线已证；装配仍需 A2） |
| **A2** | 计划 → 真实可加载 VI（无 6503/5574/0x2） | ✅ PASS | `g2.bat / tools\g2_gate.py（证据：gen/verify/g2_20261104_172732/summary.json）` → setup=PASS batch=27/27 exit=1 | `g2.bat` → 回贴 `gen\verify\g2_<ts>\PASSBACK.md` → `tools\s1_record.py`（本判据自动读最新 g2 证据，无需手改） |
| **A3** | 生成的 VI 运行并产出正确数值 | ✅ PASS | `g2.bat / tools\g2_gate.py（证据：gen/verify/g2_20261104_172732/summary.json）` → setup=PASS batch=27/27 exit=1；vibe=PASS | 同 A2；要求 batch 全绿 **且** 独立第二例 `vibe` PASS（两处读数都对） |
| **A4** | 硬件轴端到端：读 10 次 → 均值/标准差 → 落 CSV | ✅ PASS | `读 A4 证据 gen/verify/northstar/a4.json（schema=northstar-a4/1；生成用 tools\northstar_a4.py）` → n=10 mean=3.25 std=1.51383（ddof=1）csv=gen/verify/northstar/readings.csv 逐点一致（tol=0.001） | 造 `visa.open/query/close`+`file.write_csv` 组件 VI 并跑通第十次读数 → `tools\northstar_a4.py --record` 记 A4 证据（仪器已知值 + CSV）→ 本判据自动读，无需手改 ✅ |
| **A5** | 跨语言轴端到端：VI → System Exec → Python → JSON 回传 | ✅ PASS | `读 A5 证据 gen/verify/northstar/a5.json（schema=northstar-a5/1；生成用 tools\northstar_a5.py）` → 契约 v=1 ok=true result=3；错误 code=MISSING_ARG；非零退出 rc=3；log=gen/verify/l3_python_exec_capture_20261224.log（L3_PYTHON_EXEC=PASS） | 跑通跨语言轴（python_exec_capture/json 已在 registry verified）→ `tools\northstar_a5.py --record` 记 A5 证据（契约 ok/result/error.code）→ 本判据自动读，无需手改 ✅ |
| **A6** | 失败可解释、不假绿：阻塞必须给出可执行下一步 | ✅ PASS | `D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 tools/preflight.py --json` → rc=3 checks=11 每条 BLOCK 均有下一步建议（advice） | —（离线已证） |
| **A7** | 离线门禁一键可复跑 | ✅ PASS | `D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 tools/offline_gate.py --only ruff,compileall,golden --out D:\labviewAI\gen\verify\acceptance_gate` → OFFLINE_GATE=PASS rc=0（ruff+compileall+golden） | —（全量门禁见 `gen\verify\offline_*\REPORT.md`，本步只跑成本最低的 3 步） |
| **A8** | 可复现：golden 快照校验 + 除"打开 LabVIEW"外无人工步骤 | ✅ PASS | `D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 gen/scripts/golden.py check` → GOLDEN_RESULT=28/28 PASS | —（真机段的 S1 仍待 A2/A3） |
| **B1** | 任意端子数（≥4）vi.lib 调用可规划 + 装配 | ✅ PASS | `D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 gen/scripts/call_plan.py plan --callee D:\labviewAI\gen\templates\sub_add_template.vi --json` → schema=call_plan/v2 slots=3（装配侧需 G2，见 A2/A3） | 规划侧离线可证；装配侧需 G2（连接器/FP 采样）→ `docs\GUI_COLLECTION_ORDER_zh.md` 的 C1/C2/C3 |
| **B2** | 采样 VI 登记 → comp_fab 自动装配 P0 组件 | ✅ PASS | `D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 tools/comp_fab.py probe --p0 --json` → P0 6/6 offline_fabricable（sample=verified）；verified 采样 6 条 / 6 张；候选件 6/6 在 components/candidates | 缺证据时跑 `comp_fab.py build --p0`；P0 采样 VI 按 D-058 用 MCP 生成并登记（samples.py add --verified-at） |
| **B3** | String/Path/Error Cluster 隧道有样本并被验证 | ⛔ BLOCKED | FP 采样 total=148（String/Path/ErrorCluster 样本需 Z1） | 采 E1（error 线）＋ Z1（FP 对象）后由 `call_plan` 复测｜阻塞：硬边界：仓库无 String 隧道样本（task-34 审计） |
| **B4** | 结构扩展：序列/事件/For+Case 嵌套全参数化 | ⛔ BLOCKED | — | 见 `docs\MASTER_PLAN_v2_zh.md` §6 阶段 3｜阻塞：M5 未开始 |
| **B5** | 组件库达 30 个且 ≥80% verified | ⛔ BLOCKED | registry verified=19/19（门槛 30 个组件） | G2 + 采样后，按 `docs\COMPONENT_AUTHORING_SOP.md` 逐个转 verified｜阻塞：registry 组件全部未验证（见证据列） |

## 静态事实（每次重算，不缓存）

- registry：19/19 verified（`components/registry.json`）
- 连接器采样：19/39 verified（`components/samples.json`）
- FP 控件采样：63/148 verified（`components/fp_samples.json`）

## 读法（防止误读）

- **PASS 只表示"这条离线证据成立"**，不代表 North Star 达成；A2–A5 必须 G2 真机。
- **BLOCKED 不是失败**，但它必须给出可执行下一步（A6 正是判这一点）。
- 任何一项从 PASS 变 FAIL，离线门禁会红；改判据定义也要相应改 `tools/acceptance.py`。
