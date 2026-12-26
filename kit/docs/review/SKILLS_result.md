# 交付报告：4 个 DSH skill 草稿（task-8）

> 交付位置：`D:\labviewAI\docs\skills\`（沙箱不可写 `C:\Users\user\.dsh\skills\`，由 Lead 复制安装）。
> 生成时间：2026-10-22 · 执行者：history-analyst · 全程只读原文档，未改任何源码/原文档，未跑 LabVIEW COM / VBS，未 git add/commit。

## 1. 总览

| skill | SKILL.md 行 | SKILL.md 字节 | references | references 合计行 | `path:line`（去重/出现） |
|---|---|---|---|---|---|
| `labview-vi-heap` | 67 | 5440 | `blocks.md`(122) + `errors.md`(81) | 203 | 39 / 50 |
| `labview-verify` | 78 | 6615 | `pipeline.md`(98) + `troubleshoot.md`(104) | 202 | 15 / 25 |
| `labview-template-extract` | 63 | 5554 | `workflow.md`(92) + `templates.md`(85) | 177 | 12 / 25 |
| `labview-interop` | 86 | 6445 | `visa.md`(95) + `python-c.md`(100) | 195 | 21 / 36 |
| **合计** | **294** | **24,054B** | 8 篇 | **777** | **136+ 次出现 / 全局去重 81** |

- 全部满足：SKILL.md ≤100 行（最大 86）；每篇 reference ≤200 行（最大 122）；每 skill 2 篇（要求 1–3 篇）。
- 12 个 md 合计 1071 行 / 54,123 字符 / 80,198 字节（每行以 LF 计）。

## 2. frontmatter 校验（实际输出）

校验脚本（pyyaml 6.0.3，`C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe`）：

```python
import io,re,yaml
for d in ["labview-vi-heap","labview-verify","labview-template-extract","labview-interop"]:
    t=io.open(rf"D:\labviewAI\docs\skills\{d}\SKILL.md",encoding="utf-8").read()
    fm=yaml.safe_load(re.match(r"^---\n(.*?)\n---\n",t,re.S).group(1))
    print(d, "| name =", fm["name"], "| dir_match =", fm["name"]==d, "| desc =", fm["description"][:40])
```

实际输出（脚本逐行打印 name / dir_match / description 前 40 字，此处合并为每 skill 一行）：

```
labview-vi-heap          | name = labview-vi-heap          | dir_match = True  | desc = 读写 LabVIEW .vi 的二进制/XML 堆结构（RSRC/BDHb/FPHb、类型表
labview-verify           | name = labview-verify           | dir_match = True  | desc = 生成 VI 后的验证与回归（L0–L4 分级、batch_run 用例、失败排查）
labview-template-extract | name = labview-template-extract | dir_match = True  | desc = 从已有 VI 提取结构、搭模板、做参数化并登记复用时使用；触发词：模板
labview-interop          | name = labview-interop          | dir_match = True  | desc = LabVIEW 与外部硬件/语言互操作（VISA/SCPI、串口、GPIB、TCPIP SO
```

> 修正记录：初稿 4 个 `description` 都含 `English: …` 的 ASCII 冒号，导致 YAML `mapping values are not allowed here`；已统一改为单引号包裹，现 4/4 解析通过（这是本次唯一一次格式返工）。

## 3. 每个 skill 的定位与内容

### `labview-vi-heap`（堆结构与生成规则）
- 速查表：类型四层映射、控件名=FlatTypeID.Label、双 heap 加控件、uid/MUID、扇出、黄金线表、lSR/rSR、常量编码、类型槽起点、子VI 链接、连接器不可建 —— 共 11 行机制，末列给 B 文档锚点。
- 新增「六个常见改动怎么做」菜谱表（加控件/加原语/加线/做扇出/循环出值/改名），每行给"改哪里 + 必须同步 + 机制号"。
- 7 步流程（dump → extract → block_extract --list → 改 XML → 重建 → save_vi 规范化 → uid_graph → 交 verify）+ 4 条红线。
- `references\blocks.md`：M1–M15 全文（含 `07000800000500032B363D468640`、`objFlags 4194368/2049/4358144`、`IndexShift`、每调用点 5 堆槽、后序遍历类型导入）。
- `references\errors.md`：错误码诊断树（6503/5574/5502/6890-1390/0x2/0x4A/438/458/5005/-124003/RPC/`MK_E_UNAVAILABLE`）+ **"1904_211 不是错误码而是原语编号"**的纠正 + 已证实/假设标注。

### `labview-verify`（验证闭环）
- L0–L4 表（含每级耗时、是否需要 LabVIEW、当前状态）+ 判定 token 表（`OPEN_OK`/`RUN_OK`/`VERDICT`/`SAVED`/`PASS ROUTE`），明确 **`OPEN_OK` 不算通过**、`rdx` 只是弱证据。
- 9 步流程：setup_check → hold_lv/probe_lv → vibe.py → L1 回提取+uid_graph → open_vi → L4 读数/verify_multi → batch_run → 读 JSON → 判定。
- `references\pipeline.md`：L0–L4 定义、真实命令序列、报告 JSON 字段契约、27 用例清单与逐值 goldens、**27/27 的证据强度解剖**（无 provenance、2 例期望值自引用、`gen.extract` 陈旧 4/27、`batch_20261021_210533.json` 断链）。
- `references\troubleshoot.md`：失败树（GEN/RDX/UID/LOAD/RUN/COM 假死/值不对/回归二分），每格"判据+下一步"。

### `labview-template-extract`（模板法）
- 9 行模板状态表（8 个 ✅、`flatseq_template` ❌ 待建、`timedloop` ⏳ 未落地）+ 4 条命令速查。
- 8 步流程：复制 donor（不动原件）→ structure_kit 清点 → readRSRC 提取 → block_extract 定位骨架 → 划槽位 → 写生成器（拷贝→改名→改常量→重建→规范化）→ 登记（含建议的 `templates.json` schema）→ 验证。
- `references\workflow.md`：七步详解与每步校验点/失败回退、结构侦察结论（flatSequence 共用、commentNode=Disable、Timed Loop 可行、polyIUse 文件读写、1903/1904/1907 可换 key）。
- `references\templates.md`：15 个模板 + donor + `gen\extract`/`out`/`manifests`/`verify` 资产清单与可再生性、9 类结构的 class 与关键字段、`HOWTO_build_templates.md` 结构（行 7/16/47/92/122）、能力边界。

### `labview-interop`（互操作，全部显式标注状态）
- 8 行路线表：B1 System Exec ★★★★★【待验证】、B2 Python Node【已验证不可用=位宽】、B3 gRPC【未装】、B4' ctypes ★★★★【待验证】、A1 VISA ★★★★★【需先装 32 位 NI-VISA】、A4 裸 TCP【可用】、A2 DAQmx【未装】。
- 环境事实 8 行（LabVIEW 32 位 25.1f0 / Python 全 64 位 / `System32\visa32.dll` 19712B 有 + `SysWOW64` 缺 / `vi.lib\Instr\` 有 llb / MAX 已装 / DAQmx·gRPC 未装）。
- 5 步流程（先定桥 → 环境核查 → S1 VISA over TCP-SOCKET → S2 System Exec → S3 ctypes），每步给命令与通过标准。
- `references\visa.md`：资源名语法、SCPI 最小集、`scpi_server.py` 假仪器设计（待建）、三项通过标准、无硬件替代验证矩阵、常见失败定位。
- `references\python-c.md`：四桥对比、System Exec 契约（stdout 单行 JSON/UTF-8/退出码）、Python Node 前提、ctypes 示例、位宽矩阵、CLFN 兜底与选型口诀。

## 4. 证据覆盖率（统计方法与结果）

统计口径：一行若出现 `*.md:NNN` / `*.py:NNN` / `B §Mn` / `C §n` / `A §n` / `D §n` / 文档名 之一，即记为"带证据"。

| skill | 带 `path:line` 行 / 总行 | 占比 | 去重引用 |
|---|---|---|---|
| labview-vi-heap | 43 / 270 | 15.9% | 39 |
| labview-verify | 20 / 280 | 7.1% | 15 |
| labview-template-extract | 22 / 240 | 9.2% | 12 |
| labview-interop | 33 / 281 | 11.7% | 21 |
| 合计 | 118 / 1071 | 11.0% | 全局去重 81 |

- 低占比是**测量口径**造成的：大量行是操作步骤/红线/表格骨架，本身不是事实断言；每个 reference 末尾都有「证据锚点」表，把该文件里的事实断言逐条列到 `path:line`。
- 三类内容已明确标注：**已验证事实**（默认）、**【待验证】**（spike/设计，12 处）、**假设**（10 处，如 M11 polyIUse 6503 根因、propNode `oMId` 绑定）。

### 4.1 引用审计与修正记录（本次返工的主因）

初稿的**外部文档行号按"印象/推算"填写**，随后逐条回读原文件核对，发现成片错位（违反"不得编造"红线），共修 38 处（首轮 32 处 + `REPORT.md:1571` 1 处 + 精确化 5 处）：

| 文件 | 修正处数 | 典型问题 |
|---|---|---|
| `labview-interop\SKILL.md` | 10 | `MASTER_PLAN_v2_zh.md:46/50/52/53/54` 全错位（正确为 `:47/49/50/51/52`）；S1/S2/S3 章节号写成 `:167/:172/:180`（正确 `:169/:178/:183`） |
| `labview-interop\references\python-c.md` | 11 | 同上 + `C_verification.md:26`→`:28`（§1③ 是第 28 行）+ `REPORT.md:8`→`:25`（cscript 完整路径在 25 行） |
| `labview-interop\references\visa.md` | 10 | 同上 + `REPORT.md:1571` 指向空白行（正确证据是 `REPORT.md:938`，oMId 属编辑器内部分配） |
| `labview-template-extract\references\templates.md` | 1 | `A_codebase_audit.md:390`→`:521`（"唯一质量凭证"在 §11） |
| `labview-verify\references\troubleshoot.md` | 2 | `C_verification.md:25/26`→`:27/28` |
| `labview-verify\SKILL.md` | 1 | `REPORT.md:96/:132` 与断言无关 → 改为 `:33`（`OPEN_OK` 被当证据）、`:116`/`:148`（GUI 目视当判据） |
| `labview-vi-heap\SKILL.md` | 3 | 机制表锚点从节标题改正文行：`REPORT.md:568`→`:585`、`:1580`→`:1588`、`:1590`→`:1595` |

复盘：`MASTER_PLAN_v2_zh.md` 是**表格**，行号密集且相邻行语义相近，凭"§章节起行 + 偏移"推断必错；正确做法是 `Select-String -Pattern ... -Context` 或 python 打印目标行再落笔。修正后所有外部引用都满足"该行文本确实支撑该断言"（逐条打印核对，见 §4.1 表）。

### 4.2 冻结基线 vs 当前工作树（重要漂移）

写作期间仓库已 `git init` 并冻结基线 `0a562d1`（`docs\BASELINES.md`），随后其它 agent 在其上重构：工作树里 `batch_run.py`/`diff_regress.py`/`vibe.py`/`gen_verify_vbs.py` 均已修改，新增 `expectations/`、`golden/`、`tests/`、`tools/`、`pyproject.toml`。

- 因此 skill 里的 `path:line` **以 `0a562d1` 为准**，已在 `labview-verify\SKILL.md` 红线里显式声明，并给出核对命令 `git show 0a562d1:<file>`。
- 已核实的具体差异：冻结版 `batch_run.py:57-66` 有 `_baseline_end()` 硬编码兜底 `{4:102,7:170,6:119}`、`stage_rdx`（`:280-289`）只判 `main.xml` 存在；HEAD 改成"只认 `gen\verify\expectations\<case>.json`，缺失即判红"（`batch_run.py:71-77`），`stage_rdx` 判据强化（`:296-307`）。**该 expectations 目录当前还不存在** ⇒ 现在直跑 `batch_run.py run` 会整片判红，属重构中间态，不是回归坏了。
- 另：`docs\BASELINES.md` 记录的 S0 已知坏点③「`diff_regress.py` 把 `absent` 判为通过」也已写入 `troubleshoot.md` 的证据表。

## 5. 安装（Lead 执行）

```powershell
Copy-Item -Recurse -Force D:\labviewAI\docs\skills\* C:\Users\user\.dsh\skills\
Get-ChildItem C:\Users\user\.dsh\skills -Directory | Select-Object Name
```

复制后建议复核：

```powershell
# 行数
Get-ChildItem D:\labviewAI\docs\skills -Recurse -Filter *.md | ForEach-Object {
  $t=[System.IO.File]::ReadAllText($_.FullName); "$($_.FullName)  $($t.Split([char]10).Count - 1)"
}
```

> 注意本环境 `Get-Content` 行数不准（对同一文件报 252 行），用 `[System.IO.File]::ReadAllText` + 数 LF。

## 6. 已知缺口 / 未做（诚实清单）

1. **labview-interop 的 S1/S2/S3 三条 spike 全部未执行**：本 skill 的流程部分是设计方案，不是已跑通的记录；需先装 32 位 NI-VISA 才能真验 S1。文中已逐条标【待验证】，未标注的只有环境事实与文档纪律。
2. `scpi_server.py`、`dll_probe.py`、`templates.json` 都是**建议新建的文件，目前不存在**（写成"待建"）。
3. `flatseq_template.vi` 仍缺（序列能力无模板）、Timed Loop 只有侦察结论无模板。这是项目级缺口，不是本 task 能补的。
4. 未做"装到 `.dsh\skills\` 后的实际触发测试"（沙箱不可写该目录）；Description 过长（224–317 字符）对某些 skill loader 可能截断——安装后建议抽查 `description` 是否被完整读取。
5. 未复核的外部 HANDOFF：`gen\HANDOFF_NEXT.md`、`HANDOFF_TASK1_NEXT.md`、`HANDOFF_TASK2_RESUME.md`、`HANDOFF_T10_T11_NEXT.md`（本次 task 未要求，且不影响 4 个 skill 的结论）。
6. 未改 `gen\`、未动 `docs\review\` 下他人文件、未提交 git。
7. **未在重构后的工作树复跑回归**：当前 `batch_run.py` 依赖尚不存在的 `gen\verify\expectations\`，且需要 LabVIEW 在场；27/27 仍是 `0a562d1` 基线期证据。
8. 4 个 `description` 长 224–317 字，便于召回但可能被某些 loader 截断；安装后建议看实际注入效果。
