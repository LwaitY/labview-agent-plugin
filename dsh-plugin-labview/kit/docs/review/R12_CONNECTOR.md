# R12 生成的 VI 连接器为空：根因、文件级补齐可行性与建议

> task-10 产出（只读研究）。**未写任何 .vi、未启 LabVIEW/COM、未改 `gen/`**；实验产物在 `%TEMP%\r12\`。
> 输入：`tools\vi_ir.py`（task-9）、`docs/review/IR_FEASIBILITY.md`、`docs/COMPONENTS_SPEC.md`、`docs/review/B_history_and_mechanisms.md`、`gen\extract\**` 实测。

## 三行结论

1. **根因不在规范化**：GUI 模板副本经 `pylabview -c` 重建 + `save_vi.vbs` 规范化后连接器仍完好（3 端子）；真因是 ①所有生成器的 FP 骨架本身连接器为空（`conPane conId=4815, cons 0/12, conNum=-1`）②`gen/scripts` 的 58 个 .py 对 `conNum|conPane|CONP|ConnectionDCO` **零命中**——没有任何生成器写连接器。
2. **文件级补齐结构上成立，但不等于可行**：只需改 5 组字段 + 2 个标量（VCTP 两个 Function TD 的 `Pattern`/children、`conPane.conId`/`cons`、`fPDCO.conNum`、`objFlags` 的 `0x010000` 位、有 DFDS 时的 `DSInit[12]`），**不新增 uid/heap、不重编号 FlatTypeID、不碰 raw 段** → 理论上不触发 6503/5574/5005；但 LabVIEW 保存 `0x2` 的判据未解码，T25 同族补丁失败过（含“现成 4 端子改 3 端子”也失败，`docs/REPORT.md:1795-1797`），故只能当 spike。
3. **推荐“带连接器的骨架模板库”为主路径**：一次性在 GUI 造 3/4/5/6 端子骨架，生成器从带连接器的骨架出发；`gen/extract/sub_add_template` 已是现成 3 端子骨架（3 控件 + 加法 BD），离线即可先回答“M3-a 是否已解阻塞”。文件级 patch 作并行 spike（§4 六步），两者不互斥。

## 目录

- [0. 事实基线](#0-事实基线)
- [1. Q1 差在哪：连接器三件套逐段对比](#1-q1-差在哪连接器三件套逐段对比)
- [2. Q2 生成器问题还是 LabVIEW 规范化问题](#2-q2-生成器问题还是-labview-规范化问题)
- [3. Q3 文件级补齐：改什么、会不会连锁](#3-q3-文件级补齐改什么会不会连锁)
- [4. Q4 最小实验计划（6 步）](#4-q4-最小实验计划6-步)
- [5. Q5 替代方案对比与推荐](#5-q5-替代方案对比与推荐)
- [6. 复现命令](#6-复现命令)
- [7. 未决问题](#7-未决问题)

## 0. 事实基线

- `gen/out` 32 个 `.vi` = 31 个生成产物 + 1 个源 VI 副本（`Point to Distance on Board.vi`）。**31 个生成产物里 29 个连接器为空**；非空的 2 个都是 **GUI 模板的字节副本**：
  - `gen/out/batch_subvi_call3_callee.vi`：3 端子（与 `gen/templates/sub_add_template.vi` sha256 相同 `bb575bc3412aa4b7`）；
  - `gen/out/batch_subvi_vilib_callee.vi`：1 端子（`conId=4800`）。
- 空连接器的统一形态（`tools/vi_ir.py` 实测 `batch_prim_add`）：`conPane uid=21 conId=4815 pattern=0x78 slots=12 端子=0`，并报降级 `conpane_no_assignments`。
- 注意 vi_ir 的措辞是对的：**“0 端子 ≠ 没有连接器”**。空连接器是 LabVIEW 新建 VI 的合法默认态（12 槽图样 + 0 绑定）；问题不是 VI 非法，而是“没有可调用的端子”。

## 1. Q1 差在哪：连接器三件套逐段对比

| 数据位置 | GUI 模板 `sub_add_template`（3 端子） | 生成 `batch_prim_add`（空） | 判定 |
|---|---|---|---|
| `CONP`（`main.xml:31-36` / `skl.xml:31-36`） | `<TypeDesc TypeID="1"/>` | 同 | **不是端子表**，只是指向 VCTP flat TD 的指针 |
| `CPC2`（`main.xml:57-62` / `skl.xml:57-62`） | `<TypeDesc TypeID="2"/>` | 同 | 同上的“内容副本”（Flags 侧可不同） |
| `LIvi`（`skl.xml:37-42` / `main.xml:37-42`） | `<LVIN />` | 同 | 链接引用，与端子无关 |
| VCTP flat TD #1（CONP 指向；`main.xml:140` / `skl.xml:136`） | `Function FuncFlags=0x200 Pattern=0x10`，**3 children** `0/0x0900, 1/0x0800, 2/0x0800` | `Function FuncFlags=0x200 Pattern=0x78`，**12 children 全 `0/0x0000`** | **端子数/方向/类型都在这里** |
| VCTP flat TD #2（CPC2 指向；`main.xml:146` / `skl.xml:151`） | `FuncFlags=0x0 Pattern=0x10`，同 3 children | `Pattern=0x78`，12 个 Void | 必须与 #1 同步 |
| FPHb `conPane`（`sub_add_template_FPHb.xml:539-552` / `skl_FPHb.xml:552-555`） | `uid=296 conId=4802`，`<cons elements="3">` + 3×`ConpaneConnection`→`ConnectionDCO uid=164/124/72` | `uid=21 conId=4815`，`<cons elements="12"/>` 空 | 槽位图样 + 绑定表 |
| FPHb `fPDCO`（控件对象，即 DCO） | `conNum`：结果缺省(=0)、输入B=1、输入A=2；`objFlags` `0x010201/0x010200/0x010200` | 全 `conNum=-1`；`objFlags` `0x000001/0/0` | 端子序 + 绑定标志 |
| `DFDS/DSInit[12] nConnections` | 模板无 DFDS | 多数用例无 DFDS；`gen/extract/batch_disable/main.xml:88-439` 是唯一有 DFDS 的产物，值 = **12** | 有数据填充的 VI 才需同步 |

**Q1 结论（机制层）**
- `CONP` 存的是 Function 类型描述符的 **2 字节大端 TypeID**（`lib/pylabview/pylabview/LVblock.py:1429-1499`），不是端子表；12 槽→3 槽时它不用动（都指向 TypeID=1）。`CPC2` 是同一 Function TD 的“内容副本”（`skl.xml:57-62`），必须同步改。
- 端子顺序 = `fPDCO.conNum` 升序；`cons` 第 i 项 = 第 i 号端子。pylabview 的 refill 就是按 conNum 排序重建 cons（`lib/pylabview/pylabview/modRSRC.py:7509-7545`），`conNum` 缺省=0、`-1`=未上连接器（`modRSRC.py:730-734` 注释）。
- `Pattern` 与 `conId` 必须成对：本项目已采样 1 端子 `(0x0, 4800)`、3 端子 `(0x10, 4802)`、4 端子 `(0x28, 4805)`、12 槽空图样 `(0x78, 4815)`；**5 端子无 GUI 采样**。
- children 的 `Flags`：输出/指示器 `0x0900`、输入/控件 `0x0800`（3 端子模板）；但 4 端子 GUI VI `gen/scan/refs/distcallee` 出现 `0x0D03/0x1200`，说明还有“类型类别”位——合成 flags 只对数字型控件安全。
- 与 `IR_FEASIBILITY.md` 三条推论一致：CONP 是引用、`cons@elements=N` 是槽位数、只有带 `ConpaneConnection` 的槽位才有端子；本报告补充了**端子序由 conNum 决定**与**Pattern/conId 成对**两条可执行细节。

## 2. Q2 生成器问题还是 LabVIEW 规范化问题

三条互相独立的证据：
1. **生成器不写**：`Select-String -Path gen\scripts\*.py -Pattern 'conNum|conPane|CONP|ConnectionDCO'` → **0 命中**。
2. **骨架本身空**：`gen/extract/batch_prim_add/skl_FPHb.xml:552-555` 的 conPane 与 GUI 空连接器同形；`skl.xml:31-36` 的 CONP 与模板逐字相同。生成器的 FP/类型骨架取自 `gen/extract/skeleton*`（`gen/scripts/prim_gen.py:49` `SKL_DIR`、`:294` `build(..., skeleton=None)`），这些骨架的连接器从未被设置过。
3. **规范化不洗连接器**：`batch_subvi_call3_callee` 是模板副本，经 `pylabview -c` 重建并被 `save_vi.vbs` 规范化（`gen/scripts/call_gen.py:55-71`），实测连接器完好（`conId=4802 pattern=0x10 端子=3`）。

反例精确定位：`gen/out/batch_subvi_call3.vi`（caller）的 donor `iuse1` 带 3 端子，但生成后仍是空连接器（`gen/extract/batch_subvi_call3/main_FPHb.xml`：`conId=4815 cons=0/12`）。**连接器不随 donor/BD 传入，只由 FP 骨架决定**——这既是当前断链点，也是模板法可行的根据。

顺带修正一说：`docs/REPORT.md:1822-1824` 把“手改连接器三件套”记为不可靠，失败实验 `conn_gen.py` 已不在仓内、无法复核其改了哪些字段。但 §1 表说明：**只改 conPane/conNum 而不改 VCTP Function children，会留下 12 个 Void 端子**，语义上就是非法连接器——这是历史 `0x2` 的**可检验假设**，不是结论。

## 3. Q3 文件级补齐：改什么、会不会连锁

已实现为 `tools/probe_conp_write.py`（只读写 XML，dry-run + `--emit` 出补丁 XML，332 行）：

| # | 位置 | 改法 | 备注 |
|---|---|---|---|
| 1 | VCTP 中 CONP/CPC2 指向的 2 个 Function TD | `Pattern`=采样值；children 换成 N 个 `<TypeDesc TypeID="<flat>" Flags="0x0900｜0x0800"/>`（按端子序） | flat=控件类型在 VCTP 的序号（模板验证：`0,1,2` 对位 `结果/输入B/输入A`） |
| 2 | FPHb `conPane/conId` | 与 Pattern 成对 | 3 端子 = 4802 |
| 3 | FPHb `conPane/cons` | `elements=N` + N 个 `SL__arrayElement class="ConpaneConnection"`→`ConnectionDCO uid` | uid=控件 uid，顺序=端子序 |
| 4 | FPHb 各 `fPDCO/conNum` | = 端子序（0 省略，与 GUI 模板一致） | pylabview 语义：缺省即 0 |
| 5 | FPHb 各 `fPDCO/objFlags` | 推测需置 `0x010000` | **相关性 4/4**：有绑定的 GUI VI 全有该位（sub_add/add/distcallee），无绑定的全没有；语义未解码 → 假设 H3 |
| 6 | `main.xml` `DFDS/DSInit[12]` | = N | 仅当有 DFDS（当前 1/70 个 extract） |

**连锁评估**
- **uid/heap 不需要动**：没有新建控件 → 不涉及 F5 的 `fPDCO+ddo` 双 heap、`Count+=2`（`docs/review/B_history_and_mechanisms.md:229`）；`TypeDescSlice Count`、`TopLevel` 均不变。
- **TypeID 不需要重编号**：CONP/CPC2 仍为 1/2，children 引用的都是既有 flat。这与 type_import 那一类“连接器类型导入”（`docs/REPORT.md:652`、`:710`）**本质不同**，是本场景风险被低估的原因。
- **错误码**：6503=polyIUse/编号类（`docs/REPORT.md:1860`）不涉及；5574=raw 段破坏（`B:142`）而我们不写 raw 段（`*_LVSR_Field90.bin` 实测各 VI 恒 16 B，与端子数无关）；5005=“新建控件”（`B:229`）不涉及。
- **真正的未知**：`0x2`（保存=结构非法）的判据。`docs/REPORT.md:1795-1797` 记录同族实验失败，且“用现成 4 端子 VI 改 3 端子同样失败”这句若属实，说明**改槽位图样本身**存在未导出的校验点（可能在 raw 段或 LVSR 缓存）→ 文件级只能判“结构自洽”，不能判“LabVIEW 接受”。
- 另两处未决：`Flags`/`objFlags` 语义只解了一半；≥5 端子缺 `(Pattern, conId)` 采样，probe 对 `batch_flow_multi4` 明确 `FAIL`（诚实缺省，不猜）。

## 4. Q4 最小实验计划（6 步）

| 步 | 内容 | 需 LabVIEW | 预期 | 判失败依据 | 回滚 |
|---|---|---|---|---|---|
| S1 | `python tools\probe_conp_write.py gen\extract\batch_prim_add --emit %TEMP%\r12\patch`，再 `--json` 复核 | 否 | `PROBE_CONP=PASS`（3 端子、0x10/4802、conNum 0/1/2） | `PROBE_CONP=CHECK_FAIL` | 删 `%TEMP%` 目录 |
| S2 | 用 `readRSRC -c` 从补丁 XML 造 `gen\tmp\r12\prim_add_conn.vi`，`tools\vi_ir.py` 读回 | 否（纯 pylabview；**写 .vi 需 Lead 批准**） | `端子=3 pattern=0x10 conId=4802`，无 `connector_unresolved` | 端子数≠3 / 出现降级 | 删该 .vi |
| S3 | `cscript verify_expr.vbs` 打开它跑 3+5=8（不依赖连接器） | 是 | `RUN_OK RESULT=8` | 打不开 / `RPC 失败` | 删 .vi，重启宿主 |
| S4 | 把它当**子 VI** 调用（复用 `batch_subvi_call3` caller 结构，callee 换成 S2 产物），跑 3+5 | 是 | 运行得 8、caller 无 broken | 6503/broken/结果错 | 同上 |
| S5 | 对 S2 产物跑 `save_vi.vbs`（SaveInstrument 失败回退 Save），看 `0x2` | 是 | 保存成功（`SAVED`） | `0x2`/RPC 失败 ⇒ **文件级不可行** | 只在 `gen\tmp` 操作 |
| S6 | 若 S5 通过：对 5 端子用例先在 GUI 建骨架采样 `(Pattern, conId)`，扩 `PATTERN_TABLE` 后重跑 S2–S5 | 是 | 5 端子同样通过 | 同上 | 同上 |

S1 已本地验证通过（3/4 端子模板为 `no-op`、空连接器计划自洽、5 端子如实报错）；S2 起未执行。**S2 是唯一“不需要 LabVIEW 但能证伪”的一步，优先级最高。**

## 5. Q5 替代方案对比与推荐

| 方案 | 成本 | 风险 | 对 M3-a | 说明 |
|---|---|---|---|---|
| a) 文件级补 conPane | 中（probe 已 332 行；剩 Pattern 采样 + G2） | **高**（`0x2` 未知、历史失败） | 成功则最彻底 | 优点：任意端子数、可纳入 golden 块级 sha256 |
| **b) 带连接器的骨架模板库** | **低**（GUI 每个端子数造一次：3/4/5/6 共 4 个文件） | 低（连接器由 LabVIEW 亲自产生） | **立刻解阻塞** | 生成器改从 `gen/extract/<skel_N>_template` 出发；`prim_gen` 追加 TypeDesc 插在 `<TopLevel>` 之前（`gen/scripts/prim_gen.py:486-491`）、`TypeDescSlice` 顺延（`:475-484`）→ **既有 flat 不变**，连接器 children 索引不会被冲掉 |
| c) GUI 手工给每个 VI 设连接器 | 高（每产物人工） | 无 | 阻塞自动化 | 仅作 b 的兜底 |
| d) 只约定面板控件名 + 手动接线 | 低 | 无 | **不解阻塞** | 不能当子 VI 调用，正是当前问题 |

**推荐：b 为主、a 并行做 spike。** 理由：
- b 的证据链已存在：GUI 模板副本经全流水线后连接器完好（§2-3），说明“带连接器的 VI”在重建/规范化中安全；缺的只是“让生成器的起点带连接器”。
- b 有一个 **零 GUI 工作**的候选：`gen/extract/sub_add_template` 本身就是 3 端子骨架（3 控件 `输入A/输入B/结果` + 3 端子连接器 + 加法 BD），而 `prim_gen.build(..., skeleton=)` 已支持传骨架路径（`prim_gen.py:49`、`:294`）→ S2 同一动作即可回答“M3-a 是否解阻塞”。
- a 的价值在“任意端子数 + 不依赖 GUI”，与 b 不冲突：b 落地后 a 可作“补历史产物/第三方 VI”的增强；S5 若红，a 正式降级为研究记录。
- ≥5 端子对 a 是硬门槛（无采样），对 b 只是一次性手工成本。

## 6. 复现命令

```powershell
# 连接器现状（读 .vi，不碰 COM）
python -X utf8 tools\vi_ir.py gen\out\batch_prim_add.vi
python -X utf8 tools\vi_ir.py gen\templates\sub_add_template.vi

# §1 表格的提取层对比（本报告脚本，只读）
python -X utf8 %TEMP%\r12\cmp_conn.py gen\extract\sub_add_template gen\extract\add gen\extract\batch_prim_add gen\scan\refs\distcallee

# 补丁计划（dry-run / 出 XML，不生成 .vi）
python -X utf8 tools\probe_conp_write.py gen\extract\batch_prim_add
python -X utf8 tools\probe_conp_write.py gen\extract\batch_prim_add --emit %TEMP%\r12\patch

# 生成器确实不写连接器
Select-String -Path gen\scripts\*.py -Pattern 'conNum|conPane|CONP|ConnectionDCO'   # 0 命中
```

## 7. 未决问题（交 G2 / 后续）

- **U1** `objFlags` 的 `0x010000` 位是否等于“已绑定端子”（4/4 相关，非因果）。
- **U2** 4 端子 GUI VI 的 children `Flags` 出现 `0x0D03/0x1200`，与 3 端子 `0x0900/0x0800` 不同；需按控件类型类别解码，否则 b 方案换成非数字控件时会出错。
- **U3** `0x2` 真实判据：是否与 raw 段/LVSR 缓存有关（可对比“GUI 4 端子 VI 改 3 端子”时各 raw 段差异）。
- **U4** `Pattern` 位域语义（`0x10` vs `0x78`）；5/6 端子采样缺失。
