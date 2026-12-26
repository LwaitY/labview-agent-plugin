# components/ —— 组件库（M3 脚手架）

> 一句话：把 VISA / Python / 文件 / 统计这类**难做的节点**固化成可复用的"能力单元 VI"，
> 生成层只负责接线与结构。设计稿见 [`docs/COMPONENTS_SPEC.md`](../docs/COMPONENTS_SPEC.md)。

**当前状态**：只有登记表与离线校验器（M3 脚手架）。`components/vi/` 下 14 个组件 VI **尚未制作**
（全部 `MISSING`），`verified` 全为 `false`——这是预期状态，`validate` 会返回
`MISSING_RUNTIME` + `blocked=true` + **rc=0**，不会被当成失败。

## 目录

```
components/
  registry.json          # 唯一索引：生成器只许读它（防幻觉）。14 个组件 = P0 6 + P1 8
  README.md              # 本文件：怎么加组件、怎么校验、怎么回归
  vi/<category>/         # 组件 VI 本体（.vi，入 git；当前为空占位）
  golden/                # 每个组件的 BDHb/FPHb sha256（G2 造出 VI 后回填）
  tests/                 # 组件 test bench VI（M4 可选）
```

`components/` 与 `gen/` 平级；租户产物（含测试输出）写 `gen/out/`（不进库）。

## 校验器：`gen/scripts/components.py`

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"   # 本地开发用 venv；CI 用 pip 装好的 pytest/ruff
& $py -X utf8 gen\scripts\components.py list
& $py -X utf8 gen\scripts\components.py get    util.wait_ms
& $py -X utf8 gen\scripts\components.py validate file.write_text
& $py -X utf8 gen\scripts\components.py validate util.wait_ms --args '{"ms": 100}'
& $py -X utf8 gen\scripts\components.py plan     util.wait_ms --args '{"ms": 100}' --json
& $py -X utf8 gen\scripts\components.py place    util.wait_ms   # 需 G2，rc=6
& $py -X utf8 gen\scripts\components.py emit     util.wait_ms   # 需 G2，rc=6
```

| 退出码 | 含义 |
|---|---|
| 0 | OK（**含** `MISSING_RUNTIME` → `blocked=true`，VI 未造属正常状态） |
| 2 | 用法错误：未知子命令 / `--args` 不是 JSON 对象 / 未知端子名 / `--args` 用了非 in 端子 |
| 3 | registry 或组件 id 无效：schema 错、id 重复、`UNKNOWN_COMPONENT`、未知 category |
| 4 | 校验发现硬错误：`UNWIRED_TERMINAL` / `TYPE_MISMATCH` |
| 6 | 未实现：`place` / `emit` / `plan --live`（需 G2 的 LabVIEW 2025 32 位 + COM） |

### 四类诊断

| code | severity | 触发 | 处置 |
|---|---|---|---|
| `UNKNOWN_COMPONENT` | error | `id` 不在 registry | rc=3；生成器必须拒绝，不许绕过 registry 直调 vi.lib |
| `UNWIRED_TERMINAL` | error | `required: true` 的 in 端子没给实参且无 `default` | rc=4；在 `--args` 补上，或在 registry 加 `default` |
| `TYPE_MISMATCH` | error | `--args` 值与端子声明类型不符（带 expected/actual） | rc=4；把 `"100"` 改成 `100`，或改 registry 类型 |
| `MISSING_RUNTIME` | blocked | `vi_path` 指向的文件不存在 | **不是错误**：rc=0；等 G2 造出 VI 后自动消失 |

类型映射（`python_type_of` / `type_compatible`）：`bool→Boolean`、`int→I32`（越界给 I64）、
`float→DBL`、`str→String`、`Path-like→Path`、`dict→JSON String`（`python.exec_json` 特例）。
端子类型字符串只做**粗校验**，最终以 L2 从 CONP 读出的真实端子类型为准（见下"缺口"）。

## registry.json 字段

| 字段 | 说明 |
|---|---|
| `schema_version` | 当前 `1`；结构不符时 `load_registry` 报 `RegistryError` → rc=3 |
| `generated_at` | ISO8601 时间戳（只做存在性校验） |
| `components[]` | 见下 |

单条组件：`id`（`<category>.<verb>`）、`name_zh`、`category`（须在 `CATEGORIES` 白名单且
`vi/<category>/` 目录存在）、`vi_path`（仓库相对路径）、`connector`（`4x2x2x4` 占位，
待 L2 用真实 CONP 校验）、`terminals[]`（`name/dir/type/required/default`）、`depends_on`
（运行时依赖，如 `ni-visa>=2024`）、`lv_version`（`25.1f0` = 本机 LabVIEW 2025 32 位）、
`golden`（sha256 文件路径，G2 后填充）、`examples`（人读示例，进 `list/get` 帮助）、
`risks`（已知坑）、`verified`（**bool**，见"与 SPEC 的偏差"）。

## 新增一个组件的 6 步

1. **造 VI**（G2）：`components/vi/<category>/<category>_<verb>.vi`，单一职责、`error in/out` 首尾贯穿、
   无对话框、无用户交互；FP 放一个说明字符串控件。
2. **登记**：在 `registry.json` 的 `components` 数组末尾加一条，`verified: false`、`golden: null`。
3. **L1**：`python gen/scripts/components.py validate <id>` 从 `MISSING_RUNTIME` 变为
   `available=true / blocked=false` 且无其它 issue（`validate` 会先查 registry 自洽）。
4. **golden**：`readRSRC.py -i <vi> -x -m <out>/main.xml` 提取后，对 `main_BDHb.xml` / `main_FPHb.xml`
   算 sha256 → `components/golden/<id>.sha256`，再回填 `golden` 字段。
5. **L2/L3**：`MassCompile` 或 COM 加载确认不 broken（L2）；test bench VI 跑真实输入断言输出（L3，
   写 `components/tests/`）；两者均在 LabVIEW 主机上做，CI 永不执行。
6. **升级**：`verified: true`，并在 `docs/review/` 对应报告里留下 evidence 链接。

> 生成器的门禁约定：**只有 `verified: true` 的组件才允许被生成器 `place()`**。M4-a 造 6 个 P0 之前，
> `place()` 保持 `NotImplementedError`（rc=6）。

## 与 `docs/COMPONENTS_SPEC.md` 的已知偏差（待 Lead 拍板）

1. `verified` 用 **bool**（SPEC 草案是 `{"level":"L2","at":...,"evidence":...}`）——bool 够表达
   "能不能被生成器用"，证据放报告；若要多级 L0/L1/L2/L3，需 schema_version=2。
2. P1 数量：SPEC §4.2 标题写 "8 个"但表里列了 9 行（多 `visa.set_timeout`）。本 registry 登记 **8 个**，
   超时语义吸收进 `visa.open.timeout_ms`。
3. `connector` 全为 `4x2x2x4` 占位；真实连接器（尤其 `net.tcp_send_recv` 6 端子）G2 时按 CONP 回填。
4. `lv_version` 由 SPEC 的 `>=2020` 收紧为 `25.1f0`（本机唯一可用宿主）。

## 缺口（G2 / M4-a 交接）

`place()` / `emit()` 还差 LabVIEW 侧 5 个能力，均需宿主 LabVIEW 2025 32 位：

1. COM 打开目标 BD 并按 IR 节点实例化 `components/vi/...vi`（现有 `subvi_gen.py` 的 linkinfo 机制可复用）；
2. 读回组件 VI 的 **CONP 端子名/顺序**，与 registry 对齐（否则端子名只是注释）；
3. 端子类型/方向与 `terminals[]` 的 L2 对账；
4. uid 分配与 `wires` 表连线（复用现有 wire 逻辑 + golden 线表规范化）；
5. `golden` 抽取 + `verified=true` 的升级脚本（可先用 `readRSRC` + `sha256`，纯 Python）。

## 回归

```powershell
gen\tmp\.venv\Scripts\python.exe -m pytest tests\L0\test_components.py -q   # 14 例，全离线
gen\tmp\.venv\Scripts\python.exe -m ruff check tests gen\scripts\components.py
```

CI（`.github/workflows/ci.yml`）跑 L0+L1，不含任何 LabVIEW 步骤；组件 VI 的 L2/L3 门禁只在
有 LabVIEW 的主机上手动执行。
