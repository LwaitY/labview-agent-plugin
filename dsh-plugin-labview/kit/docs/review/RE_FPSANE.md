# 逆向：`fpsane.cpp:569` 到底是什么检查（LabVIEW.exe 25.1f0）

> 起因：wave-70 打开我们生成的 `file_write_text_fp.vi` 时弹出
> `严重内部错误 0x1A7102DF: "fpsane.cpp", 行 569`，点确定后 LabVIEW **直接退出**。
> 本轮用逆向手段把这句话变成了可读的机制，并给出了一个 2 分钟就能定位边界的实验。

## 1. 方法（没有 Ghidra/IDA 也能做）

本机没有任何反汇编引擎（`ghidra` / `analyzeHeadless` / `ida64` / `hopper` / `rea` 全部 absent），
所以没有走 REA 的 MCP 路线，改用 `pefile` + `capstone` 直接读 PE：

| 步骤 | 做法 | 产物 |
|---|---|---|
| 1 | 在镜像里找 `fpsane.cpp` 字面量 | 只有一处，位于 `.data`，VA `0x0320655D` |
| 2 | 按这个 VA 找 4 字节引用 | **0 处** —— 说明它不是被直接引用的起点 |
| 3 | 往前找同一条池化字符串的头 | 真身是 `source\panel\fpsane.cpp`，VA `0x03206550`（MSVC 把目录前缀池化了） |
| 4 | 用头 VA 重扫全镜像 | **47 处**引用，全在 `.text` |
| 5 | 逐个引用点找紧邻的 `push 569`（`68 39 02 00 00`） | **恰好 1 处**：`0x010B7269` |
| 6 | 反汇编该处前后 | 拿到抛错序列与错误码立即数 |

脚本：`gen/tmp/re_fpsane.py` → `re_fpsane2.py` → `re_fpsane3.py` → `re_fpsane4.py` → `re_fpsane5.py` → `re_fpsane6.py`。

## 2. 结论：这是 LabVIEW 的**堆一致性检查器**，不是内存越界

抛错点（`0x010B7267` 起）：

```
0x010B7267  push 4                    ; 参数个数
0x010B7269  push 0x239                ; 行号 569
0x010B726E  push 0x3206550            ; "source\panel\fpsane.cpp"
0x010B7286  mov  esi, eax
0x010B7288  push 0x298ECC8            ; "Fatal insanities("
0x010B728F  mov  dword ptr [esi+0xc], 0x1a7102df   ; ← 弹窗里那个码
```

`0x1A7102DF` 是**我们自己看到的那个码**，它是「有致命 insanity」的总错误码，
不是具体缺陷码——具体缺陷码会被格式化成 `0x%08x` 打进消息里。

所在函数从 `0x010B60F0` 开始，长 4471 字节，里面被引用的字面量（`re_fpsane6.py` 实测 39 条）直接说明了它在查什么：

| 字面量 | 含义 |
|---|---|
| `Fatal insanities(` / `Nonfatal insanity (` / `Unreported insanities(` | 三类结论：致命 / 非致命 / 未上报 |
| `Insanity detected in heap %4c in "%s": {%s} (0x%lx)` | 按**堆**（`%4c` 是堆字母，F=前面板 / B=框图）逐个对象查 |
| `Insane %s%p(%d) in %4c of "%s": {%s} (0x%lx): owner=%p(%d)` | 对象的 **owner 链**不成立 |
| `Insane %sobject at %4c+%lx in "%s": ... ObjID is not an object` | 对象的 **ObjID** 指向的不是对象 |
| `Bad object ID: ` / `Bad object class: ` | ObjID 非法 / class 非法 |
| `dco and ddo` | 对象的 dco 与 ddo 必须成对 |
| `FPHP or BDHP in Ordering mode should have an orderList !!` / `This heap should not have an OrderList !!` | orderList 的**存在性规则**（两种模式互斥） |
| `orphan object: %p (%4c) %lx` / `Orphan objects will be deleted from ` | 有**孤儿对象**（不可从根到达） |
| `Last sanity check for the VI took ` | 这是保存/打开时的例行自检 |

**这意味着什么**：LabVIEW 不是在读文件时崩的，而是在**打开后的自检**里判定"这个堆自相矛盾"，
然后选择**主动终止进程**（所以是弹窗+退出，而不是报错继续）。我们生成的前面板堆里有一个**可判定的结构矛盾**。

## 3. 已经排除的

用 `gen/tmp/re_fphb_lint.py` 对崩溃件与正常件做同一套 uid 检查（从上面字面量反推的三条）：

| 检查 | 崩溃件 `file_write_text_fp.vi` | 正常件 `skeleton_io.vi` |
|---|---|---|
| 悬空 uid 引用（`ObjID is not an object` 的粗粒度版） | 0 | 0 |
| uid 重复定义 | 0 | 0 |
| owner 链接解析失败 | 0 | 0 |

→ 问题不在 uid 层面。剩下的嫌疑集中在 **`dco`/`ddo` 配对**、**ObjID（不是 uid）**、
以及**我们追加类型时改过的 `DTHP/TypeDescSlice` 与堆索引是否自洽**。

## 4. 下一步：2 分钟定位边界的实验（需要你开 LabVIEW）

已把阶梯摆好（`gen\tmp\re_ladder\`），**从最小开始逐个打开**，只记录"能开 / 崩"：

| 顺序 | 文件 | 新控件数 | 预期 |
|---|---|---|---|
| 1 | `1_control_Boolean.vi` | 1 | 若崩 → 单控件克隆就有问题，范围立刻缩小到一次克隆 |
| 2 | `2_controls_Path.vi` | 2 | 若崩 → 第二次克隆（新 uid / 新类型条目）有问题 |
| 3 | `3_controls_String.vi` | 3 | 若崩 → 第三次（String 走类型追加）有问题 |
| 4 | `4_crash_5term.vi` | 3（含 2 个 ALREADY_PRESENT 跳过） | 已知崩 |

**判读**：
- 只有 3、4 崩 → 锁定"类型追加（D-043/D-044）之后的堆索引"
- 2 就崩 → 锁定"第二次克隆的 uid/owner 记账"
- 1 就崩 → 连 `fp_newkind_chain` 的自洽判据都不够，需回到单控件层面重做

**每条只需回报：文件名 + 能开/崩 +（若崩）弹窗里的码与行号。** 崩溃前 LabVIEW 会退出，重开即可，不影响任何文件。

## 5. 根因：`DTHP` 的堆条目数写多了（已修）

把崩溃件和正常件放在一起按"类型表 ↔ 堆"对账，差异是**数量**不是结构：

| 量 | 正常件 `skeleton_io.vi` | 崩溃件 `file_write_text_fp.vi` | 应当 |
|---|---|---|---|
| VCTP 类型条目 | 8 | **13** | — |
| `TypeDescSlice Count`（堆条目数） | 6 | **18** | `13 - 3 + 1 = 11` |
| 堆注释行数 | 6 | **18** | 11 |
| 最大 consolidated 号 | 8 | **20** | ≤ 13 |

`IndexShift=3`，所以合法堆号只到 `13-3+1=11`；文件却声明了 18 条，第 12–18 条指向
consolidated 14–20 —— **类型表里根本没有这些类型**。LabVIEW 的自检按 heap 1..Count
逐个取类型，取到空指针就是"ObjID is not an object"一类的致命 insanity，
于是弹 `0x1A7102DF / fpsane.cpp:569` 然后**主动退出**。

写坏的代码在 `tools/fp_construct.py::patch_appended`：

```python
new_count = max(old_count, max_index)   # ← 把 TopLevel 索引当成堆条目数
```

TopLevel 里每个类型占 **2 个索引**，所以 `max_index` 天然比堆条目数大一截，
`Count` 被写成 18 而正确值是 11。

**修法**：不再增量补注释，改成**整块重建** `DTHP`（`tools/fp_construct.py::rewrite_dthp`）：
按 VCTP 条目数算出 `Count = entries - shift + 1`，逐条写 `heap k → consolidated k+shift-1`，
已有 kind 标注按 consolidated 号继承。重建是幂等的，跑多少次都自洽。

**验证**（`gen/tmp/re_dthp_verify.py`，对崩溃件原地重算）：

```
[BEFORE] entries=13 shift=3 Count=18 comments=18 max_consolidated=20
   problems: ['Count(18) != entries-shift+1(11)', 'consolidated(20) > entries(13)']
[AFTER]  entries=13 shift=3 Count=11 comments=11 max_consolidated=13
   problems: none
```

修好的主 XML 已用 `readRSRC -c` 重新打包成
`gen/tmp/re_cmp/fixbuild/file_write_text_fp.vi`（同时拷一份到 `gen/tmp/re_ladder/5_fixed_dthp.vi`）。
回归测试：`tests/L0/test_dthp_invariant.py`（4 例：越界 Count 被修正、幂等、kind 继承、条目不足报错），
`tests/L0/test_fp_construct.py` 等 38 例仍全绿。

## 6. 还没做到的（说清楚）

- **没有 GUI 之外的最终判据**：`LabVIEWCLI MassCompile` 本来可以当"打开即自检"的替身，
  但本机已有一个 LabVIEW 实例（PID 14168）占着 VI Server，CLI 启动的第二个实例连不上，
  连**已知正常**的 `skeleton_io.vi` 也会挂到超时（基线 150s 不返回）——所以这条路暂时不可用。
- 因此"这个文件现在打开不崩"仍需要一次人工确认（10 秒）。但**这次的修复不是猜的**：
  不变量是 LabVIEW 自己写的文件定义的，崩溃件的越界量是数出来的。

## 7. 这条线的价值

- 逆向把一个"神秘崩溃"变成了**有名字的检查器 + 一份可判定的清单**（9 类 insanity），
  以后任何写 `.vi` 的路径都能先过这份清单，而不是靠"打开试试"。
- 结论也修正了 wave-70 的说法：不是"文件级造前面板这条路不通"，而是
  **"这条路缺一道 LabVIEW 同款自检"**——自检补上，路就通了。
- 许可证边界不变（D-033）：本节只记录机制，不复制任何 NI 二进制内容进仓库。
