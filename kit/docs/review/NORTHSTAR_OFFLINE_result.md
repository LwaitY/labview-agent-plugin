# North Star 离线验收 Kit 结果报告

| 项 | 值 |
|---|---|
| 任务 | task-19（North Star 离线验收：参考实现 + CSV 契约 + 对照器） |
| 日期 | 2026-10-22 |
| 执行 | env-verifier（teammate） |
| 解释器 | `gen\tmp\.venv\Scripts\python.exe`（3.12.10，pytest/ruff 已装） |
| 状态 | **离线部分完成**：ref / compare / selftest 三件套 + 22 个 L0 测试全绿；VI 生成、LabVIEW 侧 CSV、真机读数均未验证 |
| 纪律 | 未联网、未装包、未跑 COM/LabVIEW、未改 `tools\instr\*` / `components\` / `gen\scripts\*` |

## 目录

- [0 目标与结论（TL;DR）](#0-目标与结论tldr)
- [1 交付物与验收命令](#1-交付物与验收命令)
- [2 CSV 契约（LabVIEW 侧必须按此导出）](#2-csv-契约labview-侧必须按此导出)
- [3 统计口径（写死，勿改）](#3-统计口径写死勿改)
- [4 参考实现为什么与假仪器一致](#4-参考实现为什么与假仪器一致)
- [5 compare 的判定语义、差异消息与退出码](#5-compare-的判定语义差异消息与退出码)
- [6 与 LabVIEW 侧对齐风险](#6-与-labview-侧对齐风险)
- [7 G2 之后测 VI 的一条命令](#7-g2-之后测-vi-的一条命令)
- [8 哪些必须真机/必须 LabVIEW](#8-哪些必须真机必须-labview)
- [9 复现命令清单](#9-复现命令清单)
- [10 文件清单与约束遵守](#10-文件清单与约束遵守)

## 0 目标与结论（TL;DR）

North Star 演示（`docs\MASTER_PLAN_v2_zh.md` §0）：**连 SCPI 仪器读 N 次电压 → 算 mean/std → 写 CSV → 返回错误码**。本任务把"期望值"和"判据"两侧都做出来，让 G2 之后测 VI 有客观判据，而不是人眼看图。

1. **参考值可离线生成**：`tools\northstar\ref.py --n 10 --seed 42` → 10 个读数 + `mean=2.602675`、`std=1.2735699008888361`（seed 42、random 场景、样本标准差 n-1）。
2. **判据可机器执行**：`tools\northstar\compare.py --csv obs.csv --expect ref.json --tol 1e-9` 校验表头/行数/逐行读数/mean/std/错误码，失败时给"第几行、期望、实际、Δ"；退出码 `0/1/2/78`（78 = 观测缺失，blocked）。
3. **一条命令自证**：`python -X utf8 tools\northstar_cli.py selftest` → `NORTHSTAR_SELFTEST=PASS 17/17`（起假仪器、挑空闲端口、读 10 次、写 CSV、对照通过，再验 6 类负例）。
4. **测试全绿**：`pytest tests\L0\test_northstar_ref.py -q` → **22 passed**；全仓 L0 **220 passed**；`ruff check` **All checks passed**；`compileall_check` → `files=118 fails=0 broken=6`（broken 仍是既有 6 个坏 vbs，无新增）。
5. **关键口径**：`std` 用**样本标准差（n-1）**，写死为 `std_ddof = 1`，与 LabVIEW 的 *Sample Standard Deviation* 一致；`mean = Σx/n`；读数按仪器应答的原始十进制字符串解析成 DBL，不做四舍五入。
6. **必须真机的部分**（无法离线替代）：VI 生成/运行、LabVIEW 写 CSV 这一动作、真实仪器的 SCPI 应答与终止符行为；本 Kit 只能验证"判定逻辑"与"离线替身链路"。

## 1 交付物与验收命令

| 文件 | 行数 | 说明 |
|---|---|---|
| `tools/northstar/__init__.py` | 15 | 包入口（`__all__ = ["compare", "ref"]`） |
| `tools/northstar/ref.py` | 316 | 参考实现：假仪器取读数 + 独立统计（样本标准差）→ 参考 JSON |
| `tools/northstar/compare.py` | 397 | 对照器：CSV 契约校验 + 逐项比对 + 人读差异 + 退出码 0/1/2/78 |
| `tools/northstar_cli.py` | 285 | 聚合入口：`ref` / `compare` / `selftest` |
| `tests/L0/test_northstar_ref.py` | 265 | 22 个 L0 测试（统计口径、契约、5 类差异、selftest） |
| `docs/review/NORTHSTAR_OFFLINE_result.md` | 本文件 | 契约 / 口径 / 对齐风险 / G2 命令 |

### 1.1 验收实测输出

```text
PS> gen\tmp\.venv\Scripts\python.exe -X utf8 tools\northstar_cli.py selftest
[PASS] sim_server 起在空闲端口
[PASS] identity 正确
[PASS] 读到 10 个读数
[PASS] 查询计数与读数一致
[PASS] 参考 readings 与应答一致
[PASS] mean 独立复算一致
[PASS] std 用样本标准差 n-1
[PASS] std 不是总体标准差 n（口径已区分）
[PASS] 参考 JSON 可回读
[PASS] CSV 表头/行数符合契约
[PASS] compare 通过（tol 内）
[PASS] 负例：值偏移被抓到
[PASS] 负例：少行被抓到且提示读行号
[PASS] 负例：表头错被抓到
[PASS] 负例：观测缺失 → 退出码 78
[PASS] 负例：非 UTF-8 CSV 被拒且有提示
[PASS] CLI compare 退出码 0
NORTHSTAR_SELFTEST=PASS 17/17
```

```text
PS> gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_northstar_ref.py -q
22 passed in 0.30s

PS> gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0 -q
220 passed in 5.75s

PS> gen\tmp\.venv\Scripts\ruff.exe check tools\northstar tools\northstar_cli.py tests\L0\test_northstar_ref.py
All checks passed!

PS> gen\tmp\.venv\Scripts\python.exe -X utf8 tools\compileall_check.py
COMPILE_CHECK=PASS files=118 fails=0 broken=6 (0.6s)
```

## 2 CSV 契约（LabVIEW 侧必须按此导出）

| 项 | 规定 | 说明 |
|---|---|---|
| 文件名 | 任意（`--csv` 指定） | 建议 `gen\out\northstar_obs.csv` |
| 编码 | **UTF-8，可带 BOM** | 不要用 GBK/系统 ANSI；compare 检测到非 UTF-8 会明确报错 |
| 分隔符 | **半角逗号 `,`** | 不跟随系统区域设置（不要用分号/制表符） |
| 行尾 | **LF 或 CRLF 均可** | LabVIEW 默认 CRLF，compare 已兼容 |
| 表头 | **恰好 `reading,value`**（小写、无空格） | 大小写/列名不符 → 差异 `header` |
| 列数 | 恰好 2 列 | 多列 → 差异 `columns` |
| `reading` | 1 起始的连续整数（第 1 行 = 1） | 与读 N 次的序号对应，乱序 → 差异 `reading_index` |
| `value` | 十进制浮点，**建议 ≥9 位有效数字** | 例：`3.557710000` 或 `%.12g`；精度不足会撞 tol |
| 行数 | = N（参考 JSON 的 `n`），允许末尾一个换行 | 少行/多行都给"缺第几行/多第几行" |
| 额外行 | **不允许**（不写 summary/空行） | 统计量由 compare 自己重算 |

示例（CRLF、2 位小数仅为示意，正式请用足精度）：

```csv
reading,value
1,3.55771
2,1.10004
3,2.10012
```

## 3 统计口径（写死，勿改）

```text
n     = len(readings)
mean  = Σx / n
std   = sqrt( Σ(x - mean)² / (n - 1) )      # 样本标准差，ddof = 1
n = 1 → std = 0.0
min/max = 序列最值
```

- **为什么是 n-1**：LabVIEW 的 *Sample Standard Deviation*（样本标准差）就是 n-1 分母；仪器/工程报表的习惯口径也是样本标准差。总体标准差（n 分母）会系统性偏小，在 n=10 时差约 5%，足以让 1e-9 的 tol 直接失败。
- **实现细节**：`ref.py` 用 `math.fsum` 做两趟求和（先 mean 再平方差），避免大数相消；`compare.py` 用普通求和重算（数值路径略有不同，但 1e-9 的 tol 下两者差 ≪ tol）。
- **单位**：不做单位换算（读数按仪器原值），`std_ddof` 字段显式写进参考 JSON，防止将来有人手改成 n 分母。
- **不做四舍五入**：内部一律 `float`（IEEE-754 双精度）；只在写 CSV 时由 VI 侧决定格式。

## 4 参考实现为什么与假仪器一致

`tools\northstar\ref.py` 不重写仪器逻辑，而是**直接复用** `tools\instr\sim_server.py`：

```text
SimServer(port=0, config=sim_server.SimConfig(...))   # 复用应答脚本/算法
LineClient(server.host, server.port).query(":MEAS:VOLT:DC?")   # 复用行协议客户端
→ ref.build_reference(raw) → 独立统计 → ref.json
```

只有统计量是**另写一份**（不 import `tools.instr.scpi.summary`），用来交叉验证：selftest 里同时检查 `mean` 与手算一致、`std` 等于 n-1 公式、且不等于总体标准差。

场景（`--scenario`）：

| 场景 | 读数 | 用途 |
|---|---|---|
| `random`（默认，`--seed 42`） | `Random(seed).uniform(low, high)`，仪器端 `%g` 格式化 | 模拟"真实测量抖动"，可复现 |
| `increment` | `start + step·k`（默认 1.0→5.0 均分） | 读数可手算，适合教学/演示 |
| `sequence` | 给定值序列循环 | 构造特定统计量的确定性用例 |

真机/录制回放：`ref.py --readings "1.0,1.5,2.0"` 跳过假仪器、只算统计（用于"仪器日志已录、只验证 VI 的 mean/std 计算"）。

## 5 compare 的判定语义、差异消息与退出码

### 5.1 检查项与差异码

| 检查 | 差异码 | 触发条件 |
|---|---|---|
| 表头 | `header` | 不是 `reading,value` |
| 列数 | `columns` | 某行不是 2 列 |
| 空行 | `blank_row` | 中间出现空行 |
| 行数 | `row_count` | 少于/多于参考 `n` |
| 序号 | `reading_index` | `reading` 不是 1..N 连续 |
| 读数 | `value` | `|actual - expected| > tol` |
| 统计 | `mean` / `std` | 由 CSV 重算后与参考超 tol |
| 错误码 | `exit_code` | `--exit-code` 与参考 `exit_code`（默认 0）不符 |

### 5.2 失败输出示例（人能看懂）

第 4 个读数 +0.01 时：

```text
[OK] 表头 reading,value 符合契约
[OK] 行数一致（10 行）
[OK] 由观测重算的统计量与观测值自洽
[MISMATCH] 第 5 行读数不一致：期望 1.89284，实际 1.90284（Δ 1.000e-02 > tol 1.0e-09）
[MISMATCH] mean 不一致：期望 2.602675，由 CSV 重算 2.603675（Δ 1.000e-03 > tol 1.0e-09）
[MISMATCH] std 不一致：期望 1.2735699008888361，由 CSV 重算 1.2729543909107226（Δ 6.155e-04 > tol 1.0e-09）
SUMMARY ok=False diffs=3 …
NORTHSTAR_COMPARE=FAIL
```

> 注意 `第 5 行` 是**文件行号**（表头占第 1 行）；`reading` 序号另报。

### 5.3 退出码

| 码 | 含义 | 典型场景 |
|---|---|---|
| 0 | 通过 | 全部检查在 tol 内 |
| 1 | 有差异 | 值偏移/少行/表头错/错误码不符 |
| 2 | 用法或参考 JSON 非法 | `--expect` 缺失、JSON 坏、readings 为空 |
| 78 | **blocked / 未验证** | 观测 CSV 不存在（VI 还没跑或没导出） |

78 是刻意设计的：G2 之前"VI 还没跑"必须是"未验证"，不能伪装成通过，也不能算失败。

## 6 与 LabVIEW 侧对齐风险

| 风险 | 具体表现 | 本 Kit 的处理 / 建议 |
|---|---|---|
| **DBL 精度** | LabVIEW DBL 是 IEEE-754 双精度，与 Python float 一致；但仪器/VI 若先转单精度（SGL）会掉到 ~1e-7 | 契约要求 ≥9 位有效数字；`--tol` 默认 1e-9，若整条链路是 SGL 需放宽到 1e-6 并记录理由 |
| **CSV 分隔符** | LabVIEW "Write Delimited Spreadsheet" 默认**制表符**，且可能跟随系统区域设置 | 契约要求逗号；若用原语写文件，必须显式指定分隔符；compare 会在 `header`/`columns` 处立刻报错 |
| **浮点格式化** | 默认 `%f`（6 位小数）在读数 ~1e-3 时精度不足；`%g` 只有 6 位有效数字 | 契约要求 ≥9 位有效数字（例 `%.12g`）；ref 的 `readings` 是完整 DBL 值 |
| **行尾/编码** | LabVIEW 默认 CRLF、系统 ANSI（中文系统可能 GBK） | 允许 CRLF；编码必须 UTF-8（可 BOM）；GBK 会明确报错 |
| **表头列序** | 手写 CSV 常写成 `value,reading` 或加单位列 | 契约写死列序；加列即失败 |
| **N 次读数的序号** | VI 可能从 0 开始、或在循环里跳过第一次 | 契约 1 起始连续整数；`reading_index` 差异会指出第几行 |
| **终止符** | 查询不带 `\n` 时真机会挂死；`sim_server` 也要求行尾 `\n` | 见 `A_AXIS_result.md` §5.3 建议：组件内部统一补 `\n` |
| **错误码约定** | North Star 要求"写 CSV 失败返回非 0"；VI 侧错误码与 Python 侧无契约 | `--exit-code` + 参考 JSON 的 `exit_code`（默认 0）；G2 时由用户确认实际码表 |
| **真机读数无"独立真值"** | 真机读数本身就是被测对象，用它算期望等于自证 | 真机只能用 `--readings` 做"mean/std 计算正确性"的自洽校验；**绝对正确性**需要已知值源（校准器或 sim_server） |

## 7 G2 之后测 VI 的一条命令

前置：用户在 GUI 里跑 North Star VI，把 CSV 导出到 `gen\out\northstar_obs.csv`。离线侧先准备好参考值：

```powershell
# 1) 生成期望值（离线，同一 seed 可复现）
D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 tools\northstar\ref.py --n 10 --seed 42 --out gen\out\northstar_ref.json

# 2) 用户 GUI 跑 VI → 导出 CSV 后，一条命令判定（rc=0 通过 / 1 失败 / 78 未验证）
D:\labviewAI\gen\tmp\.venv\Scripts\python.exe -X utf8 tools\northstar_cli.py compare `
  --csv gen\out\northstar_obs.csv --expect gen\out\northstar_ref.json --tol 1e-9 --exit-code 0
```

真机场景（读数来自真机，无法预知）：先记录仪器日志 → `ref.py --readings "<log>"` 生成参考统计 → 同一 compare 命令判定 VI 的 mean/std 计算是否与独立实现一致。

## 8 哪些必须真机/必须 LabVIEW

| 项 | 为什么必须 |
|---|---|
| VI 生成与运行 | 本 Kit 只判"期望 vs 观测"，生成/执行必须由 LabVIEW（G2，用户 GUI）完成 |
| LabVIEW 写 CSV 这一动作 | 契约符合性（分隔符/编码/精度）只有真导出才能验证；本 Kit 只用 Python 模拟导出 |
| 真机 SCPI 应答 | 终止符、超时、量程回读、二进制块等真机行为无法离线覆盖（sim_server 只是替身） |
| 真机绝对真值 | 需要已知值源（校准器）；否则只能做"计算自洽"校验 |
| G2 的 visa.* 链路 | 需要 32 位 NI-VISA（当前缺失，见 `A_AXIS_result.md` §4） |

**已由本 Kit 覆盖（离线可判）**：读数→统计的公式与精度、CSV 契约、差异定位、blocked 语义、假仪器链路端到端。

## 9 复现命令清单

```text
# 一条命令自证（含 6 类负例）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\northstar_cli.py selftest

# 生成期望值
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\northstar_cli.py ref --n 10 --seed 42 --out %TEMP%\ref.json

# 对照（0/1/2/78）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\northstar_cli.py compare --csv %TEMP%\obs.csv --expect %TEMP%\ref.json --tol 1e-9

# 测试与静态检查
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_northstar_ref.py -q
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0 -q
gen\tmp\.venv\Scripts\ruff.exe check tools\northstar tools\northstar_cli.py tests\L0\test_northstar_ref.py
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\compileall_check.py
```

## 10 文件清单与约束遵守

| 文件 | 行数 | UTF-8 无 BOM | 备注 |
|---|---|---|---|
| `tools/northstar/__init__.py` | 15 | ✓ | |
| `tools/northstar/ref.py` | 316 | ✓ | 纯标准库 + 只读 import sim_server |
| `tools/northstar/compare.py` | 397 | ✓ | 纯标准库 |
| `tools/northstar_cli.py` | 285 | ✓ | 可选接 `gen\scripts\console_out.py`（缺失时静默降级） |
| `tests/L0/test_northstar_ref.py` | 265 | ✓ | 22 个测试，全部 `@pytest.mark` 风格沿用仓库约定 |

约束遵守：

- 只写了白名单内的 5 个文件；`tools\instr\*` 只 import 未改；未改 `components\registry.json`、`gen\scripts\*`、`docs\BASELINES.md`、`docs\DECISIONS.md`；
- **未联网**（本次没有任何 PyPI/HTTP 请求）；未装包；只用 `gen\tmp\.venv\Scripts\python.exe`；
- 未跑 COM/VBS/LabVIEW；`compileall_check` 无新增 broken（仍为 6 个既有坏 vbs）。

### 附：与既有文档的衔接

- `docs\review\A_AXIS_result.md`：本 Kit 的假仪器/行协议/终止符结论沿用其 §3、§5；
- `docs\MASTER_PLAN_v2_zh.md` §0：North Star 定义；
- `docs\DECISIONS.md` D-007/D-010：`verified`/`golden` 双门禁——本报告的 `compare` 通过即可作为 G2 的 `golden` 证据之一（CSV + ref.json 一起入档）。
