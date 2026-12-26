---
name: labview-verify
description: '生成 VI 后的验证与回归（L0–L4 分级、batch_run 用例、失败排查）时使用；触发词：验证、回归、冒烟、跑用例、batch_run、LOAD、RUN_OK、6503、RUN_FAIL、COM 假死、RPC failed、cscript、没开 LabVIEW 能验到什么；English: verify generated LabVIEW VI, regression, smoke test, batch runner, load vs run, offline checks.'
---

# LabVIEW VI 验证闭环

> 关键判断：**"加载成功"不是"能用"，"能跑"也不是"值对"**。唯一通过判据 = 运行后读回值与期望一致，且报告里有 `vectors` 记录。
> 详细分级与证据解剖见 `references\pipeline.md`；按现象查表见 `references\troubleshoot.md`。

## 何时用

- 任何一个生成器/模板产出了 `.vi`，要判定它是否真的可用。
- 要跑回归（27 用例）或冒烟（12 路由），或复现 `gen\verify\` 里的历史结果。
- 出现 LOAD/RUN 失败、6503、`RPC failed`、期望值对不上，需要定位是哪一层坏的。
- 有人问"没开 LabVIEW 能不能验证"——答案见下表 L0/L1。

## 一页速查

| 级 | 内容 | 需要 LabVIEW | 当前状态 | 证据 |
|---|---|---|---|---|
| L0 静态 | `python -m compileall -q <repo>\gen\scripts` + import 冒烟 + 编码审计 | 否 | **有 1 红点**：`gen\scripts\gen_verify_vbs.py` 已损坏（GBK+丢字节） | C §7 行262-272 |
| L1 文件闭环 | `readRSRC -i -x` 回提取 + `uid_graph` 断言 `dangling==0 && duplicates==0` | 否，1–3s/例 | **可跑**（实测 prim_add：objects=57） | C §1⑦、§7 |
| L2 生成级不规范化 | 构建后跳过 `save_vi.vbs` | 否 | **不可达**：每个 `*_gen.build()` 末尾强制 `normalize_vi()` | C §7 |
| L3 加载级 | `open_vi.vbs <vi>` → `OPEN_OK` | **是** | 需宿主 | `gen\scripts\open_vi.vbs` |
| L4 运行读数 | `run_vi.vbs` / `verify_multi.vbs` → `RUN_OK`+值 | **是** | 需宿主 | `gen\scripts\run_vi.vbs` |

| 输出 token | 含义 | 能给什么结论 |
|---|---|---|
| `OPEN_OK` | 能加载 | 只能证明结构可解析，**不能**证明可运行 |
| `RUN_OK` | 没报错跑完 | 还要看值 |
| `VERDICT=RUNNABLE` / `BROKEN_OR_RUN_FAIL` | `run_vi.vbs` 的判定 | 最强单例信号，但仍需值比对 |
| `SAVED` / `SAVE_ERR=` | 规范化成功/失败 | 失败说明结构非法，先修结构 |
| `VERDICT=PASS ROUTE=<r> VI=<path>` | `vibe.py` 一句话结论 | 端到端（含读回）通过 |
| stages 里 `rdx.ok` | 只表示 main.xml **存在**，不做 diff | 是弱证据，别当结构校验 |

## 标准操作流程

1. **看环境**：`python <repo>\setup_check.py`（会探测 COM，可能拉起 LabVIEW；只想静态检查就别跑）。
2. **起宿主**（需要 L3/L4 时）：`cscript //Nologo <repo>\gen\scripts\hold_lv.vbs`，另开窗口保持不关；再 `cscript //Nologo <repo>\gen\scripts\probe_lv.vbs` → 期望 `OK version=25.1f0`。
3. **生成**：`python <repo>\gen\scripts\vibe.py run --req "3 加 5" --expect 8`
   （或直接 `python <repo>\gen\scripts\batch_run.py run --only prim_add`）。
4. **L1 自查**（不必等 LabVIEW，且能提前拦住大多数 6503）：
   `cd <repo>\lib\pylabview` → `python pylabview\readRSRC.py -i <vi> -x -m %TEMP%\chk\chk.xml`
   再跑 `python <repo>\gen\scripts\uid_graph.py %TEMP%\chk\chk_BDHb.xml %TEMP%\chk\chk_FPHb.xml`
   → 期望输出 `悬空引用: 0 | 重复定义 uid: 0`（加 `--save <json>` 留证据，`--tree` 看层次，`--obj <uid>` 看单对象）。
5. **L3 加载**：`cscript //Nologo <repo>\gen\scripts\open_vi.vbs <vi>` → `OPEN_OK`。
6. **L4 读数**：单测 `python <repo>\gen\scripts\vibe.py run --expr "1+2*3" --expect 7`；自定输入用
   `cscript //Nologo <repo>\gen\scripts\verify_multi.vbs <vi> <输出控件名> <输入名1> <值1> …`。
7. **回归**：`python <repo>\gen\scripts\batch_run.py run`（`--only <name>` 单跑、`--gen-retries N` 控制坏 VI 重试、`--no-normalize` 仅调试用）。
8. **读报告**：`<repo>\gen\verify\batch_<时间戳>.json`（+ 同名 `.md`）。看 `total/pass` 与每案 `stages{gen,rdx,uid,run}`、`got`/`expect`/`vectors`。历史基线：`batch_20261021_225353.json` = `total=27, pass=27`。
9. **判定**：`expect` 为 `null` 的用例**不能算通过**（如 `subvi_vilib`）；`got` 与 `expect` 仅分隔符不同（`5|1|1|0` vs `5,1,1,0`）依赖归一化，属正常但要在报告里注明。

## G2 真机门禁（唯一可信 27/27 的路径）

前置（缺一不可）：LabVIEW 2025 **32 位**已启动 + `工具→选项→VI 服务器→启用 ActiveX`；不动用户自开的 2023 实例；坏 VI 导致的 COM 假死等 ≥60s 再继续。操作单同源：`docs\BASELINES.md:60-73`。

1. `python <repo>\setup_check.py` → 末行 `RESULT=PASS`，且含 `PASS` 的 LabVIEW COM / VI Server 行（有 `FAIL` 先修环境，别往下跑）。
2. `python -X utf8 <repo>\gen\scripts\batch_run.py list` → 27 行、rc=0（**不需要 COM**，先确认用例清单正确）。
3. `python -X utf8 <repo>\gen\scripts\batch_run.py run` → `BATCH_RESULT=27/27`，产出 `gen\verify\batch_<ts>.json`。
4. `python -X utf8 <repo>\gen\scripts\golden.py check` → `GOLDEN_RESULT=n/n PASS`；有 diff 先判"预期改动"还是回归。
5. `python -X utf8 <repo>\gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"` → `VIBE_VERDICT=PASS`。
6. 全绿才写 `docs\BASELINES.md` 的 **S1** 行（batch JSON sha256 + `total/pass` + golden 结论，`docs\BASELINES.md:75-82`），再 commit `docs: record S1 baseline`。

**`BLOCKED_LV=78` 的含义**：宿主不在场时门禁**主动阻断**——既不是通过，也不是回归失败。

> 注：`BLOCKED_LV`、`golden.py`、`expectations/` 都是冻结基线 `0a562d1` **之后**（M1）引入的。基线里 `batch_run.py` 搜不到 `BLOCKED_LV`（`git show 0a562d1:gen/scripts/batch_run.py`），所以本节行号对应**工作树**；引用前用 `git diff 0a562d1 -- gen/scripts` 确认当前形态。

- `batch_run.py run` → 打印 `BLOCKED_LV=<detail>`、**不产出** `BATCH_RESULT=`、退出码 `78`（`gen\scripts\batch_run.py:632-637`；`EXIT_BLOCKED = 78` 见 `diff_regress.py:60`，文案见 `:347`）；`vibe.py` 同样打印（`vibe.py:499`、`:547`）。
- 判读：看到 78 = "今天没验"，报告里必须写**未验证**，禁止折算成 PASS 或"应该能过"。
- 自测这份契约：`python -X utf8 <repo>\tools\regress_selftest.py`（期望含 `rc==78`、无 `BATCH_RESULT`/`VIBE_VERDICT`：`tools\regress_selftest.py:185-186`）。
- CI 场景用 `python -X utf8 <repo>\gen\scripts\diff_regress.py <vi> --require-labview` 强制该行为（`diff_regress.py:400`）。

## 红线

- 不把 `OPEN_OK`/`AllVIs.Count`/GUI 目视当通过证据：基线期就把"VBScript 输出 `OPEN_OK`"写成"证据"（`docs\REPORT.md:33`）、把"用户 GUI 确认两个加法节点"当判据（`docs\REPORT.md:116`、`:148`）——这些只证明结构可解析/看得见，不证明值对。
- **坏 VI 会让 COM 假死约 1 分钟**：连续喂坏 VI 只会更久；坏一次就停下来做静态校验。
- 不要在 GBK 控制台直跑长流程（`flow_multi4` 打印 `²` 直接 `UnicodeEncodeError` 且无报告落盘）→ `python -X utf8` 或 `set PYTHONIOENCODING=utf-8`。
- 不要跑 `setup_check.py` 当作"只读检查"（它会 `GetObject("")` 可能拉起 LabVIEW）。
- 只写 `<repo>\gen\`（及 `docs\`），不改用户原生 VI、不碰 LabVIEW 安装目录。
- 报"通过"时必须给出 JSON 路径 + `total/pass`；只贴截图/文字不算。
- **行号有版本**：本 skill 的 `path:line` 以冻结基线 `0a562d1` 为准（`docs\BASELINES.md` 记录 sha256 与已知坏点）；仓库正在重构（`expectations/`、`golden/`、`tests/`），行号漂移时用 `git show 0a562d1:<file>` 核对后再引用，别当现行代码。
- 期望值正在迁移：`gen\verify\expectations\` 已有 6 份（`file_read`/`file_write`/`subvi_const`/`subvi_param`/`subvi_vilib`/`vibe_subvi`，`batch_run.py:72-83` 读取），**其余 21 用例仍内联硬编码** vector（如 `batch_run.py:92`）⇒ 期望值来源未统一，引用"27/27"时须说明这一点。

## 证据锚点

| 断言 | 证据 |
|---|---|
| UID 自查的断言输出格式 | `gen\scripts\uid_graph.py:75` |
| 27/27 是唯一质量凭证（含 sha256） | `docs\review\A_codebase_audit.md:521`；`gen\verify\batch_20261021_225353.json` |
| 冻结基线 S0 + 已知坏点清单 | `docs\BASELINES.md`（S0 表） |
| `gen_verify_vbs.py` 损坏 / GBK 崩 / 无 provenance | `docs\review\C_verification.md:27`、`:28`、`:29` |
| 批量流水线 GEN→RDX→UID→RUN 四段 | `docs\REPORT.md:805` |

## 交叉引用

- `references\pipeline.md`：L0–L4 全定义、27 用例清单与逐值证据、27/27 的证据强度解剖（provenance 缺失、自引用期望值、rdx 弱校验）、报告 JSON 字段表。
- `references\troubleshoot.md`：失败排查树（GEN_FAILED / RDX / UID / LOAD / RUN / RPC 假死 / 同名冲突 / 编码），每条含判据与下一步。
