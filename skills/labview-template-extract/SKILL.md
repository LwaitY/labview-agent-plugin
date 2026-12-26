---
name: labview-template-extract
description: '从已有 VI 提取结构、搭模板、做参数化并登记复用时使用；触发词：模板、template、提模板、照这个 VI 做、donor、extract、block_extract、registry、加结构、While/Case/序列/文件读写模板；English: LabVIEW VI template, extract structure from donor VI, parameterize template, template registry.'
---

# VI 模板提取与参数化

> 核心判断：**纯 Python 拼不出所有结构**。已证失败：wireTable 手编码、连接器新建、polyIUse、raw 段改写。
> 能拼的（原语/常量/接线/分支/循环/子VI 调用）直接生成；拼不动的一律"**人在 GUI 搭一个模板 → 程序只改槽位**"。
> 详细流程见 `references\workflow.md`；模板清单与类名见 `references\templates.md`。

## 何时用

- 要新增一种**结构**（序列、事件、Timed Loop、属性节点）或**vi.lib 调用**（文件读写等）而现有生成器做不到。
- 要照着某个真实 NI 示例/用户 VI 的做法复刻（它是 donor）。
- 要给现有模板**加槽位/换原语/换端子数**（如 `array_sum_template` 换 `1904_211` 变乘积）。
- 要回答"这个能力现在有没有模板、状态如何"。

## 一页速查

| 已有模板（`<repo>\gen\templates\`） | 用途 | 状态 |
|---|---|---|
| `skeleton_io.vi` (4007B) | 标量骨架，控件 输入A/输入B/结果 | ✅ 生产在用 |
| `while_template.vi` (3986B) | While + lCnt/lTst + 移位寄存器 | ✅ |
| `array_sum_template.vi` (4292B) | 数组归约；换 prim 即 SUM/PROD | ✅ |
| `array_maxmin_template.vi` (4745B) | Array Max & Min 四输出 | ✅ |
| `nested_for_case_template.vi` (5164B) | For 套 Case（阈值/真/假三常量） | ✅ |
| `file_write_template.vi` (6003B) / `file_read_template.vi` (6090B) | 分隔符 TAB 的写/读 | ✅ |
| `sub_add_template.vi` (4156B) | 3 端子子VI（连接器 0=结果/1=输入B/2=输入A） | ✅ |
| `flatseq_template.vi` | 平铺/层叠序列共用 `flatSequence` 类 | ❌ **待建** |
| `timedloop_template.vi` | Timed Loop（donor 已提取、重建 rc=0） | ⏳ 未落地 |

| 命令 | 用途 |
|---|---|
| `python <repo>\gen\scripts\block_extract.py <BDHb.xml> --list` | 列出所有块：`uid=… resID=… primIndex=… terms=… line=…` |
| `python <repo>\gen\scripts\block_extract.py <BDHb.xml> <uid>` | 打印整块 XML（缩进正确、可直接改） |
| `python <repo>\gen\scripts\structure_kit.py donors` | 看可用 donor |
| `python <repo>\gen\scripts\structure_kit.py inventory --dir <目录>` | 清点目录里的结构（写 `gen\scan\structure_inventory.json`） |
| `cd <repo>\lib\pylabview` + `python pylabview\readRSRC.py -i <vi> -x -m <out>\<tag>.xml` | 提取 donor 的 XML |

## 标准操作流程

1. **复制 donor，绝不动原件**：`Copy-Item <原VI> <repo>\gen\tmp\<tag>\<tag>_copy.vi`，只对副本提取（`REPORT.md:1541` 的文件探针流程即此纪律）。
2. **清点**：`structure_kit.py inventory --dir <目录>` 看目标结构有没有现成样本；没有就请人在 GUI 里搭（模板法唯一入口）。
3. **提取**：`cd <repo>\lib\pylabview` → `python pylabview\readRSRC.py -i <标签>_copy.vi -x -m <repo>\gen\templates\<tag>\<tag>.xml`。
4. **定位骨架**：`block_extract.py <tag>_BDHb.xml --list` 找结构节点（`class="forLoop"/"whileLoop"/"select"/"flatSequence"/"commentNode"/"iUse"/"polyIUse"`）与其内部块 uid。
5. **划槽位**：把**会变的东西**全部提升成输入控件（数据、路径、阈值、追加标志…），固定项留在结构里。控件名要精确（VI Server 名 = 新 FlatTypeID 的 `Label`，见 skill `labview-vi-heap` M2/M3）。
6. **写生成器**：`复制模板 → 改内部名（VI 内部名唯一，避免同名冲突）→ 改常量/原语 → readRSRC -c 重建 → save_vi.vbs 规范化（期望 SAVED）→ 交 labview-verify`。
7. **登记**：在生成器 + `docs\QUICKSTART_zh.md` 模板表里加一行"模板名 / 用途 / 状态 / donor 来源 / 证据"。**当前没有正式 registry.json**（`gen\manifests\` 只有 14 个 batch/vibe json）——新建时建议在其中加一个 templates.json：`{name, path, donor, class, slots[], status, evidence}`。
8. **验证**：不能只 OPEN_OK；必须跑一个"换参数后结果仍正确"的用例，写进 `gen\verify\batch_*.json`（流程见 skill `labview-verify`）。

## 红线

- **不改用户原生 VI/CDB 示例**；提取只在 `gen\tmp\` 的副本上做。只写 `<repo>\gen\`（+ `docs\`）。
- donor 若是官方 `mac_roman` 编码的 VI，**不要指望往里写中文名**（会乱码/无法写）；要么保持 ASCII 控件名，要么走"克隆子树进自己骨架"路线（M13）。
- 模板必须**独立可运行**、保存为独立 `.vi`、不进任何工程/库；文件名 ASCII 固定（`HOWTO_build_templates.md:7`）。
- 不要把 NI `vi.lib`/`examples` 示例打进公开仓库（许可与版本风险，`docs\review\D_tooling.md:453` §8）。
- 有了模板不等于有了能力：**模板锁死逻辑**，能力靠槽位数量决定；槽位不够就再搭一个，别硬改。

## 交叉引用

- `references\workflow.md`：完整七步流程、每一步的校验点与失败回退、命名/登记规范、序列与 Timed Loop 的侦察结论。
- `references\templates.md`：全部 15 个模板与 donor 的清单、结构类名与内部字段、编码/许可注意事项。
