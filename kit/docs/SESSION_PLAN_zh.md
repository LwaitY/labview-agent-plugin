# 一次开机清单（G2 → S1 → M4-a 组件 → M3-a2 可加载性）

> **为谁写**：你（用户）。你的 LabVIEW 不是常开的，所以**每次开机要把所有"只能在 GUI/真机上做的事"一次做完**，避免反复开关机。
> **总时长**：约 **40–70 分钟**（G2 8–12 分钟 + 组件 6 个约 25–40 分钟 + 两个小验证各 2–3 分钟）。
> **铁律**：① 只操作 **LabVIEW 2025（32 位，25.1f0）**；自己的 **LabVIEW 2023** 别关、别碰。② 每一步失败就**停**，把日志贴回，不要继续往下跑（坏 VI 会让 COM 假死约 1 分钟）。③ 全程命令都在 `D:\labviewAI` 下执行，`python` 指 3.12.10。

---

## 阶段 0｜开跑前 60 秒（缺一项别开始）

```powershell
cd D:\labviewAI
$env:PYTHONPYCACHEPREFIX = "$env:TEMP\pyc"
Get-Process LabVIEW | Select-Object Id,Path,StartTime
```

- [ ] LabVIEW **2025 32 位**已打开；`工具 → 选项 → VI 服务器 → 启用 ActiveX` 已勾。
- [ ] `Get-Process LabVIEW` 只有**一个**实例（多个 → COM 可能附到 2023，先关多余实例）。
- [ ] 没有在 LabVIEW 里手工打开并保存 `gen\out\*.vi`。

---

## 阶段 1｜G2 主门禁（8–12 分钟，最重要）

```powershell
python -X utf8 tools\g2_gate.py            # 或双击 g2.bat
```

**期望**：`G2_GATE_RESULT=...`，退出码 `0`，`gen\verify\g2_<ts>\PASSBACK.md` 存在。
**失败处置**：退出码 `1` → 看 `gen\verify\g2_<ts>\*.log` 里第一条 `FAIL`；`78` → 宿主没连上（回到阶段 0）。

- [ ] 把 `gen\verify\g2_<ts>\PASSBACK.md` 整段贴回来。

---

## 阶段 2｜记录 S1 基线（10 秒）

```powershell
python -X utf8 tools\after_g2.py --dry-run   # 一条命令：判定 + 看要写的 S1（推荐）
python -X utf8 tools\after_g2.py             # 判定 PASS 才真写 S1 + 刷新验收状态 + 跑离线门禁
```

只想单独写 S1 时：

```powershell
python -X utf8 tools\s1_record.py --latest --dry-run   # 先看要写什么
python -X utf8 tools\s1_record.py --latest             # 真正写 docs\BASELINES.md 的 S1 段
```

**期望**：退出码 `0`，打印 sha256 / total / pass 与 6 行回贴摘要；若打印"未完成项"→ 阶段 1 没过，**不要写**。
写完把改动留给我 review（不要自己 commit）。

> **迷茫时先跑这一条**：python -X utf8 tools\next_action.py —— 它会读 G2/装配/验收/演示四份证据，告诉你**当前卡在哪个阶段、接下来 1–3 件具体事、每件大概几分钟、命令可直接粘**。

---

## 阶段 3｜M4-a 组件 VI（25–40 分钟，本轮最占时间）

> **采样工单**（本轮新增，先看这个）：[G2_SAMPLING_WORKSHEET_zh.md](G2_SAMPLING_WORKSHEET_zh.md) —— 6 张采样 VI 一页一张，照着点；采样后 `comp_fab` 才能离线造候选件。

先生成工单（离线，不占 LabVIEW）：

```powershell
python -X utf8 tools\workorder.py --p0 --index --out gen\tmp\workorders
start gen\tmp\workorders\INDEX.md
```

按 `INDEX.md` 的顺序在 LabVIEW 里造 **6 个 P0 组件**（`util.wait_ms` 最简单，先做）：
每条工单都给了：目标路径 / 控件清单表（名称、方向、类型）/ 连接器要求 / 验证命令 / 失败判据。

**连接器红线（D-014）**：`Pattern/conId` **不是端子数的函数**（3 端子既可能是 `0x10/4802` 也可能是 `0x19/4803`）。
所以：**从类型组合完全相同的 GUI 模板成对复制**，并在工单里记下"采样模板路径"；不要按端子数推断，也不要用脚本改 XML 造连接器（已证死）。

每造好一个，立刻验证（**不要攒到最后**）：

```powershell
python -X utf8 tools\vi_ir.py components\vi\util\util_wait_ms.vi --json
python -X utf8 gen\scripts\components.py validate util.wait_ms
```

- [ ] 6 个 VI 都出现 `terminal_count` = 工单要求的 N，且 `cons_total > 0`。
- [ ] 把每个 VI 的 `terminal_count` / `cons_total` / `sha256` 贴回（工单末尾有模板行）。

> 有组件造不出来也正常：**如实贴失败判据**（`conpane_no_assignments` / `no_conpane` / 端子数不符），我按工单回退到"模板化"路径。**不许**把没造好的组件标 `verified`。

---

## 阶段 4｜M3-a2 调用点可加载性（2–3 分钟）

先把离线补丁跑出来（不占 LabVIEW，可提前做）：

```powershell
python -X utf8 tools\vi_call_patch.py plan --caller gen\extract\sub_add_template --callee gen\extract\vilib_callee --json
```

然后在 LabVIEW 里加载产物（补丁器输出目录，`apply --out` 指定的那个 `.vi`），**只做一件事**：看是否 broken。

```powershell
python -X utf8 gen\scripts\probe_lv.vbs      # 或直接在 LabVIEW 里打开产物 VI 看断线箭头
```

**判据**：能打开且无 broken 箭头 = 可加载；若出现 `LabVIEW: 已损坏` / 错误 `0x2`（`save_vi.vbs` 保存失败）→ 记录错误码贴回，**不要反复重试**。

- [ ] 记录：可加载 / 不可加载 + 错误码。

---

## 阶段 5｜A 轴读数链路：假仪器走原生 TCP（3–5 分钟）

开一个假仪器（另开一个终端，保持运行）：

```powershell
python -X utf8 tools\instr_cli.py sim --port 5099 --mode ramp
```

LabVIEW 里**新建一个空 VI**（GUI 手工，2 个节点即可）：`TCP Open Connection`（`127.0.0.1`, 5099）→ `TCP Read`（bytes to read = 64）→ 显示字符串。运行后应看到 `SIM,DEMO-DMM,1.0` 之类的应答。

- [ ] 记录：读到 / 读不到（读不到贴 LabVIEW 报的错误码）。

> 这一项只验证"LabVIEW 能连本机 TCP 假仪器"，不涉及 VISA。真正的 `visa.*` 调用要等 **NI-VISA 32 位 Runtime**（你说装/不装之后我改路线）。

---

## 阶段 6｜收尾（1 分钟）

```powershell
python -X utf8 tools\g2_gate.py --list-steps   # 确认没有遗留步骤状态
git -C D:\labviewAI status --short             # 应该有：docs/BASELINES.md（S1）+ gen/out|tmp 等被忽略
```

- [ ] 关掉假仪器窗口（Ctrl+C）。LabVIEW 可以继续开着，我这边不会再碰它。
- [ ] 把以下内容贴回：① `PASSBACK.md`；② `s1_record.py` 的输出；③ 6 个组件的 `terminal_count/cons_total/sha256`；④ 阶段 4 结论；⑤ 阶段 5 结论。

---

## 我可以离线做、不需要你开机的部分（供参考）

| 事项 | 命令 | 说明 |
|---|---|---|
| 全量离线门禁 | `python -X utf8 -m pytest -q` | 当前基线 251 passed / 2 skipped |
| 代码风格 | `python -X utf8 -m ruff check .` | 全仓绿（存量生成器只放风格规则） |
| 回归自测 | `python -X utf8 tools\regress_selftest.py` | 8/8，验证"假绿"已被堵死 |
| 假仪器自测 | `python -X utf8 tools\instr\sim_server.py --selftest` | 14/14 |
| Python 桥自测 | `python -X utf8 tools\pybridge_cli.py selftest` | 21/21 |
| North Star 参考值 | `python -X utf8 tools\northstar_cli.py ref --n 10 --seed 42` | mean/std 参考（ddof=1） |
| vi.lib 可调用性审计 | `python -X utf8 tools\vilib_audit.py --scan "<vi.lib 目录>"` | 13 例 → 9 个可文件级调用 |

> 细节与证据：`docs\BASELINES.md`（S0.9 当前基线）、`docs\MASTER_PLAN_v2_zh.md`（§0.0 状态 + M0–M6 路线）、`docs\DECISIONS.md`（D-001…D-014）。
