# M3 脚手架结果报告：组件库 registry + 校验器 + L0 测试

> 任务：task-12（M3/M4 前置，纯离线、不造 VI）。日期：2026-10-22。
> 目标：把 [`docs/COMPONENTS_SPEC.md`](../COMPONENTS_SPEC.md) 的设计落成"登记—校验—计划"可跑链路，
> 等 G2 开 LabVIEW 后直接填 VI 与 golden。

## 1. 交付物

| 文件 | 行数 | 作用 |
|---|---|---|
| `components/registry.json` | 280 | 唯一索引：14 个组件（P0 6 + P1 8），schema_version=1 |
| `components/README.md` | 79 | 人读版：怎么加组件、CLI/退出码、四类诊断、SPEC 偏差、G2 缺口 |
| `gen/scripts/components.py` | 687 | 离线校验器：`list/get/validate/plan` 可用，`place/emit` 占位（rc=6） |
| `tests/L0/test_components.py` | 219 | 14 个 L0 用例（registry/schema/四类诊断/plan/CLI） |
| `components/{golden,tests,vi/{util,file,python,visa,net}}/.gitkeep` | 0 | 目录占位（G2/M4 填 VI） |

未改动：`gen/scripts` 其它文件、`tests/` 里 M2 已有测试、`.gitignore`、`.venv` 位置。未执行 git add/commit。

## 2. 与 SPEC 的落地对照与偏差

| SPEC 要求（§3/§6） | 落地 |
|---|---|
| `load_registry()` schema 校验 | ✅ `check_registry(data)` → `load_registry(path)`，缺字段/未知 category/id 重复/未知端子 dir 均报 `RegistryError` → rc=3 |
| `get(component_id)` | ✅ `find_component()` + CLI `get` |
| `validate(plan) -> list[Issue]` | ✅ `validate_component(registry, component_id, args) -> dict{component,available,blocked,issues}`，四类 code 齐 |
| `place(ir_node)` | ⏳ `NotImplementedError("需 G2：…")` → CLI rc=6（测试断言） |
| IR 草案（§6） | ✅ `build_plan()` 输出 `{schema_version,nodes:[{id,component,vi_path,terminals:[{name,dir,type,source,value}]}],order,wires,blocked,dry_run,issues}` |

**偏差（需 Lead 拍板，详见 §8）**：

1. `verified` 用 **bool**，SPEC 草案是 `{"level","at","evidence"}` 对象；bool 足够表达"能否被生成器 place"。
2. P1 数量：SPEC §4.2 标题写 "8 个"，表格实际列 9 行（多 `visa.set_timeout`）。本 registry 登记 **8 个**，
   超时语义并入 `visa.open.timeout_ms`（该端子已存在）。
3. `connector` 全部 `4x2x2x4` 占位；`net.tcp_send_recv` 有 6 个业务/错误端子，G2 按 CONP 回填。
4. `lv_version` 由 SPEC 的 `>=2020` 收紧为 `25.1f0`（本机唯一宿主）。

## 3. CLI 子命令与退出码

| 子命令 | 参数 | 返回 |
|---|---|---|
| `list` | `[--json]` | 表格 14 行：id/category/term/verif/vi |
| `get <id>` | `[--json]` | 单条组件定义 |
| `validate <id>` | `[--args JSON] [--json]` | `{component,available,blocked,issues[]}` |
| `plan <id>` | `[--args JSON] [--dry-run] [--json]` | 调用计划 IR |
| `place <id>` / `emit <id>` | `[--args JSON]` | rc=6「需 G2」 |

| rc | 语义 |
|---|---|
| 0 | OK；**`MISSING_RUNTIME` + `blocked=true` 也返回 0**（VI 未造是正常态，不让校验器整体失败） |
| 2 | 用法错：未知子命令 / `--args` 非 JSON 对象 / 未知端子 / `--args` 用 out 端子 |
| 3 | registry/组件无效：schema 错、id 重复、`UNKNOWN_COMPONENT`、未知 category |
| 4 | 硬错误：`UNWIRED_TERMINAL` / `TYPE_MISMATCH` |
| 6 | 未实现：`place`/`emit`/`--live` |

四类诊断：`UNKNOWN_COMPONENT`(error,rc3)、`UNWIRED_TERMINAL`(error,rc4)、`TYPE_MISMATCH`(error,rc4,
带 expected/actual)、`MISSING_RUNTIME`(**blocked**,rc0)。

## 4. 验收命令与实测输出（2026-10-22 本机）

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
```

**A. `list` → rc=0，14 行**

```
id                   category  term  verif  vi
----------------------------------------------
util.wait_ms         util      3     no     MISSING
file.write_text      file      4     no     MISSING
file.read_text       file      4     no     MISSING
util.elapsed_ms      util      4     no     MISSING
python.exec_capture  python    5     no     MISSING
python.exec_json     python    5     no     MISSING
visa.open            visa      5     no     MISSING
visa.write           visa      5     no     MISSING
visa.read            visa      5     no     MISSING
visa.close           visa      3     no     MISSING
visa.query           visa      5     no     MISSING
file.write_csv       file      5     no     MISSING
file.read_csv        file      5     no     MISSING
net.tcp_send_recv    net       6     no     MISSING

[components] 14 个组件（verified=yes 才允许被生成器使用；vi=MISSING 表示需 G2 制作）
```

**B. `validate file.write_text`（VI 未造）→ rc=0 + blocked**

```
[components] validate file.write_text：available=False blocked=True issues=1
  - MISSING_RUNTIME terminal=None expected=components/vi/file/file_write_text.vi actual=None
      组件 VI 尚未制作（components/vi/file/file_write_text.vi 不存在）：需 G2 用 LabVIEW 制作，再回填 golden/verified；当前为 blocked 状态（非错误）
```

**C. `validate nope.missing` → rc=3**

```
[components] validate nope.missing：available=False blocked=False issues=1
  - UNKNOWN_COMPONENT terminal=None expected=None actual=None
      registry 中不存在组件 'nope.missing'（生成器禁止绕过 registry 直接调 vi.lib）
```

**D. `validate util.wait_ms --args '{"ms":"abc"}'` → rc=4**

```
  - TYPE_MISMATCH terminal=ms expected=I32 actual=String
      端子 'ms' 期望 I32，实参是 String
```

**E. `validate file.write_text --args '{"path":"gen/tmp/a.txt"}'` → rc=4**

```
  - UNWIRED_TERMINAL terminal=text expected=String actual=None
      required 端子 'text' 未接线（args 缺该键，且 registry 未给 default）
```

**F. `plan util.wait_ms --args '{"ms":100}' --json` → rc=0**（节选）

```json
{"blocked": true, "component": "util.wait_ms", "depends_on": [], "dry_run": true,
 "issues": [{"code": "MISSING_RUNTIME", "severity": "blocked"}],
 "nodes": [{"component": "util.wait_ms", "id": "n1", "terminals": [
   {"dir": "in", "name": "ms", "source": "literal", "type": "I32", "value": 100},
   {"dir": "in", "name": "error in", "source": "unwired", "type": "Error Cluster", "value": null},
   {"dir": "out", "name": "error out", "source": "output", "type": "Error Cluster", "value": null}],
   "vi_path": "components/vi/util/util_wait_ms.vi"}],
 "order": ["n1"], "schema_version": 1, "wires": []}
```

**G. `place util.wait_ms` → rc=6**，stderr：

```
[components] place 需 G2：LabVIEW 2025 32 位 + COM 打开 BD，按 IR 节点实例化组件 VI（含 CONP 连接器）
```

**H. 测试与静态检查**

```
gen\tmp\.venv\Scripts\python.exe -m pytest tests\L0\test_components.py -q
14 passed in 0.99s

gen\tmp\.venv\Scripts\python.exe -m pytest -q
67 passed, 2 skipped in 1.68s        # M2 的 53 例未回归

gen\tmp\.venv\Scripts\python.exe -m ruff check tests gen\scripts\components.py
All checks passed!
```

## 5. 测试覆盖（14 例，全 L0 离线）

| 用例 | 覆盖 |
|---|---|
| `test_registry_loads_with_expected_counts` | 14 条、schema_version=1、generated_at 存在 |
| `test_p0_six_components_present` | P0 六个 id 齐 + category 正确 |
| `test_ids_unique_and_categories_have_dirs` | id 唯一、`components/vi/<cat>/` 目录存在 |
| `test_component_fields_and_terminal_contract` | 必填字段、`dir∈{in,out}`、type 在允许集、`required` 仅 in 端子、error in/out 成对 |
| `test_registry_matches_declared_jsonschema` | 仓库内嵌 jsonschema（draft 2020-12）逐条校验 |
| `test_load_registry_reports_schema_problems` | 坏 schema → `RegistryError` 且不抛裸异常 |
| `test_unknown_component_issue` | UNKNOWN_COMPONENT + rc=3 |
| `test_missing_vi_is_blocked_not_error` | MISSING_RUNTIME → blocked 且 rc=0（核心语义） |
| `test_unwired_required_terminal` | UNWIRED_TERMINAL + rc=4 |
| `test_type_mismatch_reports_expected_actual` | TYPE_MISMATCH 带 expected/actual + rc=4 |
| `test_default_terminal_not_flagged` | registry `default` 生效时不误报 |
| `test_plan_is_deterministic_dry_run` | plan 两次输出一致、node id/order 稳定 |
| `test_place_and_emit_are_not_implemented` | NotImplementedError + rc=6 + 含 "G2" |
| `test_cli_exit_codes_and_gbk_safe_output` | 6 子命令 rc=0/2/3/4/6 全链 + 输出编码可被 GBK 控制台消费 |

**不覆盖（有意留到 G2/M4）**：真实 CONP 端子名对账、VI 加载/broken 检查、golden sha256、place/emit、
运行期输入输出断言（L2/L3）。

## 6. 依赖与环境

| 项 | 值 |
|---|---|
| 解释器 | `python` 3.12.10（`C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe`） |
| 测试依赖 | pytest 9.1.1、jsonschema 4.26.0、ruff 0.17.1 —— 装在 **`gen/tmp/.venv`**（gitignored，勿提交） |
| 运行时依赖 | 组件校验器只用 stdlib（json/argparse/re/sys/pathlib）+ 可选 `console_out` |
| 为何不用系统 Python | 本机 DSH sandbox 下 pip 装不进系统/用户 site-packages；见 `docs/review/M2_result.md` §4 |
| CI | 用 `pip install -r requirements.txt -r requirements-dev.txt`（pytest/jsonschema 在 requirements-dev），不依赖 `.venv` |

## 7. 与并行任务的关系

- `tools/vi_ir.py` 等仍由 task-5 改动（`git status` 显示 M）；`ruff check tests tools` 当前有 1 条
  **非本任务引入**的 `UP037`（`tools/vi_ir.py:221` `def build_types(main: "MainXml") -> dict:`），
  不在我的写白名单内，未修，留给 task-5/Lead 合并门处理。
- 我未 import `batch_run.py` / `vibe.py` / `diff_regress.py` / `gen_verify_vbs.py` 等并行改动区的模块；
  `components.py` 对 `console_out` 用 try/except 静默降级，`console_out.py` 被并行重构也不会拖垮校验器。
- 测试仅用按路径加载（`conftest.load_script`）与 stdlib，不依赖 M2 之外的任何 fixture。

## 8. 待 Lead 拍板

| # | 事项 | 建议 |
|---|---|---|
| 1 | `verified` 是否升级为对象（level/at/evidence） | 暂用 bool；等 M4-a 真实跑通 6 个 P0 再决定要不要 schema_version=2（届时一次性迁移 14 条） |
| 2 | `visa.set_timeout` 单独登记还是并入 `visa.open` | 并入（已做）；若 M4-b 实测需要运行期改超时，再单列第 9 条 P1 |
| 3 | `connector` 占位值 `4x2x2x4` 是否保留到 G2 | 保留；G2 时用 CONP 实测回填，校验器加 `CONNECTOR_MISMATCH` 诊断 |
| 4 | `place()` 门禁是 `verified:true` 还是 `verified:true 且 golden 非空` | 建议后者（双门禁），M4-a 前把规则写进 `components.py` 的 `place()` 判据 |

## 9. M4-a 交接：造 6 个 P0 组件 VI 的顺序与前置

建议顺序（风险从低到高；前 4 个不依赖第三方驱动）：

1. `util.wait_ms`（3 端子，纯 Wait(ms)）→ 校验 `error in/out` 贯穿的最简形态；
2. `util.elapsed_ms`（4 端子，Tick Count 减法）；
3. `file.write_text` / `file.read_text`（4 端子，含建目录、UTF-8 约定）；
4. `python.exec_capture` / `python.exec_json`（5 端子，Python Node + 错误处理，接 S2 spike）。

每个组件完成后按 `components/README.md` 的 6 步升级；L2 可用
`LabVIEWCLI -Operation MassCompile`（`C:\Program Files (x86)\National Instruments\Shared\LabVIEW CLI\`，
本机已装，2026-10-21 实测）或 COM 加载验证。L3 的 test bench 放 `components/tests/`，CI 不执行。

**G2 打开后第一件事**：用真机读一个组件 VI 的 CONP，把 `connector`/`terminals[].name` 的真实值
与 registry 对账，再写 `place()`——否则 place 出来的节点端子名与 registry 不一致，后续 wire 全错。
