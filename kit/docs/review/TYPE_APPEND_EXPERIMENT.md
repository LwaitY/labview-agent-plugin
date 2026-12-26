# 类型追加实验（G2 当天，约 10 分钟）

> 目标：回答一个离线证明不了的问题——**往 VI 的类型表里追加一个 Boolean 控件类型，LabVIEW 能不能加载**。
> 本实验**不做生成器改造**，只验证机制；结论无论正负都要回填 `docs/DECISIONS.md` D-043。

## 为什么值得做

`tools/type_append.py` 的计划已经说明：追加一个控件类型需要同时改四处——

| 处 | 内容 | 现状 |
|---|---|---|
| `VCTP` | 追加 1 条 `<TypeDesc Type="Boolean" ... />`（从 donor 照抄、剥 `Label`） | 计划里有原文 |
| `TopLevel` | 追加 **2** 条 `<TypeDesc Index="N" FlatTypeID="M" />` | 计划给出 Index 起点 |
| `DTHP` | 追加 **2** 条 `<!-- Heap TypeID n = Consolidated TypeID m: Boolean -->` + 改 `TypeDescSlice Count` | 计划给出条数与目标 Count |
| 堆数据 | 上面 2 条堆记录指向的实际堆字节 | **未知**：离线看不到、也没验证过 |

最后一行是唯一的真空白。这次实验就是把它变已知。

## 步骤（在 GUI 里做，10 分钟）

1. **准备 donor**
   - 打开 `C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Platform\system.llb\System Exec.vi`
   - 另存为 `D:\labviewAI\gen\tmp\w54\donor_bool.vi`（**只另存副本，不动 vi.lib 原件**）
2. **取样：看 Boolean 的堆长什么样**
   - 命令行：`python -X utf8 tools\vi_ir.py "gen\tmp\w54\donor_bool.vi" --types --json > gen\tmp\w54\donor_types.json`
   - 期望：`types[]` 里能看到 `type == "Boolean"`，记下它的 `flat_type_id_int`
3. **造一个"只有 Boolean 控件"的最小 VI（证明型）**
   - 在 LabVIEW 里新建 VI，前面板放**一个** Boolean 控件（按钮或 LED 均可），保存为 `gen\tmp\w54\bool_only.vi`
   - 这一步是给"离线追加失败时"留对照：同样一个控件，GUI 造出来的文件长什么样
4. **取两份参考提取**
   - `python -X utf8 lib\pylabview\pylabview\readRSRC.py -x -m gen\tmp\w54\bool_only.vi`
     （注意：`-x` 没有 `-o`，输出写到"当前目录/<VI 名>/"——先 `cd gen\tmp\w54` 再跑）
   - 同样对 `donor_bool.vi` 做一次
5. **对比 DTHP（关键一步）**
   - 打开两份提取里的主 XML，找 `<DTHP>` 段
   - 记录：`bool_only` 的 `TypeDescSlice Count` 是多少？Boolean 那两条堆记录后面**有没有实际数据块**（在 `<Section Format="binary…">` 之类里）？
   - 把这两段 XML（各 30 行以内）贴回来
6. **加载测试（只需一次）**
   - 用 `gen\tmp\w54\` 下一个**手工改过**的副本（我可以按第 5 步的回贴内容生成）在 LabVIEW 里打开
   - 判据：能打开 + 前面板控件名字正常 + 框图端子能接线 = 机制成立；报 6503/5574/5005 或崩溃 = 记下错误码

## 回贴什么（3 项）

1. 第 2 步 `donor_types.json` 里 `Boolean` 那段（20 行以内）
2. 第 5 步两份 `DTHP` 段原文（各 30 行以内）
3. 第 6 步的加载结论：`LOAD_OK` / `LOAD_FAIL <错误码>` / `CRASH`

## 不需要做的

- 不需要改 `gen\templates\` 里的任何模板
- 不需要跑 `g2.bat`（那是另一件事，`docs\G2_DAY_CHECKLIST_zh.md`）
- 不需要装 NI-VISA（与本实验无关）

## 结果怎么用

- `LOAD_OK` → D-043 的 `NEEDS_TYPE_APPEND` 可以降级成"可自动补"，M4-a 的 17 个缺 FP 控件组件里
  `Boolean/NumInt32/NumUInt32/String/Path` 五类可以离线造 VI 的前面板部分，GUI 时间再省一轮。
- `LOAD_FAIL` / `CRASH` → 记录错误码，`fp_construct.ok` 保持 false，
  M4-a 回到"GUI 造组件 VI"（`docs\GUI_COLLECTION_ORDER_zh.md`）。
