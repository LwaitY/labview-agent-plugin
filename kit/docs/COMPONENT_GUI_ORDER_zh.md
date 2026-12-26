# 组件 VI 的 GUI 工单（照着做，一条组件一个文件）

> 来源：`components/registry.json`（组件定义）+ `components/donor_map.json`（现成 vi.lib VI 映射）。
> 背景：文件级自动造前面板在真机上崩溃（fpsane 0x1A7102DF，见 D-054），因此前面板改走 GUI。
> 共 19 个组件：**10 个有 donor（照抄即可）**、9 个无 donor。

## 通用规则

1. **控件名逐字一致**：登记器按名字+方向+类型比对签名，改一个字就对不上。
2. **保留连接器**：从 donor 另存时不要重设连接器（R12：连接器不能文件级新建）。
3. 产物只放 `components/vi/`，不要动 `gen/` 与 `vi.lib`。
4. 登记不等于可用：`build_gate()` 还要 `golden` 与 `verified`（D-010 / D-018 不放宽）。

## 一、有 donor：照抄现成 vi.lib VI（推荐先做这批）

### file.write_text

- 目标文件：`components/vi/file/file_write_text.vi`
- 端子数：5；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Utility\file.llb\Write Characters To File.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Utility\file.llb\Write Characters To File.vi`
2. 另存为 `components/vi/file/file_write_text.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id file.write_text`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `convert eol? (no:F)` | 输入 | Bool |
| 2 | `new file path (Not A Path if cancelled)` | 输出 | Path |
| 3 | `append to file? (new file:F)` | 输入 | Bool |
| 4 | `character string` | 输入 | String |
| 5 | `file path (dialog if empty)` | 输入 | Path |

### file.read_text

- 目标文件：`components/vi/file/file_read_text.vi`
- 端子数：8；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Utility\file.llb\Read Characters From File.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Utility\file.llb\Read Characters From File.vi`
2. 另存为 `components/vi/file/file_read_text.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id file.read_text`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `file path (dialog if empty)` | 输入 | Path |
| 2 | `number of characters (all:-1)` | 输入 | I32 |
| 3 | `start of read offset (chars.:0)` | 输入 | I32 |
| 4 | `convert eol? (no:F)` | 输入 | Bool |
| 5 | `new file path (NotAPath if cancelled)` | 输出 | Path |
| 6 | `character string` | 输出 | String |
| 7 | `EOF?` | 输出 | Bool |
| 8 | `mark after read (chars.)` | 输出 | I32 |

### python.exec_capture

- 目标文件：`components/vi/python/python_exec_capture.vi`
- 端子数：11；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Platform\system.llb\System Exec.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Platform\system.llb\System Exec.vi`
2. 另存为 `components/vi/python/python_exec_capture.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id python.exec_capture`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `error out` | 输出 | Error Cluster |
| 2 | `return code` | 输出 | I32 |
| 3 | `standard error` | 输出 | String |
| 4 | `standard output` | 输出 | String |
| 5 | `expected output size (4096)` | 输入 | U32 |
| 6 | `run minimized? (F)` | 输入 | Bool |
| 7 | `wait until completion? (T)` | 输入 | Bool |
| 8 | `error in (no error)` | 输入 | Error Cluster |
| 9 | `working directory` | 输入 | Path |
| 10 | `standard input` | 输入 | String |
| 11 | `command line` | 输入 | String |

### python.exec_json

- 目标文件：`components/vi/python/python_exec_json.vi`
- 端子数：11；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Platform\system.llb\System Exec.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Platform\system.llb\System Exec.vi`
2. 另存为 `components/vi/python/python_exec_json.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id python.exec_json`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `error out` | 输出 | Error Cluster |
| 2 | `return code` | 输出 | I32 |
| 3 | `standard error` | 输出 | String |
| 4 | `standard output` | 输出 | String |
| 5 | `expected output size (4096)` | 输入 | U32 |
| 6 | `run minimized? (F)` | 输入 | Bool |
| 7 | `wait until completion? (T)` | 输入 | Bool |
| 8 | `error in (no error)` | 输入 | Error Cluster |
| 9 | `working directory` | 输入 | Path |
| 10 | `standard input` | 输入 | String |
| 11 | `command line` | 输入 | String |

### visa.open

- 目标文件：`components/vi/visa/visa_open.vi`
- 端子数：4；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Instr\_easyvisa.llb\Easy VISA Open.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Instr\_easyvisa.llb\Easy VISA Open.vi`
2. 另存为 `components/vi/visa/visa_open.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id visa.open`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `error out` | 输出 | Error Cluster |
| 2 | `VISA refnum` | 输出 | VISA Refnum |
| 3 | `error in (no error)` | 输入 | Error Cluster |
| 4 | `resource name` | 输入 | VISA Refnum |

### visa.write

- 目标文件：`components/vi/visa/visa_write.vi`
- 端子数：6；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Instr\_easyvisa.llb\Easy VISA Write.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Instr\_easyvisa.llb\Easy VISA Write.vi`
2. 另存为 `components/vi/visa/visa_write.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id visa.write`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `error out` | 输出 | Error Cluster |
| 2 | `write return count` | 输出 | U32 |
| 3 | `error in (no error)` | 输入 | Error Cluster |
| 4 | `timeout (10sec)` | 输入 | U32 |
| 5 | `write buffer ("*IDN?")` | 输入 | String |
| 6 | `resource name` | 输入 | VISA Refnum |

### visa.read

- 目标文件：`components/vi/visa/visa_read.vi`
- 端子数：7；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Instr\_easyvisa.llb\Easy VISA Read.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Instr\_easyvisa.llb\Easy VISA Read.vi`
2. 另存为 `components/vi/visa/visa_read.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id visa.read`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `error out` | 输出 | Error Cluster |
| 2 | `return count` | 输出 | U32 |
| 3 | `read buffer` | 输出 | String |
| 4 | `error in (no error)` | 输入 | Error Cluster |
| 5 | `timeout (10sec)` | 输入 | U32 |
| 6 | `bytes to read (1024)` | 输入 | U32 |
| 7 | `resource name` | 输入 | VISA Refnum |

### visa.query

- 目标文件：`components/vi/visa/visa_query.vi`
- 端子数：9；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Instr\_easyvisa.llb\Easy VISA Write & Read.vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Instr\_easyvisa.llb\Easy VISA Write & Read.vi`
2. 另存为 `components/vi/visa/visa_query.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id visa.query`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `error out` | 输出 | Error Cluster |
| 2 | `read return count` | 输出 | U32 |
| 3 | `write return count` | 输出 | U32 |
| 4 | `read buffer` | 输出 | String |
| 5 | `bytes to read (1024)` | 输入 | U32 |
| 6 | `error in (no error)` | 输入 | Error Cluster |
| 7 | `timeout (10sec)` | 输入 | U32 |
| 8 | `write buffer ("*IDN?")` | 输入 | String |
| 9 | `resource name` | 输入 | VISA Refnum |

### file.write_csv

- 目标文件：`components/vi/file/file_write_csv.vi`
- 端子数：10；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Utility\file.llb\Write Delimited Spreadsheet (DBL).vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Utility\file.llb\Write Delimited Spreadsheet (DBL).vi`
2. 另存为 `components/vi/file/file_write_csv.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id file.write_csv`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `file path (dialog if empty)` | 输入 | Path |
| 2 | `format (%.3f)` | 输入 | String |
| 3 | `new file path (Not A Path if cancelled)` | 输出 | Path |
| 4 | `2D data` | 输入 | Dbl Array |
| 5 | `1D data` | 输入 | Dbl Array |
| 6 | `append to file? (new file:F)` | 输入 | Bool |
| 7 | `error in (no error)` | 输入 | Error Cluster |
| 8 | `transpose? (no:F)` | 输入 | Bool |
| 9 | `delimiter (\t)` | 输入 | String |
| 10 | `error out` | 输出 | Error Cluster |

### file.read_csv

- 目标文件：`components/vi/file/file_read_csv.vi`
- 端子数：14；连接器：`4x2x2x4`
- donor（现成 vi.lib VI）：`vi.lib\Utility\file.llb\Read Delimited Spreadsheet (DBL).vi`

步骤：
1. 在 LabVIEW 里打开 `<LabVIEW 根>\vi.lib\Utility\file.llb\Read Delimited Spreadsheet (DBL).vi`
2. 另存为 `components/vi/file/file_read_csv.vi`（**保留前面板与连接器**，不要改控件名）
3. 回来跑：`python -X utf8 tools/comp_register.py --id file.read_csv`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `file path (dialog if empty)` | 输入 | Path |
| 2 | `format (%.3f)` | 输入 | String |
| 3 | `new file path (Not A Path if cancelled)` | 输出 | Path |
| 4 | `number of rows (all:-1)` | 输入 | I32 |
| 5 | `all rows` | 输出 | Dbl Array |
| 6 | `start of read offset (chars.:0)` | 输入 | I32 |
| 7 | `first row` | 输出 | Dbl Array |
| 8 | `max characters/row (no limit:0)` | 输入 | I32 |
| 9 | `mark after read (chars.)` | 输出 | I32 |
| 10 | `error in (no error)` | 输入 | Error Cluster |
| 11 | `transpose? (F)` | 输入 | Bool |
| 12 | `delimiter (\t)` | 输入 | String |
| 13 | `EOF?` | 输出 | Bool |
| 14 | `error out` | 输出 | Error Cluster |

## 二、无 donor：需要自建（或先跳过）

### util.wait_ms

- 目标文件：`components/vi/util/util_wait_ms.vi`
- 端子数：3；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/util/util_wait_ms.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id util.wait_ms`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `ms` | 输入 | I32 |
| 2 | `error in` | 输入 | Error Cluster |
| 3 | `error out` | 输出 | Error Cluster |

### util.elapsed_ms

- 目标文件：`components/vi/util/util_elapsed_ms.vi`
- 端子数：4；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/util/util_elapsed_ms.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id util.elapsed_ms`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `t0` | 输入 | Timestamp |
| 2 | `elapsed_ms` | 输出 | I32 |
| 3 | `error in` | 输入 | Error Cluster |
| 4 | `error out` | 输出 | Error Cluster |

### visa.close

- 目标文件：`components/vi/visa/visa_close.vi`
- 端子数：3；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/visa/visa_close.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id visa.close`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `session` | 输入 | VISA Refnum |
| 2 | `error in` | 输入 | Error Cluster |
| 3 | `error out` | 输出 | Error Cluster |

### net.tcp_send_recv

- 目标文件：`components/vi/net/net_tcp_send_recv.vi`
- 端子数：6；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/net/net_tcp_send_recv.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id net.tcp_send_recv`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `host` | 输入 | String |
| 2 | `port` | 输入 | U16 |
| 3 | `payload` | 输入 | String |
| 4 | `response` | 输出 | String |
| 5 | `error in` | 输入 | Error Cluster |
| 6 | `error out` | 输出 | Error Cluster |

### visa.measure

- 目标文件：`components/vi/visa/visa_measure.vi`
- 端子数：6；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/visa/visa_measure.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id visa.measure`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `session` | 输入 | VISA Refnum |
| 2 | `count` | 输入 | I32 |
| 3 | `interval_ms` | 输入 | I32 |
| 4 | `samples` | 输出 | Dbl Array |
| 5 | `error in` | 输入 | Error Cluster |
| 6 | `error out` | 输出 | Error Cluster |

### parse.float_list

- 目标文件：`components/vi/net/parse_float_list.vi`
- 端子数：5；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/net/parse_float_list.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id parse.float_list`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `text` | 输入 | String |
| 2 | `delimiter` | 输入 | String |
| 3 | `values` | 输出 | Dbl Array |
| 4 | `error in` | 输入 | Error Cluster |
| 5 | `error out` | 输出 | Error Cluster |

### stats.mean

- 目标文件：`components/vi/util/stats_mean.vi`
- 端子数：4；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/util/stats_mean.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id stats.mean`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `values` | 输入 | Dbl Array |
| 2 | `mean` | 输出 | DBL |
| 3 | `error in` | 输入 | Error Cluster |
| 4 | `error out` | 输出 | Error Cluster |

### assert.compare

- 目标文件：`components/vi/util/assert_compare.vi`
- 端子数：6；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/util/assert_compare.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id assert.compare`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `actual` | 输入 | DBL |
| 2 | `expected` | 输入 | DBL |
| 3 | `tolerance` | 输入 | DBL |
| 4 | `pass` | 输出 | Bool |
| 5 | `error in` | 输入 | Error Cluster |
| 6 | `error out` | 输出 | Error Cluster |

### string.compare

- 目标文件：`components/vi/util/string_compare.vi`
- 端子数：6；连接器：`4x2x2x4`
- donor：**无**（需要自建或改走别路，见 D-054）

步骤（自建最小 VI）：
1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）
2. 另存为 `components/vi/util/string_compare.vi`
3. 回来跑：`python -X utf8 tools/comp_register.py --id string.compare`

| # | 端子名（逐字一致） | 方向 | 类型 |
|---|---|---|---|
| 1 | `text` | 输入 | String |
| 2 | `expected` | 输入 | String |
| 3 | `case_sensitive` | 输入 | Bool |
| 4 | `equal` | 输出 | Bool |
| 5 | `error in` | 输入 | Error Cluster |
| 6 | `error out` | 输出 | Error Cluster |

## 三、做完之后

```powershell
python -X utf8 tools/comp_register.py --all          # 扫描 components/vi/ 登记全部
python -X utf8 tools/samples.py validate            # 看连接器证据
python -X utf8 gen\scripts\components.py list        # 看门禁状态
```
