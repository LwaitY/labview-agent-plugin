# LabVIEW Vibe Coding 快速上手

> 目标：**一句中文需求 → 真实可运行、且被机器验证过的 LabVIEW VI**；遇到硬件/外部语言时调用正确接口，而不是编造。
> 宿主：**LabVIEW 2025（32 位，COM `25.1f0`）**。项目根：`D:\labviewAI`。
> 当前基线：`docs\BASELINES.md` 最新 S 段（**S0.30**）；门禁口径 `tools\offline_gate.py`（**23 步**）。文档入口：[`docs/INDEX.md`](INDEX.md)。
> 历史教训先说：S0 时代的"27/27 全绿"是**真机历史记录**，不是当前证据；可信的真机基线（S1）要等 G2 跑完才有。

---

## 0. 先记四条命令

```powershell
cd D:\labviewAI

# ① 离线一键门禁（不需要 LabVIEW；23 步，红即停）
python -X utf8 tools\offline_gate.py

# ② North Star 一条命令端到端演示（需求→计划→契约→装配证据→真机门禁→结论）
python -X utf8 tools\northstar_demo.py --req "读 10 次电压求平均并保存成 CSV"

# ③ 真机日：开 LabVIEW 2025（32 位）+ 勾选 工具→选项→VI 服务器→启用 ActiveX，然后
g2.bat
python -X utf8 tools\after_g2.py

# ④ 任何时候不知道下一步做什么（当前阶段 / 证据 / 可粘命令 / 粗估耗时）
python -X utf8 tools\next_action.py
```

- ② 的结论是 6 值闭集：`PASS`（仅当 A2/A3/A4 三条验收判据全 PASS） / `PASS_REGRESSION`（门禁绿但硬件轴 A4 未证） / `FAIL` / `BLOCKED_EVIDENCE` / `BLOCKED_LV` / `PLAN_INVALID`。**未验证绝不折算 PASS**。
- ③ `after_g2.py` 判定 PASS 才写 S1、刷验收、跑门禁；判红会提示 `tools\g2_triage.py`（把红步骤翻成诊断 + 下一步命令 + 文档锚点）。

---

## 1. 一句话生成 VI 并自动验证（通道 A 主线）

```powershell
python gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"
# 期望末行: VIBE_VERDICT=PASS ROUTE=expr VI=...\gen\out\vibe_expr_XXXX.vi
```

闭环 = 生成 → 回提取 → UID 图校验 → 加载 → 写测试值运行 → 读回比对。
其他用法：

```powershell
python gen\scripts\vibe.py list                 # 路由清单
python gen\scripts\vibe.py smoke                # 12 条路由自检
python gen\scripts\batch_run.py run             # 全量回归 47 用例（需 LabVIEW）
python gen\scripts\batch_run.py run --only prim_add   # 单跑一例
```

路由表（`vibe.py` 按中文关键字路由；也可直接用底层生成器）：

| 路由 | 中文关键字 | 示例 |
|---|---|---|
| `expr` | 含表达式/函数 | `run --req "算 sin(A)+cos(B)" --a 1.5708 --b 0` |
| `op` | 加/减/乘/除 | `run --req "做一个加法器" --a 3 --b 5 --expect 8` |
| `loop` | 循环/累加/For | `run --req "For 循环累加" --a 10` |
| `while` | 当/反复/While | `run --req "当 N 计数循环" --a 10` |
| `array` | 数组/求和/SUM | `run --req "数组求和" --nums "1,2,3"` |
| `array_product` | 乘积/连乘 | `run --req "数组乘积" --nums "2,3,4"` |
| `maxmin` | 最值/最大/最小 | `run --req "数组最值" --nums "1,5,3"` |
| `case` | 如果/分支/Case | `run --req "如果 A>B 否则选择" --consts 1,2 --a 5 --b 3` |
| `subvi` | 子VI/调用 | `run --req "调用子VI" --mode const --consts 4,2` |
| `disable` | 禁用结构 | `run --req "禁用结构 演示" --a 5 --b 3` |
| `nest` | For 里套 Case | `gen\scripts\nest_gen.py build --name my_nest`（模板法） |
| `subvi_call` | 3 端子子VI 调用 | `gen\scripts\call_gen.py build --name my_call` |
| `vilib` | vi.lib 调用 | `gen\scripts\call_gen.py build --name my_vilib --vilib` |
| `file_write` / `file_read` | 写/读文件（TAB 2D） | `gen\scripts\file_gen.py build --mode write` / `--mode read` |

表达式支持：`+ - * /`、括号、`sqrt/abs/ln/exp/exp2/exp10/log10/pow`、`sin/cos/tan/sec/csc/cot/asin/acos/atan`、`max/min`、数值常量。

输出到任意路径：`vibe.py run ... --out D:\你的目录\xxx.vi`。

---

## 2. 验证分几级、离线能证到哪

| 级别 | 内容 | 现在能不能跑 |
|---|---|---|
| L0 | 单元/契约/门禁（ruff、pytest、compileall、golden、各 selftest、docs_lint、acceptance、assembly） | ✅ 无需 LabVIEW：`tools\offline_gate.py` 22 步 |
| L1 | 回提取（pylabview 读回 BDHb/FPHb，UID 图一致） | ✅ 无需 LabVIEW |
| L2 | 可加载（MassCompile / 真实加载，无 6503/5574/`0x2`） | ⛔ 需 LabVIEW（G2） |
| L3 | 运行读数正确（写测试值 → 跑 → 读回） | ⛔ 需 LabVIEW（G2） |
| L4 | 硬件/文件端到端（仪器读数 → 统计 → CSV 等） | ⛔ 需 LabVIEW + 采样/组件 VI（A4） |

离线门禁产物在 `gen\verify\offline_<ts>\{summary.json,REPORT.md}`，末行 `OFFLINE_GATE=PASS|FAIL`。
单步重跑：`python -X utf8 tools\offline_gate.py --only pytest,compileall --keep-going`。

---

## 3. 真机日（G2）怎么做

1. 打开 **LabVIEW 2025（32 位）**，勾选 `工具 → 选项 → VI 服务器 → 启用 ActiveX`；**不要动**用户自己开的 LabVIEW 2023 实例。
2. 双击 `g2.bat`（或 `python -X utf8 tools\g2_gate.py`）——按固定顺序跑：环境自检 → 用例清单 → 全量回归（期望 47/47）→ golden 校验 → 第二例读数 → 骨架连接器实验；**一步红就停**，避免坏 VI 反复喂导致 COM 假死。
3. `python -X utf8 tools\after_g2.py` —— 判定 PASS 才写 S1 / 刷验收 / 跑门禁；判红跑 `python -X utf8 tools\g2_triage.py`。
4. 回贴材料：`gen\verify\g2_<ts>\PASSBACK.md`。
操作单：[`docs/G2_RUNBOOK_zh.md`](G2_RUNBOOK_zh.md)；一天节奏：[`docs/SESSION_PLAN_zh.md`](SESSION_PLAN_zh.md) + [`docs/G2_DAY_CHECKLIST_zh.md`](G2_DAY_CHECKLIST_zh.md)。

---

## 4. 组件库与采样（M4：真机能力靠这一层）

现状：`components\registry.json` 19 个组件，**全部 `verified:false`**；`components\samples.json` 与 `components\fp_samples.json` 各 2 条，**0 条 verified**（只够跑离线契约）。所以"到 North Star 还差几个动作"是机器算的：

```powershell
python -X utf8 tools\plan_assemble.py gen\verify\acceptance_plan.json   # ready_path：差几个组件/几类采样
python -X utf8 tools\component_intake.py --id file.write_csv            # 造完 VI 判能不能进库
python -X utf8 tools\registry_patch.py apply --patch gen\tmp\intake\<id>\REGISTRY_PATCH.json
```

手工步骤（需 GUI）：

1. 按 [`docs/GUI_COLLECTION_ORDER_zh.md`](GUI_COLLECTION_ORDER_zh.md) 采 **Z1/E1/C1/C2/C3**（P0 最小集 42 分钟）。
2. 采样登记：
   ```powershell
   python -X utf8 tools\samples.py add --vi "gen\templates\sample_<id>.vi" --verified-at <ISO 时间> --host-version 25.1f0
   python -X utf8 tools\fp_samples.py add-all --vi "gen\templates\fp_control_zoo.vi"   # 一颗 VI 一条命令
   ```
   ⚠️ 连接器 `(Pattern, conId)` 只能从同类型组合的 GUI 模板**成对抄**，不许按端子数猜（D-014）。
3. 造组件 VI：`python tools\workorder.py --id <组件id>` 出工单 → GUI 照做 → 造完立刻 `component_intake.py --id` 收货。

契约与裁决：[`docs/COMPONENTS_SPEC.md`](COMPONENTS_SPEC.md)、`docs\DECISIONS.md`（D-014/D-016/D-018/D-020/D-021）。

---

## 5. 编辑已有 VI（连线改写，不改源文件）

```powershell
python gen\scripts\vi_edit.py dump --vi <你的VI>                     # 看端子/uid/连线
python gen\scripts\vi_edit.py wire --vi <VI> --from <uid> --to <uid> [--remove-signal <uid>] --out <新VI>
python gen\scripts\vi_edit.py unwire --vi <VI> --signal <uid> --out <新VI>
python gen\scripts\vi_edit.py add-prim --vi <VI> --key 1050_103 --in1 <uid> --in2 <uid> --out1 <uid> --position 400,500 --out <新VI>
```

机制：提取 → 改框图 XML → 重建 → 加载验证；分支用黄金路径线表；只读源文件。
`add-prim` 的样例块先找 `gen\scan\blocks\<key>.xml`，缺失时自动回退 `gen\scan\catalog_*.json`
内嵌的 `samples[].block`（仓库不带 `blocks/` 目录）；`python gen\scripts\inspect_prim.py <key>` 看端子结构。

---

## 5.5 精确读一个已有 VI（标签 / 类型 / 端子 / 活值）

```powershell
# 会话里：lv_read 就是这条（插件已接 32 位桥 + 离线 IR）
python tools\lv_bridge.py panel --vi gen\out\m3a1_e3f.vi            # 人读格式
python tools\lv_bridge.py panel --vi gen\out\m3a1_e3f.vi --diagram      # 加框图拓扑：节点 / 连线 / 子VI 调用
python tools\lv_bridge.py panel --vi gen\out\m3a1_e3f.vi --json     # 全量：connector / terminals / subvi_refs / diagram
python tools\vi_ir.py gen\out\m3a1_e3f.vi --diagram                 # 纯离线（不需要 LabVIEW）
```

三条通道各有边界，别混着用：

| 通道 | 能给什么 | 边界 |
|---|---|---|
| `tools\vi_ir.py` | 控件标签/类型/uid、连接器 `pattern`+`slots`+端子方向、子VI 依赖、**框图 `--diagram`（节点/端子/连线/子VI 调用，支持结构内部子图）** | 纯离线 → 读不到**当前值** |
| `VirtualInstrument` COM 属性 | `SetControlValue` / `GetControlValue` / `Run` | **没有 `FPControls` 集合**（实测 438「对象不支持此属性或方法」）→ 枚举不了控件 |
| 64 位 pywin32 `Dispatch` | — | 连 32 位 LabVIEW 报 `-2147221021 操作无法使用`，**属位宽限制不是故障** |

所以「精确读」= 离线 IR 出清单 + 32 位 `cscript` 桥出活值，`panel` 就是这两半的拼装；
值读不到时该行给 `<no-com-read>` 并在 `com_warn` 里留原因，不会整次失败。

---

## 5.6 改一个已有 VI：读 → 改 → 验 一条流水线

`tools\vi_flow.py` 把 `vi_ir`（读）、`vi_edit`（改）、`lv_gate`（验）串成一条命令，
并把人读的变化打出来（前面板哪些字段变了 / 哪几根线增删）。

```powershell
# ① 先读：控件 uid 和「端子 uid」都在，改线要的是后者
python tools\vi_flow.py read --vi gen\out\m3a1_e3f.vi --diagram

# ② 拆掉 乘法器→结果 的那根线（signal uid 从 --diagram 里看）
python tools\vi_flow.py unwire --vi gen\out\m3a1_e3f.vi --signal 314 --out gen\out\flow_s1.vi

# ③ 把 加法器输出(298) 接到 结果(166)，改完直接过真机门禁
python tools\vi_flow.py wire --vi gen\out\flow_s1.vi --from-uid 298 --to-uid 166 --out gen\out\flow_s4.vi --verify
```

实测（`m3a1_e3f.vi` 原本是 `(A+B)*B`）：改前 `A=3,B=5 → 40.0`，改后 `→ 8.0`（就是 `A+B`），
门禁 `LOAD_OK`。输出长这样：

```
读 flow_s1.vi：控件 2 / 指示器 1 / 端子 3 / 子VI 0
改 wire：rc=0  python.exe -X utf8 ...\vi_edit.py wire --vi ... --from 298 --to 166 ...
读回 flow_s4.vi：控件 2 / 指示器 1 / 端子 3 / 子VI 0
前面板变化：无
连线：新增 1 / 删除 1 / 保留 2
  + prim#297 <-> prim#304(1) <-> sRN#7
  - prim#297 <-> prim#304(1)
门禁：LOAD_OK（rc=0）
```

**必须用工作区外的解释器跑**（`C:\Users\<你>\AppData\Local\Programs\Python\Python312\python.exe`）：
改动收尾要 `save_vi.vbs`、门禁要真机加载，都得 32 位 `cscript` 拿 `CreateObject("LabVIEW.Application")`，
而沙箱里**只有父进程在仓库外**时才拿得到（仓库内的解释器会报 `缺少对象: ''`）。
`vi_flow` 启动时会提示这一点；`verify` 每次都会自动挑一个装了 `lxml`+`Pillow` 的外部解释器。

一条线的身份按**端点**算（`owner(param)`），不看 `signal uid`——LabVIEW 每次保存都会重编号，
用 uid 比会把「同一根线」误报成删+增。

### 5.6.1 按拓扑描述改接（rewire）

不想自己数 uid 时，用 `--at` / `--from` 直接写拓扑：把 `--at` 从旧信号里摘出来，接到
`--from` 所在的信号（没有就新开一条），再回读差分 + 门禁。

```powershell
# ① 只看解析结果，不写文件
python tools\vi_flow.py rewire --vi gen\out\m3a1_e3f.vi --at "prim#304.in2" --from "prim#297.out" --out gen\out\m3a1_e3f_rewire.vi --dry-run
# → 改接计划：prim#304.in2 (uid=309) ← prim#297.out (uid=298)

# ② 真改 + 门禁
python tools\vi_flow.py rewire --vi gen\out\m3a1_e3f.vi --at "prim#304.in2" --from "prim#297.out" --out gen\out\m3a1_e3f_rewire.vi --verify
```

端点写法都认：控件/指示器名（`输入B`、`结果`）、`prim#304.in2` / `prim#304(2)` / `prim#304.p2`、
节点输出 `prim#297` 或 `prim#297.out`、裸 uid（`309`）。名字或参数号找不到/有歧义时会报错并列出候选。

实测：`m3a1_e3f.vi` 从 `(A+B)*B` 改成 `(A+B)^2`——信号 312 由 `[126,302,309]` 变 `[126,302]`（线表回 `0208`），
信号 313 由 `[298,307]` 变 `[298,307,309]`（分支线表），门禁 `LOAD_OK`，
真机 `输入A=3, 输入B=5 → 结果=64.0`（改前 40.0）。

`wire` 也能直接写端点描述（与 `--from-uid` / `--to-uid` 二选一），而且**没接线的控件端子**也能按名字找到：

```powershell
# plan.json：
# {"ops": [{"op": "unwire", "signal": 226},
#          {"op": "wire", "from": "输入A", "to": "prim#219.in1"}],
#  "run": {"set": {"输入A": 4}, "expect": {"结果": 9}}}
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\vi_flow.py apply `
    --vi gen\out\batch_flow_const.vi --plan plan.json --out gen\out\batch_flow_wired.vi --verify
# → 2) wire  输入A(uid=62) → prim#219.in1(uid=222)
#   连线：新增 1 / 删除 1 / 保留 2
#   门禁：LOAD_OK（rc=0）
#   数值验证：PASS   结果=9
```

端点写法：`输入A`（控件名）、`prim#219.in1` / `prim#219(1)` / `prim#219.p1`、`prim#297` / `prim#297.out`、裸 uid（`62`）。
从未接线的端子（不在任何连线 ends 里）也能解析：控件/指示器名来自 `read` 的控件表（名字 ↔ `terminal_uid`），
原语端子来自节点记录（`prim#<node>.inN` / `.out`）。`wire ... --dry-run` 只解析不写文件。

### 5.6.2 数值级验证（vi_flow run）

门禁 `LOAD_OK` 只说明能加载；**判据是数值**。`vi_flow run` 把「设输入 → 跑 → 读输出 → 断言」并成一条：

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\vi_flow.py run `
    --vi gen\out\m3a1_e3f_rewire.vi --set 输入A=3 --set 输入B=5 --expect 结果=64
# 结果=64
# 断言 结果：OK（期望 64，实际 '64'）
# 数值验证：PASS        （退出码 0；不符则 rc=4）
```

- `--set` / `--expect` 写 `名称=值`：值先按 JSON 解（`3`、`true`、`64`），解不了当字符串；
- `--get` 省略时读全部指示器；`--expect` 里的名字自动加入读取清单；
- 数值比较容差 `--tol`（默认 1e-6，按 `tol*max(1,|期望|)`）；布尔按 true/false/1/0 比；
- 运行失败（桥报错/VI 跑不起来）走 `FLOW_FAIL`，退出码 2。

### 5.6.3 改常量值（vi_flow set-const）

`vi_flow read` 会列出框图里的常量（`dco uid` + 类型 + 当前值），改值就用这个 uid：

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\vi_flow.py read --vi gen\out\batch_flow_const.vi
#   常量 dco uid=206  NumFloat64 = 3.0  [sRN#7]
#   常量 dco uid=213  NumFloat64 = 5.0  [sRN#7]

& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\vi_flow.py set-const `
    --vi gen\out\batch_flow_const.vi --const-uid 206 --value 10 --out gen\out\batch_flow_const_10.vi --verify
# 常量变化：1 处
#   ~ dco uid=206  3.0 → 10.0
# 门禁：LOAD_OK（rc=0）

& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\vi_flow.py run `
    --vi gen\out\batch_flow_const_10.vi --expect 结果=15
# 结果=15 / 数值验证：PASS      （改前 3+5=8）
```

支持整型、无符号整型、单/双精度浮点、布尔和字符串常量；按原 `ConstValue` 字节宽度写回（例如 DBL 的 18 位尾零保留）。
字符串（kind=String）是「4 字节大端长度 + UTF-8 字节」：`read` 解出文本（如 `' Error code: '`），
`set-const` 按 UTF-8 重写；真机夹具 `gen\out\batch_disable.vi` 的 dco uid=138 `'4'` → `'5'`，门禁 `LOAD_OK`。
其他常量类型（簇/引用/TypeDef…）会报错，不硬改。

### 5.6.4 多步一起改（vi_flow apply + 计划 JSON）

一次做多步（例如改两个常量、或改常量后换线）时写 plan.json：`apply` 按 `ops` 串行执行、每步读回，
最后统一给 before/after 差分；plan 里可带 `run` 段直接做数值断言：

```powershell
@'
{"ops": [{"op": "set-const", "const_uid": 206, "value": 10},
         {"op": "set-const", "const_uid": 213, "value": 20}],
 "run": {"expect": {"结果": 30}}}
'@ | Set-Content -Encoding utf8 gen\tmp\plan.json

& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\vi_flow.py apply `
    --vi gen\out\batch_flow_const.vi --plan gen\tmp\plan.json `
    --out gen\out\batch_flow_const_plan.vi --verify
# 按计划改 batch_flow_const.vi（2 步）→ batch_flow_const_plan.vi
#   1) set-const  dco uid=206 = 10
#   2) set-const  dco uid=213 = 20
# 常量变化：2 处 / 门禁：LOAD_OK（rc=0） / 数值验证：PASS  结果=30
```

`ops` 可用 op：`wire` / `unwire` / `rewire` / `add-prim` / `set-const` / `move`（字段名同命令行参数；
`rewire` 用 `at` / `from` 拓扑描述；`set-const` 的 `const_uid` 也接受别名 `dco_uid`）。
`run` 段可选（`set` / `get` / `expect` / `tol`）。门禁未过 rc=3，数值断言未过 rc=4，计划 JSON 缺字段/错字段 rc=2。

### 5.6.5 AIXML 路线（文本方言 → .vi，2026-12-21 新增）

需要「从零写一个新小 VI」或在文本层重排已有 VI 时，可以先写 **AIXML**（XML 方言：控件、
节点、`inputs="x:a.value,y:b.value"` 连线），再由 vendored 的 Zuehlke/labview-mcp composer
生成真实 `.vi`（纯离线、不碰 LabVIEW）；改已有 VI 仍优先走 5.6 的精确编辑（保留布局）。

```powershell
# 1) 写一个 (a+b)*b 的 AIXML（完整例子见 gen\tmp\zz_aixml_mul_sum.xml）
# 2) 离线静态检查 → 生成 .vi → 可执行性门禁 → 数值断言
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\aixml.py `
    lint gen\tmp\zz_aixml_mul_sum.xml --json --new-vi
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\aixml.py `
    generate --xml gen\tmp\zz_aixml_mul_sum.xml --out gen\tmp\zz_aixml_mul_sum.vi --verify
# LV_GATE=PASS
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -X utf8 tools\vi_flow.py `
    run --vi gen\tmp\zz_aixml_mul_sum.vi --set a=3 --set b=5 --expect result=40
# 数值验证：PASS  结果=40
```

`tools\aixml.py` 子命令：`lint` / `generate` / `export`（.vi → AIXML）/ `roundtrip`（.vi → AIXML → .vi，
**会丢布局/注释**）/ `selftest`。`--verify` 必须由工作区外的 Python 起（仓内 venv 会返回
`LV_GATE=BLOCKED`、exit 2，提示换外部 Python；这是沙箱边界不是 VI 坏）。插件侧对应
`lv_aixml` 工具（`action` 同名）。AIXML 语法、属性与坑点见
`docs\skills\labview-nl-orchestrate\references\aixml.md`（上游原版：
`lib\labview-mcp\docs\aixml-reference.md`、`AIXML_Full.md`）。

---

## 6. 底层生成器（更细控制）

```powershell
python gen\scripts\flow_gen.py   expr --expr "(A+B)*(A-B)" --name my --a 7 --b 3 --expect 40
python gen\scripts\loop_gen.py   build --name my_loop
python gen\scripts\while_gen.py  build --name my_while --variant sr
python gen\scripts\array_gen.py  build --name my_sum [--key 1904_211]
python gen\scripts\maxmin_gen.py build --name my_maxmin
python gen\scripts\case_gen.py   build --name my_case --consts 1,2
python gen\scripts\subvi_gen.py  build --name my_subvi --mode param
python gen\scripts\disable_gen.py build --name my_disable
python gen\scripts\nest_gen.py   build --name my_nest [--cond 3 --true 5 --false -1]
python gen\scripts\call_gen.py   build --name my_call [--vilib]
python gen\scripts\file_gen.py   build --mode write --name my_write
python gen\scripts\backport.py   build --in <vi> --ver 19.0 --out <vi>
```

模板在 `gen\templates\`（`skeleton_io` / `while_template` / `array_sum_template` / `array_maxmin_template` / `nested_for_case_template` / `file_write_template` / `file_read_template` / `sub_add_template` …）；`flatseq_template`（序列）仍待建。提取件在 `gen\extract\`，donor 索引在 `gen\scan\refs\donor_index.json`。

---

## 7. 环境与纪律

- Python：系统 `python` = 3.12.10；**开发依赖（pytest/ruff/jsonschema）在 `gen\tmp\.venv`**，门禁/测试用它：`gen\tmp\.venv\Scripts\python.exe`。
- 体检：`python setup_check.py`（Python / pywin32 / Pillow / pylabview / cscript / LabVIEW COM）。
- 编码：控制台是 GBK，入口已装 `console_out.py`；写脚本优先 `-X utf8` 并避免往控制台打中文以外的问题。
- 坏结构会让 COM 假死约 1 分钟（属已知现象）；静态校验先行（`tools\vi_ir.py` 等）再碰 COM。
- **真机脚本别并发**：一个 LabVIEW 实例只有一个临时 LVSB 资源，两个脚本同时进就弹 `error 8 creating temporary LVSB resource file`，模态框还会把 COM 调用一起挂住。`tools\lv_bridge.py` 已用 `gen\tmp\lv.com.lock` 串行化（等锁 180 s、900 s 算陈旧锁），但真机日仍建议一次只跑一个脚本。
- 生成器/产物文件名用 ASCII；只写工作区，不碰 LabVIEW 安装目录、不改用户自己的 VI。

---

## 8. 遇到问题先看哪

| 现象 | 先看 |
|---|---|
| 门禁红了 | 对应步骤日志 `gen\verify\offline_<ts>\*.log`；`--only <步骤>` 单跑 |
| 真机红了 | `tools\g2_triage.py` → 诊断 + 下一步命令；[`docs/G2_RUNBOOK_zh.md`](G2_RUNBOOK_zh.md) 失败码表 |
| 不知道"现在做到哪" | [`docs/INDEX.md`](INDEX.md) §3 状态快照 + [`docs/BASELINES.md`](BASELINES.md) 最新 S 段 |
| 不知道"还差什么才算完成" | [`docs/ACCEPTANCE_STATUS_zh.md`](ACCEPTANCE_STATUS_zh.md)（机器生成）+ [`docs/NORTHSTAR_ACCEPTANCE_zh.md`](NORTHSTAR_ACCEPTANCE_zh.md)（判据定义） |
| 为什么这样设计 | `docs\DECISIONS.md`（D-001 起、append-only；最新见文件末节） |
| VI 二进制/机制问题 | `docs\REPORT.md`（T1–T26 编年史）、`docs\skills\labview-vi-heap\` |
