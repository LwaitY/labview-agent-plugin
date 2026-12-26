# 项目状态（自动生成，勿手改）

> 生成器：`tools/status_page.py`（`--check` 会比对，改了要重生成）。
> 每个数字都能指回一个文件：门禁=最近一次 `gen/verify/offline_*/summary.json`；
> 验收=`tools/acceptance.py`；队列=`tools/next_action.py`；组件=`components/vi_index.json`。

## 一句话

离线门禁 **45/45 PASS**（pytest 1541），验收 PASS 10 / BLOCKED 3；当前卡在 `demo`。

## 证据

| 项 | 值 |
|---|---|
| HEAD | `7cb5f17 docs(handoff): 全量 L0 实测 1392 passed / 752s（慢而非挂死）` |
| 离线门禁 | offline_20261225_0003：45/45 步通过 |
| pytest | 1541 passed |
| 验收 | BLOCKED 3、PASS 10 |
| 组件 VI 登记 | 19/19（另存后跑 comp_register） |

## 队列（机器从证据推出）

| 阶段 | 状态 | 证据 | 动作 | 分钟 |
|---|---|---|---|---|
| `g2` | PASS | gen/verify/g2_20261104_172732 | 0 | 0 |
| `sampling` | done | 连接器：registry 缺登记 0/19（已登记 39 条，verified 19 条）；本计划待确认 0 / FP：已登记 148 个对象（verified 63 个），未验证 | 1 | 0 |
| `components` | done | 组件 VI：已登记 19/19（MISSING 0、MISMATCH 0）；工单 docs/COMPONENT_GUI_ORDER_zh.md | 0 | 0 |
| `a4` | PASS | n=10 mean=3.25 std=1.51383（ddof=1）csv=gen/verify/northstar/readings.csv 逐点一致（tol=0.001） | 0 | 0 |
| `demo` | ready | DEMO=PASS（North Star 达成判据） | 1 | 2 |

## 需要人做的事（我不能替）

1. 按 `docs/COMPONENT_GUI_ORDER_zh.md` 另存组件 VI（每个 2 分钟；存完跑 `tools/comp_register.py --id <组件>`）
2. 开 LabVIEW 2025（32 位）+ 启用 ActiveX，跑一次 `g2.bat`（真机门禁）
3. A 轴：装 NI-VISA 32 位 Runtime 或确认只用 TCP 直连假仪器（`tools/instr_cli.py sim`）

## 现在不要做的事

- 不要文件级造前面板（`0x1A7102DF` fpsane 崩溃会让 LabVIEW 直接退出，D-054）
- 不要把离线“能生成、能读回”当成“LabVIEW 能加载”（需真机门禁）
- 不要改 `components/registry.json` 的 `verified` 来让门禁变绿（D-010/D-018）
