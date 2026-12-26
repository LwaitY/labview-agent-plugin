# 交接：子 VI 泛化 / 文件读写 / 结构续做 —— 新对话专用

> **状态（2026-10-21）：vi.lib 单端子调用 + 文件读写已完成，回归 27/27。**
> - `<vilib>` 链接：`call_seconds.vi` 调用 `High Resolution Relative Seconds.vi`（实测递增秒数）。
> - 文件读写：`file_write_template.vi` / `file_read_template.vi` + `file_gen.py`（写盘/读回逐值 PASS）。
> - **polyIUse 仍未通**：16 端子克隆/链接/类型导入/规范化 OK，但运行 6503（PolyVI 类型映射未解决）。

> **新对话开场白（直接复制）**：
> 读 `D:\Users\user\Documents\Default Project\labview-vibe\gen\HANDOFF_SUBVI_NEXT.md`，
> 继续任务：**子 VI 泛化（polyIUse / vi.lib 调用）→ 文件读写 → 更多结构**。
> 每步闭环验证+实测证据汇报；重大决策先问我；宿主 LabVIEW 2025，**不要动用户自开的 LabVIEW 2023 实例**。

---

## 0. 一句话现状
通道 A 已能自动生成并验证 **表达式/多输入/循环/数组/嵌套(For+Case 参数化)/Case/子VI(3端子模板)/禁用结构**；
全量回归 **24/24**（`gen\verify\batch_20261020_223102.json`，已独立复核）。
**下一步重点**：把"子 VI 调用"从"固定 3 端子模板法"泛化到**任意端子 / `vi.lib` / `polyIUse` 调用**，从而打通**文件读写**与**调用链**。

## 1. 已完成且已复核（不要重做）
- **结构嵌套 For+Case**：`nested_for_case_template.vi`；`nest_gen.py` 已**参数化**（`--cond/--true/--false`）。
  - 实测：`i<3?5:-1` → N=0,2,3,5,10 → **0,10,15,13,8**；`i<2:1/2` → 0,1,2,8,18；进回归 `nest_param`。
  - **坑**：`cond=0` 会令 LabVIEW 重建 VI 损坏 → `nest_gen` 内部把 `0` 归一为 `-1`（语义等价，i≥0）；`ConstValue` 是 I32 **4 字节大端**，阈值/真/假 dco = `350/411/439`。
- **子 VI（3 端子，模板法）**：`sub_add_template.vi`（连接器 3 端子，0=结果出、1=输入B、2=输入A）+ `call_gen.py`。
  - 实测：3+5=8、7+2=9、0+0=0；进回归 `subvi_call3`。
  - **坑/瑕疵**：
    1. 生成 VI 的 **iUse 显示标签仍是 donor 的 "Trim Whitespace.vi"**（功能正确，链接指向 callee；仅显示名没改）。
    2. 新建/生成的 VI **连接器默认为空**（CONP 12×Void、conPane.cons 空），不能直接当子 VI。
    3. **文件级改连接器不可行**（手工改 CONP/CPC2/conPane/conNum → LabVIEW 打不开/存不了）；`conn_gen.py` 为**实验遗留**（不要依赖）。
    4. 子 VI 现在是**相对链接 + 同目录 callee**（`<name>_callee.vi`），只覆盖 3 端子。

## 2. 任务清单（建议顺序）

### T-A（小、先做）修 cosmetic 标签
把 `call_gen.py` 生成的 iUse 节点的**显示标签**改成 callee 名（BDHb 的 `<text>"..."</text>`）。验收：dump 后 iUse 标签 = callee 名；3+5=8 仍 PASS。

### T-B 扩子 VI 端子数（2/4/5 端子）
现状需要"每种端子数一个连接器模板"。两条路：
1. **模板法（稳）**：用户为 2/4/5 端子各建一个最小子 VI 模板（3 端子已证明可行）；`call_gen` 按模板端子数克隆 iUse + 接线。
2. **通用化（难，收益大）**：攻 `polyIUse` + 从 callee 的 `CONP` **递归导入连接器类型** + `<vilib>` 链接（见 §3），实现"任意 vi.lib 子 VI 调用"。
- 验收：至少覆盖加/乘等 2 端子与一个 4 端子函数；进回归。

### T-C 文件读写（用户明确需要）
参考 `找波长.vi`：文件处理 = **`vi.lib\Utility\file.llb` 的 `Write/Read Delimited Spreadsheet (DBL).vi`**（TAB 分隔 2D 数组；"重置"=覆盖写）。
路线：
1. **依赖 T-B 的通用化**（调用 vi.lib 子 VI）；
2. 或**模板法**：用户建 `file_write_template.vi` / `file_read_template.vi`（规格见 `gen\templates\HOWTO_build_templates.md` §四）；
3. **验证**：写→跑完 Python 读磁盘文件逐值比对；读→预置文件→读回比对。
- 已有前期调研与副本提取：`gen\tmp\file_probe\`（含 `找波长.vi` 副本/官方示例，**原文件未动**）、`gen\HANDOFF_FILE_PROCESSING.md`。

### T-D 更多结构/嵌套组合
- Case 里套 For（方向互换）、While+Case、序列（Flat/Stacked）等；参数化阈值/常量/方向。
- 已有工具：`structure_kit.py`（donor 清点）、`vi_edit.py`（dump/wire/unwire/move/add-prim）、`nest_check.py`（结构审计）。

## 3. 子 VI 泛化的技术要点（来自本项目经验）
1. **调用节点**：`iUse`（普通）/`polyIUse`（多态，如 Delimited Spreadsheet）；节点含 `termList`（`iUseDCO` 每端子，`paramIdx`）+ `<connectorTM>`。
2. **链接表**：`LIvi/VIVI`（被调 VI，每条被调一条）+ `LIbd/IUVI`（每调用点一条，`LinkOffsetList`=调用节点 uid 十六进制）。
   - 相对引用：`TpVal="1"` + `["", "文件名.vi"]`（同目录）；
   - `vi.lib` 引用：路径含 `<vilib>` 占位（参考 `找波长.vi` 的 `file.llb$Write Delimited Spreadsheet (DBL).vi`）。
3. **类型导入**：`subvi_gen.type_import` 已能**递归导入连接器 Function 及其嵌套 TypeDesc**（后序：叶子先、连接器后），追加到 VCTP 尾部并重编号。**泛化时复用**（`collect_import_order`）。
4. **连接器不可文件级新建/改**：新建 VI 连接器为空；子 VI 模板必须由 LabVIEW 生成（用户建）。
5. **坑**：坏 VI 会让 COM 假死约 1 分钟；分支用一条信号多端点 + 黄金路径线表；新增控件双 heap 同 FT（T20）。

## 4. 关键机制 / 纪律（务必遵守）
- 输出隧道在通道 A 不可用 → 用移位寄存器（lSR/rSR）+ `srDCOList`。
- 分支线表黄金路径 `07000800000500032B363D468640`（`0208` 只适用 2 点）。
- 新增控件：fPDCO + ddo 两个 heap → 同一新 FlatTypeID（Label=控件名），`TypeDescSlice.Count += 2`。
- `prim_gen` 新槽起点 = 骨架实际 `TypeDescSlice.Count + 1`。
- `cscript GetVIReference` **必须绝对路径**；VBS 用 UTF-16LE/ANSI + CRLF。
- 只写 `gen\`；**不改用户原 VI**（参考时先复制再提取）；先静态校验（回提取/uid_graph）再碰 COM。

## 5. 环境与命令速查
```powershell
cscript //Nologo gen\scripts\tmp\probe_version.vbs          # 应 version=25.1f0
python gen\scripts\batch_run.py run                          # 全量回归（现 24 用例）
python gen\scripts\batch_run.py run --only nest_param
python gen\scripts\batch_run.py run --only subvi_call3
python gen\scripts\nest_gen.py build --name x --cond 3 --true 5 --false -1
python gen\scripts\call_gen.py  --help                       # 子 VI 调用生成器（3 端子）
python gen\scripts\nest_check.py --vi <vi>                   # 结构审计
python gen\scripts\vi_edit.py dump --vi <vi>                 # 端子/连线查看
```

## 6. 文件索引
- 生成器：`nest_gen.py`、`call_gen.py`、`loop_gen.py`、`case_gen.py`、`while_gen.py`、`array_gen.py`、`maxmin_gen.py`、`disable_gen.py`、`subvi_gen.py`、`flow_gen.py`、`prim_gen.py`
- 模板：`nested_for_case_template.vi`、`sub_add_template.vi`、`array_sum_template.vi`、`array_maxmin_template.vi`、`skeleton4.vi`
- donor：`scan\refs\case1`、`extract\add`、`scan\refs\iuse3`（3 端子 iUse）、`tmp\while_probe\{tunnelmodes,ptbypt,timedloop}`
- 审计/编辑：`nest_check.py`、`vi_edit.py`、`structure_kit.py`
- 报告/文档：`REPORT.md`（T1~T25）、`QUICKSTART_zh.md`、`HANDOFF_*.md`
- 文件处理调研：`HANDOFF_FILE_PROCESSING.md`、`tmp\file_probe\`

## 7. 验收基线（新任务不得回退）
- 当前：**24/24**（`batch_20261020_223102.json`）。
- 每个新能力：生成 → 回提取 → UID 检查 → **运行数值验证** → 入 batch → **全量回归绿**。
