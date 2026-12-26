# 数组 kind 统一为 `Array<元素>`（D-017）— task-41

> 把**端子级/控件级**数组 kind 从裸 `Array` 统一为 `Array<元素>`，消 3 条长期 `pytest.skip`，
> 让 `vi_ir → samples / comp_fab / workorder / donor_index / call_plan / components` 同名。
> 零 COM/VBS、未启动 LabVIEW、未 `git commit`。目录：1 结论 · 2 改动 · 3 实现 · 4 验收 ·
> 5 妥协 · 6 对应 · 7 未验证 · 8 复现。

## 1. 结论摘要

- `vi_ir` 端子/控件记录输出 `Array<NumFloat64>`；`types.types[*].type` 仍为结构名 `Array`（D-017 两套命名空间）。
- 全链路 `Dbl Array → Array<NumFloat64>` 对齐；`call_plan.terminal_kind()` 前缀匹配自动归 `array`（未改代码，已测）。
- 3 条 skip 归零：全仓 pytest `780 passed, 5 skipped` → **`784 passed, 2 skipped`**（仅剩 2 条 L2 无 LabVIEW 预期 skip），0 failed。
- `donor_index.json` 按新口径重生成：**33 donors / 75 extracts / 最大 16 端子不变**，仅含数组的 signature 项变化。
- 8 条验收全绿：`VI_IR_SELFTEST=PASS 80/80`、`ruff check .` 全绿、`COMP_FAB_SELFTEST=PASS 161/161`、
  `OFFLINE_GATE=PASS rc=0`、`DOCS_LINT_RESULT=OK blocking=0 total=314`。

## 2. 改动清单

| 文件 | 改动 | before → after | 为什么 |
|---|---|---|---|
| `tools/vi_ir.py` | 新增 `array_element_ft()`/`kind_name()`；`_terminals`、`_fp_lists` 改用它 | 端子 `Array` → `Array<NumFloat64>` | 端子级 kind 带元素类型；types 段不动 |
| `tools/vi_ir_selftest.py` | 新增 **G9**（5 条断言）并在 `main()` 调用 | 75 → **80** 条 | 锁端子/控件带元素、types 结构名、合成 `Array<NumInt32>` 与空数组回退 |
| `tools/samples.py` | `TYPE_MAP["Dbl Array"]`、`KIND_TO_TYPE["Array"]`、`CONTROL_HINTS` 键 | `Array` → `Array<NumFloat64>` | 签名唯一实现须输出规范 kind |
| `components/samples.json` | 第 2 条 sampling signature | `Array:input|...` → `Array<NumFloat64>:input|...` | 采样数据与签名实现同名 |
| `tools/comp_fab.py` | `TYPE_MAP["Dbl Array"]` | `Array` → `Array<NumFloat64>` | 装配按 kind 对拍端子 |
| `tools/workorder.py` | 两个映射值 + 新增 `_family_base()` 归一化 | `Array` → `Array<NumFloat64>`；`Array<...>` 归 `Array` 家族 | 工单家族判定兼容新旧写法 |
| `tools/donor_index.py` | 新增 `flat_kind()`，`parse_iuse_nodes` 用它 | 签名项 `Array` → `Array<...>` | donor 选型须与 callee kind 同名 |
| `gen/scan/refs/donor_index.json` | 重新生成（任务允许的唯一 `gen\` 写） | 规模 33/75/16 不变 | 旧索引裸 `Array` 口径，`--check` 报 `DRIFT` |
| `gen/scripts/components.py` | `SAMPLES_KIND["Dbl Array"]`（L111） | `Array` → `Array<NumFloat64>` | schema 名 ↔ kind 双向映射补全 |
| `tests/L0/test_registry_northstar.py` | 删 skip 分支，改真断言 + 映射一致性断言 | `4 skipped` → 0 | 口径已对齐，skip 失去理由 |
| `tests/L0/test_call_plan.py` | 期望值改 `Array<NumFloat64>`；新增 1 条归一键 | 新增 1 条 | 锁住 `Array<NumInt32>` 也归 `array` |
| `docs/DECISIONS.md` / `docs/review/REGISTRY_NORTHSTAR_result.md` | D-017 追加"落地（wave-9）"；旧口径标"已统一" | — | 决策与报告随实现更新 |

## 3. 关键实现

```python
def array_element_ft(self, ft: int) -> int | None:
    """Array 的 FlatTypeID → 第一个非 Void 子元素 FlatTypeID（取不到返回 None）。"""
    raw = self.defs.get(ft)
    if not raw:
        return None
    blk = _parse_td_block(raw, raw.find("<TypeDesc"))
    for child in _td_children(blk["inner"]):
        cft = int(child["TypeID"])              # 子元素也是 FlatTypeID 本尊
        if self.type_name(cft) not in (None, "Void"):
            return cft

def kind_name(self, ft: int, _depth: int = 0) -> str | None:
    """D-017：Array → `Array<元素>`（递归；深度≥8 或取不到元素时回退裸名）。"""
```

- （上段为节选，完整实现见 `tools/vi_ir.py:456-510`）`_terminals()` 用 `main.kind_name(ft)` 填 `type`；`_fp_lists()` 同理（控件/指示器）；`types[*]["type"]` 与 `subvi_refs` 未动。
- `tools/donor_index.py` 的 `MainIndex.flat_kind()` 用同一规则，`parse_iuse_nodes()` 的 `type_name` 改用它。

## 4. 8 条验收实录

全部用 `gen\tmp\.venv\Scripts\python.exe -X utf8`。

**① `tools\vi_ir.py "gen\templates\Test-SubVI-Add.vi" --json`**

```
terminals: 数值=NumFloat64, 数组=Array<NumFloat64>
controls : 数组=Array<NumFloat64>
types.types[*].type: Void,NumFloat64,Array,Function,Function,NumUInt32,NumInt32,NumFloat64
```

**② `tools\vi_ir_selftest.py`** → `VI_IR_SELFTEST=PASS 80/80  (skipped 0, 8.7s)`（含 `G9 D-017 数组 kind`）

**③ `-m pytest -q`**

```
784 passed, 2 skipped in 224.11s (0:03:44)
SKIPPED [1] tests\L2\test_generate_skeleton.py:31: LV_AVAILABLE 未设置 …
SKIPPED [1] tests\L2\test_run_vi_skeleton.py:27: LV_AVAILABLE 未设置 …
```

对比基线 `780 passed, 5 skipped`：0 failed、skip −3（任务目标）、passed +4（3 转真断言 + 1 新增）。

**④ `-m ruff check .`** → `All checks passed!`

**⑤ `tools\samples.py validate`** → `samples_validate_rc=3`（registry 未验证阶段预期），签名均为
`Array<NumFloat64>:input|…`（`file.write_csv`/`file.read_csv`/`visa.measure`/`parse.float_list`/`stats.mean`），
**不再出现裸 `Array:` 旁支写法**。

**⑥ `tools\comp_fab_selftest.py`** → `COMP_FAB_SELFTEST=PASS 161/161`，rc=0

**⑦ `tools\offline_gate.py`** → `OFFLINE_GATE=PASS rc=0 logs=…\gen\verify\offline_20261022_224943`

**⑧ `tools\docs_lint.py`** → `DOCS_LINT_RESULT=OK blocking=0 total=314 rc=0`

**附：`tools\donor_index.py` 重生成**

```
DONOR_INDEX=DRIFT                     # 重生成前：旧索引是裸 Array 口径
DONOR_INDEX=33 donors/75 extracts max_term_count=16
BY_TERM_COUNT={"1":3,"3":3,"4":6,"5":1,"8":1,"10":2,"12":11,"16":6}
with_iuse=33 extracts_scanned=75
```

33/75/16 与旧值完全一致 → 只改命名口径、未改可调用集合；差异仅含数组的 14 处 signature 项。

## 5. 口径妥协与未改动项

| 项 | 处理 | 理由 |
|---|---|---|
| `types.types[*].type` | 保持 `Array` | 任务硬约束（只改端子/控件级）；结构视图供回写层 |
| `components/registry.json` | 未改 | 禁止清单；`Dbl Array` 是 schema 名，签名层做映射 |
| `gen/scripts/components.py` 的 `"Array"`（~L555–600） | 未改 | 是 Python **实参值**类型（`python_type_of` 对混杂 list 返 `"Array"`；`type_compatible` 的 `actual in ("Array","Unknown")`），与 kind 命名空间无关，改了会误伤实参校验 |
| `gen/scripts/call_plan.py` | 未改代码 | `terminal_kind()` 已是 `KIND_MAP` 前缀匹配，`Array<...>` 自动归 `array`（已测） |
| `offline_gate`/`g2_gate`/`pyproject.toml`/`.github/`/`gen/verify/golden/**` | 未触碰 | 禁止清单 |
| `git` | 未 add/commit | 由 Lead 统一提交 |

## 6. 与 D-017 的对应

D-017 要求签名只允许 vi_ir kind 名（`NumFloat64 / NumInt32 / Boolean / String / Path / ErrorCluster / Array<...>`，
格式 `kind:dir|kind:dir|…`，禁 `Bool`/`DBL` 旁支写法）。本次把其中最后一类 `Array<...>` 从"声明"落到实现：
生产端（`vi_ir`）真产出带元素名的 kind；消费端全部映射同名；校验端（`test_registry_northstar`）不再 skip，
任何一方漂移都会直接红。

## 7. 未验证项

1. **真机 G2**：全离线；`Array<...>` 只是字符串层类型事实，未验证"用它匹配真实采样 VI"能命中（需 G2 造采样后 `samples.py add`）。
2. **多元素类型**：仓库内只有 `Array<NumFloat64>` 实例；`Array<NumInt32>` 靠合成 VCTP 单测覆盖，未在真实 .vi 验证。
3. **kind → 结构定义反查**：仍依赖 `flat_type_id` 索引；若回写层未来需要按 kind 反查 TypeDesc，需新 API（本次未加）。

## 8. 复现命令

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
& $py -X utf8 tools\vi_ir.py "gen\templates\Test-SubVI-Add.vi" --json   # ①
& $py -X utf8 tools\vi_ir_selftest.py                                  # ② 80/80
& $py -X utf8 -m pytest -q                                             # ③ 0 failed
& $py -X utf8 -m ruff check .                                          # ④
& $py -X utf8 tools\samples.py validate                                # ⑤ rc=3 预期
& $py -X utf8 tools\comp_fab_selftest.py                               # ⑥
& $py -X utf8 tools\offline_gate.py                                    # ⑦
& $py -X utf8 tools\docs_lint.py                                       # ⑧
& $py -X utf8 tools\donor_index.py --check                             # 附：口径检查
```
