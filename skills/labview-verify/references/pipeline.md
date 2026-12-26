# 验证流水线全解（L0–L4 + 27 用例 + 证据强度）

> 证据：`docs\review\C_verification.md`（§1 行24-33、§4 行162-230、§7 行262-272）、`docs\REPORT.md:805`（T7a）、`docs\ROADMAP_zh.md:76`。

## 1. 五级验证的定义（C §7）

| 级 | 判据 | 需要 LabVIEW | 耗时 | 现状 |
|---|---|---|---|---|
| **L0 静态** | `compileall` 全绿 + `import` 冒烟 + 编码审计（非 UTF-8 的 .py/.vbs 要白名单） | 否 | <5s | **1 红点**：`gen\scripts\gen_verify_vbs.py` 声明 utf-8 实为 GBK 且含 `?` 丢字节，`compileall` 失败、不可 import |
| **L1 文件闭环** | 回提取成功 + `uid_graph` 断言 `dangling==0 && duplicates==0` | 否 | 1–3s/例 | 可跑；实测 `prim_add` objects=57，与 22:53 报告一致 |
| **L2 生成级** | 构建后**不** normalize 的 `.vi` 也能过 L1 | 否 | 快 | **不可达**：每个 `*_gen.build()` 末尾调 `normalize_vi()` → `cscript + save_vi.vbs`，天然需要 LabVIEW |
| **L3 加载级** | `open_vi.vbs` → `OPEN_OK` | **是** | 秒级 | 可跑 |
| **L4 运行读数** | 写入输入 → Run → 读输出 == 期望 | **是** | 秒级 | 可跑 |

推论：
- **完全离线时最强证据只到 L1**，不要对外宣称"VI 可运行"。
- 想拿 L1 但跳过 LabVIEW，就得直接调 `*_gen` 的内部函数或复制 `normalize_vi` 之前的产物——当前代码没有这个开关（C §8 给了 `offline_check.py` 思路）。

## 2. 一次完整验证的真实命令序列

```bat
:: 0) 环境
cd /d <repo> && python setup_check.py

:: 1) 宿主（需要 L3/L4 时）
start "" cscript //Nologo <repo>\gen\scripts\hold_lv.vbs
cscript //Nologo <repo>\gen\scripts\probe_lv.vbs        :: 期望 OK version=25.1f0

:: 2) 生成 + 端到端
python <repo>\gen\scripts\vibe.py run --req "3 加 5" --expect 8
python <repo>\gen\scripts\vibe.py run --req "把 3 和 4 相加" --out <repo>\gen\out\a.vi

:: 3) L1（可离线）
cd /d <repo>\lib\pylabview
python pylabview\readRSRC.py -i <repo>\gen\out\a.vi -x -m %TEMP%\a.xml
python <repo>\gen\scripts\uid_graph.py %TEMP%\a_BDHb.xml %TEMP%\a_FPHb.xml

:: 4) L3/L4
cscript //Nologo <repo>\gen\scripts\open_vi.vbs <repo>\gen\out\a.vi
cscript //Nologo <repo>\gen\scripts\verify_multi.vbs <repo>\gen\out\a.vi 结果 输入A 3 输入B 5

:: 5) 回归
python <repo>\gen\scripts\batch_run.py list
python <repo>\gen\scripts\batch_run.py run --only prim_add
python <repo>\gen\scripts\batch_run.py run
```

- `readRSRC.py` **必须**在 `<repo>\lib\pylabview` 下运行（`sys.path.insert(0,'./')`，否则 `ModuleNotFoundError`，C §5）。
- `batch_run.py` 的 `--gen-retries`（默认 1）= 坏 VI 后等 60s 重试一次；`--no-extract` 复用旧 extract；`--only <name>` 单跑。

## 3. 报告 JSON 契约（C §4）

`<repo>\gen\verify\batch_<ts>.json`：

```
time, cfg, total, pass
cases[]: name, desc, vi, elapsed,
         stages{ gen{ok,gen_ok,extract,retries},
                 rdx{ok,main_xml},
                 uid{ok,objects,dangling,duplicates},
                 run{ok,run_ok,got,expect,vectors,runs} },
         ok
```

- `vectors`：共 59 条，是"每个用例真的跑过这些输入"的唯一凭据。
- `expect` 为 `null` 的用例（`subvi_vilib`）**无法判定**，不能计入"行为通过"。
- `got`/`expect` 字符串归一化差异：`array_maxmin` 报 `got="5|1|1|0"` vs `expect="5,1,1,0"`，靠归一化比较——记录时要注明。
- `rdx` 阶段只检查 `main.xml` 是否存在（`batch_run.py:280-289`，**冻结基线** `0a562d1` 的形态；HEAD 已改写 `stage_rdx`，见 `batch_run.py:296-307`），**不做 diff** ⇒ 弱证据。
- `gen.extract` 字段有陈旧：27 例中仅 4/27 标为 ok（C §4.5）。

## 4. 27 用例清单（`gen\verify\batch_20261021_225353.json`，S0 历史记录 27/27；当前以 `docs\BASELINES.md` S1 为准）

prim_add / prim_branch / flow_dag / flow_poly / flow_sqrtmax / flow_prec / flow_multi4 / flow_const /
loop_sum / while_count / nest_for_case / nest_param / subvi_call3 / subvi_vilib / file_write / file_read /
array_sum / array_product / array_maxmin / disable / subvi_const / subvi_param / case_bool /
math_trig / math_exp / math_mix / backport_19

代表性实测值（可作 goldens）：`loop_sum 4950`、`while_count 21/66`、`nest_for_case 0/1/2/8/18`、
`nest_param i<3?5:-1 → 0/10/15/13/8`、`subvi_const (4,2) → 102.0`、`subvi_vilib → 14948.684942`、
`file_write [[1,2,3],[4,5,6]]`、`array_maxmin "5|1|1|0"`、`backport_19 7+3 → 40`。

## 5. "27/27"（S0 历史记录，非当前证据）的证据强度（C §1、§4.2–4.6）

| 支持项 | 反对项 |
|---|---|
| 27 例真实执行：mtime `22:53:11 → 22:53:52` 顺序推进，0 次 retry | **无 provenance**：JSON 里没有 host / Python 版本 / LabVIEW 版本 / pylabview 版本 / git commit |
| 两轮独立执行 26/27 逐值一致（`225353` vs `222056`） | 2 例期望值**自引用**：`subvi_const/subvi_param` 的 102/170/119 来自 `gen\verify\t6c_baseline.json` + `batch_run.py:57-66 _baseline_end()` 硬编码兜底 `{4:102, 7:170, 6:119}`（**冻结基线** `0a562d1` 内；HEAD 已删除兜底，改为只认 `gen\verify\expectations\<case>.json`，缺失即判红，见 `batch_run.py:71-77`） |
| 每例有 `vectors` 输入记录 | `rdx` 不 diff、`gen.extract` 陈旧 4/27、`expect=null` 1 例 |
| 冒烟另有 `vibe_smoke_20261021_222001.json` + 12 个 `vibe_smoke_*_rebuild.log` | 文档引用的 `batch_20261021_210533.json` **不存在**（断链） |

结论：**L3+L4 全量可信，但报告本身不足以独立复现**；引用时必须连 JSON 文件名一起引，并说明 provenance 缺失。

## 6. 何时必须 LabVIEW 在场

- 任何 `normalize_vi()` / `save_vi.vbs`（GEN 阶段强制调用）。
- 任何加载/运行/读回（L3/L4）。
- 生成子VI 链接（规范化会重排 `LIvi/VIVI/CPC2`）、属性节点、Case/While 等结构的最终可用性判定。
- 反过来：**L0/L1 永远不需要 LabVIEW**，应作为 CI 必跑项。

## 7. G2 真机门禁（`BLOCKED_LV=78` 契约，M1 引入）

> 本节行号对应 M1 之后的工作树（`BLOCKED_LV`/`golden.py`/`expectations` 在冻结基线 `0a562d1` 里都不存在）；基线内引用需 `git show 0a562d1:<file>` 另核。

G2 = "真机可信 27/27"：唯一能把"离线绿"升级成"可信绿"的关卡；操作单同源 `docs\BASELINES.md:60-73`。
执行前必须：LabVIEW 2025 **32 位**已启动 + `工具→选项→VI 服务器→启用 ActiveX` 已勾选，且不动用户自开的 2023 实例。

| # | 命令 | 期望输出 | 证据 |
|---|---|---|---|
| 1 | `python <repo>\setup_check.py` | 每行 `PASS …`，末行 `RESULT=PASS` | `setup_check.py:20-22`、`:75` |
| 2 | `python -X utf8 <repo>\gen\scripts\batch_run.py list` | 27 行用例、rc=0（离线可跑） | 实测 2026-10-22；`batch_run.py:623-626` |
| 3 | `python -X utf8 <repo>\gen\scripts\batch_run.py run` | `BATCH_RESULT=27/27`；JSON 落 `gen\verify\batch_<ts>.json` | `batch_run.py:660-663` |
| 4 | `python -X utf8 <repo>\gen\scripts\golden.py check` | `GOLDEN_RESULT=n/n PASS` | `golden.py:228` |
| 5 | `python -X utf8 <repo>\gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"` | `VIBE_VERDICT=PASS ROUTE=…` | `vibe.py` 端到端 |

全绿后把 batch JSON 的 sha256 + `total/pass` + golden 结论写进 `docs\BASELINES.md` 的 S1 行（`:75-82`）。

### `BLOCKED_LV=78` 的含义与判读

| 位置 | 行为 | 证据 |
|---|---|---|
| `batch_run.py run` | 打印 `BLOCKED_LV=<detail>`、**不打印** `BATCH_RESULT=`，返回 `EXIT_BLOCKED`(=78) | `gen\scripts\batch_run.py:632-637` |
| `vibe.py` | 打印 `BLOCKED_LV=<detail>`，不打印 `VIBE_VERDICT=` | `gen\scripts\vibe.py:499`、`:547` |
| `diff_regress.py` | 退出码表 `78 BLOCKED_LV（EXIT_BLOCKED）`；`--require-labview` 在 CI 强制 | `diff_regress.py:34`、`:60`、`:400` |
| 自测"不假绿" | 断言 `rc==78` 且无 `BATCH_RESULT`/`VIBE_VERDICT` | `tools\regress_selftest.py:185-186`、`:229` |

判读纪律：

- **78 = 未验证**（不是通过、也不是回归失败）；报告与组件 registry 的 `verified` 都不得因此置真。
- 78 先怀疑"宿主不在场"：`cscript //Nologo <repo>\gen\scripts\probe_lv.vbs` 期望 `OK version=25.1f0`。
- 若 CI 显示绿却从未出现 78：该 CI 只跑了 L0/L1（`.github\workflows\ci.yml` 仅 L0+L1，`docs\BASELINES.md:38`），不等于 G2 通过。
