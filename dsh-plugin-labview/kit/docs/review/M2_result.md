# M2 工程地基结果报告（pyproject + pytest L0/L1 + ruff + pre-commit + CI）

- 任务：task-6（对应 MASTER_PLAN_v2 M2「工程地基」，不含 M0 修复）
- 执行者：tooling-scout；日期：2026-10-22
- 结论：**离线门禁可用**。`python -m pytest -q` → `53 passed, 2 skipped`；`python -m ruff check tests` 干净；
  `tools\compileall_check.py` → `COMPILE_CHECK=PASS files=90 fails=0`；两个 YAML 均可被 Python 解析。
- 一行定位：本任务把「没有 LabVIEW 的机器上能跑什么」固化成 pytest 的 L0/L1 两层 + ruff + pre-commit + GH Actions，
  并把「需要 LabVIEW 的 L2/L3」留成 `LV_AVAILABLE` 自动跳过的骨架。

## 1. 交付物

| 路径 | 作用 | 状态 |
|---|---|---|
| `pyproject.toml` | 项目元数据 + ruff 配置 + pytest 配置（testpaths/markers/strict） | 新建 |
| `requirements-dev.txt` | pytest / ruff / jsonschema 的开发与 CI 依赖 | 新建 |
| `tests/conftest.py` | 公共夹具（路径、scratch、动态加载脚本、readRSRC 回提取） | 新建 |
| `tests/L0/test_assets_contract.py` | 资产/契约：清单 jsonschema、端口引用、原始目录形状、27 例证据 | 新建 |
| `tests/L0/test_fixtext_roundtrip.py` | 编解码：`fixtext.decode_lv/encode_lv` 往返与已知乱码 | 新建 |
| `tests/L0/test_templates_contract.py` | 模板契约：模板存在性、引用闭包、`batch_run` CASES 覆盖 | 新建 |
| `tests/L1/test_reextract.py` | 回提取：readRSRC `-x` + `uid_graph` 结构数值断言 | 新建 |
| `tests/L2/test_run_vi_skeleton.py` | L2/L3 骨架：cscript 运行生成 VI（默认 skip） | 新建 |
| `tests/L2/test_generate_skeleton.py` | L2 骨架：生成级（待 `--no-normalize`） | 新建 |
| `tests/hooks/check_large_files.py` | pre-commit 钩子：>1MB 拒绝，`gen/scan|extract|verify` 白名单 | 新建 |
| `.pre-commit-config.yaml` | ruff(check) + 语法/编码审计 + 大文件三钩子 | 新建 |
| `.github/workflows/ci.yml` | Windows + Py3.12，仅 L0+L1 的离线门禁 | 新建 |
| `docs/review/M2_result.md` | 本报告 | 新建 |

`pyproject.toml` 关键点：
- `[project] requires-python = ">=3.12"`，`dependencies` 与 `requirements.txt` 对齐（pywin32 / Pillow）；
- **不做 `pip install -e .`**（本仓库不打包，pylabview 以 `lib/pylabview` 目录方式内嵌）；
- `[tool.ruff] line-length=100, target-version="py312"`，`exclude` 掉 `lib/pylabview`、`gen/{extract,scan,out,tmp,verify}` 与 `.venv`；
- `[tool.pytest.ini_options] testpaths=["tests"]`，`markers=l0/l1/l2`，`--strict-markers`，
  并加 `-p no:cacheprovider`（原因见 §7「沙箱 ACL 遗留」）。

## 2. 测试分层：覆盖什么 / 不覆盖什么

| 层 | 用例数 | 覆盖 | 不覆盖（留给后续） |
|---|---|---|---|
| **L0-a 资产契约**<br>`test_assets_contract.py` | 33 | `gen/manifests/*.json` 逐个过 jsonschema（14 个）；清单文件名与 `name` 字段一致；wire 端点引用不悬空；`gen/scan/catalog_*.json` 抽样结构（3 个）；`gen/verify/batch_*.json` 证据必须 27/27 | 清单数值语义（如 primUid 是否对应正确原语）；`gen/scan` 全量 catalog |
| **L0-b 编解码**<br>`test_fixtext_roundtrip.py` | 8 | 6 个中文样本（含 `℃`、`/`、`()` 等符号）`encode_lv→decode_lv` 往返；中文必须真正被编码（非恒等）；已知乱码串可解码 | CRC/长度字段的独立校验；`fixtext.py` 之外的其他编码点 |
| **L0-c 模板契约**<br>`test_templates_contract.py` | 10 | `gen/templates/` 必备模板存在；生成器引用的模板名全部存在（AST 扫 `gen/scripts/*.py` 的字符串常量）；`batch_run.CASES` 的模板覆盖 | 模板二进制内容一致性（改模板不改断言不会红） |
| **L1 回提取**<br>`test_reextract.py` | 2 | 对 `gen/templates/Test-SubVI-Add.vi` 跑 `readRSRC.py -x`，断言 11 个分块文件齐全、`main_FPHb/BDHb.xml` 可解析、`uid_graph.analyze` → `objects=93 / dangling=0 / duplicates=0`；对 `gen/out/batch_prim_add.vi`（gitignore，CI 缺文件则 skip）断言 `57/0/0` | 生成器产出与模板的一致性（属 M3/L2）；`VITS` 块只做原始字节，未解析 |
| **L2/L3 骨架** | 2 | 只有 `@pytest.mark.l2` + `LV_AVAILABLE` 缺省 skip 的空壳与 TODO 说明 | 全部真实执行（需 32 位 LabVIEW + COM/cscript） |

L1 基线数值来源：`docs/review/C_verification.md:32`（prim_add `57/0/0`）；`Test-SubVI-Add.vi` 的 `93/0/0` 是 M2 复测值，
两处都已写进测试注释，样本变化时必须同步改注释与断言。

## 3. 验收命令与输出（2026-10-22 实测）

本机（DSH 沙箱：pip 装包被拦，依赖装在 gitignore 的 `gen/tmp/.venv`，用 `PYTHONPATH` 借给系统 python）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\gen\tmp\.venv\Lib\site-packages"

python -m pytest -q
python -m ruff check tests            # M2 验收口径
python -X utf8 tools\compileall_check.py
python -c "import yaml;yaml.safe_load(open('.github/workflows/ci.yml',encoding='utf-8'))"
python -c "import yaml;yaml.safe_load(open('.pre-commit-config.yaml',encoding='utf-8'))"
```

实际输出（节选）：

```text
$ python -m pytest -q
53 passed, 2 skipped in 2.50s
  SKIPPED [1] tests\L2\test_generate_skeleton.py:31: LV_AVAILABLE 未设置 → 无 LabVIEW/COM 环境
  SKIPPED [1] tests\L2\test_run_vi_skeleton.py:27: 同上

$ python -m ruff check tests
All checks passed!

$ python -X utf8 tools\compileall_check.py
COMPILE_CHECK=PASS files=90 fails=0 broken=6 (0.7s)

$ yaml 解析
ci jobs=['offline-gates'] | steps=6 | pre-commit hooks=['ruff','syntax-check','large-file-check']
```

> 注 1：`broken=6` 是编码审计口径（6 个文件既非 UTF-8 也非 UTF-16，可解码性标记），**不是语法失败**；
> `fails=0` 才是语法门禁判据。
> 注 2（遗留，按 Lead 裁决记录）：`python -m ruff check tests tools` 目前唯一红点是
> `tools\regress_selftest.py:31:1 I001`（import 排序），该文件属其它任务写权限，由 Lead 在合并门前
> 用 `python -m ruff check --fix tools\regress_selftest.py` 统一修复；本任务验收口径为 `ruff check tests` 干净。

普通机器 / CI 上的等价命令（依赖从仓库声明安装，无需 venv 技巧）：

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m ruff check tests tools
python -X utf8 tools\compileall_check.py
python -m pytest -q            # 自动跳过 L2/L3
```

## 4. 依赖与版本

`requirements-dev.txt`：

```text
pytest>=9.0,<10
ruff>=0.17
jsonschema>=4.23
```

实测版本（本机 venv，Python 3.12.10 64-bit）：pytest **9.1.1**、ruff **0.17.1**、jsonschema **4.26.0**、
Pillow **13.0.0**、pywin32 **312**。运行时依赖仍只有 `requirements.txt` 的 pywin32 + Pillow；
测试代码只用 stdlib（`xml.etree.ElementTree`、`ast`、`subprocess`）与 jsonschema/pytest，**不引 lxml**。

## 5. pre-commit 如何触发

```powershell
python -m pip install pre-commit
python -m pre_commit install          # 安装 .git/hooks/pre-commit
python -m pre_commit run --all-files  # 手动全量
```

三个钩子（`git commit` 时对暂存文件跑 1、3，2 为全仓）：
1. `ruff`（ruff-pre-commit v0.17.1，`--force-exclude`，**只 check 不 fix**，避免与并行任务冲突）；
2. `syntax-check` = `python -X utf8 tools/compileall_check.py`（全仓 .py 内存编译 + 编码/BOM/换行审计，不产 pycache）；
3. `large-file-check` = `python tests/hooks/check_large_files.py`（>1MB 拒绝，白名单 `gen/scan|extract|verify`）。

## 6. CI 如何触发

`.github/workflows/ci.yml`：`on: push` + `pull_request`，`runs-on: windows-latest`，`actions/setup-python@v5`（3.12）。
步骤：checkout → setup-python → `pip install -r requirements.txt -r requirements-dev.txt` → `ruff check tests tools`
→ `compileall_check.py` → `pytest -q -m "l0 or l1"`。

**CI 永不跑 L2/L3/L4**：runner 上没有 LabVIEW 2025 32 位授权与安装，`LV_AVAILABLE` 故意不设置，
所有 `l2` 标记用例在收集后即 skip；本次实测 `pytest -q -m "l0 or l1"` 与全量运行结果一致（53 passed）。

## 7. 已知限制与遗留

1. **`tools\regress_selftest.py:31 I001`**：并行任务产出，Lead 在合并门前修复（见 §3 注 2）。
2. **沙箱 ACL 垃圾目录**：早期在 DSH 沙箱里尝试 `pip install` / pytest 缓存原子写，在仓库根留下了
   `.pip-tmp/` 与 8 个 `pytest-cache-files-*/`，DACL 受限、本会话无法删除（`Access is denied`），
   `git status` 会打印 `could not open directory` 警告；它们不在 git 索引里，**不影响提交内容**。
   建议 Lead 在完全权限下执行一次
   `Remove-Item -Recurse -Force D:\labviewAI\pytest-cache-files-*, D:\labviewAI\.pip-tmp`，
   并把 `.pip-tmp/`、`pytest-cache-files-*/` 加进 `.gitignore`（本任务无权改 `.gitignore`）。
   同因，`pyproject.toml` 加了 `-p no:cacheprovider`：否则每次 pytest 都会新建一个删不掉的残留目录。
3. **L1 的 prim_add 用例在 CI 上跳过**：`gen/out/` 被 gitignore，CI 只保留 `gen/templates/Test-SubVI-Add.vi` 锚点；
   需要「CI 也验证 prim_add」时，应把该 VI 作为固定样本入库存到 `gen/templates/`（M3 决策点）。
4. **测试依赖 LabVIEW 的程度**：L0/L1 完全不启动 LabVIEW、不调 COM/cscript、不读授权；仅 L1 通过
   `subprocess` 跑 `lib/pylabview/readRSRC.py`（纯文件解析），因此可在任意 Windows/Linux（配 Pillow）跑。
   已知局限：`VITS` 块在 pylabview 里退化为 raw，L1 不对其做结构断言。
5. **本机依赖安装方式**：DSH 沙箱拦截 pip，依赖放在 `gen/tmp/.venv`（gitignore）；这是**本机权宜**，
   仓库声明仍是 `requirements-dev.txt`，CI 用标准 pip 安装。

## 8. M3 需要补的测试点

| 优先级 | 测试点 | 落点 |
|---|---|---|
| 高 | 27 例回归的 L1 化：逐个 `gen/out/*.vi` 加 `objects/dangling/duplicates` 期望值，支持 `--update-baseline` | `tests/L1/test_reextract_cases.py` |
| 高 | 生成器 `--no-normalize`（或 `normalize=False`）后启用真正的 L2：生成→回提取→断言结构 | `tests/L2/test_generate_skeleton.py` 转正 |
| 中 | `lvibe_config` 三键解析（env > config.json > 自动探测）的单元测试，含路径含空格/中文 | `tests/L0/test_config_precedence.py` |
| 中 | 模板二进制哈希门禁：模板被改必须显式更新基线（防「改模板不改断言」） | `tests/L0/test_templates_contract.py` 扩展 |
| 中 | `diff_regress` 的判定函数单测（用 `gen/verify/expectations/` 夹具，不跑 LabVIEW） | `tests/L1/test_diff_regress_judge.py` |
| 低 | 大文件钩子/编码审计自身的自测（钩子误报很常见） | `tests/hooks/` 内 |

## 9. 变更文件清单（git status 视角）

```text
新增（未提交）：pyproject.toml  requirements-dev.txt  .pre-commit-config.yaml
                .github/workflows/ci.yml  tests/**  docs/review/M2_result.md
未改动：        .gitignore（Lead 维护）  gen/scripts/**  tools/**（并行任务）
```
