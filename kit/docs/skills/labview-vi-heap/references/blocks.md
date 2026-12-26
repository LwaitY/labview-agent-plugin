# VI 堆结构机制全文（M1–M15）

> 来源：`docs\review\B_history_and_mechanisms.md` §2（行号 76–200）。每条都带证据位置；「假设」= 未验证。
> 通用前提：VBScript 侧 `Err.Number = 5500 + LabVIEW 错误码`（6503→1003、6890→1390、5502→2）——`docs\REPORT.md:1016`。

## M1 类型系统四级映射

一个类型在文件里有四层身份：

```
heap TypeID n  →  Consolidated 表第 n+2 项  →  VCTP TopLevel Index  →  FlatTypeID
```

- 骨架 `skeleton_io` 的 `IndexShift=3`，即 `TopLevel Index = heap TypeID + 2`。
- **`typeDesc` 元素里填的是 heap TypeID**（不是 TopLevel、不是 FlatTypeID）。
- 有子VI 类型导入时，"系统条目数"变化 → `IndexShift` 不再是 3（`docs\REPORT.md:690`）。
- 联动改动：`DTHP TypeDescSlice.Count`、VCTP TopLevel 行、Consolidated 表必须一起动。
- 破坏后果：类型层级错位 → 控件名 5005；类型分裂 → 6503（VB 1003）。
- 证据：`docs\ROADMAP_zh.md:76`、`REPORT.md:568`。

## M2 控件名的唯一来源 = FlatTypeID 的 `<Label>`

- 受控实验（T20）：只改 FPHb 可见标题 → 原名仍有效、新名 5005；只改 FlatTypeID 的 `<Label>` → 新名有效、原名失效。
- 改名 = 改 Label 且保证全局唯一；改 caption 无效。
- 证据：`REPORT.md:580`、`REPORT.md:1578`–`1603`。

## M3 新增控件 = 两个 heap（fPDCO + ddo）+ Count += 2

- 原骨架里每个控件都占两个堆对象：FP 的 `fPDCO` 一个、`ddo`（类型描述）一个，两者的 typeDesc 指向**同一个** FlatTypeID。
- 只加 fPDCO：ddo 仍指向别的控件的 FT → 类型分裂 → 控件"有对象但没名字"（5005），值设不进。
- 正确做法：两个 heap、两条 TopLevel 行 → 同一个新 FlatTypeID（Label=控件名）、`TypeDescSlice.Count += 2`。
- 证据：`REPORT.md:1590`–`1596`、`ROADMAP_zh.md:79`。

## M4 全局 uid 空间 + MUID

- FP 与 BD 共用一个 uid 空间（BD 的 `fPTerm`/`dco` 直接引用 FP 的 `fPDCO`）；`MUID` = 全局最大 uid。
- 克隆出新对象时必须 `MUID+1, +2 …` 发号，落地后把 MUID 更新为最大者；同时改 `bounds`、`zPlaneList` 计数。
- **重复 uid → LabVIEW 进程直接崩溃（RPC failed），不可恢复**（`REPORT.md:150` 附加实验）。
- 证据：`REPORT.md:76`–`103`（add 样本：BD 引用 FP 的 113/307，MUID=320）。

## M5 扇出 = 一条 signal 多端点

- 同源多目的 = 同一条 `<signal>` 的 `termList` 追加一个端点（elements 2→3）；**不是**新建第二条 signal。
- 反面证据：两个 signal 共享同一端子 = 非法结构，LabVIEW **加载即崩溃**（H2/H3b/G3，`REPORT.md:223`）。
- 改道 = 替换端子 uid；新线 = 新 signal。
- 证据：`REPORT.md:191`–`203`（黄金样本 signal uid=272，3 端点）。

## M6 wireTable：黄金路径 + 只能靠规范化

- `compressedWireTable` 只是布线**提示**：2 端点简单线可用占位 `0208`（能加载能跑，但显示路径不自然）。
- **3+ 端点必须用黄金值 `07000800000500032B363D468640`**；用 0208 → broken 6503（`REPORT.md:411`）。
- 已解码部分：头部字节 + 单字节值序列、`0xFF + u16BE` 转义、简单 L 形 `值2≈Δx+25`、`值1≈Δy-6`。
- **障碍**：不同几何可产生相同线表（`040800001EC2 @py=530..570`）⇒ 线表不是完整路径，路径由 LabVIEW 布线+避障算法推导（`REPORT.md:436`–`470`）。
- 正确做法：写占位/克隆同形状线表 → `save_vi.vbs` 规范化 → **以规范化后的文件为交付物**。

## M7 循环出数据 = lSR/rSR + srDCOList

- For/While 里出数据**不能用输出隧道**（通道 A 不支持），必须左/右移位寄存器，并把 rSR 的 dco 登记到结构 `srDCOList`。
- 克隆循环子树时：删掉样本自带的 auto-index 隧道（搬运后类型不一致 → broken，`REPORT.md:1209` T11 乱码节的结论可由代码反推）。
- `N`/`i` 必须是 `NumInt32`；DBL→I32 隐式强制可接受。
- 对照实验：端子悬空易 broken（asis/n 均 broken，ni 通过，T3）。
- 证据：`REPORT.md:473`、`:1169`（T10 该节文本损坏）、`ROADMAP_zh.md:80`。

## M8 常量编码

- `bDConstDCO.ConstValue`：DBL = **8 字节大端 IEEE754 + 尾随 `00`**；I32 = **4 字节大端**。
- 常量归属：BD 的 `sRN` termList（定义）+ `zPlaneList`（引用），**不进 `nodeList`**。
- 嵌套参数化的三个常量 dco 固定编号：阈值 `#350`、真分支 `#411`、假分支 `#439`。
- `cond=0` 内部归一为 `-1`（`i>=0` 时 `i<0` 与 `i<-1` 等价）；不归一会导致 VI 损坏、保存 `0x2`。
- 证据：`REPORT.md:624`、`REPORT.md:1776`–`1790`。

## M9 类型槽起点 = 实际 `TypeDescSlice.Count + 1`

- 早期写死 `7`，在有多余槽的骨架（`skeleton4`）上与既有槽冲突 → 新控件名失效/值设不进。
- 正确做法：从骨架 extract 读实际 Count，+1 起分配；顺序追加 堆 typeDesc / Consolidated / TopLevel。
- 证据：`REPORT.md:1698`（T23 修复）、`docs\HANDOFF_NEST_FOR_CASE.md:81`。

## M10 子VI：iUse / polyIUse + LIvi/VIVI + LIbd/IUVI

- 调用节点 `class="iUse"`（`polyIUse` = 多态调用）；端子 `iUseDCO` 的 `paramIdx` = 连接器序号（objFlags 输出 4096、输入 36864）。
- 被调 VI 链接表：`<LIvi><LVIN><VIVI>`（`LinkSaveQualName` + `LinkSavePathRef`）；相对引用 = `TpVal="1"` + `["","文件名.vi"]` ⇒ 被调 VI 与调用者**同目录**即可解析；`<vilib>` 占位 = vi.lib 路径。
- **每个调用点占 5 个堆槽**（4 端子类型 + 1 连接器 Function），FlatTypeID 层共享；`LIbd`/`IUVI` 每调用点一条（`LinkOffsetList` = 调用节点 uid 十六进制，实测 `0x34`=52、`0xF7`=247）。
- 链接的类型编号空间是 **VCTP TopLevel Index**（不是 FlatTypeID/heap TypeID）；编号规律 `CONP=1 → LIvi 2..N → CPC2=N+1`。
- `type_import`：从 callee 的 CONP 取 TypeID → TopLevel → FlatTypeID，**后序遍历**（叶子先、Function 后）追加到 VCTP 尾部并重编号（`collect_import_order()`）。
- **连接器不能文件级新建/修改**：手改 `CONP/CPC2/conPane/conNum` 后 pylabview 能重建，但 LabVIEW 打开即无法保存（`0x2`/RPC；`conn_gen.py` 是已留档的失败实验）。
- 证据：`REPORT.md:673`–`714`、`:690`、`:1837`、`:1793`–`1797`。

## M11 polyIUse 运行 6503（根因 = 假设）

- 现象：16 端子克隆、`<vilib>` 链接、类型导入、LabVIEW 规范化**全部 OK**，一运行就 **6503**；`connectorTM` 指向 `(DBL)` 或 `PolyVI` 都 broken。
- **假设（未验证）**：多态实例→具体实现的映射由 LabVIEW 编辑期分配（类似 propNode 的 `oMId` 绑定），规范化时被重置/丢弃 ⇒ 调用点无具体实现 ⇒ 6503。与 T8 的 propNode 阻塞同构。
- 当前唯一可靠路线：文件 I/O 走**参数化模板法**（`file_write_template.vi` / `file_read_template.vi`）。
- 证据：`REPORT.md:1860`、`docs\HANDOFF_SUBVI_NEXT.md`。

## M12 Case（`select`）与隧道 objFlags

- `termList` = 选择器 term（dco `caseSel`）+ 每个隧道一个 term（dco `selTun`）；`caseSel.termList` = 各帧内层选择器 term + 结构侧 term；`<tunnelList>` 引用 selTun 的 dco uid；`diagramList` 每帧一个 diag。
- 布尔帧映射 `<SelectRangeArray32>`（0→diag0 假，1→diag1 真）+ `selString`。
- 隧道输出三处 objFlags 固定：结构侧 term `4194368`、dco `2049`、帧内 term `4358144`。
- 帧内常量走该帧自己的 `sRN` + `zPlaneList`；根 `bounds` = `<shortCount>` 前最后一个 bounds；多对象插入先打哨兵 uid 再统一重映射。
- 证据：`REPORT.md:744`–`802`、`:1757`。

## M13 编码与文本纪律

- `.vi` 内 XML 有 `textEncoding`：官方 `mac_roman` donor **写不进中文**（`REPORT.md:1290`–`1320`）。
- Python 写文件统一 `newline="\n"`（`write_text` 默认 CRLF 会致 460B 差，`REPORT.md:160`）。
- VBS 必须 CRLF（LF → cscript "语句未结束"且行号误导）+ ANSI/UTF-16LE。
- `GetVIReference` 路径按 LabVIEW 进程 cwd 解析 → **一律绝对路径**。

## M14 COM 纪律

- 唯一稳定通道：32 位 `C:\Windows\SysWOW64\cscript.exe //Nologo` + VBS `CreateObject("LabVIEW.Application")`（附着已运行实例；多实例时用 `app.Version` 判 `25.1f0`）。
- `GetActiveObject`/ROT 不可用（`MK_E_UNAVAILABLE` 0x800401E3）；PowerShell `New-Object -ComObject` 不可用。
- **坏 VI 后 COM 假死约 1 分钟**（`RPC failed`，自恢复）。
- COM 侧不可用：`BDWinOpen`/`SaveAs`/`SaveInstrumentAs`/`VI.ConnectorPane`（438）；`FPWinOpen` 需带参数 `t.FPWinOpen True`。
- 证据：`REPORT.md:8`–`22`、`:1433`、`:1016`。

## M15 三处登记 + 计数同步

- BD 对象必须同时出现在 `nodeList`、`zPlaneList`；端子必须同时登记在所属 `sRN/termList` 与 dco；`elements`/`Count` 必须等于列表实际长度。
- 删块内元素**必须同步** `termList`/`dcoList` 的 elements，否则 LabVIEW 解析越界**直接崩溃**（`REPORT.md:904`–`940`）。
- 正则编辑必须锚定完整块：贪婪匹配误删相邻端子（`REPORT.md:264`）；引用元素（只有 uid 无 dco）不能当类型来源（`REPORT.md:1670`）。
