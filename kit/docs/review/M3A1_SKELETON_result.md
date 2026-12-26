# M3-a1 实验报告：骨架模板库 → 带连接器的 VI

> 任务：task-14（M3-a1）。依据 R12 定案（`docs/DECISIONS.md` D-006：走骨架模板库，文件级 conPane 补丁降为 spike 备选）。
> 实验脚本：`tools/exp_skeleton_connector.py`（356 行，三段实验 E1/E2/E3）。
> 结论口径：**E1 纯离线已通过；E2/E3 代码就绪、未执行（需 LabVIEW，属 G2 门禁）。**

## 0. 结论摘要

1. **E1 通过（可复现）**：把 GUI 模板 `gen/extract/sub_add_template` 的 3 端子连接器（`conId=4802`、`pattern=0x10`、`cons=3`）移植到干净骨架 `gen/extract/skeleton`，再用 `prim_gen.build()` 组装加法器，产物 XML 的连接器**保持 3 端子、方向 `[output, input, input]`**，BD 节点/信号数为 `zPlaneList=4 / nodeList=2 / signalList=3`（骨架基线 3/1/0）。
2. **`prim_gen.build()` 基本够用**：它本来就支持 `skeleton=<提取目录>`；唯一缺的是"产物根目录"参数（实验会写 `gen/extract/` 污染回归产物）。已加 **1 个参数 `out_root`（6 行）**，默认行为不变，回归自测仍 8/8。
3. **待 G2 的一条命令**：`python -X utf8 tools\exp_skeleton_connector.py --with-lv`（先启动 LabVIEW 2025 32 位并加载 `lvibe` 依赖）；无 LV 时该脚本 rc=0 且 E2/E3 标记 `blocked:"no_labview"`，`--strict` 时 rc=78 —— 不假绿。

## 1. 背景与目标

R12 结论（`docs/review/R12_CONNECTOR.md`）：空连接器**源自骨架自身**（骨架主 XML 的 VCTP 里 CONP 指向的 Function TypeDesc 是 12×Void，`pattern=0x78`、`conPane.conId=4815`、`cons` 空），生成器从不写连接器（`gen/scripts/*.py` 中 `conNum|conPane|CONP|ConnectionDCO` 零命中）。因此路线是：**让带连接器的 VI 当骨架**，生成器只往 BD 里填东西。

本任务要证明这条路在代码层"一条命令能验证"，产出可交给 M3-a2（类型递归导入）与 M3-b（批量化）。

## 2. 关键判断 1：`prim_gen.build()` 的真实签名够不够

签名（`gen/scripts/prim_gen.py:294-296`）：

```python
def build(name, netlist, rebuild=True, normalize=False, manifest_path=None,
          skeleton=None, fp_terms=None, out_root=None):
```

- `skeleton=` 的真实语义是**提取目录**（`skl_dir = Path(skeleton) if skeleton else SKL_DIR`，且随即校验 `(skl_dir / "skl.xml").exists()`），**不能直接传 `.vi` 文件**。所以 `gen/templates/sub_add_template.vi` 不能原样传入，必须先提取成目录（这正是 `gen/extract/*` 的用途）。
- 组装逻辑完全复用：入参 netlist → 定位骨架 BDHb 的 `zPlaneList/nodeList/signalList` 手术 → 主 XML 的 `TypeDescSlice/TopLevel` 追加类型槽 → `pylabview -c` 重建（`prim_gen.py:505-506`）。
- **唯一缺口**是产物落点：原实现硬编码 `GEN_DIR/extract/<name>` 与 `GEN_DIR/out/<name>.vi`（`prim_gen.py:306-310`），实验会把临时产物混进 `gen/extract`，破坏 golden 快照与回归基线。

**最小补丁（已落盘，共 6 行；逐行理由）**：

| 行 | 改动 | 理由 |
|---|---|---|
| 295 | 签名末尾加 `out_root=None` | 调用方指定产物根，**默认 None 时行为与旧版完全一致** |
| 300 | docstring 增 1 行说明 | 保持接口自解释（`fp_terms` 已有同样注释风格） |
| 307 | `out_root = Path(out_root) if out_root else GEN_DIR` | 归一化；`None`→`GEN_DIR` 保证旧调用点零改动 |
| 308 | `out_dir = out_root / "extract" / name` | 由 GEN_DIR 派生改为 out_root 派生 |
| 309 | `out_vi = out_root / "out" / (name + ".vi")` | 同上；仍保留 `extract/`、`out/` 子结构以复用 `run_pylabview` 与 golden 的约定 |

未改任何组装/解析逻辑。回归证据：`python -X utf8 tools/regress_selftest.py` → `SELFTEST=8/8`（M1 的判据全部仍绿）。

## 3. 关键判断 2：哪个当骨架更合适

| 候选 | 内容 | 结论 |
|---|---|---|
| `gen/templates/sub_add_template.vi` | GUI 成品：3 端子 + 完整 BD（加法器+指示器） | ❌ 不能直接当 `skeleton=`（不是提取目录）；它的 BD 已被占用，`prim_gen` 会往已有节点/信号上再插一套，语义冲突 |
| `gen/extract/sub_add_template/` | 同一 VI 的提取件 | ⚠️ 可当目录传入，但同样带成品 BD |
| `gen/extract/skeleton/`（采用） | 5 个控件（fPDCO uid=201/87/60/205/214）、`conNum` 全 `-1`、`conPane conId=4815 cons=0/12`、BD 干净 | ✅ 骨架应有的状态：**FP + 连接器在骨架里，BD 由生成器填**；这也是 D-006 的形态 |

**关键证据（为什么生成器自身无法补连接器）**：连接器 `cons` 里引用的是 **FPHb 的 fPDCO 控件对象 uid**（模板为 `164/124/72`，骨架为 `201/87/60`），而 `prim_gen` 的 `FP_TERMS = {"IN_A": 62, "IN_B": 89, "RESULT": 203}`（`prim_gen.py:51`）是 **BD 侧端子对象**的 uid。两者是不同的对象集合 —— 即便把 `cons` 硬写进骨架，也只能引用骨架里真实存在的 fPDCO，不可能凭空多出端子。这从结构上再次确认 D-006。

## 4. 实验 E1（纯离线，已通过）

### 4.1 做什么

1. `_prepare_connector_skeleton()`（`tools/exp_skeleton_connector.py:148`）：
   - 读 GUI 模板 `gen/extract/sub_add_template/*.xml` 的 `CONP/CPC2` → TopLevel → flat Function TypeDesc，取得 **pattern 与 children（TypeID=类型槽, Flags=方向）**；
   - **文本级**改写骨架主 XML 的 VCTP（`_patch_main_text()`，:116）：把 flat[1]（CONP 指向）与 flat[2]（CPC2 指向）的 `Pattern`/children 换成模板的 3 端子形态；
   - 用 ET（保留注释的 parser）改骨架 FPHb：`conPane.conId=4802`、`cons@elements=3` 并写入 3 项 `ConpaneConnection`（按 `conNum` 升序 = 201/87/60），给对应 fPDCO 写 `conNum`（0 号省略 = 缺省 0）；
   - 产物写到 `gen/tmp/m3a1/e1/skeleton_conn/`。
2. `prim_gen.build(name="m3a1_add", netlist=<a+b>, skeleton=<上面目录>, rebuild=True, normalize=False, out_root=gen/tmp/m3a1/e1)` → 候选 XML（**不调 cscript、不写 .vi**）。
3. 自检判据（逐字段与 GUI 模板对齐）：`conId`、`pattern`、CONP 指向的 children 数、CPC2 的 children 数、`cons@elements` 与项数、端子 uid 集合、端子方向序列；产物再判一次"连接器未被组装破坏"。

### 4.2 实际输出（原文）

```
E1: PASS
  骨架源: gen\extract\skeleton（11 个文件）
  构造: 3 端子 pattern=0x10 conId=4802 端子(按 conNum)=[201, 87, 60]
  GUI 模板基线: conId=4802 pattern=0x10 CONP子项=3 CPC2子项=3 cons=3 端子=[164, 124, 72] 方向=['output', 'input', 'input']
  构造后骨架: conId=4802 pattern=0x10 CONP子项=3 CPC2子项=3 cons=3 端子=[201, 87, 60] 方向=['output', 'input', 'input']
  组装产物 XML: D:\labviewAI\gen\tmp\m3a1\e1\extract\m3a1_add
  组装后连接器: conId=4802 pattern=0x10 CONP子项=3 CPC2子项=3 cons=3 端子=[201, 87, 60] 方向=['output', 'input', 'input']
  BDHb: {'zPlaneList': 4, 'nodeList': 2, 'signalList': 3}（骨架基线 zPlaneList=3 nodeList=1 signalList=0）
```

### 4.3 E1 的边界（必须写清楚）

- 连接器数据是**从提取件移植**，不是"在 GUI 里真实设置过的新骨架"；`pattern/conId` 取值来自 GUI 模板实测（3 端子 = `0x10/4802`），端子数超出已采样范围时脚本会直接 FAIL（当前只采样 3 与 4）。
- E1 只保证 **XML 层自洽**；"pylabview 能把它写成 .vi"以及"LabVIEW 打开后连接器仍在"必须由 E2/G2 回答。

## 5. 实验 E2/E3（代码就绪，未执行 —— G2）

### 5.1 E2（写盘 + 规范化 + 读回）

代码 `run_e2()`（:239），仅在 `--with-lv` 时执行：

1. `prim_gen.build(..., normalize=True)` → `gen/tmp/m3a1/m3a1_add.vi`（`normalize=True` 内部调 `save_vi.vbs`，由 LabVIEW 重算线表/编译）；
2. `python tools/vi_ir.py <vi> --json` 读回，断言 **`terminal_count >= 3` 且 `connector.terminals` 非空、`cons_total > 0`、方向序列 = `[output, input, input]`**；
3. `run_pylabview(["-i", vi, "-x", "-m", ...])` 回提取 + `diff_regress.judge_extract()` 断言 VI 未损坏（必需块齐套、结构类标记齐全）。

**断言逻辑已离线预演**（对真 GUI 模板跑 `vi_ir`）：`terminal_count=3`、`con_id=4802`、`pattern=0x10`、`cons_total=3`、方向 `[output, input, input]` —— 与 E1 的期望一致。

### 5.2 E3（当子VI 调用）

代码 `run_e3()`（:305），仅在 `--with-lv` 时执行：`call_gen.build(name="m3a1_caller", callee=<E2 产物>, normalize=True)` 生成调用器 → `call_gen.run_vec(caller, 3, 5, 8)`，判据：`run_ok` 为真、`|result-8| < 1e-6`、输出中**不出现** `RUN_ERR` / `6503` / `5574`。

### 5.3 反假绿契约

| 情况 | E2/E3 | 进程 rc | 总判定行 |
|---|---|---|---|
| 未加 `--with-lv` | `ok=false, blocked="no_labview"` | 0 | `EXP_SKELETON_CONNECTOR=BLOCKED_LV E2,E3` |
| 无 `--with-lv` + `--strict` | 同上 | **78** | 同上 |
| 加 `--with-lv` 且 LV 不在 | `blocked="no_labview"`（`diff_regress.probe_host()` 检测） | 0 / 78(strict) | 同上 |
| 加 `--with-lv` 且 LV 在 | 按 §5.1/§5.2 判 PASS/FAIL | 0 / 1 | `=PASS` / `=FAIL` |

实测（验收输出）：

```
$ python -X utf8 tools\exp_skeleton_connector.py            # rc=0，E1 PASS，E2/E3 BLOCKED
$ python -X utf8 tools\exp_skeleton_connector.py --strict   # rc=78
$ uvx ruff check tools\exp_skeleton_connector.py            # All checks passed!
```

## 6. 附带发现（给 M3 的风险输入）

1. **`prim_gen` 的主 XML 手术对空白极度敏感**：`main_text.index("      <TopLevel>")`（`prim_gen.py:489`）与 `main_text.index("        </TopLevel>")`（:495）用精确缩进串定位。本次实验中只要对主 XML 做一次 ET 往返（re-serialize），就会 `ValueError: substring not found`。→ 建议 M3 里骨架/主 XML 的改写**统一走文本级 patch**（`_patch_main_text` 的做法），或把 `prim_gen` 的定位改为正则/ET 双轨。
2. **骨架与 `FP_TERMS` 是绑定契约**：`FP_TERMS={IN_A:62, IN_B:89, RESULT:203}` 只对 `gen/extract/skeleton` 成立；换骨架必须传 `fp_terms=`，否则端子 uid 错位（接线会指向错误对象）。
3. **骨架库应记录"端子数 ↔ (pattern, conId)"**：当前采样 3 端子 `0x10/4802`、4 端子 `0x28/4805`；5 端子骨架（`gen/extract/skeleton4` 有 5 控件）需要先 GUI 采样才能补表。
4. `pylabview -c`（create）是纯 Python 路径（`lib/pylabview/pylabview/readRSRC.py:175-189` → `vi.saveRSRC`），**不碰 COM**；`--with-lv` 里真正需要 LabVIEW 的是 `save_vi.vbs` 规范化与运行读数 —— 这意味着 G2 时若只想验证"文件级连接器是否被接受"，只需一次打开/保存。

## 7. G2 时给用户的一行命令

```powershell
cd D:\labviewAI; python -X utf8 tools\exp_skeleton_connector.py --with-lv
```

前置（一次性人工步骤）：打开 `gen/templates/skeleton4.vi`（或任意目标骨架）→ 在连接器面板按 **0=结果(输出)、1=输入B、2=输入A** 顺序加 3 个端子（其余控件不绑）→ 保存 → 用 `pylabview readRSRC -x` 提取为 `gen/extract/skeleton_conn/`，再把脚本的骨架源指到该目录（脚本当前用"自动移植"等价实现，GUI 采样骨架是更强的证据）。

## 8. 与 M3-a2（类型递归导入）的接口

`tools/vi_type_remap.py`（env-verifier 交付，`VI_TYPE_REMAP_SELFTEST=PASS 24/24`）提供：

```python
plan_remap(callee_types, caller_types, roots=None, match_labels=False) -> dict
# 返回 roots / signature_mode / import_order / assignments / cross_refs
plan_remap_from_vis(callee_vi, caller_vi, roots=None, match_labels=False) -> dict
```

接入方式：`types` 取自 `python -X utf8 tools\vi_ir.py <vi> --types --json` 的 `"types"` 字段；`roots` 缺省 = callee 连接器端子类型（已剔除 Void）。M3-a2 的落地顺序建议：**E2 产物（带 3 端子）当 callee** → `plan_remap(callee, caller)` → 依 `assignments` 重编号 `TypeID`/`FlatTypeID` → create 后由 G2 验证不触发 6503。E3 的 caller 生成路径就是这条链的"终点验证"。

## 9. 文件清单与回归状态

| 文件 | 变更 |
|---|---|
| `tools/exp_skeleton_connector.py` | 新建（356 行；E1/E2/E3 + `--json`/`--strict`） |
| `gen/scripts/prim_gen.py` | 最小补丁 6 行（`out_root`，见 §2） |
| `docs/review/M3A1_SKELETON_result.md` | 本报告 |
| `gen/tmp/m3a1/e1/**` | E1 候选 XML（实验产物，不参与回归） |

回归：`python -X utf8 tools/regress_selftest.py` → `SELFTEST=8/8`（prim_gen 补丁后复跑）；`ruff check tools/exp_skeleton_connector.py` 干净。

## 10. 未做与限制

- E2/E3 **未执行**（本任务不跑 COM/VBS）：连接器数据能否被 LabVIEW 2025 接受、`save_vi.vbs` 规范化后 `cons` 是否被重排、子VI 调用是否 6503 —— 全部是 **G2 门禁**，判据已写进代码，结果一跑即出。
- 端子顺序（0=结果、1=输入B、2=输入A）来自 `docs/REPORT.md:1800-1802` 的 T25 结论与模板实测；GUI 采样骨架是 G2 的人工一步。
- 骨架库当前只有 3 端子形态走通；5 端子/多输入形态需要新增 `(pattern, conId)` 采样与骨架（`skeleton4` 有 5 个控件可复用）。
