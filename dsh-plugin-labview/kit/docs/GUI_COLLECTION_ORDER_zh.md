# 一次性 GUI 采集工单（按价值排序）

> **生成物，不要手改**：重生成 = `gen\tmp\.venv\Scripts\python.exe -X utf8 tools\gui_collection_plan.py`；漂移校验 = `--check`（rc=1 表示有人手改了）。
> schema `gui_collection_plan/v1` v1.0；条目 **16**（P0 8 / P1 8）；预计总耗时 **109 分钟**（P0 76 / P1 33）。
> 组件采样的具体控件表**不在本页重复**，看 [G2_SAMPLING_WORKSHEET_zh.md](G2_SAMPLING_WORKSHEET_zh.md) 对应章节（§3.1–§3.6）。

## 0 顺序铁律：先跑完 G2，再做采集

**G2 六步门禁（`tools\g2_gate.py`）必须在任何采集动作之前跑完并回填 S1。**

1. **失败归因**：G2 红了是「既有能力坏了」，采集红了是「新采的东西不对」。一次开机里混着做，出红时无法判断是环境（COM/宿主）还是新 VI；
2. **台账干净**：S1 记录的是**当前仓库状态**的 27/27 + golden 28/28；采集会改`components\samples.json` 与 `gen\scan\refs\donor_index.json`（两者都有漂移检测：`samples.py validate`、`donor_index.py --check`）。先 G2 再采集，S1 对应的是「未掺入新采样」的状态，事后做 diff 才分得清是回归坏了还是采样变了；
3. **代价不对称**：G2 只 8–12 分钟且能自动停手（`g2_gate.py` 一步红就停），采集各项互相独立、可中断，天然适合排在后面。

**例外（必须先于 G2 做的项）**：本工单没有任何一项需要在 G2 之前做。唯一需要提前准备的是**离线**命令（`readRSRC` 提取、`vi_ir` 读回），它们不占 LabVIEW，可在开机前先跑一遍验证脚本可用。

## 1 排序总表（按「有效分」降序；P0 整组先于 P1）

> 有效分 = 解锁下游数量 ÷（采集分钟 + 下游装配分钟）。只看采集分的纯比值另列「采集分」供对照。

| # | id | 优先级 | 类别 | 新建 VI | 采集min | 装配min | 解锁 | 有效分 | 采集分 |
|---|----|--------|------|---------|--------:|--------:|-----:|-------:|-------:|
| 1 | `Z1` | P0 | fp_control_sample | `fp_control_zoo.vi` | 10 | 0 | 6 | 0.6 | 0.6 |
| 2 | `E1` | P0 | error_wire | `wire_error_passthrough.vi` | 4 | 2 | 1 | 0.167 | 0.25 |
| 3 | `C1` | P0 | component_sample | `sample_util_wait_ms.vi` | 8 | 6 | 1 | 0.071 | 0.125 |
| 4 | `C2` | P0 | component_sample | `sample_file_write_text.vi` | 10 | 8 | 1 | 0.056 | 0.1 |
| 5 | `C3` | P0 | component_sample | `sample_file_read_text.vi` | 10 | 8 | 1 | 0.056 | 0.1 |
| 6 | `C4` | P0 | component_sample | `sample_util_elapsed_ms.vi` | 10 | 8 | 1 | 0.056 | 0.1 |
| 7 | `C5` | P0 | component_sample | `sample_python_exec_capture.vi` | 12 | 30 | 1 | 0.024 | 0.083 |
| 8 | `C6` | P0 | component_sample | `sample_python_exec_json.vi` | 12 | 30 | 1 | 0.024 | 0.083 |
| 9 | `S1` | P1 | string_wire | `wire_string_in.vi` | 4 | 0 | 1 | 0.25 | 0.25 |
| 10 | `S2` | P1 | string_wire | `wire_string_out.vi` | 4 | 0 | 1 | 0.25 | 0.25 |
| 11 | `S3` | P1 | string_wire | `wire_string_branch.vi` | 5 | 0 | 1 | 0.2 | 0.2 |
| 12 | `D6` | P1 | donor | `donor_6term.vi` | 4 | 12 | 1 | 0.062 | 0.25 |
| 13 | `D7` | P1 | donor | `donor_7term.vi` | 4 | 12 | 1 | 0.062 | 0.25 |
| 14 | `D11` | P1 | donor | `donor_11term.vi` | 5 | 30 | 2 | 0.057 | 0.4 |
| 15 | `D9` | P1 | donor | `donor_9term.vi` | 4 | 15 | 1 | 0.053 | 0.25 |
| 16 | `D2` | P1 | donor | `donor_2term.vi` | 3 | 8 | 0 | 0.0 | 0.0 |

## 2 逐项工单（每项 8 个字段）

### 1. `Z1` — fp_control_zoo.vi（P0，采集 10 分钟 + 下游装配 0 分钟）

- **目的（解锁什么）**：**一颗 VI 解决所有「骨架 FP 只有 NumFloat64」的缺口**。`gen/scripts/call_plan.py plan --callee ...System Exec.vi --vilib` 实测阻塞项里有 4 条 `NEEDS_FP_CONTROL_SAMPLE(build)`：boolean / cluster / path / string 都没有可用的骨架 FP 控件样本（现有骨架只有 3 个 NumFloat64，见 `gen/extract/skeleton/skl_FPHb.xml`）。它同时卡住 `visa.*`（String/Path/ErrorCluster）、`python.exec_capture`（String）、`assert.compare`（Boolean）、`net.tcp_send_recv`（String/Cluster）。**注意**：这是「控件工厂」样本，不是 connector 采样；采到它不等于能装 System Exec（多输入多输出布局另属代码层工作，见 §6 第 3 条）。
- **新建 VI 名称**：`fp_control_zoo.vi`
- **具体操作**：新建 VI；FP 放**成对**的控件（输入）+ 指示器（输出），每种类型各一对，名字用 `<kind>_in` / `<kind>_out`（全 ASCII）：`NumFloat64`、`NumInt32`、`Boolean`、`String`、`Path`、`ErrorCluster`、`Array<NumFloat64>`、`Array<NumInt32>`，共 16 个对象；**不要连线、不接连接器、BD 留空**；保存后关闭（仅作样本，不参与回归）
- **保存路径**：`gen\templates\fp_control_zoo.vi`
- **登记命令**（可直接复制）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\fp_control_zoo.vi --json -o gen\verify\fp_control_zoo.ir.json
# 16 个对象**一次全登记**（add-all：控件→input、指示器→output；非规范 kind 自动跳过并打印 SKIP）
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\fp_samples.py add-all --vi gen\templates\fp_control_zoo.vi --source gui
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\fp_samples.py validate      # 期望 FP_SAMPLES_VALIDATE=OK
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\fp_control_zoo.vi --json | Select-String -Pattern 'NumFloat64','NumInt32','Boolean','String','Path','ErrorCluster','Array'
```

- **若失败的判定**：① `vi_ir` 读回 `controls`+`indicators` 总数 < 16 → 有对象漏放，补齐；② 某类型读成 `Unresolved`/空 → 控件不是标准类型（例如用了变体），换标准控件重建；③ `ErrorCluster` 必须用 Controls»Modern»Error In/Error Out 标准控件（不是手拼 Cluster），否则类型名不是 `ErrorCluster`；④ 保存弹 `0x2` → 记错误码并停（该 VI 无逻辑，保存失败说明对象本身有问题）
- **依赖**：无；**依据**：`gen/scripts/call_plan.py` 的 `NEEDS_FP_CONTROL_SAMPLE(build)` 实测输出（Lead 2026-10-22 实跑）、`gen/extract/skeleton/skl_FPHb.xml`（仅 3 个 NumFloat64）；**需 LabVIEW 在场**：是

### 2. `E1` — wire_error_passthrough.vi（P0，采集 4 分钟 + 下游装配 2 分钟）

- **目的（解锁什么）**：拿到 error cluster 的**布线样本**：error in → error out 一条线。它同时是 `subvi_gen` 装配时 error 端子「接或不接」两种模式的对照证据（`SUBVI_GEN_NTERM_AUDIT.md` §3 的 `[待验证]`）。
- **新建 VI 名称**：`wire_error_passthrough.vi`
- **具体操作**：新建 VI；FP 放 1 个标准 Error In 控件（名 `error in`）+ 1 个标准 Error Out 指示器（名 `error out`）；BD 用线把 `error in` 的 error out 端子直连`error out` 的 error in 端子；FP 不接其他控件，BD 不放常量/循环；连接器不用分配（本项不取连接器知识）
- **保存路径**：`gen\templates\wire_error_passthrough.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\extract\wire_error_passthrough | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\wire_error_passthrough.vi -m gen\extract\wire_error_passthrough\wire_error_passthrough.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py   # 若该 VI 内有调用节点，块自动进索引
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\wire_error_passthrough.vi --json
```

- **若失败的判定**：① 保存时弹 `0x2`/`-488` 一类结构错误 → 记错误码，本项作废；② `vi_ir` 读回 `degradations` 含 `label_decode_failed` 或端子类型不是 `Cluster` → 控件不是标准 error cluster，重建；③ 读回没有 `Path`/`Cluster` 线样本（`source_changed_after_extract` 非空）→ 文件被 GUI 改过，重存一次
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §3（`:86-104`）；**需 LabVIEW 在场**：是

### 3. `C1` — sample_util_wait_ms.vi（P0，采集 8 分钟 + 下游装配 6 分钟）

- **目的（解锁什么）**：组件 `util.wait_ms` 的连接器采样（3 端子，含 ErrorCluster 输入/输出）。采到后 `comp_fab` 才能离线造该组件（D-016）。
- **新建 VI 名称**：`sample_util_wait_ms.vi`
- **具体操作**：**照 `docs\G2_SAMPLING_WORKSHEET_zh.md` §3.1 逐格做**（控件名/方向/类型表在该节；BD 留空；连接器按 slot 顺序 0→2 分配）。本工单不复制表格。
- **保存路径**：`gen\templates\sample_util_wait_ms.vi`
- **登记命令**（可直接复制）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py add --vi gen\templates\sample_util_wait_ms.vi --id util.wait_ms --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py lookup --id util.wait_ms
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id util.wait_ms
```

- **若失败的判定**：① `samples.py add` rc=1 → 签名与 registry 不符（逐字打印差异，别改 registry）；② `vi_ir` 读回 `terminal_count` ≠ 3 或 `conpane_no_assignments` → 连接器格子没点满，返工；③ 端子名带 ` 2` 后缀 → 重名控件，删除重建
- **依赖**：无；**依据**：`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.1（`:51-116`）；**需 LabVIEW 在场**：是

### 4. `C2` — sample_file_write_text.vi（P0，采集 10 分钟 + 下游装配 8 分钟）

- **目的（解锁什么）**：组件 `file.write_text` 的连接器采样（4 端子：Path + String + ErrorCluster×2）。
- **新建 VI 名称**：`sample_file_write_text.vi`
- **具体操作**：**照 `docs\G2_SAMPLING_WORKSHEET_zh.md` §3.2**（4 端子是最小图案与12 槽图案的分水岭：采到的 `(Pattern, conId)` 是唯一事实来源）
- **保存路径**：`gen\templates\sample_file_write_text.vi`
- **登记命令**（可直接复制）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py add --vi gen\templates\sample_file_write_text.vi --id file.write_text --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py lookup --id file.write_text
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id file.write_text
```

- **若失败的判定**：同 C1；额外：4 端子若采到 `0x78/4815`（12 槽）→ 图案选大了，返工选「能容纳 4 端子的最小图案」
- **依赖**：无；**依据**：`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.2（`:118-184`）；**需 LabVIEW 在场**：是

### 5. `C3` — sample_file_read_text.vi（P0，采集 10 分钟 + 下游装配 8 分钟）

- **目的（解锁什么）**：组件 `file.read_text` 的连接器采样（4 端子：Path + String 输出 + ErrorCluster×2）。
- **新建 VI 名称**：`sample_file_read_text.vi`
- **具体操作**：**照 `docs\G2_SAMPLING_WORKSHEET_zh.md` §3.3**（注意 `text` 是**显示控件**，方向错会被 `samples.py add` 的签名比对挡住）
- **保存路径**：`gen\templates\sample_file_read_text.vi`
- **登记命令**（可直接复制）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py add --vi gen\templates\sample_file_read_text.vi --id file.read_text --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py lookup --id file.read_text
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id file.read_text
```

- **若失败的判定**：同 C2；额外：`text` 建成了输入控件 → `samples.py add` 报签名不符（缺 String:output）→ 改方向重建，别改 registry
- **依赖**：无；**依据**：`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.3（`:186-252`）；**需 LabVIEW 在场**：是

### 6. `C4` — sample_util_elapsed_ms.vi（P0，采集 10 分钟 + 下游装配 8 分钟）

- **目的（解锁什么）**：组件 `util.elapsed_ms` 的连接器采样（4 端子，含 **Timestamp** 输入——`COMP_BD_GAP_result.md` 判定 Timestamp 是最硬的类型缺口，这里是唯一采样机会）。
- **新建 VI 名称**：`sample_util_elapsed_ms.vi`
- **具体操作**：**照 `docs\G2_SAMPLING_WORKSHEET_zh.md` §3.4**（`t0` 用 Timestamp Control；`elapsed_ms` 是 I32 显示控件）
- **保存路径**：`gen\templates\sample_util_elapsed_ms.vi`
- **登记命令**（可直接复制）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py add --vi gen\templates\sample_util_elapsed_ms.vi --id util.elapsed_ms --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py lookup --id util.elapsed_ms
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id util.elapsed_ms
```

- **若失败的判定**：同 C1；额外：`t0` 若用了 Numeric(Double) 代替 Timestamp → 签名变成 `NumFloat64:input`，`add` rc=1；`elapsed_ms` 用了 DBL → 同上
- **依赖**：无；**依据**：`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.4（`:254-320`）；**需 LabVIEW 在场**：是

### 7. `C5` — sample_python_exec_capture.vi（P0，采集 12 分钟 + 下游装配 30 分钟）

- **目的（解锁什么）**：组件 `python.exec_capture` 的连接器采样（5 端子：String×2 + I32 + ErrorCluster×2；5 端子在本仓**没有先例**，是本轮最有信息量的一张）。
- **新建 VI 名称**：`sample_python_exec_capture.vi`
- **具体操作**：**照 `docs\G2_SAMPLING_WORKSHEET_zh.md` §3.5**；连接器图案不要假设与 3/4 端子同构（D-014），选好后把实际 `(Pattern, conId)` 记下来
- **保存路径**：`gen\templates\sample_python_exec_capture.vi`
- **登记命令**（可直接复制）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py add --vi gen\templates\sample_python_exec_capture.vi --id python.exec_capture --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py lookup --id python.exec_capture
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id python.exec_capture
```

- **若失败的判定**：① 5 端子连接器图案选不出来/分不满 5 个格子 → 换图案重试一次，仍不行就记「5 端子无标准图案」并停（这张失败会改写 M4-a 路线）；② 其余同 C1
- **依赖**：`D11`、`S1`、`S2`；**依据**：`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.5（`:322-391`）；**需 LabVIEW 在场**：是

### 8. `C6` — sample_python_exec_json.vi（P0，采集 12 分钟 + 下游装配 30 分钟）

- **目的（解锁什么）**：组件 `python.exec_json` 的连接器采样（5 端子，签名与 C5 相同，**不能复用 C5 的采样**——D-016 按签名登记，但两者签名一致时以先采到的那张为准，本项只补 `verified_at` 与候选 VI）。
- **新建 VI 名称**：`sample_python_exec_json.vi`
- **具体操作**：**照 `docs\G2_SAMPLING_WORKSHEET_zh.md` §3.6**；若 C5 已采到同签名，本项可只保留「登记一条 `python.exec_json`」——先看 §5 可砍清单
- **保存路径**：`gen\templates\sample_python_exec_json.vi`
- **登记命令**（可直接复制）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py add --vi gen\templates\sample_python_exec_json.vi --id python.exec_json --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py lookup --id python.exec_json
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id python.exec_json
```

- **若失败的判定**：同 C5。若 C5 与 C6 签名完全一致而 `samples.py lookup` 对 C6 仍报 `none`，说明签名比对本该命中却未命中 → 贴 `--json` 输出回来，**不要手改 samples.json**
- **依赖**：`D11`、`S1`、`S2`；**依据**：`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.6（`:393-464`）；**需 LabVIEW 在场**：是

### 9. `S1` — wire_string_in.vi（P1，采集 4 分钟 + 下游装配 0 分钟）

- **目的（解锁什么）**：证据项 ①：String 控件 → 调用块 String 输入端子（单线）。`subvi_gen.py:312-328` 的线端点只碰过数值/布尔，String 线从没被程序化建过；没有这条样本，`python.exec_capture` 的 `command line` 没法接。
- **新建 VI 名称**：`wire_string_in.vi`
- **具体操作**：新建 VI；FP 1 个字符串输入控件（名 `in_str`）+ 1 个显示控件（名 `out_str`）；BD 放一个调用节点（Functions»Select a VI… 选 `vi.lib\Platform\system.llb\System Exec.vi`），把 `in_str` 连到 `command line` 输入端子、`standard output` 连到 `out_str`；连接器不用分配
- **保存路径**：`gen\templates\wire_string_in.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\extract\wire_string_in | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\wire_string_in.vi -m gen\extract\wire_string_in\wire_string_in.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py   # 若该 VI 内有调用节点，块自动进索引
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\wire_string_in.vi --json
```

- **若失败的判定**：① 保存时 `0x2` → 记错误码并停（说明 String 线本身不被 LabVIEW 接受，要改路线）；② `vi_ir` 读回 `subvi_refs` 为空 → 调用节点没建成，重做；③ `degradations` 含 `type_unresolved` → 类型没解析出来，贴 JSON 回来
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §4（`:105-122`）；**需 LabVIEW 在场**：是

### 10. `S2` — wire_string_out.vi（P1，采集 4 分钟 + 下游装配 0 分钟）

- **目的（解锁什么）**：证据项 ②：String 输出端子 → String 指示器（单线）。与 S1 成对，缺一条就不能断言「String 双向线都能建」。
- **新建 VI 名称**：`wire_string_out.vi`
- **具体操作**：新建 VI；FP 1 个字符串显示控件（名 `out_str`）；BD 放 `System Exec.vi` 调用节点，把 `standard output` 连到 `out_str`；其余端子悬空（这本身就是 §3 要证的「悬空合法」）
- **保存路径**：`gen\templates\wire_string_out.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\extract\wire_string_out | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\wire_string_out.vi -m gen\extract\wire_string_out\wire_string_out.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py   # 若该 VI 内有调用节点，块自动进索引
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\wire_string_out.vi --json
```

- **若失败的判定**：同 S1；额外：若悬空 10 个端子导致保存 `0x2`，则「悬空合法」不成立，记下是哪几个端子被迫接线，回贴
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §4（`:105-122`）；**需 LabVIEW 在场**：是

### 11. `S3` — wire_string_branch.vi（P1，采集 5 分钟 + 下游装配 0 分钟）

- **目的（解锁什么）**：证据项 ③：同一条 String 线带分支（一个输出接两个指示器）→ 验「一信号多端点」是否只在 F64 上成立（M5 机制）。
- **新建 VI 名称**：`wire_string_branch.vi`
- **具体操作**：新建 VI；FP 2 个字符串显示控件（`out_a`/`out_b`）；BD 放 `System Exec.vi`，把 `standard output` 用**分支线**同时接到两个显示控件（先连 `out_a`，再从线上拖一条到 `out_b`）
- **保存路径**：`gen\templates\wire_string_branch.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\extract\wire_string_branch | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\wire_string_branch.vi -m gen\extract\wire_string_branch\wire_string_branch.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py   # 若该 VI 内有调用节点，块自动进索引
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\wire_string_branch.vi --json
```

- **若失败的判定**：若 LabVIEW 拒绝把分支线接在 String 上（或保存 `0x2`）→ 记「String 分支不成立」，这会把 M5 分支机制的适用范围收窄到数值/布尔
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §4 第 3 条（`:122`）；**需 LabVIEW 在场**：是

### 12. `D6` — donor_6term.vi（P1，采集 4 分钟 + 下游装配 12 分钟）

- **目的（解锁什么）**：补 **6 端子 donor**：`net.tcp_send_recv`（6 端子组件）与 `Easy VISA Write.vi`（6 端子 callee）都落在缺口上。
- **新建 VI 名称**：`donor_6term.vi`
- **具体操作**：新建 VI；BD 只放一个调用节点：`vi.lib\Instr\_easyvisa.llb\Easy VISA Write.vi`（实测 6 端子）；不连线；保存
- **保存路径**：`gen\scan\refs\donor_6term.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\scan\refs\donor_6term | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\scan\refs\donor_6term.vi -m gen\scan\refs\donor_6term\donor_6term.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 6
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 6
```

- **若失败的判定**：同 D11；额外：Easy VISA 系列若是 private scope 放不上 BD → 换 `vi.lib\Platform\system.llb` 里任一 6 端子 VI（用 `tools\vilib_audit.py --scan <dir>` 找 `terms=6`）
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）；**需 LabVIEW 在场**：是

### 13. `D7` — donor_7term.vi（P1，采集 4 分钟 + 下游装配 12 分钟）

- **目的（解锁什么）**：补 **7 端子 donor**：`visa.read` 的 callee `Easy VISA Read.vi` 实测 7 端子。
- **新建 VI 名称**：`donor_7term.vi`
- **具体操作**：新建 VI；BD 只放一个调用节点：`vi.lib\Instr\_easyvisa.llb\Easy VISA Read.vi`（实测 7 端子）；不连线；保存
- **保存路径**：`gen\scan\refs\donor_7term.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\scan\refs\donor_7term | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\scan\refs\donor_7term.vi -m gen\scan\refs\donor_7term\donor_7term.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 7
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 7
```

- **若失败的判定**：同 D11
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）；**需 LabVIEW 在场**：是

### 14. `D11` — donor_11term.vi（P1，采集 5 分钟 + 下游装配 30 分钟）

- **目的（解锁什么）**：补 **11 端子 donor**：`subvi_gen.py:214-216` 要求 donor 端子数 = callee 端子数，System Exec 是 11 端子，现在直接失败（`VERDICT=NO_DONOR`）。这是 `python.exec_capture`/`exec_json` 的唯一硬阻断。**注意**：S1/S2/S3 里有 System Exec 调用节点，提取进 `gen\extract` 后 `donor_index` 可能已收录 11 端子块 —— 先做 S1–S3 再跑审计，若已 `VERDICT=DONOR_AVAILABLE` 则本项可跳过（省 5 分钟）。
- **新建 VI 名称**：`donor_11term.vi`
- **具体操作**：新建 VI（FP 可空）；BD 只放**一个**调用节点：Functions»Select a VI… 选 `vi.lib\Platform\system.llb\System Exec.vi`（自动带 11 个端子）；**不要连线、不要放常量/循环/局部变量**；保存后关闭（此 VI 只做 donor，不参与运行）
- **保存路径**：`gen\scan\refs\donor_11term.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\scan\refs\donor_11term | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\scan\refs\donor_11term.vi -m gen\scan\refs\donor_11term\donor_11term.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 11
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 11
```

- **若失败的判定**：① `VERDICT=NO_DONOR` 仍在 → 提取目录不在 `gen/scan/refs` 下或 `readRSRC` 没跑成功；② `VERDICT=NO_PARAMIDX`/`param_ok=0` → 块内 paramIdx 不连续，**不要手改 XML**，重建 donor；③ 审计输出 `ACCEPT` 但 `arity` 不是 11 → 选错 VI
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §1/§2（`:43-84`）、`donor_index.json` `by_term_count`；**需 LabVIEW 在场**：是

### 15. `D9` — donor_9term.vi（P1，采集 4 分钟 + 下游装配 15 分钟）

- **目的（解锁什么）**：补 **9 端子 donor**：`visa.query` 的 callee `Easy VISA Write & Read.vi` 实测 9 端子。
- **新建 VI 名称**：`donor_9term.vi`
- **具体操作**：新建 VI；BD 只放一个调用节点：`vi.lib\Instr\_easyvisa.llb\Easy VISA Write & Read.vi`（实测 9 端子）；不连线；保存
- **保存路径**：`gen\scan\refs\donor_9term.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\scan\refs\donor_9term | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\scan\refs\donor_9term.vi -m gen\scan\refs\donor_9term\donor_9term.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 9
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 9
```

- **若失败的判定**：同 D11
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）；**需 LabVIEW 在场**：是

### 16. `D2` — donor_2term.vi（P1，采集 3 分钟 + 下游装配 8 分钟）

- **目的（解锁什么）**：补 **2 端子 donor**（最低价值）：registry 里没有任何组件需要 2 端子 callee，只有 `visa.close`（无 VI，`NEEDS_NEW_PRIM`）将来可能需要。**默认砍掉**。
- **新建 VI 名称**：`donor_2term.vi`
- **具体操作**：新建 VI；BD 只放一个调用节点：`vi.lib\Platform\3dgraph.llb\Convert OLE Color.vi`（实测 2 端子）；不连线；保存
- **保存路径**：`gen\scan\refs\donor_2term.vi`
- **登记命令**（可直接复制）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
New-Item -ItemType Directory -Force -Path gen\scan\refs\donor_2term | Out-Null
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i gen\scan\refs\donor_2term.vi -m gen\scan\refs\donor_2term\donor_2term.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 2
```

- **验证命令**：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity 2
```

- **若失败的判定**：同 D11；若 `_easyvisa` 里有 2 端子 VI 更合适（`vilib_audit --scan` 找 `terms=2`），优先用业务相关的那个
- **依赖**：无；**依据**：`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）；**需 LabVIEW 在场**：是

## 3 依赖与建议执行顺序

| 项 | 依赖 | 说明 |
|----|------|------|
| `C5` | `D11`、`S1`、`S2` | 依赖只表示「装配时需要」，采集本身可任意顺序 |
| `C6` | `D11`、`S1`、`S2` | 依赖只表示「装配时需要」，采集本身可任意顺序 |

推荐批次（每批可独立中断）：

1. **G2 六步 + S1**（8–12 分钟，`tools\g2_gate.py`）；
2. **P0 最小集**：`Z1` → `E1` → `C1` → `C2` → `C3`（约 42 分钟）；
3. **P0 余项**：`C4` → `C5` → `C6`；
4. **P1**：String 三条（`S1`–`S3`）→ donor 四件（`D6`/`D7`/`D9`/`D11`）→ `D2` 默认不做。

## 4 统一登记与验收（每项做完立刻跑，别攒到最后）

**先看这里：采完可一条命令登记全部**（wave-29，D-025；扫 `gen\templates\sample_*.vi`、按签名自动对组件、多匹配报 AMBIGUOUS 要求 `--map`、不猜）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\sample_register.py scan --from gen\templates
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\sample_register.py scan --from gen\templates --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0 --apply

# FP 控件采样（Z1）走另一条通道（D-018）
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\fp_samples.py add-all --vi gen\templates\fp_control_zoo.vi
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\fp_samples.py validate
```

**单项手工登记**（等价；AMBIGUOUS 时用 `--map` 显式指定。D-016 唯一事实来源是 `components\samples.json`）：
**组件采样登记**（D-016，唯一事实来源是 `components\samples.json`）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py add --vi <采样 VI> --id <组件 id> --verified-at 2026-10-23T10:00:00+08:00 --host-version 25.1f0
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py lookup --id <组件 id>   # 期望 status=exact
```

**donor 登记**（先提取，再重建索引，再审计）：

```powershell
$env:PYTHONPATH = "D:\labviewAI\lib\pylabview"
& gen\tmp\.venv\Scripts\python.exe -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -x -i <donor VI> -m gen\scan\refs\<name>\<name>.xml
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py --require-arity <N>   # 期望 VERDICT=DONOR_AVAILABLE
```

**收尾总验收**（全部做完后，离线跑）：

```powershell
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\samples.py validate          # 期望覆盖 P0 6/6
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\subvi_nt_term_audit.py        # 期望 DONOR_ARITIES 含 6,7,9,11
& gen\tmp\.venv\Scripts\python.exe -X utf8 tools\gui_collection_plan.py --check # 期望 rc=0
```

## 5 可砍清单（时间不够时从这里砍）

| id | 为什么可砍 |
|----|------------|
| `D2` | 不解锁任何现有组件（纯补齐全集） |

- `Z1`（控件工厂）**不可砍**：它排第一不是因为便宜，是因为 `NEEDS_FP_CONTROL_SAMPLE` 卡住 6 类端子，砍掉它等于把 `visa.*`/`python.exec_*` 全部推迟一整轮；
- `C6` 与 `C5` 签名相同：若 `C5` 已让 `samples.py lookup --id python.exec_capture` 变 `exact`，`C6` 只需补登记（省约 12 分钟），除非要独立的多态调用链样本；
- `S3`（String 分支）可推迟到 M5 分支机制那轮，不影响 `python.exec_*` 装配；
- `D11`（11 端子 donor）**可能不必单独建**：S1/S2/S3 里就有 System Exec 调用节点，提取后先跑 `tools\subvi_nt_term_audit.py --require-arity 11`，已 `DONOR_AVAILABLE` 就跳过（省 5 分钟）；
- `D7`/`D9`（VISA Read/Query donor）只在做 P1 `visa.*` 时需要，A 轴可先走 TCP 直连。

## 6 与 Lead 判断的差异（数据说话）

1. **「4 端子 donor 价值最高」在 donor 口径不成立**：4 端子 donor **已存在**（`gen\scan\refs\squares` uid=247，`SUBVI_GEN_NTERM_AUDIT.md` §1），不需要采。它的价值在**组件采样**口径成立：`C2`/`C3`/`C4` 三张 4 端子采样 VI 同时解锁 3 个 P0 组件，并且是 4→N 端子装配的最小增量载体（§2 最小可验证增量）。
2. **「11 端子 donor 最低」在采集口径不成立、在装配口径成立**：建一张 11 端子 donor 只要 4–5 分钟（放一个 `System Exec.vi` 调用节点即可，不用接线）；真正昂贵的是它的**装配**（11 条线 + String 常量 + 输出解析，约 30 分钟）。本工单用「有效分」把下游装配成本计入，`D11` 因此排到 P1 靠后，与你的直觉一致；纯采集分会让它排到 P1 第一。
3. **新增：`Z1`（控件工厂）应当是 P0 第 1 位（本工单已排）**。你转述的实测 `NEEDS_FP_CONTROL_SAMPLE(build)` 比 connector 采样更底层：`gen/extract/skeleton/skl_FPHb.xml` 只有 3 个 NumFloat64 控件，任何非数值端子的 callee 都装配不了。一颗 16 对象的 zoo VI（10 分钟）一次性解开 String/Path/ErrorCluster/Boolean/Array 五族，有效分 0.6，是全表最高。**但要说清它不解锁布局**：`call_plan` 的 `UNSUPPORTED_LAYOUT(build)` 说明现有 call-site 骨架只支持「1 输出」或「1 输出+2 输入」，System Exec（11 端子、多进多出）即使类型齐了也装不上，那是代码层工作。所以**不要承诺「采了 zoo 就能装 System Exec」**。
4. **String 三条不是纯 P1**：它们是 `C5`/`C6` 装配的**前置**（`depends_on` 已标注），但**不阻塞采样**——采样 VI 的 BD 是空的，不需要任何 String 线。所以它们可以安心排在 G2 之后、装配之前。

## 7 证据索引

- donor 库存与缺口：`gen/scan/refs/donor_index.json`（`donor_index/v1`）、`docs/review/SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）
- `subvi_gen` 硬约束：`gen/scripts/subvi_gen.py:214-216`（端子数必须相等）、`:244-263`（每端子一槽）、`:312-328`（线端点写死 3 条）
- String/error 待验证项：`docs/review/SUBVI_GEN_NTERM_AUDIT.md` §3（`:86-104`）、§4（`:105-122`）
- 采样登记 schema：`components/samples.json`、`tools/samples.py`（`labview-samples/v1`）
- G2 前置与判据：`docs/G2_RUNBOOK_zh.md`（`:43-80`）、`docs/G2_DAY_CHECKLIST_zh.md`（`:43-71`）
- 已测 callee 端子数：`docs/review/VILIB_AUDIT_result.md`、`docs/review/COMP_BD_GAP_result.md`（`_easyvisa.llb` 8 个 VI 实测 4/5/6/7/9/14 端子）

