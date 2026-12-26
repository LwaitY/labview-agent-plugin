# 失败排查树（按现象查）

> 先定位**哪一段**失败：报告里 `stages.{gen,rdx,uid,run}.ok` 就是分段结果；没报告时按顺序手工复跑这四段。
> 错误码含义见 `..\..\labview-vi-heap\references\errors.md`；机制见 `..\..\labview-vi-heap\references\blocks.md`。

```
失败
├─ 没有生成 .vi            → GEN_FAILED      （§1）
├─ 有 .vi 但没 extract      → RDX 段          （§2）
├─ extract 有，uid 图不干净 → UID 段          （§3）
├─ OPEN 失败               → L3 加载          （§4）
├─ OPEN_OK 但 RUN 失败      → L4 运行          （§5）
├─ 调用卡住 / RPC failed    → COM 假死         （§6）
└─ 跑通但值不对             → 期望值/归一化    （§7）
```

## 1. GEN_FAILED（生成阶段就抛异常）

| 可能 | 判据 | 下一步 |
|---|---|---|
| 模板缺失 | `FileNotFoundError` 指向 `<repo>\gen\templates\<x>.vi` | 模板必须由**人在 GUI 里搭**（见 skill `labview-template-extract`）；`flatseq_template.vi` 目前仍待建 |
| normalize 失败 | 末尾 `save_vi.vbs` 返回 `SAVE_ERR=` | 结构非法（见 `errors.md` §1 的 0x2/5574），回退本次改动 |
| 宿主不在 | `cscript` 报错或 `probe_lv.vbs` 非 `OK version=25.1f0` | 起 `hold_lv.vbs`；注意**不要动用户自开的 LabVIEW 2023 实例** |
| 编码 | `UnicodeEncodeError: 'gbk'` | `python -X utf8` / `PYTHONIOENCODING=utf-8`（`flow_multi4` 打印 `²` 的已知坑，C §1③） |
| 路径 | 生成物路径含中文被截断 | 输出路径保持 ASCII，产物放 `<repo>\gen\out\` |
| 导入坏脚本 | `gen\scripts\gen_verify_vbs.py` import 失败 | 该文件已损坏（GBK+丢字节），**不要修也别 import**，改走模板拷贝 |

## 2. RDX 段（回提取）

| 可能 | 判据 | 下一步 |
|---|---|---|
| 重建失败 | `readRSRC -x` 非 0 退出 | 看 stderr：`does not match Rect/TypeDesc definition` ⇒ XML 字段写坏 |
| 陈旧产物 | 报告的 `gen.extract` 只标 4/27 | 该字段不可信，自己看 `gen\extract\<tag>\` 的 mtime |
| cwd 错 | `ModuleNotFoundError: pylabview` | `cd <repo>\lib\pylabview` 再跑 |

注意：**冻结基线**（`0a562d1`）里 `stage_rdx` 只判 `main.xml` 存在（`batch_run.py:280-289`），**不比较内容**，所以 RDX 绿不代表结构对了；HEAD 已把该判据写进 docstring 并强化（`batch_run.py:296-307`）。

## 3. UID 段（引用图）

- 判据：`uid_graph.py` 输出 `悬空引用: 0 | 重复定义 uid: 0`（参数是**提取出的 BDHb/FPHb XML**，不是 .vi）。
- `悬空引用 > 0`：某对象引用了不存在的 uid ⇒ 多半是删块没同步（M15）或克隆时没发新 uid（M4）。
- `重复定义 uid > 0`：**必崩**，LabVIEW 进程会直接没了（`REPORT.md:150`）⇒ 停下，从 donor 重做，别试图修补。

## 4. L3 加载失败

| 现象 | 可能 | 下一步 |
|---|---|---|
| 无 `OPEN_OK`，无错误 | 路径不是绝对路径（`GetVIReference` 按 LabVIEW cwd 解析） | 一律传绝对路径 |
| `RUN_ERR=6503` 在 open 阶段 | 结构引用坏 | 回 §3；再查 `LIvi/VIVI` 与 `VCTP TopLevel` 自洽（M10） |
| 加载后 GUI 里 broken 但脚本说 OK | `GetVIReference` 对"能打开但 broken"不报错 | **绝不能**用 OPEN_OK 当通过证据（`REPORT.md:96`） |
| `Class not registered` 0x80040154 | 用了 64 位 cscript 或 LabVIEW 未起 | 必须 `C:\Windows\SysWOW64\cscript.exe //Nologo` |
| 同名 VI 冲突 | LabVIEW 只按内部名区分 | 改 VI 内部名（工具会自动加后缀）；或复用同一 VI 引用 |

## 5. L4 运行失败（OPEN_OK 但 RUN 不过）

| 现象 | 可能 | 下一步 |
|---|---|---|
| 6503 | polyIUse 无具体实现（假设，M11）；For/While 端子悬空（M7）；Case 隧道 objFlags 错（M12） | 先静态校验；polyIUse 类直接换参数化模板法 |
| 6890（VBS 1390） | 在库外调用私有成员——**正常保护** | 放到库上下文里跑，不要"修" |
| 输出隧道 / 数组隧道类型不匹配 | 通道 A 不支持输出隧道；auto-index 搬运后类型不一致 | 用 lSR/rSR；删掉 donor 自带 auto-index 隧道 |
| 运行完读不到控件 | 控件名给错（Name ≠ Label） | 用 FlatTypeID 的 Label 当名（M2）；5005 = 名字根本不存在 |
| 值读回为空/旧值 | VI 引用缓存了同名旧 VI | 换输出文件名或改名 |

## 6. COM 假死 / RPC failed

- 触发：刚喂过一个 **broken** 的 VI；或 uid 重复导致进程崩溃（后者不可恢复，要重启 LabVIEW）。
- 处理：**等 ≥60 秒**，期间不要连发调用；`--gen-retries` 默认会等 60s 重试一次。
- 预防：**先 L1 静态校验，再碰 COM**；一次只改一处；坏一次即回滚。
- 注意：本环境 `chcp 936` 下 COM 报错文本可能乱码，`Err.Number` 才可靠（5500+码）。

## 7. 跑通但值不对

| 现象 | 原因 | 处理 |
|---|---|---|
| 分隔符不同 | 归一化比较（`5,1,1,0` vs `5|1|1|0`） | 报告里注明；不要当失败 |
| 期望值来源不明（**冻结基线**；HEAD 已改 expectations 文件） | `subvi_const/subvi_param` 的期望来自 baseline 文件 + 硬编码兜底 | 把 baseline 当"回归锚点"，不当"独立真值" |
| 浮点 | 打印精度差异（`14948.684942`） | 用相对误差阈值比较 |
| 结果偏移 | 常量编码错（`ConstValue` 8B BE + 00；I32 4B BE） | 见 M8 |
| 常量/条件归一化 | `cond=0` 未归一 `-1` ⇒ 保存 0x2 | 见 M8 |

## 8. 回归不通过的二分法

1. `batch_run.py list` 确认用例名没错。
2. 单跑：`batch_run.py run --only <name>`。
3. 有 diff？`python <repo>\gen\scripts\diff_regress.py <vi> --tag <tag>` 对比历史字节/结构。
4. 仍不明：`vi_edit.py dump --vi <vi>` + `uid_graph.py --tree` 看对象树，与 donor 的 extract 对照。
5. 最后才怀疑环境（LabVIEW 版本/宿主/位宽），并把 `probe_lv.vbs` 输出贴进报告。

## 证据锚点（每条结论从哪来）

| 结论 | 证据 |
|---|---|
| GBK 控制台 `flow_multi4` 打印 `²` 崩溃、且无报告落盘 | `docs\review\C_verification.md:28`（§1③） |
| `rdx` 只判 `main.xml` 存在、不 diff（冻结基线 `0a562d1`） | `docs\review\C_verification.md`（§4.5）；`gen\scripts\batch_run.py:280`-`289`；HEAD 强化见 `:296`-`307` |
| `gen.extract` 字段陈旧（4/27） | `docs\review\C_verification.md`（§4.5） |
| `gen_verify_vbs.py` 已损坏、不可 import | `docs\review\C_verification.md:27`（§1②） |
| `readRSRC` 必须 cwd = `lib\pylabview` | `docs\review\C_verification.md`（§5） |
| `GetVIReference` 对"能打开但 broken"不报错 | `docs\REPORT.md:96` |
| 重复 uid 导致进程崩溃 | `docs\REPORT.md:150` |
| 坏 VI 后 COM 假死约 1 分钟 | `docs\REPORT.md:1433`；`docs\review\B_history_and_mechanisms.md:332`（附录A） |
| 6890（VBS 1390）是正常保护，不要修 | `docs\REPORT.md:1020` |
| 期望值自引用（102/170/119 硬编码兜底，**冻结基线** `0a562d1`） | `docs\review\C_verification.md`（§4.3）；`git show 0a562d1:gen/scripts/batch_run.py`（`:57`-`66`）；HEAD 见 `batch_run.py:71`-`77` |
| 回归假绿：`absent` 被判通过 | `docs\BASELINES.md`（S0 已知坏点③，`gen\scripts\diff_regress.py`） |
| 归一化差异 `5,1,1,0` vs `5|1|1|0` | `docs\review\C_verification.md`（§4.3） |
