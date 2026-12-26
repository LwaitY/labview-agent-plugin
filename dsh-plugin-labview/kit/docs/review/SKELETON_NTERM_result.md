# 骨架法 N 端子可调用 VI 可行性 spike（task-36 / M3-a 前置）

> 结论先行：**离线现在能造的端子数集合 = {2, 3, 4}**；5 端子及以上造不出来（缺采样 + 缺可用骨架）。
> 造法不是"给空骨架移植连接器"，而是**借一个已有连接器的 VI 当骨架、把 BD 重写成零连线**——3 个真实骨架实测连接器 100% 保持。
> 凡是需要"新端子形状"的，都必须先有对应手工采样（D-014 红线）。

## 0 结论摘要

| 问题 | 结论 | 证据 |
|---|---|---|
| 离线能造哪几种端子数 | **{2, 3, 4}** | 3/3 骨架零连线重建后 `terminal_count/pattern/conId/方向/类型` 全保持（§3） |
| 5 端子 | **不能**（无采样、无已分配 5 端子 VI） | 库存 117 条里 ≥5 端子且连接器非空 = 0 条（§2）；采样工单 #5/#6 未做（§5） |
| 空骨架能否移植 4/5 端子连接器 | **不可行**（conNum 全 0 + VCTP 类型改不动） | `port_connector` 失败于 `conNum=1 在骨架里没有对应 fPDCO`；pattern 仍 0x78（§4） |
| 生成物能否当子 VI | **不能**（29/31 空连接器） | `gen/out` 31 个 VI 仅 2 个有端子（§2） |
| 主要工程坑 | 2 个：`-m` 前缀、`signalList` 必须单行自闭合 | §3.2 |

## 1 交付物与验收

| 文件 | 行数 | 说明 |
|---|---|---|
| `tools/skeleton_inventory.py` | 226 | 扫 `.vi` + 提取目录，输出端子数/pattern/conId/签名；`--json/--out/--min-terms/--no-extract` |
| `tools/skeleton_build_spike.py` | 331 | `copy_skeleton`（可用路径）与 `port_connector`（诊断）两策略；`--apply` 才落 `gen/tmp/spike/` |
| `tests/L0/test_skeleton_inventory.py` | 19 例 | 签名/行映射/主 XML 选取/真实骨架/过滤/渲染/CLI 落盘 |
| `tests/L0/test_skeleton_build_spike.py` | 19 例 | BDHb 归零/自闭合约束/连接器比对/端到端 sub_add 骨架 |
| 本报告 | 160 行 | Q1–Q5 + `prim_gen` 缩进坑建议 |

## 2 Q1 库存：仓库里"有连接器"的 VI 全清单

`SKELETON_INVENTORY rows=8`（`--min-terms 2`；全量 117 条含空连接器/坏文件）。`.vi` 与提取目录各一行：

| 端子数 | Pattern | conId | 位置 | 端子（slot: 方向/类型/名） |
|---|---|---|---|---|
| 4 | `0x28` | 4805 | `gen/out/Point to Distance on Board.vi` | 0:out NumInt16 结束像素 · 1:out NumInt16 开始像素 · 2:in NumInt16 方块大小 · 3:in NumInt16 缩放后的值 |
| 3 | `0x10` | 4802 | `gen/templates/sub_add_template.vi`（及 extract/…） | 0:out 结果 · 1:in 输入B · 2:in 输入A（全 NumFloat64） |
| 3 | `0x10` | 4802 | `gen/out/batch_subvi_call3_callee.vi`（及 extract/…） | 同 sub_add_template（模板拷贝） |
| 2 | `0x78` | 4815 | `gen/templates/Test-SubVI-Add.vi` / `Test-SubVI-Multiply.vi` | 2:out NumFloat64 数值 · 10:in Array 数组 |

- `gen/out` 31 个 VI 中 **29 个 `terminal_count=0`**（conPane 12 槽 0 个 ConnectionDCO → `conpane_no_assignments`）。
- `gen/templates` 15 个 VI 中 3 个有连接器（上表），其余 0 端子；`components/vi` 仅 `.gitkeep`。

## 3 Q2 零连线重建 PASS/FAIL（3 个真实骨架）

| 结果 | 骨架 | 端子数 base→got | Pattern | 零连线改写 |
|---|---|---|---|---|
| **PASS** | `gen/templates/sub_add_template.vi` | 3→3 | `0x10`→`0x10` | fPTerm=`[74,126,166]`，原 signals=3 |
| **PASS** | `gen/out/Point to Distance on Board.vi`（LV 23 保存） | 4→4 | `0x28`→`0x28` | fPTerm=`[121,137,165,187]`，原 signals=6 |
| **PASS** | `gen/templates/Test-SubVI-Add.vi` | 2→2 | `0x78`→`0x78` | fPTerm=`[115,309]`，原 signals=3 |

读回项逐条比对（`terminal_count/pattern/conId/每槽方向/每槽类型`）**零差异**；产物在 `gen/tmp/spike/<name>_copy_skeleton/out/out/<name>.vi`。

失败面（同一套代码，证明边界）：vi.lib `Simple Error Handler.vi`（9 端子 `0xA1`）→ `prim_gen.build` 报 `找不到 TypeDescSlice`（该 VI 无 `<TypeDescSlice>` 槽表）；
vi.lib `Read Delimited Spreadsheet.vi` → `vi_ir` 读 0 端子（多态 VI 占位）；`gen/extract/skeleton` 当 donor → 连接器为空直接拒。

### 3.1 可用 recipe（`copy_skeleton`）

1. `readRSRC.py -x -i <donor>.vi -m <work>/skl/skl.xml` —— **主 XML 必须直接命名为 `skl.xml`**；
2. ET 改 `skl_BDHb.xml`：`nodeList` 只留根 `sRN`（`elements=1`）、`zPlaneList` 只留该 `sRN.termList` 的 `fPTerm` uid、`signalList` 清空；
3. `prim_gen.build(name, {"prims": [], "wires": []}, skeleton=<work>/skl, out_root=<work>/out)`；
4. 用 `vi_ir.analyze` 读回连接器比对（本 spike 的 PASS 判据）。

### 3.2 两个坑（都会让"看起来能跑"变成假 PASS）

- **坑 A：`-m` 前缀写死**。`readRSRC -x` 的兄弟文件按 `-m` 的 basename 命名且 XML 内部引用该前缀；先 `-m main.xml` 再改名 `skl_*`，重建报 `No such file or directory: .../main_LVSR_Field90.bin`。→ 必须一开始就用 `-m <dir>/skl.xml`。
- **坑 B：`signalList` 必须单行自闭合**。`prim_gen.build` 用行级手术替换 `<signalList ...>` 一行并追加 `      </signalList>`；若 ET 写成开/闭两行，会多一个闭合标签 → `BDHb XML 解析错误: mismatched tag`（实测行 84/206/138）。修法：清空子节点后置 `element.text = None`。

## 4 Q3 空骨架移植连接器：不可行（附诊断）

目标：把 3/4 端子连接器搬到 `gen/extract/skeleton`（3 个 F64 控件、连接器空）/`skeleton4`（5 个 F64 控件、连接器空）。
`port_connector` 诊断（复制 donor `conPane`、`ConnectionDCO` 按 `conNum` 映射到骨架 fPDCO）实测：

```text
FAIL port_connector base=3 got=None  sub_add_template
     ! donor 端子 uid=124 的 conNum=1 在骨架里没有对应 fPDCO
FAIL port_connector base=4 got=None  Point to Distance on Board
     ! donor 端子 uid=135 的 conNum=1 在骨架里没有对应 fPDCO
```

根因（`vi_ir.FpHbXml` 实测）：

| 对象 | sub_add_template（已分配） | skeleton / skeleton4（空连接器） |
|---|---|---|
| fPDCO `conNum` | 164→0、124→1、72→2 | **全部为 0**（`conPane.cons` 无 item） |
| `conPane` | uid=296、`cons_total=3`、`conId=4802`、items 有 index | uid=21、`cons_total=12`、`conId=4815`、items=[] |
| VCTP 连接器 Function | `Pattern=0x10`（3 槽） | `Pattern=0x78`（另一形状） |

要移植成功至少三件事：① 给骨架 fPDCO 补 `conNum`；② 重写 `conPane` 的 `conId` 与 `cons[index]`；③ 重写 VCTP Function 类型（pattern + 槽类型，`CONP TypeID` 指向类型槽，改一需同步类型表）。
三者都属 **D-014 明确禁止的"脚本造连接器"**，且能否保存只有 LabVIEW 能判。**因此不要移植**——直接拿同形状现成 VI 当骨架（`copy_skeleton`），本轮 3/3 已验证。

## 5 Q4 结论集合与缺口

**离线可造端子数 = {2, 3, 4}**（各自只有一个"类型签名"可用）：

| 端子数 | 现成骨架 | 可造签名 | 目标组件（`components/registry.json`） |
|---|---|---|---|
| 2 | `Test-SubVI-Add.vi` / `Test-SubVI-Multiply.vi`（0x78/4815） | `NumFloat64:out + Array:in` | 无 2 端子组件（仅作验证样本） |
| 3 | `sub_add_template.vi` / `batch_subvi_call3_callee.vi`（0x10/4802） | `3×NumFloat64`（out,in,in） | `util.wait_ms`（I32 + error 簇）**签名不同**，仍需采样 |
| 4 | `Point to Distance on Board.vi`（0x28/4805） | `4×NumInt16` | `file.write_text` / `file.read_text` / `util.elapsed_ms` **签名不同** |

**还需采样的端子数 = {5}**（以及上表三行的具体类型签名）。`docs/G2_SAMPLING_WORKSHEET_zh.md` 6 张工单：3 端子 1 张（util.wait_ms ★☆☆）、
4 端子 3 张（#2 file.write_text、#3 file.read_text、#4 util.elapsed_ms ★★☆）、**5 端子 2 张（#5 python.exec_capture、#6 python.exec_json ★★★，本仓零先例）**。
注意 D-014：`Pattern/conId` 不是端子数的函数 → "3 端子骨架有了"不等于"3 端子任意签名都能造"。`docs/GUI_COLLECTION_ORDER_zh.md` 本轮不存在。

## 6 Q5 下一轮分解（≤4 条，按依赖排序）

| # | 产出 | 判据 | 需要 LabVIEW/G2 吗 |
|---|---|---|---|
| 1 | `comp_fab` 接入 `copy_skeleton`：按 registry 组件签名在库存里挑 donor 并联通零连线骨架（先覆盖 3/4 端子可造签名） | 生成 1 个组件 VI 且 `vi_ir` 读回连接器 == donor | 否（离线可验） |
| 2 | 采样 #5/#6（5 端子）+ 3/4 端子目标签名（I32/String/Path/error 簇） | `components/samples.json` 新增 ≥2 条 `verified_at` 非空 | **是（用户 GUI 手工采样，D-014）** |
| 3 | 零连线骨架"可调用性"验证：`vi_ir` 只证结构，需 LabVIEW 打开→保存→无 broken arrow，再 `batch_run` 当子 VI 调用 | `save_vi.vbs` 返回 `SAVED` + 调用用例 PASS | **是（G2 六步 run）** |
| 4 | 悬空端子合法性归档：本轮零连线 BD 输出端子全悬空，需确认 LabVIEW 保存不报错 | G2 `save_vi` 的 `SAVED` 证据落 `gen/verify/` | **是** |

## 7 `prim_gen.py:489/495` 缩进定位坑的建议

现状：`main_text.index("      <TopLevel>")` / `("        </TopLevel>")` 用**精确缩进串**定位，任何 ET 往返/重缩进都会 `ValueError: substring not found`；
本轮零连线 spike 能跑通是因为全程没让 `skl.xml` 经过 ET。建议（按优先级，均不改 `gen/scripts/` 判定语义）：

1. **文本级 patch 保留 + 锚点预检**（最稳）：手术前用 `re.search(r"(?m)^[ \t]*<TopLevel>$")` 检查锚点；缺失时给可读错误（"骨架主 XML 不是本仓库生成器格式，请用 gen/extract 骨架"）而非 `ValueError`。
2. **骨架归一化**：进入 `prim_gen` 前统一重写成 canonical 格式（2 空格缩进、`<signalList elements="0" />` 单行、`<TopLevel>` 单独成行）——本轮 spike 就是这么做的。
3. **不建议**改结构级（ET）定位：ET 重排缩进/自闭合会与后续行级手术（signalList/nodeList/zPlane）冲突，本轮 `mismatched tag` 即证据；要结构级就整段重构成"ET 建模整棵树再写回"，不是 spike 该做的。

## 8 未验证项

- 零连线 VI 在 LabVIEW 里能否**打开且保存**（`vi_ir` 只证 XML 自洽；`SAVED` 需 G2 `save_vi.vbs`）。
- 悬空输出端子是否合法可保存（`SUBVI_GEN_NTERM_AUDIT` 说 GUI 真实 VI 有 116 个悬空输出，程序化生成物未验）。
- 5/8/10/12/16 端子骨架（`donor_index.json` 有形状但不是 `.vi`，无法直接当骨架）；非 F64/Int16 类型（String/Path/Cluster/error 簇）程序化连线。
- LV 2023 保存的 `Point to Distance on Board.vi` 读回 PASS，但在 LV 2025 重新保存后是否仍保持连接器（需 G2）。

## 9 复现命令与文件清单

```text
python -X utf8 tools\skeleton_inventory.py --min-terms 2      # SKELETON_INVENTORY rows=8
python -X utf8 tools\skeleton_inventory.py --json --out gen\tmp\spike\inventory.json   # rows=117
python -X utf8 tools\skeleton_build_spike.py                  # SKELETON_SPIKE=3/3
python -X utf8 tools\skeleton_build_spike.py --apply          # 产物落 gen\tmp\spike\<name>_copy_skeleton\
python -X utf8 -m pytest tests\L0\test_skeleton_inventory.py tests\L0\test_skeleton_build_spike.py -q   # 38 passed
```

`--apply` 产物：`gen/tmp/spike/{sub_add_template,Point_to_Distance_on_Board,Test-SubVI-Add}_copy_skeleton/`（各含 `skl/` 提取与 `out/out/*.vi`）+ `inventory.json`；
`gen/tmp/spike/probe_*.py` 仅用于定位坑，不是交付物。全仓验证：我 4 个文件 `ruff check` → All checks passed；全仓 `ruff check .` 收尾时出现 2 条
（UP031/UP032，均在**他人并行文件** `tests\L0\test_components.py:335/375`，非本任务文件）；`pytest -q` → 27 failed/719 passed/6 skipped，失败全在他人并行文件
（`test_workorder` 9 / `test_comp_fab` 6 / `test_comp_bd_gap` 4 / `test_plan_validate` 3 / `test_components` 3 / `test_samples` 1 / `test_sampling_worksheet` 1），**无一条属于 skeleton_\***。

## 10 与任务描述的偏差

- 任务说 "`gen\templates\skeleton`（5 FP 控件、连接器空）"：实测 `gen/extract/skeleton` 是 **3 个 FP 控件**，`gen/extract/skeleton4` 才是 5 个（全 NumFloat64）；二者都没有连接器。
- `docs/GUI_COLLECTION_ORDER_zh.md` 不存在，缺口引用 `docs/G2_SAMPLING_WORKSHEET_zh.md`；`prim_gen.py:489/495` 建议结论为**文本级 + 锚点预检 + 骨架归一化**（§7）。
