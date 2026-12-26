# labview-agent-plugin

**用 AI coding agent 驱动 NI LabVIEW 的插件与工具箱**：一份可独立运行的 Python 内核（`dsh-plugin-labview/kit/`），外加多个宿主适配层。

- **DeepSeek Harness（DSH）** 原生组合包：11 个 `lv_*` 工具 + 7 个 `lvc_*` 真机核心工具 + 6 个 `labview-*` 技能 → `dsh-plugin-labview/`
- **OpenCode** 适配器：同一套 18 个工具 + 6 个技能，经 OpenCode V2 插件 API（`tool.transform` / `skill.transform`）注册 → `opencode-plugin-labview/`
- **其它 agent**：6 个 `SKILL.md` 技能（Agent Skills 格式）+ 纯 Python `kit/` 命令行；任何能读技能文件、能执行命令的 agent 都能用

> English: A multi-host LabVIEW automation plugin for AI coding agents — native DeepSeek Harness bundle, OpenCode adapter, and portable Agent Skills plus an offline Python kit (VI read/modify via IR, AIXML composer, natural-language plan orchestration with validation, real-machine COM control). Docs are mainly in Simplified Chinese. MIT licensed.

## 能做什么

| 能力 | 入口 |
|---|---|
| 一句中文/英文需求 → 真实 `.vi`（离线直接生成；或加载到真机运行） | `lv_generate` |
| 读 / 改 / 验 VI：离线 IR、框图拓扑、端子与连接器、类型树；接线、拆线、插原语、改常量、批量 `apply`；`LOAD_OK` 门禁与数值断言 | `lv_flow`、`labview-vi-read-modify` 技能 |
| AIXML：`lint` / `generate` / `export` / `roundtrip` / `selftest`（内置 vendored composer，含中文标签代码页修复） | `lv_aixml` |
| 一句需求 → 受 schema 约束的计划 JSON，再由 `plan_validate` 本地裁决（禁止编造组件、禁止自判 PASS） | `lv_plan`、`labview-nl-orchestrate` 技能 |
| 真机控制：状态、打开、运行、读/写前面板、加载门禁、弹窗处理（32 位 `cscript` COM 桥） | 7 个 `lvc_*`（`core/`，自包含，不依赖仓库） |
| 回归与验证分级 L0–L4 | `lv_regress`、`labview-verify` 技能、`kit/gen/scripts/batch_run.py` |
| 模板提取复用、VISA/SCPI/串口/CLFN 等互操作规范 | `labview-template-extract`、`labview-interop` 技能 |

离线部分（生成、IR 读写、AIXML、计划编排、自检）只需要 Python 3.10+ 与 numpy；真机部分需要 Windows + NI LabVIEW 2025（32 位）已打开并启用 ActiveX。

## 支持的宿主

| 宿主 | 形态 | 接入方式 |
|---|---|---|
| **DeepSeek Harness (DSH)** | 原生 bundle，含三个模块：`labview`（`lv_*`）、`labview-core`（`lvc_*`）、`labview-skills`（6 个技能） | `dsh plugin --profile desktop add "<仓库绝对路径>/dsh-plugin-labview"`，重启 DSH 并新开会话 → 见 [dsh-plugin-labview/INSTALL.md](dsh-plugin-labview/INSTALL.md) |
| **OpenCode** | V2 插件适配器（薄层，不复制工具逻辑；加载时从同级 `dsh-plugin-labview/` 读取 18 个工具定义与 6 个技能） | 在 `~/.config/opencode/opencode.json` 的 `plugins` 数组加 `{ "package": "<仓库绝对路径>/opencode-plugin-labview" }`，热加载即可 → 见 [opencode-plugin-labview/README.md](opencode-plugin-labview/README.md) |
| **其它 agent**（Agent Skills / `SKILL.md` 兼容宿主，如 Claude Code；或任何能跑命令的 agent） | 6 个技能目录 + 根目录 `AGENTS.md` + `kit/` CLI | 把 `dsh-plugin-labview/skills/labview-*` 复制到宿主的技能目录（如 `~/.claude/skills/`、项目的 `.agents/skills/`），或让 agent 直接读对应的 `SKILL.md`；需要调用工具时在 `dsh-plugin-labview/kit/` 下运行 `python tools/aixml.py …`、`python gen/scripts/vibe.py …` 等；仓库根的 [AGENTS.md](AGENTS.md) 是给任何 agent 的入口说明 |

> 三种方式共用同一份内核：`dsh-plugin-labview/kit/`。设置环境变量 `LV_REPO_ROOT` 可指向你自己的 labviewAI 工作区来覆盖内置 kit。

## 工具（共 18 个）

### `lv_*`（11 个，`dsh-plugin-labview/index.js`；OpenCode 同样注册）

| 工具 | 作用 | 需要 LabVIEW |
|---|---|---|
| `lv_doctor` | 装完先跑：仓库 / Python / 桥 / 生成路由 / LabVIEW 一次性体检，返回 `problems[]` | 否 |
| `lv_status` | 进程、COM、版本、内存中 VI 数 | 否（只读进程表） |
| `lv_generate` | 一句需求 → 真实 `.vi`（`offline:true` 纯文件级；默认顺带加载运行） | `offline` 否 |
| `lv_open` | 把 VI 载入 LabVIEW | 是 |
| `lv_run` | 运行 VI 并读全部前面板控件 | 是 |
| `lv_read` | 读前面板控件标签与值 | 是 |
| `lv_set` | 写一个控件并回读 | 是 |
| `lv_flow` | 读/改/验流水线：`prims` `read` `wire` `unwire` `rewire` `add-prim` `remove-prim` `move` `set-const` `run` `apply` | 视 action |
| `lv_aixml` | AIXML `lint` / `generate` / `export` / `roundtrip` / `selftest` | 离线；`verify:true` 需要 |
| `lv_plan` | 一句需求 → 计划 JSON 预览 + `plan_validate` 裁决 | 否 |
| `lv_regress` | 跑 `gen/scripts/batch_run.py` 回归，返回 total / pass | 是 |

### `lvc_*`（7 个，`dsh-plugin-labview/core/`，自包含真机核心）

`lvc_status`、`lvc_open`、`lvc_run`、`lvc_read`、`lvc_set`、`lvc_gate`、`lvc_dialogs` —— 不依赖外部仓库，DLL/COM 走 32 位 `cscript` 桥；真机调用不要并发（32 位 COM 单实例锁）。

### 6 个技能（`dsh-plugin-labview/skills/labview-*/SKILL.md` + `references/`）

| 技能 | 管什么 |
|---|---|
| `labview-vi-read-modify` | 主线：离线 IR → 框图拓扑 → 端子/连接器 → 类型树 → 改图 → 差分验证 |
| `labview-vi-heap` | VI 二进制/XML 堆：RSRC / BDHb / FPHb、类型表、wireTable、坏 VI 排查 |
| `labview-verify` | 验证分级 L0–L4、`batch_run` 回归、失败排查、COM 健康检查 |
| `labview-template-extract` | 从 donor VI 提取结构做模板、参数化、登记复用 |
| `labview-nl-orchestrate` | 自然语言 → 受 schema 约束的 LabVIEW 计划 JSON + 本地裁决 |
| `labview-interop` | VISA / SCPI / 串口 / GPIB / TCPIP SOCKET / Python Node / CLFN 位宽与调用约定 |

## 仓库结构

```text
labview-agent-plugin/
├─ dsh-plugin-labview/       # DSH 原生组合包，同时是通用内核
│  ├─ index.js               # 11 个 lv_* 工具（Node → Python / 32 位 COM 桥）
│  ├─ core/                  # 7 个 lvc_* 工具 + lvcore.py（自包含真机核心）
│  ├─ lib/bridge.py          # 32 位 cscript COM 桥
│  ├─ skills/labview-*/      # 6 个技能（SKILL.md + references）
│  ├─ kit/                   # 离线内核：tools/、gen/scripts、components/、docs/、lib/
│  │                         #   lib/pylabview（VI/RSRC 读写）+ lib/labview-mcp（AIXML composer）
│  └─ docs/                  # 插件文档与离线自检 check.mjs
├─ opencode-plugin-labview/  # OpenCode V2 适配器（复用同级 dsh-plugin-labview）
├─ AGENTS.md                 # 给任意 coding agent 的入口说明
├─ LICENSE                   # MIT
└─ README.md
```

## 快速自检（不需要 DSH / OpenCode / LabVIEW 宿主）

```powershell
# 1) DSH 包端到端：doctor / generate / vi_flow 读 / AIXML selftest
node dsh-plugin-labview\docs\check.mjs
# 只用包内 kit（会先把仓库根解析到 dsh-plugin-labview\kit）
$env:LV_REPO_ROOT = "$PWD\dsh-plugin-labview\kit"; node dsh-plugin-labview\docs\check.mjs; Remove-Item Env:\LV_REPO_ROOT

# 2) OpenCode 适配器：注册 18 个工具 + 6 个技能，并真调一次 lv_doctor
node opencode-plugin-labview\check.mjs
# → OPENCODE_PLUGIN_CHECK=PASS tools=18 skills=6 doctor.ok=true problems=0 dshPlugin=0.7.2
```

## 环境要求

- Windows 10/11（真机工具依赖 32 位 `cscript.exe` COM 桥）；纯离线部分为 Python 脚本。
- 64 位 Python 3.10+（含 `numpy`）；真机面板读写额外需要 `pywin32`。
- 真机工具：NI LabVIEW 2025（32 位）已打开，且启用 `工具 → 选项 → VI 服务器 → 启用 ActiveX`。
- Node.js 18+（仅 DSH / OpenCode 适配层与 `check.mjs` 需要）。

## 许可与第三方组件

本项目以 **MIT License** 发布，见 [LICENSE](LICENSE)。

| 组件 | 位置 | 许可 |
|---|---|---|
| AIXML composer（vendored Zuehlke/labview-mcp 的 Python 部分） | `dsh-plugin-labview/kit/lib/labview-mcp/` | MIT，Copyright (c) 2026 Zühlke，见该目录 `LICENSE` |
| pylabview（纯 Python 的 LabVIEW VI/RSRC 读写库） | `dsh-plugin-labview/kit/lib/pylabview/` | MIT，Copyright (C) 2013 Jessica Creighton；Copyright (C) 2019-2020 Mefistotelis，见该目录 `LICENSE` |

LabVIEW 是 National Instruments（NI）的商标。本仓库不包含 LabVIEW 本体；对 NI 安装目录下原厂 VI 的引用只发生在运行时，相关文件未复制进仓库。

`dsh-plugin-labview/kit/docs/` 与 `kit/docs/review/` 保留了开发过程中的研究记录，部分命令示例可能仍带原开发机的路径（`D:\labviewAI`），按你的环境替换即可。
