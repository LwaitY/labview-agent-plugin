---
name: labview-vi-heap
description: '读写 LabVIEW .vi 的二进制/XML 堆结构（RSRC/BDHb/FPHb、类型表、wireTable、子VI 链接）时使用；触发词：VI 二进制、heap、RSRC、BDHb、FPHb、FlatTypeID、Consolidated、wireTable、6503、5005、5574、坏 VI、连接器、子VI 链接；English: LabVIEW VI binary format, heap objects, type table, wire routing, broken VI.'
---

# LabVIEW VI 堆结构与生成规则

> 全部结论来自实测；标注「假设」的是作者推测、未验证。机制全文见 `references\blocks.md`，错误码见 `references\errors.md`。

## 何时用

- 要**程序化生成或修改 VI**（不通过 LabVIEW GUI），尤其是加控件、接线、分支、循环、子VI 调用。
- VI **能加载但 broken / 运行 6503 / 控件名 5005 / 保存 0x2 / 加载崩溃**。
- 需要判断某个改动是否"结构级安全"（会不会让 LabVIEW 崩溃或让 COM 假死）。

## 一页速查

| 机制 | 一句话规则 | 证据 |
|---|---|---|
| 类型四层映射 | heap `TypeID n` → Consolidated `n+2` → VCTP `TopLevel Index` → FlatTypeID；**`typeDesc` 里填 heap TypeID** | B §M1（`docs\REPORT.md:585`） |
| 控件名 | VI Server 名**只**来自 FlatTypeID 的 `<Label>`，不是可见标签 | B §M2（`REPORT.md:1588`） |
| 新增控件 | 必须 **fPDCO + ddo 两个 heap** → 同一新 FlatTypeID，`TypeDescSlice.Count += 2` | B §M3（`REPORT.md:1595`） |
| uid | FP/BD 共用一个 uid 空间；新对象从 **MUID+1** 发号并更新 MUID；**重复 uid 必崩** | B §M4（`REPORT.md:150`） |
| 分支 | 扇出 = **同一条 signal 的 termList 追加端点**，不是新建一条 signal | B §M5（`REPORT.md:191`） |
| 线表 | 2 端点可占位 `0208`；**3+ 端点必须黄金值** `07000800000500032B363D468640`；完整路径交给 LabVIEW 规范化 | B §M6（`REPORT.md:411`） |
| 循环出值 | 用 `lSR`/`rSR` 移位寄存器 + 登记 `srDCOList`；**不要用输出隧道** | B §M7（`REPORT.md:473`） |
| 常量 | DBL=`8 字节大端 IEEE754 + 00`，I32=`4 字节大端`；`--cond 0` 归一为 `-1` | B §M8（`REPORT.md:624`） |
| 类型槽 | 新槽起点 = 骨架**实际** `TypeDescSlice.Count + 1`（禁止写死） | B §M9（`REPORT.md:1698`） |
| 子VI | `iUse`/`polyIUse` + `LIvi/VIVI` + `LIbd/IUVI`；链接编号空间 = **VCTP TopLevel Index**；每调用点 5 堆槽 | B §M10（`REPORT.md:673`） |
| 连接器 | **不能**文件级新建/改（`CONP/CPC2/conPane` 手改 → 打开即无法保存） | B §M10/D5（`REPORT.md:1793`） |
| GUI 骨架 | **离线自建/移植的结构能 `LOAD_OK`，但一运行就崩**；同一张 netlist 用 GUI 做过的骨架生成则数值正确 → 结构一律用 GUI 骨架，别指望堆级凭空造 | 2026-12-13（`docs\HANDOFF_2026-12-04_zh.md` §12） |

## 标准操作流程

1. **只读探查**（不起 LabVIEW）：
   `python <repo>\gen\scripts\vi_edit.py dump --vi <vi>`
2. **提取为 XML**（cwd 必须是 pylabview 根，否则 `ModuleNotFoundError`）：
   `cd <repo>\lib\pylabview` → `python pylabview\readRSRC.py -i <vi> -x -m <repo>\gen\extract\<tag>\<tag>.xml`
3. **定位要改的块**：`python <repo>\gen\scripts\block_extract.py <tag>_BDHb.xml --list`
   再用 `block_extract.py <tag>_BDHb.xml <uid>` 输出整块，只改 ASCII 字段与数值字段。
4. **重建**：`python pylabview\readRSRC.py -c -m <tag>.xml -i <repo>\gen\out\<name>.vi`
5. **必须规范化**（LabVIEW 重算线表/类型表；否则交付物带占位线表）：
   `cscript //Nologo <repo>\gen\scripts\save_vi.vbs <repo>\gen\out\<name>.vi` → 期待 `SAVED`
6. **结构自检**（够便宜，先做）：回提取后跑 `python <repo>\gen\scripts\uid_graph.py <out>_BDHb.xml <out>_FPHb.xml`，断言 `悬空引用: 0 | 重复定义 uid: 0`。
7. **交给 labview-verify** 做加载/运行验证（见 skill `labview-verify`）。

## 六个常见改动怎么做

| 想做什么 | 改哪里 | 必须同步 | 机制 |
|---|---|---|---|
| 加一个（数值）控件 | FPHb 加 `fPDCO` + BD 加 `ddo`，两 heap → 同一新 FlatTypeID（Label=控件名） | `TypeDescSlice.Count += 2`、两条 TopLevel 行 | M3/M9 |
| 加一个原语节点 | 克隆 donor 的 7 对象块（prim+3 term+3 dco），改 `bounds`/`zPlaneList` 计数 | 新 uid = `MUID+1`…、MUID 更新 | M4 |
| 加一条新线 | 新建 `<signal>`，`termList` 2 个端点 | wireTable 用 `0208` 占位或克隆同形状 | M6 |
| 做扇出（一个输出接两处） | **同一条 signal** 的 `termList` 追加第 3 个端点 | wireTable 改黄金值 `07000800000500032B363D468640` | M5/M6 |
| 给循环加输出值 | 结构加 `lSR`/`rSR` 与输出端子 | `srDCOList` 登记 rSR 的 dco；别用输出隧道 | M7 |
| 改控件名 | 改 FlatTypeID 的 `<Label>` | 全局唯一；改 caption 无效 | M2 |

## 红线

- 不改用户原生 VI、不写 LabVIEW 安装目录、不改注册表；参考 VI **先复制**再提取（`REPORT.md:1541`）。
- 不手写 wireTable 编码器、不改 `LIvi/LIbd` raw 段（→ 5574）、不程序化建/改连接器、不拼 `polyIUse`——全是已证失败路线（B §D2/D4/D5）。
- 编辑后必须让三处登记与计数同步（`nodeList`/`zPlaneList`/`srDCOList`、`elements`/`Count`），否则解析越界**直接崩溃**（B §M15）。
- 坏 VI 会让 COM 假死约 1 分钟：**先静态校验，再碰 COM**；坏一次等 ≥60s。

## 交叉引用

- `references\blocks.md`：M1–M15 机制全文（字段名、字节编码、objFlags、类型导入算法）。
- `references\errors.md`：错误码速查 + 每个码的诊断顺序 + 已证实/假设标注。
