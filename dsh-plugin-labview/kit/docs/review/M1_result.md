# M1 可信回归 —— 实施记录

> 任务：task-7（M1 可信回归）。目标是把 M0 的「27/27 全绿」从**不可信**变成**可信**：
> 跑出 PASS 时，必须有独立于被测 VI 的证据支撑；跑不了时必须明确 BLOCKED，绝不静默判绿。
>
> 结论：代码侧完成，静态自测 **8/8 全绿**（`python tools/regress_selftest.py` → `SELFTEST=8/8`，exit 0）。
> 真机 27 用例未执行（LabVIEW 未启动，本任务硬约束禁止触发 COM），属已知限制，见 §6。

## 目录
- [1. 假绿根因（证据）](#1-假绿根因证据)
- [2. 六条可信判据与实现](#2-六条可信判据与实现)
- [3. 改动清单](#3-改动清单)
- [4. 期望值独立化（expectations/）](#4-期望值独立化expectations)
- [5. 验证证据](#5-验证证据)
- [6. 限制与后续](#6-限制与后续)
- [7. 命令与退出码](#7-命令与退出码)

---

## 1. 假绿根因（证据）

M0 的 27/27 不是一处 bug，而是**四类判据同时缺位**：块名查不到、absent 当通过、期望值自证、结构不校验。

### 1.1 块名归一化对不上 → 核心块永远"查不到"

pylabview 实际提取产物统一叫 `main.xml` / `main_BDHb.xml` / `main_FPHb.xml`
（实测 `gen/extract/loop_sum_rdx/` 目录清单）。旧 `gen/scripts/diff_regress.py:49-57` 的
`strip_prefix(name, tag)` 只按 `tag` 前缀剥离，tag 不是 `main` 时原名原样返回，
于是 `compare_dirs()` 的 key 是 `main_BDHb.xml`；而 `CORE_BLOCKS` 是裸名
`BDHb.xml`/`FPHb.xml`（旧 `:30`），`next((r["status"] …), "absent")` 永远落到缺省值。

### 1.2 absent 被当作通过

旧 `gen/scripts/diff_regress.py:164-165` 把 `core_status` 缺省值设为 `"absent"`；
旧 `:170` 的通过条件是：

```python
core_ok = all(core_status[k] in ("identical", "absent") for k in CORE_BLOCKS)
```

**块缺失/没比对上 = 通过**。1.1 让所有块恒 absent，1.2 把 absent 判绿。
补充：M0 的 `batch_run.py:282-289`（旧）只做单次提取、从不调用 `evaluate` 闭环，
所以对 27 用例而言 `core_ok` 连执行都没执行——"闭环"在批量回归里实际是空转。

### 1.3 期望值来自被测 VI 自己

- 旧 `gen/scripts/vibe.py:319-327` 的 `_baseline_end(a, b)` 读 `gen/verify/t6c_baseline.json`——
  该文件里是**上一次运行 `Point to Distance on Board.vi` 的实测输出**
  （`in1/in2/out_end`：4,2→102 / 7,3→170 / 6,1→119）；读不到则用**硬编码**
  `{4: 102, 7: 170, 6: 119}.get(a)` 兜底（旧 `vibe.py:327`）；
- 旧 `gen/scripts/batch_run.py:57-67` 逐字复制了同一函数；
- `subvi_const / subvi_param / vilib` 三条用例的"期望值"就是被调 VI 上次跑出的结果，
  即 **拿被测程序的输出验证被测程序**，永远自洽。

> 注：M1 仍用这份历史记录做**交叉验证**（公式 `OUT2 = 17×(in1+in2)` 与三组记录完全吻合），
> 但数据来源改为块图结构 + 公式推导，见 §4。

### 1.4 结构用例只检查 main.xml 存在

旧 `gen/scripts/batch_run.py:283-284`：`stage_rdx` 只要求 `main.xml` 存在即 `ok=True`，
ForLoop/WhileLoop/Case/Disable/Tunnel 有没有生成完全不检查——结构生成退化成"能提取出文件"。

---

## 2. 六条可信判据与实现

| # | 判据 | 实现位置 | 不满足时 |
|---|------|----------|----------|
| 1 | 关键块齐套 + 非空 | `gen/scripts/diff_regress.py:195 judge_extract()` | 点名缺哪个块 → FAIL |
| 2 | 结构标记真的在 | `judge_extract()` 的 `STRUCTURE_TOKENS` 分支（`diff_regress.py:213-221`） | "BDHb 缺少结构标记 'ForLoop'" → FAIL |
| 3 | 闭环核心块逐块 identical | `diff_regress.py:250 evaluate_closure()`；`absent` 一律 error（`:278-279`） | 报"核心块 X 内容变了 / 两侧都不存在" → FAIL |
| 4 | 期望值独立 | `diff_regress.py:360 load_expectation()` 只读 `gen/verify/expectations/<case>.json`，缺文件抛 `FileNotFoundError`（`:367-369`） | 抛异常 → 该用例 FAIL |
| 5 | golden 语义块快照 | `gen/scripts/golden.py:38 SEMANTIC_BLOCKS / :98 snapshot_case / :130 check_case` | 有快照且差异 → FAIL；无快照 → SKIP（不冒充绿） |
| 6 | LabVIEW 不在场必须 BLOCKED | `diff_regress.py:311 probe_host()` + `:341 guard_labview()`（tasklist + TCP 3363，**不碰 COM**） | 打印 `BLOCKED_LV`，退出码 78 |

判据 5 的语义：`check_case()` 返回 `ok=None, skipped=True` 时报告列显示 GOLD=SKIP，
既不算绿也不算红；只有快照存在且哈希不同才 `ok=False` 判红。

---

## 3. 改动清单

| 文件 | 改动 |
|------|------|
| `gen/scripts/diff_regress.py` | 整文件重写：新增 `block_key()`(`:106`) 修正归一化；新增 `judge_extract()`/`evaluate_closure()`/`probe_host()`/`guard_labview()`/`load_expectation()`/`expectation_vectors()`；`main()`(`:392`) 新增 `--judge / --hostcheck / --require-lv / --allow-main-diff`；退出码改为 0/1/2/78（`:57-60`）；`REQUIRED_BLOCKS`(`:76`) = main.xml + BDHb + FPHb + LVSR_Field90.bin |
| `gen/scripts/golden.py` | **新建**：语义块 `main.xml/BDHb.xml/FPHb.xml` 的 sha256 快照；`snapshot_case()`/`check_case()`/`list` CLI |
| `gen/scripts/batch_run.py` | import 段接 `EXIT_BLOCKED/guard_labview/judge_extract/kind_for_case/load_expectation`(`:46-49`)；`_case_expectation()`(`:72`)/`_scalar_vectors()`(`:81`) 取代 `_baseline_end`；`stage_rdx`(`:298`) 改用 `judge_extract()`；file_write/file_read/vilib 三条用例改读 expectations（`:237/:245/:253`）；`run_case` 增加 golden stage(`:532-544`)；报告加 `GOLD` 列(`:588`)；`main()` 启动即 `guard_labview()`(`:632`)，不在场 `return EXIT_BLOCKED`(`:637`) |
| `gen/scripts/vibe.py` | 期望值改读 expectations（`EXPECTATIONS` `:65`、`_expect_end` `:333`、`run_subvi` `:346`）；`check_host()`(`:430`) 改走 `probe_host()`；`cmd_run`(`:493`)/`cmd_smoke`(`:541`) 增加 BLOCKED_LV 门禁返回 78 |
| `gen/verify/expectations/*.json` | **新建 6 个**：`subvi_const/subvi_param/vibe_subvi/file_write/file_read/subvi_vilib`，每份带 `source`/`derivation`（数值类另带 `confidence`；`subvi_vilib` 用 `invariant: finite_positive` 而非数值） |
| `gen/verify/golden/*.sha256` | **新建 28 个**快照（27 用例 + 1 个 M0 历史目录），由 `golden.py snapshot` 从现有 `_rdx` 产物生成 |
| `tools/regress_selftest.py` | **新建**：8 项静态自测（见 §5），纯临时目录操作，不触 COM |

> 说明：`batch_run.py`/`vibe.py` 用 `edit` 局部修改，env-verifier 插入的
> `import console_out; console_out.configure()` 两行原样保留（`vibe.py:47-57`、`batch_run.py:52-62`）。

---

## 4. 期望值独立化（expectations/）

`load_expectation()` 强制每份 JSON 带来源说明，避免再次退化成"抄历史输出"：

- `subvi_const.json`：`a=4,b=2 → 102`
- `subvi_param.json`：`(4,2)→102`、`(7,3)→170`、`(6,1)→119`
- `vibe_subvi.json`：同上三条（一句话入口 `--route subvi` 使用）
- `file_write/file_read.json`：输入串与期望网格（`"1,2,3;4,5,6"` → 2×3 网格）
- `subvi_vilib.json`：只断言 `RUN_OK` 且结果为有限正数（vilib 相加语义），
  改为**不依赖具体数值**的不变量断言，比 M0 的 `result>0` 多一层 NaN/inf 排除

推导方式（`derivation` 字段已写入 JSON）：`gen/scan/refs/distcallee/main_BDHb.xml` 里含
`primIndex` 103 与 105 两类节点，唯一常量 `ConstValue "0011"`(=17)，接口语义为
`OUT1 = 17×in2`、`OUT2 = 17×(in1+in2)`，故 (4,2)→102、(7,3)→170、(6,1)→119。
三组值与 M0 历史记录一致，属**交叉验证**而非数据来源；`confidence` 仍保留 `medium`，
真机首跑若不一致以实测为准并更新 derivation。

---

## 5. 验证证据

`python -X utf8 tools/regress_selftest.py` 实测输出：

```
[ok ] expectations-齐套合规
[ok ] judge-真产物全过                        28/28 通过
[ok ] judge-负向能判红
[ok ] golden-快照与漂移                       snapshot=True clean=True tamper=False missing=False
[ok ] golden-仓内快照一致                     28 个快照
[ok ] 入口-LV不在场时阻断                      batch rc=78 vibe rc=78
[ok ] M0假绿代码已清除
[ok ] diff_regress-CLI能判红                judge ok=0 bad=1 host=78
SELFTEST=8/8
```

（`report()` 只在失败时才在第二列打印细节行，全绿时第二列为空是预期行为。）

四项关键负向验证（任务要求的四个场景）：

1. **absent → FAIL**：`diff_regress-CLI能判红` 复制 `loop_sum_rdx` 后删掉 `BDHb.xml`，
   `--judge` 返回 rc=1、输出 `JUDGE_RESULT=FAIL`；`evaluate_closure()` 的 absent 分支
   在 `diff_regress.py:278-279` 明确写为 error（该分支要真机跑两次提取才触发，属代码级保证）。
2. **rdx 缺块**：`judge-负向能判红`，四种破坏全部判红（含删 `FPHb.xml`、删结构标记）。
3. **期望值缺失**：`expectations-齐套合规` 断言 `load_expectation("__no_such_case__")`
   抛 `FileNotFoundError`；`batch_run` 中该异常使整条用例 FAIL，不会静默跳过。
4. **BLOCKED_LV**：`入口-LV不在场时阻断` 实测 `batch rc=78 vibe rc=78`，输出
   `BLOCKED_LV: 未检测到在运行的 LabVIEW，回归被阻断（不判定为 PASS）`。

---

## 6. 限制与后续

1. **未真机执行 27 用例**：任务硬约束禁止启动 LabVIEW COM，`batch_run.py run` 在无 LabVIEW 时
   按设计返回 78。真机首跑后需：（a）核对 6 份 expectations 的 `confidence: medium` 条目；
   （b）若结构/golden 判红而人工确认 VI 正确，用 `golden.py snapshot` 重刷快照（视为基线变更，须记录）。
2. **golden 快照来自 M0 产物**：它锁定的是"M0 生成结果"，不是"人工确认正确"。首次真机全绿后
   应把该次产物作为新基线重新快照，并在 `docs/BASELINES.md` 记一行。
3. **LLM 自评仍不在链路内**：一句话路线的路由判定（`vibe.py:163 detect_route`）仍是关键词顺序匹配，
   本任务只保证"绿=可信"，未提升"任意一句话→正确路由"的覆盖率（属 M2 范围）。
4. **probe_host 的两个信号**：tasklist 可能被安全软件拦截（已 fail-closed），VI Server 端口 3363
   仅在 LabVIEW 勾选 "VI 服务器" 时开放；两者都不可用时判 BLOCKED 而非 PASS，符合 fail-closed 原则。
5. **快照块选择**：任务描述提到 CONP 块，但 pylabview 的提取产物里没有 CONP
   （实测 `gen/extract/*_rdx/` 只有 `main.xml / main_BDHb.xml / main_FPHb.xml / main_*Ex.bin /
   main_HIST.bin / main_VITS.bin / main_VPDP.bin / main_LVSR_Field90.bin / main_ICON.png`）。
   因此 golden 记录 `main.xml + BDHb.xml + FPHb.xml` 三个语义块，二进制块可用
   `snapshot --all-blocks` 追加。若后续 pylabview 版本开始产出 CONP，应在 `SEMANTIC_BLOCKS` 里补上。

### 6.1 门禁 G2 待办（必须 LabVIEW 在场才能完成）

- [ ] G2-1 启动 LabVIEW 2025(32 位) + 勾选 VI 服务器，跑 `python gen/scripts/batch_run.py run`
      并保存 `gen/verify/batch_<ts>.json`（新基线）。
- [ ] G2-2 逐条核对 6 份 expectations 的 `confidence: medium` 条目（subvi_const/param/vibe_subvi），
      不一致则以实测更新 derivation + vectors。
- [ ] G2-3 若结构类用例（loop/while/case/disable/nest）判红，先人工确认 VI 结构正确，
      再决定是修生成器还是更新 `STRUCTURE_TOKENS`（不得直接放宽判据）。
- [ ] G2-4 首次真机全绿后重刷 golden 快照作为新基线，并在 `docs/BASELINES.md` 追加一行。
- [ ] G2-5 记录 27 用例各阶段（GEN/RDX/UID/GOLD/RUN）首次真机的 SKIP 数量；
      SKIP=0 才算 M1 完全达标。

### 6.2 对 CI 的影响（哪些分支现在会变红）

| 场景 | M0 行为 | M1 行为 |
|------|---------|---------|
| LabVIEW 未启动 | 可能假绿或随机 COM 失败重试 60s | 立即 `BLOCKED_LV` + exit 78（不重试、不判绿） |
| rdx 缺 BDHb/FPHb/LVSR_Field90 | `main.xml` 在就绿 | 判红并点名缺哪块 |
| 结构没生成（无 ForLoop 等标记） | 绿 | 判红并点名缺哪个标记 |
| 期望值文件缺失 | 回落到 t6c_baseline 硬编码 | 抛 `FileNotFoundError` → 判红 |
| 生成产物与 golden 快照不一致 | 无此判据 | 判红（无快照则 SKIP，不判绿） |
| 已有正常用例但未刷新快照 | — | 该用例 GOLD 列显示 SKIP（不判红/不算绿），PASS 计数不受影响，但 G2-5 要求人工确认 SKIP 归零 |

---

## 7. 命令与退出码

| 命令 | 用途 |
|------|------|
| `python tools/regress_selftest.py` | M1 自测（不碰 LabVIEW，exit 0 = 8/8） |
| `python gen/scripts/diff_regress.py --hostcheck` | 只探测 LabVIEW 是否在场（78=不在场） |
| `python gen/scripts/diff_regress.py --judge gen/extract/loop_sum_rdx --kind loop` | 单目录齐套 + 结构标记判定 |
| `python gen/scripts/golden.py check --case loop_sum` | golden 快照比对 |
| `python gen/scripts/golden.py snapshot` | 扫描 `gen/extract/*_rdx` 全量重刷快照（基线变更，需记录；也可 `--case X` 单个） |
| `python gen/scripts/batch_run.py list` | 列出 27 用例（不需要 LabVIEW） |
| `python gen/scripts/batch_run.py run --only loop_sum` | 真机单用例（无 LabVIEW → 78 BLOCKED_LV） |

退出码：`0` 通过 / `1` 有差异/失败 / `2` 用法或输入错误 / `78` BLOCKED_LV。
`batch_run.py run` 只有在全部用例 PASS 时才返回 0，且报告里每一列（GEN/RDX/UID/GOLD/RUN）都必须为 ok 或 SKIP。
