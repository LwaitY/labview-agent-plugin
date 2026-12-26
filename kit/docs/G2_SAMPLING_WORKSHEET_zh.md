# G2 采样工单（6 张采样 VI，照着点）

> 本文件由 `tools\sampling_worksheet.py`**自动生成**（`sampling_worksheet/v1`），请勿手改；
> 改生成器或 registry 后重跑：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\sampling_worksheet.py`。
> 数据源：`components\registry.json`（sha256 `e6a297825dc2`）+ `tools\comp_fab.py`。

## 0 这份工单解决什么问题

`comp_fab.py probe --p0` 当前 6/6 都是 `needs_gui_sample`，根因两条：

1. **没有同"端子类型 + 方向"组合的 GUI 采样连接器**——D-014 已证 `Pattern/conId` 不是端子数的函数，不能按端子数推断；
2. **前面板对象不能离线新建**——`Timestamp` 输入、`Error Cluster` 输出两个方向在全仓提取件里零样本（D-016 决定 `util.elapsed_ms` 不降级）。

本工单 = 在真机 LabVIEW 里建 **6 张采样 VI**（只要前面板控件 + 连接器，BD 可以为空），
每张一页，照表格点即可。采样完成后 `comp_fab.py build --p0` 就能离线造出候选 VI（仍是 `verified=false`，行为逻辑留 G2 后续填）。

**与 `tools\workorder.py` 的分工**：`workorder.py` 产的是**产品组件**（`components\vi\<category>\<id>.vi`，要真功能、要过 L1–L4 门禁）；本工单产的是**采样模板**（`gen\templates\sample_<id>.vi`，只要 FP + 连接器），用途是给 `comp_fab` 补"同签名连接器"知识，**不是**交付组件。两者不要混。

**红线（D-014）**：不要用脚本改 XML 造连接器（已证 LabVIEW 打开即无法保存）；不要按端子数猜图案；本工单只做手工采样，不做任何文件级补丁。

## 1 通用规则（6 张都适用）

1. 控件/指示器的 **Label 必须与表格"控件名"列逐字符一致**（含空格，如 `error in`）——`comp_fab` 直接拿 donor 的 FP 标签当端子名，差一个字符就得返工。
2. 标签只用 ASCII 字母/数字/空格/下划线/连字符；**禁止中文、全角字符、`#`、`%`、`.`**。
3. 同页不要有重名控件：LabVIEW 会自动加 ` 2` 后缀，端子名就错了；发现后删除重建。
4. 方向：**输入 → 输入控件（Control）**，**输出 → 显示控件（Indicator）**。
5. 类型照表格"前面板对象"列建：`I32` 用 Numeric(I32)，`Timestamp` 用 Timestamp Control，`Error Cluster` **用标准 Error In / Error Out，不要手搓簇**（可从 `gen\scan\refs\case1` 复制 `错误` 控件再改方向/改名）。
6. BD 可以为空；**不要**放循环/逻辑/局部变量/未连线控件，不要引入任何数据填充段。
7. 连接器图案选"能容纳 N 个端子的**最小图案**"；`5` 端子在本仓**没有采样先例**，**不要**假设它与 3/4 端子同构，选好后把实际 `(Pattern, conId)` 填进"记录"片段。
8. 端子分配顺序 = 表格 slot 顺序（连接器格子按左上→右下编号）；**逐个格子点一下、再点对应控件**，全部为实心才算分配完。
9. 保存到 `gen\templates\sample_<id>.vi`；**保存后不改名、不移动**（`probe` 按此路径找证据）。
10. 每建好一张**立刻**跑"第 4 步 3 条命令"，不要攒到最后；失败按 §5 排错，不要硬造。

## 2 状态总表（建好一张勾一行）

| # | 组件 id | 采样 VI | 端子数 | 难度 | 状态 |
|---|---|---|---|---|---|
| 1 | `util.wait_ms` | `sample_util_wait_ms.vi` | 3 | ★☆☆ | 待采样 |
| 2 | `file.write_text` | `sample_file_write_text.vi` | 5 | ★★★ | 待采样 |
| 3 | `file.read_text` | `sample_file_read_text.vi` | 8 | ★☆☆ | 待采样 |
| 4 | `util.elapsed_ms` | `sample_util_elapsed_ms.vi` | 4 | ★★☆ | 待采样 |
| 5 | `python.exec_capture` | `sample_python_exec_capture.vi` | 11 | ★☆☆ | 待采样 |
| 6 | `python.exec_json` | `sample_python_exec_json.vi` | 11 | ★☆☆ | 待采样 |

状态取值（手写勾选即可）：`待采样` → `已保存·待提取` → `已提取·待 probe` → `probe 绿·待 build` → `候选已出·待 G2 验证`。

## 3 采样页（6 张）

---

### 3.1 `sample_util_wait_ms.vi` — 组件 `util.wait_ms`（3 端子，★☆☆）

| 项 | 值 |
|---|---|
| 组件 id | `util.wait_ms` |
| 中文名 | 等待毫秒 |
| 采样 VI | `gen\templates\sample_util_wait_ms.vi` |
| 端子数 | 3 |
| registry 容量声明 | `4x2x2x4`（**只是容量意图，不是图案事实**，D-016） |
| 目标签名 | `NumInt32/input, ErrorCluster/input, ErrorCluster/output` |

**第 1 步：前面板摆控件**（行序 = 连接器端子序）

| slot | 控件名（= 端子名，一字不差） | 方向 | registry 类型 | LV 类型 | 前面板对象 | 摆放 |
|---|---|---|---|---|---|---|
| 0 | `ms` | 输入 | I32 | NumInt32 | 数值输入控件（I32，Numeric Control） | 左侧第 1 个（从左到右） |
| 1 | `error in` | 输入 | Error Cluster | ErrorCluster | 错误输入簇（Error In，Cluster of Boolean+NumInt32+String） | 最右列上格（`error out` 上方） |
| 2 | `error out` | 输出 | Error Cluster | ErrorCluster | 错误输出簇（Error Out 指示器，Cluster） | 最右列下格（`error in` 下方） |

**第 2 步：连连接器**

- BD 右上角连接器窗格图标 → 右键 → 选图案：能容纳 **3 个端子**的最小标准图案。
- 按上表 slot 顺序 `0 → 2`：先点连接器图案里的格子，再点前面板对应控件。
- 全部格子变实心后再保存；有格子空着就会被 `probe` 判成 `NO_COMBO_SAMPLE`。

**第 3 步：保存**

- 保存为 `gen\templates\sample_util_wait_ms.vi`；**不要改名、不要移出 `gen\templates\`**。

**第 4 步：保存后 3 条命令**（全部离线，不碰 COM）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\sample_util_wait_ms.vi -m gen\extract\sample_util_wait_ms\sample_util_wait_ms.xml
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id util.wait_ms
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --id util.wait_ms
```

期望输出关键字：

1. 提取：`gen\extract\sample_util_wait_ms\` 下出现 `sample_util_wait_ms.xml`、`sample_util_wait_ms_FPHb.xml` 等文件，**无 `Traceback`**。
2. `probe`：`COMP_FAB_STATUS=offline_fabricable`，并打出一行 `COMBO_SOURCE=gen/extract/sample_util_wait_ms pattern=0x?? conId=????`。
3. `build`：`COMP_FAB=1/1 BUILT` + 每个 `SELFCHECK ... ok=True`。

**验收断言**（5 条全过才算这张完成）

- [ ] `vi_ir` 读回 `terminal_count` == 3（命令：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\sample_util_wait_ms.vi --json`）
- [ ] 端子序与表格一致：`connector.terminals[].name` 依次为 `ms`、`error in`、`error out`
- [ ] 方向一致：`ms`=input、`error in`=input、`error out`=output
- [ ] `comp_fab.py probe --id util.wait_ms` → `offline_fabricable`（无 `[NO_COMBO_SAMPLE]`、
      `[NO_FP_SAMPLE]`）
- [ ] `comp_fab.py build --id util.wait_ms` → `CANDIDATE=util.wait_ms`，且 `components\candidates\util.wait_ms\candidate.json` 里 `verified=false`、`needs="G2"`

**记录**（G2 结束时把实际值填进 `components\samples.json`，schema 见 D-016；这是唯一事实来源）

```json
{
  "signature": [["NumInt32", "input"], ["ErrorCluster", "input"], ["ErrorCluster", "output"]],
  "pattern": "<实际图案，如 0x10>",
  "conId": "<实际数字>",
  "sample_vi": "gen/templates/sample_util_wait_ms.vi",
  "source": "G2 <日期> LabVIEW 2025 手工采样",
  "verified_at": "<ISO 日期>"
}
```

---

### 3.2 `sample_file_write_text.vi` — 组件 `file.write_text`（5 端子，★★★）

| 项 | 值 |
|---|---|
| 组件 id | `file.write_text` |
| 中文名 | 写文本文件（自动建目录） |
| 采样 VI | `gen\templates\sample_file_write_text.vi` |
| 端子数 | 5 |
| registry 容量声明 | `4x2x2x4`（**只是容量意图，不是图案事实**，D-016） |
| 目标签名 | `Boolean/input, Path/output, Boolean/input, String/input, Path/input` |

**第 1 步：前面板摆控件**（行序 = 连接器端子序）

| slot | 控件名（= 端子名，一字不差） | 方向 | registry 类型 | LV 类型 | 前面板对象 | 摆放 |
|---|---|---|---|---|---|---|
| 0 | `convert eol? (no:F)` | 输入 | Bool | Boolean | Bool input | 左侧第 1 个（从左到右） |
| 1 | `new file path (Not A Path if cancelled)` | 输出 | Path | Path | 路径显示控件（Path Indicator） | 左侧第 2 个（从左到右） |
| 2 | `append to file? (new file:F)` | 输入 | Bool | Boolean | Bool input | 左侧第 3 个（从左到右） |
| 3 | `character string` | 输入 | String | String | 字符串输入控件（String Control） | 左侧第 4 个（从左到右） |
| 4 | `file path (dialog if empty)` | 输入 | Path | Path | 路径输入控件（Path Control） | 左侧第 5 个（从左到右） |

**第 2 步：连连接器**

- BD 右上角连接器窗格图标 → 右键 → 选图案：能容纳 **5 个端子**的最小标准图案。
- 按上表 slot 顺序 `0 → 4`：先点连接器图案里的格子，再点前面板对应控件。
- 全部格子变实心后再保存；有格子空着就会被 `probe` 判成 `NO_COMBO_SAMPLE`。

> **5 端子注意**：本仓还没有 5 端子采样先例（D-014：不能按端子数推断图案）。选 LabVIEW 里实际可用的图案，连完后把 `(Pattern, conId)` 抄进本节"记录"——这两个值以后就是 5 端子组件的唯一事实来源。

**第 3 步：保存**

- 保存为 `gen\templates\sample_file_write_text.vi`；**不要改名、不要移出 `gen\templates\`**。

**第 4 步：保存后 3 条命令**（全部离线，不碰 COM）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\sample_file_write_text.vi -m gen\extract\sample_file_write_text\sample_file_write_text.xml
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id file.write_text
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --id file.write_text
```

期望输出关键字：

1. 提取：`gen\extract\sample_file_write_text\` 下出现 `sample_file_write_text.xml`、`sample_file_write_text_FPHb.xml` 等文件，**无 `Traceback`**。
2. `probe`：`COMP_FAB_STATUS=offline_fabricable`，并打出一行 `COMBO_SOURCE=gen/extract/sample_file_write_text pattern=0x?? conId=????`。
3. `build`：`COMP_FAB=1/1 BUILT` + 每个 `SELFCHECK ... ok=True`。

**验收断言**（5 条全过才算这张完成）

- [ ] `vi_ir` 读回 `terminal_count` == 5（命令：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\sample_file_write_text.vi --json`）
- [ ] 端子序与表格一致：`connector.terminals[].name` 依次为 `convert eol? (no:F)`、`new file path (Not A Path if cancelled)`、`append to file? (new file:F)`、`character string`、`file path (dialog if empty)`
- [ ] 方向一致：`convert eol? (no:F)`=input、`new file path (Not A Path if cancelled)`=output、`append to file? (new file:F)`=input、`character string`=input、`file path (dialog if empty)`=input
- [ ] `comp_fab.py probe --id file.write_text` → `offline_fabricable`（无 `[NO_COMBO_SAMPLE]`、
      `[NO_FP_SAMPLE]`）
- [ ] `comp_fab.py build --id file.write_text` → `CANDIDATE=file.write_text`，且 `components\candidates\file.write_text\candidate.json` 里 `verified=false`、`needs="G2"`

**记录**（G2 结束时把实际值填进 `components\samples.json`，schema 见 D-016；这是唯一事实来源）

```json
{
  "signature": [["Boolean", "input"], ["Path", "output"], ["Boolean", "input"], ["String", "input"], ["Path", "input"]],
  "pattern": "<实际图案，如 0x10>",
  "conId": "<实际数字>",
  "sample_vi": "gen/templates/sample_file_write_text.vi",
  "source": "G2 <日期> LabVIEW 2025 手工采样",
  "verified_at": "<ISO 日期>"
}
```

---

### 3.3 `sample_file_read_text.vi` — 组件 `file.read_text`（8 端子，★☆☆）

| 项 | 值 |
|---|---|
| 组件 id | `file.read_text` |
| 中文名 | 读文本文件 |
| 采样 VI | `gen\templates\sample_file_read_text.vi` |
| 端子数 | 8 |
| registry 容量声明 | `4x2x2x4`（**只是容量意图，不是图案事实**，D-016） |
| 目标签名 | `Path/input, NumInt32/input, NumInt32/input, Boolean/input, Path/output, String/output, Boolean/output, NumInt32/output` |

**第 1 步：前面板摆控件**（行序 = 连接器端子序）

| slot | 控件名（= 端子名，一字不差） | 方向 | registry 类型 | LV 类型 | 前面板对象 | 摆放 |
|---|---|---|---|---|---|---|
| 0 | `file path (dialog if empty)` | 输入 | Path | Path | 路径输入控件（Path Control） | 左侧第 1 个（从左到右） |
| 1 | `number of characters (all:-1)` | 输入 | I32 | NumInt32 | 数值输入控件（I32，Numeric Control） | 左侧第 2 个（从左到右） |
| 2 | `start of read offset (chars.:0)` | 输入 | I32 | NumInt32 | 数值输入控件（I32，Numeric Control） | 左侧第 3 个（从左到右） |
| 3 | `convert eol? (no:F)` | 输入 | Bool | Boolean | Bool input | 左侧第 4 个（从左到右） |
| 4 | `new file path (NotAPath if cancelled)` | 输出 | Path | Path | 路径显示控件（Path Indicator） | 左侧第 5 个（从左到右） |
| 5 | `character string` | 输出 | String | String | 字符串显示控件（String Indicator） | 左侧第 6 个（从左到右） |
| 6 | `EOF?` | 输出 | Bool | Boolean | Bool output | 左侧第 7 个（从左到右） |
| 7 | `mark after read (chars.)` | 输出 | I32 | NumInt32 | 数值显示控件（I32，Numeric Indicator） | 左侧第 8 个（从左到右） |

**第 2 步：连连接器**

- BD 右上角连接器窗格图标 → 右键 → 选图案：能容纳 **8 个端子**的最小标准图案。
- 按上表 slot 顺序 `0 → 7`：先点连接器图案里的格子，再点前面板对应控件。
- 全部格子变实心后再保存；有格子空着就会被 `probe` 判成 `NO_COMBO_SAMPLE`。

**第 3 步：保存**

- 保存为 `gen\templates\sample_file_read_text.vi`；**不要改名、不要移出 `gen\templates\`**。

**第 4 步：保存后 3 条命令**（全部离线，不碰 COM）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\sample_file_read_text.vi -m gen\extract\sample_file_read_text\sample_file_read_text.xml
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id file.read_text
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --id file.read_text
```

期望输出关键字：

1. 提取：`gen\extract\sample_file_read_text\` 下出现 `sample_file_read_text.xml`、`sample_file_read_text_FPHb.xml` 等文件，**无 `Traceback`**。
2. `probe`：`COMP_FAB_STATUS=offline_fabricable`，并打出一行 `COMBO_SOURCE=gen/extract/sample_file_read_text pattern=0x?? conId=????`。
3. `build`：`COMP_FAB=1/1 BUILT` + 每个 `SELFCHECK ... ok=True`。

**验收断言**（5 条全过才算这张完成）

- [ ] `vi_ir` 读回 `terminal_count` == 8（命令：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\sample_file_read_text.vi --json`）
- [ ] 端子序与表格一致：`connector.terminals[].name` 依次为 `file path (dialog if empty)`、`number of characters (all:-1)`、`start of read offset (chars.:0)`、`convert eol? (no:F)`、`new file path (NotAPath if cancelled)`、`character string`、`EOF?`、`mark after read (chars.)`
- [ ] 方向一致：`file path (dialog if empty)`=input、`number of characters (all:-1)`=input、`start of read offset (chars.:0)`=input、`convert eol? (no:F)`=input、`new file path (NotAPath if cancelled)`=output、`character string`=output、`EOF?`=output、`mark after read (chars.)`=output
- [ ] `comp_fab.py probe --id file.read_text` → `offline_fabricable`（无 `[NO_COMBO_SAMPLE]`、
      `[NO_FP_SAMPLE]`）
- [ ] `comp_fab.py build --id file.read_text` → `CANDIDATE=file.read_text`，且 `components\candidates\file.read_text\candidate.json` 里 `verified=false`、`needs="G2"`

**记录**（G2 结束时把实际值填进 `components\samples.json`，schema 见 D-016；这是唯一事实来源）

```json
{
  "signature": [["Path", "input"], ["NumInt32", "input"], ["NumInt32", "input"], ["Boolean", "input"], ["Path", "output"], ["String", "output"], ["Boolean", "output"], ["NumInt32", "output"]],
  "pattern": "<实际图案，如 0x10>",
  "conId": "<实际数字>",
  "sample_vi": "gen/templates/sample_file_read_text.vi",
  "source": "G2 <日期> LabVIEW 2025 手工采样",
  "verified_at": "<ISO 日期>"
}
```

---

### 3.4 `sample_util_elapsed_ms.vi` — 组件 `util.elapsed_ms`（4 端子，★★☆）

| 项 | 值 |
|---|---|
| 组件 id | `util.elapsed_ms` |
| 中文名 | 计算耗时（毫秒） |
| 采样 VI | `gen\templates\sample_util_elapsed_ms.vi` |
| 端子数 | 4 |
| registry 容量声明 | `4x2x2x4`（**只是容量意图，不是图案事实**，D-016） |
| 目标签名 | `Timestamp/input, NumInt32/output, ErrorCluster/input, ErrorCluster/output` |

**第 1 步：前面板摆控件**（行序 = 连接器端子序）

| slot | 控件名（= 端子名，一字不差） | 方向 | registry 类型 | LV 类型 | 前面板对象 | 摆放 |
|---|---|---|---|---|---|---|
| 0 | `t0` | 输入 | Timestamp | Timestamp | 时间戳输入控件（Timestamp Control） | 左侧第 1 个（从左到右） |
| 1 | `elapsed_ms` | 输出 | I32 | NumInt32 | 数值显示控件（I32，Numeric Indicator） | 左侧第 2 个（从左到右） |
| 2 | `error in` | 输入 | Error Cluster | ErrorCluster | 错误输入簇（Error In，Cluster of Boolean+NumInt32+String） | 最右列上格（`error out` 上方） |
| 3 | `error out` | 输出 | Error Cluster | ErrorCluster | 错误输出簇（Error Out 指示器，Cluster） | 最右列下格（`error in` 下方） |

**第 2 步：连连接器**

- BD 右上角连接器窗格图标 → 右键 → 选图案：能容纳 **4 个端子**的最小标准图案。
- 按上表 slot 顺序 `0 → 3`：先点连接器图案里的格子，再点前面板对应控件。
- 全部格子变实心后再保存；有格子空着就会被 `probe` 判成 `NO_COMBO_SAMPLE`。

**第 3 步：保存**

- 保存为 `gen\templates\sample_util_elapsed_ms.vi`；**不要改名、不要移出 `gen\templates\`**。

**第 4 步：保存后 3 条命令**（全部离线，不碰 COM）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\sample_util_elapsed_ms.vi -m gen\extract\sample_util_elapsed_ms\sample_util_elapsed_ms.xml
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id util.elapsed_ms
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --id util.elapsed_ms
```

期望输出关键字：

1. 提取：`gen\extract\sample_util_elapsed_ms\` 下出现 `sample_util_elapsed_ms.xml`、`sample_util_elapsed_ms_FPHb.xml` 等文件，**无 `Traceback`**。
2. `probe`：`COMP_FAB_STATUS=offline_fabricable`，并打出一行 `COMBO_SOURCE=gen/extract/sample_util_elapsed_ms pattern=0x?? conId=????`。
3. `build`：`COMP_FAB=1/1 BUILT` + 每个 `SELFCHECK ... ok=True`。

**验收断言**（5 条全过才算这张完成）

- [ ] `vi_ir` 读回 `terminal_count` == 4（命令：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\sample_util_elapsed_ms.vi --json`）
- [ ] 端子序与表格一致：`connector.terminals[].name` 依次为 `t0`、`elapsed_ms`、`error in`、`error out`
- [ ] 方向一致：`t0`=input、`elapsed_ms`=output、`error in`=input、`error out`=output
- [ ] `comp_fab.py probe --id util.elapsed_ms` → `offline_fabricable`（无 `[NO_COMBO_SAMPLE]`、
      `[NO_FP_SAMPLE]`）
- [ ] `comp_fab.py build --id util.elapsed_ms` → `CANDIDATE=util.elapsed_ms`，且 `components\candidates\util.elapsed_ms\candidate.json` 里 `verified=false`、`needs="G2"`

**记录**（G2 结束时把实际值填进 `components\samples.json`，schema 见 D-016；这是唯一事实来源）

```json
{
  "signature": [["Timestamp", "input"], ["NumInt32", "output"], ["ErrorCluster", "input"], ["ErrorCluster", "output"]],
  "pattern": "<实际图案，如 0x10>",
  "conId": "<实际数字>",
  "sample_vi": "gen/templates/sample_util_elapsed_ms.vi",
  "source": "G2 <日期> LabVIEW 2025 手工采样",
  "verified_at": "<ISO 日期>"
}
```

---

### 3.5 `sample_python_exec_capture.vi` — 组件 `python.exec_capture`（11 端子，★☆☆）

| 项 | 值 |
|---|---|
| 组件 id | `python.exec_capture` |
| 中文名 | System Exec 执行命令并捕获 stdout |
| 采样 VI | `gen\templates\sample_python_exec_capture.vi` |
| 端子数 | 11 |
| registry 容量声明 | `4x2x2x4`（**只是容量意图，不是图案事实**，D-016） |
| 目标签名 | `ErrorCluster/output, NumInt32/output, String/output, String/output, NumUInt32/input, Boolean/input, Boolean/input, ErrorCluster/input, Path/input, String/input, String/input` |

**第 1 步：前面板摆控件**（行序 = 连接器端子序）

| slot | 控件名（= 端子名，一字不差） | 方向 | registry 类型 | LV 类型 | 前面板对象 | 摆放 |
|---|---|---|---|---|---|---|
| 0 | `error out` | 输出 | Error Cluster | ErrorCluster | 错误输出簇（Error Out 指示器，Cluster） | 最右列下格（`error in` 下方） |
| 1 | `return code` | 输出 | I32 | NumInt32 | 数值显示控件（I32，Numeric Indicator） | 左侧第 1 个（从左到右） |
| 2 | `standard error` | 输出 | String | String | 字符串显示控件（String Indicator） | 左侧第 2 个（从左到右） |
| 3 | `standard output` | 输出 | String | String | 字符串显示控件（String Indicator） | 左侧第 3 个（从左到右） |
| 4 | `expected output size (4096)` | 输入 | U32 | NumUInt32 | U32 input | 左侧第 4 个（从左到右） |
| 5 | `run minimized? (F)` | 输入 | Bool | Boolean | Bool input | 左侧第 5 个（从左到右） |
| 6 | `wait until completion? (T)` | 输入 | Bool | Boolean | Bool input | 左侧第 6 个（从左到右） |
| 7 | `error in (no error)` | 输入 | Error Cluster | ErrorCluster | 错误输入簇（Error In，Cluster of Boolean+NumInt32+String） | 最右列上格（`error out` 上方） |
| 8 | `working directory` | 输入 | Path | Path | 路径输入控件（Path Control） | 左侧第 7 个（从左到右） |
| 9 | `standard input` | 输入 | String | String | 字符串输入控件（String Control） | 左侧第 8 个（从左到右） |
| 10 | `command line` | 输入 | String | String | 字符串输入控件（String Control） | 左侧第 9 个（从左到右） |

**第 2 步：连连接器**

- BD 右上角连接器窗格图标 → 右键 → 选图案：能容纳 **11 个端子**的最小标准图案。
- 按上表 slot 顺序 `0 → 10`：先点连接器图案里的格子，再点前面板对应控件。
- 全部格子变实心后再保存；有格子空着就会被 `probe` 判成 `NO_COMBO_SAMPLE`。

**第 3 步：保存**

- 保存为 `gen\templates\sample_python_exec_capture.vi`；**不要改名、不要移出 `gen\templates\`**。

**第 4 步：保存后 3 条命令**（全部离线，不碰 COM）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\sample_python_exec_capture.vi -m gen\extract\sample_python_exec_capture\sample_python_exec_capture.xml
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id python.exec_capture
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --id python.exec_capture
```

期望输出关键字：

1. 提取：`gen\extract\sample_python_exec_capture\` 下出现 `sample_python_exec_capture.xml`、`sample_python_exec_capture_FPHb.xml` 等文件，**无 `Traceback`**。
2. `probe`：`COMP_FAB_STATUS=offline_fabricable`，并打出一行 `COMBO_SOURCE=gen/extract/sample_python_exec_capture pattern=0x?? conId=????`。
3. `build`：`COMP_FAB=1/1 BUILT` + 每个 `SELFCHECK ... ok=True`。

**验收断言**（5 条全过才算这张完成）

- [ ] `vi_ir` 读回 `terminal_count` == 11（命令：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\sample_python_exec_capture.vi --json`）
- [ ] 端子序与表格一致：`connector.terminals[].name` 依次为 `error out`、`return code`、`standard error`、`standard output`、`expected output size (4096)`、`run minimized? (F)`、`wait until completion? (T)`、`error in (no error)`、`working directory`、`standard input`、`command line`
- [ ] 方向一致：`error out`=output、`return code`=output、`standard error`=output、`standard output`=output、`expected output size (4096)`=input、`run minimized? (F)`=input、`wait until completion? (T)`=input、`error in (no error)`=input、`working directory`=input、`standard input`=input、`command line`=input
- [ ] `comp_fab.py probe --id python.exec_capture` → `offline_fabricable`（无 `[NO_COMBO_SAMPLE]`、
      `[NO_FP_SAMPLE]`）
- [ ] `comp_fab.py build --id python.exec_capture` → `CANDIDATE=python.exec_capture`，且 `components\candidates\python.exec_capture\candidate.json` 里 `verified=false`、`needs="G2"`

**记录**（G2 结束时把实际值填进 `components\samples.json`，schema 见 D-016；这是唯一事实来源）

```json
{
  "signature": [["ErrorCluster", "output"], ["NumInt32", "output"], ["String", "output"], ["String", "output"], ["NumUInt32", "input"], ["Boolean", "input"], ["Boolean", "input"], ["ErrorCluster", "input"], ["Path", "input"], ["String", "input"], ["String", "input"]],
  "pattern": "<实际图案，如 0x10>",
  "conId": "<实际数字>",
  "sample_vi": "gen/templates/sample_python_exec_capture.vi",
  "source": "G2 <日期> LabVIEW 2025 手工采样",
  "verified_at": "<ISO 日期>"
}
```

---

### 3.6 `sample_python_exec_json.vi` — 组件 `python.exec_json`（11 端子，★☆☆）

| 项 | 值 |
|---|---|
| 组件 id | `python.exec_json` |
| 中文名 | 执行命令并把 stdout 解析为 JSON |
| 采样 VI | `gen\templates\sample_python_exec_json.vi` |
| 端子数 | 11 |
| registry 容量声明 | `4x2x2x4`（**只是容量意图，不是图案事实**，D-016） |
| 目标签名 | `ErrorCluster/output, NumInt32/output, String/output, String/output, NumUInt32/input, Boolean/input, Boolean/input, ErrorCluster/input, Path/input, String/input, String/input` |

**第 1 步：前面板摆控件**（行序 = 连接器端子序）

| slot | 控件名（= 端子名，一字不差） | 方向 | registry 类型 | LV 类型 | 前面板对象 | 摆放 |
|---|---|---|---|---|---|---|
| 0 | `error out` | 输出 | Error Cluster | ErrorCluster | 错误输出簇（Error Out 指示器，Cluster） | 最右列下格（`error in` 下方） |
| 1 | `return code` | 输出 | I32 | NumInt32 | 数值显示控件（I32，Numeric Indicator） | 左侧第 1 个（从左到右） |
| 2 | `standard error` | 输出 | String | String | 字符串显示控件（String Indicator） | 左侧第 2 个（从左到右） |
| 3 | `standard output` | 输出 | String | String | 字符串显示控件（String Indicator） | 左侧第 3 个（从左到右） |
| 4 | `expected output size (4096)` | 输入 | U32 | NumUInt32 | U32 input | 左侧第 4 个（从左到右） |
| 5 | `run minimized? (F)` | 输入 | Bool | Boolean | Bool input | 左侧第 5 个（从左到右） |
| 6 | `wait until completion? (T)` | 输入 | Bool | Boolean | Bool input | 左侧第 6 个（从左到右） |
| 7 | `error in (no error)` | 输入 | Error Cluster | ErrorCluster | 错误输入簇（Error In，Cluster of Boolean+NumInt32+String） | 最右列上格（`error out` 上方） |
| 8 | `working directory` | 输入 | Path | Path | 路径输入控件（Path Control） | 左侧第 7 个（从左到右） |
| 9 | `standard input` | 输入 | String | String | 字符串输入控件（String Control） | 左侧第 8 个（从左到右） |
| 10 | `command line` | 输入 | String | String | 字符串输入控件（String Control） | 左侧第 9 个（从左到右） |

**第 2 步：连连接器**

- BD 右上角连接器窗格图标 → 右键 → 选图案：能容纳 **11 个端子**的最小标准图案。
- 按上表 slot 顺序 `0 → 10`：先点连接器图案里的格子，再点前面板对应控件。
- 全部格子变实心后再保存；有格子空着就会被 `probe` 判成 `NO_COMBO_SAMPLE`。

> **与 `python.exec_capture` 的关系**：两者签名完全相同（类型+方向），但第 2 槽端子名不同（`json` vs `stdout`）。**推荐单独建这一张**：共享 `exec_capture` 的采样也能让 `probe` 变绿，但候选件标签会错，后续还得维护别名，成本更高。

**第 3 步：保存**

- 保存为 `gen\templates\sample_python_exec_json.vi`；**不要改名、不要移出 `gen\templates\`**。

**第 4 步：保存后 3 条命令**（全部离线，不碰 COM）

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 lib\pylabview\pylabview\readRSRC.py -x -i gen\templates\sample_python_exec_json.vi -m gen\extract\sample_python_exec_json\sample_python_exec_json.xml
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --id python.exec_json
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --id python.exec_json
```

期望输出关键字：

1. 提取：`gen\extract\sample_python_exec_json\` 下出现 `sample_python_exec_json.xml`、`sample_python_exec_json_FPHb.xml` 等文件，**无 `Traceback`**。
2. `probe`：`COMP_FAB_STATUS=offline_fabricable`，并打出一行 `COMBO_SOURCE=gen/extract/sample_python_exec_json pattern=0x?? conId=????`。
3. `build`：`COMP_FAB=1/1 BUILT` + 每个 `SELFCHECK ... ok=True`。

**验收断言**（5 条全过才算这张完成）

- [ ] `vi_ir` 读回 `terminal_count` == 11（命令：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\vi_ir.py gen\templates\sample_python_exec_json.vi --json`）
- [ ] 端子序与表格一致：`connector.terminals[].name` 依次为 `error out`、`return code`、`standard error`、`standard output`、`expected output size (4096)`、`run minimized? (F)`、`wait until completion? (T)`、`error in (no error)`、`working directory`、`standard input`、`command line`
- [ ] 方向一致：`error out`=output、`return code`=output、`standard error`=output、`standard output`=output、`expected output size (4096)`=input、`run minimized? (F)`=input、`wait until completion? (T)`=input、`error in (no error)`=input、`working directory`=input、`standard input`=input、`command line`=input
- [ ] `comp_fab.py probe --id python.exec_json` → `offline_fabricable`（无 `[NO_COMBO_SAMPLE]`、
      `[NO_FP_SAMPLE]`）
- [ ] `comp_fab.py build --id python.exec_json` → `CANDIDATE=python.exec_json`，且 `components\candidates\python.exec_json\candidate.json` 里 `verified=false`、`needs="G2"`

**记录**（G2 结束时把实际值填进 `components\samples.json`，schema 见 D-016；这是唯一事实来源）

```json
{
  "signature": [["ErrorCluster", "output"], ["NumInt32", "output"], ["String", "output"], ["String", "output"], ["NumUInt32", "input"], ["Boolean", "input"], ["Boolean", "input"], ["ErrorCluster", "input"], ["Path", "input"], ["String", "input"], ["String", "input"]],
  "pattern": "<实际图案，如 0x10>",
  "conId": "<实际数字>",
  "sample_vi": "gen/templates/sample_python_exec_json.vi",
  "source": "G2 <日期> LabVIEW 2025 手工采样",
  "verified_at": "<ISO 日期>"
}
```

---

## 4 全部采样完成后的收尾

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py probe --p0
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\comp_fab.py build --p0
```

- `probe --p0` 期望 **6/6 `offline_fabricable`**；
- `build --p0` 期望 **`COMP_FAB=6/6 BUILT`**，候选件在 `components\candidates\<id>\`；
- 候选件仍是 `status="candidate"`、`verified=false`：**行为逻辑、加载、运行、golden 都在 G2 后续**，别在这里标 verified；
- 把每张的 `(Pattern, conId)` + `signature` + `sample_vi` 登记进 `components\samples.json`；
- registry 的 `connector: "4x2x2x4"` **不用改**（D-016：它只是容量意图）。

## 5 排错表

| 现象 | 最可能原因 | 处理 |
|---|---|---|
| `vi_ir` 的 `terminal_count` 少/多 | 连接器没分配完，或有格子空着 | 重新逐格分配；空格子必须补 |
| `cons_total = 0` | 控件没连到连接器 | 按第 2 步重做，全部格子实心 |
| `probe` 仍 `[NO_COMBO_SAMPLE]` | 端子**类型或方向**与 registry 不符；或提取目录/主 XML 名不对 | 对照第 1 步表重做；用 `vi_ir <vi> --json` 看 terminals |
| `probe` 报 `[NO_FP_SAMPLE]` | 控件类型建错（如 I32 建成 DBL） | 按"前面板对象"列重建 |
| 控件名自动变 `xxx 2` | 同页重名 | 删除重复控件，按表格改名 |
| `extract` 报 `VITS` 警告 | 采样 VI 的 VITS 段解析回退 | 可忽略（只要提取目录文件齐） |
| `build` 报 donor 缺失 | 采样没进 `gen\extract\sample_<id>\`，或签名不同 | 重跑提取命令；看 probe 的 blockers |

## 6 附：`components\samples.json` 全集模板

采样完成后创建该文件（D-016 schema），内容为下面各页"记录"片段的数组：

```json
{
  "schema_version": 1,
  "samples": [
    <每张采样 VI 的记录片段，逗号分隔>
  ]
}
```

> 本工单只覆盖 **P0 的 6 个组件**；`visa.*` / `file.write_csv` / `net.tcp_send_recv` 的采样可复用同一套流程（把 registry 里对应组件按同样格式加页即可）。

