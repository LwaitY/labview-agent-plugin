# 写入通道：`vi_flow` / `vi_edit` / `lv_bridge panel`

> 分三层：`vi_flow`（编排 + 差分 + 门禁） → `gen\scripts\vi_edit.py`（真正的编辑动作） → `pylabview` + `save_vi.vbs`（回写与规范化）。
> 一般只用最上层；出问题时按下表逐层降。

## 1. `tools\vi_flow.py`（推荐入口）

```
vi_flow.py read    --vi <VI> [--diagram] [--json]
vi_flow.py prims   [--search <名>] [--json]   # 原语目录：key / 语义名 / 语法 / verified（无需 VI）
vi_flow.py wire    --vi <VI> (--from-uid <T> | --from <端点>) (--to-uid <T> | --to <端点>)
                   [--remove-signal <S>] [--sig-uid <S>] [--dry-run] --out <OUT> [--verify] [--json]
vi_flow.py unwire  --vi <VI> --signal <S> --out <OUT> [--verify] [--json]
vi_flow.py add-prim --vi <VI> --key <RES>_<IDX> --in1 <T> --in2 <T> --out1 <T>
                   [--position x,y] [--remove-signal <S>] --out <OUT> [--verify] [--json]
                   # --key 也收语义名 Add / Multiply（目录见 prims；名称唯一才认）
vi_flow.py remove-prim --vi <VI> --node <prim节点uid> --out <OUT> [--verify] [--json]
                   # 删该节点及其端子的连线（残留 <=1 端点整条删，>=2 裁剪重数）
vi_flow.py move    --vi <VI> --out <OUT> [--verify] [--json]     # 规整后另存，不改拓扑
vi_flow.py rewire  --vi <VI> --at <端点> --from <新源> --out <OUT>
                   [--verify] [--dry-run] [--json]
vi_flow.py set-const --vi <VI> --const-uid <dco uid> --value <新值> --out <OUT>
                   [--verify] [--json]
vi_flow.py run     --vi <VI> --set 名称=值 ... [--get 名称]... [--expect 名称=值]...
                   [--tol 1e-6] [--json]
vi_flow.py apply   --vi <VI> --plan plan.json --out <OUT> [--verify] [--json]
```

`apply` 的计划 JSON（顶层只有 `ops` / `run` 两个字段）：

```json
{"ops": [{"op": "set-const", "const_uid": 206, "value": 10},
         {"op": "rewire", "at": "prim#304.in2", "from": "prim#297.out"}],
 "run": {"set": {"输入A": 3, "输入B": 5}, "expect": {"结果": 64}, "tol": 1e-6}}
```

- `ops` 依次串行：每步 `read_vi` → `resolve_plan_op`（rewire 与 wire 的端点描述按拓扑找 uid）→ `apply_edit` → `read_vi`；
  中间步写临时文件（`<OUT 目录>/vi_flow_*/stepN.vi`），**最后一步直接写 `<OUT>`**（VI 内部名字跟着输出名走）；
  临时目录无论成败都清掉。`--out` 不能等于 `--vi`。
- `op` 字段与命令行参数同名：`wire`（from_uid/to_uid 或 from/to 描述，各二选一，可选 remove_signal/sig_uid）、
  `unwire`（signal）、`rewire`（at/from）、`add-prim`（key/in1/in2/out1，可选 position/remove_signal）、
  `remove-prim`（node）、`set-const`（const_uid 或别名 dco_uid、value）、`move`。未知字段/缺字段/错类型在解析阶段报 `FLOW_FAIL`（rc=2）。
- `run` 可选：`set`/`get`/`expect`/`tol`；门禁没过时不跑数值断言。`--verify` 未过 rc=3，数值断言未过 rc=4。
- 人读输出先列 `1) set-const dco uid=206 = 10` / `2) rewire prim#304.in2(uid=309) ← prim#297.out(uid=298)`，
  再接整份 before/after 差分（`render_apply`）。

| 旗标 | 语义 |
|---|---|
| `--from-uid` / `--to-uid` | **端子 uid**（不是控件 uid）。方向无需声明，两端类型由 LabVIEW 校验 |
| `--from` / `--to` | wire 用：端点拓扑描述（`输入A` / `prim#219.in1` / `309`），与对应的 `-uid` 二选一；没接线的控件端子也能按名字找（`read` 的控件表把名字与 `terminal_uid` 一起传进解析器） |
| `--remove-signal` | 先删掉这条旧线再接；等价于 `unwire` + `wire` 一次完成 |
| `--sig-uid` | 给新线指定 signal uid（一般不用，默认新发号） |
| `--verify` | 改完跑 `lv_gate`，只报 `LOAD_OK` / `未过` |
| `--out` | **必填**：新文件名。不覆盖原件 |
| `--json` | 机器可读的完整记录（含 before/after 差分） |
| `--at` / `--from` | rewire 专用端点写法：`prim#304.in2` / `prim#304(2)` / `prim#304.p2`；`prim#297` / `prim#297.out` / 控件名 / 裸 uid |
| `--dry-run` | 只解析端点、打印改接计划，不写文件 |
| `--set` / `--get` | run 用：设输入控件、读输出（`--get` 省略时读全部指示器；`--expect` 的名字自动加入 `--get`） |
| `--expect` / `--tol` | run 用：断言某输出等于期望值（数值按 `tol*max(1,\|期望\|)` 容差比，默认 1e-6）；不符 rc=4 |
| `--const-uid` / `--value` | set-const 用：常量的 dco uid（见 `read` 的「常量 dco uid=…」行）与新值；按常量类型编码，按原字节宽度回写（如 DBL 的 18 位尾零保留） |

固定行为：

- 入参 VI 与 `--out` 都会被 `Path.resolve()` 绝对化（避免底层 `[Errno 2]`）。
- 每次改完都**重新读一次** `--out`，算 `diff_diagram` / `diff_controls` / `diff_constants`，人读打印：
  `连线：新增 X / 删除 Y / 保留 Z`，随后逐条 `+ / -`，常量改动打 `常量变化：N 处`（`~ dco uid=206  3.0 → 10.0`），最后可选 `门禁：LOAD_OK（rc=0）`。
- 连线身份 = `link_signature()` = 端点按 `owner(param_index)` 排序后拼接（**不含 signal uid**；有名字的端优先用名字）：
  `prim#297:out(1) <-> prim#304:in1(1)` 这一层。用 uid 比会把「同一根线」误判成删+增。
- `gate_python()`：`LV_GATE_PYTHON` → `LV_BRIDGE_PYTHON` → 当前解释器（在仓库外时）→ 扫
  `%LOCALAPPDATA%\Programs\Python\Python3*\python.exe` 并**只选装了 `lxml`+`PIL` 的**；全不合格抛 `FlowError`。
- 在仓库内启动时打印提示：请改用外部解释器（原因见 §4）。

## 2. `gen\scripts\vi_edit.py`（底层动作）

```
vi_edit.py <action> --vi <VI> --out <OUT> [动作参数]
```

观察到的旗标：`--from --to --signal --sig-uid --remove-signal --in1 --in2 --out1 --position --key --dco-uid --value`。
动作名与 `vi_flow` 一致（`wire / unwire / add-prim / remove-prim / move / rewire / set-const`，rewire 用 `--from --to` 两 uid）；
只改单个点时直接用 `vi_flow` 更省事。

必须知道的一点：**所有动作收尾都走 `normalize_vi()`**（`save_vi.vbs` → LabVIEW 重算线表）。
所以「改」天然需要 LabVIEW 在跑；纯离线只能改文本、不能交付。

## 3. `tools\lv_bridge.py`（真机值）

```
lv_bridge.py probe  --json                      # {"VERSION": "25.1f0"}
lv_bridge.py load   --vi <VI> --json
lv_bridge.py save   --vi <VI> --json
lv_bridge.py run    --vi <VI> --set 名称=3 --get 结果 --json
lv_bridge.py panel  --vi <VI> [--set 名称=JSON]... [--get 名称]... [--diagram] [--json]
```

- `--set` 的值按 JSON 解析（`3`、`3.5`、`true`、`[1,2,3]`）；字符串直接给中文名。
- `panel` 返回 `controls[]`（`label / kind / class / type_desc / type_tree / uid / on_connector / terminal_index / value`），
  每个值都是**字符串**；读不到时 `value` 为 `<no-com-read>`，原因写 `com_warn`。
  `type_tree` 是 `vi_ir.type_tree()` 的递归结构（簇/数组/引用展开，同 `--types` 里的那份）；
  插件 `lv_read` 直接透传 `controls[]`，所以它拿到的每行同样带 `type_tree`。
- `--diagram` 会让 `panel` 附带 §`ir-schema.md` 的拓扑文档。
- 内部靠 32 位 `cscript`（`%WINDIR%\SysWOW64\cscript.exe`）驱动 `LabVIEW.Application`；
  64 位 python 也能用，因为 cscript 自己是 32 位。

## 4. 为什么必须「工作区外的解释器」

实测结论：**限制的是进程及其所有后代，不是解释器路径**。

| 起点 | 结果 |
|---|---|
| pwsh 直接 cscript | `SAVED` ✅ |
| 仓库内 venv python → cscript | `缺少对象: ''` ❌ |
| 仓库内 venv → Python312 → cscript（多套一层） | `缺少对象: ''` ❌ |
| 仓库外 python（终端里起） → cscript | `SAVED` ✅ |

所以：`python tools\vi_flow.py ...` 里那个 `python` 必须位于工作区之外。`os.execv` 换解释器无效（同一进程）。

## 5. 失败速查

| 现象 | 先看 |
|---|---|
| `save_vi.vbs(14,1) 缺少对象: ''` | 解释器在仓库内 → 换外部解释器 |
| `Command ... cscript ... timed out` | LabVIEW 没开/假死 → `lv_bridge probe`，必要时重启 LabVIEW |
| `[Errno 2] No such file`（readRSRC） | 传了相对路径 → 用绝对路径（`vi_flow` 已自动处理） |
| `门禁：未过（rc=N）` | 打开 `gen\verify\lv_gate_*.json` 看 `results[].ok` |
| 改完 `LOAD_OK` 但数值不对 | 端点接错/分支多余 → 用 `read --diagram` 复核 `links[]` |
| broken / 打不开 | 见 `labview-vi-heap` 红线（wireTable、连接器、polyIUse） |
