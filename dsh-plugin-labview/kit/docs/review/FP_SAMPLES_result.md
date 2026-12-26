# FP 控件采样登记通道（D-018）— 交付与验收

> 日期：2026-10-23（wave-10）｜状态：**离线部分完成，等 GUI 采样**
> 相关：D-014（连接器图案禁推断）、D-016（连接器采样表）、D-018（本表与连接器分表）
> 执行：tooling-scout 建工具（收尾前中断）→ Lead 修语义并把关 → Lead 补测试与文档

## 1. 为什么要有这张表

`tools\comp_fab.py` 判断"P0 组件能否离线装配"时需要两类证据：

| 证据 | 回答的问题 | 存放 | 验证门槛 |
|---|---|---|---|
| 连接器采样（D-016） | 端子组合的 `(Pattern, conId)` 是什么 | `components\samples.json` | G2 真机 `verified_at` |
| **FP 控件采样（D-018）** | 某类型的**前面板对象**长什么样、控件名怎么起 | `components\fp_samples.json` | 采样 VI 里确实存在该控件 |

两者失败模式不同（前者错 pattern 会 6503/崩溃，后者错控件只是装配不出），所以**分表**。
`gen/extract/skeleton/skl_FPHb.xml` 只有 3 个 `NumFloat64` 控件，任何非数值端子的 callee 都装配不了
——这正是 Z1 `fp_control_zoo.vi` 排在 `docs\GUI_COLLECTION_ORDER_zh.md` P0 第 1 位的原因。

## 2. 交付物

| 文件 | 内容 |
|---|---|
| `components\fp_samples.json` | schema `labview-fp-samples/v1`；当前 2 条真实提取样本（`Array<NumFloat64>`/输入/`数组`；`NumFloat64`/输入/`输入A`），`verified_at:null` |
| `tools\fp_samples.py`（~572 行，零 COM） | `list / add / lookup / validate`；`--fp-samples` 可指向任意副本 |
| `tools\comp_fab.py`（接线改动） | `Evidence(fp_samples_path=)`、`fp_registered()`、`fp_for()` 登记优先+提取件兜底、`matrix()` 每行 `fp_sample.registered[]` |
| `tests\L0\test_fp_samples.py`（60 例） | 结构校验、add 实校验与幂等、list/lookup、validate 三类问题、comp_fab 联动、git 入库断言、**D-018 红线** |
| `docs\DECISIONS.md` D-018 | 口径与红线 |
| `docs\skills\labview-template-extract\references\sample-registration.md` | 新增「FP 控件采样登记」一节（命令/示例/幂等/禁止写法） |
| `docs\GUI_COLLECTION_ORDER_zh.md` | Z1 条目补 `fp_samples.py add` 登记命令与"登记≠可造"提醒 |

## 3. 命令契约

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
& $py -X utf8 tools\fp_samples.py add --vi <采样VI> --kind <vi_ir 规范 kind> --direction input|output `
        --control-name <面板 label> [--source gui|extract] [--verified-at ISO] [--notes ...] [--dry-run]
& $py -X utf8 tools\fp_samples.py list   [--kind K] [--direction D] [--json]
& $py -X utf8 tools\fp_samples.py lookup --kind K --direction D [--json]
& $py -X utf8 tools\fp_samples.py validate [--json]
```

| rc | 含义 |
|---|---|
| 0 | 成功 / `validate` 全绿 |
| 1 | `lookup` 未命中 |
| 2 | 用法或文件结构错误 |
| 3 | 实校验失败（`add` 找不到控件 / `validate` 有 `missing_file`、`mismatch`） |

关键保证：`add` 会先用 `vi_ir` 打开采样 VI，确认 `(kind, direction, control_name, fp_index)` 逐项一致才写；
同键重复 `add` 是**幂等 UPDATED**；校验失败时文件字节不变（测试用 sha256 断言）。

## 4. 验收实录（2026-10-22 23:3x，venv Python 3.12.10）

| 命令 | 结果 |
|---|---|
| `pytest tests\L0\test_fp_samples.py -q` | **60 passed in 9.34s** |
| `tools\fp_samples.py validate` | `FP_SAMPLES_VALIDATE=OK total=2 verified=0 problems=0`（`gui=0 extract=2`） |
| `tools\comp_fab_selftest.py` | `COMP_FAB_SELFTEST=PASS 161/161` |
| `pytest -q`（全仓，交本报告时） | 见 `docs\BASELINES.md` S0.13/S0.14 |
| `ruff check .` / `docs_lint.py` / `offline_gate.py` | 见 S0.14 门禁记录 |

## 5. 接线证据（comp_fab matrix 前后）

`fp_sample` 行 = "有没有可抄的样本"；`fp_construct` 行 = "能不能自己造 FP 控件"（**始终 false**，无写入代码）。

| 类型 | 接表前 `fp_sample.ok` | 接表后 | 说明 |
|---|---|---|---|
| `NumFloat64` | true（提取件兜底） | true，`registered` 1 条 | 提取件 + 登记表双命中 |
| `ErrorCluster` | true | true | 提取件里有标准 Error 控件 |
| `Timestamp` | false | **仍 false** | 全仓无真实 Timestamp 样本 → 必须等 Z1 |

`test_fp_for_prefers_registry` 断言登记条目 `origin:"registry"`、`name/type` 正确、`source` 是仓库内真实路径；
`test_fp_for_falls_back_to_extracts` 断言空登记表时仍有提取件兜底（不回归）。

## 6. 与 D-016 的分工（不要混）

- `samples.json`：**设备无关的 LabVIEW 事实**（连接器图案），决定 `build` 能否放行；
- `fp_samples.json`：**可抄样本的位置**（前面板对象 + 控件名），决定"装配时有没有样本可参照"；
- 放行判据永远只看前者：`build_gate()` 的 `MISSING_VERIFIED_SAMPLE` / `SYNTHETIC_SAMPLE_ONLY` 不因本表变化，
  这条写成了红线测试 `test_build_gate_not_relaxed_by_fp_registry`。

## 7. 边界与未验证

- **未验证**：真实 Z1 采样尚未建（用户侧，10 分钟）；`verified_at` 全为 null；FP 控件**克隆/新建**代码
  （fPDCO/ddoList/conNum 写入）在 `gen\scripts\` 里仍不存在——`fp_construct` 全 false 是诚实状态。
- 不覆盖：`Cluster`/`Refnum` 的嵌套样本（Z1 未采）、FP 对象删除/改名、控件默认值（`default` 字段属 registry）。
- 采样 VI 路径不要含中文/空格（`vi_ir` 会跳过）；不要放 `gen\tmp\`（会被清理）。

## 8. 偏差与 Lead 修正（如实记录）

1. 前一位同事把登记条目的 `source` 写成"登记来源"（`gui`/`extract`），导致 `comp_fab_selftest` 里
   "`source` 必须是仓库内真实路径"的断言失败 → Lead 改为 `source=components/fp_samples.json`，
   登记来源放 `origin`/`sample_source`（测试已覆盖该语义）。
2. 路径分隔符原为 Windows 反斜杠，与已入库的 `components/fp_samples.json`（正斜杠）不一致 →
   `tools\fp_samples.py::_rel()` 改为 `.as_posix()`，跨平台统一；新增测试断言写盘值为正斜杠。
3. 原计划的 D-018 只写"分表"，本报告补充了 4 条红线（登记≠可造、禁编造、`source` 语义、幂等）并进决策文档。
