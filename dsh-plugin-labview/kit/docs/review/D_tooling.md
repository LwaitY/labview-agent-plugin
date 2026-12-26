# D. 工具链 / 插件 / skill / MCP 引入建议

> 目标仓库：D:\labviewAI（pylabview 文件级生成 VI + LabVIEW 2025 32 位 COM 验证，27 用例回归，中文一句话流水线 `gen\scripts\vibe.py`）。
> 本次调研**只读**：未安装/修改环境；标"待核实"的条目需实测后定稿。证据时间：2026-10-21 本机实测。

**目录**：1 [事实基线](#1-事实基线) · 2 [DSH 与自建 skill](#2-ai-侧dsh-能力盘点与自建-skill) · 3 [MCP](#3-mcp-方案要不要建什么怎么防) · 4 [LabVIEW 侧](#4-labview-侧cli--lvcompare--vi-server--gui-自动化的边界) · 5 [最小工程化](#5-最小可行工程化改造12-天) · 6 [三批清单](#6-三批落地清单) · 7 [不要引入](#7-不要引入清单) · 8 [许可风险](#8-版本与许可风险) · 9 [待拍板](#9-需要你拍板的-5-件事) · 10 [附录](#10-附录验收命令与目标目录树)

**一句话结论**：许可不阻塞（pylabview 是 **MIT**）；LabVIEW 侧工具其实**已装好**（LabVIEWCLI + LVCompare）；最该先做的是**git + pytest/ruff + 无 LabVIEW CI**（约 1.5 人日）；MCP 有价值但排在下阶段，且必须先做只读白名单。

---

## 1. 事实基线

| # | 项 | 实测现状（证据） |
|---|---|---|
| 1 | pylabview 许可 | **MIT**（`lib\pylabview\LICENSE`，2013 J. Creighton / 2019-2020 Mefistotelis，0.1.2）；可 fork 可商用，保留版权声明。**不是 LGPL**，许可不是阻塞项 |
| 2 | LabVIEW CLI | **可用**：`C:\Program Files (x86)\National Instruments\Shared\LabVIEW CLI\LabVIEWCLI.exe`；`Operations\` 实测含 `RunVI`、`MassCompile`、`RunUnitTests`、`CloseLabVIEW`、`ExecuteBuildSpec`、`RunVIAnalyzer`、`CoreOperation`、`Utilities` |
| 3 | VI Compare | **可用**：`...\Shared\LabVIEW Compare\LVCompare.exe`（419 KB）+ `supportVIs\_prolvcmp.llb`，不需交互式 LabVIEW 已运行 |
| 4 | git / 测试 / lint / CI | 全部空白：`git` 未初始化；`ruff`、`pytest`、`pre-commit` 未安装；无 `pyproject.toml`/`.pre-commit-config.yaml`/`.github`/`tests/`；"回归"= `batch_run.py` 27 例（`gen\verify\batch_*.json/md`）+ `vibe.py smoke` 12 例 |
| 5 | 解释器 | `python`=3.12.10（在用），`py` 默认 3.14 → 无 pin 可能某天踩空 |
| 6 | 依赖 | `requirements.txt` 仅 `pywin32>=306`、`Pillow>=12.1.0`；**numpy 未使用**（pylabview/gen 脚本 grep 无 numpy）；`jsonschema/pydantic/typer` 恰好已装在 3.12 环境但项目零使用 |
| 7 | 生成物规模 | `gen\extract` 800 文件 3.61 MB、`gen\scan` 64 文件 3.16 MB（单 JSON 最大 968 KB）、`gen\verify` 99 文件、`gen\tmp` 25；`gen\scripts` 98 脚本含 22 个 VBS |
| 8 | 日志 / 错误码 | 纯 `print()` + 手写 `[vibe]`/`[batch]` 前缀，无 `logging`；错误码约定 `VB Err.Number = 5500 + LabVIEW 码`，6503 = LabVIEW 1003（`REPORT.md:1025`） |
| 9 | 最小可测样件 | `gen\out\batch_subvi_call3_callee.vi` 4156 B；`gen\out\batch_prim_add.vi` 4214 B |
| 10 | pylabview 调用方式 | `readRSRC.py` 必须在 `lib\pylabview` 为 cwd（否则 `ModuleNotFoundError: pylabview`）；**提取** `-i <vi> -x -m <out.xml> -v` 会同时落盘 `<out>_BDHb.xml`/`<out>_FPHb.xml` 等；**重建** `-c -m <xml> -i <out.vi>` |

---

## 2. AI 侧：DSH 能力盘点与自建 skill

### 2.1 DSH 实际支持什么

| 能力 | 状态与证据 |
|---|---|
| 用户级 skills | 已启用，扫描 `C:\Users\user\.dsh\skills`；现有 `reverse-engineer-anything\SKILL.md`（24992 B）+ 6 个 `references\*.md`，格式 = frontmatter(`name`/`description`) + 正文 |
| 插件市场 | 3232 个条目（`.dsh\profiles\desktop\.dsh-market\discovery-compatibility-v1.json`，1.08 MB） |
| 多代理 | 已装 `@deepseek-ai/dsh-experimental-agent-team-profile`、`dsh-experimental-auto-review`（`profiles\desktop\package.json` bundles） |
| 会话内编排 | `subagent` / `workflow`（JS：`agent()/pipeline()/parallel()`）/ `spawn_teammate` / `schedule` |
| MCP client | 实现侧含 `@modelcontextprotocol` 依赖，市场有 `@hyzyn/dsh-mcp`；**接入配置未验证（待核实）** |

### 2.2 现成 skill 复核：都不当主力

| skill | 结论 |
|---|---|
| `reverse-engineer-anything` | 边缘有用：只用于分析 LabVIEWCLI/LVCompare 行为、解析 NI 二进制产物，不用于日常生成 |
| `office` / `office-docx` / `office-xlsx` | 可选：把回归矩阵导出 xlsx/docx 给非技术同事，不进流水线 |
| `diagnose-windows-sandbox-acl` | 备用：仅写文件被 sandbox 拒绝时用 |
| `office-recalculate` / `office-export-pdf` | 不需要 |

### 2.3 自建 3 个 DSH skill（目录 + 骨架，每个 ≤100 行）

统一放 `C:\Users\user\.dsh\skills\<name>\SKILL.md`（已确认唯一可加载路径；项目级 skills **待核实**），长文放 `references/`。

```
C:\Users\user\.dsh\skills\
├─ labview-vi-heap\        SKILL.md + references\blocks.md   （VI 堆/块/6503）
├─ labview-verify\         SKILL.md + references\errors.md   （生成→LOAD→RUN→差分）
└─ labview-template-extract\ SKILL.md + references\workflow.md（从已有 VI 提模板）
```

**骨架 A：`labview-vi-heap\SKILL.md`**

```markdown
---
name: labview-vi-heap
description: 读写 LabVIEW VI 二进制堆结构（pylabview/RSRC 块、connector pane、wireTable、6503 类错误）时使用；当用户提到 VI 格式、BDHb/FPHb、堆偏移、块解析、VI 打不开或运行报 6503 时触发。
---

# LabVIEW VI 堆结构速查
## 选路（先定后做）
1. 只读结构 → `python gen\scripts\vi_edit.py dump <vi>`（不起 LabVIEW）
2. 改结构重建 → `python gen\scripts\vi_edit.py wire|unwire|move ...`，产物进 `gen\out\`
3. 证明改动等价 → `python gen\scripts\diff_regress.py <vi> --tag <tag>`

## 硬规则
- 只写 `gen\`；`lib\pylabview` 视为只读（MIT 上游，改动单独 commit 并记原因）。
- "重建后 LOAD=0 但 RUN=6503" 的顺序排查：connector pane 类型映射 → VI 引用路径 → 结构块顺序。
- 错误码换算：`VB Err.Number = 5500 + LabVIEW 码`（6503 = 1003）。

## 已知坑（细节见 references\blocks.md）
- polyIUse 16 端子 + `<vilib>` 链接 OK 仍 6503：类型导入未解决，不要反复试"改 oMId"。
- 库成员 VI 必须在库上下文原位测试，孤立目录会假阴性。
```

**骨架 B：`labview-verify\SKILL.md`**（核心是判定表，别把"LOAD=0"当通过）

```markdown
---
name: labview-verify
description: 生成 VI 后的加载/运行/回归验证闭环；当用户要求"验证一下""跑通""回归"或涉及 LOAD/RUN 判定、cscript/VBS、LabVIEW COM 时触发。
---

# 验证闭环（生成 → LOAD → RUN → 差分）
| 阶段 | 手段 | 通过标准 |
|---|---|---|
| L0 文件级 | `python lib\pylabview\pylabview\readRSRC.py -i <vi> -x -m <out.xml> -v`（cwd 必须在 `lib\pylabview`） | 主 XML 有 `<BDHb>`/`<FPHb>`，`<out>_BDHb.xml` 可解析、无 `BadNode` |
| L1 重建等价 | `python gen\scripts\diff_regress.py <vi> --tag t` | 报告 `equal=true` |
| L2 加载/运行 | `cscript //Nologo gen\scripts\verify_*.vbs <vi> ...` | `LOAD=0` 且 `RUN=0`；6503=类型映射问题 |

## 命令
- 单例 `python gen\scripts\vibe.py run "求 1+2"`；批量 `python gen\scripts\batch_run.py --baseline gen\verify\t6c_baseline.json`
- 无 LabVIEW 时只跑 L0/L1，**不要**把 6503 当回归失败

## 红线
- LabVIEW 未启动先起宿主（`hold_lv.vbs`），验证完关闭，避免残留进程占 3363。
- VBS 必须是 UTF-16；不要把用户输入直接拼进 VBS。
```

**骨架 C：`labview-template-extract\SKILL.md`**（扩展结构最省力的路）

```markdown
---
name: labview-template-extract
description: 从已有 VI 提取可用结构模板并复用到新 VI；当用户说"照这个 VI 做一个""扩展结构""复用模板"时触发。
---

# 模板提取流程
1. `readRSRC.py -i <source>.vi -x -m gen\extract\<tag>\<tag>.xml -v`
2. `vi_edit.py dump` 找目标块与端子 uid
3. 裁成 `gen\templates\<name>.xml`（只留骨架，删示例常量值）
4. `readRSRC.py -c -m gen\templates\<name>.xml -i gen\out\<name>.vi`
5. 走 labview-verify 的 L0→L2

## 注意
- 模板若来自 NI `vi.lib` 示例，**不要提交公开仓库**（见 §8）。
- 命名 `<结构>_<端子数>_<pin类型>.xml`，便于检索。
```

### 2.4 编排：workflow 批量回归 + 失败重放

`workflow` 是"写 JS 扇出多个子代理"，适合"27 用例各跑一遍并汇总失败 top-5"（并行省时、不占主上下文）：

```js
// 每个 VI 一个 agent，只回结构化结果；脚本本身无文件系统访问，agent 负责执行
const cases = ["t1_add","t2_mul","batch_flow_dag","batch_bp_src"];
const rows = await parallel(cases.map(c => () => agent(
  `cd D:\\labviewAI && python gen\\scripts\\batch_run.py --case ${c} --json，只回报 {case, load, run, equal, err}`)));
return rows.filter(Boolean);
```

**不值得**用于单例调试（跨代理往返比直接跑 `vibe.py` 慢）；失败重放先读 `gen\verify\*.json` 再筛，**不要**让子代理各自重跑全部用例（重复启动 LabVIEW）。

---

## 3. MCP 方案：要不要、建什么、怎么防

### 3.1 通用 MCP——不引入

| 候选 | 结论 |
|---|---|
| filesystem MCP | 不要：DSH 已内置 read/write/grep/glob 且按 workspace 沙箱；再挂只会扩大权限面（可读全盘），收益为零 |
| git MCP | 暂不要：git 只在提交/CI 用，`pwsh` 直接调用够；等有 PR 流程再评估 |
| web/search MCP | 不要：已内置 `web_search`/`web_fetch` |

### 3.2 自建 LabVIEW MCP（最小可行接口）

**动机**：现在每次验证都是 `subprocess.run([cscript, vbs, ...])` 起进程、传 UTF-16、解析 `LOAD=`/`RUN=` 文本。常驻 MCP server 可复用 VI 引用、返回结构化 JSON，并把路径/引号/编码从生成器里收走。

```text
客户端 --stdio JSON-RPC--> lv_mcp_server.py (Python 3.12, 单线程 STA, pywin32 已装)
                               ├─ Dispatch("LabVIEW.Application")  ← VI Server
                               └─ 可选 subprocess: LabVIEWCLI.exe -OperationName RunVI/MassCompile
```

| 工具名 | 参数 | 返回 | 安全边界 |
|---|---|---|---|
| `lv_status` | — | `{running, version, port, exe_path}` | 只读，不启动 LabVIEW |
| `lv_launch` | `{timeout_s=60}` | `{running, pid}` | 仅白名单 exe（`...\LabVIEW 2025\LabVIEW.exe`） |
| `lv_open` | `{path, visible=false}` | `{vi_ref, title, fp_terms:[{name,type,uid}]}` | `path` realpath 必须在 `D:\labviewAI` 下、后缀 `.vi`；拒 UNC/`..` |
| `lv_run` | `{vi_ref, inputs, timeout_s=30}` | `{ok, outputs, elapsed_ms, error:{code,msg,source}}` | 串行锁（单实例）；超时 `Abort`；错误码自动 +5500 |
| `lv_read_fp` | `{vi_ref}` | `{controls:[{name,type,uid,value}], indicators:[...]}` | 只读 |
| `lv_save` | `{vi_ref, path?, overwrite=false, confirm?}` | `{saved, path, bytes}` | 默认禁止覆盖输入；覆盖需 `confirm:"SAVE"` |
| `lv_compare` | `{vi1, vi2, mode:"xml"\|"lvcompare"}` | `{equal, first_diff, report_path}` | 默认走 readRSRC XML 差分（不起 LV）；`lvcompare` 才调 exe |
| `lv_close` | `{vi_ref}` | `{closed}` | 只关本进程打开的引用 |
| `lv_quit` | — | `{closed_processes}` | 只杀本 server 启动的 LabVIEW |

**实现原则**：stdio 传输、不开端口、≤10 个工具、全同步；`LV_MCP_READONLY=1` 只暴露 `status/open/read_fp/compare`；`LV_MCP_ROOTS=D:\labviewAI`；`LV_MCP_AUDIT=gen\verify\mcp_audit.log` 记录 path/hash/结果；server 不主动启动 LabVIEW，异常时 `lv_quit` 兜底防 3363 泄漏。

**与现有 VBS 对比**：单次开销从 0.5~2 s 降到首调后 <100 ms；无 UTF-16/引号坑；结构化错误；代价是"进程级失败"变成"服务级失败"（server 崩会带走 VI 引用），且**权限面变大**（能改 VI），必须靠白名单 + 只读模式 + audit。**依赖**：MCP SDK 需安装（本周不装），先写 `lv_mcp_server.py --dry-run`（不碰 LabVIEW、返回假值）用 stdio 手测 JSON-RPC。

---

## 4. LabVIEW 侧：CLI / LVCompare / VI Server / GUI 自动化的边界

### 4.1 LabVIEWCLI（已实测存在，优先于自写 VBS）

| Operation | 用途 | 适用性 | 备注 |
|---|---|---|---|
| `RunVI` | 加载并运行 VI | **高**：L2 可替代 `verify_*.vbs` | 参数名以实际帮助为准（`-VIPath` 必填、等待/超时标志**待核实**） |
| `MassCompile` | 目录级编译 | **高**：CI/本地"全量编译一遍" | 会启动 LabVIEW 实例 |
| `CloseLabVIEW` | 关闭 CLI 拉起的实例 | **高**：清理残留 | 与 `hold_lv.vbs` 并存时别误关用户实例 |
| `RunVIAnalyzer` | 静态分析 | 可选 | 能查坏连线/未连线端子 |
| `RunUnitTests` | 跑 `.lvproj` 单元测试 | 暂缓 | 需 VI 内测试框架（§4.4 已否决） |
| `ExecuteBuildSpec` / `ExecuteScript` | 打包 / 跑 VI Scripting | 不需要 / 可选 | 后者风险高于 COM 直调 |

```bat
set CLI="C:\Program Files (x86)\National Instruments\Shared\LabVIEW CLI\LabVIEWCLI.exe"
%CLI% -OperationName RunVI -VIPath "D:\labviewAI\gen\out\batch_prim_add.vi" -LogToConsole
%CLI% -OperationName MassCompile -Directory "D:\labviewAI\gen\out" -LogFile "D:\labviewAI\gen\verify\masscompile.log"
%CLI% -OperationName CloseLabVIEW
```

### 4.2 LVCompare（语义等价的第二道闸，不替代文件级差分）

- 现有 `diff_regress.py` 已做"提取→重建→再提取→字节/XML 差分"（`CORE_BLOCKS=("BDHb.xml","FPHb.xml")`），是本项目**最稳**判据，保留为默认。
- LVCompare 价值：判断"两个 VI 在 LabVIEW 眼里是否等价"（含 cosmetic），适合评审/交接；不适合 27 用例高频回归（每次起 LabVIEW，慢且依赖 GUI 环境）。
- 命令 `LVCompare.exe <vi1> <vi2> -nobdcosm`；其余忽略标志与报告参数**待核实**（以 `LVCompare.exe -?` 为准）。**下阶段**接入，只对"差分有差异但疑似 cosmetic"的用例跑。

### 4.3 VI Server（ActiveX 32 位）

- 现有 VBS 即此路：`CreateObject("LabVIEW.Application")` → `OpenVIReference/GetControlValue/Run`。
- 关键事实：LabVIEW ActiveX 是**本地服务器（跨进程）**，32 位 LabVIEW 可被 64 位客户端调用；限制是**单实例、必须 STA**，未启动时 COM 会拉起完整 GUI（慢）。
- 建议：不推倒重写，把 22 个 VBS 的公共部分抽成 `gen\scripts\lv_com.py`（`open/run/get_value/close`），VBS 留作兜底；这同时是 MCP 的实现层。Python 侧继续用 pywin32，不引入第三方 `labview` 包（无维护、只包 CLI）。

### 4.4 VI 内单测框架（JKI VI Tester / Caraya）——不引入

它们解决"在 VI 里写断言"，本项目验证点是"生成文件能否加载/运行/等价"，Python 层 pytest 更直接；引入需 VI 内有测试 VI + `.lvproj` + `RunUnitTests` 配合，维护成本 > 收益。许可**待核实**但非决策因素。

### 4.5 GUI 拖拽 / pywinauto——只做兜底

`docs\REPORT.md` 记录过"GUI 拖拽替换坏调用节点"是 6503 的金手指。自动化可行但有硬伤：需前台 GUI、坐标/分辨率/主题漂移、中文控件名易变、失败可能改坏 VI 且难回滚。**不进 CI**；建议把"需要拖拽"的场景收敛成"模板提取 + 同构重建"（§2.3 骨架 C）。

---

## 5. 最小可行工程化改造（1~2 天）

目标：**无 LabVIEW 也能绿**的 CI 基线 + 可回滚的版本管理，约 **1.5 人日**。

| 步骤 | 产物 | 工作量 |
|---|---|---|
| 1 | `git init` + `.gitignore` + 首提交（含 pylabview 来源说明） | 0.5 d |
| 2 | `pyproject.toml` + ruff | 0.25 d |
| 3 | `tests/` L0/L1 用例 + fixtures | 0.5 d |
| 4 | `.pre-commit-config.yaml` | 0.1 d |
| 5 | `.github/workflows/ci.yml`（windows-latest） | 0.25 d |
| 6 | `gen\scripts\lvibe_log.py` 统一日志 | 0.1 d |

### 5.1 `.gitignore`（新建，仓库根）

```gitignore
__pycache__/
*.py[cod]
*.egg-info/
.venv/
gen/out/          # 生成 VI
gen/verify/       # 回归报告（t6c_baseline.json 例外，见下）
gen/extract/      # 提取 XML
gen/edit/  gen/scan/  gen/tmp/  gen/flows/out/
*.lvproj.bak  *.vi.bak  *.aliases  *.lvlps
```

> 入库保留：`gen/manifests/`、`gen/templates/`（审计来源后）、`gen/scripts/`、`gen/flows/*.json`、`docs/`、`lib/pylabview/`（含 LICENSE）；`gen\verify\t6c_baseline.json` 用 `!` 例外保留。

### 5.2 `pyproject.toml`（新建，仓库根）

```toml
[project]
name = "lvibe"
requires-python = ">=3.12"
dependencies = ["pywin32>=306", "Pillow>=12.1.0"]
[project.optional-dependencies]
dev = ["ruff>=0.9", "pytest>=8", "jsonschema>=4", "pre-commit>=3"]

[tool.ruff]
line-length = 100
target-version = "py312"
exclude = ["lib/pylabview", "gen/scan", "gen/extract", "gen/out", "gen/verify", "gen/tmp", "gen/edit"]
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]
ignore = ["E501"]                       # 首周不卡长度，第二周收紧
[tool.ruff.lint.per-file-ignores]
"gen/scripts/*_gen.py" = ["E402"]       # 现有 sys.path 注入顺序

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra -m 'not com'"
markers = ["com: 需要 LabVIEW/COM 的用例", "slow: 秒级以上"]
```

> 首跑 `ruff check --statistics` 预计几十条告警，只修未定义名/未用导入等高危项；**不要**首日 `ruff format` 全仓（27 个脚本会重排成不可 review 的 diff）。

### 5.3 `tests/` 与三个"无 LabVIEW"用例

```
tests\conftest.py  fixtures\batch_prim_add.vi  fixtures\manifests\batch_bp_src.json
tests\schemas\manifest.schema.json  L0\test_extract_xml.py  L0\test_cli_help.py
tests\L1\test_manifests.py  L2\test_lv_run.py（@pytest.mark.com，默认跳过）
```

```python
# tests/conftest.py —— vendored pylabview 与 gen/scripts 进 sys.path（不 pip install）
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
for p in (ROOT / "lib" / "pylabview", ROOT / "gen" / "scripts"):
    sys.path.insert(0, str(p))
```

```python
# tests/L0/test_extract_xml.py —— 断言能解析出 BDHb/FPHb 且布线编码可读（已实测此调用可行）
import subprocess, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "batch_prim_add.vi"
def test_extract_xml(tmp_path):
    xml = tmp_path / "t.xml"
    r = subprocess.run([sys.executable, str(ROOT / "lib" / "pylabview" / "pylabview" / "readRSRC.py"),
                        "-i", str(FIX), "-x", "-m", str(xml), "-v"],
                       cwd=str(ROOT / "lib" / "pylabview"), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "<BDHb>" in xml.read_text("utf-8", errors="replace")
    bdhb = tmp_path / "t_BDHb.xml"          # -x 会同时落盘各 Section 文件
    assert "<compressedWireTable>" in bdhb.read_text("utf-8", errors="replace")
```

```python
# tests/L1/test_manifests.py —— 用已装的 jsonschema 校验 gen/manifests/*.json
import json, pathlib, jsonschema
ROOT = pathlib.Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "tests" / "schemas" / "manifest.schema.json").read_text("utf-8"))
def test_manifests():
    files = sorted((ROOT / "gen" / "manifests").glob("*.json"))
    assert files
    for f in files:
        jsonschema.validate(json.loads(f.read_text("utf-8")), SCHEMA)
```

```json
// tests/schemas/manifest.schema.json 首版：只约束结构（name/fp/objects），不约束数值
{"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
 "required": ["name", "fp", "objects"],
 "properties": {"name": {"type": "string", "pattern": "^[a-z0-9_]+$"},
                "fp": {"type": "object", "additionalProperties": {"type": "integer"}},
                "objects": {"type": "array", "minItems": 1, "items": {"type": "object",
                  "required": ["id", "key"], "properties": {"id": {"type": "string"},
                  "key": {"type": "string"}, "primUid": {"type": "integer"}}}}}}
```

```python
# tests/L0/test_cli_help.py —— CLI 冒烟（不碰 LabVIEW）
import subprocess, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]
def test_vibe_list():
    r = subprocess.run([sys.executable, str(ROOT / "gen" / "scripts" / "vibe.py"), "list"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "run" in r.stdout
```

> L2 统一 `pytestmark = pytest.mark.com`，CI 默认 `-m 'not com'` 跳过；本地 `pytest -m com` 才跑。

### 5.4 `.pre-commit-config.yaml`（新建）

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.9.0            # 待核实最新 tag
    hooks: [{id: ruff, args: [--fix]}, {id: ruff-format}]
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.5.0            # 待核实
    hooks: [{id: check-json}, {id: end-of-file-fixer}]
```

### 5.5 `.github/workflows/ci.yml`（新建）

```yaml
name: ci
on: [push, pull_request]
jobs:
  l0:
    runs-on: windows-latest           # 无 LabVIEW：只跑 L0/L1，不在 CI 跑 L2
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      - run: python -m pip install --disable-pip-version-check ruff pytest jsonschema Pillow
      - run: python -m ruff check gen/scripts
      - run: python -m ruff format --check gen/scripts
      - run: python -m pytest -q tests/L0 tests/L1
      - run: python gen/scripts/vibe.py list
```

> 验收：PR 上 CI 60 s 内全绿；`ruff format --check` 首周可先 `|| true`（记录待办）。`test_extract_xml` 需要 Pillow（`t_ICON.png` 提取）——测试环境装 Pillow 即可，不必 pywin32。

### 5.6 日志 / CLI / 配置 / 依赖复核

| 项 | 建议 | 理由 |
|---|---|---|
| 日志 | 本周加 `lvibe_log.py`（`logging.getLogger("vibe")`，`%(message)s` 保留 `[vibe]` 前缀，`LVIBE_DEBUG=1` 开 DEBUG） | MCP/CLI 复用；不再新增 `[batch]` 前缀 |
| CLI | 保留 argparse（run/list/smoke） | 4 个命令不需 typer，且未进依赖 |
| 配置 | 保留 `lvibe_config.py`；下阶段加 `--config` 覆盖 | pydantic-settings 是纯重写，现阶段无收益 |
| manifest 校验 | 本周 jsonschema（已装） | 14 个 manifest + 98 脚本，格式漂移是最便宜的 bug 来源 |
| 解释器 pin | 本周 `run.bat` 显式 `py -3.12`（若当前靠 PATH 恰好 3.12） | 防某天 `python` 变 3.14 后 pywin32 行为变化 |
| numpy | **不引入** | grep 确认未使用，别为"看起来专业"加依赖 |
| Pillow | 保留，下阶段缩 `>=12.1,<13` | pylabview 图标提取需要，上界防大版本破坏 |
| pywin32 | 保留，下阶段锁 `>=306,<313` | COM 稳定；需与解释器位数匹配（**待核实**当前位数） |

---

## 6. 三批落地清单

### 本周必做（≈1.5 人日，不影响现有流水线）

| # | 事项 | 收益 | 成本 | 风险 | 验收标准 | 命令/文件 |
|---|---|---|---|---|---|---|
| 1 | `git init` + `.gitignore` + 首提交 | 一切改造可回滚 | 0.5 d | 误提交大 JSON（先写 ignore 再 add） | `git log` 有 1 次提交、`git status` 干净、仓库 <20 MB | §5.1 |
| 2 | `pyproject.toml` + ruff（只 check） | 抓未定义名/未用导入 | 0.25 d | 首跑几十条告警需分诊 | `python -m ruff check gen/scripts` 通过或有记录的豁免 | §5.2 |
| 3 | `tests/L0` 两例（extract-xml/cli-help） | 无 LabVIEW 也能发现"生成器炸了" | 0.5 d | 需 Pillow | `python -m pytest -q tests/L0` 全绿 | §5.3 |
| 4 | `tests/L1` manifest schema | 挡格式漂移 | 0.25 d | schema 过严误伤 | 14 个 manifest 全通过 | §5.3 |
| 5 | `.pre-commit-config.yaml` | 提交前自动 lint | 0.1 d | hook 需联网初装 | `pre-commit run --all-files` 通过 | §5.4 |
| 6 | GitHub Actions（L0/L1） | PR 有红绿灯 | 0.25 d | 无 LabVIEW，只能跑子集 | push 后 CI 60 s 内绿 | §5.5 |
| 7 | `lvibe_log.py` 统一 `[vibe]` 日志 | MCP/CLI 可复用 | 0.1 d | 改 print 面大，先接 `vibe.py` | `vibe.py run` 输出格式不变 | §5.6 |

### 下阶段（2~4 周，有 LabVIEW 时）

| # | 事项 | 收益 | 成本 | 风险 | 验收标准 |
|---|---|---|---|---|---|
| 1 | LabVIEW MCP `--dry-run` + pywin32 实现 | 替代 VBS 拼字符串 | 2~3 d | 常驻进程崩溃波及引用 | 9 个工具 dry-run 下 JSON-RPC 调通；只读模式通过 |
| 2 | `lv_compare` 接 LVCompare（`-nobdcosm`） | 捕捉 cosmetic 差异 | 0.5 d | 每次起 LabVIEW，慢 | 对 1 个已知差异用例产出 report |
| 3 | LabVIEWCLI `RunVI` 替代 L2 的 `verify_*.vbs` | 少维护 22 个 VBS | 1 d | CLI 参数待核实 | 3 个用例 LOAD/RUN 与 VBS 一致 |
| 4 | workflow 批量回归 + 失败重放 | 27 例并行、汇总省上下文 | 0.5 d | 子代理重复启动 LabVIEW | 汇总表含 case/load/run/err，全量耗时下降 |
| 5 | `tests/L2`（com 标记）+ fixtures 扩充 | 覆盖运行语义 | 1 d | 无 LabVIEW 时长期 skip 易腐化 | 本地 `pytest -m com` 全绿；CI 仍只跑 L0/L1 |
| 6 | `gen\scripts\lv_com.py` 抽公共 COM | 22 个 VBS 公共逻辑归一 | 1 d | 一次改全量，需跑满回归 | `batch_run.py` 27 例全过 |
| 7 | `ruff format` 全仓（先 `--diff` 评审） | 统一风格 | 0.5 d | 大 diff 不可 review | 单独"仅格式化"提交 |

### 暂缓（写进 backlog，不排期）

| 事项 | 理由 |
|---|---|
| JKI VI Tester / Caraya | 验证语义在 Python 层，VI 内断言无增量价值 |
| pywinauto UI 自动化 | 需前台 GUI、坐标漂移、失败会改坏 VI |
| pydantic-settings / typer / git MCP | 现方案够用，纯重写或扩权无收益 |
| OpenG / VIPM 包 / VS Code LabVIEW 扩展 | 引入即锁 LabVIEW 环境，与"纯 Python 生成"路线冲突 |
| 自研 `.lvproj` 解析 / full RSRC 重写器 | 当前无需求；pylabview 的 extract/create 就是底座 |

---

## 7. 不要引入清单

| 工具/方案 | 一句话理由 |
|---|---|
| Docker 跑 LabVIEW | Windows-only + 需 NI 授权 + 32 位 ActiveX/GUI 不可用，镜像里跑不了验证 |
| Linux CI 直接生成并验证 VI | 生成可以（pylabview 纯 Python），**验证不了**；CI 只能 L0/L1，别假装跑 L2 |
| 换掉 pylabview（新版 fork / 其它 VI 库） | 现 fork 已支撑 27 用例；换库=重做未知数，收益为 0 |
| LabVIEW NXG / gRPC | NXG 已停更；gRPC 不覆盖 32 位/COM 场景，且已有 COM 通路 |
| `mypy --strict` 立刻上 | 98 个脚本、大量 `Any`，首日上千错误；先 ruff 抓运行时 bug |
| poetry / pdm / tox / Makefile | Windows 上 uv 已装、CI 用 pip；Makefile 在 PowerShell 是负资产 |
| 自研 GUI/Web 低代码编辑器 | 瓶颈是"生成正确"不是"界面好看" |
| 联网 LLM 直调生成 VI | 不可复现、不可回归；中文一句话已本地闭环 |
| numpy 加速 / Pillow 替代 | 无热点，依赖越少越好 |
| 把 `gen\scan\*.json` 大台账入库 | 单文件 968 KB、可脚本再生，拖垮 clone 与 diff |

---

## 8. 版本与许可风险

| 组件 | 许可/版本 | 风险 | 措施 |
|---|---|---|---|
| pylabview（`lib\pylabview`） | **MIT**，0.1.2，上游 2020 后停更 | 无 git → 无法追溯 fork 改动；上游不修新格式 | 首提交写 `lib\pylabview\UPSTREAM.md`（来源/日期/改动）；保持只读目录 |
| Pillow | HPND，`>=12.1.0` | 大版本 API 变更 | 锁 `>=12.1,<13` |
| pywin32 | PSF 系，312 | 与解释器位数绑定；跨位数 COM 需实测 | 锁 `>=306,<313`；`setup_check.py` 记位数 |
| LabVIEW 2025（32 位） | 商业许可 | 32 位构建在新版中逐步退场（**待核实**） | 记录 `25.1f0`；CI 不依赖；产物标注版本 |
| LabVIEWCLI / LVCompare | 随开发版安装，NI EULA | 需有效许可；无头环境需 GUI 会话 | 只在本地/自托管跑 L2，不塞公共 runner |
| **`vi.lib` 提取的模板** | NI 示例/库内容 | 提交公开仓库可能违反 NI 条款 | 审计 `gen\templates\`（17 项）来源；NI 来源**不入库**，改自建空模板；内部仓库加说明 |
| Caraya / JKI VI Tester / OpenG | **待核实** | 引入即锁 LabVIEW 环境 | 均不引入，不阻塞 |

---

## 9. 需要你拍板的 5 件事

1. **git 远端放哪**（GitHub 私有 / 内网 GitLab / 只本地）？决定 CI 用 GitHub Actions 还是自托管 runner。
2. **是否允许"下阶段"安装 dev 依赖**（ruff/pytest/pre-commit/mcp）？本次已按约束未安装。
3. **L2（LabVIEW 运行）是否只允许本地/自托管**（推荐），还是允许某台 Windows runner 挂 LabVIEW 许可？
4. **`gen\templates\` 哪些来自 NI `vi.lib`**？若含 NI 内容，是否接受"只内部仓库、不公开"？
5. **MCP 是否值得做**：若只本机用 CLI + workflow 就够，可把 MCP 从"下阶段"降为"暂缓"。

---

## 10. 附录：验收命令与目标目录树

```text
# 无 LabVIEW 的三条验收（本周完成后应全绿）
py -3.12 -m pytest -q tests/L0 tests/L1
py -3.12 -m ruff check gen/scripts
py -3.12 gen\scripts\vibe.py list
# 有 LabVIEW 时（下阶段）
py -3.12 -m pytest -q -m com tests/L2
```

```text
D:\labviewAI\
├─ .github\workflows\ci.yml        (新)   ├─ pyproject.toml        (新)
├─ .gitignore                      (新)   ├─ .pre-commit-config.yaml (新)
├─ tests\{conftest.py,L0,L1,L2,schemas,fixtures}  (新)
├─ gen\scripts\lvibe_log.py        (新)   ├─ gen\scripts\lv_com.py    (下阶段)
├─ gen\scripts\lv_mcp_server.py    (下阶段，先 --dry-run)
└─ docs\review\D_tooling.md        (本文)
```

> 复核：本文路径均已实测存在（`LabVIEWCLI.exe`、`LVCompare.exe`、`lib\pylabview\LICENSE`、`readRSRC.py` 参数与 `t_BDHb.xml` 产物、`gen\manifests\*.json`、`gen\out\batch_prim_add.vi`）；标"待核实"的项需你拍板后实测补全。
