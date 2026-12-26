# LabVIEW Vibe Coding（便携版）

用 Python 在**文件层面**生成并验证真实可运行的 LabVIEW VI，不依赖 opencode、不依赖 GUI 拖拽。
入口：`run.bat` 或 `python gen\scripts\vibe.py`。

## 现在的正确入口（2026-10-22 之后的工程状态）

> 上面 `run.bat` / `batch_run.py` 这些原始命令**仍然可用**；但工程已经重构过一轮（git 版本化、离线门禁、可信回归），
> 日常请从下面这张表进。

| 你想做什么 | 一条命令 | 说明 |
|---|---|---|
| **真机门禁 G2**（必须开 LabVIEW 2025 32 位 + 启用 VI 服务器 ActiveX） | `g2.bat`（或 `python -X utf8 tools\g2_gate.py`） | 6 步串跑：环境→27 用例→golden→vibe→骨架连接器；产出 `gen\verify\g2_<ts>\PASSBACK.md` |
| 记录"可信 27/27"基线 S1 | `python -X utf8 tools\s1_record.py` | 只有六步全 PASS 才写 `docs\BASELINES.md` 的 S1，否则拒写 |
| **一次开机全流程** | 看 [docs/SESSION_PLAN_zh.md](docs/SESSION_PLAN_zh.md) | 阶段 0 前置 → G2 → S1 → 组件采样 → 真机实验 |
| **离线一键门禁**（不需要 LabVIEW） | `gen\tmp\.venv\Scripts\python.exe -X utf8 tools\offline_gate.py` | 15 步串跑（lint/测试/编译/golden/9 个自检），末行 `OFFLINE_GATE=PASS`，产物 `gen\verify\offline_<ts>\`；当前 **PASS**（pytest 536 passed, 2 skipped） |
| 离线自检（分步） | `python -X utf8 -m pytest -q` + `python -X utf8 -m ruff check .` | 当前基线：**536 passed, 2 skipped**、ruff 全绿 |
| 6 张组件采样 VI 工单（照着点） | 看 [docs/G2_SAMPLING_WORKSHEET_zh.md](docs/G2_SAMPLING_WORKSHEET_zh.md) | 一组件一页；建完 `python -X utf8 tools\comp_fab.py probe --id <id>` 会转绿 |
| 中文需求 → 生成计划（离线，不假绿） | `python -X utf8 tools\northstar_orchestrate.py --req "读 10 次电压求平均并保存成 CSV"` | 输出 `labview-plan/v1` 计划 + 阻塞原因，绝不谎报 PASS |
| 校验任意计划 JSON | `python -X utf8 tools\plan_validate.py plan.json --strict` | 防模型编造组件/自称 PASS（见 `docs\DECISIONS.md` D-015） |
| 组件工单（造 VI 的施工单） | `python -X utf8 tools\workorder.py --p0 --index` | 输出到 `gen\tmp\workorders\`，含采样模板候选判定 |
| 组件离线制造能力探测 | `python -X utf8 tools\comp_fab.py probe --id util.wait_ms` | 判定"能不能离线造"，不能造时给出采样要求 |
| A 轴假仪器（无需 VISA） | `python -X utf8 tools\instr_cli.py sim --port 5099` | 另一窗口 `instr_cli.py query --host 127.0.0.1 --port 5099` |
| B 轴 Python 桥（离线） | `python -X utf8 tools\pybridge_cli.py selftest` | System Exec 契约：JSON 行协议、超时、CRT 引号 |

开发依赖（pytest/ruff/jsonschema）在 `gen\tmp\.venv\`：`gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest -q`；一键全量门禁用同目录的 `tools\offline_gate.py`。

## 能力（原始生成器，仍然有效）

| 能力 | 命令/生成器 | 状态 |
|---|---|---|
| 中文一句话 → 表达式/运算/循环/数组/Case/子VI/禁用结构 | `vibe.py run --req "..."` | 稳定 |
| For / While / 数组归约 / Case / Diagram Disable | 各 `*_gen.py` | 稳定 |
| For 内嵌 Case（参数化） | `nest_gen.py`（`--cond/--true/--false`） | 稳定 |
| 3 端子子 VI 调用（模板连接器） | `call_gen.py` | 稳定 |
| vi.lib 单端子调用（`<vilib>` 链接） | `call_gen.py --vilib` | 稳定 |
| 文件读写（TAB / 2D 数组） | `file_gen.py` | 稳定 |
| 全量回归 | `batch_run.py run`（27 用例） | 27/27 |
| `polyIUse`（Write/Read Delimited Spreadsheet） | — | **未通（6503）** |

## 环境要求

- Windows 10/11，**LabVIEW 2025 32 位**（默认路径 `C:\Program Files (x86)\National Instruments\LabVIEW 2025`）
- Python 3.10+（推荐 3.12）
- Python 包：`pywin32`、`Pillow`
- LabVIEW 必须**保持打开**，并启用 COM：
  `工具 → 选项 → VI 服务器 → 勾选“启用 ActiveX”`，然后重启 LabVIEW。

## 安装

```powershell
pip install -r requirements.txt
python setup_check.py
```

`setup_check.py` 会检查 Python / pywin32 / Pillow / pylabview / cscript / LabVIEW COM，
全部 PASS 即可。

## 快速开始

```powershell
:: 中文一句话（表达式）
run.bat run --req "算一下 (7+3)*(7-3)"

:: 全量回归（27 用例，需 LabVIEW 打开）
python gen\scripts\batch_run.py run

:: 写文件（2D 数组 -> TAB）
python gen\scripts\file_gen.py build --mode write --name my_write
python gen\scripts\file_gen.py test --mode write --vi gen\out\my_write.vi ^
    --path gen\tmp\test.txt --data "1,2,3;4,5,6"

:: 读文件（TAB -> 2D 数组）
python gen\scripts\file_gen.py build --mode read --name my_read
python gen\scripts\file_gen.py test --mode read --vi gen\out\my_read.vi ^
    --path gen\tmp\test.txt --data "1,2,3;4,5,6"

:: 调用 3 端子子 VI
python gen\scripts\call_gen.py build --name my_call
python gen\scripts\call_gen.py run --vi gen\out\my_call.vi --a 3 --b 5 --expect 8

:: 调用 vi.lib（<vilib> 链接）
python gen\scripts\call_gen.py build --name my_vilib --vilib

:: 参数化嵌套
python gen\scripts\nest_gen.py build --name my_nest --cond 3 --true 5 --false -1
python gen\scripts\nest_gen.py run --vi gen\out\my_nest.vi --n 5 --cond 3 --true 5 --false -1
```

## 配置

`config.json`（可用环境变量覆盖）：

```json
{
  "labview_dir": "C:\\Program Files (x86)\\National Instruments\\LabVIEW 2025",
  "pylabview_dir": "lib/pylabview",
  "cscript": "C:\\Windows\\SysWOW64\\cscript.exe"
}
```

- `LABVIEW_DIR`：LabVIEW 安装目录（含 `vi.lib`）
- `PYLABVIEW_DIR`：pylabview 目录（含 `pylabview/readRSRC.py`）
- `CSCRIPT`：32 位 cscript（默认 `C:\Windows\SysWOW64\cscript.exe`）

## 目录

```
labview-vibe-portable/
  run.bat                 一键入口
  setup_check.py          环境自检
  config.json             路径配置
  requirements.txt
  lib/pylabview/          VI 文件解析/重建（内置）
  gen/scripts/            生成器 + 验证脚本 + VBS
  gen/templates/          模板 VI
  gen/extract/            模板提取（白名单）
  gen/scan/refs/          donor（case/squares/distcallee/iuse1/iuse3）
  gen/out/                生成物
  gen/verify/             报告
  docs/                   详细文档
```

## 限制与注意

- `polyIUse` 多态调用（Write/Read Delimited Spreadsheet）**尚未打通**：克隆/链接/类型导入/规范化 OK，但运行 6503。
- 文件读写模板的 read VI 里，路径控件可能叫 `路径`；`file_gen` 生成时会自动改名为 `文件路径`（只改生成物）。
- 需要 **32 位 cscript**（SysWOW64）；64 位 cscript 可能找不到 32 位 LabVIEW 的 COM 对象。
- LabVIEW 2023 未验证；把 `labview_dir` 指到 2023 可尝试，但 VBS/验证行为可能不同。
- 生成物/日志只写 `gen/` 下；不会修改你的源 VI。

## 更多文档

**工程状态与计划**（先看这三份）：
- `docs/MASTER_PLAN_v2_zh.md`：**v2 总计划书**（North Star、四轴能力矩阵、M0–M6 路线、§0.0 实时状态）
- `docs/SESSION_PLAN_zh.md`：一次开机全流程清单（G2 → S1 → 采样 → 真机实验）
- `docs/BASELINES.md`：基线台账（S0 冻结 → S0.10 离线全绿 → S1 真机待填）

**机制与决策**：
- `docs/DECISIONS.md`：D-001…D-016（含 D-010 双门禁、D-014 连接器禁按端子数推断、D-015 计划 JSON 规范）
- `docs/COMPONENTS_SPEC.md`：组件库规范（registry schema、4 级门禁、P0/P1 清单）
- `docs/G2_RUNBOOK_zh.md`：门禁 G2 操作单（失败码判读）
- `docs/G2_SAMPLING_WORKSHEET_zh.md`：G2 阶段"建采样 VI"可执行工单
- `docs/skills/`：4 个 DSH skill（vi-heap / verify / template-extract / interop / nl-orchestrate）

**原始开发记录**（历史，仍有价值）：
- `docs/QUICKSTART_zh.md`：T1~T26 时代的完整命令与能力矩阵
- `docs/REPORT.md`：T1~T26 开发/踩坑记录
- `docs/ROADMAP_zh.md`：上一版总结 + 未来计划书
- `docs/PACKAGE_MANIFEST.md`：便携包清单（其中的 27/27 是**历史验证**，当前以 S1 为准）
- `gen/templates/HOWTO_build_templates.md`：模板 VI 建法

## 验证记录

> ⚠️ 以下是**便携包出厂时**的历史记录（LabVIEW 在场时跑出）。重构后请以 `docs/BASELINES.md` 的 **S1** 为准
> （由 `tools\s1_record.py` 在六步全 PASS 后自动写入）。

- `setup_check.py` 全 PASS（Python/pywin32/Pillow/pylabview/cscript/LabVIEW COM 25.1f0）。
- 本目录独立运行 `python gen\scripts\batch_run.py run` → **27/27 全绿**。
