# SCPI / System Exec 参考（A 轴仪器、B 轴 Python 桥）

> 本文件把 `references\visa.md`（VISA 语法细节）与 `references\python-c.md`（四条语言桥对比）落到**本仓库的决策与组件契约**上。
> 决策来源：[DECISIONS.md](../../../DECISIONS.md) D-002（A 轴有真机）、D-003（B 轴 System Exec）、D-008（`timeout_ms` 并入 `visa.open`）。
> 标注：`[实测]`=本机已验证事实；`[待验证]`=没跑过，后面写归因；`[假设]`=推理。
> **本仓库 `docs\review\B_AXIS_result.md` 目前不存在**：B 轴尚无任何实测证据，全部走"设计 + 待验证"。

## 1. 先看决策（别在这里重新选型）

| 轴 | 决策 | 含义 |
|---|---|---|
| A 轴（仪器） | **D-002：按有真实仪器设计** | 主路径 VISA（`serial`/`USB-TMC`/`GPIB`/`TCPIP…SOCKET`）；无仪器时用 **TCP-SCPI 假仪器**兜底，不许拿"模拟"冒充"联调" |
| B 轴（语言） | **D-003：System Exec 调 Python** | 不装 32 位 Python、不走 Python Node、不走 gRPC；零安装、32/64 位不受限、stdout JSON 可静态校验 |
| 类型 | **D-007** | 组件 `verified` 是 **bool**（`true` 才允许被生成器使用），不是等级字符串 |
| 连接器 | **D-009** | registry 里 `connector:"4x2x2x4"` 是**占位**；G2 用 `tools\vi_ir.py` 读 CONP 回填 `pattern`/`conId`/端子表 |

## 2. A 轴：VISA 最小路径

### 2.1 前置事实（本机现状）

| 事实 | 值 | 证据 |
|---|---|---|
| LabVIEW 位数 | **32 位** 25.1f0 | `MASTER_PLAN_v2_zh.md:47` |
| `C:\Windows\System32\visa32.dll` | 存在，19712 B | `MASTER_PLAN_v2_zh.md:50` |
| `C:\Windows\SysWOW64\visa32.dll` | **缺失** ⇒ 32 位进程加载不到 VISA 运行时 | 同上 |
| `vi.lib\Instr\` | 有 `_visa.llb`/`serial.llb`/`_easyvisa.llb`/`_gpibsup.llb`（VI 库在，运行时缺） | 同上 |
| `docs\review\B_AXIS_result.md` | **不存在**（A 轴无实测报告） | `docs\review\` 目录清单 [实测] |

结论：**A1 现在开跑会失败**。先装 **32 位 NI-VISA 运行时**（同一安装包通常同时布 32/64 位；只装 64 位会留下 `System32` 有、`SysWOW64` 无这种半装状态）[假设]。

**装机核查（只读，不需要 LabVIEW 在场）**：
```powershell
Get-Item C:\Windows\System32\visa32.dll,C:\Windows\SysWOW64\visa32.dll -ErrorAction SilentlyContinue | Select FullName,Length
Test-Path "C:\Program Files (x86)\IVI Foundation\VISA"
Get-ChildItem "C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Instr\_visa.llb" -ErrorAction SilentlyContinue
```
判定：`SysWOW64\visa32.dll` 存在且字节数非 0 = 32 位运行时到位（最终以 LabVIEW 里 `VISA Open` 不报 `-1073807xxx 资源未找到/驱动未装` 为准 [待验证]）。

### 2.2 资源字符串（写进 `visa.open` 的 `resource` 端子）

| 类型 | 形式 | 例子 |
|---|---|---|
| 串口 | `ASRL<n>::INSTR` | `ASRL3::INSTR`（波特率/校验靠 `VISA Configure Serial Port`，不是资源串） |
| USB-TMC | `USB0::<VID>::<PID>::<SN>::INSTR` | `USB0::0x0699::0x0363::C000001::INSTR` |
| GPIB | `GPIB0::<addr>::INSTR` | `GPIB0::12::INSTR` |
| 网口 SCPI | `TCPIP0::<ip>::<port>::SOCKET` | `TCPIP0::127.0.0.1::5025::SOCKET` |

> `SOCKET` 模式必须自己处理终止符（`\n`）与 `<read count>`，不走 `*IDN?` 自动读；这也是 S1 假仪器要测的点 [待验证]。

### 2.3 组件契约（以 `components\registry.json` 为准，全部 `verified:false`）

| 组件 | 端子（in → out） | 备注 |
|---|---|---|
| `visa.open` | `resource`(String,必填)、`timeout_ms`(I32,可选) → `session`(VISA Refnum)、`error out` | **D-008**：`timeout_ms` 默认 2000，不单列 `visa.set_timeout` |
| `visa.query` | `session`、`command`(String) → `response`(String)、`error out` | query = write+read；SOCKET 模式下换行由组件补 [待验证] |
| `visa.write` | `session`、`data`(String) → `bytes_written`(I32) | 不发终止符时要自己拼 |
| `visa.read` | `session`、`count`(I32,可选) → `data`(String) | 终止符模式 vs 定长模式要区分 |
| `visa.close` | `session` → `error out` | 必须成对，错误路径也要走到 |

**最小 VI 结构**（GUI 手工搭，一次投入）：
`VISA Open → (Configure Serial Port? 仅串口) → VISA Write/Read 或 Query → VISA Close`，error cluster 从左串到右；输出做成指示器（`response`、`error out`）。
**不要试图字节级生成这些节点**：VISA 节点和 `propNode`/`polyIUse` 一样依赖 LabVIEW 编辑期绑定（`oMId` 族，见 `docs\REPORT.md` 的 T8 节），只能模板法（`labview-template-extract`）。

### 2.4 S1 假仪器（没有真机时的唯一合法验证）

- Python 侧 `scpi_server.py`（**待建**，放 `tools\` 还是 `gen\` 待定）监听 `127.0.0.1:5025`，实现 `*IDN?`（返回固定 IDN）、`MEAS:VOLT:DC?`（返回随机电压），每条响应 `\n` 结尾。
- VI 侧：`TCPIP0::127.0.0.1::5025::SOCKET` → `VISA Write("*IDN?\n")` → `VISA Read` → 比对。
- 通过标准：IDN 完全一致 + 连续 10 次读电压并落 CSV + 关连接后端口释放。
- 归因：**待 S1 spike**（`MASTER_PLAN_v2_zh.md:169-173`），执行人=能装 VISA 的机器（用户本人 G2 场次最省）。

## 3. B 轴：System Exec 契约（D-003）

### 3.1 VI 侧

- 节点：`System Exec.vi`（`vi.lib\Utility\` 下，**具体 llb 路径需在 GUI 里定位** [待验证]）。
- 输入：`command line`(String)、`working directory`(Path,可选)。
- 输出：`standard output`(String)、`standard error`(String)、`return code`(I32)。
- **VI 侧没有原生超时**：超时由 Python 进程自己保证（脚本内 watchdog）[假设，需实测确认 System Exec 是否阻塞到进程退出]。

### 3.2 Python 侧（唯一契约）

```powershell
& "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 <repo>\tools\pybridge_cli.py run --script <repo>\gen\tmp\demo_read_text.py --args "{\"path\":\"D:\\labviewAI\\gen\\tmp\\demo.txt\"}"
```

- 入口脚本：`tools\pybridge_cli.py`（子命令 `run` / `emit-cmd` / `selftest`），契约实现包在 `tools\pybridge\`（contract/runner/cmdline）。LabVIEW 侧要粘贴的命令行用 `emit-cmd` 生成。
- 早期设计稿里的 `run_json.py` 从未落地，已被上面这组文件取代（契约不变）。
- **stdout 只输出一行 JSON**：成功 `{"ok":true,"data":{...}}`；失败 `{"ok":false,"err":{"code":"...","msg":"...","exit":N}}`。
- **stderr 只放诊断**（VI 不解析）；任何 print 调试都去 stderr。
- 退出码：`0` 成功 / `2` 用法或参数错 / `3` 运行时错（文件不存在、仪器无响应）/ 其它=未知。
- 强制 `-X utf8`：否则 GBK 控制台下中文/符号会 `UnicodeEncodeError`（同类事故已在 `batch_run.py` 发生过，见 `docs\review\C_verification.md:28` [实测]）。

### 3.3 引用与编码的坑

| 坑 | 症状 | 做法 |
|---|---|---|
| 路径含空格 | 命令被截断/参数错位 | 整体用双引号包住；参数尽量走 `--args` 的 JSON 而不是多个位置参数 |
| 中文路径/中文输出 | VI 侧读到乱码或空 | Python 强制 `-X utf8`；VI 侧读取后按 UTF-8 解析 [待验证] |
| 反斜杠转义 | JSON 解析失败 | PS 里 `\\` 转义，或改用正斜杠 `<repo>/...`（Python 侧 `Path` 接受） |
| 输出多行 | VI 侧解析失败 | Python 侧保证单行；异常也别打 traceback 到 stdout（打到 stderr） |
| 长输出 | System Exec 缓冲/截断 | 只回必要字段；大数据写文件、回路径 |

### 3.4 判定标准（S2，`MASTER_PLAN_v2_zh.md:175-180`）

1. 能拿到正确结果（与直接在 PowerShell 里跑同一条命令一致）。
2. 超时可控（Python 侧 ≤ 设定秒数退出并给 `ok:false`）。
3. 错误可区分（用法错 / 文件不存在 / 子进程崩 / 超时 → 不同 `code`）。
三条全过才算 B1 可用；当前状态 **`[待验证]`**，本仓库没有任何一条 S2 实测记录。

## 4. 失败排查（先分类，再动手）

| 现象 | 最可能原因 | 下一步 |
|---|---|---|
| `VISA Open` 报"未找到/驱动未装" | 32 位 VISA 运行时缺失 | 查 `SysWOW64\visa32.dll`；装 32 位 NI-VISA |
| VISA 超时（`0xBFFF00xx` 族） | 资源串错/仪器没开/终止符不匹配 | 先用 MAX 或假仪器验证资源串；SOCKET 模式检查 `\n` |
| System Exec 返回码非 0、stdout 空 | 命令没找到 python / 参数错 | 先在 PowerShell 里原样跑；加 `-X utf8` |
| stdout 有内容但 VI 解析失败 | 多行 / BOM / GBK | 转单行 JSON；`-X utf8`；VI 侧 UTF-8 解码 |
| VI 里 `System Exec` 卡住很久 | 子进程不退出（等待 stdin/网络） | Python 侧加超时与 `sys.exit`；命令里显式给全部参数 |
| 调用 VISA 节点后 VI 变 broken | 字节级改过节点 | 回退，走模板法 |

## 5. `[待验证]` 归因表（本文件共 8 处独立断言）

| # | 待验证 | 谁来验 |
|---|---|---|
| 1 | 32 位 NI-VISA 装好后本机 VISA Open 能过 | 用户（G2 场次，装完顺手跑 S1） |
| 2 | SOCKET 模式 `\n` 终止符与 `VISA Read` 计数配合 | 同上 |
| 3 | `System Exec.vi` 的准确 llb 路径与端子名 | 用户（GUI 里放置后回报）；或组件制作时定 |
| 4 | System Exec 是否阻塞到子进程退出（超时行为） | 组件 L3 验证时测 |
| 5 | VI 侧 stdout 的编码（UTF-8 vs GBK） | 同上 |
| 6 | `visa.*` 组件 VI 的实际端子/方向与 registry 一致 | 组件制作后 `vi_ir.py` 回读（D-009） |
| 7 | `scpi_server.py` 的实现与端口释放 | S1 spike |
| 8 | 多仪器并发时的 session 生命周期 | 组件 L3 多用例 |

## 6. 证据索引

- `docs\DECISIONS.md`（D-002/D-003/D-007/D-008/D-009 原文）
- `docs\MASTER_PLAN_v2_zh.md:47-53`（环境矩阵）、`:169-186`（S1/S2/S3 spike 设计）
- `docs\skills\labview-interop\references\visa.md`（资源串语法、SCPI 最小集）
- `docs\skills\labview-interop\references\python-c.md`（四条桥对比、ctypes 示例）
- `components\registry.json`（`visa.*`/`python.*` 端子签名，均 `verified:false`）
- `docs\review\C_verification.md:28`（GBK 控制台编码事故）、`docs\review\IR_result.md`（连接器/类型上下文）
