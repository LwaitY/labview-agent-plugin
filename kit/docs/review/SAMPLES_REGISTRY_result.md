# M4-a 采样登记器（`components/samples.json`）实现报告

- 任务：task-32（D-016 落地）｜执行：tooling-scout｜日期：2026-10-22
- 范围：纯离线，不启 LabVIEW、不碰 COM/VBS、不 git；只新增/修改下列白名单文件。
- 结论：**采样事实从"散落在 registry 占位字符串里"变成"可登记、可校验、可查缺"的独立资产**；
  现在 `samples.py validate` 能直接回答"G2 之后我还差哪几张采样"（当前 **14 缺 / P0 6 缺**）。

## 1 交付物

| 文件 | 行数 | 说明 |
|---|---:|---|
| `components/samples.json` | 43 | `labview-samples/v1`，当前 2 条**合成**样本（`verified_at=null`）；**入库**（体积小、设备无关事实，D-016） |
| `tools/samples.py` | 633 | 登记器/查询/校验 CLI：`add` `list` `lookup` `validate` |
| `tests/L0/test_samples.py` | 383 | **29 例** L0 测试（模块级 + subprocess CLI 双路） |
| `docs/skills/labview-template-extract/references/sample-registration.md` | 76 | G2 当天操作手册（≤120 行要求） |
| `docs/review/SAMPLES_REGISTRY_result.md` | 本文件 | 实现报告与接线建议 |

`git check-ignore -v components\samples.json` 输出为空（rc=1，未被 .gitignore 忽略）。

未改动（属他人任务）：`components/registry.json`、`tools/comp_fab.py`、`tools/workorder.py`、
`gen/scripts/components.py`、`tests/conftest.py`、`docs/BASELINES.md`、`docs/DECISIONS.md`。

## 2 文件格式 `labview-samples/v1`

```json
{
  "schema": "labview-samples/v1",
  "samples": [
    {
      "signature": "NumFloat64:input|NumFloat64:input|NumFloat64:output",
      "pattern": "0x10",
      "conId": 4802,
      "con_num": [0, 1, 2],
      "term_order": ["结果", "输入B", "输入A"],
      "sample_vi": "gen\\templates\\sub_add_template.vi",
      "source": "synthetic:not G2-verified",
      "verified_at": null,
      "lv_version": "25.0.0",
      "host_lv_version": null
    }
  ]
}
```

| 字段 | 类型 | 语义 | 校验 |
|---|---|---|---|
| `signature` | string | **唯一规范串** `kind:dir|kind:dir|…`（排序多重集） | 规范串 + 端子数 = `term_order` 长度 |
| `pattern` | string | 连接器 Pattern（如 `0x10`），**GUI 复制所得** | 非空 |
| `conId` | int | 连接器 conPane ID（`connector.con_id`） | 整数 |
| `con_num` | int[] | 每端子 conNum（槽位号，对齐用） | 与 `term_order` 等长 |
| `term_order` | string[] | 端子名按槽位序（GUI 里的顺序） | 字符串数组 |
| `sample_vi` | string | 采样 VI 路径（禁中文/空格；不用 `gen/tmp`） | 非空 |
| `source` | string | `synthetic:not G2-verified` / `g2:<操作者>` | 非空 |
| `verified_at` | string 或 null | 真机确认时间；**合成样本必须 null** | ISO 字符串或 null |
| `lv_version` | string 或 null | **采样 VI 自身**版本（如 `25.0.0`）；binary layout 跟它走 | 字符串或 null |
| `host_lv_version` | string 或 null | 采样时**宿主**版本（如 `25.1f0`）；只影响保存行为 | 字符串或 null |

去重键：`(signature, sample_vi)`；重复登记报 `重复`。

## 3 签名口径（与 task-31 对齐）

- 主体：**每端子 `(kind, direction)` 排序多重集**，`kind` 用 `gen/scripts/components.py` 的
  映射（`I32→NumInt32`、`Error Cluster→ErrorCluster`、`Dbl Array→Array`、`Timestamp→Timestamp`…），
  `direction` 用 `in/out` → `input/output`。
- 序列化（Lead 拍板，D-016 唯一规范）：`signature_key()` 的 `kind:dir|kind:dir|…` 就是 **`signature`
  字段本身**，`samples.json` / `donor_index.json` / 门禁全用这一串；旧的 `"N:kind(dir),…"` 形式已废弃
  （`check_samples` 会拒绝非规范串）。
- 只比"签名多重集"，**不比槽位顺序**：槽位顺序与 `(Pattern, conId)` 必须从采样 VI 成对读取（D-014）。

## 4 命令与退出码

| 命令 | 作用 | rc |
|---|---|---|
| `samples.py list [--json]` | 列出已登记采样 | 0 |
| `samples.py add --vi <VI> [--id <C>] [--source S] [--verified-at T]` | 从 VI 提取连接器事实并登记（**幂等**） | 0 成功/幂等；1 签名不符；2 用法/文件/空连接器 |
| `samples.py lookup --id <C> [--json]` | `exact` / `partial` / `none` + `diff` + `gate_hint` | 0 exact 且已验证；1 否则；2 未知组件 |
| `samples.py validate [--json]` | 全量缺采样清单（含期望签名与建议控件表） | 0 全齐；**3 有缺失（离线正常态）**；2 文件非法 |

公共参数：`--samples <path>`（默认 `components/samples.json`）、`--registry <path>`、`--json`。

### 4.1 实测（2026-10-22，venv python）

```
> python -X utf8 tools\samples.py validate
[samples] 采样：2 条（已真机确认 0 条）
[samples] registry：覆盖 0 个组件，缺采样 14 个（其中 P0 6 个）
[samples] 缺采样清单（G2 要造的临时采样 VI；expected_signature = 每端子 type+方向多重集）：
[samples]   - util.wait_ms [P0] 3 端子  ErrorCluster:input|ErrorCluster:output|NumInt32:input
[samples]     控件建议：ms（数值输入控件（表示法=I32））；error in（错误输入簇（error in））；error out（错误输出簇（error out））
...
[samples] 离线阶段这些缺失属预期（registry 全 verified=false）→ 退出码 3；
          G2 造好采样 VI 后 `samples.py add --vi <该 VI> --verified-at <时间>` 再 validate 应转 0。

> python -X utf8 tools\samples.py lookup --id util.wait_ms
[samples] util.wait_ms：期望签名 ErrorCluster:input|ErrorCluster:output|NumInt32:input（3 端子）
[samples] 结果：partial；gate_hint=NEEDS_CONNECTOR_SAMPLE
[samples]   同端子数的现有采样差异：缺 ErrorCluster(input) ×1；缺 ErrorCluster(output) ×1；缺 NumInt32(input) ×1；多 NumFloat64(input) ×2；多 NumFloat64(output) ×1
[samples]   - ms（in）：数值输入控件（表示法=I32）
[samples]   - error in（in）：错误输入簇（error in）
[samples]   - error out（out）：错误输出簇（error out）
rc=1
```

其它路径实测：`add` 首次 rc=0、二次 rc=0（"幂等，不重复写"、文件字节不变）；`add --id` 签名不符
rc=1 且不写入；空连接器 VI rc=2；未知组件 rc=2；samples 文件缺失/结构错 rc=2。

## 5 接线建议（**未动手**，因这些文件属并行任务）

| 接线点 | 现状 | 建议（一行改动量级） |
|---|---|---|
| `tools/comp_fab.py` `Evidence._load_extracts()` | 只扫 `gen/extract/*` 与 `gen/scan/refs/*` 的提取件 | 增加 `_load_samples_json()`：读 `components/samples.json`，把每条样本转成 `Sample`（signature/pattern/con_id/cons_total/source），使 `find_combo` 直接命中 G2 新登记的采样 |
| `tools/workorder.py` §3.5 | `VERIFIED_SAMPLES` 是硬编码常量 | 改为"`samples.json` 里 `verified_at` 非空者=已验证采样"，其余=待 G2 确认 |
| `tools/g2_gate.py` / `tools/offline_gate.py` | 各自判 verified/golden | 增加 `samples.py lookup --id` 的 `gate_hint`：`NEEDS_CONNECTOR_SAMPLE` 时明确报"缺采样"，与 D-010 双门禁并列（采样齐 ≠ 已 verified） |
| `tools/sampling_worksheet.py` | 生成采样工单 | 工单里直接引用 `validate --json` 的 `missing_samples[]`（避免两处维护期望签名） |
| CI | 离线门禁 | `samples.py validate` 的 **rc=3 是正常待办**，CI 不要当失败；只有 rc=1/2 才红 |

补充说明（只读核对，未改）：

- `gen/scripts/components.py` 的 `gate <id>` 目前输出 `MISSING_RUNTIME / NOT_VERIFIED / NO_GOLDEN`
  三类 issues。建议增加第四类 **`SAMPLE_MISSING`**（判据 = `samples.py lookup --id` 非 `SAMPLES_READY`），
  与 D-010 双门禁并列；该文件属 task-30 范围，本任务未动。
- `tools/comp_fab.py` 的 `Evidence` 只扫 `gen/extract`、`gen/scan/refs` 的**提取件目录**；G2 新造的
  采样 VI 在 `components/vi/**`，需先提取成目录或由 `_load_samples_json()` 直接读 `samples.json`。
- 上述接线都不改变本任务契约：`samples.py` 是只读消费者（`registry.json` / 采样 VI 均不改）。

## 6 与 D-014 / D-016 的对应

- **D-014**（禁止按端子数推断 Pattern/conId）：`add` 只读 VI 实际连接器的 `pattern`/`con_id`/`conNum`，
  不推断；`validate` 的差异明细明确写"缺/多 类型(方向)×计数"，并提示"需在 GUI 里新建"。
- **D-016**（真实 `(Pattern, conId)` 登记到 samples.json）：本任务即是该决议的落地；
  `registry.connector` 仍只是容量声明，`comp_fab` 的 probe 以"有无同签名采样"为准。
- **D-010**（双门禁）：`samples.json` 只回答"连接器可造性"，不等于组件 `verified`；
  `gate_hint=SAMPLES_READY` 仍需 registry `verified=true` + golden 才能 `place/emit`。

## 7 G2 当天 3 步（详见 reference 手册）

1. **GUI 造 VI**：按 `gen/tmp/workorders/<id>.md` 的控件表放控件、按端子顺序拖连接器，
   存为 `components/vi/<category>/sample_<id下划线>.vi`（ASCII），**保存并关闭** VI。
2. **登记**：`python -X utf8 tools\samples.py add --vi <该 VI> --id <组件> [--verified-at <时间>]`。
3. **验收**：`lookup --id <组件>`（期望 rc=0 / `SAMPLES_READY`）→ `validate`（缺失数下降）→
   后续按 `docs/COMPONENT_AUTHORING_SOP.md` S5–S9 补 `verified/golden`。

## 8 测试覆盖（29 例，全 `l0`）

| 组 | 例数 | 覆盖 |
|---|---:|---|
| 仓库资产 | 2 | schema 合法、2 条合成样本均 `verified_at=null`、con_num/term_order 对齐 |
| 签名口径 | 5 | 排序多重集、**规范串 = `signature_key()`**、旧 `N:kind(dir)` 形式被拒、P0 期望签名、差异文案 |
| `add` | 7 | 真实 VI 生成条目（0x10/4802/槽位名）、**`host_lv_version` 与 `lv_version` 分开记**、幂等字节不变、签名不符拒写、空连接器 rc2、缺 VI rc2、不改采样 VI |
| `lookup` | 5 | partial 差异、none、exact（临时 registry）、`SAMPLES_READY` 仅在有 `verified_at`、未知组件 rc2 |
| 控件建议 | 2 | error in/out 簇、out 端子必须是"显示控件" |
| `validate` | 3 | P0 6 缺 / 总 14 缺、覆盖为 0 时 rc3、全齐 rc0、文本提示 G2 步骤 |
| schema | 4 | 缺字段/重复/非法 pattern·conId/结构错 rc2 |
| `list --json` | 1 | JSON 往返 |

不覆盖：真实 LabVIEW 连接器读取（等 G2 真机）、comp_fab 接线后的 probe 结果、`verified_at` 真机语义。

### 8.1 全仓门禁（2026-10-22 实测）

```
> gen\tmp\.venv\Scripts\python.exe -X utf8 -m ruff check .
All checks passed!

> gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest -q
618 passed, 2 skipped in 124.34s (0:02:04)
```

（2 skipped = L2 骨架，`LV_AVAILABLE` 未设；CI 永不跑 L2/L3/L4。中间有一次全仓跑出现
`test_comp_fab.py::test_selftest_script_is_green` 偶发失败，单独与复跑均绿——并发任务共享
`gen/tmp` 临时目录所致，非本任务改动引起。）

## 9 环境

- 解释器：`gen\tmp\.venv\Scripts\python.exe`（3.12.10）
- pytest 9.1.1 / ruff 0.17.1 / jsonschema 4.26.0（仅测试依赖，工具主体纯 stdlib）
- 全程未联网、未启 LabVIEW、未 git add/commit

## 10 已知限制与已拍板结论

1. **2 条样本均为合成**（`Test-SubVI-Add.vi` 是 2 端子 / 12 槽部分分配，不能当 3–6 端子组件采样）。
2. ~~签名格式二选一~~ → **已拍板**：`signature` 字段 = `signature_key()` 的
   `kind:dir|kind:dir|…` 单串（唯一规范）；旧 `N:kind(dir),…` 已废弃并被 `check_samples` 拒绝；
   `donor_index` 同口径（已通知 code-auditor）。
3. ~~lv_version 写宿主还是样本~~ → **已拍板**：`lv_version` = **采样 VI 自身版本**（binary layout 跟它走），
   宿主版本另存可选字段 `host_lv_version`（只影响保存行为，可为 null）。
   理由：G2 在 25.1f0 宿主里打开 23/25 旧样本，混记会误导 D-016 的"同图案可复用"判断。
4. ~~samples.json 是否入库~~ → **已拍板并核实**：入库（体积小、设备无关事实，D-016）；
   `git check-ignore -v components\samples.json` 输出为空。

## 11 变更文件清单（`git status --porcelain` 实测，均未 commit）

```
??  components/samples.json                                   （建议入库，D-016）
??  tools/samples.py
??  tests/L0/test_samples.py
??  docs/skills/labview-template-extract/references/sample-registration.md
??  docs/review/SAMPLES_REGISTRY_result.md
```

说明：以上 5 个文件全部是**新增**；本任务没有修改任何已有文件（`components/registry.json`、
`tools/comp_fab.py`、`tools/workorder.py`、`gen/scripts/components.py`、`tests/conftest.py` 均未动）。
