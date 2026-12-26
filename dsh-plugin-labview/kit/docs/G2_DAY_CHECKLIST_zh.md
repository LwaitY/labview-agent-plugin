# G2 当天操作单（从上往下打勾，别跳步）

> 用途：用户开一次 LabVIEW 的成本很高（D-001），本单保证**一次开机、零返工**。
> 只写"当天怎么点、红了先看哪一条"；原理与背景见 `docs/SESSION_PLAN_zh.md`、`docs/G2_RUNBOOK_zh.md`。
> 每条命令都在仓库根执行；Python 一律用 `gen\tmp\.venv\Scripts\python.exe`。

## 0. 节奏表（约 20–30 分钟）

| 时段 | 动作 | 命令/入口 | 绿灯长什么样 |
|---|---|---|---|
| T-3min | 前置预检（**不用开 LabVIEW**） | `python -X utf8 tools\preflight.py` | `PREFLIGHT=PASS` 或无阻塞（`BLOCKED` 只允许剩 `labview_running`） |
| T-1min | 开 LabVIEW + 勾 ActiveX | GUI：Tools > Options > VI Server | `preflight` 里 `labview_running` 变 `[PASS]` |
| T+0 | 六步门禁 | `g2.bat`（或 `tools\g2_gate.py`） | `PASSBACK.md` 前五步（setup/list/batch/golden/vibe）全 `pass`；`skeleton` 允许 `blocked`（实验步骤，D-024） |
| T+1min | **看下一步该做什么** | python -X utf8 tools\next_action.py | NEXT_ACTION=<阶段>，动作带命令与粗估 |
| T+10min | 回填 S1 基线（一条命令，判绿才写） | python -X utf8 tools\after_g2.py | AFTER_G2=PASS（判红会自动分诊） |
| T+15min | 采样 6 张（仅当要做连接器补全） | 照 `docs/G2_SAMPLING_WORKSHEET_zh.md` | 6 张 `sample_*.vi` 存进 `gen\templates\` |
| T+25min | 登记采样 | 见 §6 | `preflight` 的 `samples` 项变 `[PASS]` |
| T+30min | 回贴 | 见 §7 | Lead 收到 PASSBACK + 结论 |

## 1. 前置 60 秒（不碰 LabVIEW，全是只读）

- [ ] 关掉会抢 COM 的旧实例：任务管理器确认**只有一个** `LabVIEW.exe`（多开会 6503/假死）。
- [ ] 工作树干净：`git status --short` 只看不改；有已跟踪改动就先让 Lead 提交（dirty 会让 golden 无法归因）。
- [ ] venv 可用：`gen\tmp\.venv\Scripts\python.exe -X utf8 -c "import pytest"` 无报错。
- [ ] 磁盘/日志：`gen\verify\` 下旧 `g2_*` 目录不用删（新一次用新时间戳，不覆盖）。

## 2. 预检（关着 LabVIEW 也能跑，这就是它的意义）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\preflight.py
```

- 看 `[BLOCK]`：**必须逐条清掉**才能进第 4 步（`labview_running` 除外——那正是第 3 步要解决的）。
- 看 `[UNKNOWN]`：**未检查 ≠ 通过**。按建议先确认（例如 `samples.json` 缺失就先去 §6 登记）。
- 看 `[WARN]`：`visa32` 是**已知缺口**，不阻塞本次六步（G2 六步不依赖 VISA）；A 轴先用 TCP 直连假仪器。
- 退出码：`0` 可跑 / `3` 有阻塞或未知 / `2` 用法错。

## 3. 开 LabVIEW（唯一需要人工 GUI 的一步）

- [ ] 打开 **LabVIEW 2025（32 位）**（`C:\Program Files (x86)\National Instruments\LabVIEW 2025`）。
- [ ] Tools > Options > **VI Server**：勾 `TCP/IP`（端口 3363）与 **`ActiveX`**；`Machine Access` 允许本机。
- [ ] 复跑 `preflight.py`：`labview_running` 应变 `[PASS]`；此时应只剩 `[WARN]`（允许）。

## 4. 六步门禁（`g2.bat`，一步红就停）

- [ ] `g2.bat`（双击/命令行均可；它已设 `PYTHONUTF8=1`，不要自己裸跑 python 绕过）。

| 步 | 期望标记 | 日志 | 红了先看这一条 |
|---|---|---|---|
| setup | `RESULT=PASS` | `setup.log` | `RESULT=FAIL` 上面哪一项：**LabVIEW COM / VI Server** 最常见 |
| list | 27 行用例、`rc=0` | `list.log` | 行数不是 27 → 用例被改过/没保存 |
| batch | `BATCH_RESULT=47/47` | `batch.log` | 第一条 GEN/RDX/UID 红；**红了不要重跑刷绿** |
| golden | `GOLDEN_RESULT=28/28 PASS` | `golden.log` | 第一份 sha256 不匹配的快照文件名 |
| vibe | `VIBE_VERDICT=PASS` | `vibe.log` | 末尾 rc；6503 多为 COM 会话被占 |
| skeleton | `EXP_SKELETON_CONNECTOR=…`（非 BLOCKED） | `skeleton.log` | `rc=78` = blocked（宿主不在场），**不是失败** |

## 5. 回填 S1（五个必需步骤全 pass 才允许写；`skeleton` blocked 只警告）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\s1_record.py --latest
```

- `S1_RECORD=WRITTEN` → 继续；`rc=3` → 必需步骤（setup/list/batch/golden/vibe）或 `skeleton` 有 `fail`（**别手工改 BASELINES**）；`rc=2` → 证据文件/字段缺失。
- `[S1][warn] skeleton: blocked …` 属正常提示（E1 连接器迁移未验证，不影响 S1，见 D-024）。
- 只写 `docs\BASELINES.md` 的 `## S1` 段四行，其它段不动；重复执行幂等。

## 6. 采样 6 张（仅当本轮要补连接器知识）

- [ ] 照 `docs/G2_SAMPLING_WORKSHEET_zh.md` 建 6 张 `sample_*.vi`（只前面板 + 连接器，BD 可空）。
- [ ] 每张立刻跑工单里的 3 条提取/校验命令，别攒到最后。
- [ ] 登记：把 `(Pattern, conId, 端子表)` 写进 `components\samples.json` 对应条目（**samples 工具尚未合并时手工编辑**，保持 JSON 有效）。
  - 字段：`signature`（`N:类型(方向),…`）、`pattern`、`conId`、`con_num`、`term_order`、`sample_vi`、`source`（手工采样写 `g2`）、`verified_at`（ISO 时间）、`lv_version`。
- [ ] 复跑 `preflight.py`：`samples` 项应为 `[PASS]`；缺 `verified_at` 会是 `[WARN]`（不阻塞，但请回填时间）。

## 7. 回贴给 Lead（照抄，不要加工）

1. `gen\verify\g2_<ts>\PASSBACK.md` 全文；
2. `gen\verify\g2_<ts>\summary.json` 的 `exit_code` 与六步 `status`；
3. 若有红：失败那一步 `.log` 的**尾部 40 行** + `reason` 字段；
4. `preflight.py --json` 的 `verdict` / `summary`（证明当天前置状态）；
5. `s1_record.py --latest` 的输出（证明 S1 已回填）。

## 8. 失败决策树（按症状查）

| 症状/码 | 最可能原因 | 先做什么 |
|---|---|---|
| `g2.bat` 直接 `78` / 全 blocked | LabVIEW 没开 / ActiveX 没勾 | 回 §3；复跑 `preflight` 看 `labview_running` |
| `RESULT=FAIL`（setup） | ActiveX 未勾、只开了 2023 实例、端口被占 | 关 2023；确认选项；`netstat -ano \| findstr 3363` |
| `6503` | RPC/COM 会话被占（多开 LV 或残留） | 只留一个 `LabVIEW.exe`；等 30s 再跑，**别连续重试** |
| `5574` / `0x2` | VI 打不开/路径或依赖缺失 | 看该 VI 文件是否存在、是否 32 位 LabVIEW 能打开 |
| `5005` | VI 已损坏/半保存 | 不重跑；把坏 VI 路径 + 日志尾部回贴 |
| `BATCH_RESULT=26/27` | 真回归（生成或运行错） | 找那 1 例的 `rdx.log`/`run` 输出；**不要改期望值凑绿** |
| `GOLDEN_RESULT=27/28` | 语义块漂移（改了生成器/模板） | 先确认是不是本轮有意改动；否则回滚 |
| COM 假死（命令不返回） | LabVIEW 忙/模态框 | 看 LabVIEW 有没有弹窗；`preflight` 重跑一次（只读）；仍死则重启 LV |
| `preflight` 的 `[UNKNOWN]` | 检查项无法判定（如 samples 缺） | 按建议补齐；**不要**把 unknown 当 PASS 上报 |
| `ruff`/`pytest` 全仓红 | 他人并行文件 | 先单跑自己的文件确认，再回贴"已知红点 + 归属" |

## 9. 红线（违反就别回贴）

- 不重跑刷绿、不改 `summary.json`/`PASSBACK.md`、不手改 `BASELINES.md` 的 S1；
- 不用脚本/文件补丁造连接器（D-014）；采样只手工建；
- 不在 `components\vi\` 里放未过门禁的 VI 当"已验证"；
- 不为了 PASS 打开 `--keep-going` 掩盖红步。

## 10. 一条命令速查

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
& $py -X utf8 tools\preflight.py            # ① 现在能不能跑
& $py -X utf8 tools\preflight.py --json     #   给 Lead 的机读版
.\g2.bat                                    # ② 六步（LabVIEW 已开 + ActiveX）
& $py -X utf8 tools\s1_record.py --latest   # ③ 五个必需步骤全 pass 才写 S1（skeleton blocked 只警告）
```
