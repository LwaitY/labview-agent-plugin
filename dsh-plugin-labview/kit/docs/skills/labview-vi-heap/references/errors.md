# 错误码速查与诊断树（含"不是错误码"的坑）

> 证据：B §附录A（`docs\review\B_history_and_mechanisms.md:332`）、`docs\REPORT.md` 各节、`docs\review\C_verification.md` §1/§5。
> 铁律：**VBS 侧 `Err.Number = 5500 + LabVIEW 错误码`**（6503→1003、6890→1390、5502→2）。看到 VBS 1003 就是 LabVIEW 6503，别去查 VBScript 错误表（`REPORT.md:1016`）。

## 0. 先分清"哪一层错了"

| 现象 | 出错层 | 先做什么 |
|---|---|---|
| VBS 打印 `1003` / `RUN_ERR=6503` | 结构级（引用/类型/链接） | 静态校验：回提取 + `uid_graph` 断言 → 查引用表 → 查类型槽 |
| VBS 打印 `74` / `2` / `5502` | 文件级（写坏了） | 放弃手改的字节区，回到原始 donor 重来 |
| `RPC failed` / 调用卡住 | COM 层 | **等 60 秒**，别重启 LabVIEW，别连发 |
| `Traceback` / `ModuleNotFoundError` / `UnicodeEncodeError` | Python 层 | 见 §4 |

## 1. LabVIEW 错误码

### 6503（VBS 1003）VI broken / 引用无法解析
- **典型触发**：类型层级错位（M1）；控件类型分裂（M3）；新类型槽与既有槽冲突（M9）；子VI 链接编号空间错（M10）；`polyIUse` 无具体实现（M11，假设）；私有依赖缺失（A1：DQMH 类）。
- **诊断顺序**：①`uid_graph` 看 dangling/duplicates；②`vi_edit.py dump` 看节点数与 `class="iUse"/"polyIUse"`；③回提取看 `LIvi/VIVI` 与 `VCTP TopLevel` 是否自洽；④确认被调 VI 与调用者同目录。
- **禁忌**：`OPEN_OK`（能加载）**不等于**它能跑；`GetVIReference` 对"能打开但 broken"不报错（`REPORT.md:96`）。
- 已证实。

### 5574（VBS 74）文件 raw 结构破坏
- **根因**：改 `LIvi/LIbd` raw 段——raw 段**不可等长填充（空格/点/NUL 都无效）、不可改短**（同步 LStr 长度后仍 LOAD=5574，raw 有内部长度约束）（`MASTER_PLAN.md` 教训④）。
- **修复**：放弃 raw 改写，走结构级重建（XML → `readRSRC -c`）。
- 已证实，且属于"别再试"的死路。

### 5502（VBS 2）VI 加载失败
- **实测场景**：backport 到 23.0 的 IG HTTP Server 5 个文件（Lookup(Hierarchy)/Connection Handlers/PathValidation/Caching…）加载 5502，backport23 与重建均无法修复，逐段删/替换亦 5502（`REPORT.md:1054`–`1104`）。
- **结论**：这是**版本/资产层面的硬失败**，不是你的编辑器 bug；换源文件版本。

### 6890（VBS 1390）库私有成员被外部运行拒绝
- **这是正常保护，不是 bug**：Private Scope 被外部 VI 调用时 LabVIEW 主动拒绝（`docs\REPORT.md:1020`）。
- **正确做法**：在库上下文内原位测（把测试 VI 放进同一个 `.lvlib`/`.lvproj`），或改用公开 API。
- **误判代价**：A1 阶段曾把 1390 当故障修了两轮。看到 1390 先确认"我是不是在库外调用私有 VI"。

### 0x2 保存失败
- 触发：手改连接器（`CONP/CPC2/conPane`，M10）；`cond=0` 常量未归一为 `-1`（M8）；结构计数不同步（M15）。
- 处理：撤销该改动，按对应机制重做；不要反复 Save（会叠加坏状态）。

### 0x4A（74）内存或数据结构损坏
- 触发：`backport.py` 回退到 **≤14.0**（实测 4 类 VI × 7 版本，≤14.0 全失败，15.0 是实测可加载下限，`REPORT.md:855`）。
- 处理：目标版本 ≥15.0。

### -124003 请求处于待处理
- 通道 B（G-AI/MCP）IG server state callbacks 未注册（`REPORT.md:1054`）。通道 B 已冻结，**不要再投入**。

## 2. COM 层

| 症状 | 根因 | 处理 |
|---|---|---|
| `RPC failed` | 前面刚喂过坏 VI，LabVIEW COM 假死 ≈1 分钟；或 uid 重复导致进程崩溃 | 等 ≥60s 再试；批量流程坏一次即停（`--gen-retries` 默认 1 会自动等 60s 重试一次） |
| `MK_E_UNAVAILABLE` 0x800401E3 | `GetActiveObject`/ROT 不可用（LabVIEW 不注册 ROT） | 一律 `CreateObject("LabVIEW.Application")` 附着已运行实例 |
| `0x80040154 Class not registered` | 用错位宽的 cscript（64 位）或 LabVIEW 未启动 | 必须 `C:\Windows\SysWOW64\cscript.exe`；先 `probe_lv.vbs` |
| 438 / 458 方法不支持 | `BDWinOpen`/`SaveAs`/`SaveInstrumentAs`/`VI.ConnectorPane` 在 COM 侧不可用；`FPWinOpen` 需带参数 | 落盘用"文件复制 + `SaveInstrument`"（`save_vi.vbs` 已内置回退）；`t.FPWinOpen True` |
| 端口冲突提示 `5001 Server Port already in use.` | 旧 server 未退 | 先 stop 再 start；通道 B 专属 |

## 3. 结构级编辑器自己的报错（Python/XML 侧，先于 LabVIEW）

| 报错 | 根因 | 修复 |
|---|---|---|
| `does not match Rect definition` | 改 `bounds` 时多写了括号（`(x y w h)` 写成 `((x y) (w h))`） | bounds 必须是 4 个空格分隔整数 |
| `does not match TypeDesc definition` | typeDesc 元素顺序/字段与 schema 不符 | 克隆同形状元素整块替换，不要手拼 |
| `elements` 计数不符 / 解析越界崩溃 | 删块内元素未同步 `termList`/`dcoList` 的 elements 与 `Count` | 见 M15：删几个改几个 |
| 属性/节点"看起来对但加载崩" | 引用元素（只有 uid 无 dco）被当成类型来源 | 引用只能复制 uid，类型必须来自 donor 的完整块 |

## 4. Python / 环境层（不是 LabVIEW 的错，但会让你误判）

| 症状 | 根因 | 修复 |
|---|---|---|
| `ModuleNotFoundError: pylabview` | `readRSRC.py` 必须在 `<repo>\lib\pylabview` 下运行（`sys.path.insert(0,'./')`） | `cd <repo>\lib\pylabview` 后再调 `python pylabview\readRSRC.py …` |
| `UnicodeEncodeError: 'gbk' codec … ²` | 中文 Windows 控制台 chcp 936，脚本 print 非 GBK 字符（`flow_multi4` 打印 `²`） | `set PYTHONIOENCODING=utf-8` 或 `python -X utf8 …`，并 `chcp 65001` |
| ImportError（`gen_verify_vbs.py`） | 该脚本已损坏（声明 utf-8 实为 GBK 且丢字节 `?`） | **不要 import**；需要模板就用 `gen\templates\*.vi` 直接拷贝 |
| 同名 VI 加载冲突 | LabVIEW 只按**内部名**区分 VI | 生成器/工具会自动改内部名；手写流程要自己保证唯一 |
| 中文路径新建 VI 被截断 | COM/ANSI 路径边界 | 生成物路径保持 ASCII |

## 5. 常见误标（别被骗）

- **`1904_211` 不是错误码**，它是"Multiply Array Elements"的 `primResID_primIndex`（`REPORT.md:1394`）；同理 `1903_210`=Add Array Elements、`1907_203`=Array Max & Min。它们在 XML 里出现在 `primResID`/`primIndex` 字段。
- `6890` **不是**要修的目标，`6503` 才是。
- "加载成功 / `OPEN_OK` / `AllVIs.Count` 有它" **都不构成通过证据**；唯一通过判据是运行后读回值符合期望，且报告里有 `vectors`。
