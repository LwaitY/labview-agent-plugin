# 全新类型控件：离线链路已成（wave-58）

> 状态：**离线闭环成立，真机未验证**。
> 目标：让 `Boolean / String / Path / NumUInt32` 这类"骨架前面板里没有的类型"也能自动造出控件，
> 从而把 M4-a 的组件 VI 制作从 GUI 手画变成一条命令。

## 1. 一条命令现在能做什么

```powershell
python -X utf8 tools\fp_newkind_chain.py --kind Boolean --label nk_boolean
python -X utf8 tools\fp_newkind_chain.py --selftest      # 5/5
python -X utf8 tools\fp_newkind_chain.py --list-kinds    # ["Boolean","Cluster","NumUInt32","Path","String"]
```

链路：复制骨架 VI → `type_append_apply.apply_append()` 追加该类型（VCTP 条目 + TopLevel 索引 + `TypeDescSlice.Count`）
→ `fp_assemble.assemble()` 从 donor VI 克隆对应控件（`fPDCO` + `fPTerm` + 类型引用）
→ `fp_construct.construct(allow_append=True)` 写回 `.vi`
→ `vi_ir.analyze()` 读回。

判据（自检里的 4 条）：产物 `.vi` 存在、类型表里有该类型、读回出现新控件、**没有** `fp_object_type_unresolved`。

## 2. 两个决定性的机制（`path:line` 见 `tools/` 实现）

| 机制 | 内容 | 踩坑记录 |
|---|---|---|
| **控件名存在类型表里** | `vi_ir` 的 `controls[].name` 取自 `FlatTypeID.Label`（`tools/vi_ir.py:497` 的 `label(ft)`、`:775`），**不是**前面板块里的 `<text>` | 只改块文本，读回仍是 donor 名 `run minimized? (F)`（wave-58 实测）→ 必须先写类型条目的 `Label` |
| **`TypeID(k)` 是 consolidated 号** | FPHb 里 `TypeID(k)` 与 BD 的 heap 号同源：`heap_to_ft` = `k + IndexShift - 1`（`tools/vi_ir.py:508`） | 直接写 TopLevel Index 会落到不存在的条目 → `fp_object_type_unresolved` |
| **XML 里的字符串带双引号** | 标签形如 `<text>"¥∞∏Ò"</text>`，内容是 GBK 字节按 mac_roman 中转（`gen/scripts/fixtext.py:21-26`） | 写裸字符串会被 pylabview 判 `Tag 'OF__text' … bad String value` |

## 3. 覆盖情况（诚实版）

| kind | 端到端 | 说明 |
|---|---|---|
| `Boolean` | ✅ 离线跑通（自检 & 手跑都 OK） | donor：`System Exec.vi` 的 `run minimized? (F)` |
| `String` | ✅ 离线跑通（`System Exec.vi` 的 `standard input`） | 曾经的 FAIL 全是**相对路径**造成的假失败（`fp_construct` 内部子进程换 cwd），已改为绝对路径 |
| `Path` | ✅ 离线跑通（`working directory`，连带追加 `Boolean`/`NumInt32` 子类型） | 类型闭包自动带上 `error` 簇的三个子类型 |
| `NumUInt32` | ⚠️ 未跑通（诊断已有两段） | ① 用 `System Exec.vi`（donor 里唯一的"数值"是 I32）时：`stdNum` 带着 I32 的 `OF__StdNumMin/Max`，换 U32 后解析报 `could not parse TypeDesc type=33`；② 换成**真有 U32 控件**的 donor（`Easy VISA Read.vi` 的 `bytes to read (1024)`）后不再报解析错，但类型表里出现**两个** NumUInt32 条目（donor 的 `读取字节` 与 `return count`），标签覆盖落到了错的条目上 → 读回没有新控件名 |
| `NumInt32` | ❌ donor 缺样本 | `System Exec.vi` 没有 I32 控件 → `--list-kinds` 里明确不列出，不假装支持 |
| `Cluster` | 未测 | 需要先追加子类型（`need_heap` 4/4），风险最高 |

## 4. 边界

- 只证"生成 + 读回自洽"，**不证 LabVIEW 能加载**（那需要 G2 真机的 `save_vi` + 回读）。
- 不写 `components/registry.json`、不放宽 `build_gate()`（D-010/D-018 不变）。
- 产物一律落 `gen/tmp/`，不入库。

## 5. 下一步

1. `NumUInt32`：改为**按引用的 `type_refs[].donor_ft` 定位类型条目**（而不是按 kind 找"第一个 NumUInt32"）——同一 donor 里同 kind 的条目不止一个时，标签/类型映射必须跟着被克隆控件的那条引用走；数值类再补 `OF__StdNum*` 表示改写。
2. 真机日：任一新类型控件跑 `save_vi` + 重新提取，确认 LabVIEW 不报损坏。
3. 与 `fp_construct` 的 `build_gate()` 接线（现在仍是能力位）。

## 6. 找 donor 的经验（可复用）

- **别用"kind 相同"的 donor 冒充**：数值类控件必须来自**本身就是该数值类型**的控件。`vi.lib` 里 U32 控件不少（实测 `Easy VISA Read.vi` 的 `bytes to read (1024)`、`Easy VISA Register Read.vi` 的 `register offset (0x0)`、`_browser GetEnvironmentVariableA.vi` 的 `max Size (1024)`），但**同一个 VI 里往往有多个同 kind 控件**，克隆时必须跟着引用走。
- 扫 donor 的现成办法（零 COM，~0.2 s/VI）：`vi_ir.analyze()` 读 `controls[].type`，按 kind 过滤即可；本次扫 246 个 vi.lib VI 得到 27 个 U32/U16 控件候选。

## 7. NumUInt32 的第三段诊断（最后一寸已定位）

用 `Easy VISA Read.vi`（真有 U32 控件 `bytes to read (1024)`）跑链路，产物里类型表是：

```
6 NumUInt32 'nk_u32'     ← 追加步骤写进去的那条
7 Boolean   'status'     ← 被克隆控件的 **terminal 槽** 引用
8 NumUInt32 'nk_u32'     ← 克隆时从 data 槽导入的那条
```

但读回的控件名是 `status`，不是 `nk_u32`。原因：**一个数值控件在 FPHb 里带两个 TypeID 槽位**
（`type_refs` 实测 `[{slot:"terminal", donor_ft:0}, {slot:"data", donor_ft:4}]`），
`vi_ir` 判定控件类型/名字时走的是 **terminal 槽**，而克隆时我们只把 `data` 槽换成了新类型，
terminal 槽仍指向 donor 的 `Boolean 'status'`。

→ 结论（下一步的精确修法）：克隆数值/簇类控件时，**terminal 槽必须与 data 槽同步指向同一个新类型**
（或至少在 vi_ir 侧改判 data 槽为准），否则"类型对了、名字还是别人的"。
这条也解释了为什么 `Boolean/String/Path` 能过：它们的 terminal 槽与 data 槽本来就同型。

## 8. 本轮收口：四个 kind 全部端到端 OK

修法两处（都带回归理由）：

1. **数值类必须换 donor**：`System Exec.vi` 里的数值控件是 I32，冒充 U32 会在 `stdNum` 解析阶段炸
   （`OF__StdNumMin … TypeDesc type=33`）。现在 `fp_newkind_chain` 对 `Num*` 系列自动按 kind
   去候选表里找**本身就是该数值类型**的 donor（U32 → `Easy VISA Read.vi` 的 `bytes to read (1024)`）。
2. **terminal 槽只在必要时对齐**：`fp_assemble` 现在只在「terminal 槽指向 error 簇的 Boolean
   且 data 槽是数值」时把 terminal 槽改成 data 槽的类型；`String/Path` 两槽本来就各自有效，
   一并对齐反而会坏（实测回归过）。

实测：`Boolean` / `String` / `Path` / `NumUInt32` 全部 `FP_NEWKIND=OK`；
`fp_newkind` 自检 5/5；`test_fp_assemble` + `test_fp_newkind_chain` + `test_fp_construct` **29 passed**；ruff 干净。
