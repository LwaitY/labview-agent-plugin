# 安装（人 / agent 通用）

这个包是 **DSH（DeepSeek Harness）组合包**，同时把 LabVIEW 的 6 个技能和运行用的 Python `kit/` 一起带上。装一次就同时得到：

- 11 个 `lv_*` 工具（生成 / 打开 / 运行 / 读 / 写 / vi_flow / AIXML / 计划 / 回归）
- 7 个 `lvc_*` 工具（自包含真机核心：状态 / 打开 / 运行 / 读 / 写 / 加载门禁 / 弹窗）
- 6 个 `labview-*` 技能（由插件的 skill provider 注册，无需手动拷到 `~/.dsh/skills`）
- 自带 `kit/`（tools、gen/scripts、components、lib/pylabview + vendored AIXML composer、docs）；插件默认仓库路径都找不到时自动用它。

## 1. 依赖

| 依赖 | 何时需要 | 说明 |
|---|---|---|
| Windows + DSH 0.2.x | 始终 | 本包是 DSH bundle（`package.json` 的 `dsh.bundle.patch`） |
| 64 位 Python 3.10+（numpy） | lv_* 工具、离线生成 | 插件用 `LV_PY` / 配置 `python` / `python` / `py -3` 依次探测 |
| LabVIEW 2025（32 位，开着，启用 ActiveX） | 真机工具（全部 `lvc_*`，及 `lv_open/run/read/set/status` 等） | 不启动、不关闭你的 LabVIEW |
| 32 位 `cscript.exe` | 真机工具 | Windows 自带（SysWOW64） |

纯离线（`lv_aixml lint/generate/export/selftest`、`lv_plan`、`lv_generate offline:true`、`lv_doctor` 的仓库/路由检查）不需要 LabVIEW。

## 2. 在 DSH 上安装 / 更新

把整个 `dsh-plugin-labview/` 目录放到任意可读位置（本仓库里就是 `D:\labviewAI\dsh-plugin-labview`），然后：

```powershell
# 当前机器：更新已安装的 labview 插件（profile 名默认 desktop；另一个常见值是 default）
dsh plugin --profile desktop add "<绝对路径>\dsh-plugin-labview"

# 只检查层是否生效（不启动 GUI）
dsh --profile desktop --dump-config | Select-String "labview"

# 安装/更新后必须重启 DSH（或禁用再启用该 bundle），然后开一个新会话：
#   - 工具表在会话创建时固定，旧会话看不到新工具
```

装好后在一个新 DSH 会话里验收：

1. 调 `lv_doctor`：`ok:true` 且 `problems:[]`；`repo` 指向仓库或包内 `kit`。
2. 工具清单里有 11 个 `lv_*` 与 7 个 `lvc_*`。
3. 技能清单里有 6 个 `labview-*`（来自本 bundle 的 `labview-bundled` provider）。

## 3. 其它 agent 框架（Claude Code / Codex / 其它）

- 把 `skills/labview-*` 整个目录复制到该 agent 的技能根（例如 `~/.claude/skills/`、项目 `.agents/skills/`、`~/.dsh/skills/`）。
- 直接跑 Python 入口时 `cd kit` 即可：`python tools/aixml.py ...`、`python gen/scripts/vibe.py ...`、`python tools/northstar_orchestrate.py ...`。
- 设 `LV_REPO_ROOT=<已有 labviewAI 仓库>` 可覆盖内置 kit；设 `LV_PY=<python.exe>` 指定解释器。

## 4. 换机器 / 配置

配置（`cordis.patch.yml` 的 `config`）与环境变量：

| 键 / 变量 | 默认 | 作用 |
|---|---|---|
| `repoRoot` / `LV_REPO_ROOT` | 空 | 仓库根（须有 `gen/scripts/vibe.py`）。查找顺序：环境变量 → 配置 → 插件目录向上 5 层 → 插件自带 `kit/` → `D:\labviewAI` |
| `python` / `LV_PY` | `python` | 解释器；`LV_PY` 优先 |
| `timeoutMs` | 300000 | 单次命令超时 |

`kit/` 是裁剪过的仓库快照：`gen/scripts`、`tools`、`components`、`docs`、`lib`（pylabview + vendored labview-mcp AIXML composer）。生成物写进 `<repoRoot>/gen/out` 等相对路径，保持原项目约定。

## 5. 自检

```powershell
# 离线体检（不需要 LabVIEW）
python dsh-plugin-labview\tools\pack_plugin.py --selftest
node dsh-plugin-labview\docs\check.mjs        # 需要 python + LabVIEW 视环境而定
```

## 6. 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| 没有 `lv_*`/`lvc_*`/技能 | 旧会话 | 重启 DSH 并新开会话 |
| `lv_doctor` 的 problems 里有 “找不到 gen/scripts/vibe.py” | 没配 repoRoot 且包内 kit 被删 | 设 `LV_REPO_ROOT` 或恢复 `kit/` |
| `attached:false` / `429 不能创建对象` | LabVIEW 未开 / ActiveX 未启用 / 32 位 COM 注册异常 | 开 LabVIEW 2025 32 位并启用 ActiveX；必要时重注册 LabVIEW.exe 的 LocalServer32 |
| `lv_aixml` 报缺 composer | `kit/lib/labview-mcp` 不全 | 从包重新解压，勿删 `kit` |
