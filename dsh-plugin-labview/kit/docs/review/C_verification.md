# C. 环境核查与可验证性 / 可复现性评估

> 核查者：env-verifier（独立核查；只读为主，未修改任何源码）
> 核查时间：2026-10-21 23:25–23:45（Asia/Shanghai，本机时钟）
> 对象：`D:\labviewAI` —— "LabVIEW 2025(32 位) + pylabview 纯 Python" 的 VI 生成 / 回提取 / UID / 加载运行闭环
> 方法：只读静态核实 + 无副作用纯 Python 检查（compileall 的 .pyc 用 `PYTHONPYCACHEPREFIX` 重定向到 `%TEMP%`，未污染仓库）；LabVIEW 当前未运行，**未执行任何 COM / VBS / 生成器 / 批处理**
> 一句话结论：**环境"能跑"是实的；但 `batch_20261021_225353.json` 的 27/27 只证明"同机同宿主、单次顺序执行的 27 个用例在那次运行全部通过"，不能证明"可在别的机器/别的 LabVIEW 上复现"，也不能证明"断言里的期望值独立于被验证对象"。**

## 目录

1. [结论速览](#1-结论速览)
2. [环境矩阵](#2-环境矩阵)
3. [静态体检](#3-静态体检)
4. [27/27 基线逐用例复核（证据链解剖）](#4-2727-基线逐用例复核证据链解剖)
5. [可复现性风险表](#5-可复现性风险表)
6. [缺失的验证层级](#6-缺失的验证层级)
7. [L0–L4 验证梯度与 27 用例映射](#7-l0l4-验证梯度与-27-用例映射)
8. [离线自检脚本建议](#8-离线自检脚本建议)
9. [结论：可验证 / 不可验证范围](#9-结论可验证--不可验证范围)
10. [附录：核查命令、未执行项与残留问题](#10-附录核查命令未执行项与残留问题)

## 1. 结论速览

| # | 结论 | 证据强度 |
|---|------|----------|
| 1 | 解释器/第三方库/LabVIEW/cscript 四项环境事实与文档一致，**无"跑不起来"的硬伤** | 强（实测） |
| 2 | **`gen\scripts\gen_verify_vbs.py` 已损坏**：声明 utf-8 但正文是 GBK 且含丢字节的 `?`，`compileall` 直接失败，无法 import | 强（实测 SyntaxError） |
| 3 | **文档里的批处理命令在 GBK(936) 控制台会崩**：`python gen\scripts\batch_run.py run` 在第 7 个用例打印 `²` 时 `UnicodeEncodeError`，崩溃发生在写报告之前，留下半套产物 | 强（实测两层：字符层 + 行为层） |
| 4 | 27/27 是**真实执行**（产物 mtime 22:53:11–22:53:52 顺序推进、0 次重试、两轮独立全量结果 26/27 逐值一致），但**证据链缺 provenance**（无 host/Python/LabVIEW/pylabview 版本记录），且 **2 个用例的期望值来自自引用基线** | 中（可信但要降级表述） |
| 5 | 存在 **3 处写死原项目绝对路径**（`D:\Users\user\Documents\Default Project\...`），换用户名/换机即静默失效 | 强（实测） |
| 6 | 文档引用的 `gen\verify\batch_20261021_210533.json/.md` **不存在**（`ROADMAP_zh.md:4,146`、`B_history_and_mechanisms.md:25,308` 引用） | 强（Test-Path False） |
| 7 | **离线可跑的最低验证级是 L1**：今天已实测成功——对已生成 VI 重新 `readRSRC.py` 提取 + `uid_graph` 结构分析，`objects=57 / dangling=0 / duplicates=0`，与 22:53 报告 `prim_add` 的 `uid.objects=57` 完全一致 | 强（实测复现） |
| 8 | 生成阶段（GEN）不可离线重放：每个 `*_gen.build()` 末尾都调 `normalize_vi()` → `cscript + save_vi.vbs` → 必须 LabVIEW 在跑 | 强（代码路径 + 22:53 事实） |

## 2. 环境矩阵

核查命令统一用 `$py="C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"`。

| 项 | 实测值 | 验证命令 | 判断 |
|----|--------|----------|------|
| Python 版本 | `3.12.10 (tags/v3.12.10:0cc8128, Apr 8 2025) [MSC v.1943 64 bit]` | `& $py -c "import sys;print(sys.version)"` | 满足 `setup_check` 的 `>=3.10` |
| 解释器路径 | `C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe`（64 位） | `where.exe python` | PATH 首个即正式解释器；**第二个是 `...\WindowsApps\python.exe` 应用商店桩**，若 PATH 顺序变化会命中 0 字节别名并弹商店（换机风险） |
| 第三方库 | `pywin32==312`、`pillow==12.2.0`、`lxml==6.1.1` | `& $py -m pip list --format=freeze \| Select-String "pywin32\|Pillow\|lxml"` | 与任务给定事实一致 |
| 测试/静态工具 | `pytest` / `ruff` / `mypy` **均未安装** | `& $py -m pytest --version` 等 | 项目**没有任何可执行的单元测试/静态检查入口**（见 §6） |
| requirements.txt | 仅 `pywin32>=306`、`Pillow>=12.1.0` | `Get-Content requirements.txt` | **无 lxml、无版本锁、无 `python_requires`**；`pylabview` 依赖 lxml 却没声明 |
| LabVIEW | `C:\Program Files (x86)\National Instruments\LabVIEW 2025\LabVIEW.exe`，55,405,112 字节，**文件版本 25.1f0**，32 位 | `Get-Item ...\LabVIEW.exe \| %{$_.VersionInfo.FileVersion}` | 与 `QUICKSTART_zh.md:4` 的 "COM 25.1f0" 一致；**32 位** |
| cscript | `C:\Windows\SysWOW64\cscript.exe`，134,144 字节，10.0.26100.9711 | `Get-Item C:\Windows\SysWOW64\cscript.exe` | 32 位脚本宿主，与 32 位 LabVIEW COM 匹配 |
| LabVIEW 进程 | 0 个 | `(Get-Process LabVIEW -ErrorAction SilentlyContinue \| Measure-Object).Count` → `0` | 与"COM FAIL"事实吻合 |
| 控制台代码页 | `Active code page: 936`，Python `stdout enc=gbk`、`preferred=cp936` | `chcp` + `& $py -c "import sys,locale;print(sys.stdout.encoding)"` | 中文 ok，非 GBK 字符会炸（§3.4） |
| config.json | 4 键：`labview_dir`(绝对)、`pylabview_dir:"lib/pylabview"`(相对)、`cscript`(绝对)、无其它 | `Get-Content config.json` | 见下 |

**`lvibe_config.py` 解析链路**（`gen\scripts\lvibe_config.py`，72 行）：

```
优先级：环境变量 > <包根>/config.json > 硬编码默认值
:19-20  DEFAULT_LABVIEW = C:\Program Files (x86)\National Instruments\LabVIEW 2025
        DEFAULT_CSCRIPT = C:\Windows\SysWOW64\cscript.exe
:36-40  _resolve(v)：相对路径拼 PKG_ROOT（= gen\scripts 的上两级 → D:\labviewAI）
:43-54  pylabview_dir()：PYLABVIEW_DIR > cfg.pylabview_dir(仅当 p.exists()) > lib\pylabview > pylabview
:57-63  labview_dir()：LABVIEW_DIR > cfg.labview_dir > DEFAULT_LABVIEW        ← 不做 exists 校验
:66-72  cscript()：CSCRIPT > cfg.cscript > DEFAULT_CSCRIPT                     ← 不做 exists 校验
```

判断：**config 三键与解析逻辑自洽**，相对路径 `lib/pylabview` 使包可搬移；但 `labview_dir()`/`cscript()` **只解析不验证存在性**，配错时不会在导入期报错，会延迟到 `cscript ... open_vi.vbs` 或 VI 加载时才以 `FileNotFoundError`/超时形式爆（排查成本高）。

`setup_check.py`（2783 字节）核对：`:26-31` 查 Python>=3.10 / pywin32 / Pillow；`:34-45` 用 `lvibe_config` 查 cscript、labview_dir、pylabview 目录；`:47-73` 只有在前面全 OK 时才写 `%TEMP%\lvibe_probe.vbs` 并 `cscript GetObject("", "LabVIEW.Application")` 判 COM（`:56`），`:71-73` 用输出里是否含 `VERSION=` 判定；`:75` 打 `RESULT=`。
→ **本次未运行 `setup_check.py`**：它会写 `%TEMP%` 探测脚本、`GetObject("", ...)` 在部分环境下会**附着甚至拉起** LabVIEW，属于"可能启动宿主"的操作，按任务约束跳过，改为引用已确认事实（仅 "LabVIEW COM / VI Server" 一项 FAIL）。因此"其余 PASS"是二手结论，本次**未亲手复验**。

## 3. 静态体检

### 3.1 语法检查（`compileall`，.pyc 重定向到 %TEMP%）

```
& $py -X utf8 -m compileall -q gen\scripts setup_check.py
*** Error compiling 'gen\scripts\gen_verify_vbs.py'...
  File "gen\scripts\gen_verify_vbs.py", line 3
    """生成 UTF-16 编码的验? VBS（内嵌中文控件名，避开命令行编码问题）
SyntaxError: (unicode error) 'utf-8' codec can't decode bytes in position 26-27: invalid continuation byte
exitcode=1
```

- `gen\scripts` 共 **58 个 .py**，**1 个失败**即上表文件；其余 57 个语法通过。
- `gen_verify_vbs.py` 头部字节实测：`b'#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n"""\xe7\x94\x9f...\xe9\xaa\x8c\xe8\xaf? VBS...'` —— **声明 utf-8、正文是 GBK、且"验"字的第二字节已被替换成 `0x3F('?')`（丢失原字节）**，属不可逆损坏。它能作"生成器"存在纯属侥幸（从未被 import），实际**不可用、不可修（只能重写）**。
- `lib\pylabview` 单独编译 `exitcode=0`，但有 3 条 `SyntaxWarning: invalid escape sequence '\('`（`LVheap.py:1757,1794,1828`），来自上游第三方代码，Py3.12 仍只警告不报错。

### 3.2 模块 import 分级（子进程逐个 `import`，不调 main；23/23 成功）

统一 `& $py -X utf8 -c "import <name>"`：
- **纯文件级、可离线 import（23/23 全 OK）**：`lvibe_config`、`uid_graph`、`structure_kit`、`vi_edit`、`diff_regress`、`wire_oracle`、`t6c_baseline`、`scan_prims`，以及 13 个生成器（`prim_gen/flow_gen/case_gen/call_gen/array_gen/disable_gen/maxmin_gen/nest_gen/backport/loop_gen/subvi_gen/while_gen/file_gen`）+ 入口 `vibe`、`batch_run`。
- 用 AST 对"模块级（非函数/lambda 内）调用"扫描：23 个模块的模块级调用只有 `Path/_lv_cscript/compile/insert/main/exit/resolve/str` 这类**无副作用**项（`main()` 都在 `if __name__ == "__main__"` 下）。
- **唯一需排除的模块：`rot_probe.py`** —— 模块级即调用 `enum_rot()`、`try_get_active()`（ROT 枚举 / `GetActiveObject`），触碰 COM，**本次跳过 import**。
- **区分结论**：`import` 全部不需要 LabVIEW；**调用 `*_gen.build()` 或任何 `run/verify` 入口才需要**。这是做 CI 静态门禁的前提（除已坏的那个文件）。

### 3.3 编码 / BOM / 换行审计（173 个 .py/.vbs/.json/.md/.txt/.bat）

| 项 | 实测 | 影响 |
|----|------|------|
| 非 UTF-8 文件 | **20 个**：19 个 `.vbs` + `gen_verify_vbs.py` | .vbs 被 `cscript` 按**系统 ANSI** 读，zh-CN(936) 下 GBK 正确；**英文系统(CP1252)上中文控件名乱码 → VI 控件找不到 → 运行读数失败** |
| 其中 gbk 可解 | 仅 `gai_test2.vbs`、`save_vi.vbs` | 说明"正常 VBS"确实是 GBK 写的 |
| gbk 也解不开（含丢字节） | **17 个 .vbs** | 这些 VBS 里中文已损坏；若它们承担"按控件名取值"，只能靠编号/UUID 兜底 |
| BOM | 3 个：`docs\QUICKSTART_zh.md`、`gen\scan\vi_list_seed.txt`、`lib\pylabview\pylabview\assets\tom-thumb.txt` | 读取方需 `utf-8-sig`；`lvibe_config.load()` 已用 `utf-8-sig` 防御 |
| 混合 CRLF/LF | **10 个 .vbs**（均"前 7 行 CRLF、其余 LF"） | 被 `cscript` 解析仍正常（VBS 容忍 LF），但不利于 git diff/校验 |
| 纯 CRLF / 纯 LF | 87 / 75 | 仓库无换行规范、无 `.gitattributes`/编辑器配置 |
| 非 ASCII 源码 | **57 / 58 个 .py** | 全部依赖 UTF-8 源；Python3 默认 UTF-8，ok，但与 GBK 控制台组合即 §3.4 |

### 3.4 GBK 控制台编码风险（实测两层证据）

字符层：扫描 `gen\scripts` 全部源码，**cp936 无法编码的字符只有 3 处**：

```
batch_run.py   '²' U+00B2   （用例 desc "sqrt(A²+B²)+C·D"）
flow_gen.py    '¬' U+00AC
t6c_baseline.py '�' U+FFFD
```

行为层：无 UTF-8 环境变量时 `print('中文 → ² · × ≤')` → `UnicodeEncodeError: 'gbk' codec can't encode character '\xb2' in position 5`（exit=1）。

真实后果（在 `batch_run.py:573 print(...)`，`sys.exit(main())` 之前）：

```
& $py gen\scripts\batch_run.py list          # 无 PYTHONUTF8/PYTHONIOENCODING
… 打印到第 7 个用例 flow_multi4 时：
UnicodeEncodeError: 'gbk' codec can't encode character '\xb2' in position 31
exit=1

& $py -X utf8 gen\scripts\batch_run.py list
… 27 行用例，exit=0
```

即：**`PACKAGE_MANIFEST.md:11` / `QUICKSTART_zh.md:86` / `B_history:278` 里的 `python gen\scripts\batch_run.py run` 在新开的 GBK 控制台（cmd/PowerShell 默认）会崩在第 7 例**；崩溃点在 `run_case` 之后、`write_report` 之前 → 已生成约 6 个 VI 但**没有 JSON 报告**，表现为"跑了一半没结果"。`run.bat:3-5` 虽设了 `PYTHONIOENCODING=utf-8/PYTHONUTF8=1`，但**只包装 `vibe.py`，没有 `batch_run.py` 的包装器**。

### 3.5 路径可移植性（写死绝对路径）

```
scan_prims.py:31  READRSRC = Path(r"D:\Users\user\Documents\Default Project\labview-vibe\pylabview\pylabview\readRSRC.py")
wire_dbg.py:8     PYLAB = Path(r"D:\Users\user\Documents\Default Project\labview-vibe\pylabview")
wire_raw.py:12    PYLAB = Path(r"D:\Users\user\Documents\Default Project\labview-vibe\pylabview")
```

+ `config.json:2,:4` 两条绝对路径 + `lvibe_config.py:19-20` 默认值（后者有 env/config 覆盖，可接受；前 3 处**无任何覆盖或容错**，直接 `FileNotFoundError`）。`scan_prims.py` 是"重扫原语库生成 prim_lib.json"的入口 —— 换机后这条**离线重建原语库**的关键路径直接断。

### 3.6 pylabview 依赖与调用方式（隐蔽坑）

- `lib\pylabview\setup.py`：`version="0.1.2"`，上游 `github.com/mefistotelis/pylabview`；**仓库内无 commit hash / 无 vendor 版本记录**，`requirements.txt` 也不含它 → 第三方库版本不可追溯。
- `lib\pylabview\pylabview\readRSRC.py:24-26`：
  ```python
  if __name__ == "__main__":
      # allow execution from CWD, without package install
      sys.path.insert(0, './')
  ```
  即 CLI **必须在 `lib\pylabview` 目录下执行**（`sys.path` 只加 `./`）。实测：
  - 在 `D:\labviewAI` 根直接跑 `python lib\pylabview\pylabview\readRSRC.py -i ...` → `ModuleNotFoundError: No module named 'pylabview'`
  - `cd lib\pylabview` 后再跑 → `rc=0`，产出 11 个文件
  `batch_run.py`/`diff_regress.py` 因为统一走 `subprocess.run(..., cwd=PYLABVIEW_DIR)` 而正常；**但任何照文档手敲命令的人都会踩这个坑**，文档未提示。

### 3.7 模板 / extract / CASES 一致性

- `gen\templates`：17 项 = 14 个 `.vi` + `HOWTO_build_templates.md` + `文件模板_简明搭建指南.md` + `未命名 4.vi`（**孤儿：3 种命名/文档文件混在模板目录**，`未命名 4.vi` 疑为误存）。
- `gen\out` 32 个文件、`gen\extract` 800 个文件、`gen\verify` 99 个文件，**与 `batch_run.py` CASES 的 27 个 `batch_*` 全部对得上，无缺失/孤儿**（`batch_bp_src*`、`batch_*_template` 等非 CASES 目录是历史/模板产物）。
- 模板法用例的 **seed 拷贝时间戳完全一致**：`gen\templates\sub_add_template.vi` 与 `gen\out\batch_subvi_call3_callee.vi` 的 mtime 均为 `2026/10/20 22:28:24` → 确认 `subvi_call3` 的 callee 是**直接拷模板**、本次 22:53 运行未重建它（见 §4.5）。

## 4. 27/27 基线逐用例复核（证据链解剖）

文件：`gen\verify\batch_20261021_225353.json`（22:53:53 落盘）、同名 `.md`；另有 **`batch_20261021_222056.json`（22:20:56，35 分钟前，同样 27/27）** 与 `vibe_smoke_20261021_222001.json`（12/12）。

### 4.1 结构核对（逐字段扫过，无被忽略字段）

```
{"time":"2026-10-21T22:53:53.747076",
 "cfg":{"normalize":true,"extract":true,"gen_retries":1},
 "total":27,"pass":27,
 "cases":[{"name","desc","vi","elapsed",
           "stages":{"gen":{"ok","gen_ok","extract","retries"},
                     "rdx":{"ok","main_xml"},
                     "uid":{"ok","objects","dangling","duplicates"},
                     "run":{"ok","run_ok","got","expect","vectors","runs"}},
           "ok"}]}
```

- 无 `skipped` 字段、无 warning 字段；`pass=27` 与 `cases[].ok` 全 True 一致；**不存在"字段被忽略"的掩蔽**。
- 27 个用例全含 4 个 stage，`run.runs` 均非空、`gen.extract` 路径均存在（缺失路径数 0）。

### 4.2 两轮独立全量运行的差分（比单次报告强得多的证据）

把 22:20:56 与 22:53:53 两份 JSON 逐用例结构比对：

- 用例集合相同（27/27）；
- **结构差异只有 1 处**：`subvi_vilib` 的 `vectors`；
- 其 `expect` 为 `null`、两次 `got` 不同（`14948.684942…` vs 另一值）——因为该用例返回的是"秒数/时间型"浮点，天然不稳定，且 `stage_run` 中 `if ok and exp is not None` 的逻辑使 `expect=null` 时**只校验"能跑"、不校验数值**；
- 其余 **26/27 用例的 `got` 数值逐字节相同**（含数组、浮点、字符串）。

→ 判断：这不是"跑一次自说自话"，而是**两次独立全量执行、结果几乎逐值可重复**。这是本基线最硬的一块证据。

### 4.3 断言质量（能证明什么 / 不能证明什么）

- 共 **59 条 `vectors`**。逐条看：
  - `expect` 为 `null` 的**只有 1 例**（`subvi_vilib`）→ 该用例实际只验"加载+运行不报错"。
  - `expect="file"` 哨兵 1 例（`file_write`）→ 由 `stage_run` 特判为"文件行数/内容匹配"，属弱断言。
  - `array_maxmin`：`expect="5,1,1,0"` 而 `got="5|1|1|0"` → **断言依赖 normalize 归一化层**（逗号→竖线），若归一化改规则，期望值需同步改。
  - `file_read`：`expect` 是一维 `"1,2,3;4,5,6"`，`got` 是 2D 数组 → 同样依赖归一化。
  - `subvi_const` / `subvi_param` 的期望值 **102 / 170 / 119** 来自 `gen\verify\t6c_baseline.json`（mtime `2026/9/27 20:51:50`，762 字节，内容含 `VI_NAME=Point to Distance on Board.vi … OUT1=34 OUT2=102`），其 `vi` 字段指向 **包外** `D:\Users\user\Documents\Default Project\labview-vibe\gen\out\Point to Distance on Board.vi`；`batch_run.py:57-66` 的 `_baseline_end()` 还有**硬编码兜底** `{4:102, 7:170, 6:119}`。
  → 结论：**这 2 例的"正确答案"来自项目自己的历史基线/硬编码，不是独立 oracle**。它们证明"与历史行为一致"，不证明"结果正确"。这是 27/27 含金量最低的部分（约 2/27，按向量算约 3/59）。

### 4.4 是否含人工 GUI 修复 / 时间戳与进程是否吻合

- 全部 27 个 `gen\out\batch_*.vi` 的 mtime 落在 **22:53:11–22:53:52**，按 CASES 顺序逐例 1–3s 推进；报告 json/md 落盘 **22:53:53** → 端到端**单次顺序执行**，无"事后批量补写 mtime"或人工替换迹象。
- 全仓库 **0 个 `.bak` 文件**，没有"改前备份"痕迹。
- **重试推断**：27 例 `elapsed` = 1.1–2.6s、合计 42.3s；而失败重试要付 `+60s`（`batch_run.py:454-469`）→ **本次 0 次重试**，即"没有撞到 COM 瞬时失败"；反过来说，也没有"通过重试掩盖故障"的加分。
- 唯一例外：`batch_subvi_call3_callee.vi` mtime = `2026/10/20 22:28:24`（前一天，见 §3.7），该用例的"callee 由模板拷贝"是**每日构建的复用件**，不是本次产物。

### 4.5 两处证据链瑕疵（必须在引用 27/27 时同时说明）

1. **`gen.extract` 陈旧 4/27**：`file_write`(21:00)、`file_read`(21:00)、`array_maxmin`(10-11 15:19)、`disable`(10-11 09:42) 的 GEN 级提取目录早于本次重建的 VI —— 模板法用例复用**模板的提取目录**，不是本次产物的提取。→ "GEN→extract"这一步对这 4 例不成立，报告里 `gen.extract` 字段不代表"本次 VI 的提取"。
2. **`rdx.ok` 语义被弱化**：`batch_run.py:280-289` 的 `stage_rdx` 只判 `main.xml` **存在**，不做字节/结构 diff。→ 表格里的 "RDX OK" 只证明"产物还能被 pylabview 再解析"，**不等于**文档暗示的"闭环比对通过"。真正的比对在 `diff_regress.py`（差分回归工具），但 22:53 的批处理**没有调用它**。

### 4.6 provenance 缺失（"同机同宿主"无法从证据判断）

- 批处理 JSON 只有 `time/cfg/total/pass/cases`：**无主机名、无 Python 版本、无 LabVIEW 版本、无 pylabview commit、无 config.json 快照、无 OS 版本、无 `cscript` 路径**。
- `vibe_smoke_20261021_222001.json` 有 `"host"` 字段但值为 `null` → 同样不可用。
- → 因此"27/27 是同机同宿主跑的"只能由**旁证**（产物 mtime 链、两轮 26/27 逐值一致、LabVIEW 未运行的环境事实）推出，**不是证据本身自证**。这也意味着：把这份 JSON 拷到别的机器上，无法据此重建当时环境。

### 4.7 27/27 能证明 / 不能证明（一句话版）

| | 能 | 不能 |
|---|---|---|
| 真实执行 | ✅ 单次顺序端到端、0 重试、两轮几乎逐值一致 | ❌ 不证明"任何人按文档重跑都能复现"（文档命令在 GBK 控制台崩，见 §3.4） |
| 覆盖 | ✅ 27 种表达式/结构/子 VI/文件/流程/循环/条件/禁用/数组/双精度路径都被生成→回提取→加载→运行跑了一遍 | ❌ 不证明断言正确性（2 例期望值自引用；1 例 expect=null；多条依赖归一化） |
| 环境 | ✅ 该次运行时有 LabVIEW、有 32 位 COM、路径 config 全部正确 | ❌ 不含 host/Python/LabVIEW/pylabview 版本 → 换机/换版无法归因 |
| 回归性 | ✅ 存在 `diff_regress.py` + 两轮基线可比 | ❌ 22:53 批处理未做结构 diff，`rdx` 只判文件存在；无 golden 归档、无失败最小化重放 |

## 5. 可复现性风险表

| # | 场景 | 失败方式（实测/推断） | 检测手段 |
|---|------|------------------------|----------|
| 1 | 换机（无 LabVIEW） | `import` 全 OK；`*_gen.build()` 卡在 `normalize_vi()` → `cscript save_vi.vbs` 打不开 VI；`cscript` 退出码非 0 或超时（`prim_gen.normalize_vi(timeout=120)`），表现为 `gen_ok=False` 并重试 1 次（+60s）后失败 | `setup_check.py` 的 COM 项；`verify_ran.txt`/产物 mtime |
| 2 | LabVIEW 2024/64 位/未装 | COM 注册表类 `LabVIEW.Application` 的 ProgID 不存在 → `cscript` 报 `0x80040154 Class not registered`（VBS 里 `GetObject` 失败）或 `GetObject("", ...)` 挂起 | `setup_check`；`cscript //Nologo probe_lv.vbs` |
| 3 | 未开 ActiveX/VI Server | `GetObject("", "LabVIEW.Application")` 失败；部分环境下会**拉起 LabVIEW 并弹"是否启用"**导致超时 | `get_vi_version` VBS 输出 `VERSION=` 缺失 |
| 4 | 路径含中文/空格 | 本项目当前位置无中文；但 `cscript`/`GetObject` 对含中文路径的 `-i` 参数在部分 VBS 写法下截断（`verify_*.vbs` 直接拼命令行） | 用 `gen\tmp` 下临时目录跑单例 `diff_regress.py` |
| 5 | User 名不同 | `scan_prims.py:31`、`wire_dbg.py:8`、`wire_raw.py:12` 写死 `D:\Users\user\...` → `FileNotFoundError`；`t6c_baseline.json` 的 `vi` 也指向 `D:\Users\user\...` | `grep -r "D:\\\\Users"`；`Test-Path` |
| 6 | 无管理员/无写权限 | 写 `gen\out`/`%TEMP%`/`gen\extract` 失败 → `PermissionError`；`setup_check` 写 `%TEMP%` 探测脚本失败 | 先跑 `-X utf8 -c "import tempfile;tempfile.NamedTemporaryFile(delete=True)"` |
| 7 | 32 位组件缺失 | `SysWOW64\cscript.exe` 存在但 32 位 VB/OCX 缺失 → `cscript` 报 `0x800A0046`/`0x8007007E` | `setup_check` cscript 项 |
| 8 | 英文系统(CP1252) | 19 个 GBK `.vbs`（其中 17 个已含坏字节）按 ANSI 读 → 中文控件名乱码 → "按名称取值"失败；17 个坏文件连 GBK 都解不开 | `chcp`；`.vbs` 字节编码审计脚本 |
| 9 | GBK(936) 控制台直跑批处理 | `batch_run.py` 打印 `²`（`flow_multi4`）→ `UnicodeEncodeError`，exit 1，**无报告落盘**（§3.4 实测） | 直接跑 `batch_run.py list` 看是否崩在第 7 行 |
| 10 | `readRSRC.py` 从项目根调用 | `ModuleNotFoundError: No module named 'pylabview'`（§3.6 实测） | 必须在 `lib\pylabview` 下执行 |
| 11 | Python 版本升级（3.13+/3.14） | `lxml`/`pywin32` 需重新编译 wheel；`pylabview` 的 `SyntaxWarning` 未来或成错误 | `python -m compileall` |
| 12 | LabVIEW 首次启动/许可证弹窗 | COM 调用挂起直至超时（无统一超时保护，`normalize_vi` 超时 120s 只是部分兜底） | 运行前人工确认"无对话框" |

## 6. 缺失的验证层级

当前闭环：**生成 → 回提取 → UID → 加载 → 运行读数**（均由 `batch_run.py` 串起）。缺的环：

1. **静态 schema 校验**：对 `*_FPHb.xml/*_BDHb.xml` 没有 XSD/字段级 schema 断言；`uid_graph` 只数 `dangling/duplicates`，不校验语义（连线完整性、类型匹配）。
2. **单元测试**：`pytest` 未安装、仓库 **0 个测试文件**；生成器的"参数→XML 片段"映射（如 `flow_gen` 的表达式解析）没有任何隔离测试。
3. **"不启动 LabVIEW"的离线 CI 子集**：今天实测 **L1 可离线跑**（§7），但仓库里没有封装成脚本/CI 任务；`batch_run.py` 也没有 `--dry-run`/`--skip-com` 开关。
4. **golden 文件 diff**：`gen\extract` 下 800 个提取产物没有"金标"快照与 diff 脚本（`diff_regress.py` 只在需要时手工跑单例，未进批处理）。
5. **回归基线存档策略**：`gen\verify` 只有 2 个 22:xx 的 JSON 与若干 `_report.txt`，**无 git、无归档、无命名规范**（`batch_20261021_210533` 的引用已悬空，见 §4/§9）。
6. **失败最小化重放**：有 `diff_regress.py <单 VI>` 可重放单例，但没有"从失败 JSON 一键重放该用例"的入口；失败时仍要人工找命令。
7. **独立 oracle**：期望值部分来自自引用基线（§4.3）；没有"用另一个通道（如 LV 侧算好再写入）交叉验证"的机制。
8. **provenance / 版本锁定**：无 host/版本记录（§4.6）、无 lockfile、`requirements.txt` 不含 lxml 与 pylabview 版本。
9. **编码契约**：UTF-8(.py/.json/.md) 与 GBK(.vbs) 混用，**无 Lint 门禁**阻止再引入 cp936 不可编码字符（§3.4）。

## 7. L0–L4 验证梯度与 27 用例映射

| 级 | 做什么 | 成本 | 无 LabVIEW 可跑 | CI 可用 | 27 用例现状 |
|----|--------|------|-----------------|---------|-------------|
| **L0 静态** | `compileall` 全量 + 关键模块 import + `lvibe_config` 三键解析 + 编码/换行/BOM 审计 + 路径可移植性 grep | 秒级 | ✅ | ✅（需先修 `gen_verify_vbs.py`） | **不通过**：1 个文件损坏（§3.1）；其余 57 个 + 23 个 import 全绿 |
| **L1 纯文件闭环** | 对已有 `.vi`：`readRSRC.py -x` 回提取 → 校验 `main_FPHb.xml/main_BDHb.xml` 存在且可解析 → `uid_graph.analyze` 断言 `dangling==0 && duplicates==0` → 可加 XML 结构/字节 diff | 每例 1–3s，27 例 < 2 分钟 | ✅（今天实测 `prim_add`：`rc=0`、11 文件、`objects=57 dangling=0 dups=0`，与 22:53 报告一致） | ✅（仅需 pylabview + lxml） | 若按此跑 = **27/27 可复现且独立于 LabVIEW**（但需在 `lib\pylabview` 下执行，`VITS` 块仍会退化为 raw，属已知局限） |
| **L2 生成级（不 normalize）** | `*_gen.build()` 构建 XML 后用 pylabview 回提取，**跳过 `normalize_vi()`**，验证"XML 能被解析成合法 VI" | 中（需给生成器加 `--no-normalize` 或 monkeypatch） | ⚠️ 理论上可，需改代码 | 部分 | 现状**直接跳到 L3**：GEN 末尾强制 `normalize_vi()`，所以 22:53 批处理**没有经过 L2** |
| **L3 加载级** | LabVIEW 打开 VI（`open_vi.vbs`/`save_vi.vbs`）不报"损坏/不可执行"，保存 normalize | 高（需 32 位 LabVIEW + COM + 无弹窗） | ❌ | ❌（仅 Windows 自托管 runner） | 27/27 都做了（`gen` stage 的 normalize 即隐含加载） |
| **L4 运行读数** | `run_vi.vbs`/`verify_*.vbs` 执行并断言 `vectors` | 最高（最慢、最易受对话框/超时干扰） | ❌ | ❌ | 27/27 都做了，但断言质量见 §4.3 |

**映射结论**：22:53 的 27/27 = **L3+L4 全量 + L1 仅经 `rdx` 字段的弱形式（只判 `main.xml` 存在）**；**L0 有 1 个红点、L1 未作为独立门禁执行、L2 完全跳过**。今天补测的 L1（`prim_add`）证明"离线可复现"这条路是通的。

## 8. 离线自检脚本建议

目标：**无 LabVIEW 的机器上，10 秒内给出红/绿**。建议放 `gen\scripts\offline_check.py`（本次不写文件）。核心逻辑：

```python
# offline_check.py —— 无副作用：不启动 LabVIEW、不 import rot_probe、不写 gen\
import subprocess, sys, json, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent          # D:\labviewAI
PY   = sys.executable
red  = []

def sh(args, cwd=None):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")

# L0.1 语法：pyc 重定向到临时目录，避免污染仓库
env = {"PYTHONPYCACHEPREFIX": str(Path(tempfile.gettempdir()) / "offline_check_pyc")}
import os; os.environ.update(env)
rc, out = sh([PY, "-X", "utf8", "-m", "compileall", "-q",
              str(ROOT / "gen" / "scripts"), str(ROOT / "setup_check.py")])
if rc != 0: red.append("compileall: " + "\n".join(out.strip().splitlines()[:3]))

# L0.2 关键模块可 import（排除 rot_probe：模块级触碰 COM）
for m in ("lvibe_config", "batch_run", "uid_graph", "diff_regress",
          "prim_gen", "vibe", "wire_oracle", "t6c_baseline"):
    rc, out = sh([PY, "-X", "utf8", "-c", f"import sys;sys.path.insert(0,{str(ROOT/'gen'/'scripts')!r});import {m}"])
    if rc != 0: red.append(f"import {m} 失败")

# L0.3 cp936 不可编码字符（GBK 控制台崩溃隐患）
for p in (ROOT / "gen" / "scripts").glob("*.py"):
    try: t = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError: continue
    for ch in set(t):
        try: ch.encode("cp936")
        except UnicodeEncodeError: red.append(f"{p.name}: 字符 {ch!r} 无法在 GBK 控制台输出")

# L1 纯文件闭环：任取一个已有 VI 回提取 + UID 断言（cwd 必须在 lib\pylabview）
vi  = ROOT / "gen" / "out" / "batch_prim_add.vi"
tmp = Path(tempfile.mkdtemp())
rc, out = sh([PY, "readRSRC.py", "-i", str(vi), "-x", "-m", str(tmp / "main.xml")],
             cwd=ROOT / "lib" / "pylabview")
if rc != 0 or not (tmp / "main_FPHb.xml").exists(): red.append("L1 回提取失败")
sys.path.insert(0, str(ROOT / "gen" / "scripts"))
from uid_graph import analyze, build
_, _, _, _, dang, dup = analyze(build([tmp / "main_FPHb.xml", tmp / "main_BDHb.xml"]))
if dang or dup: red.append(f"L1 UID 异常 dangling={len(dang)} duplicates={len(dup)}")

print("RED" if red else "GREEN"); [print(" -", x) for x in red]
sys.exit(1 if red else 0)
```

要点：`compileall` 的 pyc 必须重定向；`readRSRC` 必须 `cwd=lib\pylabview`；UID 断言只看 `dangling/duplicates`（已知的 `VITS` raw 退化不算失败）；**不 import `rot_probe`**、不调 `main`、不写 `gen\`。

## 9. 结论：可验证 / 不可验证范围

| 范围 | 能否验证 | 依据 / 说明 |
|------|----------|-------------|
| 环境"是否具备运行条件"（Python/库/LabVIEW/cscript/config） | ✅ 可 | §2 全量实测；唯一未亲手复验的是 `setup_check.py` 的整体 PASS/FAIL（跳过原因见 §2） |
| 已生成 VI 的"可解析性 + UID 完整性"（L1） | ✅ 可，且**今天亲手复现** | `prim_add`：`rc=0`、`objects=57/dangling=0/dups=0`，与 22:53 报告一致 |
| 27 个用例"在那次运行中端到端通过" | ✅ 可 | 产物 mtime 链 + 0 重试 + 两轮独立 26/27 逐值一致（§4.2/4.4） |
| 27 个用例"断言全部正确" | ⚠️ 部分 | 2 例期望值自引用（102/170/119）；1 例 `expect=null`；多条依赖归一化（§4.3） |
| "同机同宿主" | ⚠️ 仅旁证 | 报告无 host/版本字段（§4.6） |
| "换机/换 LabVIEW 可复现" | ❌ 不可 | 3 处写死 `D:\Users\user\...`、GEN 依赖 32 位 COM、VBS 依赖 GBK ANSI（§3.5/§5） |
| "按文档命令就能重跑" | ❌ 不可（GBK 控制台会崩在第 7 例） | §3.4 实测 |
| "生成阶段可离线重放" | ❌ 不可 | 所有 `build()` 末尾 `normalize_vi()` → cscript（§4/§7） |
| "L2（生成 XML 不回写 LabVIEW）通过" | ❌ 未验证 | 现有流程跳过 L2（§7） |
| 文档硬指标（27/27、冒烟 12/12、UID 全 0） | ⚠️ 需降级表述 | 27/27 见上；12/12 的 JSON `host=null`；`batch_20261021_210533` 引用悬空 |

**文档引用核对（与实测不一致处）**：

| 引用位置 | 原文 | 实测 |
|----------|------|------|
| `ROADMAP_zh.md:4`、`:146`；`B_history_and_mechanisms.md:25`、`:308` | 引用 `gen\verify\batch_20261021_210533.json/.md` | **不存在**；`gen\verify` 只有 `batch_20261021_222056` 与 `225353` |
| `PACKAGE_MANIFEST.md:4` | "环境自检 PASS" | 当前 LabVIEW 未运行 → COM 项 FAIL；仅"当时"成立 |
| `PACKAGE_MANIFEST.md:11`、`QUICKSTART_zh.md:86`、`B_history:278` | `python gen\scripts\batch_run.py run` | GBK 控制台崩在第 7 例（§3.4） |
| `QUICKSTART_zh.md:4` | "宿主 LabVIEW 2025（COM 25.1f0），回归 27/27 冒烟 12/12" | 25.1f0 ✅；27/27 ✅（降级表述）；12/12 的 host=null |
| `B_history_and_mechanisms.md:319` | setup_check 全 PASS"弱（无落盘日志）" | 一致，且当前 FAIL，无法复验当时 |
| `PACKAGE_MANIFEST.md:28` | `gen/scripts` 80 个文件 | ✅ 80（58 .py + 22 .vbs） |

## 10. 附录：核查命令、未执行项与残留问题

**本次实际执行（全部无副作用，可复现）**：
1. `where.exe python`；`& $py -c "import sys,platform;print(sys.version, sys.executable, platform.architecture())"`；`& $py -m pip list --format=freeze`
2. `Get-Item "C:\Program Files (x86)\National Instruments\LabVIEW 2025\LabVIEW.exe" | %{$_.VersionInfo.FileVersion}`；`(Get-Process LabVIEW).Count`；`chcp`
3. `& $py -X utf8 -m compileall -q gen\scripts setup_check.py`（`PYTHONPYCACHEPREFIX=%TEMP%\pycache_probe_envverifier`）
4. 23 个模块 `python -c "import <m>"` 子进程逐个；AST 扫描模块级调用（排除 `rot_probe`）
5. 173 文件编码/BOM/换行审计；cp936 可编码性扫描；`print('中文 → ² · × ≤')` 反例
6. `python gen\scripts\batch_run.py list`（无 UTF-8）→ 实测 `UnicodeEncodeError`；`-X utf8` → 27 行 exit 0
7. `cd lib\pylabview; python -X utf8 pylabview\readRSRC.py -i gen\out\batch_prim_add.vi -x -m %TEMP%\...\main.xml`（`rc=0`）+ `uid_graph.analyze` 断言
8. 两份 `batch_20261021_22*.json` 逐用例差分；27 个 `batch_*.vi` 的 mtime / `gen.extract` mtime 比对；`Get-ChildItem -Filter *.bak`

**本次未执行（及原因）**：
- `setup_check.py`：写 `%TEMP%` 探测脚本 + `GetObject("", "LabVIEW.Application")` 可能**拉起 LabVIEW**，违反"不启动宿主"约束。
- `vibe.py` / `batch_run.py run` / 任意 `*.vbs` / 生成器 `build()`：会写 `gen\` 并调用 COM。
- `import rot_probe`：模块级 `enum_rot()/try_get_active()` 触碰 COM。
- 未写任何 `gen\` 下文件；`compileall` 的 pyc 通过 `PYTHONPYCACHEPREFIX` 写到 `%TEMP%`，仓库 `gen\scripts\__pycache__` 仍为历史内容（未更新）。

**残留问题（按优先级）**：
1. **P0** `gen\scripts\gen_verify_vbs.py` 已损坏（GBK+丢字节），需重写或从备份恢复；否则 L0 门禁永远红。
2. **P0** 文档的批处理命令在默认 GBK 控制台会崩；**加 `run_batch.bat`**（复用 `run.bat` 的 `PYTHONUTF8=1/PYTHONIOENCODING=utf-8`）或在 `batch_run.py` 开头强制 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`。
3. **P1** 移除 `scan_prims.py:31`、`wire_dbg.py:8`、`wire_raw.py:12` 的写死路径，改用 `lvibe_config.pylabview_dir()`；`t6c_baseline.json` 的 `vi` 字段改为相对路径 + 存在性校验。
4. **P1** `batch_run.py` 的 `rdx` 段升级为真正的结构 diff（复用 `diff_regress.compare_dirs`），否则 "RDX OK" 名不副实。
5. **P1** 批处理 JSON 增加 provenance：`host/os/python/labview_version/pylabview_commit/config_snapshot`。
6. **P2** 把 §8 的离线自检脚本落地为 CI 任务（Windows/MinGW 均可，只需 Python + lxml）。
7. **P2** 修正 4 处悬空文档引用（`batch_20261021_210533`）与 `PACKAGE_MANIFEST.md:4` 的"环境自检 PASS"表述（应写"LabVIEW 运行时 PASS，未运行时仅 COM 项 FAIL"）。
8. **P2** `gen\templates\未命名 4.vi` 与模板目录下的 2 个 `.md` 应移到 `docs\`，避免被当作模板计数。
9. **P3** 统一换行/编码规范（`.gitattributes` + CI 检查），并把 `.vbs` 编码策略写入 README（GBK 仅限 zh-CN ANSI 系统；英文系统需 UTF-16 LE + BOM，`cscript` 可读）。

---

*本文件由 env-verifier 独立核查生成；所有数字均来自本机 2026-10-21 23:25–23:45 的真实命令输出。未修改任何源码，未启动 LabVIEW / COM / VBS。*
