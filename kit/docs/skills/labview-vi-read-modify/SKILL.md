---
name: labview-vi-read-modify
description: '读懂已存在的 LabVIEW VI 并改对：离线 IR、框图拓扑、连接器/端子映射、类型树（簇/数组/引用）读取，以及接线、拆线、插原语、改常量、批量改计划、挪节点并做回读差分与真机验证时使用；触发词：读VI、看框图、连线拓扑、端子、连接器、类型树、簇、引用、改线、接线、拆线、插原语、改常量、批量改、apply、差分、vi_ir、vi_flow、diagram、type_tree、panel、读回值、LOAD_OK、mirror；English: inspect an existing LabVIEW VI, block-diagram topology, connector pane and terminal map, type tree (cluster/array/refnum), rewire a VI programmatically, edit numeric constants, batch edit plan, diff the diagram after an edit, read front-panel values.'
---

# 读写已存在的 LabVIEW VI（读清楚 → 改对 → 读数验回来）

> 本 skill 只管**已有 VI** 的读与改。从零生成、堆级重建看 `labview-vi-heap`；验证分级与门禁看 `labview-verify`。
> 结论都有真机证据：`m3a1_e3f.vi` 原本是 `(A+B)*B`，拆一根线、接一根线之后，`A=3,B=5` 从 `40.0` 变成 `8.0`，门禁 `LOAD_OK`。

## 何时用

- 要**看懂**一个 VI：有哪些控件/指示器、连接器怎么排、框图里谁连谁、某个簇/引用到底是什么类型。
- 要**改**一个已有 VI：接/拆一根线、插一个原语、挪位置，同时不能把 VI 改坏。
- 遇到「值读不到」「改完打不开」「改完数值不对」时，定位问题在哪一层。

## 三件套（谁负责什么）

| 工具 | 干什么 | 要 LabVIEW 吗 | 关键点 |
|---|---|---|---|
| `tools\vi_ir.py` | 纯离线读：SR/BDHb/FPHb → JSON；`--diagram` 出拓扑；`--types` 出类型树 | 不要 | 结构真相的唯一来源；降级原因写进 `degradations` |
| `tools\lv_bridge.py panel` | 真机读值：起 VI、`--set` 写控件、`--get` 读指示器 | **要** | 由 32 位 cscript 驱动；值以字符串返回，读不到给 `<no-com-read>` |
| `tools\vi_flow.py` | 读 → 改 → 回读差分 → 门禁 → 跑数值断言，一条命令 | 改/跑要 | `read / wire / unwire / add-prim / remove-prim / move / rewire / set-const / run / apply / prims`，每步都打「新增/删除/保留」 |

## 一页速查

| 机制 | 规则 | 实测 |
|---|---|---|
| 两种 uid | **控件 uid ≠ 端子 uid**；接线用 `terminal_uid`（fPTerm 的 uid），控件 uid 只用来认名字 | `输入A uid=72 端子=74` |
| 连线身份 | 一条线按**端点签名** `owner(param_index)` 比（有名字的端优先用名字），**不看 signal uid**（每次保存都会重编号） | `vi_flow.link_signature` |
| 分支 | 一个输出接两处 = 同一条 signal 的 `terms` 里 3 个端点 | `312:[126,302,309]` |
| 结构内部 | 循环/Case 里的节点在子图里，`links[].diagram_owner` 指向所属结构 | `diagram_owner` 字段 |
| 类型树 | `TypeID n` → Consolidated → VCTP → FlatTypeID；簇/数组/引用都能还原 | `Cluster{...}` / `Array[?]` / `Refnum{...}` |
| 原语 key | `prim_res_id + "_" + prim_index`：加=`1050_103`、乘=`1052_105`；`diagram` 节点带 `prim_name` / `prim_syntax`（查 `gen\scan\prim_lib.json`），`read --diagram` 直接打印 `prim#297 Add (in1 + in2)`；端点描述也可写语义名 `Add.in1` / `Add.out`（同名多实例报“不唯一”） | `prim#297` |
| 常量 | 框图 `bDConstDCO` 的 `ConstValue` 是大端 hex（String 是 4 字节长度 + UTF-8 字节）；`read` 按类型解出数值/布尔/字符串，`set-const` 按原宽度回写 | `常量 dco uid=206 NumFloat64 = 3.0` |
| 存盘 | 改完必须让 LabVIEW 重算线表（`save_vi.vbs`）；纯文本改不会重算 | `SAVED` |

## 标准流程（改一个 VI）

1. **读**：`vi_flow read --vi <VI> --diagram` → 记下要动的**端子 uid**和 `signal uid`。
2. **定位**：框图里 `prim#<uid> terms=<n>`、`连线 <signal>: <端点> -> <端点>`；要改哪根线，看它两端是谁。
3. **改**：`unwire --signal <S>` / `wire --from-uid <A> --to-uid <B> [--remove-signal <S>]`；不想数 uid 时用
   **端点描述**：`wire --from <起点> --to <终点>`（`--from-uid` 与 `--from`、`--to-uid` 与 `--to` 各二选一），
   或 `rewire --at <输出端子> --from <新源>`。端点可写 `prim#304.in2` / `输入B` / `prim#297.out` /
   `Add.in1`（原语语义名，来自 `read --diagram` 的 `prim#297 Add` 行；同名多实例会报不唯一）；
   **没接线的端子也能按名字找**（控件/指示器名、`prim#<节点uid>.inN` / `.out`）——`read` 拿到的
   控件/指示器名字与 `terminal_uid` 会一起交给解析器。`--dry-run` 先看解析结果。
   `apply` 计划里的 `wire` op 同样接受 `from` / `to` 描述，和 uid 二选一。
   删原语节点用 `remove-prim --node <prim 节点 uid>`（会连带清掉该节点端子上的线：残留 ≤1 端点整条删，
   其余裁剪重数）；改常量值用 `set-const --const-uid <dco uid> --value <新值>`（dco uid 见 `read` 输出的「常量 dco uid=…」行）。
   **多步一起改**用 `apply --vi <VI> --plan plan.json --out <OUT>`：plan 的 `ops` 依次串行
   （每步读回），可带 `run` 段做数值断言，见 `references/edit-and-bridge.md`。
   `--out` 写新文件，**别覆盖原件**。
4. **回读差分**：`vi_flow` 自动对比改前改后（`连线：新增 X / 删除 Y / 保留 Z` + 逐条 `+/-`）。
5. **真机验**：`--verify` 走 `lv_gate` 拿 `LOAD_OK`；**数值**用
   `vi_flow run --vi <OUT> --set 输入A=3 --set 输入B=5 --expect 结果=64`（跑一遍 + 断言，rc=0 才算过，数值不符 rc=4）。
6. 数值不对 → 回第 2 步查端点接错没有；打不开 / broken → 看 `labview-vi-heap` 与 `labview-verify` 的红线。

## 五个常见任务

| 想做什么 | 命令骨架 |
|---|---|
| 看清一个 VI | `vi_flow read --vi <VI> --diagram` |
| 拆一根线 | `vi_flow unwire --vi <VI> --signal <S> --out <OUT>` |
| 换/加一根线 | `vi_flow wire --vi <VI> --from-uid <A> --to-uid <B> --remove-signal <S> --out <OUT> --verify`（或 `--from 输入A --to prim#219.in1`） |
| 按拓扑描述换源 | `vi_flow rewire --vi <VI> --at prim#304.in2 --from prim#297.out --out <OUT> --verify` |
| 插一个原语 | `vi_flow add-prim --vi <VI> --key Add --in1 <T> --in2 <T> --out1 <T> --position 500,300 --out <OUT> --verify`（`--key` 也收 `1050_103` 这种 key） |
| 删一个原语节点 | `vi_flow remove-prim --vi <VI> --node <prim节点uid> --out <OUT> --verify`（节点 uid 见 `read --diagram` 的 `prim#304` 行；会一并删/裁剪其端子连线） |
| 查原语名字/语法 | `vi_flow prims --search add`（列 key / 语义名 / 语法 / verified） |
| 改一个常量值 | `vi_flow set-const --vi <VI> --const-uid <dco uid> --value 10 --out <OUT> --verify` |
| 多步一起改 + 断言 | `vi_flow apply --vi <VI> --plan plan.json --out <OUT> --verify`（plan 的 `ops` + 可选 `run`） |
| 跑数值断言 | `vi_flow run --vi <OUT> --set 输入A=3 --set 输入B=5 --expect 结果=64` |
| 只看结构不改 | `python tools\vi_ir.py <VI> --diagram --types --json` |

> `add-prim` 的 `--key` 可写 `1050_103` 这种 key，也可写语义名（`Add` / `Multiply`，忽略大小写、只认全名；
> 同名多实例不支持），目录用 `vi_flow prims [--search add]` 查。原语样例块先找 `gen\scan\blocks\<key>.xml`，目录缺失或没这个文件时自动回退到
> `gen\scan\catalog_*.json` 里内嵌的 `samples[].block`（仓库不带 `blocks/` 目录，别以为它坏了）。
> `gen\scripts\inspect_prim.py <key>` 同样支持回退，可先用它看端子结构。

## 环境硬约束（踩过坑）

- **「改」必须在工作区外的解释器下跑**：仓库内启动的进程（含其所有子进程）拿不到 LabVIEW 的 COM，
  `save_vi.vbs` 报 `缺少对象: ''`。`vi_flow` 会提示，`--verify` 自动挑装了 `lxml`+`Pillow` 的外部解释器。
- **LabVIEW 必须开着**：`normalize` 与 `panel` 都要活着的 LabVIEW（先 `python tools\lv_bridge.py probe --json`）。
- **不要用管道**接 cscript 输出（沙箱里会被掐）；`vi_flow` 内部已改成写日志再读。
- VI 路径传**绝对路径**（相对路径会让底层 `readRSRC.py` 报 `[Errno 2]`），`vi_flow` 已自动绝对化。

## 红线

- 不在原件上改：一律 `--out` 到新文件，原件保留，回滚成本为 0。
- 不手改 `wireTable`、不新建/改连接器、不碰 `polyIUse` —— 已证失败路线，见 `labview-vi-heap` 红线。
- `diagram()` 只读；写入动作目前只有 `vi_flow` 那六个（wire / unwire / add-prim / move / rewire / set-const），多步串行用 `apply` 计划（底层仍是这六个，逐 step 读回），别的图形状还没验证。
- 全量 `pytest tests\L0`（1300+ 条）约 12 分钟才跑完，不是挂死；平时跑定向用例即可。

## 交叉引用

- `references\ir-schema.md`：`analyze()` / `diagram()` / `type_tree()` 字段表 + `degradations` 码。
- `references\edit-and-bridge.md`：`vi_flow` / `vi_edit` 每个旗标、`lv_bridge panel` 语义、外部解释器挑选规则。
- `references\recipes.md`：可直接复制的命令与真实输出样例。
