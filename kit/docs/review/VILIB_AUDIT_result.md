# VILIB_AUDIT_result：vi.lib VI「能否文件级调用」审计（task-20）

> 作者：history-analyst｜2026-10-22｜零 COM / 零 VBS / 只读 vi.lib
> 工具：`tools\vilib_audit.py`｜自检：`tools\vilib_audit_selftest.py`（86 断言）｜测试：`tests\L0\test_vilib_audit.py`（14 例）

## 0. 一句话结论

**vi.lib 里绝大多数带连接器的 VI 在"文件级"是可见、可判定的**（端子名/方向/类型/依赖/类型闭包都能从 .vi 静态读出），
所以"能不能调"不再是猜的：13 个真实样本里 **9 个 `CALLABLE_FILE_LEVEL`**、**1 个 `BLOCKED_CONNECTOR`**、**1 个 `BLOCKED_CONNECTOR_UNRESOLVED`**、**1 个 `UNSUPPORTED`**（`.llb` 目录）。
但"可调用"≠"现在就能生成"：**13 个里 0 个能被现有 `call_gen` 直接参数化**（它只支持 3 端子全数值 2 入 1 出，`gen\scripts\call_gen.py:142-144`），
所以真正卡住产能的不是连接器缺失，而是 **`subvi_gen`/`call_gen` 的端子规格太窄**（模板法只覆盖 3 端子）。

## 1. 工具契约

```
python -X utf8 tools\vilib_audit.py <vi|dir> [--json] [-o FILE] [--scan DIR] [--limit N]
                                    [--depth 0..3] [--no-types] [--labview-dir DIR] [--keep]
```

| 退出码 | 含义 |
|---|---|
| 0 | 无 BLOCKED（`CALLABLE_FILE_LEVEL` / `NEEDS_HEURISTIC`） |
| 1 | 内部异常 |
| 2 | 用法/路径错误 |
| 3 | UNSUPPORTED（`.llb` 目录等不可静态解析输入；沿用 `tools\vi_ir.py:822-834` 的 `Unsupported`） |
| 4 | 存在 `BLOCKED_*` |

裁决优先级（`decide()`，从高到低）：
`BLOCKED_BITNESS`（宿主 64 位或 PE 判不出）→ `BLOCKED_CONNECTOR_UNRESOLVED`（`connector_unresolved`/`complex_conp_no_conpane` 且端子 0）
→ `BLOCKED_CONNECTOR`（端子 0）→ `BLOCKED_MISSING_DEP` → `BLOCKED_UNRESOLVED_TYPE`
→ `NEEDS_HEURISTIC`（`dco_missing`/`direction_disagree`/`label_decode_failed`/`slot_realigned`…）→ `CALLABLE_FILE_LEVEL`。

路线映射：CALLABLE→`file_level`（`subvi_gen` 模板法/`call_gen`）；NEEDS_HEURISTIC→`subvi_gen_template`；
BLOCKED_CONNECTOR(_UNRESOLVED)、BLOCKED_MISSING_DEP→`manual_component`（手工组件库 + registry）；
BLOCKED_UNRESOLVED_TYPE、BLOCKED_BITNESS、UNSUPPORTED→`abandon`。每条 verdict 附 3–4 条可复制命令。

## 2. 13 个真实 vi.lib VI 审计结果（`--depth 1`）

根：`C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib`

| # | VI | verdict | 端子/槽 | pattern | conId | 依赖 直/解/缺 | types | route |
|---|---|---|---|---|---|---|---|---|
| 1 | `Instr\_visa.llb`（目录） | UNSUPPORTED | — | — | — | — | — | abandon |
| 2 | `Instr\mergeVISAPropNode.vi` | BLOCKED_CONNECTOR | 0/1 | 0x0 | 4800 | 0/0/0 | OK(12) | manual_component |
| 3 | `Python\Open Anaconda Python Session.vi` | CALLABLE_FILE_LEVEL | 6/12 | 0x78 | 4815 | 1/1/0 | OK(42) | file_level |
| 4 | `Python\Open Venv Python Session.vi` | CALLABLE_FILE_LEVEL | 5/12 | 0x78 | 4815 | 1/1/0 | OK(40) | file_level |
| 5 | `Python\Open Virtual Environment Session.vi` | **BLOCKED_CONNECTOR_UNRESOLVED** | 0/0 | None | 4815 | 2/2/0 | **UNRESOLVED_TYPE(19)** | manual_component |
| 6 | `String\Create NI GUID.vi` | CALLABLE_FILE_LEVEL | 1/1 | 0x0 | 4800 | 0/0/0 | OK(18) | file_level |
| 7 | `String\String_ShowScrollBar.vi` | CALLABLE_FILE_LEVEL | 5/12 | 0x78 | 4815 | 0/0/0 | OK(34) | file_level |
| 8 | `Array\Sort 2D Array - Pop Stack.vi` | CALLABLE_FILE_LEVEL | 5/12 | 0x78 | 4815 | 0/0/0 | OK(10) | file_level |
| 9 | `Array\Sort 2D Array - Push Stack.vi` | CALLABLE_FILE_LEVEL | 5/12 | 0x78 | 4815 | 0/0/0 | OK(10) | file_level |
| 10 | `Utility\Add or Remove File Extension.vi` | CALLABLE_FILE_LEVEL | 4/12 | 0x78 | 4815 | 0/0/0 | OK(16) | file_level |
| 11 | `Utility\Get Command Line Arguments.vi` | CALLABLE_FILE_LEVEL | 4/12 | 0x78 | 4815 | 0/0/0 | OK(25) | file_level |
| 12 | `Utility\Enable or Gray Control Refnum.vi` | CALLABLE_FILE_LEVEL | 5/12 | 0x78 | 4815 | 0/0/0 | OK(23) | file_level |
| 13 | `Utility\Format Complex Double Numeric Into String.vi` | CALLABLE_FILE_LEVEL | 3/3 | **0x19** | **4803** | 0/0/0 | OK(19) | file_level |

`generator_fit.call_gen_direct`：13 例全部 `False`（第 13 例虽是 3 端子，但 idx0=NumComplex128、idx1=NumUInt8 入、idx2=String 出，不是 `--a/--b/--expect` 的 float 语义）。
对照组：仓库内 `gen\templates\sub_add_template.vi` = 3/3 `0x10/4802`，`call_gen_direct=True`，是唯一"现成可参数化"的形态。

### 2.1 分组结论

- **有连接器 + 端子全是"简单类型"（String/Path/数字/error cluster）→ 可文件级调用**（#3,#4,#6–#13）。这类是 `subvi_gen`/`call_gen` 的目标客户。
- 空连接器 = 作者本意不想被调用（#2 `mergeVISAPropNode` 是内部辅助 VI）；生成器生成的 VI（`gen\out\*`）也落在这一桶，属**自身缺陷**而非 vi.lib 属性。
- 复杂 CONP（#5）= `.llb` 级多态/复杂连接器在 pylabview 侧未解析 → 端子与类型都读不出，**必须手工组件库**。
- `.llb` 是**目录**（本机 LV2025），传目录必 `UNSUPPORTED`，必须点名目录里的单个 `.vi`。

## 3. 机制逐条对应（每条给证据位置）

| # | 机制 | 证据 |
|---|---|---|
| M1 | 连接器端子 = `FPHb.conPane.cons → ConnectionDCO(uid) → fPDCO.conNum`，只有"拖上连接器"的控件才有端子 | `docs\skills\labview-vi-heap\references\connector-conpane.md:14`（§2 三层对象模型）、`:33`（§3 关键事实） |
| M2 | `cons elements="N"` 是**槽位数**不是数组长度，必须按 `index`（缺失按 `conNum`）读 | 同上 `:33`；实测：12 槽只序列化 5/6/4 项（#3/#4/#10） |
| M3 | `pattern`+`conId` 成对出现且**不是端子数的函数**：3 端子有 `0x10/4802`(全数值) 与 `0x19/4803`(Complex+UInt8→String)；1 槽 `0x0/4800`；12 槽 `0x78/4815` | 本报告 §2 表；`docs\review\R12_CONNECTOR.md:31`（§1 三件套对比）；`docs\skills\labview-vi-heap\references\connector-conpane.md:123`（§7 R12 定案） |
| M4 | 按端子数查 pattern 表会写错 → `tools\probe_conp_write.py:26` 的 `PATTERN_TABLE={3:("0x10",4802),4:("0x28",4805)}` 只对"同类型组合"成立，`:148` 只做 `n not in PATTERN_TABLE` 兜底 | 本报告 §2 第 13 行反例 |
| M5 | 端子 `flags` 编码方向+类型类别：输出 `0x0900`（数字/String）、输入 `0x0A00`/`0x1000`/`0x0D0B`/`0x21000`/`0x11200`；`0x0D03`/`0x1200` 是类型类别位 | `connector-conpane.md:33`；R12 `:31`（已缺 5/6 端子采样，本报告补上） |
| M6 | 复杂 CONP（CPC2/CPD2 变体）pylabview **未解析** → `connector_unresolved` | `lib\pylabview\pylabview\LVblock.py:1429`（`class CONP`）、`:1454`（`# TODO … complex form of CONP`）、`:1516`（`class CPC2(CONP)`）、`:1539`（`class CPD2(CONP)`） |
| M7 | 子 VI 引用 = `LIvi/VIVI/IUVI`，`path_kind` 由 `path[0]=="<vilib>"` / `TpVal=="1"` / 绝对路径判定 | `tools\vi_ir.py:746-804`（`_subvi_refs`），判定规则 `:767-772` |
| M8 | vi.lib 依赖解析 = `%LV_ROOT%\vi.lib\<path[1:]>`，且 `.llb` 是目录要再 join 末段 | 实测 #4：`<vilib>/Utility/error.llb/Error Cluster From Error Code.vi` → 解析成功（`depends_on.resolved_count=1`） |
| M9 | 类型闭包 = VCTP TopLevel 递归；`count` 是 FlatTypeID 定义数 | `tools\vi_ir.py:221`（`build_types`）；`docs\review\IR_TYPES_result.md`（`--types` 契约） |
| M10 | VI 文件本身**无位宽字段** → 位宽只能取宿主 PE | `lib\pylabview` 全库 "bitness/64 bit" 零命中；`LabVIEW.exe` PE machine=`0x014C`（i386） |
| M11 | `analyze()` 是唯一入口，返回 IR dict；`.llb` 目录抛 `Unsupported` | `tools\vi_ir.py:813`（`analyze`）、`:822-834` |
| M12 | 连接器走"骨架模板库"而非文件级补丁（R12 结论），本审计的 `BLOCKED_CONNECTOR` 桶与该结论一致 | `docs\review\R12_CONNECTOR.md:51`（§2）、`:62`（§3）、`:95`（§5）；`docs\DECISIONS.md:41`（D-006） |
| M13 | B 轴（调用其他语言）首选 System Exec + Python，不经子 VI 连接器 | `docs\DECISIONS.md:20`（D-003） |
| M14 | 生成器可直接参数化的形态极窄：3 端子全数值 2 入 1 出 | `gen\scripts\call_gen.py:142-144`（`--a/--b/--expect` 均 `type=float`） |

## 4. 回答"哪些能文件级生成 / 哪些必须手工组件库"

**能文件级生成调用点（`file_level`）**：连接器非空、端子全为 1D/标量/String/Path/数字/error cluster、无复杂 CONP、依赖闭包可解析。
典型：`Python\Open *Python Session.vi`（open 会话）、`Utility\Add or Remove File Extension.vi`、`Utility\Get Command Line Arguments.vi`、`String\*`、`Array\Sort 2D Array - *Stack.vi`。
落地方式：`subvi_gen.py --vilib` 生成调用点 + `type_import` 类型导入（`docs\skills\labview-vi-heap\SKILL.md` M10）。

**必须手工组件库（`manual_component`）**：空连接器（含所有 `gen\out\*` 生成物）、复杂 CONP、依赖缺失。
落地方式：GUI 搭一次 → `components\registry.json` 登记 → `tools\vi_ir.py` 回读接口 → golden/L1–L3 门禁（见 `docs\COMPONENT_AUTHORING_SOP.md`）。

**放弃（`abandon`）**：`.llb` 目录级调用（必须先定位内部 `.vi`）、类型闭包不可解析、宿主位宽不匹配。

## 5. 验收输出（原样）

```
$ gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vilib_audit_selftest.py
VILIB_AUDIT_SELFTEST=PASS 86/86 (skipped 0, failed 0)

$ gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_vilib_audit.py -q
14 passed in 8.65s

$ gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0 -q
234 passed in 14.53s

$ gen\tmp\.venv\Scripts\python.exe -m ruff check tools\vilib_audit.py tools\vilib_audit_selftest.py tests\L0\test_vilib_audit.py
All checks passed!

$ gen\tmp\.venv\Scripts\python.exe -X utf8 tools\compileall_check.py
COMPILE_CHECK=PASS files=121 fails=0 broken=6 (0.5s)   # broken=6 为基线既有损坏 .vbs，无新增
```

## 6. 限制、假设与 `[待验证]`

1. `[实测]` 本机 vi.lib 只有 3 个 `Python\*.vi`、2 个 `String\*`、2 个 `Array\Sort*`，**样本偏少且偏"工具型 VI"**；13 例不足以代表 `Analysis\`/`ActorFramework\` 等大目录。
2. `[假设]` `BLOCKED_MISSING_DEP`、`NEEDS_HEURISTIC`、`BLOCKED_BITNESS` 三个裁决分支**在真实 vi.lib 样例中未触发**，只由 selftest 构造样例覆盖（#1–#5 无缺失依赖；宿主是 32 位）。
3. `[待验证]` `CALLABLE_FILE_LEVEL` 只证明"IR 层面端子齐备"，**未证明 `subvi_gen` 生成的调用点能加载运行**（需 LabVIEW 在场，本任务禁 COM）。
4. `[待验证]` 端子 `index` 是否等于运行期 `paramIdx`（IR_result §10 #1 的同一未决问题）。
5. `[假设]` `pattern` 位域语义未破译；本报告只记录 `(pattern,conId)` 与"端子类型组合"的相关性，不解释位含义。
6. `[实测]` `types.status=UNRESOLVED_TYPE` 与 `BLOCKED_CONNECTOR_UNRESOLVED` 在 #5 上同时出现，无法区分因果（缺连接器导致类型不可达，还是反之）。

## 7. 与现有资产的关系 / 下一步

- 复用：`tools\vi_ir.py`（不动，只 `import`）提供连接器/依赖/类型三块 IR。
- 与 R12 一致：连接器缺失的修复路线是"骨架模板库"，本工具把该结论从"生成物"扩展到"任意 vi.lib VI"。
- 建议下一步（交 Lead 决策，不在本任务范围）：
  1. `subvi_gen` 端子规格从"3 端子数值"扩到"按 IR 端子表动态生成"——这是 `file_level` 桶变现的唯一前提；
  2. 对 `manual_component` 桶，按 `COMPONENTS_SPEC.md` 的 14 个 P0/P1 组件逐个走 SOP；
  3. `--scan vi.lib` 全量跑一次（本机 vi.lib 数千 VI，估计 10–20 分钟），把 verdict 分布做成资产清单。
