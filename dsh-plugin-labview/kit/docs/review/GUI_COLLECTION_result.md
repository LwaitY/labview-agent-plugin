# task-35 结果：一次性 GUI 采集工单（合并 + 排序）

## 0 一句话结论

四类散落的人工采集项（G2 采样 6 张、donor 端子数缺口、String 隧道 3 条、error 线 1 条）
已合并成**一份 16 项、109 分钟的单一工单** `docs/GUI_COLLECTION_ORDER_zh.md`
（483 行，生成物，`--check` 幂等）。排序口径是「解锁下游数量 ÷（采集 + 下游装配）分钟」，
而不是单纯比谁便宜。**新增的 `Z1`（`fp_control_zoo.vi`，控件工厂）以 0.6 的有效分排 P0 第 1**，
它对应的 `NEEDS_FP_CONTROL_SAMPLE` 比 connector 采样更底层：现有骨架 FP 只有 3 个
NumFloat64 控件（`gen/extract/skeleton/skl_FPHb.xml`），任何非数值端子的 callee 都装配不了。

## 1 交付物

| 文件 | 行 | 字符 | 说明 |
|------|---:|-----:|------|
| `tools/gui_collection_plan.py` | 822 | 35162 | 声明式条目表 + 排序 + 渲染 + `--check/--json/--priority/--out`；零 COM、零网络 |
| `docs/GUI_COLLECTION_ORDER_zh.md` | 483 | 24983 | **生成物**：§0 顺序铁律、§1 排序总表、§2 16 张工单卡、§3 依赖与批次、§4 登记与验收、§5 可砍、§6 与 Lead 判断差异、§7 证据索引 |
| `tests/L0/test_gui_collection_plan.py` | 296 | 9885 | 25 个 L0 用例（字段/唯一/排序/过滤/JSON/渲染/幂等/漂移/非法参数/LF） |
| `docs/review/GUI_COLLECTION_result.md` | — | — | 本报告 |

生成物与工具的关系是**单向**的：手改 `GUI_COLLECTION_ORDER_zh.md` 会被
`--check` 判 `DRIFT`（rc=1）；工具里的 `ITEMS` 是唯一事实来源。

## 2 排序表（工具实际输出，P0 整组先于 P1）

| # | id | 优先级 | 类别 | 采集min | 装配min | 解锁 | 有效分 | 采集分 |
|---|----|--------|------|--------:|--------:|-----:|-------:|-------:|
| 1 | `Z1` | P0 | fp_control_sample | 10 | 0 | 6 | **0.6** | 0.6 |
| 2 | `E1` | P0 | error_wire | 4 | 2 | 1 | 0.167 | 0.25 |
| 3 | `C1` | P0 | component_sample | 8 | 6 | 1 | 0.071 | 0.125 |
| 4–6 | `C2`/`C3`/`C4` | P0 | component_sample | 10 | 8 | 1 | 0.056 | 0.1 |
| 7–8 | `C5`/`C6` | P0 | component_sample | 12 | 30 | 1 | 0.024 | 0.083 |
| 9–10 | `S1`/`S2` | P1 | string_wire | 4 | 0 | 1 | 0.25 | 0.25 |
| 11 | `S3` | P1 | string_wire | 5 | 0 | 1 | 0.2 | 0.2 |
| 12–13 | `D6`/`D7` | P1 | donor | 4 | 12 | 1 | 0.062 | 0.25 |
| 14 | `D11` | P1 | donor | 5 | 30 | 2 | 0.057 | 0.4 |
| 15 | `D9` | P1 | donor | 4 | 15 | 1 | 0.053 | 0.25 |
| 16 | `D2` | P1 | donor | 3 | 8 | 0 | 0.0 | 0.0 |

**为什么用「有效分」而不是「采集分」**：11 端子 donor 采集只要 5 分钟（放一个
`System Exec.vi` 调用节点，不连线），但它的下游装配要 ~30 分钟（11 条线 + String 常量 +
输出解析）。只看采集分，`D11` 会排 P1 第一、把最贵的活排到最前；计入装配成本后它落到
第 14，与 Lead 的直觉一致。§1 表同时给两列，口径可复核。

**耗时预算**（工具 `summary`）：总 **109** 分钟（P0 76 / P1 33）。三档：
①**P0 最小集** `Z1`+`E1`+`C1`+`C2`+`C3` = **42 分钟**（拿到「类型样本 + error 线 + 3 个 4 端子
以内组件」）；②**P0 全量** 76 分钟；③全量 109 分钟（含 P1 donor/String）。

## 3 每项做到了什么（task 要求的 8 字段）

每张卡都有 `目的 / 新建 VI 名称 / 具体操作 / 保存路径 / 登记命令 / 验证命令 / 若失败的判定`
七个字段 + `id` 作标题，且：

- **登记命令可直接复制**：采样类 = `samples.py add --vi … --id … --verified-at … --host-version 25.1f0`；
  donor/证据类 = `$env:PYTHONPATH` + **`New-Item -ItemType Directory -Force`** + `readRSRC.py -x` +
  `donor_index.py` + `subvi_nt_term_audit.py --require-arity N`。
  那个 `New-Item` 不是凑数：**`readRSRC.py` 不会自动创建 `-m` 的输出目录**
  （实测给不存在目录 → `[Errno 2] … out_LVSR_Field90.bin` + rc=1）。
- **组件采样 6 项只引用 worksheet 章节号**（`§3.1`–`§3.6`），不复制控件表，避免双份事实来源。
- **失败判定都指向可观测输出**：`vi_ir --json` 的 `terminal_count/degradations`、
  `samples.py add` 的 rc=1、审计的 `VERDICT=NO_DONOR/NO_PARAMIDX`、保存时的 `0x2`。

## 4 可砍清单（时间不够时，按此顺序砍）

| id | 为什么可砍 |
|----|------------|
| `D2` | `unlocks=0`：registry 没有 2 端子组件，只有 `visa.close`（本身 `NEEDS_NEW_PRIM`）将来可能需要 |
| `C6` | 与 `C5` 同签名；`C5` 采到后 `C6` 只需补一条登记（省 ~12 分钟） |
| `S3` | String 分支属 M5 机制验证，不阻塞 `python.exec_*` 装配 |
| `D7`/`D9` | 只在做 P1 `visa.*` 时需要；A 轴可先走 TCP 直连 |
| `D11` | **可能不必建**：S1/S2/S3 里就有 System Exec 调用节点，提取后先跑 `--require-arity 11`，已 `DONOR_AVAILABLE` 就跳过 |

**不可砍**：`Z1`（卡 6 类端子，砍它等于把 `visa.*`/`python.exec_*` 推迟一整轮）、
`C1`–`C3`（P0 组件的最小闭环）。

## 5 与 Lead 判断的差异（数据说话）

1. **「4 端子 donor 价值最高」在 donor 口径不成立**：4 端子 donor **已存在**
   （`gen/scan/refs/squares` uid=247，实测 4 端子、`param_idx_complete=1`），不需要采。
   它在**组件采样**口径成立：`C2`/`C3`/`C4` 三张 4 端子采样 VI 同时解锁 3 个 P0 组件。
2. **「11 端子 donor 最低」→ 采集口径不成立、装配口径成立**（见 §2 有效分论证）。
3. **String 三条不是纯 P1**：它们是 `C5`/`C6` **装配**的前置（`depends_on` 已标），
   但**不阻塞采样**（采样 VI 的 BD 是空的），所以排在 G2 之后、装配之前是安全的。
4. **`Z1` 应为 P0 第 1（已排）**，但**不要承诺「采了 zoo 就能装 System Exec」**：
   `call_plan` 还有 `UNSUPPORTED_LAYOUT(build)`——现有 call-site 骨架只支持「1 输出」或
   「1 输出 + 2 输入」，System Exec（11 端子、多进多出）即使类型齐了也装不上。
   类型样本与布局泛化是两条独立工作。

## 6 关键缺口：FP 控件样本需要「第二类登记形态」

Lead 建议的 `samples.py add --signature "<kind>:<dir>|..."` **当前不能用**：`tools/samples.py`
只从 **连接器** 推导签名（`labview-samples/v1`，`signature` 是端子 `(kind,direction)` 排序多重集），
而 `fp_control_zoo.vi` 按设计**不分配连接器**（它是控件工厂，不是 callee 样本），
`add` 会因「端子数 0 / 签名不匹配」失败。**本任务未改 `samples.py`**，下面给建议字段供拍板：

```json
{
  "schema": "labview-fp-samples/v1",
  "samples": [
    {
      "kind": "String",
      "direction": "input",
      "control_name": "String_in",
      "uid": 123,
      "type_id": 7,
      "flat_type_id": 12,
      "source_vi": "gen/templates/fp_control_zoo.vi",
      "verified_at": "2026-10-23T10:00:00+08:00",
      "host_version": "25.1f0"
    }
  ]
}
```

理由：`call_plan` 需要的是「按 kind 找到可克隆的 FP 控件对象（uid + 类型槽）」，
与「按连接器签名找可用 callee」是两个不同索引；混进同一个 `signature` 命名空间会让
`lookup` 语义变得不可判定（同一个 kind 既可能命中连接器也可能命 FP 控件）。
落地成本：`tools/samples.py` 加一个 `--kind-index` 子命令或独立 `tools/fp_samples.py`，
不改现有 `add/validate/lookup` 语义。

在此之前，`Z1` 的登记方式 = `vi_ir.py --json -o gen/verify/fp_control_zoo.ir.json`
（工单里用的就是这条），字段齐全、机器可读，只是还没有索引器消费它。

## 7 验收输出（实际命令）

```text
$ python -X utf8 tools\gui_collection_plan.py
GUI_COLLECTION_PLAN=WRITTEN D:\labviewAI\docs\GUI_COLLECTION_ORDER_zh.md items=16 minutes=109

$ python -X utf8 tools\gui_collection_plan.py --check
GUI_COLLECTION_PLAN=OK D:\labviewAI\docs\GUI_COLLECTION_ORDER_zh.md

$ python -X utf8 -m pytest tests\L0\test_gui_collection_plan.py -q
25 passed in 0.09s

$ python -X utf8 -m ruff check tools\gui_collection_plan.py tests\L0\test_gui_collection_plan.py
All checks passed!

$ python -X utf8 tools\compileall_check.py
COMPILE_CHECK=PASS files=155 fails=0 broken=6 (0.7s)
```

`broken=6` 是基线既有损坏 `.vbs`，本任务无新增（改动前后同为 6）。

**全仓门禁的诚实状态**：本任务开工时（21:37）`pytest -q` = `644 passed, 2 skipped`、
`ruff check .` = clean；**收尾时（21:48）全仓转红，但红点全在并行任务的文件上**，与本任务无关：

| 位置 | 现象 | 归属 |
|------|------|------|
| `tools/skeleton_build_spike.py:135` | ruff `B905 zip() without strict=` | 并行任务（21:41 新建） |
| `tests/L0/test_workorder.py`（12）、`test_comp_fab.py`（6）、`test_comp_bd_gap.py`（4）、`test_components.py`（3）、`test_plan_validate.py`（3）、`test_samples.py`（1）、`test_sampling_worksheet.py`（1） | 共 19 failed | 并行任务正在改 `components/registry.json`（组件数 14→19）与 `samples.json`，相关断言尚未同步 |

证据：`test_samples.py::test_validate_reports_p0_missing` 失败信息是
`assert 19 == 14`（`samples_needed`），即 registry 被并行扩到 19 个组件而旧测试仍断言 14。
`git status` 同时显示 `components/registry.json`、`gen/scripts/call_{gen,plan}.py`、
`tools/{comp_fab,workorder}.py` 均处于 `M` 状态。**本任务白名单不允许我改这些文件**，
故未修；建议由对应任务的 owner 统一修，或在合并窗口统一跑一次全量门禁。

## 8 未做 / 未验证（诚实边界）

1. **一项都还没真采**：工单是给用户一次性开机用的，本任务不碰 UI。所有「耗时」是估算，
   不是实测；`Z1` 的 16 对象清单是建议值，用户实际能放几对以 GUI 为准。
2. **`Z1` 的可行性依赖类型可读**：`vi_ir` 能否把每个控件读成 `NumFloat64/String/Path/…`
   取决于控件是标准类型；`ErrorCluster` 若用手拼 Cluster 会读成 `Cluster`（已写进失败判定）。
3. **「S1–S3 顺带补 11 端子 donor」是假设**：`donor_index` 的 roots 覆盖 `gen/extract`，
   理论上提取后就能收录 System Exec 的调用块；但块内 `paramIdx` 是否连续、块是否被
   `find_block` 正确切出，必须等真提取后跑 `--require-arity 11` 才知道（`[待验证]`）。
4. **16 项里有 8 项依赖 LabVIEW 在场**（`g2_required=true` 全部项）；离线能做的只有登记/
   校验命令，工单里已按「采集 → 离线登记 → 离线验证」拆开写。
5. **未做参数化的遗留**：`gen\scripts` 里的模板/生成器一处未改（本任务白名单也不允许），
   `Z1` 采到之后要把「骨架 FP 只有 3 个 NumFloat64」变成「按 kind 查样本表」，那是代码层任务。
