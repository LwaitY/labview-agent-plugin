# 可迁移的真机插件：dsh-plugin-labview-core

**一句话**：把「已经上机跑通」的那几个动作单独做成一个自包含插件，拷到任何一台装了 LabVIEW 2025 的
Windows 上就能用——不需要 labviewAI 仓库、不需要 `pywin32`、不需要 `vi_ir`。

产物（`dist/`）：

| 文件 | 用途 |
|---|---|
| `dsh-plugin-labview-core-0.1.0.zip` | 解压即用的插件目录（12 文件 / 23.5 KB，含 `INSTALL_zh.md`） |
| `dsh-plugin-labview-core-0.1.0.tgz` | npm 形态（11 文件 / 22.1 KB），给 `npm i`/bundle 安装路径用 |

## 为什么它算"独立"

驱动 `dsh-plugin-labview-core/lib/lvcore.py`（+ 同目录 `lv_dialogs.py`）是**打进包里的**，只用标准库：

- 自己拼 VBS、自己起 `SysWOW64\cscript.exe`（LabVIEW 2025 的 Automation 是 32 位，64 位 pywin32 连不上）
- 结果走 UTF-16 文件而不是 stdout（控制台 ANSI 会把中文写花）
- 锁落在 `<工作区>/.labview/labview-core.lock`（临时 VBS / 结果文件在 `<工作区>/.labview/tmp/`，跑完即删），
  不指向任何仓库路径，也不写工作区根目录；可用 `LVCORE_HOME` 覆盖目录
- `vi_ir` 只在 `LV_VI_IR_DIR` 指定时才加载（可选增强，不是依赖）

`index.js` 里也没有 `repoRoot` / `vibe.py` / `batch_run.py` 这类外部引用。

## 七个工具（前缀 `lvc_`，与仓库版 `lv_*` 不冲突）

| 工具 | 干什么 | 上机实测结果 |
|---|---|---|
| `lvc_status` | 实例在不在、桥版本 | `PROBE_OK ok=True VERSION=25.1f0` |
| `lvc_open` | 加载 VI | `LOAD_OK`（坏文件 `code=6559`） |
| `lvc_run` | 设输入 → 跑 → 读输出 | `输入A=3,输入B=5 → 结果=40`；`6,4 → 40` |
| `lvc_read` | 按标签读活值（可选框图） | `PANEL_OK 3 个：输入A=0 输入B=0 结果=0` |
| `lvc_set` | 写一个控件并回读 | 走 `run --set/--get` 同一条通道 |
| `lvc_gate` | 单文件/整目录加载门禁 | `LV_GATE=PASS total=1 fail=0`；坏文件 `FAIL total=3 fail=1`（rc=1） |
| `lvc_dialogs` | 列当前弹窗 | `LV_DIALOGS=0` |

## 独立性怎么证的

把 zip 解到 `%TEMP%\corepack`（仓库之外），用系统 python 跑解压出来的驱动，VI 也从仓库复制到 `%TEMP%\lvc`：

```
PROBE_OK ok=True VERSION=25.1f0
PANEL_OK coretest（2 个）: 输入A = 0 / 结果 = 0
LOAD_OK  C:\Users\user\AppData\Local\Temp\lvc\coretest.vi
LV_GATE=PASS total=1 fail=0
```

`node docs/check.mjs`（包内自检）在设了 `LV_SAMPLE_VI` 后输出
`STATUS {"ok":true,"VERSION":"25.1f0"} / READ {"count":3} / GATE {"ok":true}`，rc=0。

## 怎么装到别的 agent

```powershell
# 解压后，在目标 profile 的 package.json 里加一行（link 指向解压目录）
"dsh-plugin-labview-core": "link:D:/path/to/dsh-plugin-labview-core"
# 或走 npm 形态
#   npm i D:\path\dsh-plugin-labview-core-0.1.0.tgz
# 然后重启 DSH，并开新会话（工具表在会话创建时固定）
```

环境变量：`LV_PY`（python 绝对路径，只当壳）、`LV_VI_IR_DIR`（可选，接离线 IR 拿控件清单/框图）。

## 与仓库版插件的分工

| | 仓库版 `dsh-plugin-labview` | 核心版 `labview-core` |
|---|---|---|
| 前缀 | `lv_*` | `lvc_*` |
| 依赖 | 需要 `<repo>`（`gen/scripts/*`、`tools/*`） | 零外部依赖 |
| 能生成 VI | 能 | **不能**（生成是仓库侧的事） |
| 能跑 47 例回归 | 能 | 不能 |
| 能精确读 | 能（含框图/类型树） | 给标签就能读值；给 `LV_VI_IR_DIR` 才有清单 |
| 适用 | 本机开发 | **交给别人/别的 agent** |

## 测试

```
pytest tests\L0\test_labview_core_plugin.py tests\L0\test_pack_plugin.py -q   # 9 个用例全绿
ruff check tests tools dsh-plugin-labview dsh-plugin-labview-core             # All checks passed!
```

`test_labview_core_plugin.py` 是"可迁移"的合同：一旦有人把 `repoRoot`、`vi_ir` 顶层导入、
硬编码解释器路径加回去，测试立刻红。

## 两个已知的坑

1. `npm pack` 会把 lib 下的 pyc 缓存目录一起收进去（`files: ["lib"]` 是目录级）→ 已加 `.npmignore`，
   打包前顺手删掉这个缓存目录。
2. `ruff check .` 在 `gen/scripts` 有 383 条存量问题（门禁实际只跑 `ruff check tests tools`），与此无关，别顺手去"修"。
