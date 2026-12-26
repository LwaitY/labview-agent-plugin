# task-17 结果：G2 Runbook + 连接器/互操作知识回灌（SKILLS v3）

> 交付时间：2026-10-22　执行：history-analyst　任务：task-17（revision 2 → completed）
> 约束遵守：未跑 COM/VBS、未改 `gen\`/`tools\`、未写 `.vi`、未 git 操作；只写本报告与白名单文档。
> 行号基准：除标注外均指**工作树**（`docs\BASELINES.md` S0.7 之后；`BLOCKED_LV`/`golden.py` 是 M1 引入，`0a562d1` 里没有）。

## 0. 一句话结论

G2 从"散在 BASELINES 的操作单"变成**一页 107 行 Runbook**（5 条主命令 + 判读表 + 回贴清单）；连接器知识把 R12 的硬结论写进 `connector-conpane.md` §7（**D-006 骨架模板库**成为主路径，原 `[待验证]` 一条未删）；互操作把 A 轴 VISA / B 轴 System Exec 的**组件契约与命令模板**落到新参考（D-002/D-003）；SOP 补齐 **D-007/D-009/D-010** 三道门禁，并纠正了 SOP 里"`verified` 写成等级对象"的旧写法（与 D-007 冲突）。

## 1. 交付物

| 文件 | 行 | 字符 | 性质 |
|---|---|---|---|
| `docs\G2_RUNBOOK_zh.md` | 107 | 4627 | 新建（≤120 ✅） |
| `docs\skills\labview-vi-heap\references\connector-conpane.md` | 181 | 11402 | 增补 §7「R12 定案」（原 146 → 181，≤200 ✅；§6 `[待验证]` 未动） |
| `docs\skills\labview-interop\SKILL.md` | 88 | 4669 | 增补决策行 + 交叉引用（≤100 ✅） |
| `docs\skills\labview-interop\references\system-exec-and-visa.md` | 140 | 6718 | 新建（≤200 ✅） |
| `docs\COMPONENT_AUTHORING_SOP.md` | 193 | 11236 | 增补 D-007/D-009/D-010 门禁 + 2 条缺口（**超 task-13 的 ≤180 目标 13 行**，原因见 §6.3） |
| 合计 | 709 | 38652 | 5 个文件（4 个改/增 + 1 报告除外） |

## 2. 结构与 YAML 校验（实际输出）

```text
docs\skills\labview-interop\SKILL.md              name=labview-interop          lines=88
docs\skills\labview-template-extract\SKILL.md     name=labview-template-extract lines=63
docs\skills\labview-verify\SKILL.md               name=labview-verify           lines=98
docs\skills\labview-vi-heap\SKILL.md              name=labview-vi-heap          lines=67
```

- 4/4 `yaml.safe_load` 通过，`name` 与目录名 4/4 一致，`description` 均含中文触发词 + 英文关键词。
- 新增/增补文件均 **LF-only**（`CR=0`）、UTF-8 无 BOM；`references\*` 无 frontmatter（与既有 8 篇一致，符合规范）。
- Runbook/SOP/参考均为普通文档，无 frontmatter（不是因为失败，规范只要求 `SKILL.md` 有）。

## 3. G2 Runbook：五条主命令与判读

| # | 命令（行号） | 期望 | 失败判读 |
|---|---|---|---|
| ① | `& $py -X utf8 D:\labviewAI\setup_check.py`（:27） | 各行 `PASS`，末行 `RESULT=PASS` | 任一 `FAIL` 停（ActiveX 未勾/只有 2023 实例） |
| ② | `& $py -X utf8 D:\labviewAI\gen\scripts\batch_run.py list`（:34） | 27 行用例、rc=0 | `BLOCKED_LV=78` → 看宿主 |
| ③ | `& $py -X utf8 D:\labviewAI\gen\scripts\batch_run.py run`（:41） | `BATCH_RESULT=27/27` + `gen\verify\batch_<ts>.json` | **不许重跑刷绿**；贴 JSON 路径与失败用例 |
| ④ | `& $py -X utf8 D:\labviewAI\gen\scripts\golden.py check`（:49） | `GOLDEN_RESULT=28/28 PASS` | 有 diff → 先判"预期改动 vs 回归"，别自己 `--fix` |
| ⑤ | `& $py -X utf8 D:\labviewAI\gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"`（:56） | `VIBE_VERDICT=PASS`（结果 40） | 贴完整输出 |

- 与 `docs\BASELINES.md:73-86` 的门禁单逐条对应；Runbook 额外给了 **§4 失败码表**（`78`/`6503`[VBS 1003]/`5574`[74]/`999`/COM 假死/`0x2`/`5005`）与 **§3 回贴清单 6 项**。
- 附加实验分两路：`tools\exp_skeleton_connector.py --with-lv`（**文件当前不存在**，条件执行）+ 离线替身 `vi_ir.py gen\templates\sub_add_template.vi` / `probe_conp_write.py gen\extract\batch_prim_add --json`（**不需要 LabVIEW**，绿色只证明"模板带端子、补丁计划自洽"，不代表 M3-a 解阻塞）。
- 多实例陷阱写进 §0：COM 可能附着到 2023；`setup_check` 的 `version` 不是 `25.1f0` 就先关多余实例（依据：`MASTER_PLAN_v2_zh.md:45-56` 与 `REPORT.md` CreateObject 附着行为）。

## 4. `connector-conpane.md` §7：R12 定案（新增 35 行）

- **四条结论**（`connector-conpane.md:123-164`）：①空连接器不是规范化洗掉（GUI 模板副本过 `pylabview -c`+`save_vi.vbs` 仍 3 端子；`gen\scripts` 58 个 `.py` 对 `conNum|conPane|CONP|ConnectionDCO` 零命中）；②空连接器形态固定 `conId=4815/Pattern=0x78/slots=12/端子=0`、`conNum=-1`；③**连接器只由 FP 骨架决定**（`batch_subvi_call3.vi` 的 donor 带 3 端子、生成物仍 0）；④文件级补齐结构自洽（只改 5 组字段+2 标量，不动 uid/heap/TypeID/raw），但 `0x2` 保存判据未解码 → 仅 spike。
- **原 4 项待办比对**：`elements` 语义 ✅一致；`CONP` 单 TypeID/CPC2 未解析 ✅一致（增量：CPC2 指向的 TD #2 `Pattern` 须同步）；"不可文件级新建/改" ⚠️精确化为"不能凭空建、不能走 COM(`438`)；在既有 CONP 上补 cons 结构可行但保存未验证"；`29/31` 统计 ✅一致。
- **两条新机制**：端子序 = `fPDCO.conNum` 升序（`modRSRC.py:7509-7545`；`conNum=-1`=未上连接器，`:730-734`）；`Pattern`/`conId` 成对采样表 `1→(0x0,4800) / 3→(0x10,4802) / 4→(0x28,4805) / 空12槽→(0x78,4815)`，**5/6 端子无采样**；children flags `0x0900/0x0800` 只对数字型安全（4 端子 GUI VI 出现 `0x0D03/0x1200`）。
- **D-006 落点**：生产路径=骨架模板库（GUI 造 3/4/5/6 端子骨架 → `prim_gen.build(skeleton=)`；TypeDesc 追加插在 `<TopLevel>` 前 `prim_gen.py:486-491`、`TypeDescSlice` 顺延 `:475-484`）；`probe_conp_write.py` 仅备选 spike。
- **保留**：§6 的 7 条 `[待验证]` 原样不动；新增 U1–U4（`0x010000` 位含义、非数字控件 flags、`0x2` 判据、`Pattern` 位域）各带归因。

## 5. `labview-interop` 增补（SKILL + 新参考 140 行）

- SKILL 顶部加决策行：A 轴 **D-002**（VISA 主路径 / 无真机走 TCP-SCPI 假仪器）、B 轴 **D-003**（System Exec 调 Python，不装 32 位 Python、不走 Python Node/gRPC）。
- 新参考 `system-exec-and-visa.md`：A 轴**最小路径**（32 位运行时缺失这个硬前提 + 装机核查命令 + 资源串表 + `visa.open/query/write/read/close` 端子签名（D-008：`timeout_ms` 并入 open）+ "别字节级生成 VISA 节点"）；B 轴 **System Exec 契约**（命令模板、stdout 单行 JSON、stderr 只放诊断、退出码 0/2/3、`-X utf8`、引号/中文/多行坑、判定三条）；S1/S2 通过标准；失败排查表；**8 条 `[待验证]` 逐条归因**（谁验：G2 场次 / 组件 L3 / S1 spike）。
- 诚实边界：`docs\review\B_AXIS_result.md` **不存在** → B 轴零实测证据；`scpi_server.py`、`tools\py_bridge\run_json.py` 均**待建**。

## 6. SOP 门禁（D-007 / D-009 / D-010）与两处修正

1. **D-007**：`verified` 统一为 **bool** + `verified_at`/`golden`/`evidence`；S10 原来写的 `{"level":"L3","at":…}` **与 D-007 直接冲突，已改写**（这是本次发现的最硬的不一致）。
2. **D-009**：新增 **S5b**（G2 场次用 `vi_ir.py` 回填 `connector.pattern/con_id`，占位 `4x2x2x4` 不算数）；字段落点（`connector_evidence`）**schema 未定、需 Lead 决策**，已标 `[待验证]` 并列入 §6 缺口 8。
3. **D-010**：S10 写清"`verified is True` **且** `golden` 非空"才允许 `place()`/`emit()`，并给出顺序（S7 快照 → S8/S9 → 置真）。**同时确认该门禁在代码里还不存在**：`gen\scripts\components.py:505-516` 的 `place()`/`emit()` 直接 `raise NotImplementedError`（CLI 退 6）→ 目前只能靠人守 SOP，已写进缺口 7。
4. §0 速览表加 S5b、S10 两行并在判失败列写明"`golden` 为空就置真 / 用等级对象"；§3 `file.write_text` 样例表同步加 S5b 行、改 S10 行。
5. **行数超标说明**：SOP 193 行 > task-13 的 ≤180，多出的 13 行全部是 D-007/D-009/D-010 门禁与缺口 7/8；已把可压缩处（S5b 说明、S10 三条 bullet、§6 两条）压过一轮，再删就要牺牲判据。若 Lead 坚持 180，删 §3 样例表的 S5b/S10 两行 + 合并缺口 3/4 即可（-4），其余需改结构。

## 7. `[待验证]` 统计与归因（共 19 处标记）

| 文件 | `[待验证]` | `[假设]` | `[实测]` | 归因去向 |
|---|---|---|---|---|
| `connector-conpane.md` | 8 | 2 | 10 | §6 七条（编号/paramIdx/CPC2/PUPV…）+ §7 U1–U4：GUI 采样（用户）与 G2 spike S5 |
| `system-exec-and-visa.md` | 8 | 2 | 3 | S1 spike（VISA 安装+SOCKET 终止符）、组件 L3（System Exec 超时/编码）、组件制作后 `vi_ir` 回读 |
| `labview-interop\SKILL.md` | 1 | 0 | 0 | 路由表里的 S2 待测（与参考同源） |
| `COMPONENT_AUTHORING_SOP.md` | 2 | 0 | 0 | S5b 字段名（Lead 决策）+ VBS 对 Path/String 传参（G2） |
| `G2_RUNBOOK_zh.md` | 0 | 0 | 0 | 命令型文档，不含未验证断言 |

## 8. 证据密度

| 文件 | 含 `path:line` 行 | 占比 | 去重引用 |
|---|---|---|---|
| `connector-conpane.md` | 41/181 | 22.7% | 42 |
| `labview-interop\SKILL.md` | 10/88 | 11.4% | 8 |
| `system-exec-and-visa.md` | 7/140 | 5.0% | 6 （偏低：A/B 轴素材多为 DECISIONS + 规划，少代码行锚点） |
| `COMPONENT_AUTHORING_SOP.md` | 20/193 | 10.4% | 22 |
| `G2_RUNBOOK_zh.md` | 2/107 | 1.9% | 2 （命令文档；关键断言靠 `BASELINES.md:73-86`、`R12_CONNECTOR.md:79`、`diff_regress.py:60`） |

## 9. 未完成 / 缺口

1. `tools\exp_skeleton_connector.py` 不存在 → Runbook 的 E2/E3 实验是**条件分支**，本轮无法验证骨架法。
2. `docs\review\B_AXIS_result.md` 不存在、`scpi_server.py` 未建 → A/B 轴全部停留在"契约已定、未实测"。
3. `components\vi\`、`components\golden\`、`README.md`、`tests\` 仍未建；14 条 registry 全 `verified:false`。
4. D-010 双门禁未实现；D-009 字段未见 schema；`components.py` 的 `place/emit` 仍是 NotImpl 占位。
5. Runbook 未在真机跑过（本任务禁止），§4 失败码表依据是历史报告（`REPORT.md` T 系列 + `C_verification.md`），非本次实测。
6. 未改任何 `SKILL.md` 的既有 `[待验证]` 判定；未新增 skill；未安装到 `C:\Users\user\.dsh\skills\`（沙箱外，Lead 统一装）。

## 10. 复现校验（谁都能重跑）

```powershell
cd D:\labviewAI
# 1) 行数/字符/CR（Get-Content 在本环境计数不可靠，用 .NET）
$files = "docs\G2_RUNBOOK_zh.md","docs\skills\labview-vi-heap\references\connector-conpane.md","docs\skills\labview-interop\SKILL.md","docs\skills\labview-interop\references\system-exec-and-visa.md","docs\COMPONENT_AUTHORING_SOP.md"
foreach ($f in $files) { $t=[IO.File]::ReadAllText($f); "{0} lines={1} chars={2} CR={3}" -f $f,($t.Split("`n").Length-1),$t.Length,($t.Split("`r").Length-1) }
# 2) YAML frontmatter
& "C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 -c "import glob,yaml,io;[print(f, yaml.safe_load(io.open(f,encoding='utf-8').read().split('---',2)[1])['name']) for f in glob.glob(r'docs\skills\*\SKILL.md')]"
# 3) R12 定案段存在性
Select-String -Path docs\skills\labview-vi-heap\references\connector-conpane.md -Pattern '^## 7\. R12 定案'
```
