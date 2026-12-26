# M3-a3：call_gen 通用化（按 callee 真实端子表动态规划）结果报告

> 任务：task-21。目标是把 `gen\scripts\call_gen.py` 从「写死 3 端子全数值 + 1 端子 vi.lib donor」
> 升级为「读 callee 连接器端子表 → 规划 → 按计划生成」。全部离线完成，
> 真机（G2）只需一条命令复验。
>
> 结论先行：**规划层已打通并离线自证**（3 个真实 callee 全部出计划，其中 2 个 ready），
> `build` 已改为「guard → plan → 按 plan 取 term_map/donor」，旧 CLI 与旧行为保持；
> **真正生成任意端子数的 VI 仍受两件事限制**：(a) 现成 iUse donor 只有 1/3 端子，
> (b) 骨架 FP 只有数值控件且 call_gen 只接数值端子。因此 5 端子 Python 型 callee
> 的计划是「带 blocker 的 BLOCKED_PLAN」，而不是假绿。

## 目录

- [1. 改动清单](#1-改动清单)
- [2. plan schema](#2-plan-schema)
- [3. 三个 callee 的实测输出（原文）](#3-三个-callee-的实测输出原文)
- [4. 仓内 16 个模板的连接器普查](#4-仓内-16-个模板的连接器普查)
- [5. 能力边界：能做什么 / 仍需 G2 什么](#5-能力边界能做什么--仍需-g2-什么)
- [6. 已知不支持](#6-已知不支持)
- [7. 兼容性与门禁实测](#7-兼容性与门禁实测)
- [8. G2 后的一条验证命令](#8-g2-后的一条验证命令)
- [9. 风险与遗留](#9-风险与遗留)

---

## 1. 改动清单

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `gen\scripts\call_plan.py` | 新增（496 行） | 纯离线规划层：读 callee → 端子表/类型闭包 → `term_map`/donor/blocker → JSON plan |
| `gen\scripts\call_gen.py` | 修改（163→234 行） | `build` 改为 plan 驱动；新增 `plan` 子命令；`build` 增加 `BLOCKED_LV` 门禁 |
| `tests\L0\test_call_plan.py` | 新增（256 行，14 例） | L0 契约测试（零 COM、零 VBS） |
| `docs\review\M3A3_CALLGEN_result.md` | 新增 | 本报告 |

`call_plan.py` 的关键位置：

| 位置 | 内容 |
| --- | --- |
| `gen\scripts\call_plan.py:40` | `PLAN_SCHEMA = "call_plan/v1"` |
| `gen\scripts\call_plan.py:49` | `DONORS = {1: iuse1, 3: iuse3}`（含 uid / donor 内 callee 标签 / 提取目录） |
| `gen\scripts\call_plan.py:100` | `terminal_kind()`：`Num*`→numeric、`Boolean`/`String`/`Path`/`Cluster`/`Refnum`/`Void` 分类 |
| `gen\scripts\call_plan.py:117` | `control_name()`：`<out|in>_<槽位>[_<label slug>]`，强制 ASCII 可预测 |
| `gen\scripts\call_plan.py:144` | `load_callee_doc()`：`python -X utf8 tools\vi_ir.py <vi> --types --json`（子进程，无 COM） |
| `gen\scripts\call_plan.py:193` | `build_plan()`：纯函数，输入 IR dict → plan |
| `gen\scripts\call_plan.py:395` | `plan_for_vi()`：读 callee + 构造计划 |
| `gen\scripts\call_plan.py:454` | `cmd_plan()`：`--json` 时 stdout 只放 JSON（状态行走 stderr） |

`call_gen.py` 的关键位置：

| 位置 | 内容 |
| --- | --- |
| `gen\scripts\call_gen.py:52` | `_callee_path()`：显式 callee > `VILIB_CALLEE` > `DEFAULT_CALLEE`（与旧逻辑一致） |
| `gen\scripts\call_gen.py:59` | `_donor_for(plan)`：按 plan 选 iuse1/iuse3 的目录、uid、donor 内标签 |
| `gen\scripts\call_gen.py:66` | `_extract_callee()`：抽出的公共提取步骤（vilib/本地两条路共用） |
| `gen\scripts\call_gen.py:79` | `build(..., plan=None)`：旧签名 + 新可选 `plan`；plan 未就绪 → `BLOCKED_PLAN` 并返回失败 |
| `gen\scripts\call_gen.py:156` | `_plan_argv()`：`call_gen plan` → `call_plan` CLI 的参数翻译 |
| `gen\scripts\call_gen.py:182` | 新子命令 `plan`（`--callee/--vilib/--name/--json/--out/--strict`） |
| `gen\scripts\call_gen.py:200-204` | `build` 前的 `guard_labview()`；不在场 → 打 `BLOCKED_LV=` 并 `return 78` |

设计要点：plan 里的 `term_map` 值**直接取 callee 连接器槽位 `conNum`**——因为 donor 里
iUse 节点的 term 顺序就是连接器槽位顺序（`gen\scan\refs\iuse3\main_BDHb.xml` 实测
term 的 `paramIdx` 依次为空(0)/1/2），且 `subvi_gen.build` 正是用 donor term 的
`paramIdx` 去索引 callee 连接器子项（`gen\scripts\subvi_gen.py:253-259`）。
3 端子沿用旧约定 `{"out":0,"in_b":1,"in_a":2}`，与旧硬编码 `{"out":0,"in_a":2,"in_b":1}` 等价。

---

## 2. plan schema

`PLAN_SCHEMA = "call_plan/v1"`，顶层字段：

| 字段 | 含义 |
| --- | --- |
| `callee` | `{vi, name, stem, source(local|vilib), sha256}` |
| `link` | `{mode(relative|vilib), name, vilib_path[]}`（vilib 时从 `vi.lib` 之后切目录段） |
| `connector` | `{conp_index, connector_flat_type_id, pattern, con_id, conPane_uid, slot_count, cons_total, terminal_count}` |
| `terminals[]` | 每端子 `{slot, index, type, type_flat("0xNN"), type_flat_int, kind, direction, flags, label, on_connector, direction_crosscheck, control{name,role}}`，按 `slot` 升序 |
| `caller` | `{name, mode(out|param|null), controls[], term_map{}, fp_control_uids{}, wiring[]}` |
| `type_import` | `{count, roots[], import_order[], assignments[], next_ftid, violations[], stats{reuse,append}, missing[]}`（`plan_remap` 原样透出） |
| `donor` | `{name, term_count, uid, callee_name, extract_dir}` 或空 |
| `blockers[]` / `blocker_codes[]` | 每条 `{code, detail, slots[]}`；code 见下 |
| `warnings[]` | 方向交叉校验不一致、未真正上连接器等 |
| `call_gen_ready` | `blockers` 为空才为 true |

blocker code：`NO_TERMINALS`（空连接器）、`NEEDS_DONOR`（端子数没有现成 donor）、
`UNSUPPORTED_TERMINAL_TYPE`（非数值端子 / Void 占位）、`UNSUPPORTED_LAYOUT`
（输出/输入组合不是 1 输出或 1 输出+2 输入）、`MISSING_TYPE`（端子 FlatTypeID 在 VCTP 无定义）、
`CONNECTOR_INCONSISTENT`（`terminal_count` 与端子列表不一致）。

重要事实：**槽位不是枚举序号**。Python 型 callee 的端子 `conNum` 是 `0/3/8/10/11`
（12 槽连接器里挑 5 个），`gen\scripts\call_plan.py:213` 一律按 `conNum` 映射，
不按列表下标。

---

## 3. 三个 callee 的实测输出（原文）

### 3.1 `gen\templates\sub_add_template.vi`（3 端子 NumFloat64，本地相对链接）

```text
$ gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py plan --callee gen\templates\sub_add_template.vi
CALL_PLAN=OK
CALLEE=sub_add_template.vi source=local terminals=3 slots=3 pattern=0x10 conId=4802
  TERM slot=0 output NumFloat64   0x00             control=out_0
  TERM slot=1 input  NumFloat64   0x01             control=in_1_b
  TERM slot=2 input  NumFloat64   0x02             control=in_2_a
MODE=param TERM_MAP={"in_a": 2, "in_b": 1, "out": 0}
TYPE_IMPORT=count=6 roots=3 import_order=4 reuse=3 append=0
DONOR=iuse3 uid=922 term_count=3
BLOCKERS=NONE
CALL_GEN_READY=yes
```

### 3.2 `vi.lib\Utility\High Resolution Relative Seconds.vi`（1 端子输出，`<vilib>` 链接）

```text
$ gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py plan --callee "<...>\vi.lib\Utility\High Resolution Relative Seconds.vi" --vilib
CALL_PLAN=OK
CALLEE=High Resolution Relative Seconds.vi source=vilib terminals=1 slots=1 pattern=0x0 conId=4800
  TERM slot=0 output NumFloat64   0x00             control=out_0_relative_seconds
MODE=out TERM_MAP={"out": 0}
TYPE_IMPORT=count=15 roots=1 import_order=2 reuse=1 append=0
DONOR=iuse1 uid=1012 term_count=1
BLOCKERS=NONE
CALL_GEN_READY=yes
```

`link.vilib_path == ["Utility"]`，与旧硬编码 `vilib_path=["Utility"]` 一致。

### 3.3 `vi.lib\Python\Open Venv Python Session.vi`（5 端子，含 Cluster/Refnum/String/Path）

```text
$ gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_plan.py plan --callee "<...>\vi.lib\Python\Open Venv Python Session.vi" --vilib --strict
CALL_PLAN=BLOCKED
CALLEE=Open Venv Python Session.vi source=vilib terminals=5 slots=12 pattern=0x78 conId=4815
  TERM slot=0 output Cluster      0x03             control=out_0_error_out
  TERM slot=3 output Refnum       0x05             control=out_3_session_out
  TERM slot=8 input  Cluster      0x06             control=in_8_error_in_no_error
  TERM slot=10 input  String       0x07             control=in_10_python_version
  TERM slot=11 input  Path         0x08             control=in_11_env_path
TYPE_IMPORT=count=40 roots=5 import_order=10 reuse=8 append=0
DONOR=(none)
BLOCKERS=NEEDS_DONOR,UNSUPPORTED_TERMINAL_TYPE
  [x] UNSUPPORTED_TERMINAL_TYPE: 槽位 0(error out) 类型 Cluster（cluster）当前 call_gen 只支持数值端子
  [x] UNSUPPORTED_TERMINAL_TYPE: 槽位 3(session out) 类型 Refnum（refnum）当前 call_gen 只支持数值端子
  [x] UNSUPPORTED_TERMINAL_TYPE: 槽位 8(error in (no error)) 类型 Cluster（cluster）当前 call_gen 只支持数值端子
  [x] UNSUPPORTED_TERMINAL_TYPE: 槽位 10(Python version) 类型 String（string）当前 call_gen 只支持数值端子
  [x] UNSUPPORTED_TERMINAL_TYPE: 槽位 11(Env path) 类型 Path（path）当前 call_gen 只支持数值端子
  [x] NEEDS_DONOR: 端子数 5 没有现成 iUse donor（仓库只有 1/3 端子 donor：1, 3）；先做一次 LabVIEW 调用节点提取补 donor 再生成
CALL_GEN_READY=no
# 退出码 3（--strict）
```

注意两点真实收益与一个反直觉事实：

1. **vi_ir 能完整解出 Python 型 callee**（40 个类型、5 个根、槽位 0/3/8/10/11 准确），
   所以「vi.lib 调用点类型」这一层的数据不再缺失；
2. **Pattern 不是「端子数 → 固定 pattern」**：5 端子的 Python VI 用的是 12 槽图样
   `pattern=0x78 / conId=4815`（端子分布稀疏），而 3 端子是 `0x10/4802`、4 端子是
   `0x28/4805`（见 `docs\review\R12_CONNECTOR.md`）。之前的 `PATTERN_TABLE` 只覆盖
   3/4 端子的推导，本任务确认它不能外推；plan 只**读取** callee 的 pattern，不推导。

---

## 4. 仓内 16 个模板的连接器普查

用同一 plan 命令扫 `gen\templates\*.vi`（离线）：

| 结果 | 数量 | 例子 |
| --- | --- | --- |
| `CALL_GEN_READY=yes` | 1 | `sub_add_template.vi`（3 端子 NumFloat64） |
| `NO_TERMINALS`（12 槽 0 端子） | 13 | `skeleton4.vi`、`array_sum_template.vi`、`file_read/write_template.vi`、`while_template.vi`、`未命名 4.vi` 等 |
| 2 端子但布局/类型不支持 | 2 | `Test-SubVI-Add.vi`、`Test-SubVI-Multiply.vi`（输出 NumFloat64 在槽 2、输入 `Array` 在槽 10 → `NEEDS_DONOR` + `UNSUPPORTED_TERMINAL_TYPE`） |

结论：**「模板法」目前只有 1 个模板真的能当 callee**。这解释了
`docs\review\VILIB_AUDIT_result.md` §3 的 `13/13 call_gen_direct=False`：
不是 call_gen 的接线逻辑写死，而是**绝大多数模板骨架的连接器本身是空的**
（与 R12 的根因同源）。规划层现在能一键把这件事说清楚，而不是靠人工比对。

---

## 5. 能力边界：能做什么 / 仍需 G2 什么

**离线能证明（本任务覆盖）**

1. callee 端子表：名字（解码后）、方向、LabVIEW 类型、FlatTypeID、`conNum` 槽位、是否真上连接器；
2. 类型闭包：`roots` / `import_order` / 每个端子的类型是否能解析（缺 → `MISSING_TYPE`）；
3. 类型导入计划：`plan_remap` 的 reuse/append 决策与 `children_map`（子类型重编号）；
4. `term_map` / donor / mode / 链接方式（`<vilib>` 目录段）规划；
5. blocker 语义：任何「现在生成不出来」的原因都有一行可读的原因 + 退出码，不静默假绿。

**必须 G2（LabVIEW 2025 32 位在场）才能证明**

1. `subvi_gen.build` 真把计划落成 `.vi`（VCTP 追加/重编号、DTHP 重建、iUse 节点克隆与链接改写）；
2. save/规范化后端子表仍然一致（`save_vi.vbs` 触发 LabVIEW 规范化）；
3. 运行读数（`verify_multi.vbs` 仍按中文控件名 `结果/输入A/输入B` 取值，见 §9 风险）；
4. 新的 donor 采集：≥4 端子 / 2 端子的 iUse 提取（要人工在 LabVIEW 里摆一个调用节点再提取）。

---

## 6. 已知不支持

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 端子数 ∉ {1, 3} | `NEEDS_DONOR` | 仓库只有 `gen\scan\refs\iuse1`、`iuse3` 两套 donor |
| 非数值端子（Cluster/Refnum/String/Path/Boolean/Array） | `UNSUPPORTED_TERMINAL_TYPE` | 骨架 FP 只有数值控件，`subvi_gen` 的 `mode="param"` 只接 `62/89/203` 三个数值控件 |
| 端子布局 ≠ 1 输出 或 1 输出+2 输入 | `UNSUPPORTED_LAYOUT` | 例如 2 输出、3 输入 |
| 空连接器 callee | `NO_TERMINALS` | 13/16 个模板属于此类 |
| 复杂 CONP（Function 的多层嵌套/多态） | 未做 | 本任务只消费 vi_ir 已解析的连接器；`--raw-connectors` 路径未接入 |
| 未解析类型族 | 不静默 | 端子 FlatTypeID 不在 VCTP 定义集合时明确 `MISSING_TYPE`（`batch_subvi_const`/`subvi_param` 这类历史坏输入就是 4 端子 + 定义缺号） |

---

## 7. 兼容性与门禁实测

旧行为保持（无需 LabVIEW 即可断言的部分）：

- `build(name, callee=None, normalize=True, vilib=False)` 签名不变，新增 `plan=None` 可选参；
- 3 端子计划 `TERM_MAP={"in_a":2,"in_b":1,"out":0}` ≡ 旧硬编码；donor 仍是 `iuse3/uid=922/Trim Whitespace.vi`；
- 1 端子 vi.lib 计划 `MODE=out / TERM_MAP={"out":0} / DONOR=iuse1/uid=1012 / vilib_path=["Utility"]` ≡ 旧 `_build_vilib`；
- 无 LabVIEW 时 `build` 现在**先**报 `BLOCKED_LV` 再谈计划：

```text
$ gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_gen.py build --name t_offline --callee gen\templates\sub_add_template.vi
BLOCKED_LV: 未检测到在运行的 LabVIEW，回归被阻断（不判定为 PASS）
  检测方法: tasklist /FI "IMAGENAME eq LabVIEW.exe" + TCP 127.0.0.1:3363
  ...
BLOCKED_LV={'present': False, ...}
# rc=78
```

测试与静态门禁（本轮实测）：

| 门禁 | 结果 |
| --- | --- |
| `pytest tests/L0/test_call_plan.py -q` | **14 passed** |
| `pytest -q`（全仓） | **372 passed, 2 skipped**（交付前最后一次全量，107s；2 skipped = L2 需 LabVIEW） |
| `ruff check .` | `All checks passed!` |
| `tools/compileall_check.py` | `COMPILE_CHECK=PASS files=130 fails=0 broken=6`（6 个 broken 均为既有 .vbs 编码问题） |

L0 测试清单（14 例）：3 端子端子表/控件名唯一 ASCII/类型闭包/计划确定性/1 端子 vi.lib/
5 端子 blocker/`--strict` rc=3/callee 不存在 rc=2/`MISSING_TYPE` 合成/docor 表/空连接器
`NO_TERMINALS`/槽位按 conNum（2/10）/`call_gen plan` 透传/`build` 无 LabVIEW rc=78。

---

## 8. G2 后的一条验证命令

LabVIEW 2025（32 位）在场、VI Server 已开时，在仓库根目录执行：

```bat
gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\batch_run.py run --only subvi_
```

`--only` 是子串匹配（`gen\scripts\batch_run.py:641`），会一次覆盖 4 个用例：
`subvi_call3`（3 端子本地相对链接，走新 plan 的 `MODE=param`）、
`subvi_vilib`（1 端子 `<vilib>`，走新 plan 的 `MODE=out`）、以及 `subvi_const`/`subvi_param`。
预期：`BATCH_RESULT=4/4`，且 `stage_rdx` 的 `judge_extract(kind_for_case=generic)` 齐套。

若只想先确认「连接器 + 调用点类型」没坏，可先跑离线的：

```bat
gen\tmp\.venv\Scripts\python.exe -X utf8 gen\scripts\call_gen.py plan --vilib --strict
```

---

## 9. 风险与遗留

1. **run 取值仍写死中文控件名**：`gen\scripts\call_gen.py:135`（`run_vec`）与
   `gen\scripts\verify_multi.vbs` 按 `结果/输入A/输入B` 取值。动态端子名（如
   `out_0_relative_seconds`）目前只影响计划与未来接线，不影响旧用例；但一旦真正生成
   「非 3 端子 / 非中文名」的 caller，运行期取值需要新的 VBS 或改由 GUI 读取控件名（G2 项）。
2. **plan 与 build 的一致性靠重算**：`build` 内部若未传 `plan` 会再跑一次 vi_ir
   （约 1.5–3 s/次，离线可接受）；CLI 已把同一份 plan 传给 `build` 避免重复。
3. **vi_ir 解析失败被翻译成 `CALL_PLAN=ERROR` rc=2/3**，而不是抛出 traceback；
   但「部分解析」（如只有 0 端子）是 `NO_TERMINALS` 而不是错误，语义要读 blocker。
4. **Pattern/conId 只读不推导**：5 端子 Python VI 用的是 12 槽 `0x78/4815`，证明
   「端子数 → pattern」不可外推（与 `docs\review\R12_CONNECTOR.md` D-014 一致）。
   若 G2 要文件级新建连接器，仍需 GUI 采样表。
5. **未接入 `tools\vi_call_patch.py`**：任务允许把 `vi_call_patch` 当库用，但本任务的
   plan 已经能给出「需要导入的类型列表 + children 映射」，真正落盘由 `subvi_gen.build`
   承担；`vi_call_patch` 的 apply 面向「已有调用点改类型」，与「新建调用点」是不同阶段，
   留到 M3-a2 的后半程接入更自然。
6. **donor 缺口是下一瓶颈**：≥4 端子 / 2 端子的 iUse 节点必须先人工采集一次
   （LabVIEW 里摆调用节点 → 保存 → pylabview 提取），否则 plan 会一直 `NEEDS_DONOR`。
   这一步与 R12 的「骨架模板库」是同一件事的两个面：**callee 侧要端子、caller 侧要 donor**。
