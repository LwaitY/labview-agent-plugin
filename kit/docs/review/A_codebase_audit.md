# A · 代码库静态审计报告（gen/scripts 架构与质量）

> 审计对象：`D:\labviewAI` —— "用代码直接生成可运行 LabVIEW VI" 的生成器工具链
> 审计方式：**只读**静态分析（Python AST 解析、全文检索、JSON/二进制头部读取、目录度量）；`lib\pylabview` 只按"被使用方式"评估，不逐行审计
> 审计约束：**未运行** `vibe.py`、`batch_run.py`、任何 `.vbs`、任何 LabVIEW COM 调用（LabVIEW 未启动，COM 会失败/假死）
> 证据格式：`相对路径:行号`（路径相对 `D:\labviewAI`）
> 时间/规模：58 个 `.py`（11,599 行）+ 22 个 `.vbs`，`gen\` 合计约 7.0 MB / 1,100 个文件

**结论一句话**：27/27 全绿的是一条真实成立的"模板改写 + 回提取自比对"路径；阻碍它走向"任意一句话 → 复杂 VI"的不是 LabVIEW 知识不足，而是 58 个脚本的工程化欠债——**无版本控制、回归闭环把"核心块缺失"判为"通过"、路径/常量/验证逻辑三重复制、不可再生数据资产与源码混放**。

---

## 摘要（六问速览）

| # | 问题 | 一句话结论 | 关键证据 |
|---|---|---|---|
| 1 | 模块职责地图 | 真正被复用的只有 5 个"库枢纽"，其余 38/58 个脚本不可达；主链路 `run.bat → vibe.py / batch_run.py → 13 个生成器 → pylabview → cscript+VBS → LabVIEW` | `gen\scripts\vibe.py:381-406`、`gen\scripts\diff_regress.py:28` |
| 2 | 重复与耦合 | 路径常量 4 种来源、16 处本地 `GEN = ...parent.parent`、14 份 cscript 封装、2 份 `_baseline_end`、常量表同文件两处定义；`diff_regress` 被 22 个模块当"工具库"import，已成隐性单体 | `gen\scripts\prim_gen.py:51,285`、`gen\scripts\vibe.py:319-327`、`gen\scripts\batch_run.py:57-67` |
| 3 | 代码质量缺陷 | 无裸 `except`（好），但 18 处 `except Exception` 吞异常、1 个核心调用无超时、`rmtree` 无校验、`eval`、路由顺序吞参数、宿主探测路径不存在（恒失效） | `gen\scripts\diff_regress.py:35`、`gen\scripts\vibe.py:410-411`、`gen\scripts\prim_gen.py:308-309` |
| 4 | 数据资产治理 | `gen\scan` 3.16 MB 是**不可再生**的派生物（源 VI 已不在库内），`gen\extract` 3.61 MB 是可再生的纯派生物；两者都与源码同级、无 schema、无指纹 | `gen\scripts\scan_prims.py:31`、`gen\scan\refs\*` 仅 11~23 个 XML/bin |
| 5 | 重构建议 | 先 `git init` + 加强回归断言（absent→fail），再抽 `lvibe/{config,verify,core,generators,knowledge}`；6 批落地，每批以 27 用例 + smoke 12 用例回归 | 见 §5 |
| 6 | 风险优先级 | **P0 4 条**（无 VCS、回归假绿、测试同源、资产不可再生），P1 9 条，P2 7 条 | 见 §6 |

---

## 目录

- [0. 方法与度量](#0-方法与度量)
- [1. 模块职责地图（问 1）](#1-模块职责地图问-1)
  - [1.1 主链路](#11-主链路)
  - [1.2 库枢纽：真正被复用的 5 个模块](#12-库枢纽真正被复用的-5-个模块)
  - [1.3 58 个脚本职责表](#13-58-个脚本职责表)
  - [1.4 可达性：20 可达 / 38 不可达](#14-可达性20-可达--38-不可达)
  - [1.5 22 个 .vbs 的宿主接口](#15-22-个-vbs-的宿主接口)
- [2. 重复与耦合（问 2）](#2-重复与耦合问-2)
- [3. 代码质量缺陷（问 3）](#3-代码质量缺陷问-3)
- [4. 数据资产治理（问 4）](#4-数据资产治理问-4)
- [5. 重构建议（问 5）](#5-重构建议问-5)
- [6. 风险清单与优先级（问 6）](#6-风险清单与优先级问-6)
- [附录 A 度量与复现](#附录-a-度量与复现)
- [附录 B 未覆盖范围](#附录-b-未覆盖范围)

---

## 0. 方法与度量

**方法**：① 对 `gen\scripts\*.py` 全部做 `ast.parse` 提取 docstring / 顶层函数 / import / 异常处理模式；② 以 `vibe.py`、`batch_run.py` 为根做本地模块 BFS 求可达性；③ 全文检索关键模式（路径常量、cscript、subprocess、eval、硬编码盘符）；④ 目录级度量（文件数/体积/.vi 分布）；⑤ 只读 `docs\*.md` 与 `gen\verify\batch_20261021_225353.json` 作为既有结论对照。

| 度量 | 值 | 备注 |
|---|---|---|
| `.py` / `.vbs` | 58 / 22 = 80 个文件 | 与 `docs\PACKAGE_MANIFEST.md:28` 的"80 个文件"一致 |
| Python 行数 | 11,599 行 | 全部可 `ast.parse`（0 语法错） |
| 最大文件 | `prim_gen.py` 643 行、`while_gen.py` 621、`subvi_gen.py` 608、`batch_run.py` 607、`vibe.py` 606 | 5 个"巨脚本"占总量 27% |
| `def main(` | 54 处 / 54 文件 | 4 个脚本无 main（工具函数型） |
| `def build(` | 14 处 / 14 文件 | 但**返回契约有 3 种**（tuple3 / 单值 / None） |
| `argparse` | 82 处 / 40 文件 | 其余 18 个脚本用 `sys.argv` 或纯函数 |
| `except Exception` | 18 处 / 8 文件 | 裸 `except:` **0 处**（好习惯） |
| `subprocess.` | 19 行 / 16 文件 | 仅 `diff_regress.py:35` 无 `timeout` |
| `ET.fromstring` | 23 处 / 17 文件 | 生成后自校验 XML 合法性 |
| `.vi` 文件 | **全库仅 47 个**：`gen\templates` 15、`gen\out` 32 | `gen\out` 是生成物；`gen\scan\refs` 的 donor 已无 `.vi` |

---

## 1. 模块职责地图（问 1）

### 1.1 主链路

```
run.bat                                  # set PYTHONIOENCODING/PYTHONUTF8 -> python gen\scripts\vibe.py %*
└─ gen\scripts\vibe.py (run|list|smoke)
   ├─ detect_route(req, expr)            vibe.py:163-188   关键词顺序链 → 10 类路由
   ├─ dispatch(route, ...)               vibe.py:381-406   if/elif 11 分支
   │  ├─ expr    → prim_gen.build + prim_gen.run_read           (骨架 + 原语节点)
   │  ├─ op      → prim_gen.build                               (1050_103 加法等)
   │  ├─ loop    → loop_gen.build                               (克隆 add 样本成 For)
   │  ├─ while   → while_gen.build
   │  ├─ array / array_product → array_gen.build
   │  ├─ case    → case_gen.build
   │  ├─ subvi   → subvi_gen.build
   │  ├─ disable → disable_gen.build
   │  └─ maxmin  → maxmin_gen.build
   ├─ 各生成器 → diff_regress.run_pylabview()  → pylabview\readRSRC.py 重建 .vi
   ├─ 各生成器 → subprocess.run([CSCRIPT, "//Nologo", x.vbs, ...]) → LabVIEW COM 运行/保存
   └─ write_detail() → gen\verify\vibe_<name>.json

gen\scripts\batch_run.py (run|list)      # 27 用例回归：生成→回提取(rdx)→UID 图→运行→报告
├─ 13 个生成器 + prim_gen（netlist 内联）
├─ diff_regress.run_pylabview（回提取/重建）
├─ uid_graph.analyze（悬空/重复 UID）     batch_run.py:46, 298
└─ gen\verify\batch_<ts>.json/.md         batch_run.py:528
```

`lib\pylabview` 的角色：**唯一**的 RSRC/XML/heap 读写实现，被 27 个脚本以 `run_pylabview()`（子进程）或直接 import 的方式使用；项目自身**没有**对 heap 结构做任何封装，生成器全部"拿字符串/XML 段落做外科手术"（见 §2.2）。

### 1.2 库枢纽：真正被复用的 5 个模块

按"被其它脚本 import 的次数"排序（AST 实测）：

| 模块 | 入度 | 提供的实际 API | 性质 |
|---|---|---|---|
| `diff_regress.py` | **22** | `GEN_DIR`、`run_pylabview()`、`compare_dirs()`、`CORE_BLOCKS` | 名为"回归工具"，实为**全局路径常量与重建器** |
| `prim_gen.py` | **20** | `build()`、`run_read()`、`log`、`make_signal_lines`、`normalize_vi`、`Allocator`、`reindent` | 事实上的 **heap 编辑 SDK** |
| `clip_add_prim.py` | **16** | `find_block`、`INDENT_OF`、`ordered_uids`、`UID_ATTR`、`FP_TERMS` 邻近常量 | 名为"实验 1"，实为**XML 块定位 SDK** |
| `lvibe_config.py` | **15** | `GEN_DIR`、`cscript()`、`labview_dir()`、`pylabview_dir()` | 唯一配置层（但见 §2.1 复制） |
| `fixtext.py` | **7** | `encode_lv()`、`decode_lv()` | mac_roman 编码中转 |

生成器之间几乎**只有**这三种依赖方向：`*_gen → clip_add_prim`、`*_gen → prim_gen`、`*_gen → diff_regress`。这既是当前可维护性的最大隐患，也是重构时最容易切开的三条缝（§5）。

### 1.3 58 个脚本职责表

> 状态列：**入口**＝被 run.bat/人直接调用；**库**＝被 import；**CLI**＝独立命令行工具；**实验**＝一次性验证脚本；**死码**＝无人调用且不承载结论

**G1 入口与编排（2）**

| 脚本 | 职责 | 调用方 / 状态 |
|---|---|---|
| `vibe.py` | 中文一句话：路由 10 类 → 生成器 → 运行验证 → 写 `gen\verify\vibe_*.json/.md` | `run.bat`；**入口**（606 行，10 路由 + 12 冒烟用例） |
| `batch_run.py` | 27 用例批量回归：生成→回提取→UID 图→运行→报告 | 人工/CI 候选；**入口**（607 行，`CASES` 27 条） |

**G2 生成器（16）**

| 脚本 | 职责 | 调用方 / 状态 |
|---|---|---|
| `prim_gen.py` | 通用原语生成器：netlist→骨架 VI→重建→可选运行（T1-③） | 20 个模块 import；**库** |
| `flow_gen.py` | JSON DAG / 表达式 → 多输入 VI（T4，≥3 输入） | vibe、batch_run；生成器 |
| `loop_gen.py` | For 循环（克隆 add 样本，含内部图/隧道，T3） | vibe、batch_run |
| `while_gen.py` | While 循环（克隆 `while_template`，T10） | vibe、batch_run |
| `case_gen.py` | 布尔 Case 结构（T6b） | vibe、batch_run |
| `nest_gen.py` | For 内嵌 Case（嵌套模板法，T24） | batch_run |
| `array_gen.py` | 数组求和处理（T11，`extract\array_sum_template`） | vibe、batch_run |
| `maxmin_gen.py` | Array Max & Min（1907_203，P1b） | vibe、batch_run |
| `disable_gen.py` | Diagram Disable Structure（S1） | vibe、batch_run |
| `subvi_gen.py` | 子 VI 调用（T6c，3 端子模板法） | vibe、batch_run、call_gen |
| `call_gen.py` | 调用任意 3 端子 vi.lib 子 VI（T25） | batch_run |
| `file_gen.py` | 文件读写（模板法，规避 polyIUse 6503） | batch_run |
| `skeleton_gen.py` | FP 控件三件套 + BD 端子骨架（T5） | **仅 `vi_edit` import**；半死码 |
| `backport.py` | 跨版本回退：改版本标号→重建（T7b） | batch_run |
| `nest_fix.py` | 离线落盘嵌套模板（修模板用） | 无人调用；CLI |
| `nest_check.py` | 嵌套模板结构核对 | `nest_fix` import；CLI |

**G3 文件级编辑与实验（11）**

| 脚本 | 职责 | 状态 |
|---|---|---|
| `vi_edit.py` | 通用 VI 编辑：dump 端子/wire、改常量/描述 | CLI；**仅 `skeleton_gen` 依赖**，反向孤立 |
| `rebuild_verify.py` | 编辑后"重建 + 再提取 + 差分"验证 | CLI（死码） |
| `clip_add_prim.py` | 实验 1：克隆加法节点 → 提供块定位 SDK | **库**（16 入度） |
| `clip_add_wire.py` | 实验 2：克隆节点接入电路（连线编辑） | 实验 |
| `clip_wire2.py` / `clip_wire_h.py` | 实验 2-D1 / 2-H2：补全悬空接线 | 实验 |
| `clip_dup_test.py` | 附加实验：克隆时不换 uid | 实验 |
| `gen_adder.py` | 实验 3 生成器 v0（输入 A+B） | 历史实验 |
| `clone_signal.py` | 克隆 signal 并改终点（连线生成核心） | 被 `clip_*` 用；CLI |
| `branch_signal.py` | 给 signal 追加分支端子 | CLI |
| `fix_wire_table.py` | 改指定 signal 的 `compressedWireTable` | CLI |

**G4 知识与扫描资产生产（12）**

| 脚本 | 职责 | 状态 |
|---|---|---|
| `scan_prims.py` | 遍历 VI 提 BDHb 原语 → `catalog_*.json` | 被 `subvi_pick` import；**硬编码库外路径** |
| `scan_nodes.py` | propNode/invokeNode 样本 → `node_samples*.json` | 被 `inspect_types` import |
| `probe_batch.py` / `probe_batch2.py` | 批量生成探针 VI 测原语行为（T1-③） | 一次性 |
| `subvi_pick.py` | 候选 iUse 节点端子类型分析 | CLI |
| `inspect_prim.py` / `inspect_types.py` | catalog 原语解剖 / 类型表检查 | CLI |
| `catq.py` | catalog 查询（手搓 CLI，无 argparse 参数校验） | CLI |
| `block_extract.py` | 从 BDHb 抽 XML 块 | CLI |
| `structure_kit.py` | 结构 donor 登记 + `inventory()` → `structure_inventory.json` | **无人调用**（死码，但含 9 个 donor 映射） |
| `t6c_baseline.py` | 生成 `gen\verify\t6c_baseline.json` 黄金值 | CLI |
| `liuse_dump.py` | LIvi/VIVI 与 iUse 调用节点打印 | CLI |

**G5 诊断与分析小工具（12）**

| 脚本 | 职责 | 状态 |
|---|---|---|
| `wire_oracle.py` | wireTable 受控几何样本：生成→运行→反推表值 | CLI；**不被主线调用** |
| `wire_samples.py` | 从 extract 收集 signal 端点/路径样本 | CLI |
| `wire_analyze.py` / `wire_raw.py` / `wire_dbg.py` | wireTable 数据集分析 / 原始字节 / 字段 dump | 诊断 |
| `stats_signals.py` | 统计 signal 端点与扇出 | 诊断 |
| `trace_label.py` | 沿信号追踪对端对象 | 诊断 |
| `uid_graph.py` | UID 引用图：悬空/重复检测 | **被 `batch_run.py:46,298` 复用**（唯一） |
| `max_uid.py` | 扫描 XML uid 使用（验证 MUID 语义） | 诊断 |
| `compare_two_dirs.py` / `diff_file.py` | 目录/文件差分 | 小工具 |
| `normalize_lf.py` | CRLF→LF | 小工具 |

**G6 文本/编码/核心库（5）**

| 脚本 | 职责 | 状态 |
|---|---|---|
| `diff_regress.py` | 回提取差分回归（阶段 0）+ 全局路径常量 | **库**（22 入度） |
| `lvibe_config.py` | 包根 / LabVIEW / pylabview / cscript 解析 | **库**（15 入度） |
| `fixtext.py` | UTF-8 ↔ mac_roman 中转的中文编码修复 | **库**（7 入度） |
| `gen_verify_vbs.py` | 生成 UTF-16 编码的验证 VBS（内嵌中文控件名） | 生成工具 |
| `rot_probe.py` | ROT 诊断探针：`win32com.client.GetActiveObject` 直连 COM | 一次性 |

### 1.4 可达性：20 可达 / 38 不可达

以 `vibe.py`、`batch_run.py` 为根做传递闭包（本地模块 import）：

```
可达 20：
  vibe.py ─┬─ flow_gen loop_gen while_gen case_gen array_gen maxmin_gen
           ├─ disable_gen subvi_gen prim_gen
           └─ diff_regress → (pylabview 子进程)  lvibe_config  fixtext  backport?
  batch_run.py ─┬─ 13 生成器（上列 + call_gen nest_gen backport file_gen）
                ├─ prim_gen  diff_regress  lvibe_config
                └─ uid_graph
```

> 注：`clip_add_prim` 通过生成器间接可达；`fixtext` 通过 `skeleton_gen/file_gen` 可达。

**不可达 38 个**（按性质分组，均为"只被人工调用或完全无人调用"）：

| 分组 | 脚本 | 说明 |
|---|---|---|
| 实验/历史（5） | `clip_add_wire clip_dup_test clip_wire2 clip_wire_h gen_adder` | 命名即"实验 N"，结论已固化到 `prim_gen`，可归档 |
| 侦察/诊断（11） | `wire_analyze wire_raw wire_dbg wire_samples wire_oracle stats_signals trace_label max_uid diff_file normalize_lf compare_two_dirs` | 一次性侦察工具；`wire_oracle`/`wire_samples` 承载 wireTable 推导知识，**不应直接删** |
| 离线修模板（6） | `nest_fix nest_check rebuild_verify vi_edit skeleton_gen fix_wire_table` | 模板/文件的"外科手术"工具，与主线无耦合 |
| 知识与扫描（10） | `scan_prims scan_nodes probe_batch probe_batch2 subvi_pick inspect_prim inspect_types catq block_extract liuse_dump` | 资产生产链；**是 `gen\scan\*.json` 的唯一来源**（§4） |
| 其它（6） | `structure_kit t6c_baseline clone_signal branch_signal rot_probe gen_verify_vbs` | 结构知识登记 / 黄金值生成 / COM 直连诊断 |

**判断**：不可达 ≠ 可删。其中 22 个（知识/扫描/黄金值/编码/结构）承载**无法从代码重建的领域知识**，应迁入 `lvibe/knowledge` 与 `tools/`；真正可归档的是 5 个 `clip_*`/`gen_adder` 实验与 8 个一次性侦察脚本。

### 1.5 22 个 .vbs 的宿主接口

11 个被 Python 引用，11 个无人引用（含通道 B/MCP 遗留的 `gai_*.vbs`）：

| 被引用 | 引用者 | 用途 |
|---|---|---|
| `verify_expr.vbs` | `prim_gen.py:46` | 运行标量 VI，输出 `RESULT=` |
| `verify_array.vbs` | `array_gen.py:35`、`batch_run.py`、`vibe.py:49` | 数组求和/乘积，中文控件名"数组/数值" |
| `verify_multi.vbs` | `call_gen.py:41`、`flow_gen.py`、`nest_gen.py` | 多输入/嵌套运行 |
| `verify_disable / verify_maxmin / verify_file_write / verify_file_read` | 各自 `*_gen.py` | 结构/最值/文件验证 |
| `save_vi.vbs` | `prim_gen.py:47`、`wire_oracle.py:25` | COM 打开+保存（归一化） |
| `open_vi.vbs`、`run_vi.vbs` | `backport.py`、`skeleton_gen.py` | 打开/运行 |
| `t6c_base_run.vbs` | `t6c_baseline.py` | 生成黄金值 |

无人引用：`control_rw create_lv gai_probe gai_test1 gai_test2 hold_lv probe_lv show_vi t5_run3 verify_adder verify_expr2`。**11/22 是死资产**，与"只保留能回归的验证器"目标冲突。

---

## 2. 重复与耦合（问 2）

### 2.1 路径常量：一个概念，四种写法，N 份拷贝

| 常量 | 权威定义 | 复制情况 |
|---|---|---|
| `GEN_DIR`（`gen\` 根） | `diff_regress.py:28` `GEN_DIR = Path(__file__).resolve().parent.parent` | **16 个脚本各自重写**为 `GEN = Path(__file__).resolve().parent.parent`：`catq.py:19`、`clip_add_prim.py:27`、`clip_add_wire.py:27`、`clip_dup_test.py:18`、`clip_wire2.py:23`、`clip_wire_h.py:23`、`flow_gen.py:35`、`gen_adder.py:29`、`inspect_prim.py:12`、`probe_batch.py:23`、`probe_batch2.py:21`、`scan_nodes.py:23`、`scan_prims.py:30`、`wire_analyze.py:9`、`wire_oracle.py:21`、`wire_samples.py:21`；另有 `lvibe_config.py:15`、`t6c_baseline.py:20` |
| `SCRIPTS_DIR` | `lvibe_config.py:14` | 生成器通过 `sys.path.insert(0, str(Path(__file__).resolve().parent))` 重复 35+ 次（靠"同目录即脚本目录"隐式假设） |
| `CSCRIPT` | `lvibe_config.py:66` `cscript()` | **14 个文件**各有 `CSCRIPT = str(_lv_cscript())`：`array_gen:34 backport:31 batch_run:44 call_gen:43 disable_gen:35 file_gen:35 flow_gen:41 maxmin_gen:27 nest_gen:28 prim_gen:44 skeleton_gen:34 vibe:48 wire_oracle:24 t6c_baseline:18` |
| `TEMPLATE_DIR` / `VERIFY_VBS` | 无统一层 | 每个生成器自带：`array_gen.py:31-32,35`、`disable_gen.py:32-33`、`file_gen.py:37-38`、`maxmin_gen.py:28`、`nest_gen.py:26`、`prim_gen.py:46-49`、`skeleton_gen.py:35`、`wire_oracle.py:25` |

后果：迁移/打包时必须逐个改；`lvibe_config` 的 `CFG = load()`（`lvibe_config.py:33`）反而是**唯一**正确的单点，却没被用满。

### 2.2 heap/RSRC 操作：没有 heap 模型层，全是字符串手术

`lib\pylabview` 只提供"读/重建"，**没有**对象级 API。于是每个生成器都自己实现同样的六件事：

1. **块定位**：`find_block(lines, uid)` / `INDENT_OF` —— 定义在"实验脚本"`clip_add_prim.py`，被 16 个模块 import；
2. **uid 分配**：`Allocator`（`prim_gen.py:114`，从 MUID+1 递增）+ 各脚本的 `max(MUID)+1` 重算（`scan_prims.py` 等）；
3. **TypeID 顺延**：`prim_gen.py` 内 `<TypeDescSlice Count>` 自增 + 注释行重写（`prim_gen.py:480-484`），`subvi_gen.py`/`call_gen.py` 有各自的近似实现；
4. **signal 构造**：`make_signal_lines`（`prim_gen.py:249`）被 `file_gen.py:32` 等复用，但 `clip_add_wire.py`/`clone_signal.py` 另有一套 termList 拼接；
5. **XML 合法化**：`ET.fromstring` + 元素计数校验，17 个文件各写一遍（`prim_gen.py` 一处、`subvi_gen.py` 一处…）；
6. **写盘归一化**：`run_pylabview()`（`diff_regress.py:33`）+ `normalize_vi()`（`prim_gen.py:262`）+ `save_vi.vbs` 三条路径并存。

### 2.3 常量表与魔法数字：同一张表两处定义

| 常量 | 位置 | 问题 |
|---|---|---|
| `FP_TERMS = {"IN_A": 62, "IN_B": 89, "RESULT": 203}` | `prim_gen.py:51`，**又**在 `prim_gen.py:285` 手工重写一遍 | 同文件内重复，改一处必错 |
| 原语 key → 连线表（`"add": ("1050_103", [[...]])`…） | `vibe.py:126-135`（`OP_TABLE`），`batch_run.py` 的 `build_prim_add` 等又内联一份 | 两套"标准答案" |
| `{4: 102, 7: 170, 6: 119}.get(a)` | `vibe.py:327` 与 `batch_run.py:66` | 完全重复的兜底魔数 |
| 常量样本 `uid=228` | `prim_gen.py:204` `fb(lines, 228)`、`:243-244` | "从 `add_BDHb.xml` 取常量块" 的隐式契约 |
| wireTable 占位 `"0208"` / 黄金串 | `prim_gen.py:249,451-452`、`array_gen.py`、`subvi_gen.py` | 几何编码的魔法字节被硬编码在生成器里 |
| 类型码 `{"NumFloat64":3,"Boolean":6}`、`NEW_SLOT_START=7`、`1903_210/1904_211` | `prim_gen.py:52-53`、`vibe.py:283-284` | 无命名常量文件 |

### 2.4 验证逻辑：14 份 cscript 封装 + 2 份基线函数

- **VBS 调用封装**：`subprocess.run([CSCRIPT, "//Nologo", str(VBS), ...], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=...)` —— 16 个文件 19 处，timeout 分别取 60/120/180/**无**（`diff_regress.py:35`），输出解析有 `re.search(r"RESULT=")`、`"RUN_OK" in out`、`VERDICT` 三种写法。
- **`_baseline_end()`**：`vibe.py:319-327` 与 `batch_run.py:57-67` **逐字重复**（含同一组魔数），且 `vibe.py:335-337`、`batch_run.py:118,125-127`（子 VI 用例）都靠它拿"期望值"；`batch_run.py:222,229,236`（文件用例）则直接把期望值写成 `None`，等于不比较。
- **运行结果判定**：`prim_gen.py:546-547` 的 `err` 用 `"no" in out` 判断（见 §3.1）。

### 2.5 CLI 样板

82 处 `argparse` 调用、54 个 `def main()`，每个生成器都是 "`add_argument(--name) add_argument(--no-normalize) → build() → print(路径)`" 的复制；4 个生成器（`flow_gen`、`nest_gen`、`disable_gen` 等）甚至有 `--netlist-json` 的参数名分叉。

### 2.6 `structure_kit` / `wire_oracle` / `uid_graph` 复用评估

| 模块 | 行数 | 是否被复用 | 结论 |
|---|---|---|---|
| `uid_graph.py` | 218 | **是**：仅 `batch_run.py:46,298` 的 `stage_uid` | 质量最好的工具模块（纯函数、无项目内 import），应升级为 `verify/uid_graph.py` |
| `structure_kit.py` | 172 | **否**：0 个 import，只有 3 个手工子命令 | 死码，但 `DONORS`（`structure_kit.py:49-60`）登记了 9 个结构 donor，是**唯一的结构知识清单**，必须迁入 knowledge 层而不是保留脚本 |
| `wire_oracle.py` | 187 | **否**：0 个 import | 死码，但"受控几何样本→反推 wireTable"是**唯一**能解释 `"0208"` 的方法论，应迁入 `tools/` 并文档化 |

**耦合结论**：本项目名义上是"生成器集合"，实际上是"以 `diff_regress.GEN_DIR` 为根、以 `prim_gen` 为 SDK、以 `clip_add_prim` 为 XML 工具箱的单体"。共 20 个模块直接 import `prim_gen`（其中 11 个是生成器），复用其内部函数（`log`、`make_signal_lines`、`normalize_vi`），任何 heap 语义调整都会波及全部生成器——这是重构必须先解决的结构问题。

---

## 3. 代码质量缺陷（问 3）

### 3.1 错误处理

| 缺陷 | 证据 | 影响 |
|---|---|---|
| `except Exception` 无差别吞 | `lvibe_config.py:28-29`（config.json 损坏→静默回落默认值）、`vibe.py:418-419`（`check_host` 吞一切）、`prim_gen.py:334-342`（生成异常记录后继续返回 False）、`batch_run.py:457-459`（`traceback.format_exc()[-500:]` 截断） | 故障点丢失；配置写错不报错 |
| 失败自动重试掩盖瞬时故障 | `batch_run.py:463-464` `time.sleep(60)` 后重试 1 次 | "COM 未开/VI 服务器未勾选"会变成 60 s 静默等待 |
| 判定逻辑错误 | `prim_gen.py:547` `"err": ("RUN_ERR" in out or "no" in out and "RUN_OK" not in out)` | `"no"` 会命中任意含 "no" 的文本（如 `Nologo`），err 判定不可信 |
| 死变量 | `batch_run.py:471` `gen_ok = True` 后 `:474 if not gen_ok` 永不成立 | 生成失败分支不可达 |
| 缺少超时 | `diff_regress.py:33-46` `run_pylabview()` 无 `timeout` | **核心回归工具**在 COM 假死时永久阻塞（本项目已知风险） |

**好的一面**：裸 `except:` 为 0；`prim_gen.py:459-468` 生成后做 `ET.fromstring` + 元素计数校验，是少量"防御性正确"的代码。

### 3.2 硬编码绝对路径与 Windows-only

```
gen\scripts\scan_prims.py:31:  READRSRC = Path(r"D:\Users\user\Documents\Default Project\labview-vibe\pylabview\pylabview\readRSRC.py")
gen\scripts\wire_dbg.py:8:     PYLAB = Path(r"D:\Users\user\Documents\Default Project\labview-vibe\pylabview")
gen\scripts\wire_raw.py:12:    PYLAB = Path(r"D:\Users\user\Documents\Default Project\labview-vibe\pylabview")
```

这 3 处指向**另一台机器/另一个目录**（`labview-vibe`），在本机 `D:\labviewAI` 下必然失效：`scan_prims.py` 是 `catalog_*.json` 的唯一生产者 → **当前环境无法重建原语目录**。这是 §4 的硬约束。

其余 Windows-only 假设（可接受但需集中）：`cscript.exe` 32 位（`lvibe_config.py:20` 默认 `SysWOW64`）、中文控件名硬编码在 VBS 与命令行（`vibe.py:271-278` 传 `"数组"`/`"数值"`）、`utf-16` VBS 文件、路径反斜杠。

### 3.3 魔法数字

- uid/槽位：`FP_TERMS` 62/89/203（`prim_gen.py:51`）、常量样本 228（`:204`）、`NEW_SLOT_START=7`（`:53`）、`MUID+1`（`:321`）；
- 原语键：`"1050_103"`（add）、`"1903_210"`/`"1904_211"`（`vibe.py:281,291`）、`"1907_203"`（maxmin）、`"1051_104"~"1056_108"`（`prim_gen.py:15`、`probe_batch2.py:94-104`）；
- 几何：`[400,430]` 默认坐标（`prim_gen.py:178,231`、`vibe.py:241`）、`(430,240)`（`case_gen.py:67`、`vibe.py:304`）、`(430,300)`（`subvi_gen.py:140`、`vibe.py:331`）；
- 编码字节：`"0208"`、`"07000800000500032B363D468640"`（`prim_gen.py:452`）；
- 兜底期望值：`{4: 102, 7: 170, 6: 119}`（`vibe.py:327`、`batch_run.py:66`）。

这些数字**每一条都是一个未写下来的 LabVIEW 格式契约**，散落在 20 个文件里，没有一处集中文档化——这正是"能跑但不敢改"的根因。

### 3.4 全局可变状态

- `setup_check.py:17,20-23`：模块级 `OK = True` + `global OK` 的累加式检查器（单文件脚本，影响小）；
- `lvibe_config.py:33`：`CFG = load()` 在 import 时求值 → 进程内配置不可变，测试无法注入；
- 各脚本模块级 `GEN_DIR`/`CSCRIPT`/`TEMPLATE_DIR`（§2.1）→ 想跑"同一生成器对两个不同仓库根"必须起新进程。

### 3.5 subprocess / VBS：注入面小，超时面不一致

- 19 处 `subprocess.*` **全部为 argv 列表形式，无 `shell=True`、无 `os.system`**（全文检索确认）→ 命令注入面基本为零；
- 真正的风险是**超时与编码策略不一致**：60/120/180/无 四档 timeout，`encoding="utf-8"` 与 `errors="replace"` 有的写有的不写；`diff_regress.py:35` 无超时（§3.1）；
- 另一处隐患：`prim_gen.normalize_vi()`（`:262`）与 `file_gen._py_read()`（`:199-216`）**直接通过 COM 调 LabVIEW**（`dynamic.Dispatch` + `_oleobj_.Invoke`），绕过 VBS 层，既无超时也无 VI 关闭 → COM 假死时无补救。

### 3.6 编码处理

- VBS 以 **UTF-16LE** 写入（`gen_verify_vbs.py`），命令行中文以 argv 传给 `cscript`（依赖系统代码页）；Python 侧 `encoding="utf-8", errors="replace"`；
- `run.bat` 靠 `set PYTHONIOENCODING=utf-8` + `PYTHONUTF8=1` 兜底 → **绕过 run.bat 直接 `python gen\scripts\vibe.py` 时中文输出可能乱码/失败**；
- 源码已有 U+FFFD 残留：`gen_verify_vbs.py` 首行 docstring（"验�? VBS"）、`t6c_baseline.py` docstring（"被�? VI"）；`fixtext.py` 用 mac_roman 中转，说明历史上经历过编码迁回。

### 3.7 其他逻辑风险

| 风险 | 证据 | 说明 |
|---|---|---|
| `eval` 表达式执行 | `vibe.py:118` `float(eval(expr, {"__builtins__": {}}, env))` | 加字符白名单（`vibe.py:71-72`）+ 空 `__builtins__`，风险低；但 `--expr` 直通，等于"以本项目进程权限执行受限 Python 表达式"，不适合远程/多用户场景 |
| 路由顺序吞参数 | `vibe.py:163-188` | 关键词链命中即返回，"For 循环 100 次累加"只得到 `loop` 路由，`100` 被丢弃（`loop_gen` 用固定向量） |
| 永真判断 | `vibe.py:480` `if route == "expr" and ("num" not in values)` | `values` 中从无 `"num"` 键（有 `nums`）→ 条件恒真，为笔误/死逻辑 |
| 目录删除无校验 | `prim_gen.py:308-309` `shutil.rmtree(out_dir)` | `out_dir = GEN_DIR/extract/<name>`，`name` 来自 CLI；`vibe.py:487` 做了 `re.sub` 消毒，但直接调 `prim_gen.build(name=...)` 时无校验 |
| 宿主探测失效 | `vibe.py:50,410-411` | `HOSTCHECK_VBS = SCRIPTS/"tmp"/"probe_version.vbs"`；`gen\scripts\tmp` 不存在、全库无此文件 → 恒返回 `None`，smoke 报告永远写"宿主 None" |
| 复用私有 API | `batch_run.py:432` 调 `flow_gen._run_multi()` | 跨模块使用 `_` 私有函数 |
| 命令解析手写 | `catq.py` 等 18 个脚本用 `sys.argv` 手工解析 | 参数错误表现为 `IndexError` 而非用法提示 |

---

## 4. 数据资产治理（问 4）

### 4.1 清单与分类

| 类别 | 位置/文件 | 体积 | 可再生性 |
|---|---|---|---|
| **领域知识（半源数据）** | `gen\scan\catalog_examples3.json`（968 KB）、`catalog_vilib2.json`（871 KB）、`catalog_seed3.json`（145 KB）、`node_samples.json`（129 KB）、`node_samples_core.json`（46 KB）、`subvi_candidates.json`（57 KB）、`gai_objects.txt`（24 KB）、`terminals_index.json`（12 KB）、`prim_lib.json`（10 KB） | 合计 ~3.0 MB / 64 文件 | **不可再生**：由 `scan_prims.py:31`（指向库外 `labview-vibe` 目录）与 `scan_nodes.py`（需 LabVIEW COM + 手工建样本 VI）生成 |
| **节点目录（人工核对）** | `gen\scan\terminals_index.json`、`prim_lib.json`、`T1_CATALOG.md` | 25 KB | 需人工/历史结论 |
| **结构知识** | `gen\scan\structure_inventory.json`（15 KB，`structure_kit.inventory()` 产出）、`gen\scan\refs\{case1,distcallee,iuse1,iuse3,squares}`（11~23 个 XML/bin） | ~40 KB | **半可重建**：inventory 可重扫 extract；refs donor **已无原始 .vi**（全库 47 个 .vi 全在 templates/out） |
| **纯派生物** | `gen\extract\` 800 文件 / 3.61 MB（每个模板一对 `*_BDHb.xml/_FPHb.xml/*_VITS.bin/...`） | 3.61 MB | **可重建**：`pylabview\readRSRC.py -i -x <template.vi>` |
| **运行产物** | `gen\verify\` 99 文件 / 155 KB（每用例 `*_rdx.log`、`*_rebuild.log`、`*_report.json`、`batch_<ts>.json/.md`）、`gen\out\` 32 个 .vi/155 KB、`gen\tmp\` 25 文件、`gen\manifests\` 14 个 json | ~0.5 MB | 可重跑；但 `batch_20261021_225353.json`（27/27）是唯一"质量证据"，须保留 |

### 4.2 关键判断

1. **`gen\scan` 是"事实上不可再生的源数据"，却按派生物对待**：库内 `.vi` 只有 47 个（`gen\templates` 15 + `gen\out` 32），`scan\refs` 的 5 个 donor 只剩 XML/BIN。`catalog_examples3.json`（968 KB）的生成器 `scan_prims.py` 甚至指向**不存在的历史路径** → 在本机无法重建，删掉即永久丢失。
2. **`gen\extract` 是可再生的，却与源码同级存放**：800 个文件由 `gen\templates\*.vi` 经 pylabview 抽取得到（`diff_regress.py`/`pylabview readRSRC` 可一键重建），不应进版本控制主目录（应 gitignore 或 `build/cache`）。
3. **无 schema、无指纹、无来源**：`catalog_*.json` 的字段结构只由 `catq.py`/`inspect_prim.py` 的下标访问隐式定义（如 `sample["prim"]`、`obj["uid"]`），没有 JSON Schema；文件名带批次时间戳（`batch_20261021_225353.json`、`vibe_smoke_20261021_222001.*`）把"版本"退化成文件名。
4. **运行产物污染工作目录**：`gen\out\` 32 个 `.vi`、`gen\verify\` 99 个文件均为每次运行新建，无清理策略（`batch_run.py:528` 只写不删）。

### 4.3 建议（治理）

```
data\                         # 只读、进版本库、带 MANIFEST
  prim_catalog\catalog_examples3.json        # + schema 校验
  node_samples\node_samples_{core,}.json
  terminals\terminals_index.json
  donors\{case1,distcallee,squares,...}\     # 含原始 .vi（若能找回）或明确标注"仅 XML"
  baselines\t6c_baseline.json
  MANIFEST.json                 # 每项: sha256 + 来源命令 + LabVIEW/pylabview 版本 + 生成日期
build\cache\extract\            # gitignore，可由 templates 重建
artifacts\verify\<ts>\           # 运行产物，保留最近 N 批
```
配套：`tools\rebuild_assets.py`（把 `scan_prims`/`scan_nodes`/`structure_kit` 的入口收拢，并在缺失源 VI 时明确报错而不是静默产出空 catalog）。

---

## 5. 重构建议（问 5）

### 5.1 目标分层

```
lvibe\
  config.py        # 唯一路径/超时/编码/环境变量来源（吸收 lvibe_config + 16 处 GEN）
  core\
    heap.py        # 封装 pylabview：read/write、uid 分配、TypeID 顺延、signal 构造
    blocks.py      # find_block/INDENT_OF/ordered_uids（从 clip_add_prim 提取）
    types.py       # 类型码/端子表/原语键（消灭 62/89/203/1050_103/0208 散落）
  knowledge\
    primitives.py  # catalog_*.json 的加载 + schema
    structures.py  # structure_kit.DONORS 迁入
    wires.py       # wireTable 推导（wire_oracle 方法论文档化）
  generators\
    base.py        # 统一 build() → BuildResult(ok, vi, out_dir, rows, err)
    flow.py loop.py while_case.py array.py subvi.py file.py nest.py primitive.py
  verify\
    runner.py      # 唯一 cscript 封装：timeout/encoding/重试/注入参数化
    diff.py        # diff_regress（加强断言）
    uid_graph.py   # 从 uid_graph.py 升级
    baseline.py    # 唯一 _baseline_end
  cli\
    vibe.py batch.py     # 两个入口合到同一 CLI 包，共用路由注册表
tools\              # scan_*/probe_*/wire_*/nest_fix/rebuild_verify：不进运行时
data\               # §4.3
```

### 5.2 现有 → 目标映射（合并/淘汰）

| 现有 | 去向 | 动作 |
|---|---|---|
| `lvibe_config.py` + 16 处 `GEN=` + 14 处 `CSCRIPT=` | `lvibe\config.py` | 合并；**仅保留一份** |
| `diff_regress.py` | `verify\diff.py`（`run_pylabview`→`core\build.py`） | 拆分：路径常量移出、重建器归 core、断言加强 |
| `prim_gen.py` | `core\heap.py` + `core\blocks.py` + `generators\primitive.py` | 拆成 3 份；`FP_TERMS`/`0208` 进 `core\types.py` |
| `clip_add_prim.py`（16 入度） | `core\blocks.py` | 改名并转正（它是被误标成"实验"的 SDK） |
| `vibe.py` + `batch_run.py` | `cli\vibe.py` + `cli\batch.py` | 保留两个入口，共用 `detect_route` 注册表与 `render_report` |
| `uid_graph.py` | `verify\uid_graph.py` | 直接用（已是最干净的模块） |
| `structure_kit.py` | `knowledge\structures.py` + `tools\inventory.py` | donor 表进 knowledge，脚本进 tools |
| `wire_oracle.py`/`wire_samples.py` | `knowledge\wires.py` + `tools\` | 方法论文档化，脚本留 tools |
| `fixtext.py`/`gen_verify_vbs.py` | `core\encoding.py` / `verify\vbs.py` | 合并 |
| 生成器 13 个 | `generators\*.py` | 统一 `BuildResult`，只改签名不改内部（第一批） |
| 5 个 `clip_*`/`gen_adder` | `archive\` | 归档（结论已在 core） |
| 8 个一次性侦察（`wire_dbg/wire_raw/wire_analyze/max_uid/stats_signals/trace_label/diff_file/normalize_lf`） | `tools\` | 保留但移出 `gen\scripts` |
| 11 个未引用 `.vbs` | 删除/归档 | 与"每个验证器都对应一条回归用例"目标一致 |

### 5.3 分批落地（每步都可回归）

| 批次 | 内容 | 风险 | 验证方式 |
|---|---|---|---|
| **B0** | `git init` + `.gitignore`（`gen\out`、`gen\verify`、`gen\tmp`、`__pycache__`、`*.bak*`）+ 记录当前 27/27 报告的 sha256 作为冻结点 | 极低（不碰代码） | `git status` 干净；保存 `batch_20261021_225353.json` |
| **B1** | 配置单源化：`lvibe_config` 扩出 `cscript()/verify_dir()/timeout()`，删 16 处本地 `GEN`、14 处 `CSCRIPT`、`scan_prims.py:31` 硬路径 | 低 | `python -c "import"` 全模块导入无副作用；`batch_run.py run` 27/27 |
| **B2** | 验证器统一：`verify\runner.py` 唯一封装（含统一 timeout，`diff_regress.py:35` 补上）；`absent` 判为失败（`diff_regress.py:170` 改为 `all(status=="identical")`）；新增 `verify\golden\` 快照（27 用例的 BDHb sha256） | 中（会立刻暴露既有假绿） | `batch_run.py run --only <每类 1 个>` 逐步；`vibe.py smoke` 12 用例 |
| **B3** | 生成器统一 `BuildResult`：`build()` 返回 dataclass，调用方适配；不动内部实现 | 中低 | 27 用例全量 + `vibe.py list/smoke` |
| **B4** | 数据迁移：`gen\scan`→`data\`、`gen\extract`→`build\cache`（gitignore）、schema + MANIFEST + `tools\rebuild_assets.py` | 中（路径引用多） | 重新跑 27 用例（依赖 extract 的 `array_gen`/`file_gen`/`nest_gen` 必须仍通过） |
| **B5** | `prim_gen` 拆分（core/heap+blocks+types）+ `clip_add_prim` 转正 | 高（heap 语义） | B2 的金快照 + 27 用例；每拆一步跑 `--only prim_add,flow_dag,subvi_call3` |
| **B6** | 淘汰/归档实验脚本与 11 个死 VBS；`detect_route` 改为注册表（保 12 条 smoke 用例行为）；文档收敛（修 §6 P2-03 的 4 处路径漂移） | 低 | `vibe.py smoke` 12/12 |

**顺序理由**：B0 先救"不可回滚"；B2 在重构前先让回归**可信**（否则后续每步都无法判断是否破坏语义）；B5 最后动 heap，因为它是唯一真正有技术风险的部分。

### 5.4 回归保障要点

- **先把"假绿"关掉**：`absent`→fail + golden 快照（BDHb/FPHb sha256），否则 27/27 无意义；
- 纯函数优先补单测（无 LabVIEW 依赖）：`detect_route`、`numbers`、`compute_expr`、`plan_prim` 的 netlist→plan、`uid_graph.analyze`；
- 每批改动保持"一个批次一个 commit + 27/27 + smoke 12"三联证据，落到 `docs\review\A_codebase_audit.md` 后续的 `B*_result.md`。

---

## 6. 风险清单与优先级（问 6）

### P0（阻断重构，必须先处理）

| ID | 风险 | 证据 | 影响 |
|---|---|---|---|
| P0-01 | **无版本控制** | `D:\labviewAI` 下 `git status` → `fatal: not a git repository` | 58 py + 22 vbs + 3.0 MB 不可再生知识资产无历史、无回滚；"哪个报告对应哪版代码"只能靠文件名时间戳（`batch_run.py:528`） |
| P0-02 | **回归闭环把"核心块缺失"判为通过** | `diff_regress.py:164,170`：`core_status` 缺省值 `"absent"`，`:170 core_ok = all(core_status[k] in ("identical", "absent"))` | 生成器漏掉 BDHb/FPHb 时 27/27 仍绿 → 回归不可信 |
| P0-03 | **期望值与被测同源** | `vibe.py:319-327` 从 `verify\t6c_baseline.json` 取期望值、`batch_run.py:57-67` 逐字复制；`batch_run.py:118,125-127` 的子 VI 用例期望值同源，`batch_run.py:222,229,236` 的文件用例期望值为 `None`（不比较） | 实现漂移时测试跟着漂移，等于没有断言 |
| P0-04 | **不可再生数据资产混在源码树** | `scan_prims.py:31` 指向库外 `D:\Users\user\...\labview-vibe\...`；`gen\scan\refs` 5 donor 仅 XML；全库 `.vi` 仅 47 个 | 删一次 `gen\scan` 就永久丢失原语目录，且本机无法重建 |

### P1（重构期间必须顺带修）

| ID | 风险 | 证据 |
|---|---|---|
| P1-01 | 路径常量 4 种来源、16 处 `GEN=`、14 处 `CSCRIPT=` 复制 | §2.1 各条 |
| P1-02 | 14 份 cscript 封装，超时/编码不一致；核心 `run_pylabview` 无超时 | `diff_regress.py:33-46` |
| P1-03 | 常量表/魔法数字两处定义或散落 | `prim_gen.py:51` vs `:285`；`vibe.py:327` vs `batch_run.py:66` |
| P1-04 | 路由顺序吞参数 + 永真判断 | `vibe.py:163-188`、`vibe.py:480` |
| P1-05 | `except Exception` 吞异常 + 60 s 静默重试 | `lvibe_config.py:28-29`、`vibe.py:418-419`、`batch_run.py:463-464` |
| P1-06 | `rmtree(out_dir)` 无路径校验 | `prim_gen.py:308-309` |
| P1-07 | 宿主探测路径不存在 → 永远 None | `vibe.py:50,410-411` |
| P1-08 | 编码链依赖 `run.bat` 的环境变量；源码残留 U+FFFD | `run.bat`、`gen_verify_vbs.py` docstring、`t6c_baseline.py` docstring |
| P1-09 | Python 直连 COM（无超时/无 VI 关闭），仅此两处但很脆 | `file_gen.py:199-216`、`rot_probe.py:45-47` |

### P2（收尾清理）

| ID | 风险 | 证据 |
|---|---|---|
| P2-01 | 38/58 脚本不可达；5 个 `clip_*` 实验脚本常驻主目录 | §1.4 |
| P2-02 | 11/22 VBS 无人引用（含 `gai_*.vbs` 通道 B 遗留） | §1.5 |
| P2-03 | 文档路径漂移（4 处写 `gen\REPORT.md`，实际 `docs\REPORT.md`） | `docs\ROADMAP_zh.md:144`、`docs\QUICKSTART_zh.md:119`、`docs\HANDOFF_NEST_FOR_CASE.md:25`、`docs\HANDOFF_NEST_PARAM_SUBVI.md:82` |
| P2-04 | `eval` 白名单可被 `--expr` 绕过（本地场景风险低） | `vibe.py:118` |
| P2-05 | 全局可变状态（`global OK`、import 期 `CFG=load()`） | `setup_check.py:17,21`、`lvibe_config.py:33` |
| P2-06 | 跨模块调用私有函数 | `batch_run.py:432` `flow_gen._run_multi` |
| P2-07 | argparse 样板 82 处、手写 `sys.argv` 18 个脚本 | §2.5 |

---

## 附录 A 度量与复现

本次审计的全部数据可用以下**只读**方式复现（不会触发 COM）：

```powershell
# 规模/可达性（AST + 正则）
python -X utf8 -c "import ast,os;..."        # 见 §0 方法说明
# 目录度量
Get-ChildItem gen -Recurse -File | Measure-Object Length -Sum
# 资产分类
Get-ChildItem gen\scan,gen\extract,gen\verify -Recurse -File | Group-Object Directory
# 既有回归证据（唯一质量凭证）
python -X utf8 -c "import json;d=json.load(open(r'gen\verify\batch_20261021_225353.json',encoding='utf-8'));print(d['pass'],d['total'])"
```

## 附录 B 未覆盖范围

- `lib\pylabview` 内部实现（第三方库）：仅评估"被调用面"（27 个脚本、`readRSRC.py` 子进程调用、`RSRC`/`XML` 结构），未审其正确性；
- 未验证 27 用例在**当前** LabVIEW 实例上的实际运行（审计约定禁止启动 COM），"27/27" 采信 `gen\verify\batch_20261021_225353.json` 记录；
- `.vbs` 仅做引用关系与编码/超时评估，未逐行审 COM API 用法；
- 通道 B（G-AI/MCP，`gai_*.vbs`、`rot_probe.py`）已冻结，仅标注为死资产，未深入。

