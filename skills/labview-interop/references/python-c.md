# Python / C 语言桥方案

> 证据：`docs\MASTER_PLAN_v2_zh.md` §2（行45-56）、§4 B 系列（行79-118）、§7 S2/S3（行172-186）、§10 风险 R1。除"环境事实"外均为【待验证】。
> 决策结论（`MASTER_PLAN_v2_zh.md:68` 三路线选型）：**B1 System Exec 优先**；B2/B4 作为兜底；B5（.NET/ActiveX）暂不做。

## 1. 四条桥对比

| | B1 System Exec | B2 Python Node | B3 gRPC | B4'/B4 ctypes / CLFN |
|---|---|---|---|---|
| LabVIEW 侧 | 调 OS 进程 | 原生节点 | 原生节点 + 包 | 调 Python / 调 DLL |
| 位宽要求 | **无** | Python 必须与 LabVIEW 同宽（32 位） | 同宽 | DLL 必须 32 位 |
| 本机可行 | ✅ | ❌（本机 Python 全 64 位，`MASTER_PLAN_v2_zh.md:49`） | ❌（未装包） | ⚠️ 待验证 |
| 环境要求 | Python 在 PATH | `vi.lib\Python\` + 匹配解释器 | `ni-grpc`/VIPM 包 | ctypes 只依赖 Python |
| 数据交换 | stdout/JSON 或临时文件 | 原生类型 | 序列化 | 指针/字符串 |
| 延迟 | 高（进程启动 ~100ms+） | 低 | 中 | 低 |
| 调试难度 | 低（可单独跑 Python） | 中 | 高 | 高（崩溃无栈） |
| 推荐度 | ★★★★★ | ⭐ | ⭐⭐ | ★★★★（ctypes 桥） |

## 2. B1 System Exec 契约（【待验证】S2 首选）

设计原则：**Python 负责一切业务，LabVIEW 只做"发命令 / 收 JSON"**。

**Python 侧约定**（脚本放 `<repo>\tools\`，生成物放 `<repo>\gen\out\`）：
- 输入：命令行参数 或 一个 JSON 文件路径（更稳，避免引号地狱）。
- 输出：**stdout 只输出一行 JSON**，格式 `{"ok":true,"data":{...}}` 或 `{"ok":false,"err":"...","code":3}`；日志走 stderr。
- 退出码：0=成功，非 0=失败（LabVIEW 侧可两路判断）。
- 编码：**强制 UTF-8**（`sys.stdout.reconfigure(encoding='utf-8')`），否则中文在 GBK 控制台炸（同 `labview-verify` 的坑）。

**LabVIEW 侧**：`System Exec.vi`（`vi.lib\Utility\`）→ 拼接命令行 → 读 stdout 字符串 → 解析 JSON（`Unflatten From JSON`）→ 判 `ok` → 输出 `data`。
- 必须设超时；必须检查 exit code；错误串成 error cluster。
- 命令示例：`python <repo>\tools\calc.py --json <repo>\gen\out\in.json`
- 反面：不要用 `python -c "..."` 传含中文/引号的表达式（转义极难，最容易在这一步浪费一天）。

**通过标准（S2）**：能拿结果 + 超时可控 + 错误码可区分 + 中文入参/出参不乱码。

## 3. B2 Python Node（当前不可用）

- LabVIEW 2025 侧有：`vi.lib\Python\`（`Open Anaconda Session`/`Open Venv Session`/`Open Virtual Environment Session`）+ `examples\Connectivity\Python\` 14 例（`MASTER_PLAN_v2_zh.md:48`）。
- **硬约束**：Python 解释器位宽必须与 LabVIEW 一致（NI 官方说明：https://www.ni.com/en/support/documentation/supplemental/18/installing-python-for-calling-python-code.html ）。
- 本机 LabVIEW 是 32 位，Python 全 64 位（3.12.10 / 3.14 / uv 3.12.13）⇒ **当前不可用**。
- 若将来要用：装 32 位 Python 3.x + `pip install numpy`（32 位轮子少，速查可用版本），并在 GUI 里配 Session；预期仍会遇到 NumPy 依赖问题（R1 风险）。

## 4. B4' ctypes 桥（【待验证】S3 首选）

思路：**VI 只调 Python（B1），Python 用 ctypes 调 DLL**。成本约为原生 CLFN 的 1/10。

```python
# <repo>\tools\dll_probe.py  （示例，未落地）
import ctypes, json, sys
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.GetTickCount.restype = ctypes.c_uint32
print(json.dumps({"ok": True, "data": {"tick": int(k32.GetTickCount())}}))
```
- 有头文件就写 `argtypes/restype`；有结构体用 `ctypes.Structure` + `_fields_`。
- 字符串：`c_char_p` 只用于只读；要缓冲用 `ctypes.create_string_buffer(n)` 并传 `byref`/数组。
- 调用约定：Win32 API 用 `WinDLL`（stdcall），自研 DLL 用 `CDLL`（cdecl）；搞错就是"崩溃/栈失衡"。
- 通过标准：连续 100 次调用不崩、返回值与 Python 直接调用一致、错误路径能返回 `ok:false`。

## 5. 位宽矩阵（最容易踩的坑）

| 组件 | 本机位宽 | 能配 Python Node 吗 | 能加载 DLL 吗 |
|---|---|---|---|
| LabVIEW 2025 | **32 位** | 需 32 位 Python | 需 32 位 DLL |
| Python 3.12.10（主用） | 64 位 | ❌ | 只能加载 64 位 DLL |
| cscript | 有 SysWOW64（32 位）与 System32（64 位） | — | COM 必须用 `SysWOW64\cscript.exe`（与位宽一致） |
| NI-VISA | `System32` 有、`SysWOW64` 缺 | — | 32 位进程加载 64 位 DLL 必然失败 |

判定命令：
```powershell
python -c "import struct,sys;print(sys.version, struct.calcsize('P')*8, 'bit')"
```

## 6. B4 原生 CLFN（兜底，仅当 B4' 不够）

- 需要：DLL 头文件、导出名、参数类型、调用约定、是否需 `stdcall`。
- 坑：字符串/数组按指针传、缓冲区要预分配、32/64 位打包不同（`c_int` vs 指针大小）、崩溃无 Python 栈。
- 做法：**GUI 手搭一个 CLFN 组件 VI** 当模板（一次性），之后只用模板法改参数（见 `labview-template-extract`）。
- 不要试图用 pylabview 字节级生成 CLFN 节点（库绑定在编辑期，同类 `oMId` 问题）。

## 7. 选型口诀

1. 能用外部 Python 算的 → 全部 B1，别进 LabVIEW。
2. 需要 LabVIEW 时序/实时性 → 只能 B2/B4，先解决位宽。
3. 任何路线先建"假数据源"（S1 的 SCPI server、S3 的 GetTickCount），证明链路，再接真硬件。
4. 每条桥最终都要有：一个模板 VI + 一个 Python/C 脚本 + 一条 batch 用例（L4 验证），否则不算能力。

## 证据锚点（每条结论从哪来）

| 结论 | 证据 |
|---|---|
| 三路线选型：组件库 + 胶水生成（路线 B），桥按 B1 > B2/B4 | `docs\MASTER_PLAN_v2_zh.md:62`-`68` |
| B1 System Exec 推荐度最高、不受位宽限制、stdout JSON | `docs\MASTER_PLAN_v2_zh.md:94`（§4 B1） |
| B2 Python Node 原生支持（`vi.lib\Python\` + `examples\Connectivity\Python\` 14 例） | `docs\MASTER_PLAN_v2_zh.md:48` |
| Python Node 位宽必须与 LabVIEW 匹配（NI 官方说明页） | `docs\MASTER_PLAN_v2_zh.md:49`；https://www.ni.com/en/support/documentation/supplemental/18/installing-python-for-calling-python-code.html |
| 本机 Python 全 64 位 ⇒ Python Node 当前不可用（风险 R1 已发生） | `docs\MASTER_PLAN_v2_zh.md:49`、`:56` |
| B3 gRPC 需 VIPM/NIPM 装包、`vi.lib` 无 gRPC 相关 | `docs\MASTER_PLAN_v2_zh.md:53` |
| B4' ctypes 桥成本约为 CLFN 的 1/10，S3 首选 | `docs\MASTER_PLAN_v2_zh.md:97`、`:183`-`186` |
| S2 通过标准 = 能拿结果 + 超时可控 + 错误码可区分 | `docs\MASTER_PLAN_v2_zh.md:175`-`178` |
| GBK 控制台会 UnicodeEncodeError（Python 侧强制 UTF-8 stdout） | `docs\review\C_verification.md:28`（§1③） |
| 32 位 COM 必须用 `SysWOW64\cscript.exe` | `docs\REPORT.md:25`；B §M14（`docs\review\B_history_and_mechanisms.md:186`） |
