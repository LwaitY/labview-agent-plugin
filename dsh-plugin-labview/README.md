# LabVIEW 控制台（dsh-plugin-labview）v0.7.2

> A DeepSeek Harness (DSH) bundle for NI LabVIEW: 11 `lv_*` tools, 7 `lvc_*` self-contained real-machine core tools, 6 `labview-*` skills and an offline `kit/` (VI read/modify, AIXML composer, plan orchestration, regression). Docs are mainly in Simplified Chinese. MIT licensed.

一个 **DSH 组合包（bundle）**：让 DSH 会话直接驱动 LabVIEW，并把 LabVIEW 的 6 个技能与离线运行用的 `kit/` 一起打包。

> 本目录是 DSH 原生组合包。OpenCode 适配器见 [`../opencode-plugin-labview`](../opencode-plugin-labview/README.md)，其它 agent 的通用用法见仓库根 [README](../README.md)。

- **11 个 `lv_*` 工具**（`index.js`）：仓库/kit 的 Python 入口 + 32 位 cscript COM 桥
- **7 个 `lvc_*` 工具**（`core/`，自包含的真机核心，不依赖仓库）
- **6 个 `labview-*` 技能**（`skills/`，由 `skills.js` 注册进 DSH 技能服务）
- **`kit/`**：`gen/scripts`、`tools`、`components`、`docs`、`lib`（pylabview + vendored AIXML composer）的离线可用快照；没有仓库时自动用它
- `cordis.patch.yml` 插入三行：`labview`（lv_*）、`labview-core`（lvc_*）、`labview-skills`（技能 provider）

## 安装

```powershell
dsh plugin --profile desktop add "<本目录绝对路径>"
# 重启 DSH（或禁用再启用本 bundle），然后开新会话
```

新会话验收：`lv_doctor` → `ok:true, problems:[]`；工具里有 11 个 `lv_*` + 7 个 `lvc_*`；技能里有 6 个 `labview-*`。
详见 `INSTALL.md`（人/agent 通用）与 `AGENTS.md`。

## 工具

### `lv_*`（11）

| 工具 | 作用 | 需要 LabVIEW |
|---|---|---|
| `lv_doctor` | 装完先跑：仓库/python/桥/生成路由/LabVIEW 一次性体检 | 否 |
| `lv_status` | 进程、COM、版本、内存 VI 数 | 否（只读） |
| `lv_generate` | 一句需求 → 真 `.vi`（`offline:true` 纯文件级） | `offline` 否 |
| `lv_open` | 载入 VI | 是 |
| `lv_run` | 运行并读前面板 | 是 |
| `lv_read` | 读前面板 | 是 |
| `lv_set` | 写一个控件并回读 | 是 |
| `lv_flow` | 读/改/验 VI 的流水线（prims/read/wire/unwire/rewire/add-prim/remove-prim/move/set-const/run/apply） | 视 action |
| `lv_aixml` | AIXML lint / generate / export / roundtrip / selftest | 离线除 `verify` |
| `lv_plan` | 一句需求 → 计划 JSON 预览 + `plan_validate` 裁决 | 否 |
| `lv_regress` | 跑 `gen/scripts/batch_run.py` 回归 | 是 |

### `lvc_*`（7，`core/` 自包含）

`lvc_status`、`lvc_open`、`lvc_run`、`lvc_read`、`lvc_set`、`lvc_gate`、`lvc_dialogs`。

### 技能（6）

`labview-interop`、`labview-nl-orchestrate`、`labview-template-extract`、`labview-verify`、`labview-vi-heap`、`labview-vi-read-modify`（每个 `skills/<name>/SKILL.md` + `references/`）。

## 配置与环境变量

| 键 / 变量 | 默认 | 说明 |
|---|---|---|
| `repoRoot` / `LV_REPO_ROOT` | 空 | 仓库根（须有 `gen/scripts/vibe.py`）。查找：环境变量 → 配置 → 插件目录向上 5 层 → 包内 `kit/` |
| `python` / `LV_PY` | `python` | 解释器（依次尝试 配置/`python`/`py -3`） |
| `timeoutMs` | 300000 | 单次命令超时 |

## 前提

- LabVIEW 2025（32 位）已打开并勾选“启用 ActiveX”（仅真机工具需要）。
- 64 位 Python 3.10+（numpy）。`pywin32` 可选。
- 新装或更新后必须**重启 DSH 并开新会话**：工具表在会话创建时固定。

## 自检

```powershell
# 不经过宿主，直接调工具定义（doctor / generate / flow / aixml selftest）
node docs\check.mjs

# 只用包内 kit（不依赖外部仓库）：仓库解析落到包内 kit/
$env:LV_REPO_ROOT = "$PWD\kit"; node docs\check.mjs; Remove-Item Env:\LV_REPO_ROOT
```

## 卸载

Plugin Manager 里禁用或移除本 bundle；`lv_*` 随 `ctx.effect` 注销。

## 说明

- `lv_*` 调 `<repoRoot>` 下的 `tools/` 与 `gen/scripts/`；没有仓库时自动用包内 `kit/`。
- 真机 COM 是 32 位 `cscript` 单实例通道，别并发调用。
- 本包不修改 DSH 自身文件。

## 许可

本项目以 **MIT License** 发布，见 [LICENSE](../LICENSE)。

### 内置第三方组件

| 组件 | 位置 | 许可 |
|---|---|---|
| AIXML composer（vendored Zuehlke/labview-mcp 的 Python 部分） | `kit/lib/labview-mcp/` | MIT，Copyright (c) 2026 Zühlke，见该目录 `LICENSE` |
| pylabview（纯 Python 的 LabVIEW VI/RSRC 读写库） | `kit/lib/pylabview/` | MIT，Copyright (C) 2013 Jessica Creighton；Copyright (C) 2019-2020 Mefistotelis，见该目录 `LICENSE` |

LabVIEW 是 National Instruments（NI）的商标。本仓库不包含 LabVIEW 本体；对 NI 安装目录下原厂 VI 的引用只发生在运行时，相关文件未复制进仓库。
