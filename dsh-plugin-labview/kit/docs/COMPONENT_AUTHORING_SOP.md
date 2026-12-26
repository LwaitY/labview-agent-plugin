# 组件制作 SOP：从 0 到 `verified=true`（v0，M4-a 前置）

> 依据：`docs\COMPONENTS_SPEC.md`（§3 registry schema、§4 P0/P1 清单、§5.3 四级门禁）、`docs\review\IR_result.md`（连接器实测）、`docs\skills\labview-vi-heap\references\connector-conpane.md`（CONP/conPane 机制）。
>
> **诚实边界**：S1–S3 需要 LabVIEW GUI/COM，S8–S9（L2/L3）需要真机；**编写本文档时 LabVIEW 未启动、被禁止跑 COM**，故标 `[未执行]` 的步骤只给判据不给"已通过"结论。离线步骤（S4/S5/S6/S7）在本机有同类命令的实跑记录。

## 0. 一页速览

| 步 | 做什么 | 产物 | 判失败依据 | 需要 LabVIEW |
|---|---|---|---|---|
| S1 | GUI 造 VI（单职责、error 贯穿） | `components\vi\<cat>\<cat>_<verb>.vi` | 保存失败 `0x2`；有 broken 箭头 | 是 |
| S2 | 控件命名 = 未来 VI Server 名；拖上连接器 | 端子表 | `vi_ir` 显示 `terminal_count==0` | 是（GUI） |
| S3 | 存到组件目录、文件名 ASCII | 稳定路径 | 路径含中文/空格 → cscript 断链 | 否 |
| S4 | `vi_ir.py` 回读接口 | `gen\tmp\ir\<id>.json` | 端子数/名称/方向/类型与 registry 不一致 | 否 |
| S5 | 写 `components\registry.json`（`verified:false`，bool） | registry 条目 | JSON 解析失败 / id 重复 / vi_path 不存在 / `verified` 非 bool | 否 |
| S5b | `vi_ir.py` 回填 `connector` 实测值（**D-009**，G2 场次） | `connector.pattern/con_id` | 仍留占位 `4x2x2x4` | 否 |
| S6 | L1 回提取 + uid 图 | 提取 XML + `悬空引用: 0` | `dangling != 0` 或 `duplicates != 0` | 否 |
| S7 | golden 快照 + 自检 | `gen\verify\golden\<id>.sha256` | 快照后 `GOLDEN_RESULT` 非全 PASS | 否 |
| S8 | L2 MassCompile | 无 broken | exit≠0 / 输出含 broken | **是** |
| S9 | L3 test bench 跑真实输入 | `RUN_OK` + 独立期望值 | 只 `OPEN_OK`、或期望值来自组件自己上次输出 | **是** |
| S10 | 置 `verified:true`（**D-007/D-010**：bool + `golden` 非空） | registry 一条可被生成器使用的组件 | `golden` 为空就置真 / 用等级对象 | 否 |

原则：**任一步失败就停在本步**，不要带着红旗往下跑——下游步骤会把"结构性错误"变成"假绿"。

## 1. 前置（缺一不可）

```powershell
$py = "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"
& $py D:\labviewAI\setup_check.py        # 期望末行 RESULT=PASS；有 FAIL 先修环境
cscript //Nologo D:\labviewAI\gen\scripts\probe_lv.vbs   # 期望 OK version=25.1f0（L2/L3 才需要）
```

- LabVIEW **2025 32 位** + `工具→选项→VI 服务器→启用 ActiveX`；不动用户自开的 LabVIEW 2023（`docs\BASELINES.md:62`）。
- 目录约定：VI 放 `components\vi\<category>\<category>_<verb>.vi`，README/tests 见 `docs\COMPONENTS_SPEC.md:18-31`。
- 命名：**文件名 ASCII**，`<category>_<verb>.vi`（如 `file_write_text.vi`）；FP 控件名就是未来 `SetControlValue` 用的名字，**必须与 registry 的 `terminals[].name` 逐字一致**（大小写/空格都算）。
- 当前 registry 事实：以 `components\registry.json` 为准（当前 19 条：P0 6 + P1 8 + wave-8 新增 5），**全部 `verified:false`**；`components\golden\`、`components\README.md` 尚未建（缺口见 §6）。

## 2. 九步流程

### S1 造 VI（GUI，最稳）

1. LabVIEW →「文件 → 新建 VI」；或复制 `D:\labviewAI\gen\templates\skeleton_io.vi` 起步（骨架有"输入A/输入B/结果"控件，改名即可）。
2. 一个组件只有一个职责：不弹对话框、不做用户交互、`error in` 在最左、`error out` 在最右贯穿（`docs\COMPONENTS_SPEC.md:102`）。
3. **不要**把组件存进 lvproj/lvlib（模板法的通用纪律：独立 `.vi`、不入工程库，`gen\templates\HOWTO_build_templates.md:7-8`）。
4. 判失败：保存报错、框图上 broken 箭头（`LabVIEW: 已损坏`）、文件名含中文。

### S2 端子命名与方向

1. 输入 = 控件，输出 = 指示器；按 registry 顺序摆放：数据输入 → `error in` → `error out`。
2. 把控件逐个**拖到右上连接器**（图案与 registry `connector` 一致，如 `4x2x2x4`）。**这一步不做，S4 就会看到 12 空槽**——`gen\out` 里 29/31 个生成 VI 就是这样"有前面板控件、没有连接器端子"的（`docs\BASELINES.md:56`、`IR_result.md:270-285`）。
3. 判失败：`vi_ir.py` 报 `conpane_no_assignments`（有槽位 0 端子）或 `no_conpane`（无连接器段）。
4. 不要试图用脚本/XML 造连接器：已证死（`docs\REPORT.md:1795-1797`、`docs\MASTER_PLAN_zh.md:77`）。
5. **登记"类型组合签名"而不只是端子数（D-014）**：连接器的 `Pattern`/`conId` 不是端子数的函数——3 端子既有 `(0x10, 4802)` 也有 `(0x19, 4803)`，1 槽 `(0x0, 4800)`、12 槽 `(0x78, 4815)`（`docs/review/VILIB_AUDIT_result.md` §3 M4）。因此本步骤的产物必须记下**每端子 Type + 方向的完整签名**以及"从哪个 GUI 模板成对复制"，写进 registry 的 `connector` 与 golden 证据；后续若要复用该连接器，只能从同签名的模板复制，**禁止按端子数查表**。

### S3 保存到组件目录

```text
D:\labviewAI\components\vi\<category>\<category>_<verb>.vi
```

判失败：路径含空格/中文（cscript、COM、VBS 都可能断）；同名覆盖用户已有 VI（先确认目录里没有同名文件）。

### S4 `vi_ir.py` 回读接口（离线，第一道真门禁）

```powershell
& $py -X utf8 D:\labviewAI\tools\vi_ir.py "D:\labviewAI\components\vi\file\file_write_text.vi" --json -o D:\labviewAI\gen\tmp\ir\file_write_text.json
```

判据（逐项对照 registry）：

- `status == "OK"`、`connector.terminal_count` 与 `terminals` 数量等于预期；
- `terminals[].name / direction / type` 与 registry 逐字一致（`direction` 是 `input`/`output`）；
- `degradations[]` 只允许 `vits_raw`（与端子无关，`IR_result.md:413`）；出现 `conpane_no_assignments`/`no_conpane`/`complex_conp_no_conpane` → 回 S2。

失败处置：`terminal_count==0` = 控件没接连接器；`no_conpane` = VI 没有连接器；`complex_conp_no_conpane` = CPC2 复杂形态，pylabview 不解析（`LVblock.py:1454`），需人工确认。

**一行版收货检查（D-020，推荐先跑它）**：`vi_ir` 只回读接口，收货还要比"端子对不对 + 采样 verified 没有 + golden 有没有"，用：

```powershell
& $py -X utf8 D:\labviewAI\tools\component_intake.py --id file.write_csv --vi D:\labviewAI\components\vi\file\file_write_csv.vi
```

判据：末行 `INTAKE=READY`（rc=0）才算 L1 收货通过；`BLOCKED`（rc=3）时按它打印的"下一步"逐条修（端子名/方向/类型 → `S2`；缺采样 → `tools\samples.py add`（D-016）；缺 golden → `--apply`）。它产出 `gen\tmp\intake\<id>\{INTAKE.md,intake.json,REGISTRY_PATCH.json}`，其中 `REGISTRY_PATCH.json` 是登记材料——**但 `verified` 仍只能按 S10 由 L2/L3 真机证据置 true（D-010）**。

### S5 写 `components\registry.json`

按 `docs\COMPONENTS_SPEC.md:35-70` 加一条，**先 `"verified": false`**（**D-007**：`verified` 是 bool，不许写成 `{"level":"L3"}` 之类的对象）；`golden` 先填 `null`，S7 快照后补路径。

**golden 用 `registry_patch.py` 写回（D-021，别手抄）**：`component_intake.py --apply` 只产出 golden **文件**（`gen\verify\golden\components\<id>.json`），registry 的 `golden` 字段由唯一写回入口改，避免手抄 JSON 抄错：

```powershell
& $py -X utf8 D:\labviewAI\tools\registry_patch.py apply --patch D:\labviewAI\gen\tmp\intake\<id>\REGISTRY_PATCH.json [--dry-run]
```

判据：末行 `REGISTRY_PATCH=APPLIED`（rc=0）或 `NOOP`（已相等）；`REFUSED_*`（rc=3）按 reason 修（端子漂移→回 S2/S4；golden 文件不存在→先 `component_intake.py --apply`）。它**只写 `golden`**，`verified` 永远留给真机证据（S8/S9 通过后才手改成 `true`）；写完会重新 `json.loads` 并逐字段比对其它组件，任何不符即拒写。

**S5b（G2 场次才做，D-009）**：`connector` 现在是**占位** `"4x2x2x4"`；用下面命令读实测值，把 `connector.pattern`（4 端子=`0x28`）、`con_id`（`4805`）、`slot_count`、`terminal_count` 回填（挂 `"connector_evidence": {"pattern":"0x28","con_id":4805,"source":"vi_ir.py"}`，**字段名待 Lead 定 schema** `[待验证]`）。没回填 = `place()` 门禁（**D-010**）判 `MISSING_RUNTIME`。

```powershell
& $py -X utf8 D:\labviewAI\tools\vi_ir.py "D:\labviewAI\components\vi\file\file_write_text.vi" --json -o D:\labviewAI\gen\tmp\ir\file_write_text.json
```

```powershell
& $py -X utf8 -c "import json;d=json.load(open(r'D:\labviewAI\components\registry.json',encoding='utf-8'));print('n=',len(d['components']));print([c['id'] for c in d['components']])"
```

判失败：JSON 解析异常（尾逗号/中文引号）、`id` 重复、`vi_path` 指向不存在的文件、`verified` 不是 bool、`golden` 既不是 `null` 也不是非空路径（`gen\scripts\components.py:244-249` 会直接报）。生成器只读 registry，**`verified:false` 的组件禁止被生成器使用**（`docs\COMPONENTS_SPEC.md:109`）。

### S6 L1 回提取 + uid 图（离线）

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
cd D:\labviewAI\lib\pylabview
& $py -X utf8 pylabview\readRSRC.py -i "D:\labviewAI\components\vi\file\file_write_text.vi" -x -m "$env:TEMP\ir\fwt\fwt.xml" -v
& $py -X utf8 D:\labviewAI\gen\scripts\uid_graph.py "$env:TEMP\ir\fwt\fwt_BDHb.xml" "$env:TEMP\ir\fwt\fwt_FPHb.xml"
```

判据：`main.xml`/`_BDHb.xml`/`_FPHb.xml` 齐套；`悬空引用: 0 | 重复定义 uid: 0`（`gen\scripts\uid_graph.py:75`）。
判失败：`ModuleNotFoundError: pylabview` = 没在 pylabview 根/PYTHONPATH 没设（`IR_FEASIBILITY.md:14`）；`dangling>0` = 引用断了，别往下走。

### S7 golden 快照（离线，防"改好了又改坏"）

```powershell
& $py -X utf8 D:\labviewAI\gen\scripts\golden.py snapshot --case file_write_text --dir "$env:TEMP\ir\fwt" --note "file.write_text v0"
& $py -X utf8 D:\labviewAI\gen\scripts\golden.py check --case file_write_text
```

判据：先 `GOLDEN_SNAPSHOT=n/n`（`golden.py:195`），再 `GOLDEN_RESULT=1/1 PASS`（`golden.py:228`）；快照落在 `gen\verify\golden\` 下、文件名 file_write_text.sha256（仓库现有 28 份同类快照；本文件**尚未生成**——组件 VI 还没造）。把该路径填进 registry 的 `golden`。

### S8 L2 MassCompile（需要 LabVIEW 在场）`[未执行]`

```powershell
& "C:\Program Files (x86)\National Instruments\Shared\LabVIEW CLI\LabVIEWCLI.exe" -Operation MassCompile -DirectoryName "D:\labviewAI\components\vi\file" -LogToConsole TRUE
```

判据：退出码 `0` 且输出**没有** `broken`/`Broken VI` 行（`docs\COMPONENTS_SPEC.md:106` 指定用 MassCompile）。
判失败：非 0 或出现 broken → 回 S1 打开 VI 修；**坏 VI 会让 COM 假死约 1 分钟**，别连续喂坏 VI。
弱兜底（不算 L2）：`cscript //Nologo D:\labviewAI\gen\scripts\open_vi.vbs <vi>` → `OPEN_OK` 只证明能加载（`docs\skills\labview-verify\SKILL.md` 一页速查）。

### S9 L3 test bench（真输入 → 断言输出）`[未执行]`

1. 首选 GUI 建 `components\tests\<id>_bench.vi`：调用组件、给常量输入、断言/指示输出，保存后跑：
   `cscript //Nologo D:\labviewAI\gen\scripts\run_vi.vbs <bench.vi>` → `RUN_OK`（不够，还要看值）。
2. 数值接口可直接用 `verify_multi.vbs <vi> <输出控件名> <输入名1> <值1> …`；**注意它用 `CDbl`，只支持数值**（`gen\scripts\verify_multi.vbs`）。
3. 字符串/Path/数组接口：抄 `gen\scripts\verify_file_write.vbs` 的写法（`SetControlValue` 直接传字符串/数组），按组件复制一份 `verify_<component>.vbs`（本任务未新建，属缺口）。
4. 期望值必须**外部独立**：文件内容用另一进程读回、仪器值来自已知设定；**禁止**用组件自己上次输出当期望（M1 教训：`gen\scripts\batch_run.py:72-77` 明令禁止回落 `t6c_baseline.json`）。
5. 判据（三条同时满足才算 L3）：`RUN_OK`、观测值 == 独立期望、失败路径也测一次（非法输入/缺文件 → `error out` 非 0）。

### S10 更新 `verified`（最后一步，别提前勾）

**D-007 的字段形态**（bool + 三个可选旁证字段，不要用等级对象）：

```json
"verified": true,
"verified_at": "2026-10-22",
"golden": "gen/verify/golden/file_write_text.sha256",
"evidence": ["docs/review/M4a_result.md#file.write_text", "gen/verify/verify_file_write_20261022.log"]
```

- **D-010 双门禁**：`verified is True` **且** `golden` 非空才允许 `place()`/`emit()` 实例化，否则 `MISSING_RUNTIME`；顺序=先 S7 快照 → 再 S8/S9 → 最后置真，`golden` 没填就置真 = 自欺。
- 只有 S4+S6+S7+S8+S9 全过才写 `true`；只到 L1/L2 就留 `false`，在 `evidence` 里记清到了哪一级。证据必须可复查（报告章节 + JSON/日志文件名），`[未执行]` 的步骤不得写成通过。
- 完成后：`registry.json` + `components\README.md` 各一行（README 尚未建，见 §6）。

### S0 更快的路：直接复制现成 vi.lib VI（D-031 / D-032，优先尝试）

> 现状：10 个组件的 `terminals` 已经是**真实 vi.lib donor 的形状**（`components\donor_map.json` 记录映射，
> `tools\registry_align.py` 负责写入）。所以"造组件 VI"多数时候不再是画一遍，而是**复制 + 收货**。

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
# 1) 这张表告诉你每个组件该复制谁、缺口是什么
& $py -X utf8 tools\registry_align.py
# 2) 复制 donor 当组件 VI（路径取自 registry 的 implementation.donor_vi）
& $py -X utf8 tools\component_intake.py --id file.write_csv \
    --vi "gen\templates\file_write_csv.vi"        # 先把 donor 复制到这里
# 3) 收货检查 → 通过后把 golden 安全写回 registry（D-020 / D-021）
& $py -X utf8 tools\registry_patch.py apply --patch gen\tmp\intake\file.write_csv\REGISTRY_PATCH.json
```

纪律：`verified` 仍只能由人置真（S10、D-010）；`registry_align` 只证明"端子与 donor 读数一致"，**不证明**组件可加载。

## 3. 完整样例：`file.write_text`

registry 现有条目（`components\registry.json`）：`id=file.write_text`、`connector="4x2x2x4"`、4 端子 `path(Path,in,required)` / `text(String,in,required)` / `error in(Error Cluster,in)` / `error out(Error Cluster,out)`、`verified=false`。

| 步 | 动作 | 期望/判据 | 本机现状 |
|---|---|---|---|
| S1 | GUI 新建 VI，放 `path`(Path 控件)、`text`(String 控件)、`error in`、`error out` | 无 broken | [未执行]（无 GUI） |
| S2 | 四个控件拖上连接器，图案 4×2×2×4 | S4 见 4 端子 | [未执行] |
| S3 | 存 `components\vi\file\file_write_text.vi` | 文件存在 | 目录尚未建（`components\vi\` 缺失） |
| S4 | `vi_ir.py ... --json -o gen\tmp\ir\file_write_text.json` | `terminal_count==4`、名称/方向一致、无降级 | [未执行]（无该 VI） |
| S5 | registry 加条目（已存在，确认字段一致） | JSON 可解析、条数与 `components\registry.json` 一致（当前 19）、`verified` 是 bool | ✅ 已验（19 条） |
| S5b | `vi_ir.py` 回填 `connector.pattern/con_id`（D-009） | 4 端子 → `pattern=0x28`、`con_id=4805`（R12 采样） | [未执行]（无该 VI） |
| S6 | `readRSRC -x` + `uid_graph` | `悬空引用: 0 | 重复定义 uid: 0` | [未执行] |
| S7 | `golden.py snapshot --case file_write_text --dir …` → `check` | `GOLDEN_SNAPSHOT=n/n`、`GOLDEN_RESULT=1/1 PASS` | [未执行] |
| S8 | LabVIEWCLI MassCompile `components\vi\file` | exit 0、无 broken | [未执行]（exe 存在已验） |
| S9 | 跑 bench：写 `path=gen\tmp\demo.txt, text=hello`，另进程读文件 | `RUN_OK` + 文件内容 == `hello` | [未执行] |
| S10 | `"verified": true` + `golden` 非空（D-007/D-010） | 证据可复查、golden 已填 | 未做（保持 false） |

## 4. 常见失败与处置

| 现象 | 根因 | 处置 |
|---|---|---|
| `vi_ir` 端子 0 但控件都在 | 控件没拖上连接器（12 空槽仍然存在） | 回 S2；这不是"连接器没建" |
| `SetControlValue(<名>)` 失败（`5005`/找不到） | 名字与 FlatTypeID Label 不一致（改可见标题无效） | 改 FlatTypeID `<Label>`（B §M2，`REPORT.md:1588`）；用 `vi_ir` 的 `terminals[].name` 校对 |
| L2 broken、但 `OPEN_OK` | 加载 ≠ 编译通过 | 以 MassCompile/broken 箭头为准，别用 `OPEN_OK` 交差 |
| 跑完 `RUN_OK` 但值不对 | 期望值自引用/归一化差异 | 换独立期望源；数值分隔符差异要写明（`5|1|1|0` vs `5,1,1,0`） |
| 连续多次失败后所有 COM 调用都超时 | 坏 VI 导致 COM 假死 ~1 分钟 | 停手 ≥60s，先做 S4/S6 静态校验 |
| GBK 控制台跑长流程 `UnicodeEncodeError` | 控制台 cp936 | 一律 `python -X utf8` |

## 5. 红线

- 不改用户原生 VI、不改 `gen\` 以外的生成器、不改 LabVIEW 安装目录、不改注册表（`docs\skills\labview-verify\SKILL.md` 红线）。
- 不手绘连接器/不手改 `CONP/CPC2/conPane`（已证死：`docs\REPORT.md:1795-1797`）。
- 不在 `verified` 上妥协：`false` 就是不可用；生成器只认已登记组件（`UNKNOWN_COMPONENT`）。
- 不在 CI 里假装 L2/L3：无 LabVIEW 时门禁返回 `BLOCKED_LV=78`（`docs\skills\labview-verify\references\pipeline.md` §7），写"未验证"。
- 不 git add/commit（并行重构期间由 Lead 统一处理）。

## 6. 缺口与待验证

1. `components\vi\`、`components\golden\`、`components\README.md`、`components\tests\` **均未建**（`docs\COMPONENTS_SPEC.md:18-31` 规划）——S1/S7/S9 无落点。
2. `tools\vi_ir.py` 未导出 VCTP 原始 defs（缺 `--types`），组件"被生成器实例化"所需的类型递归导入仍是 M3-a 后半程（`IR_result.md:457-476`）。
3. 通用"字符串/Path/数组接口"的 L3 驱动脚本不存在（`verify_multi.vbs` 仅数值）——需按组件写 `verify_<component>.vbs`。`[待验证]` VBS 对 Path/String 用 `SetControlValue` 变体传参在本机未实测（task-13 未跑 COM）；唯一可参考的现成写法是 `gen\scripts\verify_file_write.vbs`。
4. `golden` 快照实际落 `gen\verify\golden\`，SPEC 规划的 `components\golden\` 未落地——两者择一需 Lead 决策。
5. `LabVIEWCLI MassCompile` 对"目录里单个 VI 的 broken 判定"输出格式未实测（`[未执行]`），解析判据需在 G2 首次真机时确认。
6. 组件 `verified` 目前 14/14 为 `false`：M4-a 的产物清单只能等真机门禁后才能置真。
7. **D-010 的双门禁代码还不存在**：`gen\scripts\components.py:505-516` 的 `place()`/`emit()` 直接 `raise NotImplementedError`（CLI 退 6）→ 现在**没有"`verified` 为假就拒绝实例化"的运行期保护**，只能靠人守 S10；G2 实现时读 `verified is True and comp["golden"]`，缺一即 `MISSING_RUNTIME`。
8. **D-009 字段落点未定**：`COMPONENTS_SPEC.md` schema 无 `connector_evidence` 类字段，S5b 给的是本文建议，需 Lead 在 `docs\DECISIONS.md` 补一条或改 schema，否则回填值只能写进报告。
