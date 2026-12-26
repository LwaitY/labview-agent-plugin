# G2 真机门禁 Runbook（一页版）

> **谁跑**：用户本人（[DECISIONS.md](DECISIONS.md) D-001）。Lead/agent 不通过 COM 拉起或关闭你的 LabVIEW。
> **在哪跑**：**你自己的 PowerShell / 双击 `g2.bat`**（普通令牌）。受限令牌（agent 沙箱）下 COM 激活会失败——实测 `FAIL=429 ActiveX 部件不能创建对象`，且 LabVIEW 的 ActiveX 只注册在 32 位视图；Agent 只读证据、不跑真机步骤（D-029）。
> **要多久**：5 条主命令约 8–12 分钟（`batch_run run` 占大部分），附加实验 +3 分钟。
> **产出**：把 §3 列的东西贴回给 Lead；S1 基线可一键写（`python -X utf8 tools\after_g2.py`，见 §0），Lead 复核后 commit `docs: record S1 baseline`。
> 权威命令以 [BASELINES.md](BASELINES.md) 的「门禁 G2」段为准；本页只是把它摊成"坐在机器前照做"的清单。
> **一条命令版**（推荐）：`python -X utf8 tools\g2_gate.py` —— 它按本页 §1 顺序跑完全部步骤、落盘逐步日志、生成回贴材料，并在一步变红时**自动停手**（避免坏 VI 反复喂导致 COM 假死）。手工照做仍然可行，见下文 §1。
> **跑完之后的收尾也是一条命令**：`python -X utf8 tools\after_g2.py` —— 它读最新的 `gen\verify\g2_<时间戳>`，判定 PASS 才继续：写 S1 基线 → 刷新验收状态 → 跑一键离线门禁 → **复用本次证据直接给 North Star 结论**（`DEMO=PASS` 或 `DEMO=PASS_REGRESSION`）；判定 FAIL/BLOCKED 时**不写任何文件**、自动跑 `g2_triage` 把红步骤翻成诊断命令（`--no-triage` 可关），只打印原因（先加 `--dry-run` 看它打算写什么）。
> **出红也可以单独分诊**：`python -X utf8 tools\g2_triage.py --dir gen\verify\g2_<时间戳>` —— 它把红步骤的标记（6503 / 5574 / 5005 / COM 未启动 / 宿主假死 / batch 部分红 …）翻成"诊断 + 下一步命令 + 相关文档"，并在证据目录写 `TRIAGE.md`；末行 `TRIAGE=PASS|FAIL|BLOCKED|ERROR`（`blocked` 不算通过）。
> **想一次开机把所有真机事做完**（G2 → S1 → M4-a 组件 → M3-a2 可加载性 → A 轴假仪器）：看 [SESSION_PLAN_zh.md](SESSION_PLAN_zh.md)（含时间盒与失败止步规则）。

## 0. 最快路径（推荐先看这一节）

```powershell
cd D:\labviewAI
python -X utf8 tools\g2_gate.py          # 想跳过骨架实验加 --no-skeleton
```

> 不想敲命令也可以**双击仓库根目录的 `g2.bat`**（同样跑全流程，结束会 pause 让你看结论；它只是 `tools\g2_gate.py` 的薄包装，文件本身保持 ASCII 以免 cmd 代码页打架）。

跑完会得到：

- `gen\verify\g2_<时间戳>\setup.log|list.log|batch.log|golden.log|vibe.log|skeleton.log` —— 每步完整输出；
- `gen\verify\g2_<时间戳>\summary.json` —— 机器可读汇总（宿主、每步状态、rc、契约标记、产物路径）；
- `gen\verify\g2_<时间戳>\PASSBACK.md` —— **把这一份整段粘给 Lead 就够了**（对应 §3 的 6 项）。

跑完全程后执行收尾（**一条命令**，替代手工 4 步 + 出红/出绿的后续动作）：

```powershell
python -X utf8 tools\after_g2.py --dry-run   # 先看判定与将要写入的 S1
python -X utf8 tools\after_g2.py             # 判定 PASS 才真写
```

- 判定 `PASS`：写 [BASELINES.md](BASELINES.md) 的 S1 → 刷新 [ACCEPTANCE_STATUS_zh.md](ACCEPTANCE_STATUS_zh.md) → 跑一键离线门禁 → 用同一份证据跑 `northstar_demo`，末行 `AFTER_G2=PASS … demo=PASS|PASS_REGRESSION`。
  - `demo=PASS`＝A2/A3/A4 全 PASS（North Star 达成）；`demo=PASS_REGRESSION`＝回归绿但 A4（硬件轴）仍缺证据——这是正常情况，不是失败。
  - 离线门禁红 → 立刻 `AFTER_G2=FAIL` 停手（不跑演示）。
- 判定 `FAIL`（rc=1）/`BLOCKED`（rc=3，例如某步因宿主不在场被跳过）：只打印原因、**不写任何文件**，并自动生成 `gen\verify\g2_<ts>\TRIAGE.md`（`--no-triage` 可关）；照分诊报告里的命令修完重跑 `g2.bat`。
- 指定证据目录：`--g2-dir gen\verify\g2_20261024_000000`（默认取 mtime 最新）；不想跑门禁加 `--no-gate`；不想跑演示加 `--no-demo`。

退出码语义：`0` 全 PASS｜`1` 有红｜`78` 全部未验证（宿主不在场）｜`3` 部分未验证（有 blocked 无红）。**blocked 永远不会被算成 PASS**。
只跑其中几步：`--only setup,batch`；红了还想继续：`--keep-going`（不推荐，会连续喂坏 VI）。

## 0. 开跑前 60 秒（缺一项就别跑）

```powershell
cd D:\labviewAI
$py = "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"   # 3.12.10 64 位
$env:PYTHONPYCACHEPREFIX = "$env:TEMP\pyc"                                # 别让 __pycache__ 落在仓库里
Get-Process LabVIEW | Select-Object Id,Path,StartTime                      # 看实例数与位数
& $py --version
```

- [ ] LabVIEW **2025（32 位）** 已打开（`25.1f0`）；`工具 → 选项 → VI 服务器 → 启用 ActiveX` 已勾选。
- [ ] 你自己的 LabVIEW **2023** 实例可以继续开着，但**别关它、别对它做任何操作**。
- [ ] 如果 `Get-Process LabVIEW` 出现**多个实例**：COM 可能附着到 2023 那个 → 先跑 §1 第 1 条，`version` 不是 `25.1f0` 就关掉多余实例再重来。
- [ ] 跑之前不要在 LabVIEW 里打开 `gen\out\*.vi` 手工保存（会改掉生成物）。

## 1. 五条主命令（逐条贴，逐条看输出）

**① 环境自检**（不跑 VI，只验 COM/VI Server 通路）
```powershell
& $py -X utf8 D:\labviewAI\setup_check.py
```
- 期望：各行 `PASS ...`，末行 `RESULT=PASS`，其中 LabVIEW COM / VI Server 两行为 `PASS`。
- 失败：任一 `FAIL` → 停，把输出贴回；`RESULT=FAIL` 常见原因是 ActiveX 没勾或只有 2023 实例。

**② 用例清单冒烟**（纯离线，rc=0 只证明清单/依赖能加载）
```powershell
& $py -X utf8 D:\labviewAI\gen\scripts\batch_run.py list
```
- 期望：27 行用例（`prim_add` … `backport_19`），退出码 `0`。
- 失败：`BLOCKED_LV=78` → 说明当前版本把 list 也挂了宿主检查，先看 §4；`ModuleNotFoundError` → 不在 `D:\labviewAI` 下跑的。

**③ 全量回归 47/47**（核心，耗时最长；**这是唯一能产生"可信绿"的命令**）
```powershell
& $py -X utf8 D:\labviewAI\gen\scripts\batch_run.py run
```
- 期望：末行 `BATCH_RESULT=47/47`；产出 `gen\verify\batch_<时间戳>.json`；每个用例打印 `GEN= RDX= UID= GOLD= RUN=` 全 `ok`。
- 失败：`BATCH_RESULT=25/27` 之类 → **不要重跑刷绿**，把 JSON 路径 + 失败用例名贴回（重跑会把"坏 VI"再喂一遍，COM 会假死）。
- 中途卡住不动：见 §4「COM 假死」。

**④ golden 快照比对**（28 份语义块 sha256，防"改好了又改坏"）
```powershell
& $py -X utf8 D:\labviewAI\gen\scripts\golden.py check
```
- 期望：`GOLDEN_RESULT=28/28 PASS`（无 diff）。
- 失败：出现 `[~] 块 … 变了` → **先判性质**：预期改动（本轮代码改了生成逻辑）还是回归（不该变的变了）；两种情况都把输出贴回，别自己 `--fix`。

**⑤ 端到端一句话链路**
```powershell
& $py -X utf8 D:\labviewAI\gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"
```
- 期望：`VIBE_VERDICT=PASS ROUTE=…`（本句应路由到表达式/四则，结果 40）。
- 失败：`VIBE_VERDICT=FAIL` / `BLOCKED_LV=78` / 路由错 → 贴回完整输出。

## 2. 附加实验（可选，+3 分钟；只读不写 VI）

**2.1 骨架连接器实验（task-14 产物，已在仓里；E1 离线已 PASS，E2/E3 需 LabVIEW）**：
```powershell
& $py -X utf8 D:\labviewAI\tools\exp_skeleton_connector.py --with-lv --json
```
- E1（离线，已 PASS，可随时复核）：骨架 + 移植 3 端子 → `conId=4802`、`pattern=0x10`、`cons=3`、端子 `[201,87,60]`。
- 期望 E2：`terminals >= 3` **且** `conPane.cons` 非空（骨架模板法解阻塞 M3-a 的直接证据）；期望 E3：输出里**没有** `6503`/`5574`。
- 失败：E2 端子仍 0 → 骨架没接连接器；E3 出现 6503/5574 → 改成"仅离线"复跑并贴回，别连续试。
- 不加 `--with-lv` 时输出 `EXP_SKELETON_CONNECTOR=BLOCKED_LV E2,E3`（rc=0），`--strict` 时 rc=78 —— 这是"未验证"，不是失败。

**2.2 离线替身**（只想在不开 LabVIEW 时看模板/补丁自洽性）：
```powershell
& $py -X utf8 D:\labviewAI\tools\vi_ir.py D:\labviewAI\gen\templates\sub_add_template.vi --json
& $py -X utf8 D:\labviewAI\tools\probe_conp_write.py D:\labviewAI\gen\extract\batch_prim_add --json
```
- 期望：前者 `connector.terminal_count=3`、`pattern=0x10`、`conId=4802`；后者 `PROBE_CONP=PASS`。
- 这些命令**不需要 LabVIEW**，绿色不代表 M3-a 已解阻塞（只证明"模板带端子、补丁计划自洽"）。

**2.3 离线两轴 Kit 冒烟**（不需要 LabVIEW，约 30 秒，验证我给的 Python 侧契约没坏）：
```powershell
& $py -X utf8 D:\labviewAI\tools\instr\sim_server.py --selftest     # 期望 SIM_SERVER_SELFTEST=PASS 14/14
& $py -X utf8 D:\labviewAI\tools\pybridge_cli.py selftest           # 期望 PYBRIDGE_SELFTEST=PASS 21/21
# 下面这条注意 PowerShell 5.1 会吃掉原生命令参数里的双引号，必须用 \" 转义（已实测 rc=0）
& $py -X utf8 D:\labviewAI\tools\pybridge_cli.py run --script D:\labviewAI\tools\pybridge\demo_ops.py --args '{\"op\":\"add\",\"args\":{\"a\":1,\"b\":2}}'
# 期望 [pybridge] ok=True  result=3
```

## 3. 该贴回什么（少一项就要重跑）

1. `gen\verify\batch_<ts>.json` 的**完整路径** + 该文件第 2 行的 `total/pass`（或 `BATCH_RESULT=` 那行）。
2. `golden.py check` 的结论行（`GOLDEN_RESULT=…`）；有 diff 就贴 diff 段。
3. `vibe.py run` 的 `VIBE_VERDICT=` 行。
4. 附加实验的 `--json` 输出（E2/E3 或 `PROBE_CONP=`）。
5. 宿主信息：`Get-Process LabVIEW | Select Id,Path` 的输出（确认 32 位 2025）。
6. 失败时：报错原文（含 `RUN_ERR=` / `[exit code: N]` / LabVIEW 错误码），**不要只写"失败了"**。

## 4. 失败判读表

| 现象 | 含义 | 怎么办 |
|---|---|---|
| `BLOCKED_LV=78` | 宿主不在场/版本不对/ActiveX 没勾 —— 门禁主动阻断，**不是失败也不是通过** | 回 §0 检查；`Get-Process` 看是否只有 2023 |
| 退出码 `78` + 无 `BATCH_RESULT` | 同上（CI 契约，`diff_regress.py:60`） | 记录"未验证"，不要折算成 PASS |
| `6503`（VBS 里显示 `1003`） | VI broken / 链接类型解析不了 / 子 VI 找不到 | 贴回；由 agent 走静态修复，别在 GUI 里手改 |
| `5574`（VBS 里 `74`） | raw 段/结构损坏（手改过 XML 段） | 回滚该 VI（`git checkout` 生成器产物不可回滚 → 重生成） |
| `999` | VI 不存在/路径错（常见于把 `gen\out` 清了） | 重跑生成；确认命令里的路径存在 |
| COM 调用全部超时 / `RPC 失败` | 坏 VI 导致 COM 假死，**约 1 分钟自恢复** | 停手 ≥60 秒，期间不要连发命令；恢复后从失败那条之前的命令续跑 |
| `0x2`（保存失败） | LabVIEW 认为结构非法（连接器/raw 段族） | 贴回；这是 R12 spike 的判据（`docs\review\R12_CONNECTOR.md:79`），别反复保存 |
| `5005` | 控件名不存在（名字≠FlatTypeID Label） | 贴回；修生成器，不改 GUI |

> 铁律：**一次失败就停下贴输出**。连续喂坏 VI 会让假死时间越拖越长，且会把"环境坏了"和"VI 坏了"混在一起。

## 5. 跑完之后

1. 把 §3 的东西发给 Lead（贴文本即可，JSON 只贴路径）。
2. Lead 填 [BASELINES.md](BASELINES.md) 的 **S1** 行（commit `docs: record S1 baseline`）——**你别改仓库文件**。
3. 如果中途开了 `gen\out` 里的 VI 看过：只关窗口、**不要点保存**；不确定就告诉 Lead"可能动过 XX"，由 Lead 复跑判定。
4. 门禁全绿后才能做 M3-a 骨架实验/组件制作（见 [COMPONENT_AUTHORING_SOP.md](COMPONENT_AUTHORING_SOP.md)）；今天没跑绿不影响文档与代码继续演进。
