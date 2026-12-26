# M4-a 组件 VI GUI 工单：结果与验收

> 对应任务：task-23（M4-a 前置：把「只能在 LabVIEW GUI 里手工造 6 个 P0 组件 VI」固化成可照抄工单）。
> 追加（Lead 批准）：`--template-candidates` → 每份工单第 3.5 节「采样模板候选」，离线用 `tools/vi_ir.py`
> 扫 `gen/templates/*.vi` + `components/vi/**/*.vi`，按 D-014 的「每端子类型 + 方向」签名比对目标组件。
> 生成器：`tools/workorder.py`（纯离线、零 COM）；数据源：`components/registry.json`（只读）。
> 结论一句话：**用户每次打开 LabVIEW 前先跑一条命令，得到 6 份/14 份逐字段可照抄的工单 + 推荐顺序 + 失败判据 + 回贴行**；
> 工单不造 VI、不碰 COM、不改 registry，只把「接口真相」翻译成 GUI 操作与验证命令。

## 目录

1. [交付物](#1-交付物)
2. [输入真相与工单矩阵](#2-输入真相与工单矩阵)
3. [单份工单的结构](#3-单份工单的结构)
4. [关键设计决策](#4-关键设计决策)
5. [验收记录（实际输出）](#5-验收记录实际输出)
6. [测试覆盖与不覆盖](#6-测试覆盖与不覆盖)
7. [契约漂移保护与维护](#7-契约漂移保护与维护)
8. [G2 待填清单与遗留](#8-g2-待填清单与遗留)
9. [文件清单与使用步骤](#9-文件清单与使用步骤)

## 1. 交付物

| 文件 | 行数 | 作用 |
| --- | ---: | --- |
| `tools/workorder.py` | 796 | 读 registry → 渲染工单 Markdown（每组件一份）+ `INDEX.md`（推荐顺序/预计分钟）+ §3.5 采样候选扫描 |
| `tests/L0/test_workorder.py` | 510 | 92 例契约测试：控件表逐字段对齐 registry、D-014 禁令、§3.5 候选三档判定、验证命令、幂等、退出码 |
| `docs/review/M4A_WORKORDER_result.md` | 本文件 | 设计、验收、遗留与交接 |
| `gen/tmp/workorders/*.md` | 14 + 1 | **生成物，不提交**（`gen/tmp/` 已 gitignore）；默认输出目录 |

生成物不是交付物本身——任何人任何时候可重跑生成；交付物是「生成器 + 契约测试」。

## 2. 输入真相与工单矩阵

`components/registry.json` 现有 14 个组件（P0 6 / P1 8），工单与 registry 的对应关系：

| 优先级 | 组件 id | 类别 | 端子数 | 数据端子 | 预计分钟 |
| --- | --- | --- | ---: | ---: | ---: |
| P0 | `util.wait_ms` | util | 3 | 1 | 14 |
| P0 | `file.write_text` | file | 4 | 2 | 20 |
| P0 | `file.read_text` | file | 4 | 2 | 20 |
| P0 | `util.elapsed_ms` | util | 4 | 2 | 20 |
| P0 | `python.exec_capture` | python | 5 | 3 | 26 |
| P0 | `python.exec_json` | python | 5 | 3 | 26 |
| P1 | `visa.close` | visa | 3 | 1 | 18 |
| P1 | `file.read_csv` | file | 5 | 3 | 29 |
| P1 | `file.write_csv` | file | 5 | 3 | 29 |
| P1 | `visa.open` | visa | 5 | 3 | 30 |
| P1 | `visa.query` | visa | 5 | 3 | 30 |
| P1 | `visa.read` | visa | 5 | 3 | 30 |
| P1 | `visa.write` | visa | 5 | 3 | 30 |
| P1 | `net.tcp_send_recv` | net | 6 | 4 | 32 |

- **数据端子** = 除 `error in` / `error out` 之外的端子（VISA Refnum / 输出端子也算），用它衡量 GUI 拖拽难度。
- **P0 顺序（= INDEX 前 6 行）**：`util.wait_ms` → `file.read_text` → `file.write_text` →
  `util.elapsed_ms` → `python.exec_capture` → `python.exec_json`，合计 **126 分钟**（一次开机可做完 6 个 P0）。
- 全量 14 个预计 **354 分钟（约 5.9 小时）**——含拖连接器、自检、回贴，不含 G2 的 golden 制作。
- 排序规则：P0 先；组内「数据端子数 → 总端子数 → id」升序。理由：先打通 B 轴闭环，再从 1 个端子过渡到 3+ 个端子，避免第一份工单就卡在 VISA/数组上。

> 为什么 P0 名单硬编码在 `tools/workorder.py`：registry 当前没有 `priority` 字段（不得改 registry）。
> 代码里 `P0_IDS` 与 `docs/COMPONENTS_SPEC.md §4` 一致，且实现为「`P0_IDS` ∪ registry 里可选的
> `priority=="P0"`」——将来 registry 加字段后可平滑迁移，测试会锁住两者一致性。

## 3. 单份工单的结构

每份 `<id>.md`（约 121–127 行，含第 3.5 节）固定 8 节 + 1 个候选段，目的是**在 LabVIEW 前 3 分钟能看懂、造完能自检**：

| 节 | 内容 | 为什么需要 |
| --- | --- | --- |
| 0 一页速览 | id/名称/目标路径/VI 名/端子数 N/类型组合签名/依赖/connector 占位值/预计分钟 | 一眼确认「造哪个、几个端子、叫什么」 |
| 1 前面板控件清单 | 表格：`# / 端子名（FP 标签）/ 方向 / registry 类型 / GUI 里选什么控件 / 默认值` | 直接照着选控件；控件标签=VI Server 名，必须逐字一致 |
| 2 组件职责 | name_zh + examples + 已登记风险 | 只交代接口语义与坑，不臆造框图逻辑 |
| 3 连接器要求 | 端子数 + 类型组合签名 + 逐槽位表 + **D-014 禁令原文** + 采样模板路径占位 + 回填说明 | 连接器是 6503 高发区，必须写死「不许按端子数推断」 |
| 3.5 采样模板候选 | vi_ir 离线扫描现有 VI 的签名表：`候选 VI / terminal_count / pattern / 签名 / 判定 / 采样状态 / 差异` + 结论行 | 把「从哪个模板复制连接器」从口头经验变成可核对的事实；没有同签名时强制走「GUI 新建采样」 |
| 4 验证命令 | 4 条可复制命令（`vi_ir --json` / `--json --types` / `components.py validate` / `gate`）+ 判据 | 造完立刻跑，不靠记忆 |
| 5 失败判据 | 7 行「现象 → 含义 → 回哪一步（S1/S2/S3/S7/S10）」 | 用户不常开机，不能在会话中途猜 |
| 6 完成后回贴 | 一行模板：`<id>: terminal_count=N cons_total=<..> sha256=<..>` | Lead 收口证据、防「造了但没验」 |
| 7 完成定义 DoD | 6 个勾选项（含 golden、`verified:true`、`gate` rc=0） | 与 D-007/D-010 双门禁对齐 |

D-014 原文（每份工单第 3 节都出现）：同一个「端子数」可能对应多套 (Pattern, conId)——3 端子既有
`(0x10, 4802)` 也有 `(0x19, 4803)`，1 槽 `(0x0, 4800)`、12 槽 `(0x78, 4815)`；必须从「端子类型组合完全相同」的
GUI 模板成对复制 Pattern 与 conId，**找不到同组合采样就报「无采样」，不许猜**。

## 4. 关键设计决策

| # | 决策 | 理由 |
| --- | --- | --- |
| D1 | 只读 registry，绝不写回 | 写回需 G2 实测数据（pattern/conId/golden），工具在 G2 前无真相可写；写回会造假数据 |
| D2 | 默认输出 `gen/tmp/workorders/`（gitignored） | 工单是派生缓存，不污染 git；任何人有 registry 就能重生成 |
| D3 | 输出不含时间戳，两次运行逐字节一致 | 可被契约测试锁死（`test_idempotent`），也便于 diff 审查 |
| D4 | 控制台只打 ASCII（`[workorder] ...`） | GBK 控制台乱码治理（M0 教训）；中文全部放 UTF-8 文件 |
| D5 | `--out` 路径含中文/空格 → rc=3 且不建目录 | LabVIEW/cscript 对中文路径断链风险；提前拒绝优于写一半 |
| D6 | 未知 `--id`/`--category` → rc=3；registry 缺失/坏 → rc=4；用法错 → rc=2 | 与 `components.py` 退出码语义对齐（0/2/3/4），可被 CI/脚本区分 |
| D7 | 控件提示按「方向 × 类型」给具体控件名（Numeric Control/Indicator、error in/out、VISA Session 等） | “让 GUI 里能直接选对控件”，而不是只说 registry 类型名 |
| D8 | 默认值列：registry 有 `default` 照抄；error in 写 `status=F、code=0、source=空` | 默认值是 golden/回归的期望输入，漏写会导致后面测试对不上 |
| D9 | 工时公式 = 8 + 6×数据端子 + 4×(含 VISA) + 3×(含 Dbl Array) | 经验值，用于「一次开机做几个」的排程；写进 INDEX 而非正文 |
| D10 | `place`/`emit` 不在本工具范围 | M4-a 是 GUI 手工造；自动造连接器已被 D-006/D-014 证伪 |
| D11 | 第 3.5 节**默认开**；`--no-template-candidates` 关闭（跳过 vi_ir 扫描） | 候选是 D-014 的直接输入，默认开避免用户漏带；但扫描要 import pylabview 并解析 14 个 VI（+约 10.5 s/6 份），留降级开关（工单内容仍确定，只是少一节） |
| D12 | 判定 = 「类型家族 + 方向」**多重集**比较，不看端子数 | 端子数相同 ≠ 同 Pattern（D-014 反例：3 端子 0x10 vs 0x19）；多重集同时允许「槽位顺序不同但类型集合相同」的部分匹配 |
| D13 | 「已验证采样」只认 `VERIFIED_SAMPLES` 白名单（当前 `gen/templates/sub_add_template.vi`，依据 `docs/BASELINES.md` S0.7 的 3 个组件测试 VI）；其余一律「待 G2 手工确认」 | 工单不能替未验证 VI 背书；白名单一行即可增补，G2 登记新采样时同步加 |
| D14 | 候选路径含中文/空格 → 跳过并计数（当前 `未命名 4.vi` 被跳 1 个） | 与 D5 同一路径纪律：采样路径要能被复制进命令行，中文路径直接排除 |
| D15 | vi_ir 延迟 import + 单进程缓存；单个 VI 解析失败记 `error` 行、不抛异常 | 纯离线工具不能被坏 VI 拖垮；一次进程生成 14 份只扫一遍候选 |

## 5. 验收记录（实际输出）

环境：`gen\tmp\.venv\Scripts\python.exe -X utf8`（Python 3.12.10；pytest 9.1.1 / ruff 0.17.1 / jsonschema 4.26.0）。

```text
$ python -X utf8 tools\workorder.py --p0 --index
[workorder] registry=components/registry.json components=14 selected=6
[workorder] wrote 6 work order(s) -> gen/tmp/workorders
[workorder] INDEX -> gen/tmp/workorders/INDEX.md
rc=0

$ python -X utf8 tools\workorder.py --index          # 全量 14
[workorder] registry=components/registry.json components=14 selected=14
[workorder] wrote 14 work order(s) -> gen/tmp/workorders
[workorder] INDEX -> gen/tmp/workorders/INDEX.md
rc=0

$ python -X utf8 tools\workorder.py --id nope.missing
[workorder] UNKNOWN_COMPONENT: 'nope.missing' 不在 registry（用 --p0/--category 查看分组）
rc=3

$ Get-FileHash gen\tmp\wo_a\INDEX.md ; Get-FileHash gen\tmp\wo_b\INDEX.md   # 两次生成
=> 两目录 15 个文件全部逐字节一致（幂等 = True）

$ python -X utf8 -m pytest tests\L0\test_workorder.py -q
92 passed in 40.47s                                # 85（task-23）+ 7（第 3.5 节）

$ python -X utf8 -m pytest -q                       # 全仓
379 passed, 2 skipped in 67.92s                     # 基线 251 → +92；L2 两条仍按 LV_AVAILABLE 跳过

$ python -m ruff check .                            # 全仓（收尾时）
All checks passed!

$ # 两次全量生成逐字节一致（幂等）
AF135164DCEA9DB39538565FC417F0BA985E74BEC617AE648E78A20CE071C67B
```

第 3.5 节实测（`util.wait_ms` 工单，扫描 14 个 ASCII 路径 VI，约 10.5 s）：

```text
| 候选 VI | terminal_count | pattern | 签名（槽位顺序） | 判定 | 采样状态 | 差异 |
| gen/templates/sub_add_template.vi | 3 | 0x10 | NumFloat64(out)+NumFloat64(in)+NumFloat64(in) | 部分相同 | 已验证采样 | 缺 Cluster(in)×1；缺 Cluster(out)×1；多 NumFloat64(in)×2；… |
| gen/templates/Test-SubVI-Add.vi | 2 | 0x78 | NumFloat64(out)+Array(in) | 部分相同 | 待 G2 手工确认 | 多 Array(in)×1；缺 Cluster(in)×1；… |
| gen/templates/Test-SubVI-Multiply.vi | 2 | 0x78 | NumFloat64(out)+Array(in) | 部分相同 | 待 G2 手工确认 | 同上 |
另有 11 个 VI 连接器为空（12 槽 0 端子），不能当采样，已略过。
另有 1 个 VI 因路径含中文/空格被跳过（不可作为采样路径）。
❌ 没有完全同签名的采样 → 需在 GUI 里新建 1 个 3-端子的临时采样 VI（…）；不许按端子数猜（D-014）。
```

> 说明：`gen/templates` 15 个 VI 里只有 3 个带连接器端子（`sub_add_template` / `Test-SubVI-Add` / `Test-SubVI-Multiply`），
> 其余 11 个连接器是「12 槽 0 端子」空壳；`gen/extract` 只有 XML 无 .vi → 候选池目前就是这 14 个 ASCII VI。
> 抽查 `util.wait_ms` / `python.exec_capture` 控件表逐字段 `MATCH_ALL=True`（详见上）。

生成物 `gen/tmp/workorders/`：14 份 `<id>.md`（121–127 行/份，含第 3.5 节）+ `INDEX.md`（28 行），文件名全 ASCII、无空格。

**抽查逐字段对照**（task-23 验收项 2）：对 `util.wait_ms`（3 端子）与 `python.exec_capture`（5 端子）两份工单，
把第 1 节控件表逐行与 registry 的 `terminals[]` 比对（名字 / 方向 / 类型 / GUI 控件 / 默认值）：

```text
util.wait_ms rows=3 terminals=3
   ms         | 输入（Control）   | I32           | 数值输入控件（Numeric Control，I32） | （必填，无默认）
   error in   | 输入（Control）   | Error Cluster | 错误簇控件（error in：布尔 status…）  | status=F、code=0、source=空
   error out  | 输出（Indicator） | Error Cluster | 错误簇控件（error out，与 error in 同构） | （框图输出；无错误时 status=F）
python.exec_capture rows=5 terminals=5
   command    | 输入（Control）   | String        | 字符串输入控件（String Control）      | （必填，无默认）
   stdout     | 输出（Indicator） | String        | 字符串显示控件（String Indicator）    | （框图里写入，无需设默认）
   exit_code  | 输出（Indicator） | I32           | 数值显示控件（Numeric Indicator，I32）| （框图里写入，无需设默认）
   error in   | 输入（Control）   | Error Cluster | 错误簇控件（error in：布尔 status…）  | status=F、code=0、source=空
   error out  | 输出（Indicator） | Error Cluster | 错误簇控件（error out，与 error in 同构） | （框图输出；无错误时 status=F）
MATCH_ALL= True
```

> 注：曾出现的 `tests/L0/test_call_plan.py:46/49/80 UP031`（并行任务文件）已由 Lead 收尾修复；
> 本任务收尾时 `python -m ruff check .` 全仓 `All checks passed!`（未改动他人文件）。

INDEX 内容（P0 六行 + 汇总）：

| # | 组件 id | 类别 | 数据端子 | 总端子 | 预计分钟 |
| ---: | --- | --- | ---: | ---: | ---: |
| 1 | `util.wait_ms` | util | 1 | 3 | 14 |
| 2 | `file.read_text` | file | 2 | 4 | 20 |
| 3 | `file.write_text` | file | 2 | 4 | 20 |
| 4 | `util.elapsed_ms` | util | 2 | 4 | 20 |
| 5 | `python.exec_capture` | python | 3 | 5 | 26 |
| 6 | `python.exec_json` | python | 3 | 5 | 26 |

合计：**6 个**（P0 6 / P1 0），预计约 **126 分钟**；随后是 8 个 P1（合计 228 分钟）。

## 6. 测试覆盖与不覆盖

覆盖（92 例，全部 `@pytest.mark.l0`，纯离线）：

- **生成完整性**：默认 14 份 + INDEX；`--p0` 恰好 6 份；`--id` 1 份；`--category util` 2 份。
- **控件表契约**（14 组件参数化 ×2）：行数=端子数；`端子名/方向/类型` 与 registry 逐字一致；
  每行控件提示含「类型×方向」对应关键词（数值/字符串/路径/时间戳/错误簇/VISA 会话/二维 DBL 数组）。
- **默认值**：`visa.open.timeout_ms=5000`、`visa.read.count=1024`、CSV 分隔符 `,`、error in 的 `status=F/code=0`。
- **连接器节**（14 参数化）：端子数、组合签名、逐槽位表、D-014 三句禁令 + 「无采样」 + conId 回填说明。
- **验证命令节**（14 参数化）：`vi_ir` 两条命令、`validate`、`gate`、`terminal_count==N` 判据。
- **回贴行 / 失败判据**：含 `cons_total=`/`sha256=`；失败表含 `no_conpane`/`conpane_no_assignments`/`MISSING_RUNTIME`。
- **INDEX**：推荐顺序逐行等于人工推导的 `EXPECTED_ORDER`、逐组件分钟数、汇总数（P0 6/P1 8、354 分钟）。
- **第 3.5 节（7 例）**：节存在且表头 7 列；`scan_candidates` 返回 `path/name/terminal_count/pattern/signature/family`；
  三档判定（完全同签名 / 部分相同含差异清单 / 无）；「已验证采样」白名单与「待 G2」标记；
  同签名工单含「直接照抄连接器」指引、无同签名工单含「需在 GUI 新建采样 + 不许猜」；`--no-template-candidates` 时该节消失且渲染确定。
- **候选池路径纪律**：所有候选 `path` 为 ASCII、无空格；含中文/空格的 VI 计入跳过计数（当前 1 个）。
- **行为**：未知 id/category → rc=3 + 错误码；`--registry` 缺失 → rc=4；中文输出路径 → rc=3 且不建目录；
  控制台 stdout 全 ASCII；两次生成逐字节一致；模块级 `SIGNATURE_TOKEN`/`TYPE_TO_LV` 覆盖 registry 全部类型。

不覆盖（刻意为零 COM/零 VI）：

- 不验证工单命令在**真实 VI** 上的行为（没有 VI——那是 G2 的事）；`vi_ir.py` 本身由 M0/audit 测试覆盖。
- 不验证 `components/vi/<cat>/<id>.vi` 是否存在（当前 6 个 P0 VI 都不存在，属预期）。
- 不测 LabVIEW GUI 拖拽步骤本身（无法自动化；靠工单第 5 节失败判据兜底）。
- 不生成/不修改 golden、不置 `verified`（G2 + D-010）。

## 7. 契约漂移保护与维护

测试就是 registry 的「消费者契约」：registry 改动后若工单没跟上，测试会先红。

| registry 变更 | 预期反应 |
| --- | --- |
| 端子改名/改方向/改类型 | `test_control_table_matches_registry` / `test_connector_section` 红 |
| 加 `default` | `test_default_values_rendered` 需补期望（否则仍绿，但工单已渲染） |
| 新增组件 | 参数化自动扩到新 id；`EXPECTED_ORDER`/`EXPECTED_MINUTES` 需人工补 |
| 新增注册类型 | `test_workorder_module_helpers` 红（`TYPE_TO_LV`/`SIGNATURE_TOKEN` 未覆盖） |
| `gen/templates/*.vi` 增删/重做连接器 | 第 3.5 节候选表随之变化；`test_candidates_scan_shape` 与判定测试守住三档语义（快照不锁具体 VI 列表） |
| connector 字段从占位值换真值 | 工单 §0 占位提示仍在，需同步改 D-009 文案 |

维护约定：**只改 `tools/workorder.py` 的渲染模板 + 测试期望，不改 registry**；
registry 的 P0/P1 优先级若落成字段，把 `P0_IDS` 常量替换为读 `priority`，测试同步。

## 8. G2 待填清单与遗留

| 项 | 状态 | 谁填 | 说明 |
| --- | --- | --- | --- |
| 采样模板路径（每份工单第 3 节） | **自动扫描**（第 3.5 节：三档判定 + 差异清单） | G2 | 无「完全同签名」时，按工单指引在 GUI 新建临时采样 VI 并登记；登记后加进 `VERIFIED_SAMPLES` 白名单 |
| 采样状态升级（「待 G2 手工确认」→「已验证采样」） | 仅 `sub_add_template.vi` 在白名单 | G2 | 新采样在 `docs/BASELINES.md` 留证后，同步 `tools/workorder.py` 的 `VERIFIED_SAMPLES`（一行） |
| `connector.pattern/con_id/slot_count/terminal_count` | 占位 `4x2x2x4` | G2 | D-009；`vi_ir` 回读后写回 registry（schema 待 Lead 定） |
| `golden` / `verified_at` / `evidence` / `verified:true` | 全 `null`/`false` | G2 | S7/S10 + D-007/D-010 双门禁 |
| 6 个 P0 VI 本体 | 不存在 | 用户（GUI） | 本任务只产工单；VI 落地后才可能有 golden |
| 真实工时校准 | 估算 | 用户 | 做完 1 个 P0 后回报实际耗时，用于修正公式 |

风险与缓解：

- **R1 用户按工单造完但没跑验证**：工单第 6 节强制回贴行，Lead 检查 `terminal_count/cons_total/sha256` 是否齐。
- **R2 采样模板选错（签名看似相同实则不同类型）**：工单第 4 节要求 `vi_ir --json` 输出与第 1 节逐项对照；测试锁住「组合签名」文案。
- **R3 预计分钟过于乐观**（VISA/数组工时加成是拍脑袋）：D9 公式集中在 `expected_minutes()` 一处，校准只改这里 + `EXPECTED_MINUTES`。
- **R4 中文乱码**：控制台 ASCII + 文件 UTF-8；不依赖控制台 code page。

## 9. 文件清单与使用步骤

新增文件（git 视角，未 add/commit）：

| 文件 | 状态 |
| --- | --- |
| `tools/workorder.py` | 新增未跟踪 |
| `tests/L0/test_workorder.py` | 新增未跟踪 |
| `docs/review/M4A_WORKORDER_result.md` | 新增未跟踪（本文件） |
| `gen/tmp/workorders/**` | 生成物（当前 14 份 + INDEX），被 `.gitignore` 的 `gen/tmp/` 覆盖（不出现在 status） |

使用步骤（用户开机时）：

```powershell
# 1) 生成工单（P0 六份 + 索引；默认目录 gen\tmp\workorders）
#    默认含第 3.5 节「采样模板候选」（扫描现有 VI，约 +10 s）；已确认过采样、想更快可用 --no-template-candidates
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\workorder.py --p0 --index
# 2) 打开 gen\tmp\workorders\INDEX.md，按顺序从第 1 份开始造
# 3) 每份先看第 3.5 节：有「完全同签名」→ 照抄该候选的连接器；只有「部分相同/无」→ 先按指引建临时采样 VI
# 4) 每造完一个：照工单第 4 节跑 4 条命令，第 5 节对照失败判据
# 5) 把第 6 节回贴行（terminal_count / cons_total / sha256）发给 Lead
```

验收命令（复跑用）：

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_workorder.py -q
gen\tmp\.venv\Scripts\python.exe -m ruff check tools\workorder.py tests\L0\test_workorder.py
```
