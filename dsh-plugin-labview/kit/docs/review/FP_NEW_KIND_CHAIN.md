# 造"全新类型控件"的链路走到哪了（wave-56 实测）

> 结论一句话：**链路能跑通到"产出 .vi 且能重建"，但新控件的类型在回读里解析不出来——机制还差一环，不能算成功。**

## 这一轮想做的事

M4-a 造组件 VI 的最后一个离线缺口：组件需要 `Boolean/String/Path/NumInt32/NumUInt32` 等骨架里没有的控件类型。
前面几步已各自打通（D-036 克隆计划器 / D-043 类型追加计划 / D-044 类型追加试写 / D-038 写回闭环），
本轮试着把四者串成一条流水线：

```
副本 VI → 追加 Boolean 类型（VCTP + TopLevel + DTHP）→ 克隆 donor 的 Boolean 控件（fPDCO + fPTerm）
        → readRSRC -c 重建 .vi → vi_ir --types/controls 读回
```

## 实测结果

| 步 | 结果 |
|---|---|
| 追加 Boolean 类型到副本 | ✅ 类型条目 6→7、`toplevel_table` 8→10、`Boolean` 在表内（D-044 已验） |
| `fp_assemble` 克隆 donor 的 `等待直到结束？(T)` | ✅ `ASSEMBLED`，产出 patched FPHb/BDHb + `types.xml` + `toplevel.xml` |
| `fp_construct` 写回（`allow_append=True`） | ✅ 重建出 `final.vi`（4563 B），两段块回读**结构一致**，无 roundtrip diff |
| 读回控件表 | ❌ 只有 `输入A/输入B/结果`，**新 Boolean 控件没进 `controls`** |
| 降级项 | ❌ `fp_object_type_unresolved：fPDCO uid=202 的类型无法解析` |

也就是说：控件块**写进去了**（uid 202 就在 FPHb 里），但它引用的类型在回读时对不上。

## 已定位的原因（两个，都在"编号账本"上）

1. **`assembly.json` 的 `toplevel_appended` 只有 1 条（Boolean），而 `types.xml` 里的条目是别的东西**
   （实测那份是 `NumUInt32 / 预期输出大小(4096)`）。`fp_construct` 按"第 i 条 appended ↔ 第 i 条 types.xml"
   取正文，于是给 Boolean 控件贴了一条 `NumUInt32` 的类型条目。
2. 于是 `TypeID`（TopLevel Index 11）→ `FlatTypeID` 指向的条目类型不对，
   `vi_ir` 解析 fPDCO 的 `TypeID(k)` 时拿不到可用类型 → `fp_object_type_unresolved`。

**根因是"计划里的类型"和"渲染出的 XML"没有共享同一份索引账本**——两边各算一次，就会错位。
这和本项目此前踩过的 `pattern/conId`（D-014）、`TypeID` 换算（D-037）是同一类错。

## 本轮留下的东西（都是默认不改变行为）

- `tools/type_append_apply.py` 新增 `--label`：追加类型时给新条目写名字（FP 控件名要落在类型条目的 `Label` 上）。
- `tools/fp_construct.py` 新增 `construct(..., allow_append=False)` 与 CLI `--append-types`：
  **默认仍判 `BLOCKED / NEEDS_MAIN_XML_PATCH`**，只有显式 `--append-types` 才真去补主 XML；
  自检 8/8 覆盖两条路径（默认 BLOCKED、`allow_append` 且缺 `types.xml` → `MAIN_XML_PATCH_FAILED`）。
- 现有测试全绿：`test_fp_construct / test_fp_assemble / test_type_append_apply` 共 32 passed。

## 下一步（有明确验收判据）

1. **让 `fp_assemble` 直接输出"追加类型清单 + 每条正文"**（而不是让 `fp_construct` 从 `types.xml` 猜序），
   两者共享同一份 `{index, flat_type_id, type, label, vctp_text}` 账本；
2. 用 `--append-types` 重跑本链路，验收判据：`vi_ir.controls` 里出现新控件、且 `degradations` 里**没有** `fp_object_type_unresolved`；
3. 过了第 2 条，再谈真机加载（`docs/review/TYPE_APPEND_EXPERIMENT.md` 的实验仍要做）。


## 补记（wave-57）：账本统一了，"最后一寸"落在 heap 编号上

把 `fp_assemble` 改成**先算清克隆块引用了 donor 的哪些 FlatTypeID，再一次性交给 `plan_import`**，
并让 `types.xml` 严格按 `toplevel_appended` 的顺序渲染（同一本账）后，前两个症状消失：

| 现象 | 修正前 | 修正后 |
|---|---|---|
| 类型表 | 追加条目贴成 `NumUInt32/预期输出大小(4096)`（别人的类型） | `Boolean/run minimized? (F)`，且 `types_append` 里带 `vctp_text` 原文 |
| `TopLevel` 行 | `Index=11 FlatTypeID=15`（15 这个号压根不存在） | `Index=11 FlatTypeID=7` |
| 读回 `toplevel_table["11"]` | `0x0F` | `0x07` → 类型表第 7 条确实是 Boolean |

**还剩一小步**：`vi_ir` 判 fPDCO 类型用的是 `heap_type_id`（`<typeDesc>TypeID(k)</typeDesc>` 按 **heap（Consolidated）** 解，
再经 `<TypeDescSlice IndexShift Count>` 换到 FlatTypeID），而组装器写进去的是 **TopLevel Index**。
以骨架自身为锚：`输入A` 的 `TypeID(6)` → FlatTypeID 5、`输入B` 的 ft 4、`结果` 的 ft 3，
说明这段区间里 **heap = ft + 1**（对应 `TypeDescSlice IndexShift="3" Count="6"`）。
所以下一步不是"再猜一个数"，而是：从主 XML 的 slice 反解 `ft → heap` 映射，写块时用 heap 号，
并加一条回读断言（`vi_ir.controls` 里必须出现新控件、且无 `fp_object_type_unresolved`）。

修完这两处，`--append-types` 才值得拿去真机试；在此之前它仍是**默认关闭**的实验开关。

## 不要误解成"能造控件了"

- `comp_fab.matrix` 的 `fp_construct` 能力位**没有**因为本轮变成 true（D-018 不放宽）；
- GUI 采样/组件 VI 制作仍然要做；本轮只是把"差哪一环"从模糊变成了具体的一条。
