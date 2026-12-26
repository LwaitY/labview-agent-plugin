# S1 基线记录器（s1_record）结果报告

| 项 | 值 |
|---|---|
| 任务 | task-22：G2 结果 → BASELINES S1 一条命令，离线可测 |
| 日期 | 2026-10-22 |
| 执行 | env-verifier |
| 解释器 | `gen\tmp\.venv\Scripts\python.exe`（3.12.10） |
| 状态 | 工具 + 22 例测试全绿；**真实 g2 目录尚不存在**（首次真机 G2 后才算端到端验证） |
| 纪律 | 未改 `tools\g2_gate.py` / `docs\BASELINES.md` / `docs\DECISIONS.md` / `pyproject.toml`；未联网、未碰 COM/LabVIEW、未 git 写操作 |

## 目录

- [0 目标与结论](#0-目标与结论)
- [1 交付物与验收输出](#1-交付物与验收输出)
- [2 输入契约（summary.json / batch JSON）](#2-输入契约summaryjson--batch-json)
- [3 输出契约（S1 段四行 / PASSBACK）](#3-输出契约s1-段四行--passback)
- [4 退出码与拒写语义](#4-退出码与拒写语义)
- [5 幂等性证明](#5-幂等性证明)
- [6 G2 之后的实际操作序列](#6-g2-之后的实际操作序列)
- [7 未验证项与边界](#7-未验证项与边界)
- [8 复现命令](#8-复现命令)
- [9 文件清单与约束遵守](#9-文件清单与约束遵守)

## 0 目标与结论

原来 G2 跑完后的收尾是手工活：人读 `summary.json` 六步状态 → 找当次 `batch_*.json` → 算 sha256 → 抄进 `docs\BASELINES.md` 的 S1 表格。手抄容易抄错、也容易在"六步没全绿"时手滑记成可信基线。

现在是一条命令：

```powershell
python -X utf8 tools\s1_record.py --latest
```

它做四件事，且**只在证据链完全成立时才写**：

1. 取最新 `gen\verify\g2_<ts>\summary.json`，校验六步（setup / list / batch / golden / vibe / skeleton）**全部 `pass`** 且整体 `exit_code=0`；
2. 解析当次 `batch_*.json`（summary 记录的产物路径 → 目录里最新），算 **sha256（大写）** 与 `total/pass`，并与 summary 的 `BATCH_RESULT=x/y` 契约标记互校；
3. 只替换 `## S1` 段四行的第二个单元格（`git commit` / `batch JSON` / `golden check` / `与 S0 的差异`），其它段字节不动，**重复执行结果字节相同**；
4. 打印恰好 6 行回贴摘要（PASSBACK 精简版）。

结论：**可以**替代手工填写；但"六步全 PASS"这条判定**只证明 G2 门禁自身的契约成立**，不能证明真机行为正确——后者仍需人工看 VI 输出与运行手册（见 §7）。

## 1 交付物与验收输出

| 文件 | 行数 | 说明 |
|---|---|---|
| `tools/s1_record.py` | 566 | 新增：严格校验 + S1 段幂等更新 + `--check`/`--dry-run`/`--json` |
| `tests/L0/test_s1_record.py` | 379 | 新增：22 例（全 PASS 才写、fail/blocked/缺步/rc≠0 拒写、幂等、sha256、CRLF、rc=2 各分支） |
| `docs/review/S1_RECORD_result.md` | 本文件 | 契约 / 退出码 / 幂等证明 / 操作序列 |

### 1.1 测试与静态检查

```text
PS> gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_s1_record.py -q
22 passed in 0.43s

PS> gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest -q
273 passed, 2 skipped in 17.50s          # 基线 251 + 本任务 22；2 skip 仍是 L2 无 LabVIEW

PS> gen\tmp\.venv\Scripts\python.exe -m ruff check tools\s1_record.py tests\L0\test_s1_record.py
All checks passed!

PS> gen\tmp\.venv\Scripts\python.exe -X utf8 tools\compileall_check.py
COMPILE_CHECK=PASS files=127 fails=0 broken=6
```

> **⚠ 全仓 `ruff check .` 当前不绿（31 条，全部在 `tools\workorder.py`，UP032）**——那是另一条并行任务的未跟踪新文件，不在本任务白名单内，我未改动。本任务开始时全仓是 `All checks passed!`；本任务两个文件单独跑 ruff 干净。需由 `tools\workorder.py` 的 owner 修（或加 grandfather）后全仓才恢复绿。

### 1.2 离线端到端演示（用 %TEMP% 下的合成 g2 目录 + BASELINES 副本）

```text
PS> python -X utf8 tools\s1_record.py --gate-dir ...\g2_20261022_200000 --baselines ...\BASELINES.md --dry-run
[S1] gate=...\g2_20261022_200000 batch=...\batch_20261022_200130.json
[S1] 将写入的 S1 段：
| 项 | 值 |
|---|---|
| git commit | `abc1234` `demo` |
| batch JSON | `...\batch_20261022_200130.json`，sha256 `D7BF2E2F5109A72B3BCECA632AF8955BEF5EC5516AB2388DBF5D540CC504EAC4`，`total=27 pass=27` |
| golden check | GOLDEN_RESULT=28/28 PASS（跳过无快照 0） |
| 与 S0 的差异 | 无行为差异（demo） |
S1_RECORD=DRY-RUN
```

```text
PS> python -X utf8 tools\s1_record.py --gate-dir ... --baselines ...\BASELINES.md --check
S1_CHECK=PASS gate=... batch=... changed=True
S1_CHECK_ROWS sha256=D7BF2E...EAC4 total=27 pass=27
```

```text
PS> python -X utf8 tools\s1_record.py --gate-dir ... --baselines ...\BASELINES.md
S1_RECORD=PASS
- git: abc1234 demo
- batch: ...\batch_20261022_200130.json
- sha256: D7BF2E2F5109A72B3BCECA632AF8955BEF5EC5516AB2388DBF5D540CC504EAC4
- total/pass: 27/27
- golden: GOLDEN_RESULT=28/28 PASS（跳过无快照 0）
S1_FILE=...\BASELINES.md changed=True
```

（真实仓库里 batch 在 `gen\verify\` 内，路径会写成相对形式 `gen\verify\batch_<ts>.json`，与现有 S0 行风格一致。）

### 1.3 拒写与契约错误实测

```text
# 某一步 fail（batch: fail + exit_code=1）
S1_RECORD=REJECT gate=...\g2_20261022_210000（六步未全 PASS，拒绝写 S1）
未完成项：
  - batch: fail（未出现契约标记 BATCH_RESULT=27/27）
  - 整体 exit_code=1（期望 0）
rc=3

# 六步里缺 skeleton（例如用了 --no-skeleton / --only）
S1_RECORD=REJECT ...
未完成项：
  - skeleton: missing（summary 里没有这一步，是否用了 --no-skeleton/--only？）
rc=3

# summary 标记 27/27 但给的 batch JSON 是 26/27
[S1][ERROR] summary 与 batch JSON 不一致：summary 标记 27/27 vs batch JSON 26/27（...\batch_short.json）
S1_RECORD=ERROR rc=2

# 当前仓库还没有任何 g2_<ts> 目录（真机尚未跑）
[S1][ERROR] D:\labviewAI\gen\verify 下没有任何 g2_<时间戳> 目录（先跑 g2.bat）
S1_RECORD=ERROR rc=2
```

## 2 输入契约（summary.json / batch JSON）

### 2.1 `gen\verify\g2_<ts>\summary.json`（由 `tools\g2_gate.py` 产出）

必需顶层字段（缺 → rc=2）：`host`（对象）、`steps`（数组）、`exit_code`（整数）。
每个 step 必需：`key`（字符串）、`status`（字符串）；其余 `title/rc/marker/reason/log_path/artifacts` 可选。

六步必须**全部存在**且 `status == "pass"`：

| key | 来源步骤 | 为什么不可缺 |
|---|---|---|
| `setup` | 环境自检（COM / VI Server） | 证明宿主 LabVIEW + ActiveX 可用 |
| `list` | 用例清单冒烟 | 证明 27 条用例都在 |
| `batch` | 全量回归 27/27 | 核心可信绿，且是 batch JSON 的来源 |
| `golden` | 语义块 sha256 快照比对 | 证明"没有意外改动" |
| `vibe` | 端到端一句话链路 | 证明整链能跑 |
| `skeleton` | M3-a1 骨架连接器实验 | G2 默认步骤（`g2_gate._steps(include_skeleton=True)`）；缺它说明证据不完整 |

附加校验：`summary.exit_code` 必须为 **0**（六步全 PASS 时 g2_gate 才会返回 0）；`steps` 里出现未知 key 不报错（向前兼容）。

### 2.2 `batch_*.json`（由 `gen\scripts\batch_run.py` 产出）

必需字段：`total`（正整数）、`pass`（0..total 的整数）；缺任一 → rc=2。`time` 可选（仅记录）。
写入 S1 时要求 `pass == total`（全绿），否则拒写 rc=3。

解析优先级：`--batch` 显式路径 → summary 的 `batch` 步骤 `artifacts`/`marker` 里出现的 `batch_<ts>.json`（且文件存在）→ `gen\verify\` 下文件名时间戳最新的 `batch_*.json`。

## 3 输出契约（S1 段四行 / PASSBACK）

### 3.1 S1 段四行

| 行标签 | 写入内容（示例） |
|---|---|
| `git commit` | `` `abc1234` `subject` ``（工作树脏时追加"（工作树有未提交改动）"；可用 `--git-commit/--git-subject/--git-clean/--git-dirty` 覆盖） |
| `batch JSON` | `` `gen\verify\batch_<ts>.json`，sha256 `<64 位大写 HEX>`，`total=27 pass=27` `` |
| `golden check` | golden 步骤的契约标记原文，如 `GOLDEN_RESULT=28/28 PASS（跳过无快照 0）` |
| `与 S0 的差异` | 默认取 `git diff --shortstat 0a562d1..HEAD` + "行为差异需人工 review"；可用 `--s0-note` 覆盖 |

写入规则：

- 用 `^## S1\b` 定位段、下一个 `^## ` 作为段尾；四行标签必须都在，否则 **rc=2 不猜**；
- 只替换四行的第二个单元格，段外（S0/S0.5…/门禁 G2 段）**字节不动**；
- 保持原文件的换行风格（LF 文件写 LF、CRLF 文件写 CRLF）、保持末尾换行、UTF-8 无 BOM；
- 若新内容与旧内容相同 → 不落盘，`changed=False`（幂等）。

### 3.2 PASSBACK（恰好 6 行）

```text
S1_RECORD=PASS
- git: <sha> <subject>
- batch: <相对路径>
- sha256: <大写 HEX>
- total/pass: 27/27
- golden: <契约标记>
```

第 7 行起是 `S1_FILE=... changed=...`（不属于回贴区）。`--json` 时会再打一行机器可读 JSON。

## 4 退出码与拒写语义

| 码 | 含义 | 触发条件 |
|---|---|---|
| **0** | 已写 / 校验通过 | 六步全 PASS + batch 全绿 + S1 段结构完好（`--check`/`--dry-run` 也算 0） |
| **2** | 输入或契约错误 | summary/batch 文件不存在、JSON 坏、缺 `host`/`steps`/`exit_code`、step 缺 `key`/`status`、batch 缺 `total`/`pass`、summary 标记与 batch 不一致、BASELINES 无 `## S1` 段或四行标签缺失、文件非 UTF-8 |
| **3** | 门禁未全绿（**拒写**） | 任一 step `blocked`/`fail`/`error`/`skip`、六步中缺某一步、整体 `exit_code≠0`、batch `pass≠total` |

`blocked` 永远不会被折算成通过：LabVIEW 不在场时 g2_gate 记 `blocked`，这里 rc=3 拒写——与 DECISIONS D-010 "未验证 ≠ 通过" 一致。

## 5 幂等性证明

同一输入连续执行两次（测试 `test_idempotent_second_run_same_bytes` + 演示实测）：

```text
第一次：S1_FILE=...\BASELINES.md changed=True   → sha256 356F0C1869CE69B0B18783A9E94191DC767D92B07A810AD84D93471164513716
第二次：S1_FILE=...\BASELINES.md changed=False  → sha256 356F0C1869CE69B0B18783A9E94191DC767D92B07A810AD84D93471164513716
```

幂等成立的两个原因：

1. 四行内容全部由**输入**决定（summary/batch 文件内容、git sha、s0 统计），不含时间戳——同一份 G2 证据重跑得到同样文本；
2. 写入是"按行替换单元格"而不是"拼整段"，重复替换同一值不改变字节。

## 6 G2 之后的实际操作序列

```powershell
# 0) 前置：LabVIEW 2025（32 位）已打开 + 勾选 ActiveX（否则六步会 blocked）
cd D:\labviewAI

# 1) 一键跑完 G2 六步（产物在 gen\verify\g2_<ts>\）
.\g2.bat

# 2) 先看要写什么（不落盘；同时暴露证据链问题）
python -X utf8 tools\s1_record.py --latest --dry-run

# 3) 真写（六步全 PASS 才成功；否则 rc=3 并列出未完成项）
python -X utf8 tools\s1_record.py --latest

# 4) 人工 review：确认 diff 只有 S1 段四行变化
git diff docs\BASELINES.md

# 5) commit（沿用 runbook 的提交信息）
git add docs\BASELINES.md
git commit -m "docs: record S1 baseline"
```

说明：

- 第 3 步写入的 `git commit` 单元格记录的是**当前 HEAD**（即"被验证的代码状态"），不含随后这次 doc commit；若希望指向别处用 `--git-commit`。
- 想跳过写操作、只查证据链是否成立：`python -X utf8 tools\s1_record.py --latest --check`（rc=0/2/3）。
- 证据不全时**不要**用 `--git-*`/`--s0-note` 掩盖——它们只影响展示字段，不改变六步判定。

## 7 未验证项与边界

| 项 | 状态 |
|---|---|
| 真实的 `g2_<ts>/summary.json`（本机尚无，`gen\verify` 下没有 g2 目录） | **未验证**：首次真机 G2 后跑一次 `--latest --dry-run` 即端到端验证 |
| `golden` 步骤的实际标记格式 | 只按 `tools\g2_gate.py` 的 `GOLDEN_RESULT=%d/%d PASS（跳过无快照 %d）` 契约实现；真实跑出后建议核对一次 |
| 工作树脏标记 | 依赖 `git status --porcelain`；本仓库多任务并行时几乎恒脏，所以 S1 行会带"有未提交改动"提示（这是事实，不是缺陷） |
| `docs\BASELINES.md` 真实写入 | 按纪律**只读**；本任务全部写入验证都在 `%TEMP%` 副本与 pytest `scratch` 副本上完成 |
| 全仓 `ruff check .` | 当前因 `tools\workorder.py`（他人并行任务）31 条 UP032 不绿，本任务文件干净（见 §1.1） |

## 8 复现命令

```text
# 单文件测试 / 全仓测试
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_s1_record.py -q
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest -q

# 静态检查（本任务两个文件）
gen\tmp\.venv\Scripts\python.exe -m ruff check tools\s1_record.py tests\L0\test_s1_record.py

# 契约自检（不写文件；需要一份 g2 目录）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\s1_record.py --latest --check

# 干跑（打印将写入的 S1 行）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\s1_record.py --latest --dry-run
```

## 9 文件清单与约束遵守

| 文件 | 行数 | UTF-8 无 BOM | CR=0 |
|---|---|---|---|
| `tools/s1_record.py` | 566 | ✓ | ✓ |
| `tests/L0/test_s1_record.py` | 379 | ✓ | ✓ |
| `docs/review/S1_RECORD_result.md` | 本文件 | ✓ | ✓ |

约束遵守：

- 只新增白名单内 3 个文件；`tools\g2_gate.py`、`docs\BASELINES.md`、`docs\DECISIONS.md`、`pyproject.toml` **未改**（`git status` 里这三个文件不是我的改动）；
- 只用 `gen\tmp\.venv\Scripts\python.exe`；未联网、未碰 COM/VBS/LabVIEW、未执行 `git add/commit`；
- 测试用 `scratch` fixture 而非 `tmp_path`：`tests\conftest.py:5-7` 明确禁止 `tmp_path`（本机 DSH 沙箱下 `tempfile.mkdtemp()` 目录不可写，实测 `PermissionError: [Errno 13] Permission denied`）——任务描述里的"tmp_path 复制片段"按仓库既有约定实现为"scratch 副本"，隔离性等价。
