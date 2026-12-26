# opencode-plugin-labview

把 [dsh-plugin-labview](../dsh-plugin-labview/) 里的 LabVIEW 能力接到 **OpenCode**（V2 插件 API）：
11 个 `lv_*` 工具 + 7 个 `lvc_*` 工具 + 6 个 `labview-*` 技能（共 18 个工具、6 个技能）。

它是一层薄适配器，工具定义和技能全部复用同级 `../dsh-plugin-labview/`（当前对齐 **v0.7.2**），本目录只做注册
（`ctx.tool.transform` / `ctx.skill.transform`）。插件升级后无需改适配器：工具/技能在加载时从同级目录读取；升级后跑一遍自检确认清单没变即可。

## 同步记录

- **v0.1.2（2026-12-26）**：`execute` 返回紧凑 JSON（`content` 不再带缩进空白，与 dsh-plugin-labview 的渲染一致）；
  同步对齐 `dsh-plugin-labview` **v0.7.2**（新增 `lv_plan`、AIXML 中文标签修复、默认 `repoRoot` 改为自动探测、紧凑输出）。
- v0.1.1：工具 18 个（11 `lv_*` + 7 `lvc_*`）、技能 6 个；`check.mjs` 改为**精确比对** 18 个工具名（插件增删工具会报红）并打印同级插件版本。
- AIXML 中文标签修复在 `dsh-plugin-labview/kit/lib/labview-mcp/scripts/aixml-pylabview/`（CP936/系统代码页）；`lv_aixml` 每次调用都会重新起 Python，自动用上新代码。

## 安装

在 `~/.config/opencode/opencode.json`（Windows：`C:\Users\<你>\.config\opencode\opencode.json`）的 `plugins` 数组里加一项
（把路径换成你本机这份仓库的绝对路径）：

```jsonc
{
  "plugins": [
    { "package": "D:/path/to/labview-agent-plugin/opencode-plugin-labview" }
  ]
}
```

保存后 OpenCode 会热加载（无需重启）。如果一直没出现工具，开新会话或执行 `/reload`。

> 本目录必须和 `dsh-plugin-labview/` 保持同级（适配器 import `../dsh-plugin-labview/index.js`、`core/index.js`、`skills.js` 并读取 `../dsh-plugin-labview/skills`）。

可选 `options` 会原样传给 `dsh-plugin-labview` 的 `buildToolDefinitions`：

```jsonc
{
  "package": "D:/path/to/labview-agent-plugin/opencode-plugin-labview",
  "options": {
    "repoRoot": "D:/path/to/labview-agent-plugin/dsh-plugin-labview/kit",
    "python": "python",
    "timeoutMs": 300000
  }
}
```

| 选项 | 默认 | 说明 |
|---|---|---|
| `repoRoot` | 自动探测（同级 `dsh-plugin-labview/kit` 或外部仓库） | 仓库根，须含 `gen/scripts/vibe.py`；也可用环境变量 `LV_REPO_ROOT` 覆盖 |
| `python` | `python` | 64 位 Python 3.10+；`LV_PY` 优先 |
| `timeoutMs` | `300000` | 单次调用超时 |

## 前提

- Windows，64 位 Python 3.10+（`numpy`），32 位 `cscript.exe`（系统自带）。
- 真机工具（`lvc_*`、`lv_open/run/read/set/status`）需 LabVIEW 2025（32 位）开着并启用 ActiveX；离线工具（`lv_doctor`、`lv_generate offline:true`、`lv_plan`、`lv_aixml lint/generate/...`）不用 LabVIEW。
- 不要并发调真机工具（32 位 COM 单实例锁）。

## 自检

```powershell
node opencode-plugin-labview/check.mjs
# OPENCODE_PLUGIN_CHECK=PASS tools=18 skills=6 doctor.ok=true problems=0 dshPlugin=0.7.2
```

装进 OpenCode 后可以：

```powershell
opencode debug skill | Select-String labview-   # 6 个技能
```
