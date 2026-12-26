# 交接：LabVIEW 文件处理（数据记录 / 读取 / 重置）—— 现状与下一步

> 2026-10-18　通道 A（pylabview 文件级生成）。回归基线 **20/20**（`verify\batch_20261018_104830.json`）。

## 0. 一句话现状
**文件能力尚未落地**；但已（a）**逆向清参考 VI 的做法**，（b）**破解"新增控件命名"缺口**（T20），（c）备好模板规格与生成器脚手架。剩两条实现路线二选一。

## 1. 参考 VI 逆向结论（`找波长.vi`，只复制未改动）
- 文件处理通过 **`polyIUse`（多态子 VI 调用）** 调用 `vi.lib\Utility\file.llb`：
  - **`Write Delimited Spreadsheet (DBL).vi`**（写，3 处）
  - **`Read Delimited Spreadsheet (DBL).vi`**（读，3 处）
- 数据 = **TAB 分隔文本 + 2D 数组**（`.SSM` 样例一致）。
- "重置"≈ **append=F 覆盖写**。
- 官方 tab 示例走**底层原语**，不宜作模板。
- 副本提取：`gen\tmp\file_probe\zhaobochang_copy\`。

## 2. 关键突破 T20（已修复）
- **VI Server 名 = FlatTypeID 的 Label**（受控实验证实）。
- 新增控件必须 **fPDCO + ddo 各一个 heap，两者映射到同一新 FlatTypeID（Label=控件名）**；`skeleton_gen` 原先只加 1 个 heap → 命名失败。已修复并验证（温度/湿度/露点/输入C 全可命名）。
- 现可程序化新增**有名字的数值/布尔控件**。

## 3. 已备资产
| 资产 | 说明 |
|---|---|
| `gen\scripts\file_gen.py` | 模板法生成器（write/read，等模板） |
| `gen\templates\HOWTO_build_templates.md` §四 | 两个文件模板的精确规格 |
| `gen\templates\文件模板_简明搭建指南.md` | 照抄版说明 |
| `gen\tmp\file_probe\*` | 参考 VI 与官方示例的提取（证据） |
| `gen\scripts\skeleton_gen.py` | 已含 T20 修复（可加命名的数值控件） |

## 4. 路线（二选一）
### A. 参数化模板法（快）
- 用户建 `file_write_template.vi` / `file_read_template.vi`（规格见 HOWTO §四）；
- 走 `file_gen.py`，硬验证：写→读磁盘文件比对；读→预置文件→读回比对。
- 局限：逻辑被模板锁死；靠"参数控件（转置/追加）"缓解。

### B. Route B：子 VI 调用泛化（免模板、可拼装）
- 把 `subvi_gen` 泛化为"任意 `vi.lib` 子 VI / `polyIUse` 调用"：克隆参考里的 `polyIUse` 节点 + 递归导入其类型（2D 数组/Path/String/Bool/Error Cluster）+ `<vilib>` 链接。
- 优点：与参考一致、可按需拼装（开→写→关 / 读→算→写）。
- 成本：工作量大，多轮试错（COM 假死风险）。
- 前置：已具备通用 `type_import`（`subvi_gen.collect_import_order` 递归）+ T20 控件命名。

## 5. 建议下一步
1. 若求快：用户建 2 模板 → 我接 `file_gen` → 接入 `batch`(runner=file) / `vibe`（关键字 记录/写|读|引用/重置）。
2. 若求彻底：先做小实验——把参考里一个 `polyIUse`(Write) 节点 + 类型克隆进骨架，验证能加载/写文件；成功后扩成通用 `call_gen.py`。

## 6. 相关文档
`REPORT.md` T19（逆向）/ T20（命名突破）；`QUICKSTART_zh.md`；`HOWTO_build_templates.md` §四。
