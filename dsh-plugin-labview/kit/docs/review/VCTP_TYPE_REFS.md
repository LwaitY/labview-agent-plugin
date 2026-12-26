# VCTP 类型表：控件/端点引用的到底是哪张表

> 结论先行：**FP/BD 里写的是 `TypeID(k)`，`k` 是 `<TopLevel>` 的 `Index`，不是 FlatTypeID。**
> 这条一旦弄错，`fp_construct` 会把控件指到错误的类型上——文件仍能写出来，LabVIEW 也可能打开，
> 但控件类型是错的（最坏情况是打开即崩）。
>
> 本文所有数字都可用 `python -X utf8 tools\vctp_probe.py --vi <vi> --extract <dir>` 复现。

## 1. 三段结构（都在主 XML 里）

| 段 | 内容 | 例子（`gen\extract\skeleton\skl.xml`） |
|---|---|---|
| `<VCTP>` | 按出现顺序的 `<TypeDesc ...>`，即 FlatTypeID 0..N-1；每项前有 `<!-- FlatTypeID n: ... -->` 注释 | 6 项：0=Void、1=Function(0x200)、2=Function(0x0)、3/4/5=NumFloat64（结果/输入B/输入A） |
| `<VCTP><TopLevel>` | `<TypeDesc Index="k" FlatTypeID="f" />`，**k → f** 的映射；同一个 f 可出现多次 | skeleton：1→1, 2→2, 3→3, 4→3, 5→4, 6→4, 7→5, 8→5（8 项） |
| `<DTHP>` | `<TypeDescSlice IndexShift="s" Count="c" />`：堆（FP/BD）使用 VCTP 末尾那一段 | skeleton：`s=3, c=6` |

`lib\pylabview\pylabview\LVblock.py` 的 `class DTHP` 注释原文：

> "In LV8.0.0.1 and newer, the block only contains starting index and count within the VCTP
> section of the slice which is used in Heaps. The slice used by heaps is always at end of VCTP
> - so index + count from this section is actually equal to total amount of entries stored in VCTP."

## 2. 引用写法：`TypeID(k)` 是**文本**

```xml
<SL__arrayElement class="fPDCO" uid="201">
  <typeDesc>TypeID(1)</typeDesc>          <!-- ① 控件自己的端子类型 -->
  <ddo class="stdNum" uid="186">
    ... <partsList elements="7"> ... </partsList>
    <typeDesc>TypeID(2)</typeDesc>        <!-- ② 数据/外观类型（挂在 ddo 上，不是 annex） -->
    <MouseWheelSupport>2</MouseWheelSupport>
```

- 不是 `TypeID="1"` 这种属性（早期 R12 报告里写成"`typeDesc TypeID(k)`"容易被误读成属性，
  用正则 `TypeID="(\d+)"` 去抓会**一律抓空**——我第一次探针就踩了这个坑）。
- `k` 必须是 `<TopLevel>` 的键，否则该控件/端点的类型解析不到。

### 2.1 一个控件有**两条**引用，且必须走 XML 树归集（wave-46 更正）

第一版探针按行扫描 + "最近一个 `<SL__arrayElement>`"猜归属，把 ② 错记到了内嵌的
`annex` 部件（`partID 66 / rsrcID 21004`）身上。真实归属是 `ddo` 自己。
改用 ElementTree 后，`gen\extract\skeleton` 的实测归属为：

| 持有者 | class | uid | TypeID | → FlatTypeID | 说明 |
|---|---|---|---|---|---|
| `SL__arrayElement` | `fPDCO` | 201 | 1 | 1（Function） | 端子类型 |
| `ddo` | `stdNum` | 186 | 2 | 2（Function） | 数据/外观类型 |
| `SL__arrayElement` | `fPDCO` | 87 | 3 | 3（NumFloat64） | |
| `ddo` | `stdNum` | 72 | 4 | 3（NumFloat64） | |
| `SL__arrayElement` | `fPDCO` | 60 | 5 | 4（NumFloat64） | |
| `ddo` | `stdNum` | 43 | 6 | 4（NumFloat64） | |

由此得到两条硬结论：

1. **`fPDCO.typeDesc` 不是"控件的数据类型"**——它指端子类型（`Function`，带 12 槽）；
   数据/外观类型在 `ddo.typeDesc`。第一版 `fp_assemble` 只往 `fPDCO` 写了新类型号，
   等于把"数据类型"塞进了"端子类型"槽位，**这一步需要在 `fp_construct` 之前改掉**。
2. **FT 上的 `Label` 不能当控件名用**：上面 uid 60 的控件（名字应为输入A）两条引用都落到
   带 `Label="输入B"` 的 FT4。模板里的 FT 标签是历史遗留，**不能拿来做"同名即复用"的判据**
   （`vi_type_import` 目前用 `signature + Label` 判复用，在 `fp_construct` 场景里要放宽到只看 signature）。

## 3. 两个样本的实测数字

| VI | FlatTypeID | TopLevel 项 | DTHP (s, c) | s + c | \|TopLevel\| + 1 | FPHb 引用 |
|---|---|---|---|---|---|---|
| `skeleton_io.vi` | 6（0..5） | 8 | (3, 6) | 9 | 9 | `[1,2,3,4,5,6]` |
| `sub_add_template.vi` | 6（0..5） | 11 | (3, 9) | 12 | 12 | 有（3 个控件） |

**经验不变式（本仓反推，不是 NI 文档）**：`IndexShift + Count == |TopLevel| + 1`。
两个样本都成立；`tools\vctp_probe.py` 把它作为 **warning 级**检查（`--strict` 时升级为失败），
因为只有两个样本，不足以当硬规则。

## 4. 对 `fp_construct` 的三条直接后果

1. **追加类型 = 三处同步改**：`<VCTP>` 里加 `<TypeDesc>`（FlatTypeID 顺延）、`<TopLevel>` 里加
   `Index → 新 FlatTypeID` 的映射、并让 `DTHP` 的 `shift+count` 继续满足上面的不变式
   （所以 DTHP 的 `Count` 必须跟着 TopLevel 项数走，不能只改一处）。
2. **写类型号要写 TopLevel 的 Index，且分两个槽位**：`fPDCO.typeDesc` = 端子类型（Function），
   `ddo.typeDesc` = 数据/外观类型。`fp_assemble` 当前只写了 `fPDCO` 一条（并直接用了目标
   FlatTypeID），**写 .vi 之前必须先修**。
3. **改完必须回读**：`tools\vctp_probe.py --extract <重建后提取目录>` 要重新 `OK`，
   否则说明 VCTP/TopLevel/DTHP 三者已经不一致（这时候不该拿去给 LabVIEW 打开）。

## 5. 尚未回答的问题（留给 `fp_construct` 的 spike）

- `TopLevel` 里同一个 FlatTypeID 出现两次（如 3→7、8→5）分别代表什么（堆槽 vs 顶层槽？）；
- 新增控件后 `DTHP.Count` 该 +2 还是 +1（`skeleton` 6 个 FT 对应 `c=6`，`sub_add` 6 个 FT 却是 `c=9` → 与 FT 数无关）；
- `BDHb` 在 skeleton 里 0 个 `TypeID(k)` 引用（BD 为空），所以"BD 端点类型引用"这条路径**还没有样本**；
- 端子类型（`Function` FT）的 12 个槽位里，哪几个槽对应"这个控件能接什么"（决定 clone 时能否直接复用 donor 的 Function FT）。
