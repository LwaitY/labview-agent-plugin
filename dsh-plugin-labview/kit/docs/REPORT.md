# 阶段 0 报告：环境验证、工具链、样本评级

日期：2026-09-27
状态：**完成，等待用户确认后进入阶段 1**

---

## 1. 验证通道（0.1）

### 结论：可用通道 = 32 位 cscript VBScript + CreateObject（实例复用模式）

| 试验 | 结果 | 说明 |
|---|---|---|
| 64 位 Python `GetActiveObject` | 失败 | `MK_E_UNAVAILABLE`（0x800401E3） |
| 32 位 PowerShell `GetActiveObject` | 失败 | 同上——**原因不是位数问题** |
| ROT 枚举（rot_probe.py） | 无 LabVIEW 条目 | LabVIEW 23.1 自动化服务器不注册 ROT |
| 32 位 cscript `CreateObject` | **成功**（23.1f276） | COM SCM 激活，实例持续运行 |
| 跨脚本实例复用 | **成功** | 独立 cscript 进程 → 同一 LabVIEW PID（66420 不变） |
| `GetVIReference` 打开 VI | **成功** | 原始样本与 pylabview 重建版均可打开（`OPEN_OK`） |
| VI Server TCP 3363 | 监听中（未使用） | 备用通道 |

### 工作模式（后续所有 COM 操作统一遵循）

```
C:\Windows\SysWOW64\cscript.exe //Nologo <脚本.vbs> [参数]
```

- 先启动长驻宿主 `scripts\hold_lv.vbs`（隐藏窗口）保持实例存活，防实例空闲退出
- 每个操作 = 一个独立 VBScript（CreateObject 自动复用同一实例）
- 结果交换：VBScript stdout（`KEY=VALUE` 行）+ 必要时写 JSON/文本文件给 Python 解析
- 干净重启例程：杀 LabVIEW 与 cscript → 重跑 hold_lv.vbs

**证据**：`verify\lv_hold.ready`、`verify\*_extract*.log`、各 VBScript 的 `OPEN_OK` 输出

---

## 2. 工作区与工具（0.2 / 0.3）

```
gen\
├─ scripts\   diff_regress.py / uid_graph.py / max_uid.py / rot_probe.py
│             open_vi.vbs / hold_lv.vbs / create_lv.vbs / probe_lv.vbs
├─ templates\ Test-SubVI-Add.vi / Test-SubVI-Multiply.vi / Drop-Add-Function-Inside-While-Loop.vi
├─ extract\   add\ add_r2\ multiply\ multiply_r2\ dropadd\ dropadd_r2\
├─ out\       add.vi / multiply.vi / dropadd.vi（均为重建产物）
├─ verify\    差分报告（txt+json）、提取日志、lv_hold.ready
└─ REPORT.md  本报告
```

| 工具 | 功能 | 状态 |
|---|---|---|
| `diff_regress.py` | 提取→重建→再提取→对比（闭环回归，输出报告与 JSON） | 已实测通过 |
| `uid_graph.py` | UID 引用图：定义/引用/悬空/重复检测、`--obj` 对象详情、`--tree` | 已实测通过 |
| `max_uid.py` | XML 最大 uid 扫描（MUID 校验） | 已实测通过 |
| `rot_probe.py` | ROT 诊断 | 已实测通过 |
| `open_vi.vbs` | COM 打开 VI（加载验证） | 已实测通过 |

---

## 3. 样本评级（0.4）

| 样本 | 文件大小 | BDHb XML | 回提取闭环 | COM 加载 | 内容特点 | 评级 |
|---|---|---|---|---|---|---|
| **Test-SubVI-Add.vi** | 5.9 KB | 17.3 KB | **PASS**（BDHb/FPHb 字节级一致） | **PASS** | For 循环内**自足加法节点** prim(uid=70) | **★★★ 推荐** |
| Test-SubVI-Multiply.vi | 5.9 KB | 17.5 KB | **PASS** | **PASS** | 同构，乘法 prim(1052) | ★★★ 备用 |
| Drop-Add-Function-Inside-While-Loop.vi | 22.9 KB | 333 KB | **PASS** | **PASS** | While+Add，对象多（含大量选项） | ★★ 后期用 |
| exp\probe1（Adding Objects.vi） | — | 310 KB | 历史已解析 | 未测 | 对象最丰富 | ★ 后期参考 |

**闭环验证细节（三个样本一致）**
- 核心块 BDHb.xml、FPHb.xml 两次提取**完全一致**（字节级）
- 唯一差异：主 XML 的文件前缀名（`add_`→`add_r2_`，预期）与版本 Build 272→312（pylabview 规范化，预期，不影响加载）
- VITS 块 "switched to raw"（pylabview 不支持解析）但**二进制往返稳定**，不影响重建

---

## 4. 关键发现（阶段 1 直接依赖）

1. **uid 空间全局统一（FP+BD 跨块）**
   - 实测：BD 的 `fPTerm/dco` 引用 FP 的 `fPDCO`（add 样本 uid=113/307）
   - 单独分析 BDHb 时"悬空引用=2"，FP+BD 合并分析后 =0（工具用法：跨文件合参）

2. **MUID = 全局最大 uid（实测吻合）**
   - add：MUID=320，max uid=320；multiply：MUID=244，max uid=244
   - **克隆新对象必须**：新 uid 从 MUID+1 起分配，并把 MUID 更新为新最大值

3. **加法节点结构（实验 1 克隆单元）**——自足、无外部引用：
   ```
   prim uid=70 (primResID=1050, primIndex=103)
   ├─ term uid=76 ─ overridableParm dco uid=77   （输出）
   ├─ term uid=79 ─ parm dco uid=80               （输入1）
   ├─ term uid=82 ─ parm dco uid=83               （输入2）
   ├─ bounds (98,161,130,193)
   └─ shortCount=2, clumpNum=327683
   ```
   - 克隆需改：7 个新 uid（prim+3×term+3×dco）、bounds 偏移、zPlaneList 计数、MUID
   - `primResID` 即原语标识：**1050=Add、1052=Multiply**（乘法样本同构仅此字段不同）

4. **重建版 VI 可被 LabVIEW 加载**（add.vi / multiply.vi / dropadd.vi 均 `OPEN_OK`）

5. 危险假设待实验验证：克隆对象**沿用旧 uid** 时 `makeUidsUnique` 是否自动换新（决定"偷懒"空间与安全性）

---

## 5. 实验对象推荐与阶段 1 预演

**推荐对象：`gen\templates\Test-SubVI-Add.vi`**
理由：最小最干净；含自足加法节点；For 循环内插入位置自然；闭环与加载双 PASS。

**阶段 1 操作预演（待用户确认后执行）**
1. 复制样本 → `out\add_clone.vi` 工作副本
2. 提取 → 编辑 `*_BDHb.xml`：
   - 克隆 prim(uid=70) 整棵子树 → 新 uid 321~327
   - bounds 坐标偏移（如 +60,+60）
   - 更新 MUID 320→327、zPlaneList elements 计数
3. 重建 → `diff_regress` 回提取差分（结构差异应可完全解释）
4. COM 加载（open_vi.vbs）→ 用户 GUI 确认"两个加法节点"
5. 附加实验：故意复用旧 uid 观察自动修复行为

---

## 6. 遗留与风险

| # | 事项 | 处置 |
|---|---|---|
| 1 | `GetVIReference` 对"能打开但框图 broken"的 VI 不报错 | 阶段 1 增加 GUI 目视/运行编译检查作为二级判据 |
| 2 | 主 XML Build 272→312 差异 | 已知预期（pylabview 规范化），差分白名单候选 |
| 3 | 种子 VI（空壳）尚未确定 | 阶段 3 前解决；候选：从 add 样本删减而来（超集骨架思路） |
| 4 | 长驻宿主 cscript/LabVIEW 的清理 | 每批实验后按需重启干净实例 |

---

# 阶段 1 实验 1 报告：克隆加法节点

日期：2026-09-27　状态：**成功，判据全部达成**

## 步骤与结果

| 步骤 | 结果 | 证据 |
|---|---|---|
| 提取 add 样本为工作副本 | OK | `extract\add_clone\` |
| 克隆 prim(uid=70) 子树（7 对象） | APPLY_OK | `scripts\clip_add_prim.py` |
| 分配新 uid 321~327，MUID 320→327 | 完成 | uid 映射 70→321, 76→322, ..., 83→327 |
| bounds 偏移 +70,+70 | (98,161,130,193)→(168,231,200,263) | |
| zPlaneList/nodeList 计数 2→3 + nodeList 插入引用 | ET 校验通过 | |
| 重建 | rc=0 | `out\add_clone.vi` |
| **回提取差分** | **BDHb.xml 字节级 identical（19411B）**；FPHb identical；其余块全一致 | `verify\add_clone_rebuild_report.txt` |
| COM 加载 | OPEN_OK | open_vi.vbs |
| **GUI 目视确认** | **循环内出现两个加法节点**（原节点接线完好；克隆节点独立、无连线——符合实验 1 预期） | `verify\screen_add_clone.png` |

## 附加实验：复用旧 uid（"偷懒"版）

| 步骤 | 结果 |
|---|---|
| 克隆时保留全部旧 uid（制造重复） | `scripts\clip_dup_test.py` |
| pylabview 重建 | rc=0，且不做任何修复（BD 的 uid 检查在 pylabview 中是空实现） |
| 回提取 | 字节级一致（重复 uid 被原样保留） |
| **COM 加载** | **LabVIEW 进程直接崩溃**（RPC failed，进程消失） |
| 结论 | **必须分配新 uid；重复 uid 会崩溃 LabVIEW——这是硬规则** |

## 踩坑记录（已修复）

| # | 问题 | 修复 |
|---|---|---|
| 1 | bounds 替换产生双括号 → 重建报错 `does not match Rect definition` | 修正拼接逻辑（去掉多余括号） |
| 2 | Python `write_text` 默认 CRLF 导致 460B 字节差 | 统一 `newline="\n"`；新增 `normalize_lf.py` 工具 |

## 新增工具

- `rebuild_verify.py`：已编辑 XML → 重建 → 再提取 → 差分（阶段 1 起的主力验证工具）
- `clip_add_prim.py`：加法节点克隆器（分析/执行双模式）
- `clip_dup_test.py`：重复 uid 对照实验
- `show_vi.vbs`：FPWinOpen 显示 VI 前面板（BDWinOpen 不支持）
- `normalize_lf.py`：行尾规范化

---

# 阶段 1 实验 2 报告：连线（含重大机制发现）

日期：2026-09-27　状态：**成功（RUNNABLE），判据全部达成**

## 最终结果

| 判据 | 结果 | 证据 |
|---|---|---|
| 连线显示正常 | 是（克隆节点输入/输出均有线） | `verify\screen_milestone.png`（视口受限，以 Run 为准） |
| **框图不 broken（运行正常）** | **RUN_OK / VERDICT=RUNNABLE** | `run_vi.vbs` |
| 里程碑产物 | `out\add_wire_milestone.vi`（可运行） | 用户手工分支 + 程序化编辑混合 |

## 关键机制发现（后续生成器的核心规则）

### 1. 一条 signal 可以有多个端点（扇出的正确表示）
用户手工"从数组线拖分支到克隆节点输入2"后，LabVIEW 的表达是：
```xml
<signal uid="272">
  <termList elements="3">      <!-- 2 → 3 -->
    <uid="188"/> <uid="82"/> <uid="326"/>   <!-- 分支端点直接追加 -->
  </termList>
  <compressedWireTable>07000800000500032B363D468640</compressedWireTable>
</signal>
```
- **扇出/分支 = 同一条 signal 的 termList 追加端子**（不是新线！）
- **两个 signal 共享端子 = 非法结构 → LabVIEW 加载崩溃**（H2/H3b/G3 全部"崩溃"的根因）
- wireTable（压缩表）= 路径 + 分支拓扑的统一编码，端点变化时由 LabVIEW 重算（保存时）

### 2. TypeID 槽顺延机制（实验 1 后期发现）
克隆对象时：插入点之后的所有 `<typeDesc>TypeID(N)` 全部 +N（N=克隆对象中带类型对象数）；
`DTHP TypeDescSlice Count` +N；`VCTP TopLevel` 映射表同步插入/顺延。
（LabVIEW 保存版对比揭示：克隆端子占新槽 15/16/17、原 15/16/17→18/19/20）

### 3. LabVIEW 保存规范化行为（可借用）
- 删除 `clumpNum`、`firstNodeIdx`（可选缓存字段）
- 重算 `BDSE`（框图大小估计）、重算 wireTable（路径）
- 更新 Build 号、内部 Name

### 4. 已验证可行的程序化操作模式
| 操作 | 可行性 | 案例 |
|---|---|---|
| 克隆对象（新 uid + TypeID 顺延） | ✓ | 实验 1 + LabVIEW 保存修正 |
| 新线（两端端子均独占） | ✓ | signal 328 [322→79] 加载 OK |
| 改现有线端点 | ✓ | signal 261 [219→79]→[219→324] |
| 分支（端子已被占用） | ✗ 不能新建 signal；**应扩展原 signal 的 termList** | 用户黄金样本 272 |

## 失败记录（过程性知识）

| 实验 | 构造 | 结果 | 归因 |
|---|---|---|---|
| add_wire2 | 未修正 TypeID + 新线 329 [188→326] | 崩溃 | TypeID 冲突 + 共享端子 |
| add_wire3 | 同上改路径值 | 崩溃 | 同上（路径值不是关键变量） |
| H2/H3b | LV 修正版 + 新线 329（共享 188） | 崩溃 | **两个 signal 共享端子（非法）** |
| 隔离测试 | 干净实例单文件加载 | 仍崩 | 排除实例污染因素，确认结构非法 |

## 实验 2 后"接线生成器"规则（阶段 3 使用）

1. **新线**（两端端子未占用）→ 新增独立 signal 对象（uid=MUID+1，signalList 计数 +1）
2. **分支/扇出**（端子已占用）→ 找到占用它的 signal，termList 追加端子 + elements 计数 +1
3. **改道** → 替换 termList 中对应 uid 引用
4. **wireTable**：优先"克隆同形状模板值"；准确路径计算留待格式破译（可用 LabVIEW 保存重算作为规范化后处理）

## 新增工具/资产

- `scripts\clone_signal.py`：通用连线克隆工具（源线→新 uid→新终点）
- `scripts\stats_signals.py`：连线端点统计与扇出检测
- `scripts\fix_wire_table.py`：指定连线路径值修改
- `scripts\compare_two_dirs.py` / `diff_file.py`：提取目录/文本对比
- `out\add_wire_milestone.vi`：黄金样本（含 LabVIEW 原生分支线，可运行）
- `extract\add_wire_user\`：黄金样本提取（272 三端点线数据）

---

# 阶段 1 实验 2.5 报告：全程序化复现（无人工辅助）

日期：2026-09-27　状态：**成功（RUNNABLE）**

| 步骤 | 结果 |
|---|---|
| 基础：LabVIEW 修正版（TypeID 已顺延、261/328 路径已重算） | `extract\add_wire_lv\` |
| 程序化分支：272 加第三端点 326 + 路径值 07000800000500032B363D468640 | `branch_signal.py` |
| 重建 → 回提取差分 | BDHb.xml 字节级 identical |
| 加载 → 运行 | **OPEN_OK + RUN_OK / RUNNABLE** |
| 产物 | `out\add_final.vi`、归档 `out\add_final_milestone.vi` |

**结论：克隆对象、改线端点、新增线、分支线全部程序化打通**（不使用任何 GUI 操作即成可运行 VI）。

## 工具修正记录
- `branch_signal.py` 初版插入端子时贪婪正则误删相邻端子（校验发现 `[188,326]` 缺 82）→ 已修复为按行定位插入；**教训：每次编辑必须有结构校验（ET 重解析 + 端点比对）**

## 当前生成能力盘点（实验 3 基线）

| 能力 | 状态 | 备注 |
|---|---|---|
| 克隆 BD 对象（新 uid） | ✓ | 需补 TypeID 顺延（LabVIEW 修正版已验证算法） |
| 克隆连线（改端点/新线/分支） | ✓ | 路径值需正确；可借"模板值/LV 重算值" |
| wireTable 任意形状生成 | ✗ | 未破译格式；暂用"克隆模板值 + LV 保存重算" |
| FP 控件克隆（三件套） | ✗ 未验证 | 实验 3 需要（或由骨架提供 IO） |
| 空壳骨架 | ✗ | 方案：用户手工建一次 IO 骨架 VI |
| 运行验证（控件读写） | 测试中 | COM SetControlValue/GetControlValue |

---

# 阶段 3 报告：端到端生成器 v0（全程序化）— 3/3 通过

日期：2026-09-27　状态：**成功（计划书判据全部达成）**

## 目标与结果

| 变体 | 说明 | 生成 | 闭环差分 | 加载 | 运行结果 | 判定 |
|---|---|---|---|---|---|---|
| v1 | 加法 3+5 | ✓ | BDHb/FPHb 字节级一致 | OPEN_OK | **8** | **PASS** |
| v2 | 加法（新位置）3+5 | ✓ | 字节级一致 | OPEN_OK | **8** | **PASS** |
| v3 | **乘法 3×5**（primResID 1050→1052、primIndex 103→105） | ✓ | 字节级一致 | OPEN_OK | **15** | **PASS** |

## 生成流程（全程序化，无人工参与）

1. 骨架：`skeleton_io.vi`（用户一次性手工建：输入A/输入B/结果 三个控件，空框图）
2. `gen_adder.py`：
   - 跨 VI 克隆加法节点 prim（add 样本 uid=70 → 骨架 uid 205..211）
   - **TypeID 重映射**：12/13/14 → 7/8/9（骨架堆类型槽追加）
   - bounds 移位；zPlaneList（定义）+ nodeList（引用）插入
   - 生成 3 条连线（uid 212..214，端点 [输入A→in1]、[输入B→in2]、[out→结果]）
   - 主 XML：MUID 204→211；DTHP Count 6→9；VCTP TopLevel 追加 Index 9/10/11
3. pylabview 重建 → 回提取**字节级一致**
4. COM 自动验证：加载 → 写入输入 → Run → 读回结果 → 数值比对

## 关键技术点（本轮新增）

| # | 发现 | 意义 |
|---|---|---|
| 1 | **跨 VI 对象移植可行** | 对象子树自足 + TypeID 槽重映射即可搬运 |
| 2 | **类型槽公式**：堆 TypeID → VCTP TopLevel Index = TypeID + 2（IndexShift=3）| DTHP/VCTP 更新规则明确 |
| 3 | 新槽复用已有 NumFloat64 Flat 定义（不新建定义） | 与 LabVIEW 保存行为一致 |
| 4 | **原语切换**：primResID/primIndex（1050/103=Add、1052/105=Multiply） | 运算类型参数化 |
| 5 | **wireTable=0208 占位可用**：加载与运行正常 | 显示路径非最优（待后续破译/规范化优化） |
| 6 | 控件读写 API 可靠（Set/GetControlValue） | 自动验证闭环成立 |

## 产物

| 文件 | 说明 |
|---|---|
| `out\addgen.vi` / `addgen_v2.vi` / `addgen_v3.vi` | v1/v2/v3 生成物（+ `*_milestone.vi` 归档）|
| `extract\addgen` / `addgen_v2` / `addgen_v3` | 生成源（骨架副本+编辑） |
| `verify\addgen*_rebuild_report.*` | 各变体闭环差分报告 |
| `scripts\gen_adder.py` | 生成器 v0（--variant v1/v2/v3） |
| `scripts\verify_expr.vbs` | 通用运行验证（参数化） |

## 当前能力与限制

**能力**：任意数量连线（端点独占规则）、原语克隆与运算类型参数化、类型表处理、全自动验证
**限制**：
- wireTable 路径非最优（显示层面，不影响功能）
- 对象库暂少（加法/乘法原语）；FP 控件依赖骨架提供
- 骨架为固定布局（bounds 已参数化但未做自动布局）

## 阶段总览（0-3 全部完成）

| 阶段 | 内容 | 状态 |
|---|---|---|
| 0 | 环境/通道/工具/样本评级 | ✓ |
| 1 | 克隆对象（含 TypeID/MUID/分支机制） | ✓ |
| 2 | 连线（含扇出规则、"共享端子=崩溃"根因） | ✓ |
| 3 | 端到端生成器 v0（3/3 变体验证） | ✓ |

---

# 阶段 5 报告：接入 opencode（工具化完成）

日期：2026-09-27　状态：**完成（可对话式生成）**

## 交付物

| 交付物 | 路径 | 说明 |
|---|---|---|
| 生成器 CLI | `gen\scripts\labview_vibe.py` | spec JSON → 生成 → 闭环校验 → 加载 → 运行 → 数值验证（一条命令） |
| opencode skill | `.opencode\skills\labview-vibe\SKILL.md` | 触发词与标准流程（中文需求 → spec → 调用工具 → 汇报） |
| spec 示例 | `gen\specs\test_mul46.json`、`test_add78.json` | 乘法/加法案例 |

## 端到端测试（工具版）

| 案例 | 命令 | 结果 |
|---|---|---|
| 乘法 4×6 | `labview_vibe.py gen-verify --spec specs\test_mul46.json` | **GEN_VERDICT=OK, RESULT=24, PASS** |
| 加法 7+8 | `labview_vibe.py gen-verify --spec specs\test_add78.json` | **GEN_VERDICT=OK, RESULT=15, PASS** |

## 使用方式（重启 opencode 后生效）

对 opencode 说："做一个 3+5 的加法器" / "生成一个 6 乘 7 的乘法器" ——
AI 将自动：检查 LabVIEW 宿主 → 写 spec → 运行生成器 → 报告 VI 路径与验证结果。

## 当前边界（v0）

- 运算：add / mul（更多原语待扩展：减/除/比较/逻辑/常量/结构/子 VI 调用）
- IO 骨架固定：`gen\templates\skeleton_io.vi`（输入A/输入B/结果）；定制 IO 需先建新骨架
- 生成物为独立 VI（无库依赖）

## 工具清单（全部）

| 类别 | 工具 |
|---|---|
| 生成 | `labview_vibe.py`（产品化入口）、`gen_adder.py`（实验生成器）、`clip_add_prim.py`、`branch_signal.py`、`clone_signal.py`、`fix_wire_table.py` |
| 验证 | `rebuild_verify.py`、`diff_regress.py`、`compare_two_dirs.py`、`uid_graph.py`、`stats_signals.py`、`max_uid.py`、`normalize_lf.py`、`diff_file.py` |
| COM | `hold_lv.vbs`、`open_vi.vbs`、`run_vi.vbs`、`verify_expr.vbs`、`control_rw.vbs`、`show_vi.vbs` |
| 诊断 | `rot_probe.py` |

## 里程碑 VI 归档（gen\out\）

- `add_final_milestone.vi`：全程序化分支连线（RUNNABLE）
- `addgen.vi` / `addgen_v2_milestone.vi` / `addgen_v3_mul_milestone.vi`：端到端生成 3 变体
- `test_mul46.vi` / `test_add78.vi`：工具版生成

---

# T1 报告：原语库扩展（扫描 → 目录 → 批量运行验证）

日期：2026-09-27　状态：**完成（31 个原语数值验证通过，验收线 ≥15）**

## 交付物

| 交付物 | 路径 | 说明 |
|---|---|---|
| 原语扫描器 | `scripts\scan_prims.py` | 并发提取 + 类型表解析 + 聚合 + 样例块导出 |
| 通用原语生成器 | `scripts\prim_gen.py` | netlist→骨架克隆（uid/TypeID 自动重映射/类型覆盖/分支信号）→重建 |
| 批量行为验证 | `scripts\probe_batch2.py` | 生成→运行→B2I 直读→语义指纹判定 |
| 已验证原语库 | `scan\prim_lib.json` | **31 个原语 + 接线语法/惯例（机器可读）** |
| 原语目录 | `scan\catalog_*.json`、`scan\T1_CATALOG.md` | 181 种原语键、9040 实例、证据链 |
| 辅助工具 | `catq.py` / `inspect_prim.py` / `block_extract.py` / `trace_label.py` / `fixtext.py` | 查询/解剖/提取/连线反查/中文还原 |

## 统计

- 扫描 1721 个 VI（examples 精选 + vi.lib 数学库），**181 种原语键、9040 个实例**
- 运行验证 **31 个原语**（全部"生成→加载→运行→数值指纹"通过，0 运行失败）

## 关键机制发现

1. **端子类型可解析**：提取 `main.xml` 的 DTHP 注释映射 Heap TypeID→类型名（NumFloat64/Boolean/…）
2. **parm 顺序惯例**：二元原语**首操作数在 parmIndex 2（in2）**（Sub/Div/Q&R/比较类实测）
3. **VIM 陷阱**：vi.lib Analysis\Matrix 的 "- RM/CM" 系列为可变参数 VI，其原语块跨函数相同，不能作语义证据
4. **中文标签**：mac_roman 中转乱码可用 `fixtext.py` 双向还原；"与函数"注释确证 1061_94=AND
5. **分支信号路径值**：3+ 端点信号用 0208 会 broken；黄金值 `07000800000500032B363D468640` 可用（T2 动机）
6. **Boolean To (0,1) = 1167_69**：布尔直读 0/1，消除观测歧义（Select 表征：s=in2, t=in3, f=in1）

## 验证覆盖（31 个）

算术：Add/Subtract/Multiply/Divide/Quotient&Remainder/Negate/Abs/Reciprocal/Square Root/Floor/Exp2/Natural Log
随机：Random(0-1)
比较：Equal/Not Equal/Greater/Less/Greater Or Equal/Less Or Equal（+ 5 个 0 比较族）
逻辑：AND/OR/XOR/NOT
其它：Max & Min/Select/Boolean To (0,1)

## 遗留

- 1127_118（In Range and Coerce，需 3 输入源）、1300_131（Tick Count?）、1083_380（First Call?）等待验证
- 转换族（To Double/To Long/U32 转换）需整型 FlatTypeID；字符串族需字符串骨架（T5）
- wireTable 任意路径生成 → **T2 主攻方向**

---

# T2 报告：wireTable 连线路径 —— 规范化方案落地（验收达成）+ 格式解码进展

日期：2026-09-27　状态：**验收达成；格式部分破译**

## 交付物

| 交付物 | 路径 | 说明 |
|---|---|---|
| 规范化 VBScript | `scripts\save_vi.vbs` | VI Server 加载+SaveInstrument（失败回退 Save） |
| 生成器集成 | `prim_gen.normalize_vi()`、`build --normalize`、`labview_vibe.py` 流水线 | 生成 → 规范化 → 运行验证 |
| oracle 采样器 | `scripts\wire_oracle.py`（base/fine 两套几何扫描） | 受控几何 → 保存 → 回读 |
| 样本/分析工具 | `wire_samples.py` / `wire_raw.py` / `wire_analyze.py` | 485 条既有信号 + 堆内字段直读 |
| 发现文档 | `scan\wire\T2_FINDINGS.md` | 编码要素 + 障碍性发现 |

## 验收证据（任意路径自然显示）

| 用例 | 结果 |
|---|---|
| t2_norm_add78（3 线） | 线表由 0208 → 040800003E86/…/040801004351；7+8=15 **PASS** |
| t2_norm_branch（3 端点分支×2） | 线表重算为 09000805… / 08000807… / 0708…；5+3=8、7+2=9 **OK** |
| q_logic_1062_96（5 原语链） | 保存重算后真值不变（OR: 0,1,1）**OK** |
| 幂等 | 连续保存两次线表完全一致 |

## 格式解码进展

- 已识别：头部字节 + 单字节值序列；`0xFF+u16BE` 转义；简单 L 形满足 `值2≈Δx+25`、`值1≈Δy-6`
- **障碍性发现**：不同几何可产生相同线表（040800001EC2 @ py=530..570）→
  该表是"路由提示"，完整路径由 LabVIEW 布线算法结合端子位置推导（含避障绕行）；
  纯 Python 编码器需复刻布线算法，工程量远超本阶段
- 决策：以规范化作为生产路径（已内置流水线），格式研究作为后续可选课题

## 使用方式

生成器默认自动规范化；如无需（做字节级回归）可用 `prim_gen build` 不带 `--normalize`。

---

# T3 报告：循环结构（For/While）克隆 —— 验收达成

日期：2026-09-27　状态：**完成（sum 0..N-1 循环 VI 运行验证 6/6 通过）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| 生成"循环累加（sum 0..N）"类 VI | ✅ `out\t3_sum_loop.vi`（For 循环 + 移位寄存器累加） |
| 运行验证 | ✅ N=0→0、1→0、5→10、7→21、10→45、100→4950（RUN_OK，全 PASS） |
| 线表规范化 | ✅ 保存重算后全部为 LabVIEW 原生值 |

## 生成机制（scripts\loop_gen.py，全程序化）

1. **克隆 forLoop 整棵子树**（来自 extract\add 样本）：含内部 diagram、内部 Add、移位寄存器对（lSR/rSR）、迭代端子 i、计数端子 N、srDCOList 等
2. **克隆顶层常量 0**（bDConstDCO）到骨架 sRN，作为移位寄存器初值
3. **删除自动索引隧道**（样本隧道为 Array 型 auto-index；搬运后类型不一致会 broken）
4. **内层重接线**：i → Add.in2（替换原"隧道 → Add.in2"）；Add(lSR, i) → rSR
5. **顶层接线**：输入A → N（DBL→I32 数值隐式强制，接受）；常量 0 → lSR；rSR → 结果
6. uid/TypeID 自动重映射；骨架新增 **NumInt32 FlatTypeID**（id 7）与 vctp 行
7. 规范化（T2 保存重算）→ 显示自然

## 关键经验（供后续结构类克隆复用）

- For 循环的 **N / i 必须保持 NumInt32**（不能按数值惯例归一为 Float64）
- 跨结构搬运时**删除样本自带隧道**（auto-index/Array 类型泄漏会导致 broken）
- **DBL→I32 隐式强制**在加载/运行层面被 LabVIEW 接受（无需显式转换原语）
- 对照实验：N 悬空（asis）/仅接 N（n）均 broken；**把 i 接回 Add 输入（ni）即通过** ——
  循环内部端子悬空易触发 broken，生成器应保证结构内端子全部接线

## 产物

| 产物 | 说明 |
|---|---|
| `scripts\loop_gen.py` | 循环生成器（--variant asis/n/ni、--test 向量、自动规范化） |
| `out\t3_sum_loop.vi` | 里程碑（4787 B，可运行） |
| `extract\t3_sum_loop\` | 生成源 |

---

# T4 报告：JSON 格式定稿 + 端子名索引 —— 验收达成

日期：2026-09-27　状态：**完成（3 对象 DAG 从 JSON 生成并运行 4/4 PASS）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| spec 升级为通用 nodes+edges DAG | ✅ `flow_gen.py`（run/expr 两种入口） |
| 对象→端子名/uid 目录自动导出 | ✅ `scan\terminals_index.json` + 每次生成 `manifests\<name>.json` |
| 一个多节点（≥3 对象）网络从 JSON 生成并运行 | ✅ `t4_dag_expr1`：(A+B)×(A−B) @7,3 → **40 PASS** |

补充验收：表达式糖 3/3 PASS（`(A+B)*(A-B)`→40、`sqrt(A)+max(A,B)`→12、`A+B*A`→28 验证优先级）

## JSON 格式（定稿）

**Flow DAG**（面向用户，见 `flows\t4_dag_expr1.json`）：
```json
{"name": "t4_dag_expr1",
 "nodes": [{"id":"n1","op":"add","args":["A","B"]},
           {"id":"n2","op":"sub","args":["A","B"]},
           {"id":"n3","op":"mul","args":["n1","n2"]}],
 "output": "n3",
 "test": {"a": 7, "b": 3, "expect": 40}}
```
- args 取值：`A` / `B`（骨架输入）或**在先声明**的节点 id（DAG 校验，天然无环）
- 输出：`output` 节点 → 结果指示器

**内部 netlist**（prim_gen 接口）：`prims[{id,key,position}] + wires[[src,dst]]`，
端点命名 `IN_A/IN_B/RESULT` 与 `<id>.inN/<id>.outN`；同源多目的自动合并为分支信号。

**端子名索引**（`scan\terminals_index.json`）：
- `fp`：IN_A=62 / IN_B=89 / RESULT=203
- `ops`：15 个运算（add/sub/mul/div/quo/mod/max/min/abs/neg/recip/sqrt/ln/exp2/floor），含语义与接线映射
- `ops_boolean`：10 个布尔运算（索引登记；组合链可用）
- `prims`：按 key 的端子名/类型（in1..inN / out1..outM）

**manifest**（每次生成，`manifests\<name>.json`）：对象 id → primUid、各端子 uid、信号表、连线表。

## 用法

```powershell
python scripts\flow_gen.py build-index                    # 刷新端子索引
python scripts\flow_gen.py run --flow flows\xxx.json      # DAG 生成+验证
python scripts\flow_gen.py expr --expr "(A+B)*(A-B)" --name x --a 7 --b 3 --expect 40
```

## 限制（后续）

- 常量暂不支持（T6：bDConstDCO 任意值克隆）
- 布尔运算暂未纳入 flow 表达式（需 Select/B2I 组合链封装，机制已在 T1 验证）
- 布局为简单分列（同深度节点同列），复杂网络可再优化

---

# T5 报告：骨架程序化（FP 控件三件套克隆）—— 验收达成

日期：2026-09-27　状态：**完成（自定义骨架生成 + 在自定义骨架上运行验证 PASS）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| 程序化生成含自定义控件的新骨架 | ✅ `templates\t5_custom3.vi`（控件：温度/湿度/输入C/露点） |
| 自定义骨架上生成 VI 并运行 | ✅ `out\t5_demo3.vi`：温度(3) + 湿度(4) → 露点 = **7 PASS** |
| 新骨架 LabVIEW 加载 | ✅ OPEN_OK；回提取标签校验 4/4 正确 |

## 重大机制发现：控件名的真实存储链

LabVIEW 的 **FP 控件名（VI Server Get/SetControlValue 使用的名称）** 不在可见标签上，而在：

```
FPHb fPDCO → <typeDesc>Heap TypeID → Consolidated TypeID → VCTP FlatTypeID 的 Label 属性
```

- 例：fPDCO 60（输入A）→ TypeID(5) → Consolidated 7 → FlatTypeID 5，其 `Label="输入A"`
- 仅改 FPHb 可见标签（partsList label）**不会**改变 VI Server 名称（踩坑实证：SetControlValue("温度") → 5005 未找到）
- 修复：重命名需**同步修改主 XML 中对应 FlatTypeID 的 Label**；新增控件需**分配独立类型槽**（堆计数/注释、TopLevel 行、新 FlatTypeID 带 Label）

## 生成机制（scripts\skeleton_gen.py）

1. **重命名**：FPHb 可见标签 + 主 XML 类型标签（两处同步）
2. **新增数值输入控件（三件套克隆）**：
   - FPHb：克隆输入控件的 fPDCO（uid 重映射、可见标签、位置），追加 pane.zPlaneList + supC.ddoList
   - BD：克隆 fPTerm（更新 `<dco>` 指向新 fPDCO、位置），追加 sRN termList + zPlaneList 引用
   - 类型：新堆槽 + Consolidated + 新 FlatTypeID（Label=控件名）
3. 输出 `extract/<name>/`（含 `fp_terms.json`）+ `templates/<name>.vi` + COM 加载验证

配套改动：
- `prim_gen.build(skeleton=..., fp_terms=...)`：可指定任意骨架与端点映射；结构校验改为基于骨架实际计数
- `gen_verify_vbs.py`：按中文控件名生成 UTF-16 参数化验证 VBS（规避命令行编码问题）

## 用法

```powershell
python scripts\skeleton_gen.py build --name my_skl \
    --rename "输入A=温度;输入B=湿度;结果=露点" --add-num "输入C" --pos 520,300
# 然后在 my_skl 上生成：prim_gen.build(..., skeleton=extract\my_skl, fp_terms=fp_terms.json)
```

## 产物

| 产物 | 说明 |
|---|---|
| `scripts\skeleton_gen.py` | 骨架生成器（重命名/新增控件/类型槽） |
| `templates\t5_custom3.vi` | 自定义骨架（温度/湿度/输入C/露点，OPEN_OK） |
| `out\t5_demo3.vi` | 自定义骨架上运行的加法演示（3+4=7 PASS） |
| `scripts\gen_verify_vbs.py` | 中文控件名验证 VBS 生成器 |

---

# T6 报告（第一部分）：数值常量克隆 —— 验收达成；子 VI 调用/Case 侦察完成待续

日期：2026-09-27　状态：**常量部分完成；子 VI/Case 机制侦察完成（实现待续）**

## 1. 数值常量克隆（验收达成）

**验收：常量版加法器输出 8** ✅
| 用例 | 结果 |
|---|---|
| `t6_const_add2.vi`（常量 3 + 常量 5 → 结果） | **RUN_OK，RESULT=8** |
| 表达式 `3+5`（flow_gen 字面量） | 8 PASS |
| 表达式 `(A+2)*3` @A=4 | 18 PASS |
| 表达式 `2.5+(-1.5)` | 1 PASS |

**机制**：
- 克隆 add 样本的 `bDConstDCO` 子树（term+dco+ddo+partsList），uid/TypeID 重映射
- **ConstValue 编码 = 8 字节大端 IEEE754 双精度 + 尾随 `00`**（踩坑：前缀 00 的两种猜测中"值在前尾随 00"才是正确布局）
- 常量在 BD 中的归属：**sRN termList（定义）+ zPlaneList 引用**（不进 nodeList）
- flow_gen 表达式解析器新增数字字面量（自动创建常量节点）

## 2. 子 VI 调用（侦察完成，实现待续）

**机制发现（`iUse` 调用节点 + LIvi 链接）**：
- BD 侧：`class="iUse"` 节点，端子为 `iUseDCO`（`paramIdx` 连接器序号；objFlags：输出=4096、输入=36864）；节点带 label（被调 VI 名）与 `<connectorTM>TypeID(n)</connectorTM>`（连接器类型）
- 主 XML 侧：`<LIvi>` → `<LVIN>` → `<VIVI>` 条目（`LinkSaveQualName` + `LinkSavePathRef`）：
  - `&lt;vilib&gt;` 占位符 = vi.lib 内路径；**单元素路径 = 相对引用（与调用者同目录）**
- 理想样本已找到：`examples\Object-Oriented Programming\Board Testing\Common\Test For Square of Color.vi`
  调用**同目录** `Point to Distance on Board.vi`（相对路径，调用节点端子全为 I16 简单类型）
- 阻塞点：需实现**类型导入**——连接器 `Function` 类型定义（含嵌套 FlatTypeID 引用）+ 链接类型 + 端子类型槽的递归复制与 FlatTypeID 重编号

**侦察工具（新增）**：
| 工具 | 用途 |
|---|---|
| `scan_subvi.py` | 遍历 examples 小 VI，统计调用（215 个含调用文件，已存 `scan\subvi_candidates.json`） |
| `subvi_pick.py` | 调用节点接口简单度分析（数值/布尔 = 可克隆） |
| `liuse_dump.py` | VIVI 条目与 iUse 节点解剖 |

## 3. Case 结构（未开始）

- 候选样本：`examples\Structures\Case Structure\Case Structure - Selector Data Types.vi`（15.3 KB）
- 预计机制与 For 循环类似（结构子树 + 内层 diagram + 隧道），可复用 loop_gen 的克隆框架

## 4. 下一步（T6 续）

1. 实现 `type_import`（连接器/链接/端子类型槽递归导入）→ `subvi_gen.py`（克隆 Point-to-Distance 调用 + 相对路径 + 随附被调 VI，运行对比）
2. Case 结构克隆（`case_gen.py`，验收：含 Case 的 VI 运行正确）

---

# T6c 报告：子 VI 调用（iUse 克隆 + 类型导入）—— 验收达成

日期：2026-09-27　状态：**完成（常量版 + 参数化版全部运行验证通过）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| 生成含子 VI 调用的 VI（调用 `Point to Distance on Board.vi`） | ✅ `out\t6c_subvi_const.vi`、`out\t6c_subvi_param.vi` |
| 重建 + 加载（规范化保存） | ✅ 两者均 `规范化: OK`（LabVIEW 打开并保存成功） |
| 运行读数（对照被调 VI 独立运行的基线） | ✅ 常量版 (4,2)→**102**；参数化版 (4,2)→102、(7,3)→170、(6,1)→119 **全 PASS** |
| 回归 | ✅ `prim_gen.py selftest` 分支 2/2 PASS（未影响既有流水线） |

基线（被调 VI 单独运行，`verify\t6c_baseline.json`）：(4,2)→开始34/结束102；(7,3)→51/170；(6,1)→17/119。

## 关键机制发现（本轮新增，供后续结构复用）

### 1. 链接类型编号空间 = VCTP TopLevel Index（T6c 阻塞点解决）
`LIvi`/`LIfp`/`LIbd` 内部以及 `CONP`/`CPC2` 的 `<TypeDesc TypeID="N"/>`，其 N = **VCTP TopLevel 的 Index（Consolidated 索引）**，而非 FlatTypeID/堆 TypeID：

| 文件 | 条目 | TypeID | TopLevel → FlatTypeID | 定义 |
|---|---|---|---|---|
| squares | CONP / VICC×2 / VIVI×4 / CPC2 | 1 / 2,3 / 4-7 / 8 | 6 / 1,5 / 25,30,34,40 / 41 | Function / TypeDef / 各被调连接器 / Function |
| cmp | VICC / VIVI×2 / CPC2 | 2 / 3,4 / 5 | 2 / 16,24 / 25 | TypeDef / Function×2 / Function |
| distcallee | CONP / CPC2 | 1 / 2 | 4 / 5 | 连接器 / CPC2 |
| 骨架 | CONP / CPC2 | 1 / 2 | 1 / 2 | 连接器 / CPC2 |

编号规律：CONP=1 → LIvi 条目 2..N（分配序）→ CPC2=N+1；`IndexShift = 系统条目数+1`；堆槽 n → Consolidated = n+IndexShift-1。

### 2. 调用节点与链接表结构
- BD 侧 iUse 节点：`term`（objFlags 4096=输出 / 36864=输入，`paramIdx`=连接器端子序，缺省=0）+ `iUseDCO`（typeDesc=端子堆类型）+ `<connectorTM>`（连接器 Function 堆类型）
- **每个调用点占 5 个堆槽**（4 端子类型 + 1 连接器 Function）；FlatTypeID 层共享（两个调用点同连接器 → 各自堆槽都指向同一 FlatTypeID）
- `LIbd/IUVI`：**每个调用点一条**，`LinkOffsetList/Offset` = 调用节点 uid 的十六进制（实测 0x34=52、0xF7=247 吻合）
- `LIvi/VIVI`：**每个被调 VI 一条**；相对引用 = `TpVal="1"` + `["", "文件名.vi"]`
- 被调 VI 放调用者同目录即可解析（`out\Point to Distance on Board.vi`）

### 3. type_import 算法（通用，已实现）
被调 `CONP.TypeID -> TopLevel -> FlatTypeID F`（连接器 Function 快照）→ 后序遍历收集 F 及其嵌套依赖（叶子先、Function 后）→ 追加到调用者 VCTP 尾部并按序重编号嵌套引用 → 分配堆槽 + TopLevel 行 + IndexShift 顺延。端子 → 类型映射用 **paramIdx 索引连接器子类型**（比 donor FlatTypeID 比对更稳）。

### 4. LabVIEW 规范化行为（学习记录）
LabVIEW 保存时**完全重排类型表**：VIVI 索引重排为 2（紧邻 CONP）、CPC2→3、FlatTypeID 全表重编号、堆槽与 IndexShift 保持（4）。即：生成时用非规范的"追加式"编号（我们放在 3）照样加载成功，规范化即收敛到官方布局。`paramTableOffset`/`clumpNum` 等编译缓存字段跨 VI 克隆无影响（规范化后由 LabVIEW 重算）。

## 产物

| 产物 | 说明 |
|---|---|
| `scripts\subvi_gen.py` | 子 VI 调用生成器（type_import + iUse 克隆 + LIvi/IUVI 补丁 + 接线 + 验收） |
| `scripts\t6c_baseline.py` | 被调 VI 基线采集（UTF-16 中文控件名 VBS 自动生成） |
| `out\t6c_subvi_const.vi` / `out\t6c_subvi_param.vi`（+ `*_milestone.vi`） | 常量版 / 参数化版里程碑 |
| `out\Point to Distance on Board.vi` | 被调 VI（重建，与调用者同目录） |
| `extract\t6c_subvi_const\` / `t6c_subvi_param\` / `t6c_subvi_const_r2\`（LabVIEW 规范化回提取） | 生成源与规范化对照 |
| `verify\t6c_baseline.json` | 基线数据 |

## 用法

```powershell
# 基线（被调 VI 单独运行）
python scripts\t6c_baseline.py --vectors "4,2 7,3 6,1"
# 生成 + 运行验收
python scripts\subvi_gen.py build --name t6c_subvi_const --mode const --consts 4,2
python scripts\subvi_gen.py build --name t6c_subvi_param --mode param
```

## 遗留与后续

- 多次调用同一被调 VI（多调用点共用 VIVI、多 IUVI）尚未做，但机制已明确（每调用点 5 堆槽 + 一条 IUVI）
- 被调 VI 的"库/vi.lib 引用"（`<vilib>` 路径）未测试；本轮只验证相对路径
- 接入 flow DAG（子 VI 作为节点参与表达式网络）留待 T7 风格集成

---

# T6b 报告：Case 结构（复制帧 + 隧道 + 帧内常量）—— 验收达成

日期：2026-09-27　状态：**完成（两套常量 6/6 运行验证通过）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| 生成含 Case 结构的 VI（2 分支） | ✅ `out\t6b_case.vi`、`out\t6b_case_v2.vi` |
| 重建 + 加载（规范化保存） | ✅ 两者均 `规范化: OK` |
| 运行（选择器 = 输入A > 输入B） | ✅ 真分支→常量2/20、假分支→常量1/10，6/6 **PASS** |
| 回归 | ✅ 每轮均验证三向量：A>B→真值、A<=B→假值（含 A==B） |

## 机制（本轮破译，全部程序化）

### 1. Case 结构对象（`class="select"`）
- 结构 termList：选择器端子 `term`(dco `caseSel`) + 每个隧道一个 `term`(dco `selTun`)
- `caseSel` 的 termList = [各帧内层选择器 term..., 结构侧选择器 term]
- `<tunnelList>` 引用每个 selTun 的 **dco uid**；`diagramList` 每帧一个 `diag`
- 布尔帧映射在 `<SelectRangeArray32>`（0→diagramIdx0/假、1→diagramIdx1/真）+ `selString` 标签；选择器类型 `TypeID` 指向堆槽（case1 的 Boolean 槽）

### 2. 隧道（`class="selTun"`，样本取自 `exp\core-probe\Wait_on_Event_Sync.vi`）
- 输出方向模板：结构侧 term `objFlags=4194368`、dco `objFlags=2049`、selTun.termList=[帧0内层端子, 帧1内层端子, 结构侧端子]，typeDesc 指向数据堆槽
- 每帧的 sRN termList 放该帧的内层端子（`objFlags=4358144`，`<dco uid=selTun/>` 引用）；
  帧内连线：常量输出 → 内层端子；帧外：结构侧端子 → 结果

### 3. 帧内常量
与顶层同构：常量定义进**帧自己的 sRN termList**、引用进**帧 zPlaneList**、`signalList` 写帧内信号。

### 4. 选择器（Greater 原语）
`1110_113`（in2 > in1）：IN_A→in2、IN_B→in1；输出 Boolean 直接接 `caseSel` 结构侧端子（类型槽：Boolean 新定义 FlatTypeID 6）。

### 5. 工程实现要点
- **哨兵 uid 法**：在结构克隆文本中先插哨兵 uid 的隧道/端子，再统一 uid 重映射（文本行数不变、定位稳定）
- 顶层容器必须**缩进感知定位**（结构块内含帧自己的 zPlaneList/nodeList/signalList，纯文本搜索会误命中）
- 根 bounds = `<shortCount>` 前最后一个 `<bounds>`（帧内标签的 bounds 会排在结构根 bounds 之后）
- 该场景不引入链接类型：IndexShift 保持 3，堆槽 n → Consolidated n+2

## 产物

| 产物 | 说明 |
|---|---|
| `scripts\case_gen.py` | Case 结构生成器（克隆 + 隧道 + 帧常量 + 选择器 + 验收） |
| `out\t6b_case.vi` / `out\t6b_case_v2.vi`（+ `*_milestone.vi`） | 常量组 (1,2) / (10,20) 里程碑 |
| `extract\t6b_case\` / `t6b_case_v2\` | 生成源 |
| `scan\refs\case1\` | Case 结构 donor（布尔 2 帧） |

## 用法

```powershell
python scripts\case_gen.py build --name t6b_case --consts 1,2
```

## 遗留

- 帧内保留 donor 的中文说明标签（未替换为自定义文本；替换文本需 mac_roman 编码处理）
- 数值/枚举/字符串选择器 Case、多分支、Case 与循环嵌套尚未覆盖（机制同构，按需扩展）
- 选择器目前用 Greater 原语合成；骨架尚无布尔输入控件（可用 skeleton_gen 扩展）

---

# T7a 报告：批量验证流水线 —— 验收达成

日期：2026-09-27　状态：**完成（12 用例全绿，全链路 ~30s）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| 一条命令跑通"生成→加载→错误检查→运行→报告" | ✅ `scripts\batch_run.py run` |
| 覆盖全部生成器（prim/flow/loop/subvi/case） | ✅ 12 用例 |
| 全绿 | ✅ **12/12 PASS**（总耗时 29.7s） |

## 流水线四段（每用例）

1. **GEN**：调用对应生成器（含 pylabview 重建 + LabVIEW 规范化）
2. **RDX**：对生成物**回提取**（闭环）
3. **UID**：对回提取的 FPHb+BDHb 做 UID 引用图检查（悬空引用=0、重复定义=0）
4. **RUN**：写入输入向量 → 运行 → 读结果与期望比对

## 用例覆盖（verify\batch_*.md）

| 用例 | 覆盖点 | RUN |
|---|---|---|
| prim_add / prim_branch | 原语、分支信号 | 2/2 + 2/2 |
| flow_dag / flow_poly / flow_sqrtmax / flow_prec | JSON DAG、表达式、优先级 | 1/1 ×4 |
| flow_const | 纯常量表达式 | 1/1 |
| loop_sum | For 循环 + 移位寄存器 | 3/3 |
| subvi_const / subvi_param | 子 VI 调用（常量/参数化） | 1/1 + 3/3 |
| case_bool | 布尔 Case + 隧道 | 3/3 |
| backport_19 | 生成→回退 19.0→运行 | 1/1 |

## 用法

```powershell
python scripts\batch_run.py list                 # 列出用例
python scripts\batch_run.py run                  # 全量（~30s）
python scripts\batch_run.py run --only subvi     # 子集
python scripts\batch_run.py run --no-extract     # 跳过回提取（更快）
```

## 产物

| 产物 | 说明 |
|---|---|
| `scripts\batch_run.py` | 批量流水线（用例注册表 + 四段执行 + JSON/MD 报告） |
| `verify\batch_<时间戳>.json/.md` | 每轮运行报告（含向量明细） |
| `extract\batch_*_rdx\` | 各用例回提取目录 |

---

# T7b 报告：跨版本回退（backport）—— 机制打通，边界确定

日期：2026-09-27　状态：**完成（≥15.0 全绿；≤14.0 边界确定并归档）**

## 机制（pylabview「Backport VI files」落地）

- LV 版本号存于 XML 两处：`LVSR` 段的 Version（pylabview `getFileVersion` 优先读取，决定重建时各段的结构布局）与 `vers` 段（LabVIEW 识别文件版本）
- 把两处改成目标版本（release）后重建，pylabview 即按目标版本的 `isGreaterOrEqVersion` 门控写二进制
- 容器格式 `FormatVersion=3` 与版本无关，无需变动

## 工具与验证链

`scripts\backport.py`（build / sweep / explore）：
提取 → 版本标号改写 → 重建 → **回提取核对版本戳** → LabVIEW 加载（GetVIReference）→ 运行数值向量 → 报告

## 实验数据

**主扫描：4 类 VI × 7 个版本（23.0/22.0/21.0/20.0/19.0/18.0/17.0）= 28/28 全绿**
- prim 网络（flow_dag，7,3→40）、循环（loop_sum，100→4950）、Case（case_bool，5,3→2）、子 VI 调用（subvi_const，4,2→102）
- 每例均验证：重建 OK、回提取版本戳与目标一致、LabVIEW 加载 OK、运行数值正确

**边界下探（explore）**：

| 目标 | 重建 | 加载 | 结论 |
|---|---|---|---|
| 15.0 | ✅ | ✅ | 可用（实测下限） |
| ≤14.0（14/13/12/10/8.6） | ✅ | ❌ `0x4A 内存或数据结构损坏` | pylabview `<14.0.0.3` 旧分支输出有缺陷，待攻关 |

**应用建议**：backport 目标取 **≥15.0**（覆盖 LV2015–2023；2019/2020/2021 均在工作区间）。

## 集成

`batch_run.py` 新增 `backport_19` 用例（表达式生成 → 回退 19.0 → 加载 → 运行 40）——跨版本闭环进入日常回归。

## 注意事项

- 本地仅有 LabVIEW 2023；"LV2023 加载+运行"作为文件有效性代理。回退产物按目标版本门控写入，理论可被对应版本打开，但未在真实旧版 LabVIEW 上复验
- ≤14.0 的失败为**写出侧**问题（重建不报错、加载报损坏），非数据源问题；后续可对照真·LV14 文件二分旧分支字段

## 产物

| 产物 | 说明 |
|---|---|
| `scripts\backport.py` | 回退工具（build/sweep/explore + 报告） |
| `out\backport_<vi>_<ver>.vi` | 回退产物（4 类 × 7 版本） |
| `verify\backport_*.json/.md`（+ `*_lowver` 边界数据） | 实验记录 |

---

# T8 报告（第一部分）：属性/调用节点侦察 —— 机制破译 + 双通道决策

日期：2026-09-27　状态：**侦察完成；propNode 克隆存在"类绑定"阻塞（待 G-AI 通道破题）**

## 1. 交付与统计

| 产物 | 说明 |
|---|---|
| `scripts\scan_nodes.py` | propNode / invokeNode / stdRefNum 常量全量清点（34 / 14 / 79 个） |
| `scripts\inspect_types.py` | 类型表关联检查（heap → Consolidated → FlatTypeID → 定义） |
| `scripts\gai_gen.py` | G-AI 工具链 COM 调用封装（probe/objects/call/smoke） |
| `scan\node_samples.json` | 节点样本库（属性名/代码/类型/方向/接线） |
| `scan\gai_objects.txt` | G-AI 可添加对象清单（24460 字符，含 "Property Node"/"Invoke Node"） |

## 2. 属性节点完整机制（已破译）

- **结构**：`propNode` = 4 个固定端子（refnum in/out + error in/out，`hGrowCItem`）+ N 个属性项 `propItem`
  - 属性项：`term`(方向) → `dco class="propItem"` → `propItemInfo`（`omidTypeDesc` / `dataTypeDesc` / `PropItemName` / `PropItemCode`）
  - `dcoList`（属性项 dco 引用）、`permDCOList`（4 固定端子）、`nodeName`（如 "VI"）、`oMId`（类绑定 ID）
- **方向三处标志**：SET = term objFlags 36864/32768；GET = term 4096 + dco `<objFlags>1</objFlags>` + propItemInfo `<objFlags>4096</objFlags>`（多属性项按自顶向下执行）
- **引用源（真实 VI 均如此）**：
  - `class="statVIRef"`（静态 VI 引用节点）+ **LIbd/SVVI 链接**（`LinkOffsetList` = 节点 uid；相对路径如 `["", "support", "目标.vi"]`）——本报告新增验证：**目标 VI 必须在生成物同目录（support/ 子目录）就位**，否则引用解析失败
  - 或 stdRefNum 常量（This VI，dropadd 样本；但经脚本原语转口味，不建议）
- **崩机教训**：克隆块删除元素后必须同步 `termList/dcoList elements` 计数，否则 LabVIEW 解析越界**直接崩溃**（本轮实证）

## 3. propNode 克隆的阻塞点（BadNode）

| 实验 | 结果 |
|---|---|
| 仅 statVIRef + SVVI（无 propNode） | **RUNNABLE**（加载/运行正常） |
| statVIRef + propNode 克隆（任意方向/接线） | 加载 OK，规范化时 LabVIEW 将 `oMId` 重置为 `000000`、删除 `omidTypeDesc` → `BadNode=1` → 6503 |
| 对照：原版 NI 样例（viprop1）pylabview 重建版（**解压后逐字节与原件一致**，仅 Build 号不同）+ support 目标 | **可运行**（交互式演示正常启动） |
| 已排除的假设 | ① refnum 类型 clients 丢数据（原文本就空）② BDEx 对象表缺失（补入后仍断）③ pylabview 往返有损（字节级证伪）④ GET 翻转错误（SET/GET 均断线） |

**结论**：阻塞点在 `oMId`（对象类绑定）的上下文——LabVIEW 需要 VI 内某类（尚未定位的）绑定数据，文件级克隆无法提供；这属于 LabVIEW 编辑器内部分配的信息。

## 4. 关键发现：G-AI 工具链 = 可经 COM 直接调用的 LabVIEW 原生生成通道

- G-AI 的 18 个工具均为普通 VI（`vi.lib\jgoebel\G-AI\tools\*.vi`），可用 `GetVIReference + SetControlValue + Run + GetControlValue` 直接驱动，**无需启动 MCP**
- 接口已全部解剖（控件/指示器名已登记），核心流程：
  `create new vi` → `add object to vi`（对象名取自对象清单）→ `get object terminals` / `connect objects` / `create control` / `set property` / `get available properties` → 保存
- **对象清单 500+**：Property Node、Invoke Node、Static VI Reference、Call Library Function Node、VISA/DAQmx/GPIB 全族、Control Refnum、公式节点等
- 前提：**VI Scripting 需启用**（工具→选项→VI Scripting；本机当前未启用，`FPControls` 不可用）

## 5. 决策：双通道融合（用户确认）

- **通道 A（pylabview，本仓库 gen/）**：原语/表达式/常量/循环/Case/子VI/批处理回归/跨版本回退——维持现状
- **通道 B（G-AI 工具经 COM）**：LabVIEW 原生创建 Property Node / Invoke Node / 任意函数（VISA/DAQmx…）等"绑定敏感"节点——绑定由 LabVIEW 保证正确
- **融合点**：`gai_gen.py` 封装；下一步用通道 B 生成"属性节点真值 VI"，回提取研究 `oMId` 绑定数据的表示（若可复制则升级 node_gen；否则节点类生成统一走通道 B）

## 6. 下一步清单

1. 启用 VI Scripting（用户操作）→ `gai_gen.py probe` 确认 ENABLED
2. `gai_gen.py smoke`：create + add "Property Node" 打通最小调用链；确定 `vi id` 语义与保存方式
3. 真值实验：属性节点最小闭环（GET/SET + 常量/比较）经通道 B 生成、运行、断言
4. 回提取真值 VI，定位 `oMId` 绑定表示，评审是否可回填 node_gen
5. T8 收口：batch 用例 + 本报告续篇

---

# T8a 报告：VI Scripting 启用 + G-AI 通道打通验证 —— 完成，进入 A1

日期：2026-09-28　状态：**完成（Scripting ENABLED；probe/objects 实测通过；17 工具接口提取补齐）**

> 承 T8 第一部分第 6 节"下一步清单"：第 1、2 项已完成（下方证据），本报告为续篇起点。

## 1. 结论速览

| 项 | 结论 | 证据 |
|---|---|---|
| VI Scripting | **已启用**（工具→选项，即时生效） | `LabVIEW.ini`: `server.viscripting.showScriptingOperationsInEditor=True`；`verify\gai_script_probe.vbs` |
| G-AI 工具 COM 直调 | **成立**（绕过 MCP HTTP 层） | `probe` / `objects` 实测通过（22:26 时间戳） |
| 对象清单 | 24461 B，含 Property Node / Invoke Node / VISA/DAQmx 全族 | `scan\gai_objects.txt`（`verify\gai_objects.vbs` 生成） |
| 工具接口提取 | **17/17 全部提取** | `scan\refs\gai_tools\`（本次新增 8 个：add_subvi / cleanup / get_control / get_enum / get_project / get_structure / get_vi_details / rename_object） |
| 保存机制 | 候选路线 3 条（见 §3）；头号未知待 A2 实验 | 本报告 |

## 2. 关键接口登记（本次新增提取）

| 工具 | 输入 | 输出 |
|---|---|---|
| `get vi details.vi` | `path`（VI 路径，String） | `vi_description` + `vi_blockdiagram`（BD 截图） |
| `add subvi to vi.vi` | `subvi_path` + `vi id` | （放调用节点） |
| `rename object.vi` | `id` + `new_label_name` + `label_visible` | — |
| `get control.vi` | —（枚举控件） | `control_frontpanel_image` |
| `cleanup vi.vi` | `vi id` | — |

## 3. 保存机制候选路线（A2 执行）

1. **`app.GetVIReference(名)` + `SaveInstrumentAs`**：save_vi.vbs 已证实 SaveInstrument 可用；待验证"未保存新 VI"的引用获取
2. **查 create new vi 的默认落点**：新 VI 是否已在磁盘/temp 有路径
3. **参考 `jan-goebel\Scripting Server\Do Save VI.vi` 自研**（兜底；该目录有 save_vi/run_vi/open_vi/delete_object/set_value/get_vi_error_list 等完整实现存档，属进程内 IPC，仅作参考不直接运行）

## 4. 资产澄清（重要，防误导）

- G-AI **tools** 目录 17 个工具均无"保存"（`save`）工具——但 **G-AI 主程序注册表**（`exp\main23\Main.xml`，G-AI MCP 服务器的工具表）中登记有 `save_vi` 等 25+ 工具，其实现引用 `Scripting Server.lvlib`（进程内 IPC 架构，依赖服务器主循环，不能直接 COM 单调用）
- `exp\main23\` = labview_assistant Scripting Server Main.vi 的提取；`exp\core-probe\` = G-AI Core main.vi 的提取——两者为高价值参考资产

## 5. 新增工具

- `scripts\gai_refs.py`：G-AI 工具接口批量提取器（`--only` / `--force` / `--list`）

## 6. 下一步（A1 → A6，按序执行）

1. **A1**：`gai_gen.py smoke`（create new vi → add "Property Node"）——摸清 `vi id` 语义
2. **A2**：保存三连测（§3 路线 1→2→3），成功标准 = 新 VI 落盘 `out\` 且可被重新打开
3. **A3**：属性节点真值实验（全 G-AI 链 GET/SET 闭环 → 回提取差分 → 运行断言）
4. **A4**：`oMId` 可复制性二值决策（决定节点类走通道 A 还是 B）
5. **A5**：invokeNode 真值实验（Default / Run VI）
6. **A6**：`batch_run.py` 增 native 用例类型 + 本报告续篇收口

---

# A1 诊断补充（2026-09-28）：卡点重定性 —— "文件损坏/XNode 指纹"误诊排除，唯一确缺失依赖 = DQMH

日期：2026-09-28　状态：**诊断完成；等待安装 DQMH 后复验启动路线**

## 1. 实验证据链（宿主多轮重启 + 隔离测试 + 静态分析）

| # | 发现 | 证据 |
|---|---|---|
| 1 | **"XNode 指纹"字段 `GILinkProp5` 在全部提取中 0 命中** | G-AI Core + MCP SDK + tools 的提取全文检索 → "XNode 指纹损坏"旧结论**作废** |
| 2 | 错误码换算规则：**VB Err.Number = 5500 + LabVIEW 错误码** | 6503→1003（"VI 无法执行"，cannot locate）；6890→1390（"打开超出作用域的 VI Server 引用"，0x56E） |
| 3 | **"1390"= 库私有成员被外部运行的正常拒绝** | G-AI Core.lvlib / MCP Server.lvlib 成员 scope 全量解析：Private 文件夹（Scope=2/4）成员外部运行 → 1390；**公开 API 全部实测可运行**（New VI / Store Reference / Get Reference / Get Module Exec Status → RUN=0） |
| 4 | **"1003"= 编译时私有依赖无法解析（库上下文缺失），仍非文件坏** | 相关 VI（Handle Exit / Synchronize Caller Events / Start Module / Init MCP / Add Tool / Start / Stop）依赖链均含私有成员；无私有依赖的私有成员（Module Name--constant）只报 1390 不报 1003 |
| 5 | **唯一"真缺失"依赖 = DQMH** | `Delacor_lib_QMH_Message Queue.lvclass`（main.vi 直接引用 + "Module Admin" propNode 绑定类）；安装目录无 DQMH，VIPM 未装 |
| 6 | 打开最小工程建库上下文：`OpenProject(min_gai.lvproj)` → **0x4A（内存/数据结构损坏）** | `gen\tmp\min_gai.lvproj`（`<vilib>` 引用 G-AI Core.lvlib）；待装 DQMH 后复验 |
| 7 | `app.OpenProject` 方法存在（对假路径报 5507 而非 438） | 工程 API 探测脚本 `verify\gai_diag6.vbs` |

## 2. 结论文本（供后续会话直接引用）

> G-AI 通道的"坏"绝大多数 = **库访问范围 + 外部单文件加载上下文缺失**的正常表现（1390/1003），
> **不是文件损坏**；此前README记载的"XNode 指纹无法修复"与当前工具链卡点**无关**（指纹字段 0 命中）。
> 真正阻塞模块启动的是 **DQMH 未安装**（main.vi 的硬依赖）。

## 3. 启动路线（A1 后续）

1. **装 DQMH**（用户操作，VIPM）
2. **复验 OpenProject → Run launcher（公共成员）**（全自动路线）
3. 若仍不通：**GUI 内在 LabVIEW IDE 里启动 G-AI 模块一次**（原生设计用途），之后工具链继续走 COM
4. 模块就绪后：`gai_gen.py smoke` → A2 保存机制

## 4. 本轮新增资产

- `scripts\gai_refs.py`（接口提取器）；`scripts\tmp\*`（诊断脚本，A6 清理）
- `scan\refs\gai_core\*`（G-AI Core / MCP SDK 关键 VI 提取：main_inst / init_mcp / handle_exit / sync_caller / module_name / sdk_* / launcher 等）
- `scan\node_samples_core.json`（G-AI Core 的 propNode/invokeNode/refnum 扫描）
- `gen\tmp\min_gai.lvproj`（最小库上下文实验工程）

---

# A1b 报告（2026-09-28）：DQMH 部署 + MCP/IG 链路根因诊断 —— 卡点定位至 IG 类数据解析

日期：2026-09-28　状态：**DQMH 已部署（65 文件）；卡点根因链已定位；解法雏形已验证**

## 1. DQMH 离线部署（成功）

- 离线包来源：`https://dqmh.org/download/5006/`（`DQMH-hotfix-v7-1-2-1.vipc`，27.9 MB，自包含 6 包）
- 部署：解包核心包 `delacor_lib_qmh-7.1.2.1547.vip` → `File Group 0` 内容复制入 `<LabVIEW 根>`（59 文件 → `vi.lib\Delacor\Delacor QMH\Libraries\...`）+ 菜单文件 6 个
- 包位置：`gen\tmp\dqmh\`（原始 .vipc 留存）；部署脚本 `scripts\tmp\dqmh_deploy.py`

**效果验证（装后复测）**：
| VI | 装前 | 装后 |
|---|---|---|
| Start Module（公共） | 6503 | **RUN=0 可运行** |
| Handle Exit / Sync Caller | 6503 | **6890（1390，编译通过，私有运行被拒）** |
| Module Name / Update Status | 6890 | 6890（不变） |
| main / launcher / Init MCP | 6503 | **6503（仍卡）** |

## 2. 卡点根因链（定位完成）

```
G-AI 工具链入口 = launcher（公共）→ main（私有模块）→ 编译需 MCP 链
MCP 链（Init MCP/Start/Stop）仍 1003（cannot locate），两层原因：
  ① IG HTTP Server 的 5 个 backport23 降级文件"加载失败（5502）"：
     Lookup (Hierarchy) / Connection Handlers / PathValidation Handle Request /
     Caching Response Handle Response / Caching Request Handle Request
     （时间戳 2026-09-27 11:09-11:10；backport23.py 与 backport.py 重建均无法修复：
      backport23 产物 5502；backport.py 产物 0x465+5502；逐段删除/替换亦 5502）
  ② IG 类数据解析：Add Xxx Handler 等成员 cannot locate "Server.ctl"（= Server 类的
     Class Private Data；单文件 lvclass 模式下内嵌于 FlattenedPrivateDataCTL 属性）
     该类数据解析链与 5 个坏文件的因果关系未最终区分（藏文件实验无差异）
其余诊断结论沿用 A1 补充（库访问范围 1390/1003、DQMH 为唯一确缺失依赖）
```

## 3. 解法雏形（已验证部分）

- **"接口段 + 空 BD 存根化"**：Init MCP 的接口段（CONP/FPHb/DTHP/VCTP/FTAB）+ skeleton 空 BD —— 重建成功、**LOAD=0（可加载）**；仅剩 BD 接线端未对齐（RUN=6503）
- 规划路径（未竟）：
  1. 对 Init MCP / Start / Stop 生成存根（接口保留、BD 精简；或"在自身 BDHb 上删调用节点"）
  2. main.vi 的 LIvi 链接改指存根（T6c 技术）
  3. 修剪版 main 替换安装目录（备份）→ OpenProject + launcher 全链测试
- 备选：请用户在 LabVIEW GUI 中查看错误列表（定位 Server.ctl 解析之根）

## 4. 本轮关键文件资产

- `gen\tmp\dqmh\DQMH-hotfix-v7-1-2-1.vipc`（离线包）
- `gen\tmp\ig_fix\`（backport.py 修 5 文件产物）、`gen\tmp\ig_*`（删段/变体实验产物）
- `gen\tmp\stub1/stub3\`（存根化实验产物）
- `gen\tmp\gai_mcp.lvproj / gai_ig.lvproj / gai_ext.lvproj`（分库工程测试）
- 诊断脚本：`scripts\tmp\{dqmh_deploy, ig_fix, ig_variants, ig_delseg, ig_minseg, ig_s, stub1, stub3, afterhide, test_*}.py`












---

# T9 报告：数学函数扩展（三角/指数/幂）—— 验收达成

日期：2026-10-07　状态：**完成（13 个新原语验证 + 表达式集成 + 3 用例回归，全量 15/15 全绿）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| 新原语验证（三角/指数族） | ✅ 13 个（1200~1213 段），逐一代数验证 |
| flow_gen 表达式集成 | ✅ sin/cos/tan/sec/csc/cot/asin/acos/atan/log10/exp/exp10/pow |
| 回归扩展 | ✅ 新增 math_trig / math_exp / math_mix 3 用例 |
| 全量回归 | ✅ 15/15 PASS（LabVIEW 2025 宿主） |

## 新原语表（key = resID_primIndex）

| key | 函数 | 样例验证 |
|---|---|---|
| 1200_72 | Sine | sin(0)=0, sin(pi/2)=1, sin(pi)≈0, sin(3pi/2)=-1 |
| 1201_73 | Cosine | cos(0)=1, cos(pi/2)≈0, cos(pi)=-1 |
| 1202_74 | Tangent | tan(0)=0, tan(1)=1.5574, tan(2)=-2.185 |
| 1203_76 | Secant | sec(0)=1, sec(1)=1.8508 |
| 1204_75 | Cosecant | csc(1)=1.1884 |
| 1205_77 | Cotangent | cot(1)=0.6421 |
| 1206_78 | Inverse Sine | asin(1)=pi/2 |
| 1207_79 | Inverse Cosine | acos(0)=pi/2 |
| 1208_80 | Inverse Tangent | atan(1)=pi/4 |
| 1210_51 | Log10 | log10(2)=0.30103 |
| 1211_46 | Exponential (e^x) | exp(1)=2.71828 |
| 1212_50 | 10^x | 10^2=100 |
| 1213_89 | Power (x^y) | (2,3)->8（in1=底数, in2=指数） |

## 宿主迁移说明（重要）

- **通道 A 已迁移至 LabVIEW 2025 宿主**（COM ProgID 由最后安装的 2025 接管；12+3 用例全绿验证）
- 生成产物经 LabVIEW 2025 规范化保存（如需 23.1/更老版本，使用 backport 功能回退）

## 用法示例

```
python flow_gen.py expr --expr "sin(A)+cos(B)" --name my_trig --a 1.5708 --b 0 --expect 2
python flow_gen.py expr --expr "pow(A,3)+exp(B)" --name my_pow --a 2 --b 0 --expect 9
```

## 产物

- out/t_sincos.vi / t_pow3.vi / t_powab.vi / t_lgcos.vi / batch_math_*.vi
- scan/prim_lib.json（44 原语，2026-10-07 更新）
- scripts/batch_run.py（15 用例）
- verify/batch_20261007_095246.*（15/15 报告）
---

# T10 ???While ??????? A??? ????

???2026-10-07???????2026-10-08????????**???batch ?? while_count ???**

## ?????

| ?? | ?? |
|---|---|
| while_gen.py ??"??/??"VI | ? out/while_count.vi |
| ???????A=N? | N=0?1?1?3?5?21?10?66?100?5151 **? PASS** |
| ?? | ?? = (N+1)(N+2)/2 = sum(1..N+1)??????N=0 ?????? |
| ?? | batch ?? while_count GEN/RDX/UID/RUN ?? |

## ??????? while_template.vi?

- ??? While?whileLoop?1?lCnt/lTst?+ ?? Add(i,1)?Less(_,5)?lTst???????????????

## ???scripts/while_gen.py?

1. ?? whileLoop ??????? / sRN / lCnt / lTst?
2. ??**????**?lpTun????????5????? N ?? Less.in2
3. ??**????????**?lSR/rSR ????? vi.lib PtByPt ???+ **srDCOList ??**
4. ???Add(i,1)?rSR ??i ??? Less.in1?lSR ??? Add
5. ????????FlatTypeID = ?? 0-based ?????????????

## ??????????

- **?????output tunnel???? A ???**???? TunnelType=02 ??? LabVIEW 2025 ?"????????????"???/????????????? 2025 ?????????????
- **srDCOList ???? rSR**???? VI ?? OK ????? 6503?
- ??????? wireTable ??????? T1 ???
- ??????? LabVIEW COM ?????RPC failed?? 1 ?????????"??????"??

## ??

- scripts/while_gen.py?variant?sr ???a/b/e/n/full ??????
- out/while_count.vi?extract/while_count/
- batch_run.py?while_count ??

---

# T11 ????????????????? ????

???2026-10-10????**???batch ?? array_sum ????? 17/17?**

## ?????

| ?? | ?? |
|---|---|
| array_gen.py ??"????"VI | ? out/array_sum.vi |
| ???? | SUM([1,2,3])=6?SUM([-1.5,2.5,4])=5?SUM([])=0?SUM([10])=10 **? PASS** |
| ?? | batch ?? array_sum GEN/RDX/UID/RUN ?? |

## ?????Add Array Elements ?????

- **prim `1903_210`**???????1 ? 1 ?????**??? LabVIEW 2025 ???????** `templates/array_sum_template.vi` ??
- ?????????????vi.lib/examples????????????? 764 ???? prim / ???? / ????????**?????????**

## ???scripts/array_gen.py?????

- ? `extract/array_sum_template/` ?????? ? ? XML ?? ? FPHb StdNum ????? ? ?? ? LabVIEW ???
- ???????("??") ? prim 1903_210 ? ???("??")

## ????

- pylabview ????????
  - **auto-index ??**???add ?? forLoop????**????**??????????????? LabVIEW ???? auto-index ????
  - **StdNum ??? `-inf (0x...)` ??**?? pylabview int ?????? ? ??????????
  - **???????"?????+1"?**????? count+0 ?? TopLevel ?? Index ? LabVIEW ?????
- **??? VI**?NI_AALBase / NI_PtbyPt?????"???"???6503??????????????? VI ???
- **VBS ????**?`Array(1,2,3)` + SetControlValue ???????????? Mean ???

## ??

- scripts/array_gen.py?scripts/verify_array.vbs????????
- templates/array_sum_template.vi?????=??????extract/array_sum_template/
- out/array_sum.vi
- scan/prim_lib.json?+1903_210?
- batch_run.py?array_sum ????? array runner?

---

# T12 报告：中文需求流水线 P4（一句话 → 路由 → 生成 → 验证）—— 验收达成

日期：2026-10-10　状态：**完成（vibe.py + 9 路由冒烟 9/9；基线 17/17 全绿）**

## 目标与结果

| 判据 | 结果 |
|---|---|
| 一条命令把中文需求自动路由并闭环验证 | ✅ `gen\scripts\vibe.py run --req "..."` |
| 覆盖路由 | ✅ expr / op / loop / while / array / case / subvi（7 类） |
| 冒烟 | ✅ 9 条中文用例 9/9（verify/vibe_smoke_20261010_235826.{json,md}） |
| 基线未回退 | ✅ 17/17（verify/batch_20261010_234722.*） |

## 机制

- **路由**：中文关键字优先（数组/求和→array；子VI/调用→subvi；如果/分支→case；当/while→while；循环/累加→loop；
  加/减/乘/除→op），否则从句子**抽取内嵌 ASCII 表达式**走 flow_gen（如 "算一下 (7+3)*(7-3)"）。
- **测试值/期望**：`--a/--b/--expect/--nums/--consts/--mode`；未给期望时用 Python 白名单函数按 A/B 计算。
- **执行**：进程内调用各生成器（同 batch_run），标量用 `prim_gen.run_read`，数组用 `verify_array.vbs`。
- **宿主**：LabVIEW 2025（COM 25.1f0）；只读版本探针 `gen\scripts\tmp\probe_version.vbs`。
- **输出**：`VIBE_VERDICT=PASS ROUTE=<r> VI=<path>`；详情 `verify/vibe_<name>.json`。

## 产物

- `gen\scripts\vibe.py`（中文需求编排，含 `run`/`list`/`smoke`）
- `gen\scripts\tmp\probe_version.vbs`（宿主版本探针，只读）
- `gen\verify\vibe_smoke_20261010_235826.{json,md}`、`vibe_*.json`
- 两个 SKILL.md 更新：`.opencode\skills\labview-vibe\SKILL.md`（补能力 + 一句话用法）、
  `~\.config\opencode\skills\labview-vibe-coding\SKILL.md`（通道 B 冻结标注）

## 用法

```
python gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"
python gen\scripts\vibe.py run --req "数组求和" --nums "1,2,3"
python gen\scripts\vibe.py smoke
```

---

# T13 报告：结构类 S0（结构工具箱）+ S1（Diagram Disable）—— 阶段性达成

日期：2026-10-11　状态：**S0 完成；S1 首个结构（Diagram Disable）闭环达成；回归 18/18 全绿**

## 1. S0 结构工具箱（structure_kit.py）

- `gen\scripts\structure_kit.py`：donor 登记 + 结构对象清点（只读，不碰 COM）。
- 清点结果 `scan\structure_inventory.json`（6 个 donor 全 OK）。
- **关键发现（类名/架构，供 S1~S4 直接用）**：
  - `flatSequence`：`sequenceList`→`sequenceFrame`→`termList`(term 包 `seqTun`)+`tunnelList`+`diagramList(diag)`。项目内唯一 donor 在 `tmp\while_probe\timedloop`（Timed Loop Mode.vi 内嵌 1 帧，含自引用 gRef）。
  - **Diagram Disable = `commentNode`**：`tunnelList/commentTun` + `diagramList(2 帧)` + `activeDiag`（启用帧）+ `commentMode=True` + `commentSelInfoArray`。
  - **Feedback Node = `conditionalFeedbackDCO/leftFeedback/rightFeedback/hiddenFBNode`** 等（藏于循环内）。
  - 官方“Flat Sequence”脚本示例实为 forLoop 程序化创建，**不含真实 flatSequence**。

## 2. S1 Diagram Disable（disable_gen.py）—— 验收达成

- 模板法（`gen\tmp\seq_probe\disable` = 官方 `Diagram Disable Structure.vi` 提取）：
  拷贝模板 → 改内部名 → 重建 → 规范化。
- **语义验证**：禁用帧内放的是“Multiply 接字符串”这类**本应 broken** 的代码；VI 仍 `RUN_OK`，
  证明禁用帧**不参与编译**（若编译必 broken）。启用帧为 pass-through，顶层 `X + Y → 结果`。
- 实测：X=5,Y=3→8；X=7,Y=2→9；X=0,Y=0→0 **全 PASS**。
- 接入：`batch_run.py` 新增 `disable` 用例（runner="disable"）；`vibe.py` 新增 `disable` 路由（关键字“禁用”）。

## 3. 编码坑（重要）

官方示例派生的 donor VI（如 `Diagram Disable Structure.vi`）`textEncoding=mac_roman`，
**无法写入新增中文**（骨架的中文是“mojibake 往返”存法）。→ 模板法生成此类 VI 时**控件名保持 ASCII**
（X/Y/结果），验证用派生 VBS（`verify_disable.vbs`，由 `verify_expr.vbs` 改控件名而来）。
若需中文控件名，应改走“克隆子树进骨架（骨架编码可用中文）”路线（同 case_gen）。

## 4. 回归与冒烟（证据）

| 项 | 结果 | 证据 |
|---|---|---|
| 全量回归 | ✅ **18/18**（新增 disable 用例） | `verify\batch_20261011_102654.{json,md}` |
| vibe 冒烟 | ✅ **10/10**（新增 disable 路由） | `verify\vibe_smoke_20261011_103242.{json,md}` |
| 宿主 | LabVIEW 2025（COM 25.1f0） | `gen\scripts\tmp\probe_version.vbs` |

> 注：首轮全量出现 1 次 `math_exp` 瞬时 COM RPC 失败（GEN/RDX/UID 均 OK，单跑即 PASS），
> 属已知“坏结构致 COM 短暂假死”现象；复跑 18/18 全绿。

## 5. 产物

- `gen\scripts\structure_kit.py`、`scan\structure_inventory.json`
- `gen\scripts\disable_gen.py`、`gen\scripts\verify_disable.vbs`
- `gen\tmp\seq_probe\{flatseq,disable,feedback}\`（官方结构 donor 提取）
- `batch_run.py`（+disable）、`vibe.py`（+disable 路由）

## 6. 下一步（S1 续）

- **Flat Sequence**：等用户手工模板 `gen\templates\flatseq_template.vi`（2 帧：帧1 输入A+输入B→隧道；帧2 隧道×2→结果）→ 照 `array_gen` 模板法写 `seq_gen.py`。
- **Stacked Sequence**、**Feedback Node**：找/建 donor 后同法。
- S2 Timed Loop/Timed Sequence：先做 `timeLoop` 克隆静态可行性实验。
- S3 Event Structure（Timeout 帧可自治版）；S4 结构嵌套。

---

# T14 报告：结构侦察补充（S1c 序列/反馈节点 + S2 时间结构可行性）

日期：2026-10-11　状态：**侦察完成（无代码破坏）；S1 Flat/Stacked 待用户模板；S2 时间结构可行性=正**

## 1. Stacked Sequence = `flatSequence`

- 官方 `VI Scripting ... Stacked Sequence Structure.vi` 同样是**脚本演示**（无真实结构）。
- 结论：LabVIEW 的 **平铺序列与层叠序列共用 `flatSequence` 类**（仅显示方式不同）
  → **一个 `flatseq_template.vi` 即可覆盖 Flat + Stacked 两者**。

## 2. Feedback Node（donor 不宜直接模板化）

- donor `Feedback Node - Enable Terminal.vi` 的反馈节点类：`hiddenFBNode` +
  `initFeedback`/`leftFeedback`/`rightFeedback`(dco) + `conditionalFeedbackDCO` + `slaveFBInputNode`。
- 语义是"随机数比较（移位寄存器 vs 反馈节点）"演示，且 `mac_roman` 编码 → 不宜模板化。
  → 如需 Feedback Node 生成器，请另建最小模板（如：`输入A` → 反馈节点初值 0，循环累加 → `结果`）。

## 3. S2 时间结构可行性实验（Timed Loop）

- donor：`Timed Loop Mode.vi`（含 `timeLoop` + `flatSequence`），依赖 `vi.lib`（13 处 vilib + 2 LIvi）。
- **实测**：重建 `rc=0`，**COM 加载（规范化）= OK** → 通道 A **可加载含 `timeLoop` 的 VI**（可行性=正）。
- 后续：Timed Loop 生成器可基于该 donor 克隆（需处理 vi.lib 引用与定时端子 `lTiming`）。

## 4. 工具箱更新

- `structure_kit.py`：`STRUCT_CLASSES` 增补真实类名（`commentNode`/`timeLoop`/`flatSequence`/
  `conditionalFeedbackDCO/leftFeedback/rightFeedback/...`）；donor 登记扩到 **10 个**。
- 刷新 `scan\structure_inventory.json`（10 donor 全 OK）。

## 5. 待用户动作（阻塞 S1）

建 `gen\templates\flatseq_template.vi`（Flat Sequence，2 帧；控件 `输入A`/`输入B`/`结果`；结果=(A+B)×2）。
建好后即可照 `array_gen` 模板法写 `seq_gen.py`（覆盖 Flat + Stacked）。

---

# T15 报告：P1 数组扩展（Multiply Array Elements）—— 达成；Array 原语族清单

日期：2026-10-11　状态：**P1.1 首个新数组运算闭环达成；回归 19/19；冒烟 11/11**

## 1. Array 原语族（resID 190x，与 Add Array Elements 同族同克隆框架）

查 `scan\catalog_*.json` + `scan\blocks\190*`，得内置数组原语：

| key | 语义 | 端子 |
|---|---|---|
| `1903_210` | **Add Array Elements**（已用） | Array→Num |
| **`1904_211`** | **Multiply Array Elements** ✅ 已验证 | Array→Num（多态 Int/Float） |
| **`1907_203`** | **Array Max & Min**（已定位，未接通） | Array→max/maxIdx/min/minIdx（4 出） |
| `1900_207`/`1902_209` | Array Subset 类 | Array→SubArray |
| `1901_208` | Search 1D Array | Array→index |
| `1906_214` | Insert Into Array | Array+idx→Array |
| `1908_215` | Delete From Array | Array+idx→Array |
| `1909_204` | Replace Array Subset 类 | |

## 2. 生成机制（array_gen.py 扩展）

- `array_gen.py` 新增 `--key`：以 `array_sum_template` 为底，替换 BDHb 里的
  `<primResID>/<primIndex>` 即可换归约原语（Array→标量 端子结构不变）。
- **实测**：`1904_211` = 乘积 → `[1,2,3]=6`、`[2,3,4]=24`、`[5]=5` 全 PASS。

## 3. 接入

- `batch_run.py`：新增 `array_product` 用例（runner="array"，key=1904_211）。
- `vibe.py`：新增 `array_product` 路由（关键字 `乘积/连乘/相乘`），期望值自动按连乘计算。

## 4. 回归与冒烟（证据）

| 项 | 结果 | 证据 |
|---|---|---|
| 全量回归 | ✅ **19/19** | `verify\batch_20261011_133050.{json,md}` |
| vibe 冒烟 | ✅ **11/11** | `verify\vibe_smoke_20261011_133733.{json,md}` |

## 5. 产物

- `array_gen.py`（+`--key`）、`batch_run.py`（+array_product）、`vibe.py`（+array_product 路由）
- `out\array_product.vi`、`out\batch_array_product.vi`

## 6. 遗留（数组续）

- **Array Max & Min（1907_203）**：4 输出，现有单输出模板不适用 → 需一个"数组→max/min"
  的多输出模板（用户手工建 `gen\templates\array_maxmin_template.vi`），或改走节点克隆。
- Mean：可由 Add Array Elements ÷ Array Size 组合（待补 Array Size 原语）。

---

# T16 报告：数组 Max&Min 结论 + 回归稳健性（COM 自动重试）

日期：2026-10-11　状态：**P1b 结论=需模板；batch_run 增 COM 瞬时失败重试**

## 1. Array Max & Min（`1907_203`）——需模板（捷径证实不可行）

- `1907_203` 端子：parm0=Array 输入；parm1=max、parm2=maxIdx(I32)、parm3=min、parm4=minIdx(I32)（共 4 出）。
- **实验 A**：直接把模板原语换成 1907_203（保留 2 端子）→ 端子角色反了（1903 是 parm0=出/parm1=入；1907 是 parm0=入/parm1=max）→ VI broken。
- **实验 B**：修正端子角色（term158=出 parm1、term161=入 parm0）→ 仍 broken：
  LabVIEW 不接受"1907 只有 2 个端子"（缺 maxIdx/min/minIdx 与 `NumInt32` 类型）。
- 两次 broken 各引发一次 COM `RPC 失败`（坑 #9），均约 1 分钟自恢复。
- **结论**：Max&Min 必须用**匹配 4 输出的模板**（或在 block 里补全 5 端子并追加 `NumInt32` 类型槽）。
  → 规格已写入 `gen\templates\HOWTO_build_templates.md` §三（很简单：数组→Array Max & Min→max 指示器）。

## 2. batch_run 稳健性

- `run_case` 生成阶段新增**失败重试**（疑似 COM 瞬时失败时，等 60s 重试）。
- 新增 CLI：`--gen-retries N`（默认 1；`0` 关闭）。
- 实测：`list`（19 用例）+ 单例快速回归正常。

## 3. 现状

- 回归基线：**19/19**（`batch_20261011_133050`）；vibe 冒烟 11/11。
- 阻塞项：`flatseq_template.vi`（S1b）、`array_maxmin_template.vi`（P1b，可选）。
- 已移除：Timed Loop（用户不熟，搁置）。

---

# T17 报告：Array Max & Min（P1b）程序化攻坚 —— 4 输出 prim 打通；新增控件命名受阻

日期：2026-10-11　状态：**prim/类型/连线打通（VI 可加载运行，最大值正确）；新增控件命名=管线缺口 → 转手工模板**

## 1. 达成

- 新增 `gen\scripts\maxmin_gen.py`（实验性）：以 `array_sum_template` 为底，
  换 prim 为 **`1907_203`（1 入 Array + 4 出：max F64 / maxIdx I32 / min F64 / minIdx I32）**，
  新增类型槽 + 3 个指示器 + 4 条信号。
- 实测：`out\array_maxmin.vi` **可加载、可运行**，`最大值` 正确（[1,5,3]→5、[2,3,4]→4、[7]→7、[-2,-8]→-2）。

## 2. 破译的关键机制（本轮）

1. **类型编号链**：`heap TypeID n → Consolidated TypeID n+2 → TopLevel Index → FlatTypeID`；
   BDHb/FPHb 的 `typeDesc` 用 **heap TypeID**；控件名（VI Server 名）在 **FlatTypeID 的 Label**。
2. **克隆指示器时，`ddo` 的 `typeDesc` 必须与控件类型一致**（I32 指示器的 ddo 不能留 F64）——
   这是"VI broken → COM 假死"的根因之一，改为把克隆块里**所有 typeDesc** 都设为目标 heap 后**加载成功**。
3. **prim 五端子块须对齐 donor**（`shortCount=4`、带 `clumpNum`；输出外围 `objFlags=4097`+dco `objFlags=1`，
   输入 `objFlags=36864`）——手写值不对会 broken。
4. **StdNum 的 `-inf (0xFFF...)` 文本**需规范化（同 `array_gen`）。
5. **信号在线表**：本模板信号用 `0308...`（非骨架的 `0208`）。

## 3. 阻塞点（管线缺口，非本次引入）

- 程序化**新增**的控件**无法设置 VI Server 名**：`GetControlValue("最大索引")` → `5005 未找到`。
- 交叉验证：既有 `templates\t5_custom3.vi`（`skeleton_gen` 新增的 `输入C`）**同样 5005**；
  仅**重命名**既有控件（温度/湿度/露点、数值→最大值）有效。
- 即：T5 只验证过"重命名"，**"新增控件的命名"从未打通**（读数/自动化调用的最后一公里）。

## 4. 路线调整

- `array_maxmin_template.vi` 改为**用户手工**建（4 输出：最大值/最大索引/最小值/最小索引）——规格见
  `gen\templates\HOWTO_build_templates.md` §三。
- `maxmin_gen.py` 保留作机制记录（待模板到位后改回**模板法**）。
- **副产品**：找到一条通用"泛型新增控件"的后续课题——让管线的自动加控件能带名（收益覆盖 P3 簇/枚举、多输出节点）。

## 5. 证据

- `out\array_maxmin.vi`（可加载运行，最大值正确）
- `gen\scripts\maxmin_gen.py`、`gen\scripts\verify_maxmin.vbs`
- 探针：`gen\scripts\tmp\probe_ctrl.vbs`

---

# T18 报告：Array Max & Min（模板法）—— 验收达成（值 + 索引 4 输出）

日期：2026-10-11　状态：**完成（模板法；回归 20/20；冒烟 12/12）**

## 1. 达成

- 用户手工模板 `gen\templates\array_maxmin_template.vi`：`数组 → Array Max & Min(1907_203) → 最大值/最大索引/最小值/最小索引`。
- `maxmin_gen.py` 改为**模板法**（拷贝模板 → 改内部名 → StdNum 规范化 → 重建 → 规范化）。
- **实测**：[1,5,3]→5|1|1|0；[2,3,4]→4|2|2|0；[7]→7|0|7|0；[-2,-8]→-2|0|-8|1 **全 PASS**。

## 2. 接入

- `batch_run.py`：新增 `array_maxmin` 用例（runner="maxmin"，用 `verify_maxmin.vbs` 读 4 路）。
- `vibe.py`：新增 `maxmin` 路由（关键字 `最值/最大/最小`），期望值自动算 max/最大索引/min/最小索引。

## 3. 回归与冒烟（证据）

| 项 | 结果 | 证据 |
|---|---|---|
| 全量回归 | ✅ **20/20**（新增 array_maxmin） | `verify\batch_20261011_154018.{json,md}` |
| vibe 冒烟 | ✅ **12/12**（新增 maxmin 路由） | `verify\vibe_smoke_20261011_154722.{json,md}` |

## 4. 说明

- 程序化"自动新增控件命名"缺口（T17）未阻塞本功能——模板法绕开它（用户建模板时 LabVIEW 自动命名）。
- 该缺口仍列为后续课题（打通后覆盖多输出节点 / P3 簇枚举）。

## 5. 产物

- `templates\array_maxmin_template.vi`、`extract\array_maxmin_template\`
- `scripts\maxmin_gen.py`（模板法）、`scripts\verify_maxmin.vbs`
- `out\array_maxmin.vi`、`out\batch_array_maxmin.vi`
- `batch_run.py`（+array_maxmin）、`vibe.py`（+maxmin 路由）

---

# T19 报告：参考工程"文件处理"逆向（只读）+ 文件能力方案

日期：2026-10-11　状态：**逆向完成；采用"参数化模板法"；待用户建 2 个文件模板**

## 1. 逆向对象（只复制、未改动原文件）

- 参考：`F:\LAB自动化\转台的综合控制——重庆\找波长.vi`（+ `寻找目标波长.vi`、`数据初步采集\数据初步存储.vi`）。
- 操作：`Copy-Item` 到 `gen\tmp\file_probe\*_copy.vi`（ASCII 名）后 pylabview 提取分析；**原文件零改动**。
- 数据样例 `数据存储\Angleone_30 - 副本.SSM` = **TAB 分隔文本**（3 列 × 26 行，`\t`+`\r\n`）。

## 2. 关键发现

- 文件处理通过 **`polyIUse`（多态子 VI 调用）** 调用 **`vi.lib\Utility\file.llb`**：
  - **`Write Delimited Spreadsheet (DBL).vi`**（3 处）
  - **`Read Delimited Spreadsheet (DBL).vi`**（3 处）
  - （`iUse` 里没有；`polyIUse` 才是多态调用类。）
- 调用出现在 `select`/`flatSequence`/`whileLoop` 内部（条件/帧/循环触发）。
- 未见 Open/Create/Replace 或 Delete → **"重置"= 以 Replace 覆盖写（append?=F）**。
- 官方 tab 示例反而用**底层 file 原语**，不宜直接当模板。

## 3. 方案（用户选定：先走模板）

- **参数化模板法**（降低"模板锁死逻辑"的局限）：把可变项做成输入控件。
- 规格见 `gen\templates\HOWTO_build_templates.md` §四：
  - `file_write_template.vi`：`数据`(2D数组)/`文件路径`(Path)/`追加`(Bool)/`转置`(Bool) → Write Delimited Spreadsheet。
  - `file_read_template.vi`：`文件路径`(Path) → Read Delimited Spreadsheet → `数据`(2D数组)。
- 脚手架：`gen\scripts\file_gen.py`（模板法，write/read）。
- 分隔符固定 TAB（与 .SSM 一致）；要逗号属后续 Route B。

## 4. 产物

- `gen\tmp\file_probe\{zhaobochang_copy,xunzhao_copy,shuju_chucun_copy}\`（副本提取）
- `gen\tmp\file_probe\ex_{Write,Read}_Tab-Delimited_File\`（官方示例提取，对照）
- `gen\scripts\file_gen.py`、`gen\templates\HOWTO_build_templates.md` §四

---

# T20 报告：破解"程序化新增控件无法命名"（关键突破）

日期：2026-10-11　状态：**已解决（数值控件）；已修复 skeleton_gen；回归未受影响**

## 1. 问题
此前 `skeleton_gen` 新增的控件（如 `输入C`）`GetControlValue` 报 **5005 找不到**（数组最值 4 输出也因此受阻）。

## 2. 受控实验定位**名来源**
在 `skeleton_io` 上做两个变体：
- **只改可见标题**（输入A→AA）：原名 `输入A` 仍有效，`AA` 找不到 → **标题不是名**。
- **只改 main.xml 的 FlatTypeID Label**（输入A→BB）：`BB` 找到、`输入A` 失效 → **VI Server 名 = FlatTypeID 的 Label**（印证 T5）。

## 3. 根因
原骨架中**每个控件 = 2 个 heap（fPDCO 一个、ddo 一个）→ 同一 FlatTypeID（Label=控件名）**。
`skeleton_gen` 新增控件时**只加了 fPDCO 一个 heap**，ddo 的 typeDesc 仍指向**别的控件的 FT** → 类型"分裂"，LabVIEW 不认这个新控件名。

## 4. 修复
`skeleton_gen.py`：每个新增控件分配 **两个 heap**（fPDCO + ddo），两个 **TopLevel 行都映射到同一个新 FlatTypeID**（Label=控件名），`TypeDescSlice.Count += 2`。
- 实验 `exp_add`（新增 `新增X`）→ `新增X/输入A/输入B/结果` **全部 err=0**。
- `skeleton_gen build --rename ... --add-num 输入C` → **温度/湿度/露点/输入C 全部可命名**，`OPEN_OK`。
- 回归：`prim_add` PASS；旧 `t5_custom3.vi`（老产物）仍不可命名（未重生成，符合预期）。

## 5. 意义（解锁）
- **多输出节点**（如 Array Max&Min 4 输出）可程序化新增命名指示器；
- **多控件模板**（文件处理的 数据/路径/追加/转置）可程序化生成；
- 为 **簇/枚举**（P3）铺路。

## 6. 遗留
- 当前 `skeleton_gen` 仍只克隆 **数值输入控件**（输入A）的形状。要程序化新增 **Path / 数组 / 布尔 / 簇** 控件，需从对应 donor 控件克隆（如 `找波长.vi` 提取里有 Path 控件、`array_sum_template` 有数组控件）。这是"文件模板/簇枚举程序化"的下一步。

## 7. 证据/脚本
- `gen\tmp\exp_name.py`（名来源实验）、`gen\tmp\exp_add.py`（两 heap 修正验证）、`gen\tmp\ft_chain.py`
- `gen\scripts\skeleton_gen.py`（已修复）

---

# T21 报告：输出任意路径 + 通用 VI 编辑（连线改写）—— 达成

日期：2026-10-18　状态：**完成（实测）**

## 1. 输出不再限定 gen\out
- `vibe.py run` 新增 **`--out <路径>`**：生成后另存到任意目录。
- 实测：`--out C:\...\Temp\opencode\vibe_out_test.vi` → 生成成功（4760B），`VIBE_VERDICT=PASS`。
- 说明：生成的独立 VI 复制到任意路径都可打开；若含相对子 VI，需一并复制子 VI。

## 2. 通用 VI 编辑工具 `vi_edit.py`（连线改写）
做法与生成器一致：**提取 VI → 改 BDHb XML → 重建 → LabVIEW 规范化/加载验证**。
**不改源文件**：默认输出到 `gen\edit\<名>_edited.vi`（可 `--out` 指定）。

命令：
- `dump --vi <VI>`：列出前面板控件名/uid + 框图端子（term/fPTerm 的 uid/类型/owner）+ 信号(连线)。
- `wire --vi <VI> --from <端子uid> --to <端子uid> [--remove-signal <sigUid,...>] [--out <VI>]`
- `unwire --vi <VI> --signal <sigUid>`
- `move --vi <VI> --out <目标>`（仅重建/另存）

### 关键机制（本轮踩坑）
- **分支必须"一条信号多端点"**：同源扇出不能建两条共用源的信号；应把目标端子**追加到已有信号的 termList**（elements+1）。
- **分支的 `compressedWireTable` 必须用"黄金路径"** `07000800000500032B363D468640`（`0208` 只适用 2 点，会 broken）。

### 实测
- 对 `batch_prim_add.vi`（输入A+输入B→结果）执行：删 `输入B→in2`(sig213)，把 `输入A` 追加到 in2 的信号（分支）。
- 重建+加载 **OK**；运行 `A=3,B=5 → 结果=6`（= A+A），**证明连线改写生效**。

## 3. 产物
- `gen\scripts\vi_edit.py`
- `gen\edit\rewire_final.vi`（改写结果，非源文件）
- `vibe.py`（+`--out`）

## 4. 能力边界（诚实）
- 支持：在**已有端子上加/改/拆连线**、分支、另存；对数值/布尔等常规类型最稳。
- 暂不做：新增节点/控件、跨类型重连（需类型槽/控件三件套，部分已具备但未接到编辑器）；对含类/引用/XNode 的复杂 VI 风险较高。
- 纪律：先 `dump` 看清端子 uid/类型再改；改完必「重建+加载」验证；源文件只读。

---

# T22 报告：VI 编辑器新增"加节点并接线"（add-prim）—— 达成

日期：2026-10-18　状态：**完成（实测）**

## 1. 能力
`vi_edit.py add-prim`：在**任意 VI** 的框图里**插入一个原语节点**并把它的端子接到**已有端子**上。
- 复用伙伴端子的**类型**（fPTerm 经 FPHb 的 fPDCO 解析；prim 端子取其 dco 的 TypeID）。
- 接线**分支感知**（同源扇出自动追加到已有信号 + 黄金路径线表）。
- 只读源 VI，输出到新文件（默认 `gen\edit\<名>_addprim.vi`）。

## 2. 实测
- 对 `batch_prim_add.vi`（输入A+输入B→结果）：
  - 删 `Add.out→结果`(sig214)；
  - 新增 Add：`in1←旧Add.out(206)`、`in2←输入A(62)`（分支）、`out→结果(203)`；
- **重建+加载 OK**；运行 `A=3,B=5 → 11`（=(A+B)+A）。

## 3. 踩坑修正
`_term_type` 初版会命中"引用元素"（只有 `uid` 无 `dco` 的列表项）而返回 None → 改为**跳过无 dco 的引用元素**，并对 fPTerm 经 `FPHb.fPDCO` 解析类型。

## 4. 产物
- `gen\scripts\vi_edit.py`（dump / wire / unwire / move / **add-prim**）
- `gen\edit\rewire_final.vi`（重连证据，A+A=6）
- `gen\edit\addprim_final.vi`（加节点证据，(A+B)+A=11）

## 5. 边界
- 支持：已有端子上加/改/拆连线、分支、**加原语节点并接线**、另存任意路径。
- 暂不支持：加**控件**（控件三件套已有但未接编辑器）、删除节点、簇/类等复杂类型节点的自动类型匹配。

---

# T23 报告：多输入复杂表达式生成（4 输入）—— 达成

日期：2026-10-18　状态：**完成（实测）；回归 21/21**

## 1. 目标
从"只有 A、B 两个输入"扩到**多输入 + 更复杂网络**，产出比之前更复杂的 VI。

## 2. 实现
1. **4 输入骨架**：用修好(T20)的 `skeleton_gen` 生成 `skeleton4`（输入A/B/C/D + 结果），
   `fp_terms.json`：IN_A=62, IN_B=89, RESULT=203, IN_C=223, IN_D=226（OPEN_OK，5 控件均可命名）。
2. **flow_gen 多变量**：
   - `NetBuilder(vars)` 支持任意变量集；变量→`IN_<var>`；
   - `ExprParser` 接受变量集内的任意记号；
   - `run_expr(..., vars, skeleton, fp_terms, vals)`；
   - 新增 `verify_multi.vbs`（设 `输入<var>`、运行、读 `结果`）。
3. **prim_gen 关键修复**：新类型槽起点由写死 `7` 改为 **骨架实际 `TypeDescSlice.Count + 1`**。
   （否则在已有额外槽的骨架如 skeleton4 上会**槽位冲突**，导致新增控件名失效、值设不进。）

## 3. 实测
| 表达式 | 输入 | 结果 |
|---|---|---|
| `sqrt(A*A+B*B)+C*D` | 3,4,2,5 | **15** PASS |
| `(A+B)*(C-D)+max(A,C)` | 5,3,4,1 | **29** PASS |
| batch `flow_multi4`（两向量 15/20） | — | **PASS** |

- 全量回归 **21/21 全绿**：`verify\batch_20261018_170632.json`。
- 旧用例未回退（skeleton_io Count=6 → 新槽仍从 7 起，行为不变）。

## 4. CLI 用法
```powershell
python gen\scripts\flow_gen.py expr --expr "sqrt(A*A+B*B)+C*D" --name complex4 `
  --vars "A,B,C,D" --vals "3,4,2,5" `
  --skeleton <...>\gen\extract\skeleton4 --fp <...>\gen\extract\skeleton4\fp_terms.json --expect 15
```

## 5. 意义
- 生成的 VI 从"2 输入"升到"**4 输入 + 十几节点 DAG**"；可继续扩到更多输入/更复杂函数组合。
- `prim_gen` 现可安全地在**自定义骨架**（含额外控件/类型槽）上生成 —— 这是"更复杂 VI"的基础设施。

## 6. 产物
- `gen\templates\skeleton4.vi`、`gen\extract\skeleton4\`（含 fp_terms）
- `gen\scripts\flow_gen.py`（多变量）、`gen\scripts\verify_multi.vbs`
- `gen\out\complex4.vi`、`complex4b.vi`、`batch_flow_multi4.vi`
- `gen\scripts\batch_run.py`（+flow_multi4，runner=multi）

---

# T24 报告：结构嵌套（For 里套 Case）—— 达成

日期：2026-10-18　状态：**完成（实测）；回归 22/22**

## 1. 目标
在 For 循环帧内嵌套一个布尔 Case（选择器 `i < 2`），真分支常量 1、假分支常量 2，
用移位寄存器累加，产出 `结果 = min(N,2) + max(N-2,0)*2`。

## 2. 实现（路线 A：嵌套模板法）
1. **模板**：`gen\templates\nested_for_case_template.vi`（用户手工搭建，本管线仅做一处修复：
   补顶层信号 **右移位寄存器 → 结果**；左 SR 初值未接，LabVIEW 默认 0，运行合法）。
2. **静态核对** `nest_check.py`：提取 → 输出 FP 控件/端子、结构层级（For/Case）、
   每帧 zPlane/nodeList/signal、移位寄存器 dco、未接线端子，落盘
   `gen\verify\<tag>_nest_check.json`。
3. **模板修复** `nest_fix.py`：基于用户 VI 提取 → 改 BDHb（补结果信号）→ 重建 → 规范化 → 落模板。
4. **生成器** `nest_gen.py`（模板克隆法）：提取模板 → 改 `Section 0 Name` → 重建 → 规范化；
   `run_vec` 复用 `verify_multi.vbs`（设 `输入N`、读 `结果`）。
5. **接入回归**：`batch_run.py` 新增 `nest_for_case`（runner=`nest`，5 个向量）。

## 3. 实测
| N | 0 | 1 | 2 | 5 | 10 |
|---|---|---|---|---|---|
| 结果 | 0 | 1 | 2 | 8 | 18 |
| 判定 | PASS | PASS | PASS | PASS | PASS |

- 单用例：`BATCH_RESULT=1/1`（GEN/RDX/UID/RUN 全 True）
- 全量回归：**22/22 全绿**（`gen\verify\batch_20261018_181300.json`）
- 嵌套结构核对：`forLoop#141` 的帧内 `select#230`（2 帧、selTun#499、帧内常量 1/2 各接隧道内层）。

## 4. 踩坑（重要）
1. **Less 原语的 in1/in2 不能按界面 x/y 直觉判断**：本次用户模板为
   `常量2 → in1(341)`、`i → in2(344)`，实测就是 `i < 2`；我按 x/y 直觉交换后得到
   0,2,4,8,13（错误），恢复原接线后得到 0,1,2,8,18。**以运行向量为准，不靠端口号猜语义。**
2. 移位寄存器初值悬空 → LabVIEW 用类型默认值 0，可正常加载/运行（不必强行加常量）。
3. `nest_check` 的“未接线端子”需结合语义看：`162`(N 隧道内层)、`325/326`(Case 帧内选择器)、
   `492`(SR 初值) 属合法悬空。
4. `cscript` 里 `GetVIReference` 的路径按 LabVIEW 进程 cwd 解析，**必须传绝对路径**。

## 5. 产物
- `gen\templates\nested_for_case_template.vi`
- `gen\scripts\nest_check.py`、`nest_fix.py`、`nest_gen.py`
- `gen\out\batch_nest_for_case.vi`
- `gen\scripts\batch_run.py`（+nest_for_case，runner=nest）

---

# T25 报告：嵌套参数化 + 子 VI（写/接）—— 达成

日期：2026-10-20　状态：**完成（实测）；回归 24/24**

## 1. 任务 A：`nest_gen` 参数化
- 新增 `--cond k`（`i<k`）、`--true v`、`--false v`；直接改写模板 BDHb 中三个 `bDConstDCO` 的
  `ConstValue`（I32，4 字节大端）：阈值 `#350`、真分支 `#411`、假分支 `#439`。
- 期望公式：`min(N,k)*true + max(N-k,0)*false`（`nest_gen.expected`）。
- `run` 可自动按参数算期望。
- 实测：
  - `k=2,1,2`：N=0,1,2,5,10 → **0,1,2,8,18**；
  - `k=3,true=5,false=-1`：N=0,2,3,5,10 → **0,10,15,13,8**；
  - 边界：`k=10`（全真）、`k=-1`（全假）、负数常量均 PASS。
- **坑**：`cond=0` 时 pylabview 重建出的 VI 在 LabVIEW 里损坏（保存 `0x2`）；因 `i>=0`，
  `i<0` 与 `i<-1` 等价，内部把 `0` 归一为 `-1` 规避（日志提示）。
- 回归新增 `nest_param`（runner=nest）。

## 2. 任务 B：子 VI 写/接（模板法）
### 2.1 结论
文件级“设置连接器”不可行：手工改 `CONP/CPC2/conPane/conNum` 后 pylabview 能重建，
但 LabVIEW 打开即无法保存（`0x2`/RPC 失败）；用现成 4 端子 VI 改 3 端子同样失败。
`VI.ConnectorPane` 在本机 LabVIEW 2025 不可用（438）。→ 采用**模板法**。

### 2.2 模板（用户建）
`gen\templates\sub_add_template.vi`：`输入A + 输入B → 结果`；
连接器 3 端子（`Pattern=0x10`、`conId=4802`），端子顺序 **0=结果(输出)、1=输入B、2=输入A**。
核对：`conPane.cons=[164,124,72]`，`conNum` 与端子一致；运行 3+5=8、7+2=9。

### 2.3 `call_gen.py`（接子 VI）
- 复制 callee 到 `gen/out/<name>_callee.vi`（与顶层同目录，相对链接）。
- `type_import` 从 callee 的 CONP 导入 3 端子类型。
- 克隆 3 端子 iUse donor（`gen\scan\refs\iuse3`，来自 `Trim Whitespace` 调用节点，uid=922）。
- VIVI 构造 / IUVI 改写为相对链接（`TpVal=1` + 空串 + 文件名）；`LinkOffsetList` 指向新调用节点。
- 接线：`输入A → 端子2`、`输入B → 端子1`、`端子0 → 结果`。

### 2.4 实测
| 顶层 | 输入 | 结果 |
|---|---|---|
| `call_add.vi` / `batch_subvi_call3.vi` | 3+5 | 8 PASS |
| 同上 | 7+2 | 9 PASS |
| 同上 | 0+0 | 0 PASS |

- 回归新增 `subvi_call3`（GEN/RDX/UID/RUN 全 True）。
- **全量回归 24/24 全绿**：`gen\verify\batch_20261020_223102.json`。

## 3. 踩坑
1. 新建/生成的 VI **连接器默认为空**（CONP 12×Void、conPane.cons 空），不能直接当子 VI。
2. 手改连接器三件套（CONP/CPC2/conPane+conNum+conId）**不可靠** → 放弃，保留 `conn_gen.py` 作实验记录。
3. 骨架的“结果”控件类型槽曾指向 Function（历史缺陷），连接器绑定时会更易 broken；模板法绕开。
4. donor（`Trim Whitespace`）只有 IUVI、无 VIVI → 需按结构新建 VIVI。
5. LabVIEW COM 在坏 VI 后会短暂假死，需等待恢复再继续。

## 4. 产物
- `nest_gen.py`（参数化）、`call_gen.py`
- `gen\scan\refs\iuse3\`（3 端子 iUse donor）
- `gen\templates\sub_add_template.vi`
- `gen\out\call_add.vi`、`batch_subvi_call3.vi`（+ `_callee.vi`）
- `batch_run.py`（+nest_param、subvi_call3）

---

# T26 报告：vi.lib 调用 / 文件读写（polyIUse 遗留）—— 达成（部分）

日期：2026-10-21　状态：**vi.lib 1 端子 + 文件读写完成（实测）；polyIUse 未通；回归 27/27**

## 1. vi.lib 调用（`<vilib>` 链接）
- `subvi_gen` 扩展：`link_mode="vilib"` + `vilib_path`（`<vilib>/Utility/...`）、`mode="out"`（无输入）。
- donor：`gen\scan\refs\iuse1`（`Application Directory` 1 端子 iUse）。
- callee：`vi.lib\Utility\High Resolution Relative Seconds.vi`（Pattern `0x0`，单端子 DBL 输出）。
- 实测 `call_seconds.vi`：连续两次运行返回 **1467.28 → 1467.50**（递增秒），链接/类型导入/运行均 OK。
- 回归新增 `subvi_vilib`（runner=vilib，断言 RUN_OK 且数值>0）。

## 2. 文件读写（模板法）
- 模板：`file_write_template.vi`（`数据` 2D + `文件路径` + `追加` → Write Delimited Spreadsheet (DBL)）；
  `file_read_template.vi`（`路径` → Read Delimited Spreadsheet (DBL) → `数据`）。
- `file_gen.py`：模板克隆 + 改名（`路径`→`文件路径`）+ 修复 + 重建 + 规范化。
- **写**：`file_write.vi` 写 `1,2,3/4,5,6` → 文件内容 `1.000<TAB>2.000<TAB>3.000` 两行；Python 逐值比对 PASS。
- **读**：预写 TAB 文件 → `file_read.vi` 读回 `((1.0,2.0,3.0),(4.0,5.0,6.0))` PASS。
- 回归新增 `file_write` / `file_read`（runner=file_write/file_read）。

## 3. 踩坑（重要）
1. **VBS 无法索引 2D SafeArray**：`r(0,0)` 报 `ERR13`（1D 可）。改用 **Python COM** 运行并读回 tuple。
2. `win32com` 的 `EnsureDispatch` 生成旧类型库（无 `GetVIReference`）；用 `dynamic.Dispatch` + `_oleobj_.Invoke(dispid, ...)` 调 `Run`。
3. 用户模板里误放了“非数组→字符串”节点（输出 Boolean、输入 Path/String），类型冲突导致 VI broken；`file_gen._repair_read` 删除该链（prim 834 + 信号 890/722）并恢复 `polyIUse→数据`。
4. `polyIUse`：16 端子克隆、`<vilib>` 链接、类型导入、规范化均 OK，但运行 **6503**；`connectorTM` 指向 `(DBL)` 连接器或 `PolyVI` 都 broken。**遗留**。

## 4. 产物
- `subvi_gen.py`（vilib/out/poly 框架）、`call_gen.py`（`--vilib`）
- `gen\scan\refs\iuse1`（1 端子 iUse donor）
- `file_gen.py`（写盘/读回/Python COM）、`verify_file_write.vbs`
- `gen\templates\file_write_template.vi`、`file_read_template.vi`
- `gen\out\call_seconds.vi`、`file_write.vi`、`file_read.vi`
- `batch_run.py`（+subvi_vilib、file_write、file_read）
