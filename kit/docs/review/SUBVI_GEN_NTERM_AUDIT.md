# subvi_gen 任意端子数（N 端子）BD 装配审计

> 任务：task-34。范围＝**BD 装配侧**（调用块、类型槽、链接、连线、error 线），不碰 plan 层
> （plan 层由 task-31 按类型签名泛化）。全部结论来自仓内文件静态分析，**未运行 COM/VBS/LabVIEW**。
> 复现：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 4`
> （`--json` 出机器可读结果；`--callee <vi>` 按被调 VI 连接器反推所需端子数）。
> 行号以**工作树当前内容**为准（并行重构进行中；`0a562d1` 基线版无 `tools/`）。

## 0. 一页结论

1. **N 端子的主干其实已经泛化**：类型闭包导入、堆槽/类型槽追加、LIvi+VIVI 改写、LIbd+IUVI
   调用点、BDHb 三处计数同步，全部按「端子数 N 循环」，代码里没有 N=3 的常数
   （`gen\scripts\subvi_gen.py:166-189`、`:244-263`、`:375-433`、`:435-456`、`:466-537`）。
2. **真正写死的只有 5 处**，全在「语义角色 + 顶层接线 + 控件」这一公里：
   TermMap 角色表（`:149`）、输出端子 uid `203`（`:319/:323/:327`）、输入端子 uid `62/89`
   （`:325-326`）、每条线固定 2 端点（`:312-328`）、常量仅数值 F64（`:308`）。
3. **donor 供给我此前低估了**：`iuse1`/`iuse3` 只覆盖 1/3 端子，但 `squares` 里另有
   4/5/8/12 端子的真实调用块；本轮扫描 `gen\scan\refs` 实测可用端子数 = **{1,3,4,5,8,10,12}**
   （19 块，`DONOR_ARITIES=1,3,4,5,8,10,12`）。并行任务新增的 `gen\scan\refs\donor_index.json`
   （`tools\donor_index.py`，扫描 `refs`+`gen\extract` 共 75 个提取、33 个 donor）在此外还覆盖
   **16 端子**（`by_term_count={1:3,3:3,4:6,5:1,8:1,10:2,12:11,16:6}`）——两个独立扫描器
   一致确认**缺 2/6/7/9/11**。缺口判定以两者交集为准，先查 `donor_index.json`、再跑本工具复核。
4. **error 线可以先不接**：GUI 保存的真实 VI 里普遍存在未接线端子（116 个输出端子未接、
   1 个输入端子未接），说明「调用块端子未连线」本身是 LabVIEW 合法结构
   （`iuse1/uid=43` 的 paramIdx=10 输入端子未接）。是否**我们生成的**产物也能过保存，
   仍需 G2 用 `save_vi.vbs` 判 `0x2`（见 §3）。
5. **String 隧道不是「零样本」但也不是「已验证可编程」**：生成物里确有 String/Path/Array
   控件（`gen\out\batch_file_read.vi`），但那些线是 GUI 模板继承来的；`subvi_gen` 的
   程序化连线只跑过 F64/Bool/I32，且没有 String/Path 常量能力 → 进 G2 必采清单（§4）。
6. **最小可验证增量**：先做 `mode="none"`（`:316-317` 已支持「完全不接线」）+ 现成 4 端子
   donor，得到「4 端子调用节点、零连线、可加载」的 VI；再逐条加线。这条路线不需要改
   类型系统，只需参数化 TermMap/FP uid。

## 1. Q1：3 端子模板法里，哪些是端子数无关、哪些写死

判定口径：**端子数无关**＝把 N 换成别的值仍成立（循环/闭包/计数）；**写死**＝内含常量或
固定角色假设。审计工具把下表做成可执行契约（`GEN_CONTRACT`，命中 12/12）。

| # | 能力 | 位置 | 判定 | N 端子要改什么 |
|---|------|------|------|----------------|
| 1 | 类型闭包后序导入（叶子先、连接器后） | `subvi_gen.py:107`、`:166-189` | 端子数无关 | 不改 |
| 2 | VCTP 定义 span / TopLevel 解析 | `:82`、`:97` | 端子数无关 | 不改 |
| 3 | 每端子一槽 `(slot_base+k, child_flat)` | `:253-260` | 端子数无关 | 不改 |
| 4 | 末尾连接器 Function 槽 | `:261-263` | 端子数无关 | 不改 |
| 5 | 堆槽/IndexShift/TopLevel 重排 | `:244-249`、`:360-373` | 端子数无关 | 不改 |
| 6 | LIvi+VIVI（relative / `<vilib>` 两种） | `:375-433` | 端子数无关 | 仅传 `link_name`/`vilib_path` |
| 7 | LIbd+IUVI（`LinkOffsetList`=节点 uid） | `:435-456` | 端子数无关 | 仅传 `link_name` |
| 8 | MUID/内部名/Section Name | `:458-463` | 端子数无关 | 不改 |
| 9 | **TermMap 角色表** `{out:0,in_a:2,in_b:3}` | `:149`（默认值） | **写死** | 必须改成「按 paramIdx/方向」求角色 |
| 10 | **输出 FP 端子 uid 203** | `:319`、`:323`、`:327` | **写死** | 改成 `fp_terms` 映射（与 `prim_gen.py:51` 同思路） |
| 11 | **输入 FP 端子 uid 62/89** | `:325-326` | **写死** | 同上 |
| 12 | **每条线固定 2 端点** | `:312-328`、`sig_uids=[uid_alloc()...]` | **写死** | N 端子＝N 条独立线（或扇出时一条多端点） |
| 13 | **常量仅 `float(cv)`** | `:308` | **写死** | String/Path/Bool/error 常量需要新 `plan_const` 变体 |
| 14 | donor 块端子数必须等于连接器端子数 | `:214-216` | 端子数无关 | 只需选对 donor |
| 15 | `paramIdx` 越界检查 | `:255-257` | 端子数无关 | 不改 |

补充机制（前几轮已确认，这里只做定位）：
- 块内 TypeID 必须全部落在「端子 TypeID + connectorTM」里，否则 `leftovers` 报错
  （`subvi_gen.py:265-268`）——所以 **donor 块不能带别的对象类型**，这限制了「随便找个
  12 端子块来改」的自由度。
- 端子 TypeID 与连接器 children 的对应靠 `paramIdx`（`:254-258`），不是块内顺序。
  审计实测：19 个 donor 块的 paramIdx 全部连续且升序（`param_idx_complete=1`），
  所以 `enumerate` 顺序目前不产生错位；**若换成人工采的 donor 必须复核这一点**。

## 2. Q2：N 端子装配还缺什么（步骤 + 最小可验证增量）

装配一条 N 端子调用的完整步骤，以及每步现状：

| 步 | 动作 | 现状 | 缺口 |
|----|------|------|------|
| S1 | callee 连接器 → 端子表（数量/顺序/类型） | `tools\vi_ir.py` 已给 `connector.terminals[]`（`direction`/`type`/`index`） | 无 |
| S2 | 类型闭包导入 + VCTP 追加 + TopLevel 重排 | `subvi_gen.py:166-189`/`:360-373` 已泛化 | 无 |
| S3 | 插入 N 端子 iUse 块 + 每端子一槽 | `:191-216`/`:244-263` 已泛化 | 需要 N 端子 donor（现成 {1,3,4,5,8,10,12}） |
| S4 | 关联 LIvi/VIVI + LIbd/IUVI | `:375-456` 已泛化 | 需 `link_name`/`vilib_path`；`<vilib>` 只验过 1 端子 |
| S5 | 顶层连线（每端子一条线） | `:312-328` 写死 3 条、2 端点 | **必须参数化**：角色→FP uid→线端点 |
| S6 | 未接线端子的处理（error 留空） | `mode="none"` 支持「完全不接」（`:316-317`） | 混合模式（接部分、留部分）未实现 |
| S7 | 静态自检 + 规范化 + 加载/运行 | `:539-553`、`:557-576`（verify 绑 `t6c_baseline.json`） | verify 只认 3 端子数值 callee |

**最小可验证增量（不改类型系统）**：
1. `mode="none"` + 4 端子 donor（`squares/uid=247`）+ 4 端子 callee → 只验证「4 端子块能塞进
   骨架、能 `-c` 重建、`save_vi.vbs` 出 `SAVED`」。
2. 加 1 条线（输出→FP 指示器 203）→ 再规范化 → 再看 `SAVED`。
3. 逐条加线到 4 条；每步都用「回提取 + `uid_graph` 悬空=0」自检（离线，1–3 秒）。
4. 最后才把 TermMap 换成 paramIdx 驱动、把 FP uid 换成 `fp_terms` 参数（此时才有回归价值）。

## 3. Q3：error cluster 线先不接，能不能加载？

**结构层证据（已核实）**：`gen\scan\refs` 里 19 个真实 iUse 块中，16 个存在未接线端子，
合计 **116 个输出端子未接、1 个输入端子未接**。最典型：`iuse1` 的 `jg_mcp_Start.vi` 块
（uid=43）paramIdx=10 的**输入**端子 `objFlags=32768`（0x8000 输入位）没有连线。
这些提取物来自 LabVIEW 保存过的真实 VI，说明「调用节点端子悬空」本身合法。
另外 `subvi_gen.py` 已有 `mode="none"`（`:316-317` 什么线都不建）这条代码路径，只是没进回归。

**`[待验证]`：我们生成的 VI 在「error 端子不接线」时能否通过 LabVIEW 保存。**
- G2 判据命令（必须 LabVIEW 在场，32 位 2025）：
  `cscript //Nologo D:\labviewAI\gen\scripts\save_vi.vbs D:\labviewAI\gen\out\<name>.vi`
  - 打印 `VI_NAME=` + `SAVED` ⇒ 结构被接受（`0x2` 未出现）。
  - 打印 `SAVE_ERR=`/`SAVE2_ERR=`（错误号 **0x2**）⇒ LabVIEW 认为结构非法，本方案作废。
  - 判据出处：`docs\G2_RUNBOOK_zh.md:128`、`docs\BASELINES.md:100`、`docs\review\R12_CONNECTOR.md:79`。
- 注意：`save_vi.vbs` 先试 `SaveInstrument`、失败回退 `Save`，**两次都失败才 `WScript.Quit 1`**；
  所以「`SAVED`」是唯一的通过信号，`SAVE_ERR=` 之后出现 `SAVED` 也算通过。
- 推荐顺序：先 `mode="none"` 产物（最干净）跑一次 `save_vi.vbs`，再跑「只接数据线、error 留空」，
  两者都 `SAVED` 才能说「error 线可省略」成立。

## 4. Q4：String / Path 顶层隧道有样本吗？

| 证据 | 内容 | 说明 |
|------|------|------|
| `gen\out\batch_file_read.vi` | 控件/指示器类型 = `Array`、`Path`、`String` | 真实生成物，27/27 里的 `file_read` 用例，L3/L4 通过 |
| `gen\out\batch_file_write.vi` | 控件类型 = `Array`、`Boolean`、`Path` | 同上（`file_write` 用例） |
| 上述两者的 `.vi` 连接器 | `pattern=0x78, terminals=0` | 与 R12 结论一致：连接器是空的，调用靠控件名 |
| `subvi_gen.py:308` | 常量只做 `float(cv)` | **没有** String/Path/Bool/error 常量能力 |
| `subvi_gen.py:312-328` | 线端点只来自常量输出与 FP uid 62/89/203 | 程序化连线从没碰过 String |

结论：**String/Path 的「对象与线」在生成物里存在，但都来自 GUI 模板继承，不是程序化布线**。
因此 `subvi_gen` 要接 `python.exec_capture`（System Exec 11 端子，含 String/Path/I32/error）
之前，必须先在 G2 采到「String 控件 → iUse 的 String 端子」这条线本身可被 `-c` 重建 + 保存。

**G2 必采清单（3 条，全部用 `save_vi.vbs` 判 `SAVED`）**：
1. String 控件 → 调用块 String 输入端子（单线）。
2. String 输出端子 → String 指示器（单线）。
3. 同一条线带分支（一个 String 输出接两个指示器）→ 验一信号多端点是否只在 F64 上成立。

## 5. P0 `CAN_CALL_VILIB` 7 个组件按「装配难度」排序

| 排名 | 组件 | callee（已测） | 端子构成 | 需改装配的项 | 难度 |
|------|------|----------------|----------|--------------|------|
| 1 | `util.wait_ms` | `High Resolution Polling Wait.vi` | 3 端子（F64 + error in/out） | 现成 3 端子 donor；error 留空即可先跑 | 低 |
| 2 | `util.elapsed_ms` | `High Resolution Relative Seconds.vi` | 1 端子（F64 输出） | 1 端子 donor（`iuse1/uid=1012`）已有 | 低 |
| 3 | `python.exec_json` | `System Exec.vi` | 11 端子（String×4、I32、Path、Bool×2、Cluster×2） | 缺 11 端子 donor + String 常量 + 输出解析 | 高 |
| 4 | `python.exec_capture` | `System Exec.vi` | 同上 | 同上 | 高 |
| 5 | `visa.open` | `Easy VISA Open.vi` | 4 端子 | 4 端子 donor 现成；Resource String 输入需线 | 中 |
| 6 | `visa.read` | `Easy VISA Read.vi` | 7–8 端子 | 缺 7 端子 donor（须采） | 中高 |
| 7 | `visa.query`/`visa.write` | `Easy VISA Write & Read.vi` / `Easy VISA Write.vi` | 5–8 端子 | donor 缺口随端子数上升 | 中高 |

依据：`docs\review\COMP_BD_GAP_result.md`（7 个 `CAN_CALL_VILIB`）+ 本轮
`tools\vi_ir.py` 对 callee 连接器的实测（端子数/类型）。**先做 1、2 能最快拿到「N 端子装配
跑通」的证据；3、4 是终局目标（11 端子 + String），不要先做。**

## 6. 风险清单

| # | 触发条件 | 现象 | 预防 |
|---|----------|------|------|
| R1 | donor 端子数 ≠ callee 端子数 | `subvi_gen.py:214-216` 直接失败（不会崩） | 先跑审计工具，确认目标端子数在 {1,3,4,5,8,10,12} |
| R2 | donor 块含未知 TypeID（如带额外对象） | `leftovers` 失败（`:265-268`） | 选块前先 `uid_graph`/审计工具确认 `type_id_count` 只含端子+connectorTM |
| R3 | TermMap 角色与 donor 块顺序不匹配 | 端子错位接线，VI 能加载但运行读数错 | 改成 paramIdx 驱动；回归用 3 端子基线比对 |
| R4 | FP uid 62/89/203 在目标骨架上不存在 | 线端点悬空 → `uid_graph` 报悬空引用，`-c` 重建后加载 6503 | 用 `vi_ir.py --json` 读骨架 `controls/indicators` 的 uid，再喂 `fp_terms` |
| R5 | error 端子悬空触发保存 `0x2` | `save_vi.vbs` 打印 `SAVE_ERR=…0x2…`，不得重试 | 见 §3：先 `mode="none"` 测一次，判据明确再扩 |
| R6 | String 常量/线未采样就批量做 11 端子 | 反复 `-c` 重建 + 坏 VI 让 COM 假死 ~1 分钟 | 先做 §4 的 3 条 G2 采样，再动 System Exec |

## 7. 有序任务分解（≤6 条）

| # | 任务 | 产出文件 | 判据 | 必须 G2？ |
|---|------|----------|------|-----------|
| T1 | donor 端子数登记 + `{2,6,7,9,11}` 缺口清单（登记本身已由并行 `tools\donor_index.py` 落地，本条只做**装配侧复核**） | `gen\scan\refs\donor_index.json`（已有）+ 本报告 §1 表 | 先读 `donor_index.json` 的 `by_term_count`，再跑 `tools\subvi_nt_term_audit.py` 交叉核对，退出 0 且 `VERDICT=DONOR_AVAILABLE` | 否 |
| T2 | 4 端子「零连线」产物（`mode="none"` + `squares/uid=247`） | `gen\out\subvi4_none.vi` | `uid_graph` 悬空=0 + `save_vi.vbs` 出 `SAVED` | 最后一步要 |
| T3 | TermMap 参数化（按 paramIdx + direction 求角色） | `gen\scripts\subvi_gen.py`（**下一轮**，本任务不改） | 3 端子回归 27/27 不变 + 4 端子接线正确 | 否（L1） |
| T4 | `fp_terms` 参数化（FP 端子 uid 由调用方给） | 同上 | `vi_ir.py` 读回端子数与线端点一致 | 否 |
| T5 | String/Path 三条 G2 采样（§4 清单） | `gen\tmp\g2_string_wire\*` + 回贴 `docs\review\` | `save_vi.vbs` = `SAVED` | **是** |
| T6 | 11 端子调用（System Exec）最小桩：`command line` 一个输入 + `standard output` 一个输出，error 留空 | `gen\out\subvi11_exec.vi` | 加载 OK + 运行返回 code 0 | **是** |

顺序建议：T1 → T2/T3/T4（离线，无需 LabVIEW）→ T5（G2 一次）→ T6。

## 8. 复现与证据索引

```
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 4
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --callee gen\out\batch_subvi_call3_callee.vi
gen\tmp\.venv\Scripts\python.exe -m pytest tests\L0\test_subvi_nt_term_audit.py -q
```

- 代码：`gen\scripts\subvi_gen.py`（`:82` `:107` `:149` `:166-189` `:191-216` `:244-263`
  `:265-268` `:296-310` `:312-328` `:331-353` `:355-373` `:375-433` `:435-456` `:458-463`
  `:466-537` `:539-553` `:557-576`）
- donor 数据：`gen\scan\refs\{iuse1,iuse3,squares,case1,distcallee}\main_BDHb.xml`；
  另见 `gen\scan\refs\donor_index.json`（`donor_index/v1`，含 `by_term_count`/`signature`，
  `roots` 覆盖 `gen/scan/refs` + `gen/extract`，本轮对照确认多出 16 端子、仍缺 2/6/7/9/11）
- callee 连接器：`tools\vi_ir.py`（`connector` 段）；实例 `gen\out\batch_subvi_call3_callee.vi`
  （`pattern=0x10`, `terminals=3`）、`gen\out\batch_file_read.vi`（控件含 `String`/`Path`/`Array`）
- 保存判据：`gen\scripts\save_vi.vbs`、`docs\G2_RUNBOOK_zh.md:128`、`docs\BASELINES.md:100`、
  `docs\review\R12_CONNECTOR.md:79`
- 前置结论：`docs\review\M3A3_CALLGEN_result.md:206`（「端子数 ∉ {1,3} → NEEDS_DONOR」——
  本轮把供给扩到 {1,3,4,5,8,10,12}，但**仅限 `squares` 里那些真实块**，仍需按 callee 端子数挑）
