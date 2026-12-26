# 模板法与提取流程详解

> 证据：`docs\REPORT.md` T11(1169,乱码)/T14(1347)/T15(1383)/T17(1461)/T19(1541)/T20(1578)、`docs\QUICKSTART_zh.md:88-109`、`gen\templates\HOWTO_build_templates.md`、`docs\REPORT.md:1541`（donor 复制纪律）、`docs\review\A_codebase_audit.md:366`（extract 可重建）。

## 0. 为什么有模板法

纯文件级生成能覆盖：原语节点、常量、接线/分支、For/While、Case、3 端子子VI 调用。
覆盖不了：任意端子的 vi.lib 调用（`polyIUse` 运行 6503，见 B §M11 的假设）、连接器新建/改（不可行）、输出隧道、复杂结构组合。
于是形成两条路线（`docs\HANDOFF_FILE_PROCESSING.md`：路线 A/B）：
- **A 参数化模板法（选用）**：人在 GUI 搭一次正确 VI，把可变项做成输入控件，程序只做"拷贝→改名→改常量→重建→规范化"。快、稳；缺点是能力被模板锁死。
- **B 子 VI 调用泛化（未通）**：程序拼任意调用节点。前置=类型导入 + 任意端子 + 连接器，工作量大且 COM 假死风险高。

## 1. 七步流程与校验点

### 步骤 1：备份与复制
```powershell
New-Item -ItemType Directory -Force <repo>\gen\tmp\<tag>
Copy-Item "<原VI路径>" <repo>\gen\tmp\<tag>\<tag>_copy.vi
```
- 校验点：原件 mtime/大小未变（对用户 VI 这是硬要求）。
- 失败回退：无（这一步不该失败；失败说明路径不可读）。

### 步骤 2：侦察结构是否存在
```powershell
python <repo>\gen\scripts\structure_kit.py donors
python <repo>\gen\scripts\structure_kit.py inventory --dir "<某目录>"
```
- 输出记到 `<repo>\gen\scan\structure_inventory.json`（15KB，半可重建）。
- 已知结论：`examples\Structures` 没有独立 While 样本；项目内 `Drop-Add-Function-Inside-While-Loop.vi` 实为**教程说明图**，没有真实 `whileLoop`（原始出处是原项目的历史文档 HANDOFF_STRUCT_ARRAY.md，未纳入本包；结论见 `docs\review\SUBVI_GEN_NTERM_AUDIT.md`）。所以结构样本通常要人搭。

### 步骤 3：提取 XML
```powershell
cd <repo>\lib\pylabview
python pylabview\readRSRC.py -i <repo>\gen\tmp\<tag>\<tag>_copy.vi -x -m <repo>\gen\templates\<tag>\<tag>.xml
```
- **必须在 pylabview 根目录运行**，否则 `ModuleNotFoundError`。
- `-t <cp>` 默认 `mac_roman`（官方示例），中文会乱；`--print-map VCTP` 可查类型表映射。
- 产物进 `gen\extract\`（当前 800 文件 / 3.61MB，**纯派生物、可随时重建**，A §4）。

### 步骤 4：定位骨架块
```powershell
python <repo>\gen\scripts\block_extract.py <repo>\gen\templates\<tag>\<tag>_BDHb.xml --list
python <repo>\gen\scripts\block_extract.py <BDHb.xml> <uid>     :: 打印整块
```
- 结构类名：`forLoop` / `whileLoop` / `select` / `flatSequence`（层叠与平铺共用！）/ `commentNode`（=Diagram Disable）/ `conditionalFeedbackDCO`（Feedback Node）/ `iUse` / `polyIUse` / `sequenceList`。
- 校验点：`--list` 里能看到目标结构与它引用的内部块 uid。

### 步骤 5：参数化（把变量提到控件）
- 变量清单化：数据 2D、文件路径（`是路径` 控件）、追加 Bool、转置 Bool、阈值、真假分支值、循环 N……
- 固定项：连接器、结构框图、隧道、常量引用关系。
- 命名：控件名一旦进模板就**被生成器按名寻址**（`SetControlValue("输入A", …)`）；改名必须同时改生成器与 `terminals_index.json` 思路的映射。
- 校验点：模板在 GUI 里能手工跑通过，且变量全部来自输入控件。

### 步骤 6：写生成器（拷贝→改名→改常量→重建→规范化）
```powershell
python <repo>\gen\scripts\<x>_gen.py build --out <repo>\gen\out\<name>.vi
```
生成器内部固定五步：
1) `shutil.copy(template, out)`；
2) 改**VI 内部名**（LabVIEW 只按内部名区分 VI，同名会冲突）；
3) 改常量/原语/端子（ASCII 与数值字段；`-inf (0xFFF…)` 之类 StdNum 文本要规范化）；
4) `pylabview\readRSRC.py -c -m <xml> -i <out>`（或直接改 copy 的 XML 后重建）；
5) `cscript //Nologo <repo>\gen\scripts\save_vi.vbs <out>` → 期望 `SAVED`。
- 失败回退：删 `gen\out\<name>.vi`，回到步骤 5 重搭模板；不要反复 Save 坏结构。

### 步骤 7：登记与验证
- 登记三处：①生成器 docstring ②`docs\QUICKSTART_zh.md` 模板表 ③（建议新建）`gen\manifests\` 下的 templates.json。
- 建议 schema：
```json
{"$schema":1,"templates":[{"name":"file_write_template","path":"gen/templates/file_write_template.vi",
 "donor":"用户 VI（F:\\LAB自动化\\…\\找波长.vi，只复制未修改）","classes":["polyIUse","select"],
 "slots":["数据(2D DBL)","文件路径(Path)","追加(Bool)"],"status":"ok",
 "evidence":["docs/REPORT.md:1541","gen/verify/batch_20261021_225353.json#file_write"]}]}
```
- 验证：`batch_run.py run --only <case>`，必须看到 `RUN_OK` + 值正确 + `vectors`；只有 `OPEN_OK` 不算。

## 2. 结构侦察的已知结论（可直接复用）

| 目标 | 结论 | 证据 |
|---|---|---|
| 平铺/层叠序列 | **共用 `flatSequence` 类**，只是显示不同 → 一个模板可覆盖两者 | `REPORT.md:1347` |
| Diagram Disable | `class="commentNode"`；语义验证：禁用帧放"Multiply 接字符串"本应 broken，VI 仍 `RUN_OK` ⇒ 禁用帧不参与编译 | `REPORT.md:1290` |
| Feedback Node | `conditionalFeedbackDCO/leftFeedback/rightFeedback/hiddenFBNode`；donor 语义混杂 → 不宜模板化 | `REPORT.md:1347` |
| Timed Loop | **可行**：donor 含 `timeLoop` + `flatSequence`，重建 rc=0、COM 加载 OK；需处理 13 处 `vilib` 与 `lTiming` | `REPORT.md:1347` |
| 文件读写 | 实为 `polyIUse` 调 `vi.lib\Utility\file.llb` 的 `Write/Read Delimited Spreadsheet (DBL).vi`；分隔符 TAB；"重置"=Replace 覆盖写 | `REPORT.md:1541` |
| 数组归约 | `1903_210` Sum / `1904_211` Product / `1907_203` Max&Min（4 输出）同一 donor 结构可换 key | `REPORT.md:1383`、`:1461` |

## 3. 编码与许可

- 官方示例多为 `textEncoding="mac_roman"`：**无法写入中文**，强行写会乱码；处理=保持 ASCII 或"克隆子树进自己骨架"（B §M13）。
- 中文标签乱码可用往返法修复（`fixtext.py`，`REPORT.md:391` 节）。
- NI 随附示例（`vi.lib`/`examples`）不要提交到公开仓库（版本与许可风险，`D_tooling.md:453` §8）；模板里保留来源注释。
