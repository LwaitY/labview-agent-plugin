# B 轴接线报告：`components/samples.json` × 三处消费方（task-37）

> 完成时间：2026-10-22　｜　纪律：未 `git add/commit`、未联网、未启 LabVIEW/COM/VBS，只改白名单文件。
> 相关决策：D-016（采样登记表）、D-014（不许按端子数推 Pattern/conId）、D-010（双门禁）。

## 1. 目标

D-016 落地后 `components/samples.json` 是「连接器 Pattern/conId 到底有没有被真机确认」的**唯一事实源**。
本任务把它接到三个消费方，让三处对同一个组件给出**一致**的判定，并且默认 fail-closed：

| 消费方 | 之前 | 现在 |
| --- | --- | --- |
| `tools/workorder.py` §3.5 | 只看 `vi_ir` 扫描的模板 + 手工 `VERIFIED_SAMPLES` 名单 | **3.5.1 读 samples.json（权威）** + 3.5.2 扫描参考（降级、明确标注非权威） |
| `tools/comp_fab.py` probe/build | `probe` 只报 GU 采样组合；`build` 只要求 probe 绿 | `Evidence(samples_path=…)` + `component_verdict.sample`，build 过 **build_gate**（synthetic 也拦） |
| `gen/scripts/components.py` gate | D-010 三件套（verified/golden/VI 存在） | 新增第 6 项 **`SAMPLE_MISSING`**（fail-closed），且 gate 判定可被 `sample_decision` 单独查看 |

Lead 补充的两条也在本任务内：**数量断言数据驱动**（不写死 14）、**Bool/canonical kind 唯一口径**。

## 2. 改动文件

| 文件 | 行数 | 改动 |
| --- | ---: | --- |
| `tools/workorder.py` | 1047 | §3.5 拆 3.5.1/3.5.2；`sample_status()`/`sample_status_section()`；`--samples`；`--no-template-candidates` 只关参考表 |
| `tools/comp_fab.py` | 835 | `SAMPLES_PATH`；`Evidence.sample_status()`；`build_gate()`；`--samples`；probe/matrix 输出 `samples_json`；blocked 行打印 `gate=` 码 |
| `gen/scripts/components.py` | 975 | `sample_decision()`；`gate(..., samples_path=)` 第 6 项；`place/emit/require_gate` 透传；`--samples` |
| `tools/comp_fab_selftest.py` | 248 | `[3]` 先 fail-closed（synthetic→rc3）再「换 verified 登记表才 build」；`[2]` samples_json 契约；`[4]` synthetic 负例 |
| `tests/L0/test_workorder.py` | 540 | §3.5 断言按 3.5.1 重写；签名与 samples.py 交叉校验；P0/顺序/类别数据驱动 |
| `tests/L0/test_comp_fab.py` | 439 | `_write_samples`；closed/probe/build 的 sample 断言；**e2e** 用例；registry 条数数据驱动 |
| `tests/L0/test_components.py` | 388 | gate 的 `SAMPLE_MISSING`/`sample_decision`；数量断言数据驱动；ruff 清理 |
| `tests/L0/test_samples.py` | 415 | `samples_needed` 数据驱动；`TYPE_MAP↔KIND_TO_TYPE` 往返 + `Bool`/`DBL` 别名 |
| `docs/review/SAMPLES_WIRING_result.md` | 本文件 | 交付报告 |

`components/samples.json`、`components/registry.json`、`gen/scripts/components.py` 的 **schema 均未放宽**（`REGISTRY_JSON_SCHEMA` 保持 `additionalProperties: False`，等 D-017）。

## 3. 设计

### 3.1 签名口径（唯一规范）

- 规范 kind = `vi_ir` 类型名：`NumFloat64 / NumInt32 / NumUInt32 / NumUInt16 / Boolean / String / Path / Array / Refnum / Timestamp / ErrorCluster / Cluster`。
- 签名串 = `kind:dir` 排序多重集，`|` 连接，例如 `NumFloat64:input|NumFloat64:input|NumFloat64:output`。
- `Bool`、`DBL` 只是 registry 里的**同义类型串**，进签名前必须归一（`Bool→Boolean`、`DBL→NumFloat64`）；签名里出现 `Bool`/`DBL` 视为错误。
- `tools/samples.py::TYPE_MAP` 已补 `"Bool": "Boolean"`、`"DBL": "NumFloat64"`；`KIND_TO_TYPE` 与 `TYPE_MAP` 做往返断言（`tests/L0/test_samples.py::test_type_map_and_kind_to_type_roundtrip`）。

### 3.2 workorder §3.5（权威 vs 参考）

- `### 3.5.1 采样登记状态（components/samples.json，权威；D-016）`
  - `verified` → 「✅ 已验证采样」+ 采样 VI/Pattern/conId/verified_at + 「成对复制 Pattern 与 conId」；
  - `synthetic` → 「⚠ 已登记但未真机确认」+ 先补验证；
  - `partial`/`none` → 「待采集」+ **需在 GUI 里新建**同签名采样 VI（D-014 不许猜）；partial 逐条列差异；
  - `unknown`（表不可读）→ 「⚠ 无法判定」+ 先跑 `samples.py validate`。
- `### 3.5.2 模板扫描参考` 降级：明确写「非权威」「采样状态来自旧手工名单，是否已验证以 3.5.1 为准」。
- `--no-template-candidates` 只跳过 3.5.2 的 `vi_ir` 扫描（省 ~10s），**3.5.1 永远生成**——登记状态是门禁事实，不能被「关掉参考表」连带关掉。
- 第 3 节「采样模板路径」行改由 `sample_status()` 决定（verified/synthetic/待填三态）。
- `--samples` 可选（默认 `components/samples.json`），测试用临时表。

### 3.3 comp_fab（证据 + fail-closed）

- `Evidence(repo=REPO, samples_path=None)`：懒加载 samples.json，记 `{path, registered, error}`；`sample_status(signature)` 返回
  `{signature,status(verified/synthetic/partial/none/unknown),registered,sample_vi,pattern,conId,verified_at,diff,source,error}`。
- `probe` 的 `component_verdict` 新增 `sample`；`evidence` 新增 `samples_json`；`matrix` 顶层新增 `samples_json`。
- `build_gate(probe_rec) -> (allowed, reason)`：

| reason | 含义 |
| --- | --- |
| `READY` | 可 build |
| `PROBE_NOT_GREEN` | probe 非 `offline_fabricable` |
| `SYNTHETIC_SAMPLE_ONLY` | 同签名只有 `verified_at=null` 的离线骨架登记 |
| `SAMPLE_PARTIAL` | 有同端子数但无同签名采样 |
| `MISSING_VERIFIED_SAMPLE` | samples.json 里完全没有同签名条目 |
| `SAMPLES_UNAVAILABLE` | 登记表不可读 |

- `--samples` 贯通 probe/matrix/build；build 非 JSON 输出打印 `COMP_FAB_BUILD=BLOCKED rc=3 gate=<CODE> reason=<中文>`，便于脚本抓码。

### 3.4 `components.py` gate

- `sample_decision(comp, samples_path=None)` 纯读文件、不依赖 `tools/samples.py`（组件脚本要能单独拷走），返回 `{signature,path,status,verified,registered,sample_vi,pattern,conId,verified_at,error}`。
- `gate()` 判据顺序：①组件存在 → ②`verified is True` → ③`golden` 非空 → ④golden 文件存在 → ⑤VI 文件存在 → ⑥**`SAMPLE_MISSING`**。
  第 6 项**放在最后**：前 5 项不全时先报更可操作的 D-010 问题；三件套齐全后才提示「还差采样登记」。
- `place/emit/GateBlocked/issues` 全部透传采样问题（`code=SAMPLE_MISSING`，`severity=error`）。
- `gate/place/emit` 均接受 `samples_path`，CLI 提供 `--samples`。

### 3.5 三处行为矩阵（同一组件、同一 samples.json）

| samples.json 命中 | workorder §3.5.1 | comp_fab build | components.py gate |
| --- | --- | --- | --- |
| 同签名 + `verified_at` 非空 | ✅ 已验证采样 | `READY`（probe 绿时） | 放行 → place/emit 停在 `NotImplementedError`（等 G2） |
| 同签名、`verified_at` 空 | ⚠ 待补验证 | `SYNTHETIC_SAMPLE_ONLY` rc3 | `SAMPLE_MISSING` rc4 |
| 只有同端子数 | 待采集 + 差异 | `SAMPLE_PARTIAL` rc3 | `SAMPLE_MISSING` rc4 |
| 无 | 待采集（需 GUI 新建） | `MISSING_VERIFIED_SAMPLE` 或 probe 先拦 | `SAMPLE_MISSING` rc4 |
| 登记表不可读 | ⚠ 无法判定 | `SAMPLES_UNAVAILABLE` rc3 | `SAMPLE_MISSING`（带 error） |

## 4. 数量断言数据驱动（Lead 补充要求）

task-38 把 registry 从 14 条扩到 **19 条**（`visa.measure / parse.float_list / stats.mean / assert.compare / string.compare`），以下断言全部改为「从 registry/samples 实际值计算」：

| 位置 | 旧写法 | 新写法 |
| --- | --- | --- |
| `tests/L0/test_components.py` | `EXPECTED_COMPONENTS = 14`、`len(...) == 14`、`"14 个组件"` | `MIN_COMPONENTS = 14` + `len(REGISTRY_ON_DISK["components"])`；`assert len(ids) >= MIN_COMPONENTS` |
| `tests/L0/test_comp_fab.py` | `len(ids) == 14` | 与磁盘 registry 逐 id 相等 + `>= 14` |
| `tests/L0/test_samples.py` | `report["samples_needed"] == 14` | `== len(registry["components"])` + `>= 14` |
| `tests/L0/test_workorder.py` | `EXPECTED_ORDER`（14 id 列表）、`EXPECTED_MINUTES`（14 项）、`rest == sorted(rest, key=order_key)` 硬绑定、`category=util` 只列 2 个 | `ANCHOR_MINUTES`（只锁公式锚点）+ P0 用 `set` 断言 + `order_key` 数据驱动；util 类别按 registry 过滤 |

> 另：`test_workorder.py` 的 `test_signature_matches_samples_tool` 新增，锁定「工单签名 == `samples.py` 签名」（防两套实现漂移）。

## 5. 验收命令与实测输出（2026-10-22，venv `gen\tmp\.venv`）

```powershell
# 1) 本任务四个测试文件（全部离线，不启 LabVIEW）
python -m pytest tests\L0\test_comp_fab.py tests\L0\test_components.py `
  tests\L0\test_workorder.py tests\L0\test_samples.py -q
# → 193 passed in 73.96s

# 2) 全仓（含 L2/L3 跳过）
python -m pytest -q
# → 780 passed, 5 skipped in 149.03s（5 skip = 3 条 northstar 签名口径待对齐 + 2 条 LV_AVAILABLE）

# 3) ruff
python -m ruff check .
# → All checks passed!

# 4) comp_fab 自测（含新增 fail-closed / 正向 build）
python -X utf8 tools\comp_fab_selftest.py
# → COMP_FAB_SELFTEST=PASS 161/161

# 5) 采样登记现状（离线预期 rc=3）
python -X utf8 tools\samples.py validate --json
# → rc=3；samples_total=2、samples_verified=0、samples_needed=19、p0_missing_count=6

# 6) 工单权威区（partial：缺 ErrorCluster/NumInt32 端子，多 NumFloat64）
python -X utf8 tools\samples.py lookup --id util.wait_ms
# → rc=1；结果：partial；gate_hint=NEEDS_CONNECTOR_SAMPLE
#   "需在 GUI 里新建该签名的临时采样 VI（D-014：不许按端子数推断 Pattern/conId）"

# 7) comp_fab probe 的 sample 证据
python -X utf8 tools\comp_fab.py probe --id util.wait_ms --json
# → component_verdict.sample.status=partial、registered=0、verified=0
#   evidence.samples_json={"path":"D:\\labviewAI\\components\\samples.json","registered":2,"error":null}

# 8) gate（现 19 条全部 verified=false → 先报 D-010）
python -X utf8 gen\scripts\components.py gate util.wait_ms --json
# → rc=4；problems=['NOT_VERIFIED：…','NO_GOLDEN：golden=None…','MISSING_VI：components/vi/util/util_wait_ms.vi']

# 9) P0 工单（6 份 + INDEX，幂等）
python -X utf8 tools\workorder.py --p0 --index --out gen\tmp\wo_p0
# → wrote 6 work order(s)；INDEX -> gen\tmp\wo_p0\INDEX.md（7 个文件）
#   两次生成 sha256 聚合一致：96d063a3ed59c69f747c34f99a99491fd6f3047f8ff2690838ffe09db87026c7
```

`SAMPLE_MISSING` 的实测证据（真实 registry 会被 D-010 前 5 项先拦，故用测试构造「三件套齐全」的合成组件）：

- `tests/L0/test_components.py::test_d010_gate_requires_verified_sample` → gate `ok=False`、problems 含 `SAMPLE_MISSING`、`place` 抛 `GateBlocked`；
- `tests/L0/test_comp_fab.py::test_build_is_closed_without_verified_sample` → build rc=3、`gate=SYNTHETIC_SAMPLE_ONLY`、不落盘。

## 6. 新增测试（本次关键用例）

| 测试 | 覆盖点 |
| --- | --- |
| `test_comp_fab.py::test_e2e_verified_sample_unblocks_build_and_gate` | **端到端**：登记 verified 采样 → comp_fab `build_gate=READY` → gate 放行 → `place` 停在 `NotImplementedError` |
| `test_comp_fab.py::test_build_is_closed_without_verified_sample` | synthetic 采样不允许 build（rc=3，无产出） |
| `test_comp_fab.py::test_probe_reports_sample_status` | probe 输出 `component_verdict.sample` |
| `test_comp_fab.py::test_build_synthetic_candidate` | 换 verified 登记表后 build 成功（候选件 + 自检） |
| `test_components.py::test_d010_gate_requires_verified_sample` | gate 第 6 项 + place 抛 GateBlocked |
| `test_components.py::test_sample_decision_reports_status` | missing/synthetic/verified 三态 |
| `test_workorder.py::test_candidates_section_present` / `test_signature_matches_samples_tool` | §3.5.1 文案与签名一致性 |
| `test_workorder.py::test_no_candidates_flag` | 关参考表但保留 3.5.1 |
| `test_samples.py::test_type_map_and_kind_to_type_roundtrip` | Bool/DBL 别名、kind 唯一规范往返 |
| `test_samples.py::test_validate_reports_p0_missing` | `samples_needed` 数据驱动 |

## 7. 覆盖 / 不覆盖

**覆盖**：三处判定一致；samples 五态；fail-closed（synthetic/partial/none/unavailable）；`--samples` 注入；幂等（无时间戳）；签名口径往返；数量断言随 registry 增长不红。

**不覆盖**：
- 真正的 `verified_at`（G2 在 GUI 里做完采样、`samples.py add --verified-at` 之后才会出现 0 转正）；
- `bed_path`/`signature` 等 registry 新字段与 `Array<NumFloat64>` 规范 kind 的对齐（D-017，见 §8）；
- northstar / plan_validate 链路（本次未改，也不受影响）。

## 8. 遗留与后续（交 Lead / 下一任务）

1. **canonical kind 待 D-017**：`tests/L0/test_registry_northstar.py::test_signature_matches_samples_module` 现有 3 条 `skip`——它按 `Array<NumFloat64>` 规范，而 `samples.TYPE_MAP` 仍映射 `Dbl Array→Array`。这是**故意的显式 skip**（不是红），D-017 定案后一并切。
2. **`M4A_WORKORDER_result.md` 行号过时**：工单新增 3.5.1 后每份从 121–127 行变成约 125–140 行；该报告属 task-23 交付物，不在本任务写白名单，未改。
3. `components/registry.json` 仍 19 条全 `verified=false`、`samples.json` 仅 2 条 synthetic → **离线阶段三处必然全拦**，这是预期；转正要等 G2。
4. gate 第 6 项放最后的取舍：`verified/golden/VI` 未齐时只报 D-010 问题（可操作），三件套齐后才报采样缺失；测试已锁这个顺序。
5. 未 `git add/commit`；`gen/tmp/wo_demo*`、`wo_p0*` 为本次验收产物（gitignored），可由 Lead 顺手清掉。

## 9. 变更文件清单（git status 视角，未提交）

```
 M tools/workorder.py
 M tools/comp_fab.py
 M tools/comp_fab_selftest.py
 M gen/scripts/components.py
 M tests/L0/test_workorder.py
 M tests/L0/test_comp_fab.py
 M tests/L0/test_components.py
 M tests/L0/test_samples.py
?? docs/review/SAMPLES_WIRING_result.md
```
