# M0 修复套件结果：可编译 / 可跑 / 可验证（第一阶段）

> 执行者：env-verifier（Team Lead 指派 task-5）
> 基线：`0a562d1`（main）；本报告所有时间戳取自**本机系统时钟**（2026-10-22 12:33 左右，与任务书里 10-21 23:25 不同，说明系统时钟被调整过，引用时以命令输出为准）
> 目的：把 `docs/review/C_verification.md` 里"可验证性"的头两条 P0 堵上，并给出**不需要 LabVIEW、可以进 CI** 的门槛命令
> 范围：只改 4 类文件——入口打印、坏掉的 VBS 生成器、两个自检工具、本报告；**未改**任何生成器/模板/`config.json`/`batch_run` 业务逻辑

---

## 0. 摘要

| # | 问题（出处） | 状态 | 一句话证据 |
|---|---|---|---|
| 1 | `gen\scripts\gen_verify_vbs.py` 在 UTF-8 解释器下**无法编译/import**（C_verification §2.1） | ✅ 已修 | `python -m compileall gen\scripts` rc=0；`--selftest` → `SELFTEST=MATCH lines=38/38` |
| 2 | `chcp 936` 下 `batch_run.py list` / `vibe.py` 打印到 `² ¬ →` 即 `UnicodeEncodeError` 退出（C_verification §2.4） | ✅ 已修 | HEAD 原版 rc=1、6 行后崩；修复后 rc=0、27 行、无 stderr |
| 3 | 无统一"环境自检"，换机/换宿主后失败点全靠猜 | ✅ 新增 | `tools\env_report.py` → `ENV_REPORT=PASS fails=0 warns=5` |
| 4 | 无语法/编码全量门禁 | ✅ 新增 | `tools\compileall_check.py` → `1126/1126 .py 编译通过，失败 0` |
| 5 | GBK 修复本身缺少可重跑断言 | ✅ 新增 | `tools\gbk_console_test.py` → `6/6 PASS` |

验收口径（本轮自定，可复用）：**改动入口打印后，必须有 A/B 对照；改动编码相关文件后，必须有"归一化后逐行相同"的断言；两个工具必须退出码可判**。

---

## 1. 基线：改动前确实存在的两个真故障

```powershell
# 1) 语法检查（改前）
& $py -X utf8 -m compileall -q gen\scripts ; $LASTEXITCODE
# -> 1，唯一失败：
#    File "gen\scripts\gen_verify_vbs.py", line 3
#    """生成 UTF-16 编码的验证 VBS（内嵌中文控件名，避开命令行编码问题）
#    SyntaxError: (unicode error) 'utf-8' codec can't decode bytes in position 26-27
```

```powershell
# 2) 936 控制台（改前，HEAD 版脚本）
cmd /c "chcp 936 >nul & python gen\scripts\batch_run.py list"
# -> rc=1，已打印 6 行后：
#    UnicodeEncodeError: 'gbk' codec can't encode character '\xb2' in position 31
```

两个故障的共同点：**都不需要 LabVIEW 就能复现**，因此它们是 M0 可以闭环的部分；需要 COM 的部分（27 例回归）M0 不承诺。

---

## 2. P0-1：`gen_verify_vbs.py` 字节级损坏 → 已重写修复

### 2.1 根因（损坏是"损失性"的，但只坏了一个字节）

实测原始字节（`%TEMP%\gen_verify_vbs.py.broken.bak` 前 80 字节，hex）：

```
...  UTF-16 e7 bc 96 e7 a0 81 e7 9a 84 e9 aa 8c e8 af 3f ...
        (UTF-16)      编         码         的         验        ?   ← 这里
```

- 文件其实**是合法的 UTF-8**（"生成/编码/的/验" 都是标准 UTF-8 序列），声明 `# -*- coding: utf-8 -*-` 也没错；
- 坏在 docstring 里"**证**"（U+8BC1 → `E8 AF 81`）的最后一字节 `0x81` 被替换成了 `0x3F`（`?`）；
- `0x81` 在 CP936/ANSI 里是非法引导字节，典型于"UTF-8 文本过一次 GBK 往返"或编辑器按 ANSI 保存——**原始字节已丢失，不可逆**；
- UTF-8 解释器在 `E8 AF 3F` 处判定 `invalid continuation byte`，于是整个脚本**无法编译/import**；任何用该脚本生成 VBS 的路径（t5 验证等）随之失效。

### 2.2 修复方式（保留语义、只改坏字节 + 增强可用性）

| 项 | 处理 |
|---|---|
| 38 行 VBS 模板正文 | **逐字保留**（含 `GetObject("", "LabVIEW.Application")` 回退 `CreateObject`、`VERDICT=PASS/FAIL` 输出格式），换行统一为 LF |
| 文件编码 | UTF-8 无 BOM；`U+FFFD` 0 处 |
| 输出编码 | 仍为 **UTF-16LE + BOM**（`b"\xff\xfe"` + `utf-16-le`），cscript 对 UTF-16 支持最好 |
| 新增 `render()` | 渲染成文本、不写盘，便于自检 |
| 新增 `--selftest` | 渲染 `温度/湿度/露点` 与仓库既有 `t5_run3.vbs` **归一化逐行比对** |
| 参数校验 | `--out/--inA/--inB/--out-name` 缺失时给中文可读错误（rc=2），不再静默 NameError |

### 2.3 量化验证（4 条都要看）

```powershell
& $py -X utf8 -m compileall -q gen\scripts                              # rc=0
& $py -X utf8 gen\scripts\gen_verify_vbs.py --selftest                   # SELFTEST=MATCH lines=38/38
& $py -X utf8 gen\scripts\gen_verify_vbs.py --out $env:TEMP\x.vbs --inA 温度 --inB 湿度 --out-name 露点
# written: ...  ；与 t5_run3.vbs 对比：
#   ref len=2212  new len=2198  BOM_ref=b'\xff\xfe' BOM_new=b'\xff\xfe'
#   ref lines=38  new lines=38  normalized equal=True
#   ref CR count=7  new CR count=0
& $py -X utf8 gen\scripts\gen_verify_vbs.py --out x.vbs
# gen_verify_vbs.py: error: 缺少参数: --inA, --inB, --outName   (rc=2)
```

**为什么 38/38 是强证据**：`t5_run3.vbs` 是历史上由同一模板生成的产物；两者在"去掉 CR 差异"后**逐行字节相同**，说明重写没有改动 VBS 语义，只统一了换行（14 字节差异 = 7 个 `\r` × 2 字节）。
局限：这证明"生成器 ↔ 既有产物"一致，**不证明**该 VBS 在 LabVIEW 上仍能跑（需宿主，未执行）。

---

## 3. P0-2：936 控制台下打印即崩 → 已修（入口 2 行钩子 + 一个工具模块）

### 3.1 复现与根因

- `chcp 936` 时 `sys.stdout.encoding='gbk'`；`print()` 遇到 `² ¬ → ① ·` 等非 GBK 字符抛 `UnicodeEncodeError`；
- 该异常**没有任何兜底**，直接终止进程：`batch_run.py list` 在第 7 条用例（`flow_multi4` 描述 `sqrt(A²+B²)+C·D`）处崩，此时前 6 例产物已落盘、**报告 json/md 未写**；
- 同一路径也命中 `vibe.py`（6 处 `print`）与 `flow_gen.py`（含 `¬`）。

### 3.2 修法：`gen\scripts\console_out.py`（132 行，幂等 + 不抛异常）

| stdout 类型 | 策略 | 效果 |
|---|---|---|
| 管道/重定向（CI、日志落盘） | 切 `utf-8` + `errors='backslashreplace'` | 日志是干净 UTF-8，任意字符不崩 |
| 真控制台且 `SetConsoleOutputCP(65001)` 成功 | `utf-8` + `backslashreplace` | 中文/符号显示正常 |
| 真控制台且切 CP 失败 | **保留原编码**，仅 `errors='backslashreplace'` | `²` 降级显示为 `\xb2`，不崩 |
| 任何内部异常 | 全部吞掉，返回报告 dict | 绝不因"输出美化"挂掉业务 |

入口接入（**唯一两处业务文件改动**，仅插入 import 钩子，无逻辑改动）：

```python
try:  # console_out: 统一控制台输出（GBK 下不因 ²/¬ 等字符崩；缺失/异常均静默降级）
    try:
        import console_out as _co
    except ImportError:  # 兼容 python -m gen.scripts.batch_run 这类执行方式
        import os as _os

        sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
        import console_out as _co
    _co.configure()
except Exception:  # noqa: BLE001
    pass
```

| 文件 | 锚点（插入前最后一行原文） | 插入后行号 |
|---|---|---|
| `gen\scripts\batch_run.py` | `from uid_graph import analyze, build as ug_build  # noqa: E402` | 51–60 |
| `gen\scripts\vibe.py` | `from diff_regress import GEN_DIR, load_expectation  # noqa: E402`（注：`load_expectation` 由 task-7 并行加入，钩子在其后） | 45–54 |

### 3.3 A/B 证据（同一命令、同一目录、只差版本）

| 版本 | 命令（`chcp 936` 下） | rc | 输出 |
|---|---|---|---|
| HEAD 原版（`git show HEAD:...`） | `python batch_run_before.py list` | **1** | 只打印 6 行 → `UnicodeEncodeError: 'gbk' codec can't encode character '\xb2'` |
| 修复版 | `python gen\scripts\batch_run.py list` | **0** | **27 行**用例，stderr 为空 |
| 修复版 | `python gen\scripts\vibe.py list` | **0** | 11 行路由 |

自动化断言（`tools\gbk_console_test.py`，6/6 PASS）：

| case | 断言 | 结果 |
|---|---|---|
| A_baseline | 裸 print 必须崩 | rc=1，含 `UnicodeEncodeError '\\xb2'` |
| B_fixed | 接入后必须 rc=0 且无异常 | `ENCODING=utf-8 ERRORS=backslashreplace` |
| C_batch_list | 入口已接入 → `list` 27 行 | rc=0，27 行 |
| D_idempotent | 连续两次 `configure()` 返回值一致 | `IDEMPOTENT=True` |
| E_silent_import | import 不得打印 | stdout 空 |
| F_hook_missing | **console_out 缺失时钩子静默、入口不崩** | 未抛异常（真实抠出入口 11 行源码执行） |

### 3.4 边界与风险（必须知道）

- `SetConsoleOutputCP` 影响**整个控制台**（同控制台的子进程共享），所以只在 `isatty()` 为真时尝试；失败不重试；
- 已设 `PYTHONIOENCODING=utf-8`（`run.bat` 会设）时 `reconfigure` 幂等，不会二次切换；
- 管道模式输出为 UTF-8：若调用方按 GBK 解码日志会显示乱码，**读取方请统一 UTF-8**；
- `gen\scripts` 不是 package，`python -m gen.scripts.batch_run` 依然不可用；钩子里的 fallback 只是兜底，不建议依赖。

---

## 4. 新增三个工具（都可进 CI，均不碰 COM、不写 `gen\out`）

| 工具 | 用途 | 当次结果 | 退出码 |
|---|---|---|---|
| `tools\compileall_check.py` | 内存编译全部 `.py`（不落 `.pyc`）+ 编码/BOM/换行审计 | `1126/1126 通过，失败 0`；审计 1495 文件：utf-8 1472 / utf-16le 11 / gbk 2 / broken 6 / utf8-with-fffd 4；BOM 14；混用换行 16 | 0 通过 / 1 有编译失败或 `.py` 坏字节 |
| `tools\env_report.py` | 12 项环境自检（版本/包/git/config/lvibe 解析/LabVIEW/COM 注册/cscript 位数/控制台） | `ENV_REPORT=PASS fails=0 warns=5` | 0 无 FAIL / 1 有 FAIL |
| `tools\gbk_console_test.py` | 936 代码台下 A/B + 幂等 + 缺模块降级 | `GBK_CONSOLE_TEST=PASS 6/6` | 0 / 1 |

`env_report.py` 当次的 5 条 WARN（都是有价值事实，不是噪音）：

1. `pytest/ruff/mypy` 未安装（无单测/静态检查工具链）；
2. `requirements.txt` 只有 `pywin32>=306`、`Pillow>=12.1.0`——**缺 `lxml`（代码在用）**，且**没有 `==` 锁版本**，无法复现构建；
3. LabVIEW 当前**未运行**（COM 用例与 27 例回归此刻都跑不了）；
4. COM 注册**仅 32 位视图**：`CLSID={9A872070-0A06-11D1-90B7-00A024CE2744}` 的 `LocalServer32` 只有 `Wow6432Node` 项 → **64 位 Python 冷启动 `Dispatch("LabVIEW.Application")` 会 `REGDB_E_CLASSNOTREG`**，只能（a）连已运行实例，或（b）走 SysWOW64 cscript；
5. `chcp=936` 且源码里仍有 `²/¬` 等不可编码字符 → 入口已兜底，但**任何新脚本都要先 `configure()`**。

运行方式（任选，均只读源码/注册表/进程表）：

```powershell
$py = "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"
& $py -X utf8 tools\compileall_check.py --json gen\verify\compile_check_<ts>.json
& $py -X utf8 tools\env_report.py     --json gen\verify\env_<ts>.json
& $py -X utf8 tools\gbk_console_test.py
```

---

## 5. 工作流门槛：什么时候必须重跑什么（提议，供 Lead 写进 CONTRIBUTING/HANDOFF）

| 触发改动 | 必跑（可离线） | 期望 | 需要 LabVIEW |
|---|---|---|---|
| 任意 `.py` 编辑 | `tools\compileall_check.py` | 编译失败 0；新增坏字节 0 | 否 |
| 任意入口的 `print`/`log` | `tools\gbk_console_test.py` + 936 下手工 `list` | 6/6；`list` 27 行 | 否 |
| `config.json` / `lvibe_config.py` / 换机 | `tools\env_report.py` | 无 FAIL；COM 视图 WARN 可接受 | 否 |
| 生成器 / 模板 / VBS | `python gen\scripts\batch_run.py run`（27 例） | 27/27 且 UID objects 与基线一致 | **是** |
| 回提取（`lib\pylabview`） | 单例 `readRSRC -x -m` + `uid_graph.analyze` | dangling=0、duplicates=0 | 否 |
| 发布前 | 上面全部 + `gen\verify\*` 归档（含 host/版本/config 快照） | 见 C_verification §4 的 L2/L3 | 是（L3） |

**红线**：`python gen\scripts\batch_run.py run` 之前先确认 `env_report.py` 的 `labview.process=运行中`，否则 `gen` 阶段会在 COM 上失败并触发 60s 重试；这不是代码 bug，是环境前置条件。

---

## 6. 未修 / 未覆盖（明确划界，避免被误读为"已全绿"）

1. **6 个坏字节 `.vbs`**：`create_lv.vbs`、`gai_probe.vbs`、`open_vi.vbs`、`probe_lv.vbs`、`run_vi.vbs`、`verify_expr2.vbs` —— 历史产物，本轮未动。理由：它们是一次性验证脚本，且其中多数可由 `.py` 重新生成；正确修法是**按模板重生成**，不是手改字节。
2. **2 个 GBK-only `.vbs`**（`gai_test2.vbs`、`save_vi.vbs`）+ **16 个 CRLF/LF 混用 `.vbs`**：同上，未动。
3. **`gen\scripts\t6c_baseline.py` 有 5 处 U+FFFD（替换字符）**（字符串里的中文被替换成 U+FFFD 码位）：基线数据 mojibake。注意 `batch_run._baseline_end()` 读的是同目录 `t6c_baseline.json`，本轮未改；若将来按"文本相等"比对基线会误判，建议改数值字段。**不在本轮范围**。
4. **27/27 回归未复跑**：LabVIEW 未运行，M0 不承诺这部分。C_verification §2.6 已给出"27/27 能证明/不能证明"的边界，本轮不改变该结论。
5. `docs/review/C_verification.md` 里有 1 处 `U+FFFD` 是**故意展示该字符**（被 `compileall_check` 计入 issues，非损坏）。
6. `requirements.txt` 缺 `lxml`、未锁版本 —— 建议下一轮补 `lxml==6.1.1` 并改用 `==`。

---

## 7. 影响面 / 回滚

| 类型 | 文件 |
|---|---|
| 修改（业务文件，仅插钩子） | `gen\scripts\batch_run.py`（+11 行）、`gen\scripts\vibe.py`（+11 行） |
| 重写（坏文件） | `gen\scripts\gen_verify_vbs.py`（114 行，模板正文逐字保留） |
| 新增 | `gen\scripts\console_out.py`、`tools\compileall_check.py`、`tools\env_report.py`、`tools\gbk_console_test.py`、本报告 |
| 新增产物 | `gen\verify\compile_check_20261022_123408.json`（6.2 KB）、`gen\verify\env_20261022_123408.json`（2.6 KB） |

回滚：`git checkout -- gen\scripts\batch_run.py gen\scripts\vibe.py gen\scripts\gen_verify_vbs.py` + 删除 `console_out.py`/`tools/`。
注意：**只删 `console_out.py` 不会让入口崩**（钩子已做缺失降级），只是回退到 GBK 崩溃风险——这是有意设计的可回滚性。

---

## 附录 A：一条命令看全部（可直接贴 CI）

```powershell
$py = "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"
& $py -X utf8 tools\compileall_check.py ; if ($LASTEXITCODE) { exit 1 }
& $py -X utf8 tools\gbk_console_test.py ; if ($LASTEXITCODE) { exit 1 }
& $py -X utf8 tools\env_report.py       ; if ($LASTEXITCODE) { exit 1 }
```

## 附录 B：证据文件索引

- 编译/编码审计：`gen\verify\compile_check_20261022_123408.json`（`audit.by_codec`、`audit.issues`、`broken`）
- 环境自检：`gen\verify\env_20261022_123408.json`（`checks[]` 每项含 `status/detail`，`host` 含机器名/用户/Python）
- GBK A/B：`tools\gbk_console_test.py` 的 `cases[]`（每次运行实时生成，不入库）
- 下游前置结论：`docs\review\C_verification.md` §2.1/§2.4（故障）、§4（L0~L4 验证梯度）、§6（离线自检建议）——本报告即其 M0 落地
