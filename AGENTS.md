# AGENTS.md — labview-agent-plugin

给任何在本仓库工作的 coding agent 的入口说明（DSH / OpenCode / Claude Code / Codex / 其它能读文件与执行命令的 agent）。

## 这是什么

- `dsh-plugin-labview/`：DSH 原生 bundle（Node 适配层 `index.js` + `core/` + `skills/` + `lib/bridge.py`）**以及**可独立运行的 LabVIEW 内核 `kit/`（Python）。
- `opencode-plugin-labview/`：OpenCode V2 插件适配器，薄层复用同级 `dsh-plugin-labview/` 的 18 个工具定义与 6 个技能。
- 详细说明看根 [README.md](README.md) 与各子目录 README / INSTALL。

## 路径速查

| 内容 | 位置 |
|---|---|
| 6 个技能（Agent Skills，`SKILL.md` + `references/`） | `dsh-plugin-labview/skills/labview-*/` |
| Python 工具（VI 读改、AIXML、计划编排、生成） | `dsh-plugin-labview/kit/tools/`、`kit/gen/scripts/` |
| 真机 COM 桥（32 位 cscript） | `dsh-plugin-labview/lib/bridge.py`、`core/lib/lvcore.py` |
| 组件/模板/契约 | `dsh-plugin-labview/kit/components/`、`dsh-plugin-labview/kit/docs/` |
| 离线自检 | `node dsh-plugin-labview/docs/check.mjs`、`node opencode-plugin-labview/check.mjs` |

## 作为使用者接入

- **DSH**：`dsh plugin --profile <profile> add "<绝对路径>/dsh-plugin-labview"`，重启并新开会话；`lv_doctor` 返回 `ok:true, problems:[]` 即装好。
- **OpenCode**：在 `opencode.json` 的 `plugins` 加 `{ "package": "<绝对路径>/opencode-plugin-labview" }`（它必须与 `dsh-plugin-labview/` 同级）；`node opencode-plugin-labview/check.mjs` 应为 `OPENCODE_PLUGIN_CHECK=PASS tools=18 skills=6 …`。
- **其它 agent**：先读对应的 `dsh-plugin-labview/skills/labview-*/SKILL.md` 再动手；纯脚本用法 `cd dsh-plugin-labview/kit` 后跑 `python -X utf8 tools/aixml.py …`、`python -X utf8 gen/scripts/vibe.py …`、`python -X utf8 tools/northstar_orchestrate.py --req "…"` 等。设置 `LV_REPO_ROOT` 可指向自己的 labviewAI 工作区（须含 `gen/scripts/vibe.py`）。

## 规则

- **不要编造能力**：`lv_plan` 只产出计划预览，最终以 `plan_validate.py` 的裁决为准；不要手写“PASS”。
- **契约优先**：生成/改 VI 后先过离线门禁（`LOAD_OK` / 差分 / `selftest`），真机测试是另一层证据；未验证的结论明确标为未验证。
- **真机工具不要并发**：32 位 COM 是单实例锁；LabVIEW 2025（32 位）需已打开并启用 ActiveX。
- **生成物写到 `gen/tmp` / `gen/out`**：不要提交临时产物；仓库的 `.gitignore` 已忽略 `gen/tmp`、`gen/out` 与 `kit/gen/*` 运行输出。
- **不要改 `kit/lib/labview-mcp` 上游代码**充当本项目修复（vendored 第三方，见其 LICENSE）；需要改的行为放在 `kit/tools` 或 `kit/gen/scripts`。
- 修改 `dsh-plugin-labview/index.js`、`skills.js` 或 `opencode-plugin-labview/index.js` 后，需要重启 DSH / 重新加载 OpenCode 并新开会话才生效。
