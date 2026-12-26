# task-33 G2 预检器（preflight）结果报告

> 日期：2026-10-22　执行者：env-verifier　任务：task-33（revision 2）
> 目标：一条命令回答 G2 当天三件事——**①现在能不能跑（缺什么）②跑了会得到什么 ③红了先看哪一条**。
> 纪律：零 COM、绝不启动 LabVIEW、不联网、不跑 VBS/生成器、纯只读探测。

## 目录

- [0. 结论摘要](#0-结论摘要)
- [1. 交付物与验收命令](#1-交付物与验收命令)
- [2. 预检语义：四状态与 unknown 策略](#2-预检语义四状态与-unknown-策略)
- [3. 十一项前置检查（本机实测）](#3-十一项前置检查本机实测)
- [4. G2 六步预演（不执行，只预告）](#4-g2-六步预演不执行只预告)
- [5. 退出码与 JSON 契约](#5-退出码与-json-契约)
- [6. 测试覆盖（29 例）](#6-测试覆盖29-例)
- [7. 与既有工具的边界](#7-与既有工具的边界)
- [8. 未验证项](#8-未验证项)
- [9. 复现命令](#9-复现命令)
- [10. 偏差与说明](#10-偏差与说明)

## 0. 结论摘要

1. `python -X utf8 tools\preflight.py` 在本机（LabVIEW 未开）实测输出 **`PREFLIGHT=BLOCKED (exit=3)`**，
   `pass=6 warn=4 block=1 unknown=0`，唯一阻塞项 `labview_running`（正是 G2 当天要人工解决的那一步）。
2. **unknown 单列、绝不算通过**：`verdict=PASS` 只在「0 个 block 且 0 个 unknown」时成立；探测失败一律走 unknown 并让整体 BLOCKED。
3. **32 位 VISA 缺失是已知缺口而非阻塞**：`visa32` 为 `warn` + `known_gaps=['visa32']`，verdict 仍可为 PASS，并给出"A 轴先用 TCP 直连假仪器"的具体建议（不阻塞 G2 六步，六步不依赖 VISA）。
4. 六步预演**不复制判定逻辑**：`load_g2_steps()` 直接 `import g2_gate` 复用其 `_steps()`，测试逐项比对 argv / ok_re / expected_marker / required，防止两份定义漂移。
5. 零 COM 已验证：LabVIEW 运行态由 `tasklist` 探测，沙箱里 `tasklist` 被拒（Access denied）时自动降级到 ctypes Toolhelp32 快照，仍给出确定结论（`method=toolhelp32`），全程不启动、不连接 LabVIEW。
6. 本机环境另一个现实：`components\samples.json` 已有 2 条采样但 `verified_at` 全为 null → `samples=warn`；registry 14 组件全 `verified:false` → `registry=warn`。两者都不阻塞 G2，但会把"可验证范围"如实标出来。

## 1. 交付物与验收命令

| 交付物 | 行数 | 说明 |
|---|---|---|
| `tools\preflight.py` | 1098 | 预检器：11 项探测 + 六步预演 + 人读/JSON 双输出 |
| `tests\L0\test_preflight.py` | 477 | 29 例，纯注入式（monkeypatch 探测函数），无需 LabVIEW |
| `docs\G2_DAY_CHECKLIST_zh.md` | 111 | 当天操作单：节奏表、六步表、失败决策树、红线 |
| `docs\review\PREFLIGHT_result.md` | 本文件 | 结论与证据 |

验收（全部实测，命令在仓库根、解释器 `gen\tmp\.venv\Scripts\python.exe`）：

```text
> python -X utf8 tools\preflight.py
PREFLIGHT 2026-10-22T21:19:32+08:00  repo=D:\labviewAI  head=1ee5ca1  labview=False
汇总: pass=6 warn=4 block=1 unknown=0
...
PREFLIGHT=BLOCKED (exit=3)          # rc=3

> python -X utf8 tools\preflight.py --json --out %TEMP%\preflight_now.json
# rc=3，verdict=BLOCKED，summary={"pass":6,"warn":4,"block":1,"unknown":0}

> python -X utf8 -m ruff check tools\preflight.py tests\L0\test_preflight.py
All checks passed!

> python -X utf8 -m pytest tests\L0\test_preflight.py -q
29 passed in 2.94s
```

GBK 控制台（`chcp 936`）复跑：**rc=3、无 Traceback、无 UnicodeEncodeError**；
此时 `console_cp` 由 pass 变 warn（`warn=5`），advice 提示用 `g2.bat` 或 `chcp 65001`——即预检器自己也能在当天最糟的控制台上给出可用输出。

全仓与并发态实测（2026-10-22 21:2x）：

```text
> python -X utf8 -m ruff check .
All checks passed!                                  # 全仓 0 条

> python -X utf8 -m pytest tests\L0\test_preflight.py -q
29 passed in 3.20s                                  # 本任务文件

> python -X utf8 -m pytest -q
1 failed, 599 passed, 2 skipped, 2 errors in 178.77s
# 红点全部在他人并行文件 tests\L0\test_subvi_nt_term_audit.py
#   （NameError: name 'io' is not defined / PermissionError），与 preflight 无关
```

## 2. 预检语义：四状态与 unknown 策略

| 状态 | 含义 | 对 verdict 的影响 |
|---|---|---|
| `pass` | 已检查且满足 | 无 |
| `warn` | 已检查、不满足但**不阻塞本次 G2**（或缺 `verified_at` 这类元数据） | 无（但会进 `warnings`，并出现在"下一步"里） |
| `block` | 已检查、确定会挡住 G2 | `verdict=BLOCKED`，`exit=3` |
| `unknown` | **无法检查**（文件缺失/工具不可用/探测抛错） | `verdict=BLOCKED`，`exit=3`，并单列在 `unknowns` |

设计要点（语言纪律）：

- `unknown` 不是 `pass`，也不是 `warn`：它意味着"我不知道"，因此整体不能报 PASS，避免"没检查=通过"。
- 阻塞项与未知项分两个列表输出（`blockers` / `unknowns`），下一步建议分三组：`[必须]`（阻塞）、`[待确认]`（未知）、`[已知缺口]`（可接受的 warn）。
- 已知缺口（`known_gaps`）显式建模：当前仅 `visa32` 一项，含成因（只装了 64 位 VISA）、影响面（`visa.*` 组件暂不可用）、绕行方案（A 轴 TCP 直连假仪器）。

## 3. 十一项前置检查（本机实测）

| # | id | 检查内容 | 判定 | 本机实测 | 红/黄时先做什么 |
|---|---|---|---|---|---|
| 1 | `python` | 解释器版本 ≥3.10 | block | pass（3.12.10 64-bit） | 用 venv 里的解释器 |
| 2 | `venv` | `gen\tmp\.venv\Scripts\python.exe` 可跑且 `import pytest` 成功 | block | pass（pytest 9.1.1） | 重建 venv（见简报） |
| 3 | `labview_install` | LabVIEW 2025 32 位 exe 存在 + 文件版本 | block | pass（25.1.0.4000，PE=x86） | 检查安装路径/版本 |
| 4 | `labview_running` | `tasklist`→Toolhelp32 双级探测进程 | block | **block（未运行）** | 开 LabVIEW + 勾 ActiveX（操作单 §3） |
| 5 | `visa32` | `SysWOW64\visa32.dll`、IVI Bin32 是否存在 + PE | warn/known_gap | warn（SysWOW64 缺失；System32 为 x64） | 不修；A 轴先用 TCP |
| 6 | `cscript` | `SysWOW64\cscript.exe` 存在 | block | pass（134144 B） | 检查系统目录 |
| 7 | `console_cp` | 控制台代码页是否 936（GBK 崩溃风险） | warn | pass（65001）/936 时 warn | 用 `g2.bat` 或 `chcp 65001` |
| 8 | `git` | 工作树是否 dirty（影响 golden 归因） | block（tracked）/warn（untracked） | warn（有未跟踪文件） | 让 Lead 先提交再开跑 |
| 9 | `samples` | `components\samples.json` 是否存在、是否有 `verified_at` | unknown（缺）/warn（未验证） | warn（2 条、0 条已验） | 按操作单 §6 补采样与时间 |
| 10 | `registry` | 14 个组件里 `verified:true` 的数量 | warn | warn（0/14） | 说明"组件仍为声明态"，不阻塞六步 |
| 11 | `artifacts` | golden 快照数 vs 期望 28；是否有旧 `g2_*` 目录 | block（不足）/warn（旧目录） | pass（28 个，无旧目录） | 补齐快照；旧目录仅提示 |

> 判定口径："G2 六步能不能跑"看 1/2/3/4/6/8/11；"跑了有没有意义"看 5/9/10 —— 前者阻塞、后者降级为 warn，避免把 `visa.*` 这类"G2 之外的能力缺口"误当门禁红灯。

## 4. G2 六步预演（不执行，只预告）

`load_g2_steps()` 复用 `tools\g2_gate.py:_steps()`，每步补 `expectation`（离线可判定 / 需要 LabVIEW）与 `first_look`（红了先看哪条日志/字段）：

| key | 命令 | 期望标记 | 需要 LabVIEW | 无 LabVIEW 时的预期 |
|---|---|---|---|---|
| `setup` | `setup_check.py` | `RESULT=PASS` | 是 | `RESULT=FAIL`（LabVIEW COM / VI Server） |
| `list` | `batch_run.py list` | 27 行 / `rc=0` | 否 | pass（纯 Python） |
| `batch` | `batch_run.py run` | `BATCH_RESULT=27/27` | 是 | blocked / 红（生成阶段要 COM） |
| `golden` | `golden.py check` | `GOLDEN_RESULT=28/28 PASS` | 否 | pass（读快照） |
| `vibe` | `vibe.py run --req "算一下 (7+3)*(7-3)"` | `VIBE_VERDICT=PASS` | 是 | blocked / 红 |
| `skeleton` | `exp_skeleton_connector.py --with-lv --json` | 非 `BLOCKED` | 是（`required=False`） | `rc=78` blocked（**不是失败**） |

每个 step 的 JSON 字段：`key/title/argv/command/ok_re/expect_rc/required/timeout_s/expected_marker/note/needs_labview/log_path/out_dir/expectation/first_look`；
`log_path` 与 `g2_gate` 的产物布局一致（`gen/verify/g2_<ts>/<key>.log`），因此预演输出可以直接当"当天会产出什么"的清单。

## 5. 退出码与 JSON 契约

| 退出码 | 含义 |
|---|---|
| `0` | 可跑（无 block、无 unknown；可以有 warn/known_gaps） |
| `3` | 有阻塞或未知（当天需先处理） |
| `2` | 用法错误（未知参数、`--root` 不存在） |

JSON（`schema="preflight/1"`）顶层键：

```text
tool, schema, generated_at, repo, python, git_head, labview_running, labview_probe,
summary{pass,warn,block,unknown}, checks[], blockers[], warnings[], unknowns[],
known_gaps[], steps[], verdict, exit_code, next_actions[]
```

- `checks[]` 每项：`id/group/title/status/detail/advice/evidence`（`evidence` 是探测原始数据，便于事后复核）。
- `verdict` 仅 `PASS|BLOCKED`；`exit_code` 与进程退出码恒等（有用例断言）。
- `--out` 落盘 UTF-8 **无 BOM**、行尾 `LF`（有用例断言）；`--no-steps` 时 `steps=[]` 且人读输出不出现"G2 六步预演"。

## 6. 测试覆盖（29 例）

全部离线、纯注入（无需 LabVIEW、无 COM）：

| 组 | 例数 | 覆盖点 |
|---|---|---|
| 全绿 | 1 | 11 项全 pass → `PASS`、`summary.pass==11` |
| 阻塞判定 | 6 | 无 LabVIEW、未安装 LV、venv 缺、python 过旧、cscript 缺、golden 27/28 |
| unknown 语义 | 3 | 探测抛错→unknown 且 BLOCKED；samples 缺→unknown+「未检查 ≠ 通过」；git 不可用→unknown |
| warn 语义 | 5 | untracked→warn 且 PASS；samples 无 `verified_at`→warn 且 PASS；registry 0 verified→warn 且 PASS；visa 缺→warn+`known_gaps` 且 **PASS**；GBK 936→warn 且 PASS |
| 六步预演 | 1 | 键名/命令/ok_re/marker 与 `g2_gate._steps` 逐项一致；无 LV 时各步预期；skeleton `required=False`、`first_look` 含 rc=78 |
| 输出契约 | 6 | `render_text` 含 verdict/建议/六步；`--json --out` 无 BOM 无 CRLF、键齐、exit_code==rc；`--no-steps`；未知参数/坏 `--root`→SystemExit 2 |
| 真实探测抽样 | 7 | `probe_git` head 与 git 一致、`probe_artifacts` 期望 28、samples/registry 类型、`probe_visa` PE、`probe_labview_running` 不抛 |

实测：`29 passed in 2.94s`，`ruff check` 干净。

## 7. 与既有工具的边界

| 工具 | 何时用 | 是否碰 COM/LabVIEW | 谁改它 |
|---|---|---|---|
| `tools\preflight.py`（本任务） | **G2 之前**：能不能跑/会得到什么/红了看哪 | 零 COM、不启动、不执行六步 | 本任务 |
| `tools\g2_gate.py` | G2 当天：真跑六步并出 PASSBACK | 是（子进程跑生成器 + COM） | 只读复用 `_steps` |
| `tools\offline_gate.py` | 每次提交前：离线门禁（lint/测试/compileall/golden） | 否 | 未改 |
| `tools\s1_record.py` | 六步全 pass 之后：回填 S1 基线 | 否（只读证据） | 未改 |

顺序：`preflight`（今天）→ `g2.bat`（开 LV 后）→ `s1_record`（全 pass 后）。三者用同一套"契约标记"判定，不互相信任对方的退出码。

## 8. 未验证项

1. **真实 LabVIEW 运行态**：本机 LabVIEW 未启动，`labview_running=block` 路径被真实触发；`[PASS]` 分支只有注入式测试覆盖。
2. **真跑六步**：预演只取 `g2_gate` 定义，未执行（任务纪律禁止）。"预演与实际一致"缺少一次真实 G2 证据。
3. **samples.json 的 sources**：现有 2 条是 synthetic（他人并行产出），非 G2 采样；预检只按 `verified_at` 计数，不判断来源可信度。
4. **非默认控制台**：只验证了 PowerShell 与 `chcp 936`；Windows Terminal/ConEmu 等未测。
5. **权限更严的宿主**：本机 `tasklist` 已 Access denied 并成功降级；若 Toolhelp32 也被拒，则 `labview_running` 会转 unknown（代码路径存在，未在真机上复现该最坏情形）。

## 9. 复现命令

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"

# 人读
& $py -X utf8 tools\preflight.py

# 机读（给 Lead/CI）
& $py -X utf8 tools\preflight.py --json --out gen\tmp\preflight.json

# 只跑前置检查，不要六步预演
& $py -X utf8 tools\preflight.py --no-steps

# 自测（29 例，离线）
& $py -X utf8 -m pytest tests\L0\test_preflight.py -q
& $py -X utf8 -m ruff check tools\preflight.py tests\L0\test_preflight.py

# GBK 控制台复现（应 rc=3、无 Traceback）
cmd /v:on /c "chcp 936 >nul & `"$py`" -X utf8 tools\preflight.py & echo rc=!ERRORLEVEL!"
```

## 10. 偏差与说明

1. **`tasklist` 在沙箱被拒**：`tasklist /FI "IMAGENAME eq LabVIEW.exe"` 返回 `ERROR: Access denied`，因此未把它当唯一探测手段；加了 ctypes `CreateToolhelp32Snapshot(2,0)` 二级探测，并在输出里标注 `method`（`tasklist` / `toolhelp32` / 都失败→unknown）。这正是"不许把没检查算通过"的落地。
2. **`visa32` 定为 warn + known_gap**：任务方明确 32 位 VISA 缺失是已知阻塞项但不阻塞 G2 六步，因此没有让它把 verdict 拖成 BLOCKED，而是单列提示 + 给出绕行方案。
3. **`components\samples.json` 是并行任务产物**：我到来时它已存在（2 条 synthetic 采样）。预检只做只读计数，未修改该文件；字段名以它的现有结构为准（`signature/pattern/conId/con_num/term_order/sample_vi/source/verified_at/lv_version`）。
4. **未改任何既有工具**：`g2_gate.py` 只被 import 复用；`s1_record.py`/`offline_gate.py`/`g2.bat`/`BASELINES.md`/`DECISIONS.md`/`SESSION_PLAN_zh.md` 未动；未联网、未跑 COM/VBS、未做 git 操作。
5. **操作单与报告分离**：`docs\G2_DAY_CHECKLIST_zh.md` 只写当天动作与失败处置（111 行），不复述原理；本报告承担"为什么这样判"。
6. **全仓 pytest 红点归属**：`tests\L0\test_subvi_nt_term_audit.py`（他人未跟踪的并行产出，NameError/PermissionError）让全仓 `pytest -q` 非全绿；本任务两份文件独立跑绿（29 passed）且全仓 `ruff check .` 干净，未触碰该文件。
