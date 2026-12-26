# AGENTS.md — dsh-plugin-labview

这是给其它 coding agent 的**一页说明**：这个目录是一个 DSH bundle 插件 + 6 个 LabVIEW 技能 + 自包含 Python kit。

## 你要做什么

1. 确认环境：Windows；`python --version` 为 64 位 Py3.10+；真机操作需 LabVIEW 2025（32 位）已打开并启用 ActiveX。
2. 安装/更新进 DSH：

   ```powershell
   dsh plugin --profile desktop add "<这个目录的绝对路径>"
   ```

   然后重启 DSH / 禁用再启用该 bundle，并**新开会话**。
3. 在新会话验收：`lv_doctor` 返回 `ok:true`、`problems:[]`；工具里有 11 个 `lv_*` 和 7 个 `lvc_*`；技能里有 6 个 `labview-*`。
4. 非 DSH 的 agent：把 `skills/labview-*/` 拷到你的技能目录；要跑脚本就 `cd kit`，用 `python tools/aixml.py …`、`python gen/scripts/vibe.py …`。

## 重要约定（别踩坑）

- `lv_*` 工具依赖 `<repoRoot>`：环境变量 `LV_REPO_ROOT` → 插件配置 → 向上查找 → 本包 `kit/`。不要删 `kit/`。
- `lv_aixml` 的离线 composer 在 `kit/lib/labview-mcp`；`vi_ir` 依赖 `kit/lib/pylabview`。
- `lv_plan` 只做确定性编排 + `plan_validate.py` 裁决，不产生自然语言“PASS”。
- 真机调用不要并发（32 位 cscript COM 是单实例锁）。
- 修改 `index.js`、`skills.js` 后要重启 DSH 才生效；工具表按会话固定。
- 自检：`python docs/check.mjs` 不适用；用 `node docs/check.mjs`（Node 需要能 import 本包），或新会话里调 `lv_doctor`/`lvc_status`。

## 目录

| 路径 | 内容 |
|---|---|
| `index.js` | 11 个 `lv_*` 工具（spawn Python 调 kit） |
| `skills.js` | 6 个技能注册到 DSH skills 服务 |
| `skills/` | `labview-*` 技能（SKILL.md + references） |
| `core/`、`core/lib` | 7 个 `lvc_*` 工具 + `lvcore.py` / `lv_dialogs.py` |
| `lib/bridge.py` | 32 位 cscript COM 桥 |
| `kit/` | 离线可用 kit：`tools/` `gen/scripts/` `components/` `docs/` `lib/` |
| `cordis.patch.yml` | 三条插入行：`labview`、`labview-core`、`labview-skills` |
| `locale/`、`icon.svg`、`docs/` | DSH 展示与详细说明 |
