# fp_construct：把拼好的 XML 写回真 .vi（wave-48 结果）

> 结论先行：**离线侧能自证到"pylabview 原样写回、原样读回"为止**；能不能被 LabVIEW 加载
> 只能在真机验（D-001）。本工具不、也无法声称"生成成功"。

## 1. 为什么要这一步

D-036 把"自动造前面板控件"拆成 4 段：

| 段 | 工具 | 状态 |
|---|---|---|
| ① 计划（uid/重编号/缺什么） | `tools/fp_clone_probe.py` | ✅ |
| ② 类型导入（编号映射） | `tools/vi_type_import.py` | ✅ |
| ③ 组装（fPDCO + fPTerm + TypeID） | `tools/fp_assemble.py` | ✅（产物是 XML） |
| ④ **写回 .vi** | `tools/fp_construct.py` | ✅（本文件） |

前三段都只产出 XML 片段，"生成的控件到底能不能进 VI"一直悬空。这一步把它落地。

## 2. 流程（四步，全部离线）

```
目标 VI ──extract──► 提取目录 ──覆盖──► t_FPHb.xml / t_BDHb.xml（来自 fp_assemble）
                                        │
                                        ├─ readRSRC -c ──► built.vi
                                        │
                                        └─ readRSRC -x ──► 再提取 ──► 归一化结构比对
```

## 3. 验收口径（这条是整个工具的价值所在）

| 判据 | 为什么这样定 |
|---|---|
| **归一化结构比较**，不比字节 | 实测 readRSRC 写回后会重排缩进，608 行 diff 全是空白差异。用字节比较会把**正确**产物判红——假红比漏红更伤，它让人开始不信门禁。 |
| 计数不变量 | `zPlaneList`/`ddoList`/`termList` 的 `elements` 必须等于实际子元素数（多一个少一个都会让 LabVIEW 崩或丢块）。 |
| uid 不重复（跨 FPHb·BDHb） | 两条信号共用端子或复用 uid → LabVIEW **直接崩溃**（不是报错）。 |
| 控件不丢 | patched 里每个新 uid 都必须能在回读里找到。 |

## 4. 实测（真模板）

`skeleton_io.vi` × `sub_add_template.vi`，pick `输入A` / `输入B`：

| 项 | 值 |
|---|---|
| 面板 uid | 217 / 233 |
| 端子 uid | 205–208 / 209–212 |
| TypeID（TopLevel Index） | 3（按 signature 复用，`appended=0`） |
| FPHb 往返 | 结构一致（字节不同） |
| BDHb 往返 | 结构一致（字节不同） |
| 结论 | **`FP_CONSTRUCT=OK`** |

## 5. 三条边界（写在代码 docstring 里，也写在这里）

1. `OK` ≠ LabVIEW 能加载。真机 `save_vi` 回读仍是唯一终裁。
2. `toplevel_appended` 非空 → `BLOCKED`：要往 VCTP/TopLevel/DTHP 追加条目，属主 XML 改写，
   而槽位语义（D-037）尚未定论。
3. 不写连线；控件 `bounds` 抄 donor，可能与目标既有控件重叠（观感问题）。

## 6. 顺带发现（值得记住）

重建会动两处元数据：主 XML 的 `Version Build` 从 `276` → `316`（pylabview 写入的默认版本戳），
以及各 Section 的 `File=` 前缀按新文件名改写。**块内容不受影响**，但做全文件 diff 时必须
先把这两类差异排除，否则会误判。

## 7. 下一步

- 真机：`built.vi` 打开 → 前面板应多两个控件 → `Ctrl+S` → 回读比对（这才是"能加载"的证据）。
- 若要脱离 `BLOCKED`：先按 D-037 用真机定"两条引用哪个是端子类型"，再实现主 XML 的类型表追加。
