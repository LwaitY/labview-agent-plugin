# 采样登记：把 GUI 里的真实连接器事实写进 `components/samples.json`

> 适用：你已经在 LabVIEW GUI 里手工做了一个**带连接器**的临时 VI，现在要让它成为
> `components/registry.json` 里某个组件的"连接器事实来源"（D-016）。纯文件操作，
> 不需要跑 VI、不需要 COM。

## 为什么需要它（D-014 / D-016）

- `registry.connector` 只表示**容量/布局意图**（例如 `"4x2x2x4"`），**不是**连接器事实。
- 真实 `(Pattern, conId)` 与端子顺序只能从 GUI 里成对复制得到，**禁止按端子数推断**
  （反例：3 端子有 `(0x10,4802)` 与 `(0x19,4803)` 两种；1 槽 `(0x0,4800)`；12 槽
  `(0x78,4815)`；4 端子 `(0x28,4805)`）。
- 所以：GUI 造 VI → 用 `tools/samples.py add` 把事实登记进 `samples.json` →
  `comp_fab` 只在**有同签名采样**时才允许离线造该组件。

## 文件格式 `labview-samples/v1`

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

| 字段 | 含义 | 谁写 |
|---|---|---|
| `signature` | **唯一规范串**：每端子 `kind:dir` 排序后拼接（`input`/`output`） | `add` 自动生成 |
| `pattern` / `conId` | 连接器 Pattern 与 conPane ID（`connector.con_id`），GUI 复制所得 | `add` 自动读取 |
| `con_num` / `term_order` | 槽位号与实际端子名（对齐用，不参与匹配） | `add` 自动读取 |
| `sample_vi` | 采样 VI 路径（仓库相对或绝对，禁止中文/空格） | `add --vi` |
| `source` | 来源标注；合成样本固定 `synthetic:not G2-verified` | `add --source` |
| `verified_at` | 真机确认时间；合成样本必须 `null` | `add --verified-at` |
| `lv_version` | **采样 VI 自身**版本（如 `25.0.0`）；binary layout 跟它走 | `add` 自动读取 |
| `host_lv_version` | 采样时**宿主**版本（如 `25.1f0`），只影响保存行为；可 `null` | `add --host-version` |

> 为什么分两列：G2 是在 25.1f0 宿主里打开 23/25 旧样本，混记会误导 D-016 的
> "同一图案可复用"判断。`donor_index.json` 与门禁使用**同一个** `signature` 串。

## G2 当天三步

1. **造 VI（GUI，手工）**

   - 按 `gen/tmp/workorders/<id>.md` 的「控件清单表」在前面板放控件，按端子顺序
     拖连接器（4×2×2×4 是**容量**，实际槽位以采样 VI 为准）。
   - VI 名用 ASCII：`sample_<组件 id 下划线化>.vi`，存到 `components/vi/<category>/`，
     不要放中文路径。
   - **Ctrl+S 保存并关闭该 VI**（保持打开会让 `vi_ir` 读到半写状态，甚至让 COM 假死约 60s）。

2. **登记采样**

   ```bat
   python -X utf8 tools\samples.py add --vi "components\vi\util\sample_util_wait_ms.vi" ^
       --id util.wait_ms --verified-at "2026-10-23T10:00" --host-version "25.1f0"
   ```

   - `--verified-at` 只在你**真机确认过**该 VI 的端子/顺序时填；没确认就省略（保持 `null`）。
   - 若 VI 签名与组件期望不符 → rc=1 并打印差异明细，**不写入**。改控件/连接器后重来。
   - 若连接器一个端子都没分配（12 空槽模板）→ rc=2，不能用。

3. **验收并接线**

   ```bat
   python -X utf8 tools\samples.py lookup --id util.wait_ms     :: rc=0 且 gate_hint=SAMPLES_READY
   python -X utf8 tools\samples.py validate                     :: 剩余缺失清单（目标 rc=0）
   python -X utf8 tools\comp_fab.py probe --id util.wait_ms  :: 接线后应变为 offline_fabricable
   ```

   然后把 `verified=true` 与 `golden` 按 `docs\COMPONENT_AUTHORING_SOP.md` S5–S9 补齐，
   双门禁（D-010）才会放行 `place/emit`。

## 命令与退出码

| 命令 | 作用 | rc |
|---|---|---|
| `samples.py list [--json]` | 列出已登记采样 | 0 |
| `samples.py add --vi <VI> [--id C] [--source S] [--verified-at T] [--host-version V]` | 从 VI 提取连接器事实并登记（幂等） | 0 成功/幂等；1 签名不符；2 用法或文件错误 |
| `samples.py lookup --id C [--json]` | 该组件是否有采样：`exact`/`partial`/`none` + `gate_hint` | 0 exact 且已验证；1 否则；2 未知组件 |
| `samples.py validate [--json]` | 全量缺失清单（`missing_samples[]`，含期望签名与建议控件表） | 0 全齐；3 有缺失（正常待办状态）；2 文件不合法 |

公共参数：`--samples <path>`（默认 `components/samples.json`）、`--registry <path>`、`--json`。

## FP 控件采样登记（D-018，与连接器采样**分表**）

前面板对象（Timestamp / Error Cluster / I32 / String / Path / 数组等）的样本记在
`components/fp_samples.json`（schema `labview-fp-samples/v1`），由 `tools/fp_samples.py`
读写（零 COM）。它与 `samples.json`（连接器 Pattern/conId 事实）互不替代：
**登记了 FP 样本 ≠ 该组件可以造**，`comp_fab.build_gate()` 仍只认连接器采样 `verified`。

```powershell
$py = "gen\tmp\.venv\Scripts\python.exe"
# 采样 VI 里必须真的有这个控件（add-all 会用 vi_ir 实校验，不一致 rc=3）
# 一次登记整颗 VI 的所有对象：控件→input、指示器→output；非规范 kind 打印 SKIP 跳过
& $py -X utf8 tools\fp_samples.py add-all --vi gen\templates\sample_z1_fp_control_zoo.vi --source gui
# 单条补登记 / 过滤
& $py -X utf8 tools\fp_samples.py add --vi gen\templates\sample_z1_fp_control_zoo.vi `
    --kind Timestamp --direction input --control-name 时间戳 --source gui
& $py -X utf8 tools\fp_samples.py lookup --kind Timestamp --direction input
& $py -X utf8 tools\fp_samples.py validate      # 逐条回打开 VI 复核；rc=3 表示有 missing_file/mismatch
& $py -X utf8 tools\fp_samples.py list --json
```

- `add-all` 输出 `FP_SAMPLES_ADD_ALL=OK vi=… created=N updated=N skipped_noncanonical=N`；
  `--kind` / `--direction` 可只登记子集，`--dry-run` 先看会写什么；无任何可登记对象时 rc=1（不写盘）。
- `source` ∈ `gui`（GUI 新采样）/ `extract`（从提取件登记）；`verified_at` 只在 G2 真机确认后填。
- 同一个 (kind, direction, control_name, sample_vi) 重复 `add`/`add-all` 是**幂等**（`UPDATED`，条数不变）。
- `--dry-run` 只校验并打印，不写文件；`--fp-samples <path>` 可指向副本做实验。
- 数组 kind 写 `Array<元素>`（如 `Array<NumFloat64>`），禁止 `DBL`/`Bool` 旁支写法。
- `tools\comp_fab.py matrix --json` 的 `fp_sample.registered[]` 就是本表的命中项；
  `origin:"registry"` 表示来自登记表、否则来自提取件兜底。

## 红线

- 不许手改 `verified_at` 或伪造 `pattern/conId`；宁可 `null` 报 `needs_gui_sample`。
- 不许把 `Test-SubVI-Add.vi`（2 端子、12 槽部分分配）当 3/4/5 端子组件的采样。
- 采样 VI 路径不要含中文/空格（工具会跳过并计数）；不要放 `gen\tmp\`（会被清理）。
- `samples.json` 是**设备无关事实**，已入库（D-016：体积小、可复用）；`gen/tmp` 下的产物不要提交。

## 一条命令登记全部（wave-29，D-025）

采样 VI 都按 `gen\templates\sample_*.vi` 命名保存后：

```bat
python -X utf8 tools\sample_register.py scan --from gen\templates
python -X utf8 tools\sample_register.py scan --from gen\templates --verified-at 2026-10-25T15:00:00+08:00 --host-version 25.1f0 --apply
```

- 第一行是 **dry-run**：只读 VI、算签名、报告"每个采样 VI 对应哪个组件"，不写盘。
- 判定：`REGISTER`（唯一匹配，可写）/ `AMBIGUOUS`（多组件同签名 → 用 `--map` 指定，不猜）/
  `UNMATCHED`（无组件同签名 → 检查端子类型/方向/个数）/ `ALREADY_REGISTERED`（幂等）/
  `NO_CONNECTOR` / `PARSE_ERROR`。
- 产物：`gen\tmp\sample_session\SAMPLING_SESSION.md`（人读）+ `plan.json`（机器读）。
- 单条登记仍可用 `tools\samples.py add --vi ... --id ...`（唯一规范）；本工具只做批量 + 自动对 id。
- **登记 ≠ 可造**：不改 registry 的 `verified`，组件 VI 仍要人确认（D-010/D-020）。
