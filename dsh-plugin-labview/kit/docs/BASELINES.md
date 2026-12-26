# 基线冻结记录（BASELINES）

> 目的：给"此刻能跑通的东西"留一个可回滚、可引用的锚点。之后任何重构都必须能回到这里对照。
> 维护：Lead。每次产生新基线（复跑全绿）追加一行，**不要覆盖历史行**。

## S0｜2026-10-22 冻结（M0，重构前原始状态）

| 项 | 值 |
|---|---|
| git commit | `0a562d1` `chore: import pre-refactor baseline (1117 files, M0 freeze)` |
| git 可执行 | `D:\Claude\Git\cmd\git.exe`（2.54.0.windows.1），`core.autocrlf=false` |
| 跟踪文件数 | 1117（含 `gen\scan` 3.16 MB 不可再生资产、`gen\verify` 历史证据、`gen\extract` 可再生） |
| 未跟踪（.gitignore） | `gen\out\`、`gen\tmp\`、`gen\edit\`、`__pycache__` 等运行时产物 |
| 回归证据 | `gen\verify\batch_20261021_225353.json` — sha256 `34CBE3E7CA08D4B8D04C95ED2CD44024DCE9B7F89E15782D1B918C670D673823`，`total=27 pass=27`，LabVIEW 25.1f0 32 位，2026-10-21 22:53 实测 |
| 环境 | Python 3.12.10 64 位（`C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe`）；LabVIEW 2025 32 位 `25.1f0`；cscript `C:\Windows\SysWOW64\cscript.exe`；控制台 cp936 |
| 已知坏点（冻结时仍存在） | ① `gen\scripts\gen_verify_vbs.py` 编码损坏（GBK 且丢字节）→ `compileall` 失败；② GBK 控制台下 `batch_run.py run` 第 7 例 `UnicodeEncodeError`；③ 回归假绿（`gen\scripts\diff_regress.py:166` 把 `absent` 判为通过）；④ 期望值与被测同源（`gen\scripts\vibe.py:319-327`、`gen\scripts\batch_run.py:57-67`）；⑤ `gen\scripts\scan_prims.py:31` 等 3 处指向另一台机器的绝对路径 |
| 可离线复现的验证级别 | **L1**：对已有 VI 做回提取 + uid 图分析（`prim_add` 实测 rc=0、objects=57、dangling=0、duplicates=0）。GEN 阶段必须 LabVIEW 在场 |

### 为什么冻结 `gen\scan` 而不冻结 `gen\out`
- `gen\scan`（3.16 MB，含 donor VI/XML 索引）是**不可再生**资产：生成它的脚本写死了另一台机器的路径，源工程已不在；丢了就无法重建"NI 原语目录"。
- `gen\out`、`gen\tmp`、`gen\edit` 是运行时产物，随时可重建，故不入库。

### 回滚用法
```powershell
cd D:\labviewAI
D:\Claude\Git\cmd\git.exe stash        # 或 commit 当前改动
D:\Claude\Git\cmd\git.exe reset --hard 0a562d1
```

## S0.5｜2026-10-22 "离线门禁全绿"（M0+M1+M2 完成，**当前可用基线**）

| 项 | 值 |
|---|---|
| git commit | `3afa376` `feat(M0-M2): 止血 + 可信回归 + 工程地基 + 知识固化`（在 `0a562d1` 之上，90 个文件变动） |
| 门禁（Lead 亲自复跑） | `pytest -q` → **53 passed, 2 skipped**（L2/L3 因无 `LV_AVAILABLE` 跳过）<br>`ruff check tests tools` → **All checks passed**<br>`python tools\compileall_check.py` → **COMPILE_CHECK=PASS files=90 fails=0**<br>`python tools\gbk_console_test.py` → **GBK_CONSOLE_TEST=PASS 6/6**<br>`python tools\regress_selftest.py` → **SELFTEST=8/8**（absent→判红、缺块→判红、篡改→判红、无 LabVIEW→rc=78 阻断） |
| 修复的 5 个坏点 | ① `gen_verify_vbs.py` 可编译（`--selftest` → `MATCH 38/38`）；② GBK 控制台不再崩（`batch_run.py list` rc=0、27 行齐全）；③ `diff_regress` absent→error（假绿根因实为块名 `main_BDHb.xml` vs 裸名 `BDHb` 不匹配）；④ 期望值移入 `gen\verify\expectations\`（6 份，文件用例有真实期望）；⑤ 新增 `golden.py` + `gen\verify\golden\` 28 份语义块快照 |
| 新增工具 | `tools\{env_report,compileall_check,gbk_console_test,regress_selftest}.py`；`tools\vi_ir.py`（M3 静态提取，见 S0.6） |
| 新增工程设施 | `pyproject.toml`、`requirements-dev.txt`、`tests\`（15 文件，L0 51 例/L1 2 例）、`.pre-commit-config.yaml`、`.github\workflows\ci.yml`（仅 L0+L1） |
| 新增知识资产 | `docs\skills\`（4 个 skill 草稿，1071 行）、`docs\COMPONENTS_SPEC.md`（组件库规范 v0）、`docs\review\{IR_FEASIBILITY,M0_result,M1_result,M2_result,SKILLS_result}.md` |
| 依赖环境（本机） | pytest 9.1.1 / ruff 0.17.1 / jsonschema 4.26.0，装在 `gen\tmp\.venv`（沙箱拦截全局 pip；CI 用标准 pip） |
| **仍未验证** | 真机 27/27 复跑（`G2`，需 LabVIEW 打开 + ActiveX）；`vi_ir.py` 的 L2 侧（把提取到的 callee 端子写进 caller 并加载） |

### 回滚到 S0.5
```powershell
cd D:\labviewAI
D:\Claude\Git\cmd\git.exe reset --hard 3afa376
```

## S0.6｜2026-10-22 M3 静态半程（IR 提取器）

| 项 | 值 |
|---|---|
| 工具 | `tools\vi_ir.py`（781 行，只读：`.vi` → 端子/控件/子VI 依赖 JSON，零 COM）、`tools\vi_ir_selftest.py`（65 条断言） |
| 门禁 | `tools\vi_ir_selftest.py` → **VI_IR_SELFTEST=PASS 65/65 (4.5s)**；6 样例解析 688–759 ms/个 |
| 交叉验证 | 端子表的槽位数/FlatTypeID 顺序/名称/类型与 `gen\scripts\subvi_gen.py` 纯函数独立复算一致；与三处人工记录（`0=结果/1=输入B/2=输入A`、`pattern=0x10`、`conId=4802`、`cons=[164,124,72]`）逐项一致 |
| **关键发现** | **`gen\out` 31 个生成 VI 中 29 个连接器为空**（`conPane` 12 槽但 0 个 `ConnectionDCO`）→ 生成的 VI 目前**不能被当子VI 调用**；真实接口只有前面板控件名。只有模板法产物（`sub_add_template.vi`、`callee`）有 3 端子 |
| 交接缺口 | `vi_ir` 未导出 VCTP 原始 defs；M3-a 后半程需 `FlatTypeID→{Type,children,raw}` 闭包（`subvi_gen.collect_import_order` 的输入）→ 下一步给 vi_ir 加 `--types` |
| 未验证 | 写回 caller + LabVIEW 加载（需 G2）；`.llb`（本机是目录）→ 明确 `UNSUPPORTED` exit 3 |

## S0.7｜2026-10-22 第二轮（R12 定案 + 类型闭包 + 组件脚手架 + 知识 v2）

| 项 | 值 |
|---|---|
| 门禁 | `pytest -q` → **67 passed / 2 skipped**；`ruff check tests tools gen\scripts\components.py` → **All checks passed**；`COMPILE_CHECK=PASS files=96 fails=0 broken=6`；`VI_IR_SELFTEST=PASS 75/75`；`VI_TYPE_REMAP_SELFTEST=PASS 24/24`；`tests\L0\test_components.py` → 14 passed |
| R12 定案 | 连接器空**不是** `save_vi` 规范化导致：GUI 模板副本经 `pylabview -c` + `save_vi.vbs` 仍 3 端子；真因是 FP 骨架自带空连接器（`conId=4815, cons 0/12, conNum=-1`）+ `gen\scripts` 对 connector 字段零命中 → **走骨架模板库**（D-006） |
| 类型闭包 | `tools\vi_ir.py` 981 行（`--types`/`--types-out`）、`tools\vi_type_remap.py` 542 行（`plan_remap` 纯函数 + `defs_from_types` 适配层，`subvi_gen.py` 零改动）；`count` 与 VCTP 定义数逐例相等（16/16、9/9、6/6、7/7、6/6、8/8） |
| 组件脚手架 | `components\registry.json`（14 = P0 6 + P1 8）、`gen\scripts\components.py` 687 行（`list/get/validate/plan` 离线；`place/emit` rc=6 需 G2）、`tests\L0\test_components.py` 14 例 |
| 知识 v2 | `docs\skills\labview-vi-heap\references\connector-conpane.md` 146 行、`labview-verify\SKILL.md` 98 行 + `references\pipeline.md` 130 行、`docs\COMPONENT_AUTHORING_SOP.md` 177 行；YAML 4/4 可解析、`path:line` 审计 70/70 good |
| 新报告 | `docs\review\R12_CONNECTOR.md`（94）、`IR_TYPES_result.md`（398）、`COMPONENTS_SCAFFOLD_result.md`（183）、`SKILLS_v2_result.md`（116） |
| 决策 | 见 [DECISIONS.md](DECISIONS.md) D-001…D-010（G2 由用户执行、A 轴有真机、B 轴走 System Exec、M3 优先、R12 走骨架、verified=bool、visa.set_timeout 并入 open、place 双门禁） |
| 未验证 | 全部 G2 项（真机 27/27、golden check、M3-a 骨架实验）；`place/emit` 写回；32 位 NI-VISA 是否可用 |

## S0.8｜（2026-10-22 晚）task-14~17：R12 骨架实验 + A/B 轴离线 Kit + G2 Runbook

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（"feat(M3/A/B): 骨架连接器 E1 + A/B 轴离线 Kit + G2 Runbook"） |
| 离线门禁 | pytest **197 passed, 2 skipped**；`ruff check tests tools gen\scripts\components.py` 干净；`COMPILE_CHECK=PASS files=111 fails=0 broken=6`；`VI_IR_SELFTEST 75/75`；`VI_TYPE_REMAP_SELFTEST 24/24`；`REGRESS SELFTEST 8/8`；`PYBRIDGE_SELFTEST 21/21`；`SIM_SERVER_SELFTEST 14/14`；`G2_GATE_SELFTEST 21/21` |
| 门禁执行器 | `tools\g2_gate.py`：一条命令跑完 G2 六步 → 逐步日志 + `summary.json` + `PASSBACK.md`；判定只认契约标记，`BLOCKED_LV`/rc=78 恒记 blocked 不折算 PASS；一步红自动停；离线实测 `--only list,golden` → exit 0，无 LabVIEW 时 `--only setup` → exit 1 且中止后续（31s，含 COM 失败等待） |
| M3-a1 | E1 **离线 PASS**：骨架 + 移植 3 端子 → `conId=4802 pattern=0x10 cons=3 端子=[201,87,60]`，`prim_gen.build()` 组装后连接器保持；E2/E3 `BLOCKED(no_labview)`、`--strict` rc=78（不假绿） |
| A 轴 | `tools\instr\`（SCPI 白名单 + TCP 假仪器 + visa 探测）；**本机只有 64 位 VISA**（`System32\visa32.dll` x64），`SysWOW64\` 缺失、`IVI\VISA\WinNT\Bin` 空 → **LV 2025（32 位）现在跑不了 `visa.*`**；无真机接法两条：TCP-SOCKET（需 32 位 VISA 运行时）/ LabVIEW 原生 TCP 直连假仪器（现在可用） |
| B 轴 | `tools\pybridge\`（契约 v1 + cmdline CRT 引号 + runner 超时/UTF-8）+ `tools\pybridge_cli.py`；`emit-cmd` round-trip OK、`--request-file` USE_STDIN rc=0、超 8191 → rc=8 |
| 文档 | `docs\G2_RUNBOOK_zh.md`（一页版操作单）、`docs\review\{R12_CONNECTOR,IR_TYPES_result,COMPONENTS_SCAFFOLD_result,SKILLS_v2_result,M3A1_SKELETON_result,A_AXIS_result,B_AXIS_result,SKILLS_v3_result}.md`、`docs\skills\labview-vi-heap\references\connector-conpane.md`（R12 定案）、`labview-interop\references\system-exec-and-visa.md` |
| 决策 | D-011（pybridge 错误码留 JSON 层）、D-012（kill 不默认 taskkill /T）、D-013（接受 %TEMP%\devpkgs 偏差，后续统一 venv） |
| 测试加固 | `tests\L0\test_sim_server.py::test_failure_timeout_makes_client_time_out` 在并行负载下曾 1 failed（隔离/重复均过）→ 余量由 0.1/0.5s 放宽为 0.3/1.0s，并加注释说明是时序竞态而非缺陷 |
| 未验证 | G2 全部（真机 27/27、golden check、E2/E3、`place/emit`）；NI-VISA 32 位运行时是否安装；System Exec 8191 上限 / 必开等待完成 / kill-tree 语义 |

## S0.9｜（2026-10-22 夜）wave-5：D-010 门禁进代码 + M3-a2 补丁器 + North Star 离线 Kit + vi.lib 审计

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（"feat(M3/M4): D-010 门禁 + M3-a2 调用点补丁器 + North Star Kit + vi.lib 审计"） |
| 离线门禁 | pytest **251 passed, 2 skipped**；**`ruff check .` 全仓 All checks passed**（新增 `gen/scripts` 存量风格规则 grandfather，见下）；`COMPILE_CHECK=PASS files=124 fails=0 broken=6`；`G2_GATE_SELFTEST 21/21`；`PYBRIDGE_SELFTEST 21/21`；`SIM_SERVER_SELFTEST 14/14`；`VI_IR_SELFTEST 75/75`；`VI_TYPE_REMAP_SELFTEST 24/24`；`REGRESS SELFTEST 8/8`；`NORTHSTAR_SELFTEST 17/17`；`VILIB_AUDIT_SELFTEST 86/86`；`VI_CALL_PATCH SELFTEST 37/37` |
| lint 门禁升级 | 门禁从 `ruff check tests tools` 升级为**`ruff check .`**。做法：`pyproject.toml` 对 `gen/scripts/*.py`（T1~T26 存量 1 万行）逐规则 grandfather（UP031/UP009/E741/I001/F401…共 15 条风格类），**只放风格、不放真错误**（F/E9/B 仍拦）；`setup_check.py` 的 3 处（UP009/B904/UP031）直接修好。存量清理计划：M4-c 分文件收紧 |
| D-010 落地 | `gen\scripts\components.py`：`EXIT_GATE=7`、`GateBlocked`、`gate()`、`require_gate()`、CLI `gate <id>`；`place/emit` 先过门禁（5 条判据）再报"仍需 G2"（rc=6）。实测 14 条组件全部被拦、合成 `verified+golden` 组件放行后才是 NotImplementedError；`tests\L0\test_components.py` 17 passed |
| M3-a2 静态（task-18） | `tools\vi_call_patch.py` 984 行（plan/apply/verify，零 COM，apply 只出新目录，exit 0/2/3/4）；selftest **37/37**、L0 15 passed；`vilib×vilib_callee` 3 ops → verify 7/7，`call3×sub_add_template` 6 ops → 7/7，负向 4 类（MISSING_TYPE/TYPE_MISMATCH/DTHP_INCONSISTENT/MISSING_FILE）；二进制往返（纯 Python create → readRSRC → 回提取）调用点 flats/pattern/Flags 保持 |
| North Star 离线（task-19） | `tools\northstar\`：CSV 契约 `reading,value`（UTF-8 可 BOM、≥9 位有效数字）、std 用样本标准差 ddof=1、缺 CSV → **rc=78 blocked**；`ref --n 10 --seed 42` → mean=2.602675；报告列 9 条与 LabVIEW 侧对齐风险（默认制表符、精度、ANSI、终止符） |
| vi.lib 审计（task-20） | `tools\vilib_audit.py` 893 行（bitness/connector/depends_on/types + verdict + `--scan`）；13 例 → 9 `CALLABLE_FILE_LEVEL`、1 `BLOCKED_CONNECTOR`（mergeVISAPropNode 0/1）、1 `BLOCKED_CONNECTOR_UNRESOLVED`（复杂 CONP）、1 `UNSUPPORTED`（`.llb` 是目录）；**13/13 `call_gen_direct=False`**（瓶颈是 `gen\scripts\call_gen.py:142-144` 只支持 3 端子全数值） |
| 新机制结论（D-014） | **`Pattern/conId` 不是端子数的函数**：3 端子 `(0x10,4802)` vs `(0x19,4803)`、1 槽 `(0x0,4800)`、12 槽 `(0x78,4815)`、4 端子 `(0x28,4805)` → 只能从"同类型组合"的 GUI 模板成对复制；`tools\probe_conp_write.py` 的 `PATTERN_TABLE` 已降级为 spike 样例并输出 `pattern_source=count-lookup-spike` + 反例清单，禁止下游当事实 |
| 未验证 | G2 全部（真机 27/27、golden check、E2/E3、`place/emit`、M3-a2 的 LabVIEW 可加载性——须先跑 `save_vi.vbs`，`0x2` 即败）；NI-VISA 32 位运行时；`vilib_audit` 的 `BLOCKED_MISSING_DEP`/`NEEDS_HEURISTIC`/`BLOCKED_BITNESS` 三个分支无真实样例；真机读数无独立真值 |

## S0.10｜（2026-10-22 深夜）wave-6：call_gen 变 plan 驱动 + 组件工单生成 + S1 回填工具

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M3/M4): call_gen 变 plan 驱动 + 组件工单 + S1 回填 + 一次开机清单`） |
| 离线门禁 | pytest **379 passed, 2 skipped**（68s）；**`ruff check .` 全仓 All checks passed**；`COMPILE_CHECK=PASS files=130 fails=0 broken=6`；selftest 全绿：`G2_GATE 21/21`、`PYBRIDGE 21/21`、`SIM_SERVER 14/14`、`VI_IR 75/75`、`VI_TYPE_REMAP 24/24`、`REGRESS 8/8`、`NORTHSTAR 17/17`、`VILIB_AUDIT 86/86`、`VI_CALL_PATCH 37/37` |
| M3-a3（task-21） | `gen\scripts\call_plan.py` 新 496 行（`PLAN_SCHEMA=call_plan/v1`，纯离线：读 callee → `vi_ir --types` → `term_map/donor/blockers`）；`gen\scripts\call_gen.py` 163→234 行，`build` 改 plan 驱动（旧签名/旧行为保持）、新增 `plan` 子命令、build 前置 `guard_labview` → `BLOCKED_LV` rc=78。实测：`sub_add_template.vi` 3 端子 `pattern=0x10 conId=4802` `MODE=param` `TERM_MAP={"in_a":2,"in_b":1,"out":0}` READY=yes；`High Resolution Relative Seconds.vi`（vi.lib）1 端子 `pattern=0x0 conId=4800` READY=yes；`Open Venv Python Session.vi` 5 端子 → `NEEDS_DONOR` + 5×`UNSUPPORTED_TERMINAL_TYPE`、READY=**no**（`--strict` rc=3，不假绿）。16 个模板普查仅 1 个可当 callee |
| M4-a 工单（task-23） | `tools\workorder.py` 796 行：读 `components\registry.json` → `gen\tmp\workorders\<id>.md`（8 节：控件表/连接器要求含 D-014 原文与"禁按端子数猜"/4 条验证命令/失败判据/回贴行/DoD）+ `--index`；`--template-candidates` 默认开，用 `vi_ir` 扫模板按"类型家族+方向"多重集比对，三档判定，`VERIFIED_SAMPLES` 白名单仅 `sub_add_template.vi`。实测 `--p0 --index` → wrote 6，全量 14；两次生成逐字节一致。候选池 15 模板仅 3 个带端子，**P0 全部无"完全同签名"** → 工单要求 GUI 新建临时采样 |
| S1 回填（task-22） | `tools\s1_record.py` 566 行：严格校验 `gen\verify\g2_<ts>\summary.json` 六步全 PASS 才写 S1（blocked/fail → rc=3 并列未完成项，字段缺失/不一致 → rc=2），幂等更新本文件 `## S1` 段，算 batch sha256 与 total/pass，打印 6 行回贴摘要；`--check` 离线校验、`--dry-run`。当前仓库无 `g2_*` → `S1_RECORD=ERROR rc=2`（正确拒写） |
| 一次开机清单 | 新增 `docs\SESSION_PLAN_zh.md`：阶段 0 前置 60 秒 → 1 `g2.bat` → 2 `s1_record.py` → 3 M4-a 六个 P0 组件 → 4 M3-a2 可加载性（`0x2` 判据）→ 5 A 轴 TCP 假仪器 → 6 回贴；含"Lead 离线能做的"命令表 |
| 未验证 | 与 S0.9 相同，另加：`call_gen.py build` 的 **run 期**（真机调用点写入 + 加载）未验证；`call_plan` 对 ≥4 端子/2 端子 callee 缺 donor（需人工采集样本）；工单未在真机按 §3.5 建过采样；`s1_record.py` 未跑过真实 `summary.json`（格式按 `g2_gate.py` 契约实现，首次真机后需核对） |

## S0.11｜（2026-10-22 夜 21:10）wave-7：离线门禁一键化 + 计划契约 D-015 闭合 + 采样工单 + BD 缺口审计

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M0-M4): offline_gate 一键门禁 + D-015 计划契约 + G2 采样工单 + 组件 BD 缺口审计`） |
| **一键门禁** | `gen\tmp\.venv\Scripts\python.exe -X utf8 tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，15 步全绿，产物 `gen\verify\offline_20261022_211005\{summary.json,REPORT.md,*.log}` |
| 门禁明细（该文件自动记录） | ruff `All checks passed`；pytest **536 passed, 2 skipped**（163s，2 skip = L2 无 `LV_AVAILABLE`）；`COMPILE_CHECK=PASS files=143 fails=0 broken=6`（6 个既有无害坏 .vbs）；`GOLDEN_RESULT=28/28 PASS`；`G2_GATE_SELFTEST 21/21`；`PYBRIDGE 21/21`；`SIM_SERVER 14/14`；`NORTHSTAR 17/17`；`VI_IR 75/75`；`VI_TYPE_REMAP 24/24`；`REGRESS 8/8`；`VILIB_AUDIT 86/86`；`VI_CALL_PATCH 37/37`；`COMP_FAB 156/156`；`ORCH_SELFTEST 25/25` |
| 新工具（Lead） | `tools\offline_gate.py`（~490 行）：复用 `tools\g2_gate.py` 的 `Step/judge/run_step/overall_status/host_snapshot`，**不复制判定逻辑**；缺 ruff/pytest → 降级 `skip`（不算绿也不算红）；自检用例里把 `BLOCKED_LV` 当数据打印时，仅当"契约标记 + rc 在期望集合"才还原 pass（窄规则，rc=78/无标记仍 blocked）；`--selftest 22/22`；`tests\L0\test_offline_gate.py` 20 例 |
| 计划契约 D-015 | `tools\plan_validate.py` 887→1116 行：`blocked` 计划在 registry 能证明阻塞时**合法**（未连端子降级 warning、exit 0、`blocked_justified=true`）、反滥用 `SELF_CLAIMED_BLOCK`（exit 4）、`--list-codes`/`--catalog` 码表；修兼容 bug（北星 `missing[kind=args]` 曾被误报 `UNKNOWN_COMPONENT`）。`tools\northstar_orchestrate.py` 1008→1295 行改为真跑校验。**实测闭环**：`--req "读 10 次电压求平均并保存成 CSV"` → 编排器 `rc=1/verdict=blocked`，`plan_validate --json` → **`rc=0 ok=true blocked_justified=true`**（warnings 3 条 UNWIRED、blocked_reasons 4×NOT_VERIFIED+3×MISSING_COMPONENT），`--strict` 仍 `rc=4`（合法但不可生成） |
| G2 采样工单（task-30） | `docs\G2_SAMPLING_WORKSHEET_zh.md` 505 行（6 张采样 VI 各一页：控件表/连接器要求/保存路径/3 条验证命令+期望关键字/5 条验收断言/`components\samples.json` 记录片段 + 勾选总表 + 排错表）+ `tools\sampling_worksheet.py`（幂等生成、`--check` → `WORKSHEET_CHECK=OK`）+ 22 例测试；`docs\SESSION_PLAN_zh.md` 阶段 3 加 1 行链接 |
| 组件 BD 缺口（task-29） | `docs\review\COMP_BD_GAP_result.md` 165 行 + `tools\comp_bd_gap.py` 430 行 + 12 例。14 组件：`CAN_GENERATE_OFFLINE` 2（file.write_csv/read_csv）、`CAN_CALL_VILIB` 7（wait_ms、exec_capture、exec_json、visa.open/write/read/query）、`NEEDS_NEW_PRIM` 2（visa.close、net.tcp_send_recv）、`NEEDS_HANDMADE` 3（file.write_text/read_text、util.elapsed_ms） |
| 关键新认识 | ① P0 组件 BD 侧的真瓶颈不是"原语不够"，而是**"任意端子数 vi.lib 调用"尚未泛化**（`gen\scripts\subvi_gen.py:140-143` 只验过 3 端子；`System Exec.vi` 11 端子虽 `CALLABLE`，但无 11 端子调用生成先例）；② `file.write_text` **不能**用 `file_gen` 冒充（其 callee 锁死 `Write Delimited Spreadsheet (DBL).vi`，见 `gen\extract\file_write_template\file_write_template.xml:109`）；③ `python.exec_capture` 排第一的理由是它只需顶层直线，**绕开 String 隧道硬边界**（结构生成器只验过 F64/Bool/I32 隧道） |
| 未验证 | 与 S0.10 相同，另加：northstar→真 VI 的生成（等 G2）、`plan_only`/`needs_human` 端到端、6 张采样 VI 未建、`BLOCKED_MISSING_DEP`/`BLOCKED_BITNESS` 真实样例未触发 |

## S0.12｜（2026-10-22 夜 22:13）wave-8：registry 19 组件 + samples.json 契约 + call_plan v2 + 采集清单 + 文档一致性

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M4): registry 19 + samples.json 契约 + call_plan v2 + 采集清单 + 文档一致性`） |
| **一键门禁** | `gen\tmp\.venv\Scripts\python.exe -X utf8 tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，15 步全绿，产物 `gen\verify\offline_20261022_221007\{summary.json,REPORT.md,*.log}` |
| 门禁明细 | ruff `All checks passed`；pytest **780 passed, 5 skipped**（159.9s）；`COMPILE_CHECK=PASS files=160 fails=0 broken=6`；`GOLDEN_RESULT=28/28`；`G2_GATE_SELFTEST 21/21`；`PYBRIDGE 21/21`；`SIM_SERVER 14/14`；`NORTHSTAR 17/17`；`VI_IR 75/75`；`VI_TYPE_REMAP 24/24`；`REGRESS 8/8`；`VILIB_AUDIT 86/86`；`VI_CALL_PATCH 37/37`；`COMP_FAB_SELFTEST **161/161**`；`ORCH_SELFTEST 25/25` |
| **文档一致性** | `tools\docs_lint.py` → **`DOCS_LINT_RESULT=OK blocking=0（total=323） total=314 rc=0`**（修前 blocking=18）；`docs\INDEX.md` 为文档入口；`docs\review\DOCS_FIX_result.md` 记 18 条逐条修法 |
| registry 14→19（task-38） | 新增 `visa.measure` / `parse.float_list` / `stats.mean` / `assert.compare` / `string.compare`；`bd_path` 判定：`vi_lib_direct` 2（`Mean (DBL).vi` 3 端子 `0x12/4802`；`Easy VISA Write & Read.vi` 9 端子 `0xD0/4826`）、`NEW_PRIM` 2、`HANDMADE` 1。**效果**：`plan_demo.json` 的 `MISSING_COMPONENT` 由 3 → **0**，降级为 7 条 `NOT_VERIFIED`；`plan_validate` 仍 `rc=0 ok=true blocked_justified=true`（warnings 3 条 `UNWIRED_TERMINAL`），`--strict` 仍 `rc=4` |
| samples 契约（task-32） | `components\samples.json` schema `labview-samples/v1`；`tools\samples.py`（add/list/lookup/validate，rc 0/1/2/3）；`signature` 统一为 `kind:dir|kind:dir|…` 单串（`signature_key()`）；`lv_version`=采样 VI 自身版本、`host_lv_version`=宿主（可空）；`TYPE_MAP` 补 `Bool→Boolean`、`DBL→NumFloat64`；canonical kind 只认 vi_ir 名。当前 2 条合成样本（`verified_at=null`）、`validate` rc=3（19 需采、P0 缺 6） |
| samples 接线（task-37） | `tools\workorder.py` §3.5 拆 **3.5.1 samples.json 权威** / 3.5.2 vi_ir 扫描降级为参考；`tools\comp_fab.py` 增 `Evidence(samples_path)` + `build_gate()` ∈ `READY/PROBE_NOT_GREEN/SYNTHETIC_SAMPLE_ONLY/SAMPLE_PARTIAL/MISSING_VERIFIED_SAMPLE/SAMPLES_UNAVAILABLE`（`build` 只放行 verified）；`gen\scripts\components.py` gate 增第 6 项 `SAMPLE_MISSING`；e2e 测试证明"tmp verified 采样 → build 解锁 → gate 放行 → place 仍 NotImplementedError" |
| call_plan v2（task-31） | `gen\scripts\call_plan.py` 509→940 行（`call_plan/v2`，v1 字段不变）、`call_gen.py` 163→277 行改 plan 驱动、`tools\donor_index.py` 403 行 + `gen\scan\refs\donor_index.json`（33 donors/75 extracts/最大 16 端子）；donor 匹配改**类型签名多重集**（D-014）；端子支持矩阵 12 kind×4 能力。实测：`System Exec.vi`（11 端子）→ `NEEDS_DONOR`；`Open Venv Python Session.vi`（5 端子）→ `NEEDS_CONNECTOR_SAMPLE`+`NEEDS_FP_CONTROL_SAMPLE`×4+`UNSUPPORTED_LAYOUT`；4 端子 `Point to Distance.vi` 命中 exact donor（`0x28/4805`） |
| GUI 采集清单（task-35） | `tools\gui_collection_plan.py` 822 行 + `docs\GUI_COLLECTION_ORDER_zh.md` 483 行：16 项/109 分钟，P0 76 分钟；**P0 最小集 Z1→E1→C1→C2→C3 共 42 分钟**；`Z1 fp_control_zoo.vi` 因解锁 13 项排 P0 #1；按"解锁组件数÷(采集+装配分钟)"排序；明确 Z1 不解锁布局（需连接器采样） |
| N 端子骨架（task-36） | 离线可造端子数 = **{2, 3, 4}**（真实骨架 3/3 PASS：`sub_add_template` 3→3 `0x10`、`Point to Distance` 4→4 `0x28`、`Test-SubVI-Add` 2→2 `0x78`）；正确方法=**借形状骨架 + BD 重写为零线**；**空骨架移植连接器不可行**（`fPDCO.conNum` 全 0、VCTP Function `0x78`，D-014 禁推断）；`readRSRC.py` 提多块须 `-m <dir>/skl.xml`；`signalList` 必须单行自闭合 |
| 关键新认识 | ① 6 个 P0 组件今天造不出来**不是 registry 数据问题**，而是"VISA 会话时序 + N 次循环 + 数组累积"这类 BD 组合能力未建（`visa.measure` 5 项签名在 samples 覆盖 0）；② 采样登记必须机器可读（`components\samples.json`），工单 §3.5 只作人读参考；③ 文档数字漂移是常态 → 已建立 `docs_lint` + 事实源表（`docs\INDEX.md` §2） |
| 未验证 | 与 S0.11 相同，另加：19 组件的真实采样（0 条 verified）、`call_plan v2` 生成的调用 VI 未加载、5 端子以上 vi.lib 调用无先例、`components.py` schema v2（D-017 二期）未迁移、`file.write_text`/`string.compare` 的 String 边界采样未做 |

## S0.13｜（2026-10-22 23:00）wave-9：数组端子 kind 统一为 `Array<元素>`（D-017 口径）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`refactor(M3/M4): 端子规范 kind 统一 Array<元素>（D-017）`） |
| **一键门禁** | `gen\tmp\.venv\Scripts\python.exe -X utf8 tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，15 步全绿，产物 `gen\verify\offline_20261022_225637\{summary.json,REPORT.md,*.log}` |
| 门禁明细 | ruff `All checks passed`（0.2s）；pytest **784 passed, 2 skipped**（167s）；`COMPILE_CHECK=PASS files=160 fails=0 broken=6`；`GOLDEN_RESULT=28/28`；`G2_GATE_SELFTEST 21/21`；`PYBRIDGE 21/21`；`SIM_SERVER 14/14`；`NORTHSTAR 17/17`；`VI_IR **80/80**`；`VI_TYPE_REMAP 24/24`；`REGRESS 8/8`；`VILIB_AUDIT 86/86`；`VI_CALL_PATCH 37/37`；`COMP_FAB_SELFTEST 161/161`；`ORCH_SELFTEST 25/25` |
| **内容** | 端子级/控件级数组 kind 由裸 `Array` 改为 **`Array<元素>`**（如 `Array<NumFloat64>`）：`tools\vi_ir.py` 新增 `array_element_ft()` / `kind_name()`；`tools\samples.py`、`tools\comp_fab.py`、`tools\workorder.py`（`_family_base()` 归一化）、`tools\donor_index.py`、`gen\scripts\components.py`、`components\samples.json` 全链路认同一个名字；`gen\scan\refs\donor_index.json` 重生成（**33 donors / 75 extracts / 最大 16 端子不变**，14 处含数组 signature 变化） |
| 收益 | 消掉 `tests\L0\test_registry_northstar.py` 的 **3 条长期 skip**（780/5 → 784/2），`VI_IR_SELFTEST` 75→**80**；数组端子不再有"裸 `Array` / 规范名"两套口径 |
| 文档一致性 | `tools\docs_lint.py` → `DOCS_LINT_RESULT=OK blocking=0 total=314`；D-017 落地段补 wave-9 一行 |
| 口径妥协（有意保留） | ① `types.types[*]["type"]` 仍是结构名 `Array`（类型闭包用，不展开）；② `subvi_refs` 的 Function 类型不动；③ `gen\scripts\call_plan.py` 未改代码——`terminal_kind` 前缀匹配已覆盖 `Array<...>`（已实测），注释即可 |
| 未验证 | 与 S0.12 相同，另加：新签名与**真实采样 VI** 的匹配（等 G2 采样）；真实 VI 上的 `Array<NumInt32>` 仅合成单测覆盖 |

## S0.14｜（2026-10-23 13:15）wave-10：FP 控件采样通道落地（D-018，与连接器采样分表）

> 背景：task-42 的 tooling-scout 在收尾前中断（工具可用、测试/文档/决策未写），Lead 接手修语义并补齐。

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M4): FP 控件采样登记通道（D-018）`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，15 步全绿，产物 `gen\verify\offline_20261023_131208\{summary.json,REPORT.md,*.log}` |
| 门禁明细 | ruff `All checks passed`（0.1s）；pytest **844 passed, 2 skipped**（151.5s）；`COMPILE_CHECK=PASS files=162 fails=0 broken=6`；`GOLDEN_RESULT=28/28`；`G2_GATE_SELFTEST 21/21`；`PYBRIDGE 21/21`；`SIM_SERVER 14/14`；`NORTHSTAR 17/17`；`VI_IR 80/80`；`VI_TYPE_REMAP 24/24`；`REGRESS 8/8`；`VILIB_AUDIT 86/86`；`VI_CALL_PATCH 37/37`；`COMP_FAB_SELFTEST 161/161`；`ORCH_SELFTEST 25/25` |
| **内容** | 新增 `components\fp_samples.json`（schema `labview-fp-samples/v1`，**2 条真实提取样本**、`verified_at:null`）+ `tools\fp_samples.py`（572 行，零 COM：`list/add/lookup/validate`，`add` 先用 `vi_ir` 实校验控件存在与 kind/方向/下标一致，幂等写入）；`tools\comp_fab.py` 接线（`Evidence(fp_samples_path=)`、`fp_registered()`、`fp_for()` 登记优先+提取件兜底、`matrix()` 行内 `registered[]`）；`tests\L0\test_fp_samples.py` **60 例**（含 D-018 红线：FP 登记不放宽 `build_gate()`）；`docs\DECISIONS.md` **D-018**；skill `sample-registration.md` 新增「FP 控件采样登记」节；`docs\GUI_COLLECTION_ORDER_zh.md` 的 Z1 生成器补 `fp_samples.py add/validate` 命令（生成物，改 `tools\gui_collection_plan.py` 重生成） |
| 收益 | P0 组件缺的 `Timestamp`/`ErrorCluster`/`I32`/`String`/`Path` 有了一条**可登记、可复核、可幂等**的通道；`comp_fab.matrix` 的 `fp_sample` 证据从"只看提取件"变成"登记表优先、提取件兜底"；`fp_construct` 仍全 `false`（诚实：没有 fPDCO/ddoList 写入代码） |
| 修正（Lead） | ① 登记条目 `source` 语义改回"仓库内真实路径"（原实现写 `gui/extract` 会让 `comp_fab_selftest` 断言失败），登记来源移到 `origin`/`sample_source`；② `_rel()` 改 `.as_posix()`，与已入库正斜杠一致；③ `.gitignore` 补 `.idea/`、`.vscode/` |
| 未验证 | 真实 Z1 `fp_control_zoo.vi` 采样未建（用户 GUI，10 分钟）；FP 控件**克隆/新建**代码未写（fPDCO/ddoList/conNum）→ `fp_construct` 恒 false；`verified_at` 全为 null；`Cluster`/`Refnum` 无样本 |
| 下一步 | ① 用户开 LabVIEW 跑 `g2.bat` → `s1_record.py`；② 采 Z1/E1/C1/C2/C3（42 分钟）→ `samples.py add` + `fp_samples.py add`；③ 组件 VI 装配；④ M3-a2 真机加载性；⑤ 写 FP 控件克隆（M4-a 的前置） |
## S0.15｜（2026-10-23 20:40）wave-11：GUI 工单接上 FP 采样证据（D-018 → 工单 §1.1）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M4): 工单 §1.1 FP 控件采样证据`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，15 步全绿，产物 `gen\verify\offline_20261023_204736\{summary.json,REPORT.md,*.log}`（**提交后干净树复跑**：`git_dirty=false`、记录 commit `89cbe8c`；此后仅本 S 段做了措辞修订） |
| 门禁明细 | ruff `All checks passed`；pytest **849 passed, 2 skipped**；`COMPILE_CHECK=PASS files=162 fails=0 broken=6`；其余 12 步同 S0.14（golden 28/28、comp_fab 161/161、vilib 86/86、vi_ir 80/80 …） |
| **内容** | `tools\workorder.py`：新增 `DEFAULT_FP_SAMPLES`、`fp_requirement_status()`、`fp_requirement_section()`；每份工单在 §1 后插入 **§1.1 FP 控件采样证据**——每端子一行（规范 kind / 方向 / GUI 控件 / 登记状态「✅ 已验证 / ⚠ 已登记未验证 / **未登记**」），缺表显式告警，并印 D-018 红线「登记 ≠ 可造」。`tests\L0\test_workorder.py` +5 例（123 passed），并修 `data_rows()` 在 `### ` 子标题处分段（否则 §1.1 的表会污染 §1 主表断言）。 |
| 收益 | 用户照工单在 GUI 摆前面板时，能当场看到哪些 FP 对象还缺 Z1 采样（不用摆完才发现没有 `Timestamp`/`ErrorCluster` 参考）；采样登记（`components\fp_samples.json`）与工单**同源**，不会再出现"清单说需采样、工单不知道"的漂移。 |
| 修正 | **恢复被 wave-10 误删的 `
## S0.42｜2026-11-02 wave-39：免 GUI 采样（donor_stage，D-033）

| 项 | 值 |
|---|---|
| 内容 | 新增 `tools/donor_stage.py`（复制现成 vi.lib VI 当采样件，只落 `gen/tmp`）；10 个 donor 可免 GUI；`tests/L0/test_donor_stage.py` 10 例；门禁 26→27 步 |
| 门禁 | `python -X utf8 tools/offline_gate.py` → `OFFLINE_GATE=PASS`（27 步；详见下方"门禁（27 步）"） |
| 实测计划 | `DONOR_STAGE_PLAN=OK stageable=10 already=0 no_donor=9 donor_missing=0` |
| 实测复制 | `--stage --allow-ni-copy --check` → `DONOR_STAGE=APPLIED staged=10 failures=0`、`DONOR_STAGE_CHECK=PASS ok=10 fail=0 missing=0 skip=9` |
| 收益 | 采样日 GUI 时间：10 个组件的采样件由"手画"降到"一条命令复制"；`next_action` 队列首条即该命令 |
| 边界 | NI 内容只落 `gen/tmp`（不入库）；复制≠验证，`verified` 仍只由 G2 后 `component_intake` 翻转 |
| 未验证 | 复制件能否被 `component_intake`/`call_plan` 加载运行（需真机）；`gen/tmp` 副本的分发风险 |

### 门禁（27 步，离线全绿）

**同日补记（登记实测）**：`samples.json` 覆盖 10/19（直接引用 NI 安装目录的 vi.lib VI，未复制入库）、
`fp_samples.json` 6 条（含 Refnum/ErrorCluster 双向）；为登记成功修了
`samples._canon_kind`/`dir_hints` 与 `fp_samples.canon_fp_kind` 两处 kind 口径，以及 `priority` 的硬编码；
装配报告里 visa.* 的 FP 证据 `missing → unverified`（**不是** verified，G2 仍必需）。

**同日补记二（口径收敛后复跑）**：再修两处同源分歧——`tools/vi_ir.py` 用 `fPDCO.objFlags` 兜底判方向
（`VISA refnum`：`None` → `output`，留 `direction_from_objflags` degradation）、`gen/scripts/call_plan.py`
新增 `canonical_kind()` 并在算签名前补 `name`（与 `samples.json` 逐字节同构）；`test_workorder`
的"注册数=0"陈旧断言改数据驱动。复跑 `tools/offline_gate.py --out gen\verify\offline_w39c`
→ **`OFFLINE_GATE=PASS rc=0`**（27 步）：pytest **1146 passed / 2 skipped**、
`COMPILE_CHECK=PASS files=192 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、
`DOCS_LINT_RESULT=OK blocking=0 total=339`、`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`、
`DONOR_STAGE_SELFTEST=PASS 7/7`、`REGISTRY_ALIGN=ALIGNED aligned=10 drift=0 no_donor=9 error=0`。

| 项 | 值 |
|---|---|
| 未验证 | 真实 Z1 采样登记后工单 §1.1 显示「✅ 已验证」尚未出现（需用户 GUI）；`Cluster`/`Refnum` 之外的少数 kind 仍无样本。 |
| 下一步 | ① G2（`g2.bat`）→ `s1_record.py`；② 采 Z1/E1/C1/C2/C3（42 分钟，10 个组件已被 donor_stage 免掉）→ 两张登记表；③ 组件 VI 装配；④ M3-a2 真机；⑤ FP 克隆代码。 |

## S0.16｜（2026-10-23 20:54）wave-12：FP 采样批量登记 `add-all`（GUI 日一次登记一颗 VI）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M4): fp_samples add-all 批量登记`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，15 步全绿，产物 `gen\verify\offline_20261023_205418\{summary.json,REPORT.md,*.log}`；**提交后干净树复跑**（`gen\verify\offline_w12_clean`）：`git_commit=4d8aabc`、`git_dirty=false`、pytest 856 passed / 2 skipped |
| 门禁明细 | ruff `All checks passed`；pytest **856 passed, 2 skipped**（179s；`tests\L0` 单独跑 854 passed）；`COMPILE_CHECK=PASS files=162 fails=0 broken=6`；`DOCS_LINT_RESULT=OK blocking=0 total=321`；其余 12 步同 S0.15 |
| **内容** | `tools\fp_samples.py` 新增 `collect_fp_objects()` / `entry_from_ir()`（复用已打开的 IR，不再每条重开 VI）/ `add-all` 子命令（控件→input、指示器→output，一次登记整颗采样 VI；`--kind`/`--direction` 过滤、`--dry-run`、非规范 kind 打印 `SKIP` 跳过、无对象 rc=1 且不写盘）；`parse` 文档与 `tests\L0\test_fp_samples.py` 同步（60→**67 例**：add-all 形状/幂等/干跑/过滤/跳过/未命中）。 |
| 收益 | Z1 的 16 个对象从"16 条 `add` 命令手抄 kind/direction/control_name"变成 **`fp_samples.py add-all --vi gen\templates\fp_control_zoo.vi --source gui` 一条命令**——kind/方向/`fp_index` 全部由 `vi_ir` 推导，不再有手抄错位风险；`docs\GUI_COLLECTION_ORDER_zh.md` 的 Z1 登记命令与 `docs\skills\labview-template-extract\references\sample-registration.md` 已同步（文档由 `tools\gui_collection_plan.py` 重生成，`GUI_COLLECTION_PLAN=OK`）。 |
| 实测 | `add-all --vi gen\templates\Test-SubVI-Add.vi --dry-run` → `would=2`；真跑 `created=2`，再跑 `created=0 updated=2`（幂等）；`sub_add_template.vi` 干跑 `would=3`。 |
| 未验证 | 真实 Z1 `fp_control_zoo.vi` 尚未创建（只用仓内现成 VI 验证）；`--verified-at` 只在 G2 后填，未在真机样本上走过。 |
| 下一步 | 同 S0.15：① G2（`g2.bat`）→ `s1_record.py`；② 采 Z1/E1/C1/C2/C3 → `samples.py add` + `fp_samples.py add-all`；③ 组件 VI 装配；④ M3-a2 真机；⑤ FP 克隆代码。 |

## S0.17｜（2026-10-23 21:14）wave-13：North Star 验收状态机（判据状态机器生成，不可自证）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(gate): North Star 验收状态机 + docs_lint/acceptance 进一键门禁`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**17 步**全绿，产物 `gen\verify\offline_w14\{summary.json,REPORT.md,*.log}`（提交前跑，`git_dirty=true`）；提交后干净树复跑 `gen\verify\offline_w13_clean`（`git_commit=d7356a3`，pytest 869 passed/2 skipped、150.5s；`git_dirty=true` 仅因门禁内 `acceptance` 步会重写已入库的 `docs\ACCEPTANCE_STATUS_zh.md`，属预期） |
| 门禁明细 | ruff `All checks passed`（0.2s）；pytest **869 passed, 2 skipped**（153.5s）；`COMPILE_CHECK=PASS files=164 fails=0 broken=6`；`GOLDEN_RESULT=28/28`；`DOCS_LINT_RESULT=OK blocking=0 total=320`；**`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`**；其余 12 步同 S0.16（comp_fab 161/161、vilib 86/86、vi_ir 80/80 …） |
| **内容** | 新增 `tools\acceptance.py`（647 行，零 COM）：判据表 A1–A8 + B1–B5（每条 `runner` 或 `blocked`，互斥），四个 runner（A1 需求→plan→`plan_validate` 机器裁决；A6 `preflight --json` 每条 BLOCK 必须有 `advice`；A7 `offline_gate --only ruff,compileall,golden`；A8 `golden.py check`；B1 `call_plan plan --json` 规划侧）+ `_blocked_evidence()` 静态事实（registry/采样 verified 计数、Milestone 未开始）；状态机 `PASS/FAIL/BLOCKED/SKIP`，**BLOCKED 绝不折算 PASS**；输出 `docs\ACCEPTANCE_STATUS_zh.md`（判据表+证据列写"命令→标记"）与 `summary.json`（`schema=acceptance/1`）；CLI `--doc/--out/--only/--no-run/--json/--check/--quiet`，末行 `ACCEPTANCE=PASS|FAIL`，exit 0/1/2/3。`tests\L0\test_acceptance.py` **13 例**。`tools\offline_gate.py` 15→**17 步**（新增 `docs_lint`、`acceptance`）。`docs\NORTHSTAR_ACCEPTANCE_zh.md` 顶部改为指向生成文档（判据定义留在本文）。 |
| 收益 | "North Star 达成没有"第一次由**机器判定并可复跑**：5 条 PASS 每条都绑定一条命令 + 一个标记（A1 `ok=True verdict=blocked blocked_justified=True blocked_reasons=7`、A6 `advice` 齐备、A7 `OFFLINE_GATE=PASS`、A8 `GOLDEN 28/28`、B1 `schema=call_plan/v2 slots=3`）；8 条 BLOCKED 每条都给出阻塞类型与下一步；文档漂移由 `--check` 兜住，且 `--check` 进了门禁（防止状态文档过期）。 |
| 修正 | ① A6 最初 FAIL：preflight 用 `advice` 而非 `next/hint/fix`；② B1 同时写了 `blocked` 与 `runner` → 被 blocked 分支抢先、永远不跑，改 `blocked=None`；③ B1 callee 路径 `gen\extract\…\.vi` 不存在 → 改 `gen\templates\sub_add_template.vi`；④ `--check` 因时间戳恒 DRIFT → `normalize_doc()` + `_TIME_LINE`；⑤ `--json` 时汇总行改走 stderr（stdout 保持纯 JSON）。 |
| 未验证 | A2–A5、B2–B5 的 BLOCKED 原因仍全部等用户侧（G2 真机 / 32 位 NI-VISA / GUI 采样与组件 VI）；B1 只证**规划侧**（装配侧需 G2）；`acceptance.py` 全量跑依赖 4 个子进程，机器负载高时耗时约 5s（超时 900s，实测 4.7s）。 |
| 下一步 | ① 用户开 LabVIEW 跑 `g2.bat` → `tools\s1_record.py`；② 采 Z1/E1/C1/C2/C3（42 分钟）→ `samples.py add` + `fp_samples.py add-all`；③ 组件 VI 装配（`workorder.py --p0` 工单）；④ M3-a2 真机加载性；⑤ FP 控件克隆（M4-a 前置）。 |

## S0.18｜（2026-10-23 21:33）wave-14：A2/A3 读 G2 证据 + `after_g2` 一条命令收尾

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(gate): A2/A3 读 G2 证据 + after_g2 一条命令收尾`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，17 步全绿，产物 `gen\verify\offline_20261023_213347\{summary.json,REPORT.md,*.log}`（提交前跑，`git_dirty=true`） |
| 门禁明细 | ruff `All checks passed`；pytest **890 passed, 2 skipped**（150.2s）；`COMPILE_CHECK=PASS files=166 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0 total=320`；**`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`**；其余 12 步同 S0.17 |
| **内容** | ① `tools\acceptance.py`（647→**763 行**）：A2/A3 从"静态 blocked"改为 **runner 读 G2 证据**——`--g2-dir` 或默认取 `gen\verify\g2_*\summary.json` 中 mtime 最新；**没有证据 = BLOCKED（不是通过也不是失败）**，有证据但红 = FAIL；A2 要求 `setup/batch` 步 `pass` 且 `BATCH_RESULT=n/n` 全绿，A3 在 A2 基础上再要求 `vibe` 步 `pass` 且 `VIBE_VERDICT=PASS`。② 新增 `tools\after_g2.py`（**305 行**，零 COM）：纯函数 `classify()` 判定 `PASS/FAIL/BLOCKED`，PASS 才依次跑 `s1_record.py`（写 S1）→ `acceptance.py`（刷新验收状态）→ `offline_gate.py`（跑门禁），FAIL/BLOCKED 只打印原因**不写任何文件**；`--dry-run` 打印将写入的 S1 段与验收状态；末行 `AFTER_G2=PASS|FAIL|BLOCKED`，exit 0/1/2/3。③ `tests\L0\test_acceptance.py` 13→**20 例**；新增 `tests\L0\test_after_g2.py` **14 例**（167 行）。 |
| 收益 | 用户跑完 `g2.bat` 后收尾从"手工 4 步（看 PASSBACK → s1_record → acceptance → offline_gate → 汇报）"变成 **`python -X utf8 tools\after_g2.py` 一条命令**；A2/A3 不再靠人写 ✅，而是"机器读真机证据、证据缺失就 BLOCKED"。 |
| 修正 | ① `g2_gate` 的步骤状态是**小写** `pass/blocked`（常量 `_G2_PASS/_G2_BLOCKED`），大写判断会静默把 pass 当未知；② `--g2-dir` 指向"存在但无 summary 的目录"曾按用法错误 rc=2 处理 → 改为 BLOCKED rc=3（说明"`--g2-dir` 下没有 `g2_*/summary.json`"）；③ `latest_gate_dir()` 支持传入父目录 / 目录 / `summary.json` 三种形态（父目录时向下找 `g2_*`）；④ `acceptance.py --json` 时汇总行仍走 stderr；⑤ **A6 证据串去掉会波动的 `blocked=N` 计数**——`preflight` 两次跑 blocked 1/2 不同，导致 `--check` 假漂移（`ACCEPTANCE_CHECK=DRIFT`），现改为"每条 BLOCK 均有下一步建议（advice）"。 |
| 未验证 | 仓库里**还没有真实 `gen\verify\g2_*` 证据**（A2/A3 仍 BLOCKED 是正确状态）；`after_g2.py` 的非 dry-run 写路径只用 `gen\tmp\fake_g2`（合成证据）验证过，**未在任何真实 G2 证据上跑过**；`s1_record.py` 在无 g2 证据时仍只会拒写（rc=2）。 |
| **提交后干净树复跑** | `gen\verify\offline_w14_clean`：`OFFLINE_GATE=PASS rc=0`、pytest **890 passed / 2 skipped**、`git_commit=b9fd4ac`；`git_dirty=true` 仅因门禁内 `acceptance` 步会重写已入库的 `docs\ACCEPTANCE_STATUS_zh.md`（属预期） |
| 补记（A6 漂移修复） | `gen\verify\offline_20261023_214232`：`OFFLINE_GATE=PASS rc=0`、pytest **890 passed / 2 skipped**（168.8s）；修 A6 证据串的波动计数后 `ACCEPTANCE_CHECK=OK`（此前两次跑给出 blocked=1/2 → 假 DRIFT） |
| 下一步 | ① 用户开 LabVIEW 跑 `g2.bat`；② `python -X utf8 tools\after_g2.py --dry-run` 看判定 → 真跑 → commit S1；③ 采 Z1/E1/C1/C2/C3（42 分钟）；④ 组件 VI 装配；⑤ M3-a2 真机加载性。 |

## S0.19｜（2026-10-23 22:48）wave-15：装配配方编译器 `plan_assemble`（计划 → 装什么 / 缺什么 / 按什么顺序）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M3): plan_assemble 装配配方编译器 + 门禁接入`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**18 步**全绿，产物 `gen\verify\offline_20261023_224843\{summary.json,REPORT.md,*.log}` |
| 门禁明细 | ruff `All checks passed`（0.2s）；pytest **918 passed, 2 skipped**（154.0s）；`COMPILE_CHECK=PASS files=168 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；其余 12 步同 S0.18；**新增 `assembly` 步**：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 属预期——仓库 19 组件 0 verified、采样 0 verified） |
| **内容** | 新增 `tools\plan_assemble.py`（**609 行**，零 COM）：把 `labview-plan/v1` 编译成**装配配方**——每个实例的组件 VI/连接器签名/门禁结论/FP 采样缺口、每条线接哪两个端子、按数据流的装配顺序、按"解锁实例数"排序的缺口清单；判定只有 `READY`/`BLOCKED`（`ASSEMBLY=…` 末行，rc 0/3；计划不合法 rc=4；用法错误 rc=2）。复用而不复制判定：`gen\scripts\components.py::gate`（D-010）、`samples.py::component_signature/find_exact`（D-016）、`fp_samples.py::lookup`（D-018）、`plan_validate.py::validate_plan`（D-015）；`READY` 需门禁通过 + 连接器采样 verified + 每条连线的端子存在且方向正确。新增 `tests\L0\test_plan_assemble.py`（**496 行 / 28 例**）。`tools\offline_gate.py` 17→**18 步**（`assembly` 步 `expect_rc=(0,3)` + 标记 `ASSEMBLY=(READY|BLOCKED)`，只验"能编译且判定自洽"，组件齐不齐仍由 `acceptance`/G2 判）。 |
| 收益 | "需求→计划"之后第一次有机器可读的**装配契约**：`gen\verify\acceptance_plan.json` 跑出 `n1 visa.open → n2 visa.query → n3 file.write_csv → n4 visa.close`（数据边 2、错误边 3），12 条阻塞逐条指出是"组件未 verified / 无 golden / VI 未入库 / 连接器采样缺 / FP 采样缺"，并给出缺口排序（`Error Cluster` input/output 各解锁 4 个实例、`String` input 解锁 3 个）——即"先采哪两个 FP 样本最省时间"变成机器算的，而不是人猜。 |
| 修正 | ① FP 采样 kind 必须先过 `samples.TYPE_MAP` 归一（registry 写 `I32`/`VISA Refnum`/`Dbl Array`，采样表里是 `NumInt32`/`Refnum`/`Array<NumFloat64>`），否则永远报"缺采样"；② 计划层的环由 `plan_validate` 先拦（`CYCLIC_DEPENDENCY` 是它的错误码），装配层的 `topological_order()` 只做兜底；③ `next_actions` 初版每个实例重复打一遍"组件未 verified / 缺采样"（40+ 行噪音）→ 改为按组件聚合 + 缺口按解锁数排序；④ CLI 测试若用仓库默认 registry 会先撞 `UNKNOWN_COMPONENT`（rc=4），故 CLI 用例改为传合成 registry/samples/fp。 |
| 未验证 | `READY` 分支只用**合成 registry + 合成 gate**覆盖（真实仓库 19 组件 0 verified，不可能 READY）；连接器/FP 采样"verified 后 READY"未在真实 `samples.json` 上跑过；`READY` 只表示**配方齐全**，不等于 VI 能加载/跑通（那是 G2 与 A2/A3 的事）。 |
| 下一步 | ① 用户开 LabVIEW 跑 `g2.bat` → `tools\after_g2.py`；② 采 Z1/E1/C1/C2/C3 → `samples.py add` + `fp_samples.py add-all`（配方里的缺口排序即采集优先级）；③ 组件 VI 装配（`workorder.py --p0`）；④ M3-a2 真机加载性；⑤ FP 控件克隆（M4-a 前置）。 |
| 提交 | `6c8351e feat(M3): plan_assemble 装配配方编译器 + 门禁接入`（7 文件：新增 `tools\plan_assemble.py`、`tests\L0\test_plan_assemble.py`；改 `tools\offline_gate.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新） |
| **提交后干净树复跑** | `gen\verify\offline_w15_clean`：**`OFFLINE_GATE=PASS rc=0`**，18 步全绿（`git_commit=6c8351e`）；pytest **918 passed / 2 skipped**、compile `files=168 fails=0 broken=6`、golden `28/28`、docs_lint `blocking=0 total=321`、acceptance `5/0/8/0`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.20｜（2026-10-23 23:05）wave-16：`plan_assemble` 输出"到 READY 还差几个人工动作" + 门禁与采样表证据对齐

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M3): ready_path 最短动作清单 + gate 采样表对齐`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，18 步全绿，产物 `gen\verify\offline_20261023_2305` |
| 门禁明细 | ruff `All checks passed`；pytest **926 passed, 2 skipped**；`COMPILE_CHECK=PASS files=168 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；`assembly`：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| **内容** | ① `tools\plan_assemble.py` 新增 `ready_path(node_reports, connector_gaps, fp_gaps)` 与报表字段 `ready_path`：把"到 READY 还差什么"从逐行阻塞**聚合成最小人工动作集**（组件 VI / 连接器采样 / FP 采样三类，按解锁实例数降序），并给人读一行：`[assembly] 到 READY 还差 N 个人工动作：组件 VI a / 连接器采样 b / FP 采样 c`；`unknown_components` 单列（registry 里没有的组件要先修计划，不进动作清单）。② 修证据一致性：`default_gate(registry, cid, samples_path=None)` 与 `build(..., samples_path=None)` 打通，CLI 传合成采样表时 D-010 门禁读的也是同一张表（此前门禁永远读仓库默认 `components\samples.json`，会给出与装配层矛盾的 `SAMPLE_MISSING`）。③ 测试 `tests\L0\test_plan_assemble.py` 28→**36 例**（READY 时清单为空、三类动作计数、未 verified 也算动作、跨实例去重、unknown 单列、CLI `--json` 含 `ready_path`、渲染行）。 |
| 真实计划实测 | `gen\verify\acceptance_plan.json` → **17 个人工动作 = 组件 VI 4（visa.open/visa.query/file.write_csv/visa.close，全部 `missing_vi=missing_golden=not_verified=true`）+ 连接器采样 4（每个组件签名各一）+ FP 采样 9**（`ErrorCluster` in/out 各解锁 4 实例、`String` in 解锁 3、`Refnum` in 解锁 2，另 `Array<NumFloat64>` in 为"样本存在但未 verified"）。 |
| 与 `gaps` 的差别 | `counts.gaps`（连接器 4 + FP 8 = 12）只数"完全缺"；`ready_path` 把"存在但未 verified"也算一个动作，所以 FP 是 9 —— 两个口径**不互相替代**：`gaps` 用于看缺什么，`ready_path` 用于估工量。 |
| 未验证 | 动作"完成"后是否真能 READY 仍未在真实 `samples.json` 上跑过（0 verified）；`ready_path` 只数动作条数，不含工量估算（分钟数在 `docs\GUI_COLLECTION_ORDER_zh.md`）。 |
| 下一步 | 不变：① `g2.bat` → `after_g2.py`；② 按 `ready_path` 的排序采 Z1/E1/C1/C2/C3（`ErrorCluster` 两个样本先采，一次解锁 4 实例）；③ 造 4 个组件 VI（`workorder.py --id`）。 |
| 提交 | `5e31fd3 feat(M3): plan_assemble ready_path 最短动作清单 + gate 采样表证据对齐`（6 文件：`tools\plan_assemble.py`、`tests\L0\test_plan_assemble.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新） |
| **提交后干净树复跑** | `gen\verify\offline_w16_clean`：**`OFFLINE_GATE=PASS rc=0`**，18 步全绿；pytest **926 passed / 2 skipped**、`COMPILE_CHECK files=168 fails=0 broken=6`、golden `28/28`、docs_lint `blocking=0 total=321`、acceptance `5/0/8/0`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.21｜（2026-10-24 18:20）wave-17：`tools\g2_triage.py` G2 失败分诊（红步骤 → 诊断 + 下一步命令）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(gate): G2 失败分诊器 g2_triage`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**19 步**全绿，产物 `gen\verify\offline_w17` |
| 门禁明细 | ruff `All checks passed`；pytest **941 passed, 2 skipped**；`COMPILE_CHECK=PASS files=170 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0 total=321`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；`G2_TRIAGE_SELFTEST=PASS 25/25`；`assembly`：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| **内容** | ① 新增 `tools\g2_triage.py`：读 `gen\verify\g2_*\summary.json`（每步 `status/rc/marker/reason/log_path`）与该步日志尾部 400 行，按 11 条规则（`COM_NOT_AVAILABLE`/`COM_HANG`/`LV_6503`/`LV_5574`/`LV_5005`/`GEN_FAILED`/`RUN_FAIL`/`BATCH_PARTIAL`/`VIBE_FAIL`/`GOLDEN_DRIFT`/`GATE_BLOCKED_LV`）产出"诊断 + 下一步命令 + 文档锚点"，写 `TRIAGE.md`；`BATCH_RESULT=n/m` 非全绿时从日志抠失败用例名。② 判定只认证据：全 `pass` → `TRIAGE=PASS`(rc0)；任何 `blocked` → `BLOCKED`(rc3)；任何 `fail/error` → `FAIL`(rc1)；没有证据/不可读 → `ERROR`(rc3)；**`blocked` 绝不折算 `PASS`**。③ CLI：`--dir`（目录 / `summary.json` / 含 `g2_*` 的父目录，默认最近一次）、`--json`（stdout 纯 JSON，标记走 stderr）、`--no-write`、`--out`、`--selftest`（25 项）。④ `tools\after_g2.py` 判红时打印 `python -X utf8 tools\g2_triage.py --dir <g2 目录>`（判 PASS 路径不变）。⑤ 测试 `tests\L0\test_g2_triage.py` 15 例（全绿/COM 红/三个 LV 码/batch 部分红+用例名/blocked 不折算/未知标记/无证据/坏 JSON/`--json` 纯 stdout/`--no-write`/`--out`/最新目录选择）。 |
| 为什么现在做 | 三条硬阻塞全在用户侧，但**真机一天一旦出红，用户目前只能自己翻 4 份文档**找处置；分诊器把"标记 → 诊断 → 下一步命令"变成一条命令的产物，且完全离线可测（合成 `summary.json` + 日志）。 |
| 未验证 | 规则表只在**合成日志**上验过；真实 G2 红步骤的标记形态（尤其 6503/5574 在日志里的实际写法和 `reason` 字段）要在第一次真机红之后校正 —— 届时以 `TRIAGE.md` 的 `rule=UNKNOWN` 为信号补规则。 |
| 下一步 | 不变：① `g2.bat` → `after_g2.py`（判红就 `g2_triage.py`）；② 采 Z1/E1/C1/C2/C3（42 分钟）；③ 造 4 个组件 VI；④ M3-a2 真机加载性。 |
| 提交 | `a9ebec7 feat(gate): G2 失败分诊器 g2_triage + 门禁第 19 步`（新增 `tools\g2_triage.py`、`tests\L0\test_g2_triage.py`；改 `tools\offline_gate.py`、`tools\after_g2.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX,G2_RUNBOOK_zh}.md`）+ `31af33b fix(gate): triage 自检日志不再误触阻塞判定`（自检里去掉 `BLOCKED_LV` 字样，门禁标记回归 `G2_TRIAGE_SELFTEST=PASS`） |
| **提交后干净树复跑** | `gen\verify\offline_w17_clean`：**`OFFLINE_GATE=PASS rc=0`**，19 步全绿（`git_commit=31af33b`）；pytest **941 passed / 2 skipped**、`COMPILE_CHECK files=170 fails=0 broken=6`、golden `28/28`、docs_lint `blocking=0 total=321`、acceptance `5/0/8/0`、triage `G2_TRIAGE_SELFTEST=PASS 25/25`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.22｜（2026-10-24 18:30）wave-18：`tools\component_intake.py` 组件收货检查（GUI 造完 VI 之后的机械核对）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M4): 组件收货检查器 component_intake`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**20 步**全绿，产物 `gen\verify\offline_20261024_182558` |
| 门禁明细 | ruff `All checks passed`；pytest **965 passed, 2 skipped**；`COMPILE_CHECK=PASS files=172 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0 total=321`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；`COMPONENT_INTAKE_SELFTEST=PASS 16/16`；`assembly`：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| **内容** | ① 新增 `tools\component_intake.py`（零 COM，约 640 行）：读 registry 组件条目 + VI（`vi_ir.analyze`）+ `components\samples.json` + golden 目录，产出 L1 收货报告 `INTAKE.md`/`intake.json`/`REGISTRY_PATCH.json`。② **端子按名字对齐**（计划按端子名接线，名字即契约）：`TERMINAL_MISSING`/`TERMINAL_EXTRA`/`DIRECTION_MISMATCH`/`KIND_MISMATCH`/`TERMINAL_NAME_DUPLICATE`/`CONNECTOR_EMPTY`/`UNKNOWN_KIND`(warn)；类型先过 `samples.TYPE_MAP` 归一（`I32`→`NumInt32`、`Error Cluster`→`ErrorCluster`、`Dbl Array`→`Array<NumFloat64>`）。③ 采样判据复用 `samples.lookup()`（D-016：`verified_at` 为空的样本**不算** verified → `SAMPLE_MISSING`）；④ golden 判据复用 D-010 语义（`--apply` 生成 `gen\verify\golden\components\<id>.json` 语义指纹：连接器+端子表+控件名+子VI调用名，**不含 uid**）；⑤ 判定 `READY`/`BLOCKED`/`UNKNOWN_COMPONENT`，退出码 0/3/4/2；**绝不写 registry、绝不置 verified**（`REGISTRY_PATCH.json` 只是登记材料，L2/L3 证据只能真机拿）。⑥ 报错逐条给"下一步命令"（含 `samples.py add`、`fp_samples.py`、`workorder.py` 指引）+ 从 `samples.lookup` 的 `suggested_controls` 渲染**前面板控件对照表**（GUI 该摆什么控件、叫什么名）。⑦ `tools\offline_gate.py` 19→**20 步**（`intake` 步：`--selftest`、`ok_re=COMPONENT_INTAKE_SELFTEST=PASS`）。⑧ 测试 `tests\L0\test_component_intake.py` **24 例**（selftest、TYPE_MAP 归一、方向归一、7 类端子 issue 参数化、指纹稳定、未知组件 rc=4、缺 VI、空连接器、真实 `file.write_csv` 端子对照、READY 需 verified 采样+golden、未 verified 不算、`--apply` 落 golden、产物三件、stdout 纯 JSON 标记走 stderr）。 |
| 真实实测 | ① `file.write_csv`（registry 5 端子）vs `gen\templates\sub_add_template.vi`（3 端子）→ `INTAKE=BLOCKED`：5×`TERMINAL_MISSING` + 3×`TERMINAL_EXTRA` + `SAMPLE_MISSING`（签名 `Array<NumFloat64>:input\|ErrorCluster:input\|ErrorCluster:output\|Path:input\|String:input`）+ `GOLDEN_MISSING`，并给出 5 行控件对照表（路径/数组/字符串/错误簇输入/错误簇输出）。② 合成 registry（端子名与真实模板完全一致）+ 合成 verified 采样 → 仅剩 `GOLDEN_MISSING`；`--apply` 后 **`INTAKE=READY` rc=0**（证明"造完 VI 就能一条命令判定齐不齐"）。③ `--id no.such` → rc=4 `UNKNOWN_COMPONENT`。 |
| 为什么现在做 | 造组件 VI 必须在 GUI 里做（D-014/D-018），但**造完之后的核对是纯机械的**：端子名/方向/类型、采样是否 verified、golden 有没有。没有这一步，真机日用户只能"造完再看能不能进组件库"，返工成本最高；且它与 `workorder.py`（造前工单）、`comp_fab.py`（装配候选）、`components.py::gate`（放行门禁）串成一条闭环。 |
| 未验证 | ① 真实 GUI 造的组件 VI 尚未产出（19 组件 0 verified），`READY` 分支只在合成 registry/采样上验过；② `--apply` 生成的指纹只覆盖"语义结构"，不校验 BD 行为（连线是否真做了事）；③ `INTAKE.md` 的控件对照表来自 registry 类型名到 LabVIEW 控件的映射表，真实 GUI 摆出来的控件类型仍需 G2 目视确认。 |
| 下一步 | 不变：① `g2.bat` → `after_g2.py`（红就 `g2_triage.py`）；② 采 Z1/E1/C1/C2/C3；③ 造 4 个 P0 组件 VI（`workorder.py --id`）→ 造完立刻 `component_intake.py --id` 判齐不齐；④ M3-a2 真机加载性。 |
| 提交 | `8f7ee61 feat(M4): 组件收货检查器 component_intake（D-020）`（新增 `tools\component_intake.py`、`tests\L0\test_component_intake.py`；改 `tools\offline_gate.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX,DECISIONS,COMPONENT_AUTHORING_SOP}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新） |
| **提交后干净树复跑** | `gen\verify\offline_20261024_183421`：**`OFFLINE_GATE=PASS rc=0`**，20 步全绿（`git_commit=8f7ee61`；`git_dirty=true` 因 `acceptance` 步重写生成物，属预期）；pytest **965 passed / 2 skipped**、`COMPILE_CHECK files=172 fails=0 broken=6`、golden `28/28`、docs_lint `blocking=0 total=322`、acceptance `5/0/8/0`、intake `COMPONENT_INTAKE_SELFTEST=PASS 16/16`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.23｜（2026-10-24 18:52）wave-19：`tools\registry_patch.py` registry 写回（只写 golden，绝不写 verified）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(M4): registry_patch 安全写回 golden（D-021）`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**21 步**全绿，产物 `gen\verify\offline_20261024_184602` |
| 门禁明细 | ruff `All checks passed`；pytest **986 passed, 2 skipped**；`COMPILE_CHECK=PASS files=174 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0 total=322`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；`REGISTRY_PATCH_SELFTEST=PASS 20/20`；`COMPONENT_INTAKE_SELFTEST=PASS 16/16`；`assembly`：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| **内容** | ① 新增 `tools\registry_patch.py`（零 COM，约 470 行）：`apply --patch <REGISTRY_PATCH.json>` 把 intake 收货材料里的 `golden_rel` 安全写回 `components\registry.json`；`--dry-run`/`--json`/`selftest`；退出码 0=APPLIED/NOOP、2=用法、3=`REFUSED_*`、4=`INVALID_*`；末行 `REGISTRY_PATCH=<action>`（`--json` 时标记走 stderr）。② **白名单只允许改 `golden`**：`verified`/`terminals`/`vi_path`/`connector` 不许动；patch 带 `verified` 非假 → `REFUSED_VERIFIED_FORBIDDEN`。③ **契约守卫**：`patch.terminal_signature` 必须等于 registry 现算签名（方向/类型过 `samples.TYPE_MAP` 归一、按 (方向,类型) 排序、名字不参与）否则 `REFUSED_TERMINAL_DRIFT`；`vi_path` 漂移 → `REFUSED_VI_PATH_DRIFT`；已 verified 且有 golden → `REFUSED_VERIFIED_GUARD`。④ **文本级单行替换**：只改该组件块内 `"golden":` 行，前后各一次 JSON 校验 + 断言其它组件逐字段不变 + 组件集合不变，保留紧凑端子行格式（diff 一行）；幂等（相等 → NOOP 不写盘）。⑤ `component_intake` 的 `REGISTRY_PATCH` 增补 `terminal_signature`/`golden_rel`/`golden_exists`/`verified:false`/`apply_cmd`，`next_steps` 带写回命令。⑥ `tools\offline_gate.py` 20→**21 步**（`registry_patch` 步）。⑦ 测试 `tests\L0\test_registry_patch.py` **21 例**（selftest、签名与顺序/方向无关、行号、只改一行、幂等、6 类拒绝、非法 patch/registry、dry-run 不写盘、CLI 纯 JSON + stderr 标记、refused rc=3、用法 rc=2、真实 registry 干跑字节不变、反斜杠归一），含端到端 `test_e2e_intake_patch_then_gate_loop`。 |
| 真实实测 | ① `registry_patch.py selftest` → `REGISTRY_PATCH_SELFTEST=PASS 20/20`。② 端到端：真实模板 `gen\templates\sub_add_template.vi` + 合成 registry（端子由 `vi_ir` 实测复制）+ verified 采样 → `component_intake` **READY**；写回后 `components.gate` 只剩 `NOT_VERIFIED`（`NO_GOLDEN`/`GOLDEN_MISSING`/`SAMPLE_MISSING` 全部消失）；把 `verified` 置 true（模拟真机日）→ `gate.ok is True`。③ 对真实 `components\registry.json`（19 组件、0 verified）用 `--dry-run` 应用 `file.write_csv` 的 patch → `OK_UPDATE` 且 registry 文件 sha256 不变。 |
| 为什么现在做 | `components.py::gate` 判的是 **registry.golden 非空 + 文件存在**，而 intake 只写 golden 文件不写字段 → "intake=READY 但 gate 报 NO_GOLDEN"的自相矛盾（wave-18 当天实测）。此前只能人肉抄 JSON，最容易把 `verified` 一起改错；本工具把**可机械的部分**（golden 路径）自动化，把**人的判断**（verified）挡在边界外。 |
| 未验证 | ① 真实 GUI 造的组件 VI 还没有（19 组件 0 verified），端到端用的是真实模板 VI + 合成 registry/采样；② 指纹只覆盖语义结构，不覆盖 BD 行为；③ 真机日置 `verified` 之后本工具会拒绝再改该组件（`REFUSED_VERIFIED_GUARD`），若需变更只能人工 review——这是刻意的，但目前只由测试覆盖。 |
| 下一步 | 不变：① `g2.bat` → `after_g2.py`（红就 `g2_triage.py`）；② 采 Z1/E1/C1/C2/C3；③ 造 4 个 P0 组件 VI（`workorder.py --id`）→ 造完 `component_intake.py --id` 收货 → `registry_patch.py apply` 写回 golden；④ M3-a2 真机加载性。 |
| 提交 | `3024085 feat(M4): registry_patch 安全写回 golden（D-021）`（新增 `tools\registry_patch.py`、`tests\L0\test_registry_patch.py`；改 `tools\offline_gate.py`、`tools\component_intake.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX,DECISIONS,COMPONENT_AUTHORING_SOP}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新） |
| 补丁提交 | `9b3321d fix(M4): intake 的 golden 路径跟随 COMPONENT_INTAKE_GOLDEN_DIR（测试不再往 gen/verify/golden 落 demo 指纹）`——`component_intake.build_patch()` 的 `golden_rel`/`golden_exists` 改由 `golden_root()` 实际目录推导；`test_registry_patch.py` 的 `work` fixture 钉住 `COMPONENT_INTAKE_GOLDEN_DIR`，e2e 在 apply golden 后重新落盘 `REGISTRY_PATCH.json`。 |
| **提交后干净树复跑** | `gen\verify\offline_w19_clean2`：**`OFFLINE_GATE=PASS rc=0`**，21 步全绿；pytest **986 passed**、`COMPILE_CHECK=PASS files=174 fails=0 broken=6`、`GOLDEN_RESULT=28/28`、`DOCS_LINT blocking=0 total=321`、`ACCEPTANCE 5/0/8/0`、`COMPONENT_INTAKE_SELFTEST 16/16`、`REGISTRY_PATCH_SELFTEST 20/20`、`assembly BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.24｜（2026-10-24 19:20）wave-20：离线端到端链路回归 `tests\L0\test_pipeline_chain.py` + 两处真 bug 修复

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`test(chain): 离线端到端链路回归 + 修 after_g2/acceptance 两处 G2 证据判读`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，21 步全绿，产物 `gen\verify\offline_20261024_192010` |
| 门禁明细 | ruff `All checks passed`；pytest **998 passed, 2 skipped**；`COMPILE_CHECK=PASS files=175 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0 total=321`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；intake `16/16`；registry_patch `20/20`；`assembly`：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| **内容** | ① 新增 `tests\L0\test_pipeline_chain.py`（**9 例**）：用**真实模板 VI**（`gen\templates\sub_add_template.vi` 3 端子、`gen\templates\Test-SubVI-Add.vi` 2 端子）+ 合成 registry/采样表，把整条链串起来回归 —— `plan_validate`（含 `SELF_CLAIMED_PASS` 拒绝）→ `plan_assemble`（缺证据 `BLOCKED` + `ready_path` 7 个人工动作 → 补齐证据 `READY` 且顺序 `n2→n1`）→ `component_intake`（无 golden 仅剩 `GOLDEN_MISSING` → `--apply` 后 `READY`）→ `registry_patch`（`OK_UPDATE`，`verified` 仍是 false）→ `components.gate`（只余 `NOT_VERIFIED` → 人手置 verified 后 `gate.ok`）→ G2 证据三态（全绿 PASS / 25-27 FAIL + `g2_triage` 命中 `BATCH_PARTIAL` 并列出失败用例 / blocked 记 BLOCKED 不折算 PASS）。产物全部落 `gen\tmp`（L0 零 COM、不写 `gen/verify`）。② **修复 `tools\after_g2.py` 的退出码判读**：原来"exit_code≠0 一律 FAIL"，会把 `g2_gate` 的 **78（宿主不在场、整场未验证）** 和 **3（部分 blocked、无红）** 误判成失败（真机没开 LabVIEW 时 `g2.bat` 正是 78）；现改为 78/3 → `BLOCKED`，1/4/2 → `FAIL`（`tests\L0\test_after_g2.py` +2 例）。③ **修复 `tools\acceptance.py::latest_g2_summary`**：`--g2-dir` 指向某个 `g2_<ts>` 目录本身时（`after_g2.py` 就是这么传的）原来找不到证据 → A2/A3 恒 BLOCKED；现优先认 `<dir>\summary.json`（`tests\L0\test_acceptance.py` +1 例）。 |
| 为什么现在做 | 各工具单测都绿，但**跨工具契约**（采样表签名 / registry 的 golden 字段 / gate 六判据 / g2 证据 shape 与小写状态）只有在真机日才会同时被触发 —— wave-19 就出现过"单测全绿却往 `gen/verify/golden/` 落脏文件"。这两个 bug 都属于"离线全绿、真机日第一分钟就炸"的类型，必须在用户跑 `g2.bat` 之前修掉。 |
| 未验证 | ① 链路测试用的是**合成**采样/registry（真实采样 0 条 verified），`READY` 分支不代表真实组分能造；② G2 证据三态用合成 summary.json 覆盖，真实 `g2_gate` 的 78/3 组合仍未实测；③ `test_pipeline_chain` 不覆盖 M3-a2 真机加载性。 |
| 下一步 | 不变：① `g2.bat` → `after_g2.py`（红就 `g2_triage.py`）；② 采 Z1/E1/C1/C2/C3；③ 造 4 个 P0 组件 VI（`workorder.py --id`）→ `component_intake.py --id` → `registry_patch.py apply`；④ M3-a2 真机加载性。 |
| 提交 | `0d6b623 test(chain): 离线端到端链路回归 + 修 after_g2/acceptance 两处 G2 证据判读`（新增 `tests\L0\test_pipeline_chain.py`；改 `tools\after_g2.py`、`tools\acceptance.py`、`tests\L0\test_after_g2.py`、`tests\L0\test_acceptance.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新） |
| **提交后干净树复跑** | `gen\verify\offline_w20_clean`：**`OFFLINE_GATE=PASS rc=0`**，21 步全绿（`git_commit=0d6b623`；`git_dirty=true` 因 `acceptance` 步重写生成物，属预期）；pytest **998 passed / 2 skipped**、`COMPILE_CHECK files=175 fails=0 broken=6`、`DOCS_LINT blocking=0 total=322`、`ACCEPTANCE 5/0/8/0`、intake `16/16`、registry_patch `20/20`、`assembly BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.25｜（2026-10-24 21:10）wave-21：North Star 一键演示 `tools\northstar_demo.py`

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(demo): North Star 一键演示 northstar_demo（编排器的编排器）`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**22 步**全绿，产物 `gen\verify\offline_20261024_2110` |
| 门禁明细 | ruff `All checks passed`；pytest **1014 passed, 2 skipped**；`COMPILE_CHECK=PASS files=177 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0 total=322`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；`NORTHSTAR_DEMO_SELFTEST=PASS 18/18`；intake `16/16`；registry_patch `20/20`；`assembly`：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| **内容** | ① 新增 `tools\northstar_demo.py`（零 COM，约 610 行）：一条命令串起 `northstar_orchestrate`（需求→计划）→ `plan_validate`（D-015 契约）→ `plan_assemble`（证据齐不齐 + 最短人工动作）→ `g2_gate`（D-001 真机门禁）→ `after_g2.classify`（证据判读），**只做调用/汇总/转发判据，不复制任何判定逻辑**。② 结论只有 5 种且未验证绝不折算 PASS：`PASS`(0) / `FAIL`(1) / `BLOCKED_EVIDENCE`(3) / `BLOCKED_LV`(78) / `PLAN_INVALID`(4)。③ 证据缺时输出 `ready_path` 的**可粘命令清单**（连接器采样 → `samples.py add` 并注明 D-014 只能抄 Pattern/conId；FP 采样 → `fp_samples.py add-all`；组件 → `workorder.py --id` + `component_intake.py --id` + `registry_patch.py apply`），文件名用 `sample_<slug>_<sha1:8>.vi`（合法字符、同签名同名可复现）。④ 证据齐但没跑门禁/宿主不在场 → `BLOCKED_LV`，绝不报 PASS。⑤ 产物 `<out>\demo.json` + `DEMO.md`，末行 `DEMO=<verdict> rc=N schema=northstar-demo/1`；`--json` 时 stdout 纯 JSON、标记走 stderr。⑥ 测试 `tests\L0\test_northstar_demo.py` **16 例**（结论/退出码映射、真实仓库离线演练必为 BLOCKED、非法计划与自称 PASS、READY 后三条路 PASS/FAIL/BLOCKED 用合成 gate summary、人工动作三类+规则+文件名、渲染、CLI 二选一/纯 JSON/`--no-write` 不落盘）。⑦ `tools\offline_gate.py` 21→**22 步**（`demo` 步）。 |
| 真实实测 | ① `northstar_demo.py --req "读 10 次电压求平均并保存成 CSV"` → `DEMO=BLOCKED_EVIDENCE rc=3`：计划校验 `ok=True / verdict=blocked / blocked_justified=True`，装配 `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`，**到 READY 还差 17 个人工动作**（组件 4 / 连接器采样 4 / FP 采样 9），并渲染 17 条可按顺序粘的命令。② `--plan-in gen\verify\acceptance_plan.json --json --no-write` → rc=3、stdout 纯 JSON。③ `--selftest` → `NORTHSTAR_DEMO_SELFTEST=PASS 18/18`。 |
| 为什么现在做 | 用户/agent 要拿 North Star 演示，原本得自己串五条命令并读懂六种输出格式；更关键的是"计划合法但不 READY"时没人回答"**下一步按什么顺序做什么**"。本工具把这条链路收成一条命令，并把 `ready_path` 翻成可粘命令 —— 演示失败时给出的是下一步，而不是一句红色。 |
| 未验证 | ① `PASS`/`FAIL` 两条分支只用**合成** gate summary 覆盖，真实 `g2_gate` 产出从未一起跑过（真机日首次）；② `READY` 用合成 registry+verified 采样，真实组分仍 0 verified；③ 采样 VI 文件名是工具生成的约定名，真机日按工单造 VI 时需同名（或改注册时的 `--vi` 路径）。 |
| 下一步 | 不变：① `g2.bat` → `after_g2.py`（红就 `g2_triage.py`）；② 采 Z1/E1/C1/C2/C3；③ 造 4 个 P0 组件 VI → `component_intake.py --id` → `registry_patch.py apply`；④ M3-a2 真机加载性。（真机日可直接用 `python -X utf8 tools\northstar_demo.py --req "读 10 次电压求平均并保存成 CSV"` 做端到端验收） |
| 提交 | `81a127f feat(demo): North Star 一键演示 northstar_demo（编排器的编排器）`（新增 `tools\northstar_demo.py`、`tests\L0\test_northstar_demo.py`；改 `tools\offline_gate.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新） |
| **提交后干净树复跑** | `gen\verify\offline_w21_clean`：**`OFFLINE_GATE=PASS rc=0`**，22 步全绿（`git_commit=81a127f`；`git_dirty=true` 因 `acceptance` 步重写生成物，属预期）；pytest **1014 passed / 2 skipped**、`COMPILE_CHECK files=177 fails=0 broken=6`、`GOLDEN 28/28`、`DOCS_LINT blocking=0 total=322`、`ACCEPTANCE 5/0/8/0`、`NORTHSTAR_DEMO_SELFTEST 18/18`、`assembly BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.26｜（2026-10-24 19:57）wave-22：North Star 的 PASS 收紧为「A2/A3/A4 全 PASS」（D-022）

| 项 | 值 |
|---|---|
| git commit | 本文件所在提交（`feat(demo): North Star PASS 收紧为 A2/A3/A4 全 PASS（D-022）`） |
| **一键门禁** | `tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**22 步**全绿，产物 `gen\verify\offline_20261024_w22` |
| 门禁明细 | ruff `All checks passed`；pytest **1016 passed, 2 skipped**；`COMPILE_CHECK=PASS files=177 fails=0 broken=6`；`GOLDEN_RESULT=28/28 PASS`；`DOCS_LINT_RESULT=OK blocking=0 total=323`；`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0`；`NORTHSTAR_DEMO_SELFTEST=PASS 24/24`；`G2_TRIAGE_SELFTEST 25/25`；intake `16/16`；registry_patch `20/20`；`assembly`：`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| **内容** | ① `tools\northstar_demo.py` 结论由 5 值扩到 **6 值**：`PASS`(0) 仅当门禁绿 **且** `NORTHSTAR_CRITERIA=("A2","A3","A4")` 全 PASS；新增 `PASS_REGRESSION`(**rc=5**) = 回归绿但 A4（硬件轴：读 10 次 → 均值/标准差 → CSV）未证。② 新增 `crosscheck_acceptance(gate_dir)`：`importlib` 加载 `tools\acceptance.py`，复用其 `_criteria()/_select()/evaluate()/collect_metrics()`（判定规则只有一份），`ctx.g2_dir` 指向本次门禁目录；异常降级为 `{"checked": false, "error": ...}` → 上层转 `PASS_REGRESSION`，**绝不许因此报 PASS**。③ `render()` 新增「验收判据（A2/A3/A4）」段（✅/❌/⛔/⏭ + evidence + 未 PASS 的下一步）。④ selftest 18→**24** 项（新增 6 值闭集、`PASS_REGRESSION→5`、判据冻结、合成绿证据下 A2/A3 PASS 且 A4 非 PASS、交叉核对无异常）。⑤ `tests\L0\test_northstar_demo.py` 16→**20 例**（`test_ready_with_green_gate_is_pass_regression`、坏证据/缺目录两例降级）。 |
| 真实实测 | ① 合成绿 gate summary（`setup/list/batch 27/27/golden/vibe` 全 pass、exit 0）→ `classify=PASS`，但 `crosscheck` 得 `A2 PASS / A3 PASS / A4 BLOCKED（连接器采样 verified=0/2；visa.* 需 32 位 NI-VISA）` → `DEMO=PASS_REGRESSION rc=5`，报告含判据段。② 真实仓库 `--req "读 10 次电压求平均并保存成 CSV"` → 仍 `DEMO=BLOCKED_EVIDENCE rc=3`。③ `--selftest` → `NORTHSTAR_DEMO_SELFTEST=PASS 24/24`。 |
| 为什么现在做 | wave-21 的 `DEMO=PASS` 只要门禁绿就成立，而门禁绿只覆盖 A2/A3 —— "回归绿"被当成了 "North Star 达成"，属自证式通过（违反 D-010/D-015）。收紧后，用户拿到 `PASS` 就意味着硬件轴也已端到端闭合；否则拿到的是 `PASS_REGRESSION`，并被告知差哪一条、怎么补。 |
| 未验证 | ① `PASS` 分支需要 A4 真 PASS，**当前离线无法构造**（A4 依赖连接器采样 verified + TCP 假仪器端到端），只有代码路径与合成证据覆盖；② A2/A3/A4 的判定仍来自 `acceptance.py` 的 runner，其 G2 证据解析在真机日首次实战。 |
| 下一步 | 不变：① `g2.bat` → `after_g2.py`（红就 `g2_triage.py`）；② 采 Z1/E1/C1/C2/C3；③ 造 4 个 P0 组件 VI → `component_intake.py --id` → `registry_patch.py apply`；④ M3-a2 真机加载性。（真机日验收：`northstar_demo.py --req "读 10 次电压求平均并保存成 CSV"`；出现 `PASS_REGRESSION` 说明只差 A4，按报告「验收判据」段的下一步补。） |
| 提交 | `fac0ae2 feat(demo): North Star PASS 收紧为 A2/A3/A4 全 PASS（D-022）`（改 `tools\northstar_demo.py`、`tests\L0\test_northstar_demo.py`、`docs\{DECISIONS,BASELINES,MASTER_PLAN_v2_zh,INDEX}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新；7 文件 +186/−23） |
| **提交后干净树复跑** | `gen\verify\offline_w22_clean`：**`OFFLINE_GATE=PASS rc=0`**，22 步全绿（`git_commit=fac0ae2`；`git_dirty=true` 因 `acceptance` 步重写生成物，属预期）；pytest **1016 passed / 2 skipped**、`COMPILE_CHECK files=177 fails=0 broken=6`、`GOLDEN 28/28`、`DOCS_LINT blocking=0 total=323`、`ACCEPTANCE 5/0/8/0`、intake `16/16`、registry_patch `20/20`、`assembly BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.27｜A4 判据接线：硬件轴证据从"手工勾"变"读证据"（D-023）

- 日期：2026-10-25（wave-23）
- 门禁：`python -X utf8 tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，22 步；日志 `gen\verify\offline_20261024_200943`
- 门禁明细：pytest **1031 passed / 2 skipped**；`COMPILE_CHECK=PASS files=179 fails=0 broken=6`；`GOLDEN 28/28`；`DOCS_LINT blocking=0 total=324`；`ACCEPTANCE 5/0/8/0`；`assembly BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3，预期）

| 项 | 内容 |
|---|---|
| 内容 | ① `tools\acceptance.py`：新增 `A4_SCHEMA=northstar-a4/1`、`A4_DEFAULT=gen/verify/northstar/a4.json`、`A4_MIN_SAMPLES=2`、`a4_evidence_path(ctx)`（`--a4-path` > `NORTHSTAR_A4_EVIDENCE` > 默认）、`_read_csv_pairs()`（UTF-8/BOM、表头严格 `reading,value`）、`runner_northstar_a4()`；A4 判据从静态 `blocked` 改为 runner，`_blocked_evidence()` 删 A4 分支，CLI 加 `--a4-path`。② 新增 `tools\northstar_a4.py`（约 230 行）：`--record` 写证据（`vi_path`/`csv_path`/`instrument.known_values`/`summary`/`tolerance`），`--check` 直接调 `acceptance.evaluate` 判 A4；缺证据 BLOCKED、契约坏 FAIL、判定不重复。③ 测试：`tests\L0\test_acceptance.py` 21→28 例、新增 `tests\L0\test_northstar_a4.py` 7 例、`tests\L0\test_northstar_demo.py` 新增"绿门禁 + A4 证据 → `PASS` rc=0"。 |
| 真实实测 | ① 干数据 10 点 → 记录 rc=0，`A4 判据：PASS`，证据串 `n=10 mean=3.25 std=1.51383（ddof=1）逐点一致`；② 把第 3 点改 +9 → `A4 判据：FAIL` rc=4；③ 缺证据 → BLOCKED（不折算 PASS）。 |
| 为什么现在做 | D-022 收紧后 A4 仍是 `runner=None` + 静态 blocked，`northstar_demo` 的 `PASS` 永远不可达 —— 结构死点。补上"证据从哪来"才能让 `PASS` 可审计：A4 依赖的两类真值（仪器已知值、生成的 VI 跑出的 CSV）必须互相独立且可复核。 |
| 未验证 | ① 真实硬件轴的 A4 证据从未产生（当前无 g2 证据、无 verified 采样、无组件 VI）——`PASS` 分支只在合成证据下走过；② `--record` 的 `vi_path` 目前只校验存在，未校验"该 VI 确由生成器产出"；③ 容差 1e-6 对 CSV 打印精度（9 位有效数字）的裕度未在真机上实测。 |
| 下一步 | 不变 + 真机日多一步：跑通 TCP 假仪器端到端后，用 `tools\northstar_a4.py --record` 记 A4 证据（仪器已知值 + 生成的 VI 写出的 CSV），再 `--check`，最后 `northstar_demo` 才可能 `PASS`。 |
| 提交 | `556a82f feat(gate): A4 判据读机器可核对证据 + northstar_a4 记录器（D-023）` |
| **提交后干净树复跑** | `gen\verify\offline_w23_clean`：**`OFFLINE_GATE=PASS rc=0`**，22 步全绿；pytest **1031 passed / 2 skipped**、compile `files=179 fails=0 broken=6`、`GOLDEN 28/28`、`DOCS_LINT blocking=0 total=324`、`ACCEPTANCE 5/0/8/0`、`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期）、demo `BLOCKED_LV`（预期） |



## S0.28｜（2026-10-25 20:55）wave-24：新旧入口对齐（QUICKSTART / PACKAGE_MANIFEST 刷新）

- 日期：2026-10-25（wave-24）
- 门禁：`python -X utf8 tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，22 步；日志 `gen\verify\offline_20261024_205322`
- 门禁明细：pytest **1031 passed / 2 skipped**；`COMPILE_CHECK=PASS files=179 fails=0 broken=6`；`GOLDEN 28/28`；`DOCS_LINT blocking=0 total=324`；`ACCEPTANCE 5/0/8/0`；assembly `BLOCKED`（rc=3 预期）

| 项 | 内容 |
|---|---|
| 内容 | ① `docs\QUICKSTART_zh.md` 整体重写（119→176 行）：三条入口命令（门禁 / `northstar_demo` / `g2.bat`+`after_g2.py`）、验证分级 L0–L4 与"离线能证到哪"、G2 真机日流程、M4 采样/组件收货/registry 写回、`vi_edit` 与底层生成器、模板表、环境纪律、排障去哪（表）。② `docs\PACKAGE_MANIFEST.md`（49→66 行）：顶部加"现在的入口（2026-10-25 起，以此为准）"，其余保留 S0 快照；补 `tools/`、`components/` 行，修"未包含"与"已知限制"（D-019：`visa.*` 不可运行、`call_plan/v2`、可造端子 {2,3,4}）。③ `docs\INDEX.md`：两条文档描述改"当前入口/ S0 快照"，§4-5 追加"wave-24 已整体刷新"。 |
| 修掉的历史漂移 | QUICKSTART 原首条命令指向**原项目**路径 `D:\Users\user\Documents\Default Project\labview-vibe\gen\scripts\vibe.py`（便携包内不存在）；`probe_version.vbs` 已不存在（实为 `probe_lv.vbs`）；"只写 `labview-vibe\gen\`"与仓库现状不符；`flatseq_template` 标注仍准确（待建）。 |
| 收益 | 新人（或下一个 agent）只看 `QUICKSTART` 就能拿到**当前**入口，不再跑到原项目路径；"离线能证到哪 / 真机还差什么"一次说清；`INDEX` 两条不再标"S0 时代陈述"。 |
| 未验证 | ① 文档里命令只按仓库现状核对，未逐条实跑（已知可跑的：`offline_gate` / `northstar_demo` / `plan_assemble` / `component_intake` / `docs_lint`）；② `docs_lint` 只查路径/链接/数字漂移，不查命令语义；③ QUICKSTART 的路由表沿用 `vibe.py` 既有行为，未逐路由复跑（需 LabVIEW）。 |
| 下一步 | 真机日顺序不变（G2 → `after_g2.py` → 采样 Z1/E1/C1/C2/C3 → 组件 VI）。 |
| 提交 | dc3cfc6 docs: QUICKSTART/PACKAGE_MANIFEST 对齐当前入口（wave-24） |
| **提交后干净树复跑** | gen\verify\offline_w24_clean：**OFFLINE_GATE=PASS rc=0**，22 步全绿；pytest **1031 passed / 2 skipped**、DOCS_LINT blocking=0 total=324 |

## S0.29｜（2026-10-25 21:15）wave-25：真机日「一条命令到底」（after_g2 自动分诊/自动演示）

- 日期：2026-10-25（wave-25）
- 门禁：`python -X utf8 tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，22 步；日志 `gen\verify\offline_20261024_211546`
- 门禁明细：pytest **1039 passed / 2 skipped**；`COMPILE_CHECK=PASS files=179 fails=0 broken=6`；`GOLDEN 28/28`；`DOCS_LINT blocking=0 total=324`；`ACCEPTANCE 5/0/8/0`；assembly `BLOCKED`（rc=3 预期）

| 项 | 内容 |
|---|---|
| 内容 | ① `tools\after_g2.py`（328→约 420 行）：判定**红**时自动跑 `g2_triage`（`run_triage()`，报告落证据目录 `TRIAGE.md`，末行 `AFTER_G2=FAIL … triage=<路径>`）；判定**绿**时在 s1_record→acceptance→offline_gate 之后自动跑 `northstar_demo`（`run_demo()`，`--g2-dir` 复用本次证据、`--no-write --json`），末行加 `demo=PASS|PASS_REGRESSION`；新增 `--no-triage` / `--no-demo`。② `tools\northstar_demo.py` 新增 **`--g2-dir`**：复用时真机日不重复跑 27 例；`--g2-dir` 与 `--no-gate` 互斥；`--g2-dir` 下无 `summary.json` → `BLOCKED_LV` 并说明。③ 测试：`tests\L0\test_after_g2.py` 14→**19 例**（红证据自动分诊写报告、`--no-triage` 不跑、判绿串完三步后调演示并透出 `demo=`、`--no-demo`、门禁红停在演示之前）；`tests\L0\test_northstar_demo.py` 19→**22 例**（`--g2-dir` 不调 `gate_runner`、缺 summary → BLOCKED_LV、CLI 互斥 rc=2）。④ 文档：`docs\G2_RUNBOOK_zh.md` §0 与头注改为"判绿自动演示 / 判红自动分诊"，并写清 `PASS_REGRESSION` 是正常态。 |
| 设计纪律 | 只做**调度与转发**，不复制任何判定逻辑（`classify` / `g2_triage.diagnose` / `northstar_demo.run_demo` 原样调用）；`blocked` 不折算 PASS；判红路径仍**不写 S1/不改验收/不跑门禁**（唯一写入是证据目录里的 `TRIAGE.md`，属诊断产物）。 |
| 真实实测 | ① 合成红证据（`batch=25/27`）：`AFTER_G2=FAIL … triage=gen/tmp/fake_g2/g2_red/TRIAGE.md`，`TRIAGE.md` 生成；② 合成绿证据 `--dry-run`：打印 `计划：s1_record → acceptance → offline_gate → northstar_demo（判绿）/ g2_triage（判红）`，`AFTER_G2=PASS dry_run=true`，不改 `BASELINES.md` 一个字节；③ 真实仓库 `northstar_demo --plan-in gen\verify\acceptance_plan.json --g2-dir <合成绿>`：证据仍缺 → `DEMO=BLOCKED_EVIDENCE rc=3`（复用不越过证据关）；④ `northstar_demo --selftest` 24/24。 |
| 为什么现在做 | 真机日用户要依次记 `g2.bat` → `after_g2.py` → 出红再查 `g2_triage.py` → 出绿还要单独跑 `northstar_demo`；这四步**全部可由 `after_g2` 判断后自动串**，把它们压成"跑完 g2.bat 只执行一条命令"，并把出红/出绿的下一步动作从"看文档"变成"程序自己执行"。 |
| 未验证 | ① 真实 G2 证据从未产生（`gen\verify\g2_*`=0），自动分诊/自动演示只在**合成证据**上验证过；② `after_g2` 判绿真写路径（s1_record 写 S1、acceptance 刷新文档、门禁重写生成物）只在 `--dry-run` 与单测 monkeypatch 下验证，未在真机证据上跑过一次；③ `northstar_demo` 复用证据时 A2/A3 仍取决于 `acceptance` 读到的门禁目录（真机证据下的交叉核对未跑）。 |
| 下一步 | 真机日：`g2.bat` → `python -X utf8 tools\after_g2.py`（判绿自动演示 / 判红自动分诊）；再按 `docs\GUI_COLLECTION_ORDER_zh.md` 采样 → 组件 VI → `component_intake` → `registry_patch`。 |
| 提交 | 6b6ae2d feat(ops): after_g2 判红自动分诊 / 判绿自动演示 + northstar_demo --g2-dir 复用证据（wave-25） |
| **提交后干净树复跑** | gen\verify\offline_w25_clean：**OFFLINE_GATE=PASS rc=0**，22 步全绿；pytest **1039 passed / 2 skipped**、COMPILE_CHECK files=179 fails=0 broken=6、DOCS_LINT blocking=0 total=324、ACCEPTANCE 5/0/8、assembly BLOCKED（rc=3 预期）、demo PASS |

## S0.30｜（2026-10-24 22:12）wave-26：下一步行动生成器 `next_action`（离线守门 + 人工作业队列）

- 日期：2026-10-24（wave-26）
- 门禁：`python -X utf8 tools\offline_gate.py` → **`OFFLINE_GATE=PASS rc=0`**，**23 步**；日志 `gen\verify\offline_20261024_221221`
- 门禁明细：pytest **1052 passed / 2 skipped**；`COMPILE_CHECK=PASS files=181 fails=0 broken=6`；`GOLDEN 28/28`；`DOCS_LINT blocking=0 total=324`；`ACCEPTANCE 5/0/8/0`；`ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期）；`NEXT_ACTION_SELFTEST 15/15`

| 项 | 内容 |
|---|---|
| 内容 | 新增 `tools\next_action.py`（540 行，零 COM）：把 `g2_gate`/`plan_assemble`/`acceptance`/`northstar_demo.prereq_actions` 串成 **`next-action/1`** 报告——`PHASES=(g2,sampling,components,a4,demo)` 逐阶段给 `done/state/evidence/reasons/actions/minutes`，`current` 指向第一个未完成阶段，`actions` 是该阶段的人工作业队列（可粘命令），`total_minutes` 粗估；`--json/--phase/--max/--selftest`；产物 `gen\verify\next_action\NEXT_ACTION.md`+`next_action.json`；末行 `NEXT_ACTION=<阶段> pending=N rc=0`。新增 `tests\L0\test_next_action.py` **13 例**。 |
| 真实实测 | 真实仓库（`gen\verify\g2_*`=0、samples/fp 各 2 条 0 verified、registry 19 条 0 verified）→ `NEXT_ACTION=g2 pending=3 rc=0`，链路 `g2 ▶ missing / sampling ⏳ pending（连接器缺 4 / FP 缺 9 / 13 个动作 / 42 分钟）/ components ⏳ pending（4 个 / 80 分钟）/ a4 ⏳ BLOCKED（2 个 / 11 分钟）/ demo ⏳ waiting`，合计粗估 **145 分钟**；`--phase sampling --max 2` 给出可粘的 `samples.py add …` 与 `fp_samples.py add-all …`。 |
| 修过的坑 | ① `--plan` 指向不存在文件时被装配快照的 `except` 吞成 `verdict=UNKNOWN`、rc=0 → `report()` 开头对计划/registry 显式 `FileNotFoundError`，`main()` 映射 rc=2；② 合成 FP 采样只给 `input` 时采样阶段永远不完 → 测试夹具补 `output` 方向（组件输出指示器也要 FP 证据）。 |
| 为什么现在做 | 三条硬阻塞都在用户侧，用户真机日最贵的是"不知道现在该开 LabVIEW、还是该摆前面板、还是该造组件"。`northstar_demo` 给的是结论，`plan_assemble` 给的是缺口清单，**没人给"按什么顺序做、每件大概几分钟"**；本工具让下一轮/下一个人不必重新推理。 |
| 未验证 | ① 真实真机日从未走过（G2 证据=0），链路状态只在合成证据上验证；② `total_minutes` 是量级粗估（按动作类型定值：G2 12、连接器采样 6、FP 采样 2、组件 20、A4 11 分钟），未经实测校准；③ `sampling/components` 阶段依赖 `plan_assemble` 的证据口径，若采样表结构再变需同步。 |
| 下一步 | 真机日：`next_action.py` → 按当前阶段动作做 → 重跑 `next_action.py` 看阶段是否前进；与 `g2.bat`/`after_g2.py` 的关系写在输出里（先 G2，后收尾）。 |
| 提交 | `fe641e4 feat(ops): next_action 下一步行动生成器（离线守门 + 人工作业队列）`（9 文件：新增 `tools\next_action.py`、`tests\L0\test_next_action.py`；改 `tools\offline_gate.py`、`docs\{BASELINES,MASTER_PLAN_v2_zh,INDEX}.md`、`docs\ACCEPTANCE_STATUS_zh.md` 生成物刷新） |
| **提交后干净树复跑** | `gen\verify\offline_w26_clean`：**`OFFLINE_GATE=PASS rc=0`**，23 步全绿（`git_commit=fe641e4`）；pytest **1052 passed / 2 skipped**、compile `files=181 fails=0 broken=6`、golden `28/28`、docs_lint `blocking=0 total=325`、acceptance `5/0/8/0`、`NEXT_ACTION_SELFTEST 15/15`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.31｜（2026-10-25 12:55）wave-28：S1 契约与 g2_gate 对齐（skeleton 降为可选步骤，D-024）

| 项 | 值 |
|---|---|
| 触发 | G2 前演练（合成绿证据，`gen\tmp\fake_g2_rehearsal\g2_20261025_130000`）+ `tools\after_g2.py --dry-run`：`AFTER_G2=PASS` 后 `s1_record` 报 `REJECT rc=3 … skeleton: blocked` |
| 根因 | 两个工具对 `skeleton` 的阻塞边界不一致：`g2_gate` 里 `required=False`，`s1_record` 却要求六步全 `pass` |
| 修复 | `tools\s1_record.py`：`REQUIRED_STEPS=("setup","list","batch","golden","vibe")`、`OPTIONAL_STEPS=("skeleton",)`；可选步骤 `blocked/missing` → `[S1][warn]` 不阻写，`fail/error` 仍 rc=3 |
| 测试 | `tests\L0\test_s1_record.py` 20→**25 例**（25 passed，0.30s）：缺 `vibe` 拒写、skeleton blocked 放行、skeleton 缺步放行、skeleton fail 拒写 |
| 演练复核 | `after_g2 --g2-dir <合成证据> --dry-run` → `AFTER_G2=PASS dry_run=true`，S1 四行预览齐全（batch sha256 `34CBE3E7…`、`total=27 pass=27`、skeleton blocked 警告进 stderr） |
| 未验证 | 真实 G2 证据（本机仍无 LabVIEW 进程、`gen\verify\g2_*`=0）；`skeleton` 在真机上转 `pass` 后是否能正常进 S1（理论上走同一路径） |
| 门禁（23 步，离线全绿） | `gen\verify\offline_w28`：**`OFFLINE_GATE=PASS rc=0`**，pytest **1055 passed / 2 skipped**、`COMPILE_CHECK=PASS files=181 fails=0 broken=6`、GOLDEN `28/28`、`DOCS_LINT blocking=0 total=311`、`ACCEPTANCE PASS 5/0/8/0`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| 下一步 | 用户跑 `g2.bat` → 后台看守（`gen\tmp\zz_watch_g2.py`）自动 `after_g2`；或手工 `python -X utf8 tools\after_g2.py` |
| 提交 | `8d13c61 fix(s1): S1 契约与 g2_gate 对齐，skeleton 降为可选步骤（D-024）`（8 文件） |
| **提交后干净树复跑** | `gen\verify\offline_w28_clean`：**`OFFLINE_GATE=PASS rc=0`**（`git_commit=8d13c61`），pytest **1055 passed / 2 skipped**、compile `files=181 fails=0 broken=6`、`DOCS_LINT blocking=0 total=328`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.32｜（2026-10-25 13:05）wave-29：采样日登记器 `sample_register`（按签名自动对组件，登记 ≠ 可造）

> 承接 S0.31：上一条把"真机日一条命令"的 PASS 语义改对（skeleton 不再卡 S1）；本波补
> **真机日之后的第一天**——采样 VI 造完怎么登记。

| 项 | 内容 |
|---|---|
| 门禁（24 步，离线全绿） | `gen\verify\offline_w29`：**`OFFLINE_GATE=PASS rc=0`**，pytest **1068 passed / 2 skipped**、`COMPILE_CHECK=PASS files=183 fails=0 broken=6`、GOLDEN `28/28`、`DOCS_LINT blocking=0 total=328`、`ACCEPTANCE PASS 5/0/8/0`、**`SAMPLE_REGISTER_SELFTEST=PASS 11/11`**、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| 内容 | ① `tools\sample_register.py`（新增，零 COM）：`scan --from gen\templates [--apply] [--map] [--verified-at] [--host-version]`，扫 `sample_*.vi` → `vi_ir` 解析 → 与 registry 组件签名精确比对 → 唯一匹配登记；多匹配 `AMBIGUOUS`（要求 `--map`，不猜）、零匹配 `UNMATCHED`、坏 VI/空连接器单列不中断；产物 `<out>\SAMPLING_SESSION.md` + `plan.json`（schema `sample-register/1`），末行 `SAMPLE_REGISTER=OK\|ISSUES rc=N applied=…`。② `tests\L0\test_sample_register.py` **13 例**（真实 `gen\templates\sub_add_template.vi` 复制成 `sample_add.vi` → 登记出 `pattern=0x10 conId=4802`；dry-run 不写盘、`AMBIGUOUS`/`--map` 消歧/`UNMATCHED`/坏 VI 不中断、幂等字节不变、空目录 rc=3、纯 JSON、用法错 rc=2）。③ `tools\offline_gate.py` 23→**24 步**（新增 `sample_register`）。 |
| 收益 | 采样日从"每个 VI 手抄一条 `samples.py add --id`"变成**一条命令**，且签名不符在登记这一步就拦下（不再等 `components.gate`/装配）。 |
| 为什么现在做 | 采样是三条硬阻塞之一（用户侧 GUI 约 42 分钟）；它一旦完成立刻要用这批采样解锁 M4-a 组件，登记环节出错会连带整条 M4 返工。本波在用户跑 G2 前把这一步备好；**真机证据仍为 0**（`gen\verify\g2_*` = 0）。 |
| 未验证 | ① 真实 GUI 采样 VI 还没造出来（用真实模板 VI 的副本验，签名/Pattern 真实但语义不是采样件）；② `--map` 多匹配在真实候选池未出现（合成用例覆盖）；③ 登记后能否直接过 `components.gate` 仍取决于组件 VI 的 `verified`/`golden`（D-020/D-021）。 |
| 下一步 | 用户跑 `g2.bat` → `tools\after_g2.py`；采样后 `tools\sample_register.py scan --from gen\templates --verified-at <当天 ISO> --host-version 25.1f0 --apply`；再 `samples.py validate` 看缺口 → `workorder.py --id` 造组件 → `component_intake.py` 收货 → `registry_patch.py apply`。 |
| 提交 | `bc3311e feat(M4): 采样日登记器 sample_register（按签名自动对组件，D-025）`（10 文件：新增 `tools\sample_register.py`、`tests\L0\test_sample_register.py`；改 `tools\offline_gate.py`、`docs\{BASELINES,DECISIONS,INDEX,MASTER_PLAN_v2_zh,QUICKSTART_zh}.md`、skill 参考） |
| **提交后干净树复跑** | `gen\verify\offline_w29_clean`：**`OFFLINE_GATE=PASS rc=0`**（`git_commit=bc3311e`），pytest **1068 passed / 2 skipped**、compile `files=183 fails=0 broken=6`、`DOCS_LINT blocking=0 total=326`、`SAMPLE_REGISTER_SELFTEST 11/11`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |

## S0.33｜（2026-10-25 13:35）wave-30：采样日链路端到端回归 + `build()` 采样表绑定修复（D-026）

| 项 | 值 |
|---|---|
| 基线 | 本文件所在提交（见文末「提交」行） |
| 门禁 | 见下「门禁（离线全绿）」行 |
| 内容 | 新增 `tests\L0\test_sampling_chain.py`（5 例）：真实 `gen\templates\sub_add_template.vi` 复制成采样件 → `tools\sample_register.run(...)` 登记 → `tools\plan_assemble.build(...)` 判 **READY**；未 verified → **BLOCKED**；采样表签名与组件签名不一致 → `SAMPLE_MISSING`；修复 `tools\plan_assemble.py::build()` 的采样表绑定（见「修正」） |
| 为什么现在做 | 上一轮刚落地 `sample_register`（D-025），但它与 `plan_assemble`/`components.gate` 之间**没有任何测试串起来**：两边签名口径（`samples.component_signature` vs registry 端子表）只要有偏差，采样日当天才会暴露——而采样日用户只有 42 分钟 GUI 窗口 |
| 修正 | `build()` 过去是 `gate_fn = gate_fn or (lambda ...)`：**显式传 `gate_fn=default_gate` 时 `samples_path` 被静默丢弃**，门禁回落到仓库默认 `components/samples.json` → 采样日"刚登记完却报 SAMPLE_MISSING"。改为 `if gate_fn is None or gate_fn is default_gate:` 都绑定本次 `samples_path`（加注释说明） |
| 实测（修前/修后） | 修前：`test_sample_register_then_assembly_ready` **FAILED**（`SAMPLE_MISSING：同签名采样只有 synthetic`）；修后：`pytest tests\L0\test_plan_assemble.py tests\L0\test_sampling_chain.py` → **41 passed**；`ruff check .` 全绿 |
| 口径提醒 | `plan_validate` 的类型名只认 registry 旧名（`DBL`/`Dbl Array`/`Error Cluster`…），规范 kind（`NumFloat64`/`Array<...>`）只在 `samples.TYPE_MAP` 归一后使用；计划 `verdict` 用 `plan_only`（`blocked` 在组件全 verified 时会触发 `SELF_CLAIMED_BLOCK`） |
| 未验证 | 真实采样 VI（`gen\templates\sample_*.vi`）仍为 0；本测试的采样件是复制 `sub_add_template.vi` 的临时文件，签名与 registry 一致但**未在 G2 里加载过** |
| 下一步 | ① 用户跑 G2（`g2.bat` → `tools\after_g2.py`）② 按 `docs\GUI_COLLECTION_ORDER_zh.md` 采 5 张 VI → `tools\sample_register.py` 一条命令登记 ③ M4-a 造组件 VI |
| 门禁（离线全绿） | `python -X utf8 tools\offline_gate.py` → `OFFLINE_GATE=PASS rc=0`（offline_w30，24 步全绿）：1073 passed；COMPILE_CHECK=PASS files=184 fails=0 broken=6 (0.9s)；GOLDEN 28/28；`DOCS_LINT_RESULT=OK blocking=0 total=317 rc=0`；assembly `ASSEMBLY=BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期） |
| 提交 | ec87c0f test(chain): 采样日链路端到端回归 + build() 采样表绑定修复（D-026）（9 文件：新增 	ests/L0/test_sampling_chain.py；修 	ools/plan_assemble.py；改 docs/{BASELINES,DECISIONS,INDEX,MASTER_PLAN_v2_zh,QUICKSTART_zh}.md、docs/ACCEPTANCE_STATUS_zh.md 生成物） |
| **提交后干净树复跑** | gen/verify/offline_w30_clean：**OFFLINE_GATE=PASS rc=0**，24 步全绿；pytest **1073 passed / 2 skipped**、compile 
iles=184 fails=0 broken=6、golden 28/28、docs_lint locking=0 total=334、assembly BLOCKED nodes=4 edges=5 blockers=12 gaps=12（rc=3 预期） |

## S0.36（2026-10-25）：LabVIEW 在场的“问不出”与沙箱 COM 不可用（D-028/D-029）

| 项 | 内容 |
| --- | --- |
| 目的 | 让 `g2_gate` 在**无法确认** LabVIEW 是否在场时不误判（既不误判红，也不假装验证过）；并把“谁该跑 G2”写死 |
| 改动 | `tools/g2_gate.py`：`host_snapshot()` 增 `labview_probe/labview_probe_detail`（`ok`/`denied`/`unavailable`）、`_classify_labview_probe()`、`_run_capture()`、`blocked_reason()`；`labview_step_blocked()` 在探测不可信时同样闸住；PASSBACK 宿主行显示探测状态；selftest 25→34 |
| 测试 | `tests/L0/test_g2_gate.py` +2 例（探测被拒→blocked 且带 `--force-lv-steps` 建议；三种 tasklist 输出分类） |
| 实测（本机受限令牌） | `g2_gate --only setup` → **0.8s** `rc=78`、标记 `BLOCKED_UNKNOWN=…（进程探测：Access denied）`；`--force-lv-steps` 才真跑（59.6s，`FAIL LabVIEW COM / VI Server`） |
| 实测（COM 注册） | LabVIEW ActiveX 的 CLSID 仅在 `WOW6432Node`（32 位视图）注册；64 位 Python `win32com` 46.8s 超时 `-2146959355`；32 位 cscript 从沙箱内 `GetObject` 仍 429（受限令牌下不可用） |
| 结论 | **G2 必须由用户在普通令牌下跑**；Agent 侧只跑离线门禁与证据判读（D-029） |
| 门禁 | `OFFLINE_GATE=PASS rc=0`（`gen\verify\offline_w33`）：pytest **1077 passed**、`COMPILE_CHECK=PASS files=184 fails=0 broken=6 (0.9s)`、`DOCS_LINT_RESULT=OK blocking=0 total=336 rc=0`、`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0 doc=D:\labviewAI\docs\ACCEPTANCE_STATUS_zh.md` |
| 提交 | `2b51fce fix(g2): 探测不可信时判 blocked 而非猜测 + 记录沙箱 COM 不可用（D-028/D-029）`（8 文件） |
| 提交后干净树复跑 | `gen\verify\offline_w33_clean`：**`OFFLINE_GATE=PASS rc=0`**，24 步全绿（pytest **1077 passed / 2 skipped**、`COMPILE_CHECK files=184 fails=0 broken=6`、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、`G2_GATE_SELFTEST 34/34`、assembly `BLOCKED` rc=3 预期） |

## S0.35（2026-10-25）：`g2_gate` 宿主不在场闸（D-027）

| 项 | 内容 |
| --- | --- |
| 目的 | G2 日忘开 LabVIEW 时，`g2_gate` 不再把 `setup` 判成红 FAIL，而是 blocked（未验证，78） |
| 改动 | `tools/g2_gate.py`：`Step.needs_labview`、`setup` 置真、`labview_step_blocked(step, host, *, force=False)`、主循环闸出 `StepResult(blocked, 78, BLOCKED_LV=…)`、`--force-lv-steps`；selftest 19→25；`tools/after_g2.py::classify` 收 `str` 路径 |
| 测试 | `tests\L0\test_g2_gate.py` 新增 `test_labview_absent_guards_setup_instead_of_failing_it`（gate 生效/离线步骤不受影响/force 覆盖/blocked 汇总语义） |
| 实测（无 LabVIEW） | 全量 `g2_gate`：`setup` blocked 0.0s、`list` pass 0.3s、`batch` blocked 0.7s、`golden` pass 0.3s、`vibe` blocked 0.6s、`skeleton` blocked 0.6s → `exit=3`，**3.3s**（原 setup 会干等 30s 后判红）；`after_g2.classify` → `BLOCKED`（不再是 FAIL） |
| 影响面 | 只在“宿主不在场”分支生效；宿主在场时行为与之前完全一致（`setup` 照跑） |
| 未验证 | 真机日 `setup` PASS 路径未变，但需 G2 实跑确认；`--force-lv-steps` 未在真机验证 |
| 门禁 | `OFFLINE_GATE=PASS rc=0`（`gen\verify\offline_w32`）：pytest **1075 passed**、`COMPILE_CHECK=PASS files=184 fails=0 broken=6 (0.9s)`、`DOCS_LINT_RESULT=OK blocking=0 total=334 rc=0`、`ACCEPTANCE=PASS pass=5 fail=0 blocked=8 skip=0 doc=D:\labviewAI\docs\ACCEPTANCE_STATUS_zh.md` |
| 提交 | `8a1a630 fix(g2): LabVIEW 不在场时 setup 判 blocked 而非 FAIL（D-027）`（8 文件：`tools/g2_gate.py`、`tools/after_g2.py`、`tests/L0/test_g2_gate.py`、`docs/{DECISIONS,BASELINES,INDEX,MASTER_PLAN_v2_zh,ACCEPTANCE_STATUS_zh}.md`） |
| 提交后干净树复跑 | `gen\verify\offline_w32_clean`：**`OFFLINE_GATE=PASS rc=0`**，24 步全绿（pytest **1075 passed / 2 skipped**、`COMPILE_CHECK files=184 fails=0 broken=6`、`GOLDEN_RESULT=28/28`、`DOCS_LINT blocking=0 total=336`、`ACCEPTANCE 5/0/8/0`、`G2_GATE_SELFTEST 25/25`、assembly `BLOCKED nodes=4 edges=5 blockers=12 gaps=12` rc=3 预期） |

## S0.34｜（2026-10-25 13:40）wave-31：把"G2 日口径不一致"钉成离线回归（skeleton blocked）

| 项 | 值 |
|---|---|
| 基线 | 本文件所在提交（见文末「提交」行） |
| 内容 | `tests\L0\test_pipeline_chain.py` 9 → **10 例**：新增 `test_green_gate_with_blocked_skeleton_passes_but_s1_warns`——绿门禁 + `skeleton` blocked 时必须 `after_g2.classify == PASS` 且 `s1_record.gate_problems == []`、`gate_warnings` 里有 skeleton 提示 |
| 为什么现在做 | wave-28 发现的 `s1_record` 契约不一致（要求六步全 PASS）**只在真机演练时才暴露**，当时靠手工造合成证据才抓到；这类"两边对同一条证据给出相反结论"的缺陷，离线回归能永久钉住，成本 3 秒 |
| 口径（D-024） | 必需五步 = `setup/list/batch/golden/vibe`；`skeleton` 是实验步骤（`g2_gate` 里 `required=False`）→ blocked/missing 放行并给警告，fail/error 仍阻写 |
| 实测 | `pytest tests\L0\test_pipeline_chain.py` → **10 passed**（3.10s）；`ruff check` 全绿 |
| 未验证 | 只覆盖"合成证据的形状"；真实 `g2_*` 证据仍未产生（`gen\verify\g2_*` = 0） |
| 下一步 | 同上轮：① 用户跑 G2 ② 采 5 张采样 VI ③ 造 4 个 P0 组件 VI |
| 门禁（离线全绿） | python -X utf8 tools\offline_gate.py → OFFLINE_GATE=PASS rc=0（offline_w31，24 步全绿）：pytest **1074 passed / 2 skipped**；COMPILE_CHECK=PASS files=184 fails=0 broken=6；GOLDEN 28/28；DOCS_LINT_RESULT=OK blocking=0；assembly BLOCKED nodes=4 edges=5 blockers=12 gaps=12（rc=3 预期） |
| 提交 | `0927f93 test(chain): 绿门禁+skeleton blocked 的口径一致性钉成离线回归（D-024）`（5 文件：`tests/L0/test_pipeline_chain.py` + `docs/{BASELINES,INDEX,MASTER_PLAN_v2_zh}.md` + `docs/ACCEPTANCE_STATUS_zh.md` 生成物） |
| **提交后干净树复跑** | `gen/verify/offline_w31_clean`：**`OFFLINE_GATE=PASS rc=0`**，24 步全绿；pytest **1074 passed / 2 skipped**、compile `files=184 fails=0 broken=6`、GOLDEN `28/28`、docs_lint `blocking=0 total=334`、assembly `BLOCKED`（rc=3 预期） |

### S0.37 — 真机日演练 + G2 证据形状契约（2026-10-25，wave-34）

**做了什么**：把"用户跑完 `g2.bat` → agent 自动收尾"的链路在本机演练了一遍（合成绿证据 + 派生红证据，**只写 `gen/tmp`，绝不写 `gen/verify`**），并把"G2 证据 summary 的字段形状"钉成离线测试。

**发现的硬契约（此前没被任何测试保护）**：

| 契约 | 事实 | 违反后果 |
|---|---|---|
| 证据是 `steps` 不是 `results` | `tools/g2_gate.py` 写 `steps`；`tools/offline_gate.py` 写 `results` | `after_g2.classify` 只读 `steps` → 把真证据读成"缺步骤 setup/list/batch/golden/vibe" |
| 顶层必须有 `exit_code` | `s1_record.load_gate()` 强校验 `host`/`steps`/`exit_code` | `S1_RECORD=ERROR rc=2`，S1 写不进去 |
| `skeleton` 是可选步骤 | `g2_gate` 里 `required=False`；D-024 已对齐 | 六步硬校验会误拒（wave-28 已修） |

**实测（演练，非真机）**：

| 场景 | after_g2 输出 | 结果 |
|---|---|---|
| 绿证据（五步 pass + skeleton blocked） | `AFTER_G2=PASS dry_run=true` + `S1_RECORD=DRY-RUN`（含 batch sha256、golden 28/28、S0→HEAD 差异 250 files/66523+） | 收尾链通到 S1 落盘前 |
| 红证据（batch 25/27、exit_code=1） | `AFTER_G2=FAIL`，自动分诊 `TRIAGE=FAIL rc=1`，报告 `TRIAGE.md`（命中 `BATCH_PARTIAL`、`GATE_BLOCKED_LV`） | 判红即停、不写 S1 |

**新增测试**：`tests/L0/test_pipeline_chain.py` 10→**12 例**——`test_real_g2_gate_summary_shape_passes_s1_contract`（按 g2_gate 真实字段造证据，必须同时过 `after_g2` 与 `s1_record`）、`test_offline_gate_summary_shape_is_not_g2_evidence`（错形状必须 BLOCKED，不许冒充 G2 证据）。

**门禁（23 步，离线全绿）**：`OFFLINE_GATE=PASS rc=0`（`gen\verify\offline_w34`）——pytest **1079 passed / 2 skipped**、`COMPILE_CHECK=PASS files=184 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期）、其余 selftest 全绿。

**为什么现在做**：真机 G2 一天只跑一次，收尾链在真机日首次暴露问题等于白跑；这两个契约此前只靠"我读过代码"保证。

**未验证**：真实 G2 证据（本机 LabVIEW 未启动）；`after_g2` 在真机上 s1→acceptance→offline_gate→demo 的完整串联（dry-run 只验到 s1 的计划与文本）。

**下一步**：用户开 LabVIEW 32 位（VI 服务器 ActiveX 已开）→ 双击 `g2.bat` → 把 `PASSBACK.md` 6 行贴回来；或直接让我读 `gen\verify\g2_*/`（after_g2 会自动收尾）。

| 提交 | `b5e797a test(chain): 真机日演练 + G2 证据形状契约（S0.37）`（5 文件：`tests/L0/test_pipeline_chain.py` 10→12 例；`docs/{BASELINES,INDEX,MASTER_PLAN_v2_zh,ACCEPTANCE_STATUS_zh}.md`） |
| **提交后干净树复跑** | `gen\verify\offline_w34_clean`：**`OFFLINE_GATE=PASS rc=0`**，24 步全绿（pytest **1079 passed / 2 skipped**、`COMPILE_CHECK=PASS files=184 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12` 属预期） |


### S0.38 — 真机证据保留策略（D-030）+ 规则测试（2026-10-25，wave-35）

**做了什么**：把"真实 G2 证据必须进 git"从口头约定变成 `.gitignore` 规则 + 测试：
`gen/verify/g2_*/summary.json`、`gen/verify/g2_*/PASSBACK.md` 入库；日志/`TRIAGE.md` 不入库；假证据兜底忽略。

**改了什么**：

| 文件 | 改动 |
|---|---|
| `.gitignore` | `gen/verify/g2_*/` → `gen/verify/g2_*/*` + 两条 `!` 反转 + `gen/verify/g2_*fake*/` |
| `tests/L0/test_gitignore_policy.py` | 新增 6 例（`git check-ignore --no-index`）：summary/PASSBACK/batch json 必须不被忽略；日志/offline 产物/假证据目录必须被忽略 |
| `docs/DECISIONS.md` | 新增 D-030（裁决 + 规则写法坑 + 影响面） |

**为什么现在做**：S1 是"第一次可信 27/27"的基线，也是 North Star 的 A2/A3 证据来源；证据不入库等于基线不可复核。真机日之前把规则钉住，比事后补 commit 成本低得多。

**实测**：造 `gen/verify/g2_20261025_235959/{summary.json,setup.log}` → `git status` 只报 `summary.json`（未跟踪、可提交）；`git check-ignore -v` 显示 `setup.log` 命中 `gen/verify/g2_*/*`、`summary.json` 命中 `!` 反转；另跑 `tests/L0/test_gitignore_policy.py` → **6 passed**。

**门禁（24 步，离线全绿）**：`OFFLINE_GATE=PASS rc=0`（`gen\verify\offline_w35`）——pytest **1085 passed / 2 skipped**、`COMPILE_CHECK=PASS files=185 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期）。

**未验证**：真实 G2 证据（本机 LabVIEW 未启动）；`.gitignore` 反转规则在"目录被整体 ignore 的历史 clone"里的行为（本仓从未提交过 g2 目录，无此历史）。

**下一步**：用户开 LabVIEW 跑 `g2.bat` → 证据落盘后 `git add gen/verify/g2_*/summary.json gen/verify/g2_*/PASSBACK.md` 随 S1 一起提交。

| 提交 | `164ad70 chore(git): 真实 G2 证据判定摘要入库 + 规则测试（D-030，S0.38）`（8 文件：`.gitignore`、`tests/L0/test_gitignore_policy.py`、`docs/{DECISIONS,BASELINES,INDEX,MASTER_PLAN_v2_zh,QUICKSTART_zh,ACCEPTANCE_STATUS_zh}.md`） |
| **提交后干净树复跑** | `gen\verify\offline_w35_clean`：**`OFFLINE_GATE=PASS rc=0`**，24 步全绿（pytest **1085 passed / 2 skipped**、`COMPILE_CHECK=PASS files=185 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12` 属预期） |


### S0.39 — G2 启动器解释器探测 + `.bat` 静态契约（2026-10-25，wave-36）

**做了什么**：把"用户第一次双击 `g2.bat` 就失败"的两个高概率原因提前堵住——
① PATH 上的 `python` 没装 pywin32（照样能启动，但 COM 全红、看起来像环境坏了）；
② `.bat` 被写进非 ASCII 字符或 LF-only（cmd 按 OEM 码页读、`goto` 可能跳错行）。

**改了什么**：

| 文件 | 改动 |
|---|---|
| `g2.bat` | 先 `python -c "import win32com.client"` 探测，失败依次回退 `py -3.12` / `py -3`；全失败进 `:nopywin32` 分支（打印修复命令 + `exit /b 126`，明确区别于 1=回归红、78=全阻塞）；文件统一 CRLF |
| `tests/L0/test_bat_launchers.py` | 新增 13 例：纯 ASCII / 无 BOM / 末行换行 / **含 `goto` 的 .bat 必须 CRLF** / 解释器探测与 `%PYCMD%` 派发 / 126 分支语义 / 退出码说明齐全 / 指向的脚本真实存在 |

**为什么现在做**：真机日只有一次机会（用户在机器前，跑完就要判断红绿）。这两类失败都会伪装成
"LabVIEW 环境问题"，让人去改不该改的地方；而它们其实可以离线验、离线讲清楚。

**实测**：
- `g2.bat --list-steps` → 列出 6 步、rc=0（走的是探测到的 `python`）；`g2.bat --selftest` → rc=0。
- `python -X utf8 tools\g2_gate.py --list-steps` → rc=0（对照，确认不是 bat 造成的假信号）。
- `pytest tests/L0/test_bat_launchers.py tests/L0/test_gitignore_policy.py -q` → **19 passed**。

**未验证**：
- 无 pywin32 分支（`:nopywin32`）在本机触发不了（本机 `python` 有 pywin32）——只靠静态断言钉住，未真跑。
- `run.bat` 仍是 LF-only：它来自最初的便携包，本沙箱**改不动**（文件是 Medium 完整性标签、且当前令牌无删除权，
  `icacls /setintegritylevel L` 与 `os.replace` 都被拒），且它只有 4 行、无 `goto`/label，LF 不影响执行。
  因此 CRLF 规则只对"含 goto/label 的 .bat"强制（`run.bat` 属豁免项，测试里按文件内容动态判定）。

**门禁（24 步，离线全绿）**：`OFFLINE_GATE=PASS rc=0`（`gen\verify\offline_w36`）——pytest **1098 passed / 2 skipped**、
`COMPILE_CHECK=PASS files=186 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、
`ACCEPTANCE 5/0/8/0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期）。

**下一步**：用户双击 `g2.bat`（LabVIEW 已开、ActiveX 已勾）→ `tools\after_g2.py` 收尾。

| 提交 | `79aaea4 feat(g2): g2.bat 探测 pywin32 解释器 + .bat 静态契约测试（S0.39）`（6 文件：`g2.bat`、`tests/L0/test_bat_launchers.py`、`docs/{BASELINES,INDEX,MASTER_PLAN_v2_zh,ACCEPTANCE_STATUS_zh}.md`） |
| **提交后干净树复跑** | `gen\verify\offline_w36_clean`：**`OFFLINE_GATE=PASS rc=0`**，24 步全绿（pytest **1098 passed / 2 skipped**、`COMPILE_CHECK=PASS files=186 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12` 属预期） |


### S0.40 — donor 查找器：把"缺采样"变成可计算问题（2026-10-25，wave-37）

**做了什么**：新增 `tools/donor_finder.py`（零 COM，只读）：扫描目录里的 `.vi`，用 `vi_ir` 读出连接器
（pattern / conId / 端子表），对 registry 每个组件的签名给出**精确命中 / 近似命中 / 无 donor** 三档结论，
并直接输出"复制 donor 当采样件 + 登记"的完整命令。

**改了什么**：

| 文件 | 改动 |
|---|---|
| `tools/donor_finder.py` | 新增（约 600 行）：`signature_from_ir` / `match`（精确优先、近似按类型多重集打分）/ `build` / `render` / `copy_command`；`--only P0/P1/P2`、`--ids`、`--catalog`（可重复）、`--max-files`、mtime+size 缓存、`--selftest`（17 项） |
| `tests/L0/test_donor_finder.py` | 新增 11 例：selftest、kind 归一、签名排序、精确 > 近似、坏记录跳过、三档状态、渲染、复制命令用仓库相对路径、CLI 产物、缺 registry → rc=2、标签文件名安全 |
| `tools/offline_gate.py` | 24→**25 步**（新增 `donor_finder` 自检步） |
| `docs/DECISIONS.md` | 新增 **D-031**（donor-first 原则；组件签名是否对齐现成 VI 属用户可见契约变更，待确认） |

**为什么现在做**：真机日的瓶颈排序是 `sampling`(13 个, 42 分钟) 与 `components`(4 个, 80 分钟)。
这两件事的前提都是"连接器长什么样"。把"哪个现成 VI 的签名正好是我们需要的"变成一次离线扫描，
要么直接省掉画采样 VI，要么至少把"该画成什么样"变成抄写而不是设计。

**实测（`vi.lib\Instr` 33 个可读 VI）**：19 个组件里 **精确命中 0**、近似 16、无 donor 3（`visa.close`/`stats.mean`/`assert.compare`）。
近似 donor 给出了真实图案：`0x10/4802`(3)、`0x28/4805`(4)、`0x42/4808`(5)、`0x78/4815`(5)、`0x108/4833`(14)；
另有 `System Exec.vi`(11 端子, `0x78/4815`)、`Easy VISA Write & Read.vi`(9 端子, `0xD0/4826`)、`Mean (DBL).vi`(3 端子, `0x12/4802`)。
仓库内（`gen/templates`）扫描则确认现有 3 个带端子模板（`sub_add_template` 3 端子 `0x10/4802` 等）。

**未验证**：复制到 `gen/templates` 的 vi.lib VI 能否直接当采样件被 `samples.py add` 接受并让 `gate` 放行；
`components/vi/` 直接放 vi.lib VI 的 `comp_fab` 行为（需真机或至少一次 `component_intake` 实测）。

**门禁（25 步，离线全绿）**：`OFFLINE_GATE=PASS rc=0`（`gen\verify\offline_w37`）——pytest **1109 passed / 2 skipped**、
`COMPILE_CHECK=PASS files=187 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0`、
`ACCEPTANCE 5/0/8/0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12`（rc=3 预期）。

**下一步**：把 D-031 第 2 条（组件签名对齐现成 VI）作为提案交用户确认；确认后一次性重对齐 registry + golden + acceptance A4 + 相关测试。

| 提交 | `3ccb2cc feat(sampling): donor_finder 给缺采样的连接器签名找现成 VI（D-031，S0.40）`（7 文件：新增 `tools/donor_finder.py`、`tests/L0/test_donor_finder.py`；改 `tools/offline_gate.py`、`docs/{DECISIONS,BASELINES,INDEX,MASTER_PLAN_v2_zh}.md`） |
| **提交后干净树复跑** | `gen\verify\offline_w37_clean`：**`OFFLINE_GATE=PASS rc=0`**，25 步全绿（pytest **1109 passed / 2 skipped**、`COMPILE_CHECK=PASS files=188 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、`DONOR_FINDER_SELFTEST 17/17`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=12` 属预期） |


### S0.41 — 组件签名对齐到现成 vi.lib VI（D-032，wave-38，2026-11-02）

**做了什么**：用户批准 D-031 第 2 条后，把 registry 里 19 个组件的端子签名**对齐到真实现成 VI**
（`System Exec.vi`、`Easy VISA *.vi`、`Write/Read Characters To/From File.vi`、
`Write/Read Delimited Spreadsheet (DBL).vi`），并把对应 `implementation` 写进 registry。
效果：原来要在 GUI 里画 5 张采样 VI（约 122 分钟），现在这 10 个组件只需**复制现成 VI 当采样件**，
真机日 GUI 时间预计从约 122 分钟压到约 15 分钟。

**改了什么**：

| 文件 | 改动 |
|---|---|
| `components/donor_map.json` | 新增：19 条组件 → donor VI 的映射（`status=donor|no_donor`、`dir_overrides`、`required_overrides`、`note`） |
| `tools/registry_align.py` | 新增（约 520 行，零 COM）：读 `vi_ir` 拿真实端子（名/方向/类型）→ 与 registry 比对 → `ALIGNED/DRIFT/NO_DONOR/ERROR`；`--apply` 文本级单块替换 `terminals` 并写 `implementation`；写盘前 `json.loads` 自检且断言 `verified`/`golden` 未变；`--selftest` 16 项 |
| `components/registry.json` | 10 个组件 `terminals` 换成真实端子名/类型，新增 `implementation`（指向 donor 路径与端子序号） |
| `tools/workorder.py` / `tools/comp_fab.py` | 补 `U32` 类型（`NumUInt32`/`NumUInt16`）与 `_gui_control_name` 映射 |
| `tools/sampling_worksheet.py` | 错误端子判定改为按名字前缀 `error in`/`error out`（真实名是 `error in (no error)`） |
| `tests/L0/test_registry_align.py` | 新增 8 例：自检、dry-run 不写盘、apply 只动 `terminals`/`implementation`、幂等、no_donor 逐字不变、坏 donor → rc=1 |
| `tools/offline_gate.py` | 23→**26 步**（新增 `align` 步，`REGISTRY_ALIGN=ALIGNED …` 才放行） |
| `tools/northstar_orchestrate.py` / `gen/scripts/components.py` | 端子名语义别名归一（真实名含 `(no error)`、`(dialog if empty)` 等），String→VISA Refnum 类型兼容 |
| `docs/DECISIONS.md` | 新增 **D-032**（对齐口径 16 条 + 10 对齐 / 9 无 donor 清单 + 收益与未验证项） |

**对齐结果（`REGISTRY_ALIGN=ALIGNED aligned=10 drift=0 no_donor=9 error=0`）**：

| 组件 | donor VI | 端子数 | pattern / conId |
|---|---|---|---|
| `python.exec_capture` / `python.exec_json` | `vi.lib\Utility\System Exec.vi` | 11 | `0x78 / 4815` |
| `visa.open` | `Easy VISA Open.vi` | 4 | `0x28 / 4805` |
| `visa.write` | `Easy VISA Write.vi` | 6 | `0x60 / 4812` |
| `visa.read` | `Easy VISA Read.vi` | 7 | `0x60 / 4812` |
| `visa.query` | `Easy VISA Write & Read.vi` | 9 | `0xD0 / 4826` |
| `file.write_text` | `Write Characters To File.vi` | 5 | `0x50 / 4810` |
| `file.read_text` | `Read Characters From File.vi` | 8 | `0xA0 / 4820` |
| `file.write_csv` / `file.read_csv` | `Write/Read Delimited Spreadsheet (DBL).vi` | 10 / 14 | `0x108 / 4833` |

无 donor（保持原签名，仍需 GUI 造 VI 或改用现成子 VI 调用）：`visa.close`、`net.tcp_send_recv`、
`util.wait_ms`、`util.elapsed_ms`、`visa.measure`、`parse.float_list`、`stats.mean`、`assert.compare`、`string.compare`。

**派生修复（本轮发现的真 bug）**：`apply_report()` 第二次 `--apply` 会在 JSON 里**重复插入**
`implementation` 行（文件仍可解析，但是脏的、且 diff 越来越大）→ 改为「已有该行则整行替换」，并补 `import re`；
`_find_block()` 返回的是**下标**不是文本，`re.search` 直接用它曾抛 `TypeError: expected string or bytes-like object, got 'int'`。

**未验证**：① 复制到 `gen\templates\` 的 vi.lib VI 能否被 `samples.py add` 接受并让门禁放行（需一次真机/`component_intake` 实测）；
② `pattern/conId` 仍是 donor 的值，采样登记时以 `samples.json` 实测为准（D-016：registry 的 `connector` 只是容量意图）；
③ 9 个无 donor 组件的 GUI 成本不变。

**门禁（26 步，离线全绿）**：`OFFLINE_GATE=PASS rc=0`（`gen\verify\offline_w38b`）——pytest **1136 passed / 2 skipped**、`COMPILE_CHECK=PASS files=190 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`ACCEPTANCE 5/0/8/0`、`REGISTRY_ALIGN=ALIGNED aligned=10 drift=0 no_donor=9 error=0`、ASSEMBLY `BLOCKED nodes=4 edges=5 blockers=12 gaps=15`（rc=3 预期）。

**下一步**：真机日先跑 `g2.bat`（S1），再按 `docs\GUI_COLLECTION_ORDER_zh.md` 采样；
采样后 `python tools\samples.py add` + `python tools\sample_register.py scan --from gen\templates --apply` 一条命令登记。

| 提交 | `c84ed6b feat(M4): 组件签名对齐现成 vi.lib VI（donor_map + registry_align，D-032/S0.41）`（23 文件：新增 `tools/registry_align.py`、`components/donor_map.json`、`tests/L0/test_registry_align.py`；改 `components/registry.json`、`tools/{offline_gate,comp_fab,comp_fab_selftest,workorder,sampling_worksheet,northstar_orchestrate}.py`、`gen/scripts/components.py`、10 个测试夹具、5 份文档） |
| **提交后干净树复跑** | `gen\verify\offline_w38b_clean`：**`OFFLINE_GATE=PASS rc=0`**，26 步全绿（pytest **1136 passed / 2 skipped**、`COMPILE_CHECK=PASS files=190 fails=0 broken=6`、GOLDEN 28/28、`DOCS_LINT blocking=0 total=338`、`REGISTRY_ALIGN=ALIGNED aligned=10 drift=0 no_donor=9 error=0`、`ACCEPTANCE 5/0/8/0`） |

## S0.43｜2026-11-02 wave-40：采样证据回读（D-035）

| 项 | 值 |
|---|---|
| 动机 | `samples.json` 的 11 条证据里 10 条指向 NI 安装目录绝对路径（D-033 不复制入库）；`validate` 原只看签名不看文件 → 路径失效时报告仍显示"覆盖 10/19"，把"证据已烂"当"证据仍在"。 |
| 内容 | `tools/samples.py` 新增 `verify_entries()` 与 `validate --check-files`（默认开、`--no-check-files` 可关）：逐条回读 → `ok`/`missing_file`/`unreadable`/`signature_mismatch`（含 `conId` 漂移），输出 `证据文件回读：problems=N`，**只诊断不写盘、不动 `verified_at`**。 |
| 退出码口径 | 缺证据＝预期（rc=3）；**证据烂了＝事故（rc=1）** —— 两者分开，不能把"做过的坏了"混进"还没做"。 |
| 测试 | `tests/L0/test_samples.py` 32→**36 例**：仓库 11 条全 ok、`missing_file`、`signature_mismatch`、`validate` rc=1、`--no-check-files` 不打该段、回读不改 `verified_at`。 |
| 门禁 | `tools\offline_gate.py` 27 步：pytest **1152 passed / 2 skipped**、`COMPILE_CHECK=PASS files=192 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0` |
| 实测 | `python -X utf8 tools/samples.py validate` → `证据文件回读：problems=0（ok=11）`，缺采样 9 个（rc=3，离线预期）。 |
| 未验证 | 真换机 / 升级 LabVIEW 后的路径失效场景（测试用人为改路径模拟）；`fp_samples` 侧的 `mismatch` 只比 kind/方向，未比 `fp_index`。 |
| 遗留 | `samples.py add --json` 仍不输出 JSON（`cmd_add` 忽略开关）——已记入 D-035，脚本一律读回写盘文件。 |

## S0.44｜2026-11-02 wave-41：FP 证据也从 donor VI 批量提取（17 组件 → 2）

| 项 | 值 |
|---|---|
| 动机 | 连接器采样已能免 GUI（D-033），但 FP 控件证据仍要求"GUI 造控件"——其实现成 vi.lib VI 的前面板里就有这些控件，形状/命名都可直接读。 |
| 做法 | 对 `components/donor_map.json` 里已登记的 9 个 donor VI（`System Exec.vi`、`Write/Read Characters To/From File.vi`、`Write/Read Delimited Spreadsheet (DBL).vi`、`Easy VISA Write/Read/Write & Read.vi`、`Mean (DBL).vi`）跑 `fp_samples.py add-all --source extract`，共登记 **84 个 FP 对象**（`verified_at` 全 null）。 |
| 效果 | FP 缺项组件 **17 → 2**：只剩 `util.elapsed_ms`（缺 Timestamp 控件）与 `net.tcp_send_recv`（缺 NumUInt16 端口控件）——这两类 vi.lib 里没有可靠 donor，仍需 GUI 造**一个**小 VI。 |
| 口径 | 登记 ≠ 可造（D-018 不放宽）：`comp_fab.matrix` 的 `fp_construct` 仍为 false，`build_gate()` 仍只认连接器采样 verified；证据只是"摆法/命名参考"。 |
| 可移植性 | 84 条里绝大多数 `sample_vi` 指向 NI 安装绝对路径；`fp_samples validate` 每次都查 `missing_file`（现有 `missing_file=0`），D-035 的同类问题在这里已有兜底。 |
| 测试 | `tests/L0/test_workorder.py` 两条"哪些 kind 还没登记"的陈旧断言改数据驱动（按 `fp_requirement_status` 的真实命中逐行比对，并改用 `util.elapsed_ms` 做缺项路径）。 |
| 门禁 | `tools\offline_gate.py` 27 步：pytest **1153 passed / 2 skipped**、`COMPILE_CHECK=PASS files=192 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0` |
| 队列口径修正 | `tools/next_action.py` 原来把 ready_path 的"未验证项"一律写成"缺 N"，于是 84 条已登记证据仍被告知"去 GUI 造控件"。现在区分三种状态并给对应命令：**没登记**（`add`/`add-all`，按分钟计）、**已登记待确认**（`validate`，1 分钟，不再算 GUI 工作量）、**真的缺**；`evidence` 同时给 registry 口径与"本计划待确认"两个数字。sampling 粗估 48 → **21 分钟**，总排队 124 分钟。 |
| 未验证 | 这些 FP 证据能否让 GUI 日"照着摆对控件"（需真机第一次采样后回溯确认）；`Timestamp`/`NumUInt16` 仍无样本。 |

## S0.45｜2026-11-02 wave-42：FP 控件克隆可行性（计划器 16/16，构造仍缺类型导入）

| 项 | 值 |
|---|---|
| 动机 | M4-a 造组件 VI 要靠人开 LabVIEW 摆前面板控件；先弄清"控件到底存在文件哪几处、能不能离线搬"，避免 GUI 日才发现路径不通。 |
| 实测结论 | 一个控件在 `.vi` 里是**三处协同对象**：① 前面板 `<fPDCO>`（`gen/extract/skeleton/skl_FPHb.xml:87`，内含 ddo/partsList/label）；② 框图 `<fPTerm>`（`skl_BDHb.xml:13` 的 termList，靠 `<dco uid=…>` 指回 fPDCO）；③ 连接器 `<ConnectionDCO>`（`skl_FPHb.xml:554` 目前 `elements="12"` 全空）。三者 uid 必须同一张表分配。 |
| 交付 | `tools/fp_clone_probe.py`（只读、零 COM，`SCHEMA="fp-clone-plan/1"`）：读两份 FPHb → 出 uid 重编号计划（按上一块实际占用递推，块内相对间距不变）+ 计数增量 + blockers；`--out` 产 `plan.json`/`PLAN.md`/`insert_*.xml`。`tests/L0/test_fp_clone_probe.py` 15 例。 |
| 关键坑 | `textRec/text` 是 LV 私有编码，不解码则中文控件名永远匹配不上（复用 `gen/scripts/fixtext.py::decode_lv`）；`cons` 里是 `<ConnectionDCO>` 嵌在 `SL__arrayElement` 内，只看直接子元素会读成空；uid 重复会让 LabVIEW **崩溃**而非报错。 |
| 实测 | `FP_CLONE_SELFTEST=PASS 16/16`；对 `sub_add_template → skeleton` 计划出 输入A/输入B/结果 → uid 217/233/249，`zPlaneList`/`ddoList` 3→5，blockers=`[NEEDS_TYPE_IMPORT]`，`ready=false`（**故意**）。 |
| 口径 | 本工具**只出计划不写 .vi**：类型表（VCTP）导入未实现 → `fp_construct` 保持 false（D-018 不放宽，D-036）。 |
| 文档 | `docs/review/FP_CLONE_FEASIBILITY.md`（三处对象表 + 缺什么 + 风险 + 6 步建议顺序）。 |
| 门禁 | `tools\offline_gate.py` 27→**28 步**（新增 `fp_clone` 步）：`OFFLINE_GATE=PASS rc=0`、pytest **1168 passed / 2 skipped**、`COMPILE_CHECK=PASS files=194 fails=0 broken=6`、`GOLDEN 28/28`、`DOCS_LINT blocking=0 total=343`、`ACCEPTANCE PASS 5/0/8/0`。 |
| 未验证 | 生成物能否被 LabVIEW 打开（需先做类型导入）；`partsList` 里的 `ImageResID` 跨 VI 是否通用；控件 `bounds` 直接抄 donor 会重叠。 |

## S0.46｜2026-11-02 wave-43：VCTP 类型导入计划器（D-036 第 1 步）

| 项 | 值 |
|---|---|
| 动机 | D-036 说"控件克隆的第一硬前置是类型导入"：`typeDesc TypeID(k)` 是每个 VI 自己的 VCTP 索引，把 donor 的 `<fPDCO>` 搬过来而不换编号，LabVIEW 读到的是另一个类型（5005/6503，或 uid 重复直接崩）。先把"编号怎么算"做成可复跑的计划器。 |
| 交付 | `tools/vi_type_import.py`（~430 行，零 COM、零写盘）：`load_types` / `type_signature` / `type_key` / `plan_import` / `rewrite_type_descs` / `render_types_xml` / `render`；CLI `--target-vi --donor-vi --pick/--pick-all --apply-to --json --out --selftest`；产物 `plan.json` + `PLAN.md` + `types.xml`。 |
| 口径 | ① 闭包按 donor 表顺序（父类型在前）；② 复用要求"结构 + Label"全同（`Label` 是控件名，不同则追加）；③ 追加的 `TypeDesc` 里 `TypeID="k"` 就地改写成新索引；④ 只算不写（写盘归 `fp_construct`）。 |
| 实测 | 真模板 `skeleton_io.vi` × `sub_add_template.vi`：三 roots 全复用（0→3、1→4、2→5）、`append=0`、`READY`；合成用例覆盖追加分支：子 TypeID `1→5` 已改写、标签不同不复用、新索引接在 target 之后、`new_count` 正确。 |
| 测试 | `tests/L0/test_vi_type_import.py` 11 例（自检、用法错 rc=2、真模板 READY、追加改写、闭包、复用、标签不同追加、缺 pick 抛错、未映射保持、三产物落盘、`--apply-to` 只改映射内的 id）；`VI_TYPE_IMPORT_SELFTEST=PASS 19/19`。 |
| 门禁 | `tools\offline_gate.py` 28 → **29 步**（新增 `type_import`）；`python -X utf8 tools\offline_gate.py --out gen\verify\offline_w43` → `OFFLINE_GATE=PASS rc=0`，pytest **1179 passed / 2 skipped**、`COMPILE_CHECK=PASS files=196 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0` |
| 未验证 | 追加类型后 target 的 `TypeTable`/`conNum`/顶层索引是否需同步（只能真机 `save_vi` 后回读确认）；`ctl` 文件（控件库）里的类型是否走同一路径未测。 |
| 下一步 | `fPTerm` 生成（BD 侧，`dco uid` 指回面板）→ 拼装 `fp_construct` → 静态回读断言；之后才轮得到真机。 |
| 补记 | 提交 `d87c847`（主体）+ `6672478`（门禁刷新生成物 `ACCEPTANCE_STATUS_zh.md`）；提交后干净树复跑 `gen\verify\offline_w43_clean` → **`OFFLINE_GATE=PASS rc=0`**（29 步，`git_commit=d87c847`，`git_dirty=true` 仅因本次门禁重写含时间戳的验收状态文档）。 |

## S0.47｜2026-11-02 wave-44：FP 控件组装器（D-036 第 2、3 步）

| 项 | 值 |
|---|---|
| 动机 | 类型编号能算（S0.46）之后，还差"把三处对象真拼到一起并证明拼对了"。这件事**不需要 LabVIEW**就能做到 70%：拼 + 回读断言。 |
| 交付 | `tools/fp_assemble.py`（~600 行，零 COM）：`assemble()` 克隆 donor 的 `fPDCO`（uid 已由 `fp_clone_probe` 重编号）+ donor 的 `fPTerm`（新分配 uid，`<dco uid>` 指回新面板控件）+ 类型 `TypeID` 改写，插入 target 的 `zPlaneList`/`ddoList`/`termList` 并 +1 计数；产物 `*_FPHb_patched.xml`、`*_BDHb_patched.xml`、`types.xml`、`assembly.json`、`ASSEMBLY.md`、`GATE_NOTE.md`。 |
| 回读断言 `check()` | 7 类：定义 uid 不重复 / 跨 FPHb·BDHb 定义不撞号 / `zPlaneList`·`ddoList`·`termList` 的 `elements` 等于实际子元素数 / 每个 `fPTerm.dco` 都能找到 `fPDCO` / `ddoList` 引用都存在 / `TypeID` 全在已知类型集合内。 |
| 关键区分（踩过） | `uid=` 有**定义**与**引用**两种用法：`<dco uid>`、`<SL__arrayElement uid="N" />`（列表项）是引用。把它们算进"重复 uid"会让检查对合法产物报红（首版正是如此）。 |
| 实测 | `skeleton_io.vi × sub_add_template.vi`，pick 输入A/输入B：面板 uid 217/233、端子 uid 205–208 / 209–212、TypeID 5→7 与 3→6、类型表 6→8（追加 2 个）、`FP_ASSEMBLY=OK` + `FP_ASSEMBLY_CHECK=PASS`。 |
| 核心 bug（已修） | `fp_clone_probe` 返回的 `row["xml"]` **已经**做过 uid 重编号；assembler 又按 `new_uid - donor_uid` 加了一次偏移 → 号看起来唯一、对不上计划（检查能过、语义已错）。现在只做 TypeID 改写，uid 一律信 probe。另：端子 uid 起点必须越过 probe 已分配的号（`planned_max`），否则面板号与端子号相撞。 |
| 测试 | `tests\L0\test_fp_assemble.py` **14 例**（自检、用法错、真实组装 + check、uids 不重叠、`dco` 指向、计数、TypeID 改写、types.xml、GATE_NOTE、计数篡改被抓、未知 TypeID 被抓、重复定义被抓、缺成对 XML rc=3、未知 pick 不崩）；`FP_ASSEMBLE_SELFTEST=PASS 7/7`。 |
| 门禁 | 29 → **30 步**（新增 `fp_assemble`）；`python -X utf8 tools\offline_gate.py --out gen\verify\offline_w44` → `OFFLINE_GATE=PASS rc=0`，pytest **1193 passed / 2 skipped**、`COMPILE_CHECK=PASS files=198 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0` |
| 未验证 | 拼出来的 XML 交给 LabVIEW 是否会被重排/拒绝（必须真机 `save_vi` 回读）；控件 `bounds` 直接抄 donor 会与现有控件重叠（功能无碍，观感差）；`types.xml` 尚未真正写入 VCTP（属 `fp_construct`）。 |
| 下一步 | `fp_construct`：把 patched XML + types.xml 写进真 .vi 并重打 RSRC（`prim_gen` 链路），仍以"真机 save_vi 回读一致"为唯一验收。 |
| 补记 | 提交 `4ca8196`（主体）+ `6375d75`（门禁刷新生成物 `ACCEPTANCE_STATUS_zh.md`）；提交后干净树复跑 `gen\verify\offline_w44_clean` → **`OFFLINE_GATE=PASS rc=0`**（30 步，`git_commit=4ca8196`；`git_dirty=true` 仅因门禁重写含时间戳的验收状态文档）。 |

## S0.48｜2026-11-03 wave-45：VCTP 类型引用口径探明（`fp_construct` 的前置事实）

| 项 | 值 |
|---|---|
| 动机 | `fp_assemble` 已经在新控件上写 `TypeID(6)`/`TypeID(7)`，但**没人能说清这个号指哪张表**。在写 .vi 之前必须定死，否则控件会挂到错误类型上（文件照样能写出、LabVIEW 也可能打开，但类型是错的）。 |
| 已确认（可复现） | ① FP/BD 里写的是 `<typeDesc>TypeID(k)</typeDesc>`（**文本**，不是属性）；② `k` 是 `<TopLevel>` 的 `Index`，不是 FlatTypeID；③ `DTHP` 的 `<TypeDescSlice IndexShift="s" Count="c" />` 中，`s + c == |TopLevel| + 1`（`skeleton_io` 9=9、`sub_add_template` 12=12）。 |
| 新增 | `tools\vctp_probe.py`（只读、零 COM，`SCHEMA=vctp-probe/1`）：`probe()` 出 VCTP/TopLevel/DTHP + FP/BD 的 `TypeID(k)` 引用 + 5 类检查（`FLAT_CONTIGUOUS`、`TOPLEVEL_TARGETS_EXIST`、`FPHB/BDHB_REFS_RESOLVE`、`DTHP_TOTAL`(warning)、`*_HAS_REFS`(warning)）；CLI `--vi/--extract/--json/--out/--strict/--selftest`；末行 `VCTP_PROBE=OK|ISSUES errors= warnings=`、`VCTP_PROBE_SELFTEST=PASS n/n`；rc 0/1/2/3。 |
| 实测 | `skeleton_io.vi`：FlatTypeID 6 项、TopLevel 8 项、DTHP (3,6)、FPHb 引用 `[1,2,3,4,5,6]` → `OK warnings=1`（BDHb 0 引用，属骨架 BD 为空）；`sub_add_template.vi` 同样 `OK`。 |
| 文档 | `docs\review\VCTP_TYPE_REFS.md`：结构三段表 + 引用写法 + 两个样本数字 + **对 `fp_construct` 的三条直接后果**（追加类型要三处同步改、新控件 `TypeID` 必须写 TopLevel 的 Index、改完必须用本探针回读）+ 3 个未解问题（同一 FT 出现两次的含义、`DTHP.Count` +1 还是 +2、BD 端点类型引用无样本）。 |
| 测试 | `tests\L0\test_vctp_probe.py` **13 例**（自检、两真模板 clean、render 结论行、FlatTypeID 断号、TopLevel 指向不存在、引用越界、缺 DTHP 仅 warning、`--strict` 升级为 rc=1、CLI rc=2/3、`--json --out`）。 |
| 门禁 | 30 → **31 步**（新增 `vctp` 步）：pytest **1206 passed / 2 skipped**、`COMPILE_CHECK=PASS files=200 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0` |
| 未验证 | `TopLevel` 重复项的语义；`DTHP.Count` 的增量规则；这些口径只在 2 个模板上验证过（其中 `skeleton` 是自制骨架）。 |
| 补记 | 提交 `adf395d`（wave-45 主体，提交信息里的 BOM 已用 `--amend` 去掉）；提交后干净树复跑 `gen\verify\offline_w45_clean` → **`OFFLINE_GATE=PASS rc=0`**（31 步）。 |

## S0.49｜2026-11-03 wave-46：一个控件有**两条**类型引用（更正 wave-45 的归属）

| 项 | 值 |
|---|---|
| 起因 | wave-45 的探针按行扫描猜归属，把 `ddo` 的 `<typeDesc>` 记到了内嵌 `annex` 部件上；且据此认为"控件类型号=数据类号"——这会让 `fp_construct` 写错槽位。 |
| 更正 | 改用 ElementTree 按**真实父子关系**归集：一个数字控件有两条 `<typeDesc>TypeID(k)</typeDesc>`，① 挂在 `fPDCO` 自己身上（**端子类型**，`Function`），② 挂在它内嵌的 `ddo` 上（**数据/外观类型**）。 |
| 实测（`gen\extract\skeleton`） | `fPDCO` uid201→TL1(FT1 Function)；`ddo` uid186→TL2(FT2 Function)；`fPDCO` uid87→TL3(FT3 NumFloat64)；`ddo` uid72→TL4(FT3)；`fPDCO` uid60→TL5(FT4)；`ddo` uid43→TL6(FT4)。 |
| 两条硬结论 | ① `fPDCO.typeDesc` 不是数据类型，`fp_assemble` 只写 `fPDCO` 是不完整的（必须在 `fp_construct` 前修）；② FT 的 `Label` 与控件名**不对应**（uid60 的控件两条引用都落到 `Label="输入B"` 的 FT4）→ `vi_type_import` 里"signature + Label 才复用"的判据在造控件场景要放宽到只看 signature。 |
| 代码 | `tools\vctp_probe.py`：`parse_objects()` 改走 ElementTree（输出 `owner/class/uid/index/flat_type_id`）、render 增加"逐对象归属"表、新增 `OBJECT_REFS_RESOLVE` 检查与分布统计；测试 13 → **15 例**（含"归属不能靠行序"、"每控件两条引用"）。 |
| 门禁 | 仍 31 步：pytest **1208 passed / 2 skipped**、`VCTP_PROBE_SELFTEST=PASS 15/15`、`DOCS_LINT blocking=0` |
| 未验证 | 端子类型 `Function` FT 的 12 个槽位语义；`DTHP.Count` 增量规则；BD 端点类型引用无样本。 |
| 补记 | 提交 `cc0ce87`；提交后干净树复跑 `gen\verify\offline_w46_clean` → **`OFFLINE_GATE=PASS rc=0`**（31 步，pytest 1208 passed / 2 skipped）。 |

## S0.50｜2026-11-03 wave-47：类型号两次换算（`fp_assemble` 写 TopLevel Index，D-037）

| 项 | 值 |
|---|---|
| 修的错 | `fp_assemble` 原先把 donor 块里的 `TypeID(k)` 当 FlatTypeID，用 `vi_type_import` 的 FT→FT 映射改写就写回去。块里的 `k` 是**各自 VI 的 TopLevel Index**，两边 TopLevel 表毫无关系。 |
| 现在的换算 | `donor TL(k) → donor FlatTypeID（查 donor 的 toplevel_table）→ target TopLevel Index（按 `signature` 在 target 的 TopLevel 表查，查不到就新分配）`；新增 `plan_toplevel()`、`typeid_refs()`（按缩进区分槽位）、`render_toplevel_xml()`。 |
| 自证 | 改写后**重新解析块**、逐槽位比对计划号，不一致直接 `AssembleError`（号在表里但槽位错了，`check()` 抓不到）。 |
| 实测 | `skeleton_io` × `sub_add_template`（pick 输入A/输入B）：donor refs 5,6 → donor FT1（`NumFloat64` '输入B'）；target 按 signature 复用 **TL 3**（→FT3）；`appended=0`、`toplevel.xml` 为空；新增控件 4 条引用全写成 `TypeID(3)`。 |
| 仍未定论 | 两条引用（浅=`fPDCO`、深=`ddo`）哪条是端子类型：`sub_add` 控件两条都是同一 `NumFloat64`，`skeleton` 的“结果”控件两条都是 `Function`——两样本矛盾，须真机定（D-037 已写死“在此之前不做批量生成”）。 |
| 测试 | `tests\L0\test_fp_assemble.py` 14 → **16 例**。 |
| 门禁 | 31 步：pytest **1210 passed / 2 skipped**、`FP_ASSEMBLE_SELFTEST=7/7`、`DOCS_LINT blocking=0` |
| 补记 | 提交 `1e9665b`；提交后干净树复跑 `gen\verify\offline_w47_clean` → **`OFFLINE_GATE=PASS rc=0`**（31 步）。 |

## S0.51｜2026-11-03 wave-48：写回闭环 `fp_construct`（D-038）

| 项 | 值 |
|---|---|
| 做了什么 | `tools\fp_construct.py`：目标 VI 提取 → 覆盖 patched FPHb/BDHb → `readRSRC -c` 重建 `.vi` → **再提取** → 归一化结构比对 + 计数/uid/控件不变量。 |
| 端到端实测 | `skeleton_io.vi` × `sub_add_template.vi`（pick 输入A/输入B）→ `FP_CONSTRUCT=OK`，产物 4007 字节级 .vi；FPHb/BDHb 结构一致（字节不同，因 readRSRC 重排缩进）。 |
| 口径 | 归一化结构比较（D-038）：字节比较会把正确产物判红（实测 608 行 diff 全是缩进）。 |
| 边界 | `OK` 只证 pylabview 原样写回/读回，**不证 LabVIEW 能加载**；需改主 XML 时判 `BLOCKED`（D-037 未定论）；控件位置抄 donor `bounds` 可能与现有控件重叠。 |
| 顺带发现 | 重建会把主 XML 的 `Version Build` 从 276 改成 316、改写 Section 的 `File=` 前缀（块不受影响）。 |
| 测试 | `tests\L0\test_fp_construct.py` **9 例**（含真模板端到端）；门禁新增 `fp_construct` 步（31 → **32 步**）。 |
| 门禁 | pytest **1219 passed / 2 skipped**、`FP_CONSTRUCT_SELFTEST=7/7`、`DOCS_LINT blocking=0` |
| 补记 | 提交 `d1f5ae0`；提交后干净树复跑 `gen\verify\offline_w48_clean` → **`OFFLINE_GATE=PASS rc=0`**（32 步）。 |

## S0.52｜2026-11-03 wave-49：NL 路由修正（算术不再当 Python）

| 项 | 值 |
|---|---|
| 修的错 | `python_compute` 把"算/计算"当关键词 → 演示需求 `算一下 (7+3)*(7-3)` 被路由成"装 python.exec_capture 组件 + 过门禁 + 要 LabVIEW"，而它本是 M0–M2 已做通的单表达式生成。 |
| 现在 | `python_compute` 关键词收窄（python/脚本/子进程/命令行/stdout）；新增 `expr_eval` 意图 + `route="generator"` 分支：不产 plan JSON、不跑 plan_validate，直接给 `vibe.py run --req` + 真机验证命令，返回 rc=1。 |
| 命令正确性 | 给的命令是 `vibe.py run --req "..."`，**不是** `flow_gen.py expr --req`（后者只吃 `--expr/--name`，不吃 `--req`）；测试显式断言，防止凭记忆写错。 |
| 测试 | `tests\L0\test_northstar_orchestrate.py` 34 → **37 例**（算术→generator、python 需求仍走组件、generator 退出码 1）；`ORCH_SELFTEST=27/27`。 |
| 门禁 | 32 步：pytest **1222 passed / 2 skipped** |
| 补记 | 提交 `ffde7bd`；提交后干净树复跑 `gen\verify\offline_w49_clean` → **`OFFLINE_GATE=PASS rc=0`**（32 步）。 |

## S0.53｜2026-11-03 wave-50：模板往返稳定性（写回基线扩到 15 个文件，D-040）

| 项 | 值 |
|---|---|
| 动机 | `fp_construct` 的"写回忠实"假设此前只在 `skeleton_io.vi` 一个样本上验过。 |
| 做法 | `tools/rsrc_roundtrip.py`：每个模板"提取 → 重建 → 再提取"，比各 Section 块的归一化结构（主 XML 不比，`File=`/`Version Build` 会变）。 |
| 实测 | `gen/templates/*.vi` **15 个文件全部 PASS**，且两个块**字节也完全一致**（比结构一致更强）；含 `未命名 4.vi`（中文名）、`backport` 类 LV23 样本、文件读/写/子VI/While/For/Case 骨架。 |
| 收益 | 写回问题以后可二分：未改动块字节不同 = 写回丢信息；只有我们改的块不同（缩进）= 正常。 |
| 接线 | 门禁 32 → **33 步**（新 `rsrc_roundtrip` 步）；`tests\L0\test_rsrc_roundtrip.py` **7 例**。 |
| 门禁 | pytest **1229 passed / 2 skipped**、`RSRC_ROUNDTRIP_SELFTEST=7/7` |
| 补记 | 提交 `1188a96`；提交后干净树复跑 `gen\verify\offline_w50_clean` → **`OFFLINE_GATE=PASS rc=0`**（33 步）。 |

## S0.54｜2026-11-03 wave-51：`vibe.py run --offline`（生成与验证解耦，D-041）

| 项 | 值 |
|---|---|
| 问题 | M1 的宿主阻断把**生成**也拦了（rc=78），于是"几秒看到产物"这条最直观的入口没有了。 |
| 现在 | `--offline`：跳过宿主校验 + 强制不规范化 + 生成后 `vi_ir` 静态校验（可解析、前面板有控件/指示器）→ `VIBE_VERDICT=GENERATED_OFFLINE`（**不是 PASS**），rc 0/5；命令行显式提示"运行/读数仍需 LabVIEW"。 |
| 关键修复 | 离线模式把 `prim_gen.run_read` 与 `flow_gen._run_multi` 换成桩：不换的话一次离线生成会等 COM 超时 **61.2s → 后 0.9s**。 |
| 实测 | `算一下 (7+3)*(7-3)` → 生成 4708 字节 .vi、`CONTROLS=2 CONNECTOR=0`、0.9s、rc=0。 |
| 测试 | `tests\L0\test_vibe_offline.py` **7 例**（离线生成不冒充 PASS、detail JSON、help、静态校验三态、SKIP_VERIFY 生效）。 |
| 门禁 | pytest **1236 passed / 2 skipped** |

## S0.55｜2026-11-03 wave-52：离线冒烟 12/12 + `disable` 模板兜底（D-042）

| 项 | 值 |
|---|---|
| 修的坑 1 | `disable` 路由模板写死 `gen/tmp/seq_probe/disable`（临时目录、未入库）→ 新克隆/换机上该路由直接不可用。改为 `template_dir()` 依次找 `gen/tmp/seq_probe/disable` → `gen/extract/batch_disable`。 |
| 修的坑 2 | 生成器把提取写进 `gen/extract/<name>/`，而 `donor_index` 扫同一目录 → 离线试跑几次 `donor_index --check` 就 DRIFT。离线模式收尾清场（删提取目录与 `gen/out/<name>.vi`，`run` 保留 VI），重建日志与冒烟报告重定向到 `gen/tmp/offline/`。 |
| 新能力 | `vibe.py smoke --offline`：12 条路由全部生成 + 静态校验 → **`VIBE_SMOKE_OFFLINE=12/12`**，不输出 PASS 口径（D-041/D-042）。 |
| 踩过的错 | 试图用"重定向模块级 `GEN_DIR`"做隔离 → 生成器同时用它读 donor 提取（`gen/extract/case_bool_rdx`），case/subvi 立刻失效（9/12）。已改回"只清本次产物"。 |
| 测试 | `tests\L0\test_vibe_offline.py` 8 → **10 例**（离线冒烟 12/12 且无 PASS 口径；`disable_gen.template_dir()` 必须落在已入库目录）。 |
| 门禁 | pytest **1241 passed / 2 skipped**、`DONOR_INDEX=OK`、`ruff` 干净 |

## S0.56｜2026-11-03 wave-53：`fp_construct` 从"恒 false"变成能力位 + 类型追加计划（D-043）

| 项 | 值 |
|---|---|
| 修的谎 | `comp_fab.matrix()` 的 `fp_construct.ok` 写死 False，证据是"gen/scripts 无 fPDCO 写入代码"——wave-44/48 之后已不成立（`fp_assemble.py` + `fp_construct.py` + `rsrc_roundtrip 15/15` 都在）。矩阵在低估自己，`next_action` 的排队分钟数跟着虚高。 |
| 新口径 | `ok = donor 控件样本 && 写回链齐备 && 骨架类型表里已有该类型`；`reason ∈ NO_FP_SAMPLE_FOR_KIND / NEEDS_TYPE_APPEND / TOOLCHAIN_INCOMPLETE`。骨架类型表现场用 `vi_ir --types` 实测（`lru_cache` 只跑一次），不写死。实测：`NumFloat64` 可造（True）；`String/Path/Error Cluster/I32/Boolean` 都有样本但**缺类型**（NEEDS_TYPE_APPEND）；`Timestamp` 连样本都没有。 |
| 新工具 | `tools/type_append.py`（离线只读）：把"往主 XML 补类型"拆成可审阅计划——`VCTP` 追加条目（从 donor 原样照抄、剥 `Label`）、`TopLevel` 索引、是否需要 `DTHP` 堆条目、是否引用子类型。~~实测骨架 × `System Exec.vi`：`Boolean/NumInt32/NumUInt32/Ptr` 可追加（`appendable=4`）、`String/Path` 需堆（2）、`Cluster/PtrTo` 需子类型（2）~~ → **round 73 更正**：上面这条是"按类型名猜"，实测推翻了。真实形状见下一条。 |
| 更正（round 73） | `TopLevel` 是 `Index → FlatTypeID`，**一个控件类型占 2 个 TopLevel 索引**；`DTHP` 的堆记录按 **TopLevel 索引**逐条给（骨架 8 条 TopLevel / 6 条堆 + `TypeDescSlice Count="6"`）。所以除 `Ptr`（无堆无子类型，且不是控件类型）外，**每个控件类型都要 2 条 TopLevel 索引 + 2 条堆记录**：`Boolean 2/2`、`NumInt32 2/2`、`NumUInt32 2/2`、`String 2/2`、`Path 2/2`，`Cluster/PtrTo 4/4`。计划器已改为从 donor 数（`toplevel_map()`/`dthp_count()`/`donor_shapes()`），输出 `counts.heap_entries_to_add` / `toplevel_entries_to_add` / `target_dthp_count`；`HEAP_KINDS` 名单不再参与判断。实测结论：`TYPE_APPEND_PLAN=PARTIAL appendable=1 need_heap=7 missing=0`（唯一 appendable 是 `Ptr`）。 |
| 红线 | 只出计划，**不写 .vi**：追加类型后能否被 LabVIEW 加载，离线证明不了（T20 的教训）。`fp_construct.ok` 不会因为"有计划"变 true。 |
| 测试 | 新增 `tests\L0\test_type_append.py` 8 例（自检、无参 rc2、VCTP 切分、DTHP 映射、真模板自洽、CLI 落盘、JSON 契约、缺 VI rc3）；`tests\L0\test_comp_fab.py` 的"fp_construct 恒 false"断言改为数据驱动；`tools\comp_fab_selftest.py` 4 条断言改成"能力位 + 三个 reason"，`COMP_FAB_SELFTEST 209/209`。 |
| 门禁 | 29 → **30 步**（新增 `type_append` 步）；离线全绿：`OFFLINE_GATE=PASS rc=0`（`gen/verify/offline_w53`），pytest **1249 passed / 2 skipped**、`COMPILE_CHECK=PASS files=207 fails=0 broken=6`、GOLDEN 28/28、DOCS_LINT blocking=0 |

## S0.57｜2026-11-03 wave-55：类型追加的离线试写（DTHP 无字节，`Boolean` 已试通读回）

| 项 | 值 |
|---|---|
| 纠正的猜测 | 上一轮 S0.56 更正里我写"还需要一段离线看不见的堆字节"——**错的**。`<DTHP>` 段里没有二进制，只有 `<TypeDescSlice IndexShift="3" Count="6" />` 这张映射说明（堆 TypeID ↔ Consolidated TypeID），`Count = 最大 TopLevel 索引 - IndexShift + 1`（骨架 8→6、donor 72→70 都自洽）。 |
| 新工具 | `tools/type_append_apply.py`（~360 行，零 COM）：复制目标 VI 到 `gen/tmp/` → `readRSRC -x` 提取 → 文本级改主 XML（VCTP 1 条 + TopLevel N 条 + DTHP `Count` 与注释）→ `readRSRC -c` 重建 `.vi` → `vi_ir --types` 读回校验。对外口径固定 `TYPE_APPEND_APPLY=WRITTEN`，**不输出 PASS**。 |
| 实测 | `skeleton_io.vi` × `System Exec.vi` 追加 `Boolean`：新 TopLevel 索引 9、10，`DTHP Count 6 → 8`，读回类型条目 **6 → 7**、`toplevel_table` **8 → 10**、`Boolean` 在表内、原 `Void/Function/NumFloat64×3` 与三个控件标签都在。产物 `gen\tmp\tapply_score\skeleton_io_patched.vi`。 |
| 测试 | 新增 `tests\L0\test_type_append_apply.py` 7 例（自检、无参 rc2、只给 ALREADY_PRESENT 抛错、主 XML 过滤分块文件、真模板试写 `WRITTEN`+索引 9/10+Count 6→8+条目 6→7、**仓库模板 sha256 不变**、产物能被 `vi_ir` 读回、缺 VI rc3）。 |
| 门禁 | 30 → **31 步**（新增 `type_append_apply` 步）；离线全绿：`OFFLINE_GATE=PASS rc=0`（`gen/verify/offline_w55`），pytest **1256 passed / 2 skipped**、`COMPILE_CHECK=PASS files=209 fails=0 broken=6`、GOLDEN 28/28、DOCS_LINT blocking=0 |
| 仍未证明 | 追加类型后的 VI 能否被 LabVIEW **加载/保存**——只能真机（`docs/review/TYPE_APPEND_EXPERIMENT.md`）；`fp_construct.ok` 不因此变 true（D-018 不放宽）。 |

## S0.58｜2026-11-03 wave-56：全新类型控件链路实测（部分成功，卡在编号账本）

| 项 | 值 |
|---|---|
| 目的 | 把"追加类型（D-043/D-044）+ 克隆控件（D-036）+ 写回（D-038）"串成一条流水线，为 M4-a 造 `Boolean/String/Path/I32/U32` 控件铺路。 |
| 走通的部分 | 追加 Boolean 类型（条目 6→7）→ 克隆 donor 的 `等待直到结束？(T)`（`ASSEMBLED`）→ `readRSRC -c` 重建出 `final.vi`（4563 B）→ 两段块回读结构与写入一致，无 roundtrip diff。 |
| 走不通的部分 | 读回 `vi_ir.controls` 只有 `输入A/输入B/结果`，新控件没进表；降级项 `fp_object_type_unresolved：fPDCO uid=202 的类型无法解析`。 |
| 根因 | `assembly.json` 的 `toplevel_appended` 与 `types.xml` 的条目**不是同一本账本**（实测 appended 只有 Boolean，types.xml 里却是 `NumUInt32/预期输出大小(4096)`）→ 按序号取正文就贴错类型条目 → `TypeID(11)` 解析失败。 |
| 已落地（默认不改行为） | `tools/type_append_apply.py --label`；`tools/fp_construct.py` 的 `construct(..., allow_append=False)` + CLI `--append-types`（默认仍 `BLOCKED / NEEDS_MAIN_XML_PATCH`）；自检 8/8；`test_fp_construct/test_fp_assemble/test_type_append_apply` 共 32 passed。 |
| 结论口径 | **不算成功**：`comp_fab.matrix` 的 `fp_construct` 能力位不因此转 true（D-018 不放宽）；把"差哪一环"从模糊变成了具体一条：计划与渲染共享同一份 `{index, flat_type_id, type, label, vctp_text}`。 |
| 详细记录 | `docs/review/FP_NEW_KIND_CHAIN.md`（链路表、两个根因、下一步三条验收判据）。 |
| 同日补记（wave-57） | 把"两本账"合成一本：`fp_assemble` 先算出克隆块引用了 donor 的哪些 FlatTypeID，再一次性交给 `plan_import`；`types.xml` 严格按 `toplevel_appended` 顺序渲染，并新增 `types_append[{index, flat_type_id, vctp_text}]`。实测 `TopLevel` 行由 `Index=11 FlatTypeID=15`（不存在的号）变为 `FlatTypeID=7`，`toplevel_table["11"]=0x07` 对应 Boolean。 |
| 仍差的一寸 | `vi_ir` 判 fPDCO 类型走的是 **heap（Consolidated）TypeID**（再经 `TypeDescSlice` 换 FlatTypeID），而组装器写的是 TopLevel Index；以骨架自身为锚（`输入A` TypeID(6)→ft5、ft4、ft3）这段区间是 `heap = ft + 1`。下一步＝从主 XML 的 slice 反解 `ft→heap` 再写块，并断言读回出现新控件且无 `fp_object_type_unresolved`。 |
| 门禁 | `tools\offline_gate.py` 35 步（`gen\verify\offline_w56`）：pytest **1256 passed / 2 skipped**、`COMPILE_CHECK=PASS files=209 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0` |

## S0.59｜2026-11-03 wave-58：全新类型控件离线链路（Boolean 打通，其余待查）

| 项 | 值 |
|---|---|
| 问题 | 骨架前面板只有 6 种控件（Numeric×3/Path/String/Array），造 `Boolean/String/Path/U32` 组件的 VI 无从下手 |
| 做法 | 新工具 `tools\fp_newkind_chain.py`：复制骨架 → `type_append_apply.apply_append()` 追加类型 → `fp_assemble.assemble()` 克隆 donor 控件 → `fp_construct.construct(allow_append=True)` 写回 → `vi_ir.analyze()` 读回 |
| 关键机制 1 | **控件名住在类型表里**：`controls[].name` 取自 `FlatTypeID.Label`（`tools/vi_ir.py:497`/`:775`），前面板块 `<text>` 只是显示文本——只改块文本读回仍是 donor 名 |
| 关键机制 2 | **FPHb 的 `TypeID(k)` 是 consolidated 号**（`tools/vi_ir.py:508` 的 `k + IndexShift - 1`），写 TopLevel Index 会 `fp_object_type_unresolved` |
| 关键机制 3 | **XML 字符串带双引号**：`<text>"…"</text>`，内容经 `gen/scripts/fixtext.py::encode_lv`（GBK↔mac_roman）编码，裸写会被 pylabview 判 `bad String value` |
| 覆盖（诚实） | `Boolean` ✅、`String` ✅、`Path` ✅ 端到端跑通（`String/Path` 的早先 FAIL 是**相对路径**假失败，已改绝对路径）；`NumUInt32` ⚠️ 未跑通（`stdNum` 的 `OF__StdNumMin/Max` 仍是 I32 的表示，需按目标数值类型改写）；`NumInt32` ❌ donor 缺样本（`--list-kinds` 不列）；`Cluster` 未测 |
| 接线 | `tools\fp_assemble.py` 增 `labels=`/`rename_fp_label()` 与 `heap_refs`（记录实际写下的 consolidated 号）；`tests\L0\test_fp_assemble.py` 的 TypeID 断言改按 `heap_refs`（原断言用的是 TopLevel 号，已随机制更正）；门禁 35→**36 步**（新增 `fp_newkind` 步） |
| 门禁 | `tools\offline_gate.py` 36 步 PASS（`gen\verify\offline_w58b`）：pytest **1260 passed / 2 skipped**、`COMPILE_CHECK=PASS files=211 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0 total=351`、`FP_NEWKIND_SELFTEST 5/5` |
| 未验证 | 新类型控件写进 .vi 后 LabVIEW 能否加载/保存（需 G2）；`String/Path/U32` 失败原因；`fp_construct` 仍不放宽 `build_gate()` |

## S0.60｜2026-11-04 wave-58 收口：全新类型控件四 kind 全通 + 36 步门禁复核

| 项 | 值 |
|---|---|
| 结论 | `Boolean` / `String` / `Path` / `NumUInt32` 四种"骨架里没有的类型"都能由一条命令造出并读回自洽（`FP_NEWKIND=OK`） |
| 两处修法 | ① 数值类必须换 donor（`System Exec.vi` 的 I32 冒充 U32 会在 `stdNum` 解析阶段炸，改为按 kind 找"本身就是该类型"的 donor）；② `terminal` 槽只在「terminal 是 error 簇 Boolean 且 data 是数值」时对齐 data 槽（`String/Path` 两槽各自有效，一并对齐会回归失败） |
| 门禁 | `tools\offline_gate.py` 36 步 PASS（`gen\verify\offline_w58e`）：pytest **1260 passed / 2 skipped**、`COMPILE_CHECK=PASS files=211 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0 total=352`、`FP_NEWKIND_SELFTEST 5/5` |
| 过程事故（如实记录） | 前一晚那次门禁（`offline_w58d`）因机器休眠 8 小时，pytest 墙钟 29197s 超 900s 阈值 → 整轮判红；重跑（`offline_w58e`）全绿。教训：长门禁不要在无人值守/可能休眠的机器上挂夜。 |
| 未验证 | 四个 kind 的产物能否被 LabVIEW 加载（需 G2）；`NumInt32` 无 donor 样本；`Cluster` 未测 |
| 下一步 | 用已通链路批量造有 donor 的组件 VI（`components\vi\` 仍为空）→ `build_gate()` 开始放行 |

## S0.61｜2026-11-04 wave-59：call_plan 支持矩阵接上真实 FP 登记

| 项 | 值 |
|---|---|
| 动机 | `KIND_SUPPORT` 写死"boolean/string/path/cluster 无 FP 样本"，D-018/D-044 之后已过期 → 继续报假 `NEEDS_FP_CONTROL_SAMPLE`。 |
| 改动 | `gen/scripts/call_plan.py`：新增 `FP_KIND_ALIASES`/`FP_BUILDABLE`/`fp_sample_kinds()`；`support_for()` 叠加真实登记与已验证构造能力；`evidence` 写明依据。 |
| 效果 | `System Exec.vi`（11 端子）blockers **6 → 3**，剩下全是真阻塞：`NEEDS_DONOR`（无 11 端子 donor）、`UNSUPPORTED_LAYOUT`（call_gen 布局能力）、`NEEDS_FP_CONTROL_SAMPLE`（cluster 未验证构造）。 |
| 不放宽 | 缺文件/坏 JSON → 空集退回旧口径；cluster 的 `build` 仍 False（链未验证）；未知 kind 仍全 False。 |
| 测试 | `tests/L0/test_call_plan_v2.py::test_support_matrix_per_kind` 改数据驱动（cluster `fp_sample` 转真但 `build` 假；boolean/string/path/numeric 走 `support_for` 断言），15 passed。 |
| 门禁 | `tools\offline_gate.py` **36 步**：`gen\verify\offline_w59` → `OFFLINE_GATE=PASS rc=0`；pytest **1263 passed / 2 skipped**、`COMPILE_CHECK=PASS files=211 fails=0 broken=6` |
| 未验证 | 这些 kind 真装进 caller 骨架后能否被 LabVIEW 加载（需 G2）。 |

## S0.62｜2026-11-04 首次真机 G2：16/27 → 两个我方假红 + 一处命名口径（均已修）

| 项 | 值 |
|---|---|
| 真机证据 | `gen\verify\g2_20261104_124619`：`setup` PASS（COM 25.1f0）、`list` PASS（27 行）、`batch` **16/27**（rc=5）；`golden`/`vibe` 未跑到 |
| 关键读数 | 26/27 的 GEN/RDX/UID/**RUN 全 True**，只有 GOLD 红；1 条 `disable` 是 GEN=False |
| 修复 A | `gen/scripts/golden.py` 新增 `normalize_main_xml()`：`main.xml` 的 `Instrument@Signature`/`Unknown@Field50Hash`/`Unknown@Field78Hash` 是 LabVIEW 每次保存重算的易变属性。逐条验证：28 条里 **27 条归一化后旧新哈希完全相等**（只有 `subvi_call3` 真变）→ 重建 28 份快照，`golden.py check` **28/28 PASS** |
| 修复 B | `disable` GEN=False 根因＝某次 `vibe.py smoke --offline` 的清理删掉了**已入库**的 `gen/extract/batch_disable/`。`vibe.py` 新增 `_extract_dir_is_tracked()`（git 判定，失败保守保留）→ 恢复后 `smoke --offline` **12/12** |
| 修复 C | `tests/L0/test_after_g2.py` 的 fixture 与真实 `g2_gate` 不同形（缺 artifacts）→ `s1_record` 退回"仓库最新 batch"，真机跑过 16/27 后把合成证据判红。已补 artifacts，`test_after_g2 + test_s1_record` 46 passed |
| 修复 D（原判为“真漂移”，实为命名口径） | `remap` 步骤红是 `tools\vi_ir_selftest.py` 的 `g4` 硬编码了旧 callee 名：`subvi_gen` 的 `link_name` 由**调用方模板**决定（`sub_add_template_caller.vi` → `sub_add_template_caller_callee.vi`），早期构建按用例名命名（`batch_subvi_call3_callee.vi`），两个文件都在 `gen/out`（同 4156 B、同 mtime），该用例 RUN=True。→ 断言改为结构性三条：名字形如 `*_callee.vi`、指向 `gen/out` 里**真实存在**的文件、`path == ["", name]`；`VI_IR_SELFTEST=PASS 81/81` |
| 门禁 | `gen\verify\offline_w62b` → **FAIL rc=1**（pytest **1269 passed / 2 skipped**、ruff/compile/golden 全绿，唯一红是上面的 `remap`）。**本轮不宣称门禁全绿** |
| 修复 E（离线门禁与真机判据解耦） | 真机证据是红的（A2/A3 现在如实 FAIL），于是 `tools\offline_gate.py` 的 `acceptance` 步会红。→ `tools\acceptance.py` 新增 `--offline-gate`：只把 `LIVE_IDS=(A2,A3,A4,A5)` 的 FAIL 记为 blocked 并**点名**（`ACCEPTANCE_OFFLINE=PASS … live_red=A2,A3`），**不写文档**（真机红必须留在 `docs\ACCEPTANCE_STATUS_zh.md` 里），门禁 `ok_re` 改 `ACCEPTANCE_OFFLINE=PASS`；直接跑 `tools\acceptance.py` 仍是 `ACCEPTANCE=FAIL` rc=1 |
| 下一步 | ① 查 `subvi_call3` 的 callee label 漂移（真因未定，可能是真机 run 时 callee 被复制/改名）；② 修好后重跑门禁 → 再请用户跑 `g2.bat` |

## S0.63｜2026-11-04 wave-63：真机第二次 26/27 → disable 自毁路径修复

| 项 | 值 |
|---|---|
| 真机证据 | `gen\verify\g2_20261104_153102`：`setup` PASS（COM 25.1f0）、`list` PASS（27 行）、`batch` **26/27**（rc=5）——比首跑 16/27 提升 10 条，`golden` 假红已消 |
| 唯一红点 | `disable`：`gen\extract\batch_disable` 被自己删掉（模板与输出目录同一路径） |
| 修复 | `disable_gen.is_in_place()` + `build()` 原地改写分支（D-049）；`vibe.py smoke --offline` 复跑 **12/12**、模板目录完好 |
| 测试 | 新增 `tests/L0/test_disable_template.py` 4 例（含“build 之后模板文件一个不少”） |
| 顺带 | 真机跑会把**已入库**的 `gen/extract/**` 与 `gen/verify/*_rebuild.log` 改写（工作树变脏）→ 本轮用 `git checkout --` 还原；根治（生成物与模板分目录）留待 M4 整理 |
| 门禁 | `tools\offline_gate.py` 36 步：pytest **1273 passed / 2 skipped**、`COMPILE_CHECK=PASS files=213 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0`、`ACCEPTANCE_OFFLINE=PASS live_red=A2,A3` |
| 下一步 | 重跑 `g2.bat` 期望 27/27；通过后 A2/A3 转 PASS，S1 自动写入 |

## S0.64｜2026-11-04 真机 27/27 达成（S1 候选，待 skeleton 复验后转正）

| 项 | 值 |
|---|---|
| 真机证据 | `gen\verify\g2_20261104_160157`：`setup` PASS、`list` PASS（27 行）、**`batch` 27/27**、`golden` 28/28、`vibe` PASS |
| batch JSON | `gen\verify\batch_20261104_160237.json`（total=27 / pass=27） |
| 唯一红点 | `skeleton`：`EXP_SKELETON_CONNECTOR=FAIL E2`——`prim_gen.build()` 未建 `out_root/out/`（D-050，已修，待真机复验） |
| 为什么还不叫 S1 | D-024 规定 skeleton 为可选步骤但 **fail 阻写**；LabVIEW 已关闭，无法当场复验 E2 |
| 转正条件 | 下次开 LabVIEW 后跑 `python -X utf8 tools\g2_gate.py`（或 `g2.bat`），skeleton 变 pass/blocked → `tools\after_g2.py` 自动写 S1 |
| 门禁 | `tools\offline_gate.py` 36 步：pytest **1275 passed / 2 skipped**、`COMPILE_CHECK=PASS files=213 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0` |

## S0.65｜2026-11-04 wave-65：M4-a 就绪矩阵 + I32 控件打通

| 项 | 值 |
|---|---|
| 能离线造的控件类型 | `Boolean` / `String` / `Path` / `NumUInt32` / **`NumInt32`**（本轮新增）+ `NumFloat64`（骨架原生） |
| I32 donor | `Utility/file.llb/Read Characters From File.vi`（两个 I32 控件）；已进 `_DONOR_CANDIDATES` |
| 仍缺 | error 簇、数组控件、Refnum、U16、Timestamp（各卡在缺 donor 或未验证子类型） |
| 修掉 | ① `fp_newkind_chain` 同一 `--out` 重跑残留 → 先清 `donor/typed/asm`；② `donor_index` 跳过 `m3a1_*`/`vibe_*` 等易变目录（原来每次跑完必 DRIFT 假红） |
| 文档 | `docs/review/M4A_READINESS.md`（19 组件逐条缺项 + 性价比排序） |
| 门禁 | `tools\offline_gate.py` 36 步：pytest **1280 passed / 2 skipped**、`COMPILE_CHECK=PASS files=213 fails=0 broken=6`、`GOLDEN_RESULT=28/28 PASS`、`DOCS_LINT blocking=0`、**`ACCEPTANCE_OFFLINE=PASS pass=7 blocked=6 skip=0 live_red=-`**（A2/A3 因真机 27/27 已转 PASS） |

## S0.68｜2026-12-02 wave-76：把已完成部分打包成可投入使用的 DSH 插件

| 项 | 值 |
|---|---|
| 用户要求 | 「现在先把做好的部分打包成一个插件，我需要先投入使用」（m14512） |
| 产物 | `dist\dsh-plugin-labview-0.2.0.zip`（15,196 B，11 个文件，sha256 `27AE03CDB3792329BFF9D3A72A2C4C16553EEBDBB3D8673C4ED496402D229FD7`） |
| 工具 | 8 个：`lv_doctor`（本轮新增）+ `lv_status` / `lv_generate` / `lv_open` / `lv_run` / `lv_read` / `lv_set` / `lv_regress` |
| 本轮改动 | ① `repoRoot` 找不到时从插件目录往上探 `gen/scripts/vibe.py`；② Python 配置值跑不动时回退 `python` → `py -3`；③ `lv_doctor` 一次体检（仓库/python/COM 桥/生成路由/LabVIEW 连接）；④ 版本 0.1.0 → 0.2.0 |
| 打包器 | 新增 `tools\pack_plugin.py`：出包前跑 `node --check` + `py_compile` + `files` 条目存在性；**`package.json` 强制进包**（裸 zip 不像 `npm pack` 会自动带它，少了装不上）；排除 `__pycache__/*.pyc`；`--selftest` 3/3 |
| 门禁口径修正 | 新增 `tools\lint_tracked.py` 取代 `ruff check .`：只 lint **入库**的 `.py`。原因：仓库里躺着别处会话留下的一次性探针（`gen/scripts/probe_velpos*.py` 等，从未 `git add`）→ 835 条 ruff 错误把门禁染红；它们既非本仓库源码也不随包发布。代价：新文件必须先 `git add` 才受 lint 保护。 |
| 端到端实测（不经过宿主） | `node dsh-plugin-labview\docs\check.mjs` → `DOCTOR_OK=true`、`repo=D:\labviewAI`、`routes=11`、`problems=[]`、`GENERATE_OK=true verdict=GENERATED_OFFLINE route=expr`（生成 `gen\tmp\offline\out\plugin_smoke.vi`） |
| 包可装性 | 解压后 `node --check` 通过、`package.json` 解析出 `dsh.bundle.patch=./cordis.patch.yml`、`buildToolDefinitions()` 返回 8 个工具 |
| 附带修复 | `tools\donor_index.py` 重生成（**295 donors / 93 extracts**，max_term_count=16）——别处会话新加的提取目录让旧索引 DRIFT |
| 门禁 | `gen\verify\offline_w76c` → **`OFFLINE_GATE=PASS rc=0`（44 步）**：pytest **1311 passed / 2 skipped**、`COMPILE_CHECK=PASS files=214 fails=0 broken=6`、`GOLDEN 28/28`、`DOCS_LINT blocking=0 total=396`、`ACCEPTANCE_OFFLINE=PASS pass=7 blocked=6 skip=0 live_red=-`、`PACK_PLUGIN_SELFTEST=PASS 3/3`、`LINT_TRACKED_SELFTEST=PASS 3/3` |
| 未验证 | 宿主里 `lv_*` 是否真的出现（当前会话工具表固定）、COM 连上后的 `lv_open`/`lv_run`。安装侧证据：profile `package.json` 里是 `link:D:/labviewAI/dsh-plugin-labview`，bundle 已 installed，本轮由 disabled → enabled |
| 口径 | 只发"已验证的能力"（12 路由离线冒烟 + 真机 27/27）；组件 VI、真机 VISA 等未完成能力不放进插件（D-057） |


> 前置：LabVIEW 2025（32 位）已打开，并勾选 `工具→选项→VI 服务器→启用 ActiveX`；不要动用户自己开的 LabVIEW 2023。
> 若 COM 假死约 1 分钟属已知现象（坏 VI 导致），等它恢复再继续。

```powershell
cd D:\labviewAI
$env:PYTHONPYCACHEPREFIX="$env:TEMP\pyc"
python setup_check.py                      # 期望：LabVIEW COM / VI Server = PASS
python gen\scripts\batch_run.py run        # 期望：27/27 PASS；产出 gen\verify\batch_<ts>.json
python gen\scripts\golden.py check         # 期望：28 个快照全 clean（若有 diff，先判断是"预期改动"还是"回归"）
python gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"   # 期望：VIBE_VERDICT=PASS
```
全部通过后：把 `batch_<ts>.json` 的 sha256 与 `total/pass` 写进下面的 **S1** 行，并 commit `docs: record S1 baseline`。

## S0.66｜2026-11-04 wave-67：组件 VI 前面板批量生成（M4-a 离线半程）

| 项 | 值 |
|---|---|
| 新增 | `tools/component_fp.py`（读 registry 组件 → 每端子一次 `fp_newkind_chain`：追加类型 + 克隆 donor 控件 + 写回 + 读回；控件名 = 端子名）+ `tests/L0/test_component_fp.py` 6 例 |
| 实测 | `file.write_text`（5 端子）→ **`COMPONENT_FP=PARTIAL ok=3/5`**：`convert eol? (no:F)`/`new file path …`/`character string` 成功；第二个 `Boolean`（`append to file? (new file:F)`）与第二个 `Path`（`file path (dialog if empty)`）失败 |
| 根因 | `tools/type_append_apply.py` 对已存在的 kind 判 `ALREADY_PRESENT` → 同一组件里两个同 kind 端子需要两条"签名相同、Label 不同"的类型条目，而这是否被 LabVIEW 接受**未验证**（D-052） |
| 可用 kind | `Boolean / Cluster / NumInt32 / NumUInt32 / Path / Refnum / String`（按 `chain._donor_for_kind` 实测，不按名字猜） |
| 诚实边界 | 产物不含连接器、不含框图调用节点；R12/E3 已证"文件级补连接器后仍可能不可调用（6503/5574）"→ 本工具只宣称"前面板齐了"，不宣称可加载 |
| 门禁 | `tools\offline_gate.py` 36→**37 步**（新增 `component_fp` 步）；pytest **1284 passed / 2 skipped** |
| 未验证 | ① 重复类型条目是否被 LabVIEW 接受 ② 产物在 LabVIEW 里是否加载不报 5005/6503 ③ 连接器补齐（GUI 模板路线） |

## S0.67｜2026-11-04 wave-70：组件 VI 改走 GUI 工单 + 登记器（D-054/D-055）

| 项 | 值 |
|---|---|
| 真机反证 | `gen\tmp\comp\fwt\file_write_text_fp.vi` 在 LabVIEW 2025 打开 → `严重内部错误 0x1A7102DF: "fpsane.cpp", 行 569`，点确定后 LabVIEW 退出（D-054）→ **文件级造前面板路线暂停**，产物降级为"离线自洽（真机崩溃）" |
| 新增 | `tools/component_workorder.py`（生成 `docs/COMPONENT_GUI_ORDER_zh.md`，19 组件逐页工单，`--check`/`--only`）+ `tools/comp_register.py`（扫 `components/vi/**` → `components/vi_index.json`，MATCH/MISSING/MISMATCH/PARSE_ERROR）+ `tests/L0/test_component_workorder.py` 6 例 |
| 现状 | `comp_register --all` → `COMP_REGISTER=OK match=0 missing=19 mismatch=0`（组件 VI 一个都还没做，如实为 0） |
| 口径 | 登记 ≠ 可用：不写 `verified`/`golden`，`build_gate()` 仍只认 `verified && golden`（D-010/D-018 不放宽） |
| 门禁 | 38→**40 步**（新增 `component_workorder`、`comp_register`）；pytest **1290 passed / 2 skipped** |
| 补记（同日） | `tools/next_action.py` 接 `components/vi_index.json`：队列从“组件缺 4”改成“已登记 0/19（MISSING 19）”，动作给到逐组件“另存 → comp_register --id”，估算按 3 分钟/个（另存不是造）；默认 vi_index 跟随 registry 所在目录，避免测试误读真实仓库 |
| 补记（同日二） | 新增 `tools/fault_lib.py`（10 条故障库：`0x1A7102DF`/fpsane、6503、5574、5005、1390、COM 假死、`BLOCKED_LV` rc=78、`DRIFT`、`REBUILD_FAILED`、`SELF_CLAIMED`），每条都给“症状/原因/对策/**怎么确认**/出处”，`python -X utf8 tools/fault_lib.py 6503` 即查；门禁新增 `fault_lib` 步（40→41 步） |
| 补记（同日三） | 新增 `tools/b_axis_rehearsal.py`：把“LabVIEW System Exec 会拼出的那条命令行”用 `subprocess.run(cmd_string, shell=False)`（与 System Exec 同路径）真跑一遍，再用契约解析——5 个场景全 PASS（add 正常、缺参 MISSING_ARG、**中文+空格路径**、坏 JSON→BAD_JSON、非零退出 rc=3 可观测）；门禁新增 `b_axis` 步（41→42 步） |
| 补记（同日四） | 新增 `tools/status_page.py` → `docs/STATUS_zh.md`（生成物）：把门禁/验收/队列/组件登记汇成一页，含“需要人做的事”与“现在不要做的事”；`--check` 可判漂移（文档里不放 dirty 计数等易变值）；门禁新增 `status_page` 步（42→43 步） |
| 未验证 | 工单里的"另存为"是否保真（连接器/控件名）——需要第一张组件 VI 做出来才能验 |

## S1｜2026-11-04 第一次"可信 27/27"基线（真机 G2，skeleton 实验项红）

| 项 | 值 |
|---|---|
| git commit | `7cb5f17` `docs(handoff): 全量 L0 实测 1392 passed / 752s（慢而非挂死）`（工作树有未提交改动） |
| batch JSON | `gen\verify\batch_20261104_172828.json`，sha256 `1A23964F15BFBF470C5CF22D4E75BE27DF2F44B85710C57B76AA94CC344C8B88`，`total=27 pass=27` |
| golden check | GOLDEN_RESULT=28/28 PASS（跳过无快照 0） |
| 离线门禁 | pytest **1280 passed / 2 skipped**、`COMPILE_CHECK=PASS files=213 fails=0 broken=6`、`GOLDEN 28/28`（真机 G2 之后复跑） |
| 与 S0 的差异 | `0a562d1`→HEAD：466 files changed, 155153 insertions(+), 486 deletions(-)；行为差异需人工 review |
