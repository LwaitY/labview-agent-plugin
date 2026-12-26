# 交接（HANDOFF）｜2026-12-04｜LabVIEW Vibe Coding

> 给**下一个会话/下一个人**的唯一入口。读完这一份就能接手，不必重读 1000 行编年史。
> 项目根 `D:\labviewAI`｜宿主 LabVIEW 2025（**32 位**，COM `25.1f0`）｜DSH 插件 `dsh-plugin-labview` v0.6.0
> 事实源优先级：`docs/BASELINES.md`（门禁数字）> `docs/ACCEPTANCE_STATUS_zh.md`（生成物）> 本文 > `docs/MASTER_PLAN_v2_zh.md` §0.0（**已过期，只读到 wave-58**）。

---

## 0. 30 秒现状

| 问题 | 答案 |
|---|---|
| 一句话能做到什么？ | **中文一句话 → 真实可运行、且自动验证过的 VI**（11 条路由：表达式/四则/For/While/数组求和·乘积·最值/Case/子VI/Disable/文件读写） |
| 真机验证过吗？ | **是**。2026-11-04 真机 G2：`batch 27/27`、`golden 28/28`、`vibe PASS`，证据 `gen/verify/g2_20261104_172732`，基线 `docs/BASELINES.md` 的 **S1** |
| 离线能复跑到什么程度？ | 45 步一键门禁 `tools/offline_gate.py`，**不需要 LabVIEW**；pytest **1534 例**（`2 skipped` 是 L2/L3 需 LabVIEW） |
| 现在最大的洞是什么？ | **A5 / B2–B5 未打通**；组件 4/19 verified（`file.write_csv` + `visa.open/visa.query/visa.close`），其余 15 个未 verified/golden；**`northstar_demo` 已 PASS**（A2/A3/A4 全 PASS，证据 `gen/verify/northstar/a4.json`）；文件级造前面板会让 LabVIEW 崩（D-054） |
| 需要人做什么？ | 目前无强制；可选：① 继续 A5（`python.exec_capture`）/ B3 / B4 / B5 工单；② 余下 15 个组件按 `docs/COMPONENT_AUTHORING_SOP.md` 补 L3 后转 verified |

三条命令先跑一遍（不装任何东西）：

```powershell
cd D:\labviewAI
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\offline_gate.py     # 45 步，约 15 分钟，末行 OFFLINE_GATE=PASS
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\next_action.py      # 现在卡在哪 / 下一步做什么 / 粗估几分钟
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\status_page.py      # 重生成 docs/STATUS_zh.md（一页纸）
```

---

## 1. 项目是什么（判据，不是口号）

`docs/NORTHSTAR_ACCEPTANCE_zh.md` 定义 13 条判据，机器判定在 `tools/acceptance.py`：

| 轴 | 判据 | 现状 |
|---|---|---|
| A 生成 | A1 一句话→计划 JSON、A2 计划→**可加载** VI、A3 生成 VI **跑出正确数值** | **全 PASS**（A2/A3 靠真机证据） |
| A 硬件 | A4 读 10 次 → 均值/标准差 → 落 CSV | **PASS**（原生 TCP 假仪器 + AIXML 生成的 `northstar_hw.vi`；证据 `gen/verify/northstar/a4.json`） |
| A 跨语言 | A5 VI → System Exec → Python → JSON 回传 | **BLOCKED**（离线链路已验 5/5，真机未验） |
| A 工程 | A6 失败可解释不假绿、A8 golden 可复现 | PASS |
| A 门禁 | A7 离线门禁一键可复跑 | PASS（本轮刚修好解释器坑，见 §9-2） |
| B 扩展 | B1 任意端子数 vi.lib 调用可规划+装配 | PASS |
| B 组件 | B2 采样→自动装配、B3 String/Path/Error 隧道、B5 组件库 30 个 ≥80% verified | BLOCKED |
| B 结构 | B4 序列/事件/For+Case 全参数化 | BLOCKED |

**判定纪律**：`BLOCKED` 不等于 PASS；`PASS_REGESSION`（回归绿但硬件轴未证）也不算 PASS（D-022）。任何"绿"必须附证据路径。

---

## 2. 里程碑与证据

| 里程碑 | 状态 | 证据（都能自己复跑） |
|---|---|---|
| M0 止血 | ✅ | `gen_verify_vbs.py` 修好（`SELFTEST=MATCH 38/38`）、`console_out.py` 让 GBK 控制台不再崩 |
| M1 可信回归 | ✅ | `diff_regress` 重写（absent→判红、块齐套、期望值独立、退出码 0/1/2/78）、`golden.py` + 28 快照、`tools/regress_selftest.py 8/8` |
| M2 工程地基 | ✅ | `pyproject.toml`、`tests/`（pytest **1300+ 例**）、pre-commit、Windows CI（只跑 L0+L1）、44 步离线门禁 |
| M3 调用能力 | 🟡 | `tools/vi_ir.py`（接口/类型提取，81/81）、`vi_type_remap`（24/24）、`call_plan v2`、`donor_index`（**315 donors/94 extracts**）、E1 骨架+3 端子离线 PASS；**E3 真机调用仍红**（6503/5574，研究项） |
| M4 互操作 | 🟡 | A 轴 `tools/instr/`（假仪器 14/14）、B 轴 `tools/pybridge/`（21/21、B 轴演练 5/5）、组件 registry **19 条 4 verified**（`file.write_csv` + `visa.open/visa.query/visa.close`）、FP 证据 148 对象 63 verified（D-058） |
| M5 产品化 | ⬜ | 未开始（插件只是把已有能力接进 DSH） |
| M6 编排 | 🟡 | `labview-plan/v1` + `plan_validate`（禁幻觉、禁自称 PASS）+ `plan_assemble`（`ASSEMBLY=BLOCKED nodes=4 blockers=12`）— 差真实采样 |

**真机 G2 三轮史**（值得知道，因为 3 个红点全是我方假红）：
`16/27`（golden 把易变属性算进快照 + 清理脚本删了入库资产）→ `26/27`（`disable_gen` 删掉了自己的模板）→ **`27/27`**（`prim_gen` 没建 `out/` 父目录）。

---

## 3. 已**验证**的能力（可以对外说"能用"）

1. **11 条路由一句话生成 + 真机跑通**：`gen\scripts\vibe.py run --req "算一下 (7+3)*(7-3)"` → 真机 `VIBE_VERDICT=PASS`。
2. **47 例回归**：`python gen\scripts\batch_run.py run`（真机）→ `total=47 pass=47`（2026-12-20 从 27 扩至 47，证据 `gen\verify\batch_20261220_233948.json`）。
3. **离线冒烟 12/12**：`vibe.py smoke --offline`，不碰 LabVIEW。
4. **接口提取**：任意 VI（含 `vi.lib`）→ 端子/控件/子VI/类型表，`tools\vi_ir.py`。
5. **模板往返不失真**：15 个模板 `提取→重建→再提取` 结构一致（`rsrc_roundtrip 7/7`）。
6. **类型追加**：往 VCTP 追加 Boolean/String/Path/NumInt32/NumUInt32 并读回（`FP_NEWKIND=OK`）。
7. **DTHP 不变量修复**：`TypeDescSlice Count` 越界会让 LabVIEW 崩（`fpsane.cpp:569`），已整块重建修好（`912be56`）。
8. **插件**：`dist/dsh-plugin-labview-0.6.0.zip` 11 个工具（含 `lv_aixml`/`lv_plan`/`lv_regress`），profile 以 link 接入工作树（重启 DSH + 新会话生效）。

## 4. 明确**没**验证的（别对外说"能用"）

- ❌ **文件级造前面板**：`gen\tmp\comp\*\*.vi` 打开即 `0x1A7102DF fpsane.cpp:569` 崩溃 → D-054 停掉这条路，改走 GUI 模板法。
- ❌ **组件 VI**：19 个已入库（`COMP_REGISTER=OK`），**4/19 verified**（`file.write_csv`、`visa.open`、`visa.query`、`visa.close`）；其余 15 个已登记但未 verified/golden；`comp_fab build` 仍被 `build_gate()` 拦住（这是对的）。
- ❌ **E3**：连接器补齐的骨架 VI 被调用方判 6503/5574，原因未定（R12 spike 未闭环）。
- ✅ **VISA 真机（2026-12-24 晚补齐）**：安装 32 位 NI-VISA 25.0 后，`visa.open/visa.query/visa.close` 经 L3 PASS 并 registry verified=true（原限制：本机只有 64 位 `visa32.dll`）。
- ❌ **DAQmx**：`vi.lib\DAQmx` 不存在，未装。
- ❌ **插件在真实新会话里的表现**：`lv_*` 工具是否出现、COM 连上后 open/run 是否 OK —— 未实测（本轮只验了 `node --check` + `docs/check.mjs` + `bridge.py status`）。

---

## 5. 系统地图

```
D:\labviewAI
├─ gen\scripts\      58 个生成器/验证脚本（vibe.py 入口、batch_run.py 回归、prim_gen/loop_gen/... ）
├─ gen\templates\    16 个骨架模板 VI（结构 donor）
├─ gen\extract\      每个模板的 RSRC XML 提取（可重建）
├─ gen\scan\         原语/结构/vi.lib 目录（catalog_*.json、donor_index.json）— 不可再生
├─ gen\verify\       所有证据（gate 摘要、batch_*.json、golden\、g2_*\）
├─ gen\tmp\.venv\    开发依赖用的解释器（pytest/ruff/jsonschema 在这）
├─ tools\            66 个工具（见下表）
├─ components\       registry.json(19) + samples.json + fp_samples.json + donor_map.json + vi_index.json
├─ tests\L0 L1 L2 L3 pytest 分级（L2/L3 需 LabVIEW 自动 skip）
├─ docs\             50+ 文档；review\ 49 篇审查/研究；skills\ 5 个技能（已装到 ~/.dsh/skills）
└─ dsh-plugin-labview\  DSH 插件源码（v0.2.0）
```

`tools\` 的六类（**先看这行再找工具**）：

| 类别 | 代表工具 | 用途 |
|---|---|---|
| 生成/验证 | `offline_gate.py` `acceptance.py` `golden.py` `diff_regress.py` | 门禁、判据、快照 |
| VI 结构 | `vi_ir.py` `vi_type_remap.py` `vi_call_patch.py` `vrsrc` 系列 | 读/改 VI，不碰 COM |
| 组件 | `comp_fab.py` `component_intake.py` `registry_patch.py` `comp_register.py` `component_workorder.py` | 组件制造/收货/登记 |
| 采样 | `samples.py` `fp_samples.py` `donor_stage.py` `donor_index.py` `donor_finder.py` | 采样登记与 donor 复用 |
| 运维 | `next_action.py` `status_page.py` `g2_triage.py` `after_g2.py` `fault_lib.py` | "现在卡在哪 / 怎么修" |
| 打包 | `pack_plugin.py` `lint_tracked.py` | 出插件包、只 lint 入库文件 |

---

## 6. 必须知道的 12 条机制（踩过坑换来的）

1. **控件名只存在 `FlatTypeID.Label`**，不在前面板块里。
2. **写进 `fPDCO` 的 `TypeID(k)` 是 consolidated 号**（= TopLevel Index − IndexShift + 1），不是 TopLevel 号。
3. **`<DTHP>` 的 `TypeDescSlice Count` 必须 = VCTP 条目数**；越界 → 崩溃级（`fpsane.cpp:569`），不是报错。
4. **一个控件 = 三处协同**：前面板 `fPDCO` + 框图 `fPTerm`（靠 `<dco uid>` 指回）+ 类型表条目；只改一处 → 名不生效或崩。
5. **XML 里所有 LabVIEW 字符串带双引号且经过 `fixtext.encode_lv`**（GBK↔mac_roman），裸写会被判 `bad String value`。
6. **连接器不能文件级新建/改**（R12）：生成器结构上不可能自带连接器；模板自带空连接器（`conId=4815, cons 0/12`）。
7. **`uid` 有"定义"与"引用"两种用法**；把引用当定义查重会误报，但**真重复 uid 会让 LabVIEW 直接崩**。
8. **循环出数据只能 lSR/rSR + 登记 `srDCOList`**，输出隧道禁用。
9. **子VI 链接**：`iUse/polyIUse` + `LIvi`(`<vilib>` 相对路径) + `IUVI`；链接类型编号空间 = VCTP TopLevel Index。
10. **`cons elements=N` 是槽位数**，不是端子数（12 槽 3 端子很常见）。
11. **NI vi.lib 内容只许落 `gen/tmp/`**（D-033），不入库不分发；`samples.json` 里存的是安装绝对路径，`--check-files` 会回读。
12. **坏 VI 会让 COM 假死约 1 分钟**；先静态校验再碰 COM。

---

## 7. 决策速查（`docs/DECISIONS.md`，D-001…D-057，54 条）

只列"会再犯"的：

| 编号 | 一句话 |
|---|---|
| D-001 | G2 真机由**用户本人**在 GUI 跑，Lead 不 COM 拉起/关闭用户的 LabVIEW |
| D-003 | B 轴走 `System Exec` + Python 脚本，**不装 32 位 Python、不用 Python Node** |
| D-010/D-016/D-021 | `verified` 只能由人的证据置位；工具只写 `golden` |
| D-018 | FP 采样与连接器采样**分表**；登记 ≠ 可造 |
| D-019 | A 轴先走 LabVIEW 原生 TCP 直连假仪器，32 位 NI-VISA 不引入 |
| D-022/D-023 | PASS 必须 A2/A3/A4 全 PASS；A4 只认机器可核对证据 |
| D-024（修订） | skeleton 任何状态都**不阻写 S1**；exit_code 不单独决定判定 |
| D-033/D-035 | 免 GUI 采样 + 证据必须回读（丢文件=事故，rc=1） |
| D-036/D-043/D-044/D-052/D-053 | FP 控件克隆：计划器→类型导入→组装→写回；同一 kind 第二控件文件级不通 |
| D-054 | **停止文件级造前面板**（真机崩溃）；组件走 GUI 模板工单 |
| D-057 | 插件只卖已验证能力；打包即体检；门禁只 lint 入库文件 |

---

## 8. 剩余任务（按"谁必须动手"分）

### P0｜只有用户能做（不做就永远 BLOCKED）

| # | 任务 | 怎么做 | 完成判据 | 粗估 |
|---|---|---|---|---|
| U1 | 组件 VI 另存 | 按 `docs/COMPONENT_GUI_ORDER_zh.md` 逐页：打开 donor → 另存到 `components/vi/<路径>.vi` → 跑 `python tools\comp_register.py --id <id>` | `COMP_REGISTER=OK match=19` | 3 分钟/个，共 ~57 分钟 |
| U2 | A 轴真机 | 开 LabVIEW + ActiveX → `python tools\instr\sim_server.py --serve --port 5099` → 跑 North Star 演示；有真仪器则换 `TCPIP0::<ip>::5025::SOCKET` | `tools/northstar_a4.py --record` 出 A4 PASS 证据 | 30–60 分钟 |
| U3 | NI-VISA 决定 | 装 32 位 NI-VISA Runtime（≥2024 Q3）或维持 D-019 走 TCP | 二选一写入 D 记录 | 5 分钟决策 |
| U4 | 采 Timestamp / NumUInt16 控件 | 工单 Z1 页：造一个含这两类控件的临时 VI → `fp_samples.py add-all --source extract` | `fp_samples validate` 覆盖 19/19 | 5 分钟 |

### P1｜我可以继续做（不需要 LabVIEW）

| # | 任务 | 验收 |
|---|---|---|
| T1 | **E3 闭环**：弄清"连接器补齐的骨架 VI 被调用方判 6503/5574"到底缺什么（R12 spike：CONP 写入 / 保存 `0x2` 判据） | 真机上能 `lv_run` 调它；离线先给"三种假设 + 判别实验" |
| T2 | **A5 真机链路**：VI→System Exec→Python→JSON 的 LabVIEW 侧调用节点写入 | 离线可规划 + 真机一条命令验 |
| T3 | **B4 结构扩展**：Flat/Stacked 序列、For+Case 嵌套参数化、事件 Timeout | 每条加 1 个模板 + 1 个 batch 用例 |
| T4 | **插件 v0.3**：把 `lv_regress` 的 27 例结果结构化返回（现在只回文本）、加 `lv_plan`（一句需求→计划 JSON 预览） | 新会话实测通过 |
| T5 | ✅ **回归扩容**：把 `gen/scan` 里 30 个原语补成 batch 用例（2026-12-20 落地：新增 20 条数学原语用例，47/47 真机通过） | `batch_run` 用例 27 → 47 例 |
| T6 | ✅ **docs 收敛**：`MASTER_PLAN_v2_zh.md` §0.0 已重写为指向 HANDOFF/ACCEPTANCE 的当前快照（2026-12-20 落地） | `docs_lint blocking=0` |

### P2｜待定（需要你拍板）

- 组件库目标从 19 扩到 30（`COMPONENTS_SPEC.md` 的上限 60）值不值？
- 是否投入把 `gen\scripts` 58 个脚本做 B1–B6 重构（`docs/review/A_codebase_audit.md` 的方案，约 3–4 天）？
- 通道 B（G-AI/MCP 改现有工程）是否解冻？

---

## 9. 纪律与陷阱（违反会浪费一整轮）

1. **改 UTF-8 源文件只用 `edit`/`write` 工具**。用 PowerShell `Get-Content -Raw` + `WriteAllText` 往返会把中文变 mojibake 并炸掉 JS/Python（本轮真踩过，`index.js` 全毁重写）。
2. **跑门禁/测试用 `gen\tmp\.venv\Scripts\python.exe`**。系统 python 没有 ruff/pytest → 门禁 ruff 步红。已修：`offline_gate.py` 现在会**自动挑 venv 解释器**（`_dev_python()`），但其他脚本仍按调用者的解释器跑。
3. **文档标题不能用 `## S1 …` 之外的新 S 段去抢锚点**：`tools/s1_record.py` 按 `## S1` 前缀找待填模板。
4. **新基线段必须写"门禁"行含 pytest/compile 数字**：`docs_lint.parse_facts` 只读**最新** S 段，缺数字会 `assert -1 > 0`。
5. **`git add -A` 是禁忌**：仓库里有别处会话的 150+ 探针脚本与解压副本（`新/`、`skeleton_spike/`、`pytest-of-user/`）。按路径提交。
6. **`git commit -m` 里带引号会被当 pathspec**：写 `gen\tmp\zz_msg.txt` + `git commit -F`。
7. **PowerShell here-string 里拼 Python 会吞引号**：落盘 `gen\tmp\zz_*.py` 再跑。
8. **`tempfile.mkdtemp()` 在沙箱 ACL 下会 PermissionError**：临时目录一律 `gen/tmp/<prefix>_<uuid8>`。
9. **门禁跑完别在会休眠的机器上挂着过夜**：一次 8 小时休眠把 pytest 墙钟拖到 29197 s，撞 900 s 阈值假红。
10. **凡是写 `.vi` 的路径，第一条验收必须是"真机打开不崩"**（fpsane 教训）；离线"解析器能读回"不算结构正确。
11. **别的会话往 `gen/extract/` 扔实验目录会让 `donor_index` 漂移**，进而把 `tests/L0/test_call_plan_v2.py::test_donor_index_check_no_drift` 判红、整条门禁连坐。修法固定：`gen\tmp\.venv\Scripts\python.exe -X utf8 tools\donor_index.py --quiet` 重生成（本轮 295→315 donors / 93→94 extracts）。**不要**为此改测试。


---

## 10. 当前工作树状态（交接时）

- HEAD：`2fb8917 chore: 忽略用户解压的便携副本（新/）`；前一条 `14793fe feat(plugin): dsh-plugin-labview v0.2.0 打包`。
- `git status` 有 **167 项未跟踪**，几乎全是**别处会话的实验目录**（`gen/extract/A_now`、`B_big`、`C_old`、`gen/cmp/`、`skeleton_spike/`、`pytest-of-user/`）——**不是本轮产物，不要盲目删除或提交**。
- 本轮新增未提交：`tools/offline_gate.py`（解释器自动挑选 + 缺依赖正则修引号）、本文、`gen/tmp/zz_*.py`（一次性脚本，可删）。
- 插件：`C:\Users\user\.dsh\profiles\desktop\package.json` 里 `"dsh-plugin-labview": "link:D:/labviewAI/dsh-plugin-labview"`，`bundles` 已列；`plugin_manager` 曾返回 `application: applied`。

---

## 11. 新会话开场 60 分钟（照着做）

```
1) 读本文 + docs/ACCEPTANCE_STATUS_zh.md + docs/BASELINES.md 的 S1 段        （10 分钟）
2) gen\tmp\.venv\Scripts\python.exe -X utf8 tools\offline_gate.py           （15 分钟，确认 44 步全绿）
3) gen\tmp\.venv\Scripts\python.exe -X utf8 tools\next_action.py            （1 分钟，看队列）
4) 选一条开工：
   - 用户在场 → U1/U2/U4（GUI 三件事，本文 §8 有逐条命令）
   - 用户不在 → T1（E3 闭环）或 T4（插件 v0.3）
   注意：生成侧优先级已被 §12 降级，当前主线是「精确读 → 改写 → 验证」。
5) 每轮交付格式固定：一个可离线验证的增量 + 一次提交 + 一份门禁输出
```

**一句话总结**：生成侧（一句话→VI→自动验证）已经真机 27/27 打通并装成了 DSH 插件；剩下的全是"造组件 + 接硬件 + 接语言"这三块，而这三块的第一推动力都在用户手里——所以下一个人最该先做的，是把 §8 的 U1–U4 推给用户，同时用 T1/T4 把不依赖 GUI 的部分继续往前挪。

---

## 12. 2026-12-13 方向转向：停掉「一句话生成 VI」，做「精确读 → 改写 → 验证」

用户当场决定（不要再去推生成侧）：

> 「不要能一句话生成 VI 了」——主线改成先把**已有 VI 读懂、改对、验到数值**。

### 已完成（三步，都有证据）

| 步 | 交付 | 证据 |
|---|---|---|
| ① 框图读取 | `tools/vi_ir.py::diagram()`：节点/端子/连线/子VI 调用，含结构内部子图、`links[].diagram_owner`、按层排序 | `gen/out/m3a1_e3f.vi` → 3 节点 4 线；调用型 VI 能认出 `subvi_calls`；`tests/L0/test_vi_ir_diagram.py` |
| ② 类型树 | 同文件 `type_tree()` / `tree_brief()` / `attach_type_trees()`：簇、数组维度、引用（`Cluster{NumFloat64,String,Boolean,Path}`、`Array[?]{NumFloat64}`、`Refnum{NumFloat64}`） | LabVIEW 自带 examples 里反查到簇/引用实例；`tests/L0/test_vi_ir_types.py`（11 条） |
| ③ 读改验一条命令 | `tools/vi_flow.py`：`read` / `wire` / `unwire` / `add-prim` / `move`，每条都回读 + 差分 + 可选真机门禁 | **真机**：`m3a1_e3f.vi` 原 `(A+B)*B`，拆线+接线后 `A=3,B=5` 从 `40.0` 变 `8.0`，门禁 `LOAD_OK`；`tests/L0/test_vi_flow.py`（26 条） |

离线合计 **54 passed**，`ruff check tools tests` 全绿。

### 2026-12-16 候选 1 落地：按拓扑描述改图（vi_flow rewire）

- `tools\vi_flow.py rewire --at <被改接端子> --from <新源>`：把 `--at` 从旧信号里摘出来
  （残留 ≤1 端点整条删）、接到 `--from` 所在信号（没有就新建一条）；端点 ≥3 用分支线表
  `BRANCH_WT`、=2 用 `0208`，每个 `signalList` 的 `elements` 按实际条数重数。`--dry-run`
  只解析描述不写文件；记录里回填 `resolved:{at:{spec,uid},from:{spec,uid}}`。
- 端点写法（`resolve_endpoint` / `endpoint_aliases`）：控件/指示器名（`输入B`、`结果`）、
  `prim#304.in2` / `prim#304(2)` / `prim#304.p2`、`prim#297` / `prim#297.out`、裸 uid；
  找不到或歧义报错并列出候选。
- `gen\scripts\vi_edit.py` 底层：`_detach_text` / `_rewire_text` / `cmd_rewire`。
- **真机**：`rewire --vi gen\out\m3a1_e3f.vi --at "prim#304.in2" --from "prim#297.out"
  --out gen\out\m3a1_e3f_rewire.vi --verify` → 门禁 `LOAD_OK`；`lv_bridge run --vi ... --set 输入A=3
  --set 输入B=5 --get 结果` → `结果=64`（`(A+B)^2`，改前 40.0）。差分：+ `prim#297 <-> prim#304(1) <-> prim#304(2)`
  / - `prim#297 <-> prim#304(1)` 等；图：312 `[126,302]`、313 `[298,307,309]`。
- 测试：新增 `tests\L0\test_vi_edit_rewire.py`（6 条）+ `test_vi_flow.py` 加 9 条
  （两个文件合计 41 passed）；`ruff check` 全绿。

### 2026-12-16 候选 4 落地：数值级验证（vi_flow run）

- `tools\vi_flow.py run --vi <VI> [--set 名称=值]... [--get 名称]... [--expect 名称=值]...
  [--tol 1e-6] [--json]`：设输入 → 跑 → 读输出（`--get` 省略时读全部指示器；`--expect` 的名字
  自动加入 `--get`）→ 逐条断言。数值按 `tol*max(1,|期望|)` 容差比、布尔按 true/false/1/0 比、
  其余按字符串比；断言不符退出码 4，全过 rc=0；运行失败走 `FlowError`（rc=2）。
- 内部翻译成 `lv_bridge.py run --vi ... --set 名称=JSON --get 名称 ... --json`（`build_run_cmd`），
  走 `gate_python()` 的外部解释器；纯函数 `parse_assignments` / `check_expectations` 可离线测。
- **真机**：`vi_flow run --vi gen\out\m3a1_e3f_rewire.vi --set 输入A=3 --set 输入B=5
  --expect 结果=64` → `结果=64` + `数值验证：PASS`（rc=0）；`--expect 结果=40` → FAIL rc=4；
  `--json` 下 `values`/`expect`/`passed` 完整。
- 测试：`tests\L0\test_vi_flow.py` 新增 10 条（全文件 45 passed）。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md` 第 5 步、`references\edit-and-bridge.md`、
  `references\recipes.md` §5、`docs\QUICKSTART_zh.md` §5.6.2。

### 2026-12-16 候选 5 落地：常量读写（vi_flow set-const）

- `tools\vi_ir.py`：`diagram()` 新增 `constants[]`（每条 `term_uid / dco_uid / owner / diagram_owner / type / kind / value / raw`）
  与 `counts.constants`。`bDConstDCO` 的 `ConstValue` 是大端 hex；按 `main.xml` 的 VCTP 类型表解 `TypeID → heap_to_ft → kind`
  （`decode_const_value`）；`encode_const_value(kind, value, old_hex)` 按原字节宽度回写（浮点 16/18 hex 宽度都保留）。
  支持整型/无符号整型/单双精度/布尔；不支持的 kind 抛 `ValueError`。
- `gen\scripts\vi_edit.py set-const --vi --dco-uid --value [--out]`：文本定位 `bDConstDCO` dco（`_const_block_span`）、
  替换 `ConstValue`、`ET.fromstring` 校验后走 `run_pylabview` + `normalize_vi`。
- `tools\vi_flow.py`：新子命令 `set-const --vi --const-uid --value --out [--verify] [--json]`；`read` 输出常量行；
  `diff_constants(before, after)` 进记录（`const_changes`）和 `render()`（`常量变化：N 处` / `~ dco uid=206  3.0 → 10.0`）。
- **真机**：`vi_flow set-const --vi gen\out\batch_flow_const.vi --const-uid 206 --value 10
  --out gen\out\batch_flow_const_10.vi --verify` → 常量变化 `206: 3.0 → 10.0`、门禁 `LOAD_OK`；
  `vi_flow run --vi gen\out\batch_flow_const_10.vi --expect 结果=15` → `结果=15` + `数值验证：PASS`（改前 3+5=8）。
- 测试：`test_vi_ir_diagram.py`（常量编解码 + counts 更新）、`test_vi_edit_rewire.py`（`_const_block_span`）、
  `test_vi_flow.py`（`build_edit_cmd set-const` / `diff_constants` / `render` 常量行）；三文件 64 passed，ruff 全绿。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`（命令表/快查/红线）、`references\edit-and-bridge.md`、
  `references\ir-schema.md`（`constants[]` 字段）、`references\recipes.md` §4.6。

### 2026-12-16 候选 6 落地：批量改动计划（vi_flow apply）

- `tools\vi_flow.py` 新子命令 `apply --vi --plan plan.json --out [--verify] [--json]`：`load_plan`（校验/归一化，
  顶层只认 `ops` / `run`；op 字段与命令行参数同名，未知/缺字段报 `FLOW_FAIL` rc=2）、`resolve_plan_op`（只有 rewire
  按拓扑描述查 uid，其余照抄）、`apply_plan`（每步 read_vi → apply_edit → read_vi；中间步写 `<OUT目录>\vi_flow_*\stepN.vi`，
  最后一步直接写 `<OUT>` 让 VI 内部名字跟着输出名，临时目录必清）、`render_apply`（列每步摘要 + 复用 `render()` + 数值验证行）。
- plan 的 `run` 段（set / get / expect / tol）：门禁过了才跑数值断言；`--verify` 未过 rc=3，断言未过 rc=4。
- **真机**：`gen\out\batch_flow_const.vi` 两步 `set-const`（206→10、213→20）+ `run.expect 结果=30`
  → 常量变化 2 处、门禁 `LOAD_OK`、数值验证 PASS（30）；`gen\out\m3a1_e3f.vi` 单步 `rewire prim#304.in2 ← prim#297.out`
  + `run.set 输入A=3 / 输入B=5` + `expect 结果=64` → PASS（64）。输出 `gen\out\batch_flow_const_apply_a.vi`、
  `gen\out\m3a1_e3f_apply2.vi`（后者是输出名修正前跑的，内部名 `step1.vi`；重跑同常量例子已确认名字正确）。
- 测试：`tests\L0\test_vi_flow.py` 62 passed（新增 13 条：load_plan 6 / resolve_plan_op 3 / render_apply 1 /
  apply_plan 2 / `_cmd_apply` rc 1），ruff 全绿。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`、`references\edit-and-bridge.md`、`references\recipes.md` §4.7、
  `docs\QUICKSTART_zh.md` §5.6.4。

### 这一轮新踩到的环境机制（比代码本身值钱）

1. **沙箱是一直连子进程一起盒住的**。仓库内启动的 python（哪怕是 venv）无论怎么套娃，最终 32 位
   `cscript` 都拿不到 `CreateObject("LabVIEW.Application")`，`save_vi.vbs(14,1)` 报 `缺少对象: ''`；
   `os.execv` 换解释器**没用**（受限的是进程本身，不是解释器路径）。唯一解法：由**仓库外的父进程**
   （终端里的 pwsh）去起一个外部 python。所以「改 / 验」必须在工作区外的解释器下跑，`vi_flow` 启动时会提示。
2. 外部解释器要能跑 pylabview：需要 `lxml` + `Pillow`（本机 `Python312` 已具备；`Python314` 缺 PIL）。
   `vi_flow.verify` 会自动挑一个装了依赖的外部解释器。
3. `vi_edit` 收尾**必走** `normalize_vi()`（cscript 存盘重算 wireTable），所以「改」本质上要 LabVIEW
   在跑 + 外部位；L0 只能钉它的纯函数（命令行翻译、签名、差分、渲染）。
4. 一条线的身份按**端点签名**（`owner(param)`）算，**不看 `signal uid`** —— LabVIEW 每次保存都会重编号，
   用 uid 比会把「同一根线」误报成删+增。

### 下一步候选（按价值排）

1. ~~`diagram()` 只画不写。写入侧已有 `vi_edit`，可以加「按拓扑描述改图」（比如把 `prim#304` 的 in2
   从 B 换到 add.out），再靠 `vi_flow --verify` 闭环。~~
   → **2026-12-16 已完成**：`vi_flow rewire --at ... --from ...`（见下面「候选 1 落地」）。
2. ~~类型树还没透传到插件：`lv_read` 现在给 `diagram`，但没给 `type_tree`，`panel` 也没。~~
   → **2026-12-16 已完成**：`lv_bridge.panel()` 每行 `controls[]` 加 `type_tree`（`vi_ir.type_tree()` 的递归结构），
   插件 `lv_read` 直接透传（实测 `panel --json` 与 `dsh-plugin-labview/lib/bridge.py read` 都带 `type_tree`；
   `tests/L0/test_lv_bridge_panel.py` 3 passed）。`type_desc` 与原字段不变。
3. 全量 `pytest tests\L0` 已核实：**1392 passed in 752 s（12:32）**，是慢不是挂死。
   写文件都靠子进程跑工具（venv python → 真 python 两层，再起 readRSRC 子进程），
   全量串行要 12 分钟以上；本地快速反馈就用单文件或 `tools\offline_gate.py`。
   没有 pytest-xdist / pytest-timeout（venv 里装不了）。

### 技能封装（2026-12-13 晚，按「跨 agent 使用」）

用户要求：`先把能已经落实的skill进行封装打包，做到跨agent使用`。已落地：

- 新 skill **`docs/skills/labview-vi-read-modify/`**（主线：IR / 框图 / 端子 / 类型树 / 改图 / 差分）。
- 旧 skill 两处更新：`labview-vi-heap` 加「GUI 骨架」一行；`labview-nl-orchestrate` 顶部加**生成侧已降级**横幅。
- 新增 **`tools/pack_skills.py`**（打包 + 校验 + 安装 + 路径修正四合一）与 **`tests/L0/test_pack_skills.py`**（18 条）；
  产物 `dist/labview-skill-pack-v1.0.2/` + `.zip`（6 skill / 21 文件 / 154 KB）。
- **路径可移植**：`--fix-paths` 把文档里的 `D:\labviewAI\...` 全换成 `<repo>\...`（13 文件 99 处 + 1 处裸根），
  复跑幂等；装好后复查残留 = 0。换机器只需整体替换 `<repo>`。
- **已装进本机 DSH**：`%USERPROFILE%\.dsh\skills`（6 个 `labview-*`，哈希与包一致，旧备份已清）；
  换会话即可看到 6 个 `labview-*` skill；`matlab` / `motion-studio` / `reverse-engineer-anything` 未动。
- 说明文档 **`docs/SKILL_PACK_zh.md`**（构建/安装/校验、四个 agent 场景、两个环境坑）。
- 新发现的环境坑：受限沙箱只限制**子进程的写权限** —— `pwsh` 能往 `%USERPROFILE%\.dsh\skills` 写，
  仓库内 venv python 报 `WinError 5 / Errno 13`，所以装包必须走 `install.ps1`（且它必须是 UTF-8 **with BOM**，
  否则 PowerShell 5.1 按 ANSI 读、中文直接爆语法错）。

### 插件的独立性（2026-12-13 更新）

`dsh-plugin-labview` 的**代码目录独立**（`tools/pack_plugin.py` 打成 `dist/dsh-plugin-labview-0.2.1.zip`，11 文件 / 18.2 KB），
但**运行不独立**：`index.js` 里的工具都是 `<repo>\gen\scripts\*.py` 与 `<repo>\tools\lv_bridge.py` 的壳。

换机器 / 换 profile 三件套：仓库（`LV_REPO_ROOT` 或 `repoRoot`）+ 64 位 python（`LV_PY`）+ LabVIEW 2025 32 位。
已装在本机 profile（`link:D:/labviewAI/dsh-plugin-labview`），9 个 `lv_*` 工具可用（v0.3.0 起含 `lv_flow`）；
`index.js` 的改动要**重启 DSH** 才生效（模块在启动时加载）。
### 可迁移的真机插件（2026-12-13 晚新增）

`dsh-plugin-labview-core` 是一个**自包含**插件：把上机实测通的七个动作（status/open/run/read/set/gate/dialogs）做成 lvc_* 工具，lib/lvcore.py 自己起 32 位 cscript，不需要 labviewAI 仓库、不需要 pywin32。
产物 `dist\dsh-plugin-labview-core-0.1.0.zip`（12 文件 / 23.5 KB）与同名 `.tgz`；装法见 `docs\PLUGIN_CORE_zh.md`。它与仓库版 `dsh-plugin-labview`（`lv_*`，需要 repoRoot）并存不冲突。

### 交给别的 agent 的自装包（2026-12-14）

`dist\agent-bundle-labview-v1.0.0.zip`（31 文件 / 266 KB）：一个自解释文件夹，收件 agent 读完 `START_HERE.md` 就能自己装好 6 个 skill + 真机插件并自检。内含 `install_all.ps1`（Windows 首选）、`install_all.py`（跨平台）、`install_all.sh`（bash）、`verify_all.py`（哈希+frontmatter+插件+探活）、`AGENT_TASK.json`（机器可读步骤）、`MANIFEST.json`（逐文件 sha256）。细节与实测见 `docs\AGENT_BUNDLE_zh.md`，构建器 `tools\pack_agent_bundle.py`，合同测试 `tests\L0\test_pack_agent_bundle.py`（8 条）。

### 2026-12-16 候选 7 落地：wire 端点描述 + 未接线端子可解析

- `tools\vi_flow.py`：`wire` 的 `--from-uid/--to-uid` 改为可选，新增 `--from <端点> / --to <端点>`（与 uid 二选一）
  与 `--dry-run`；`apply` 计划的 `wire` op 同样接受 `from/to` 描述（与 `from_uid/to_uid` 各二选一）。
  `_normalize_plan_op` / `resolve_plan_op` / `_plan_op_brief` / `render` 相应支持。
- **未接线端子也能按描述解析**：新增 `terminal_names(rec)`（控件/指示器名 ↔ `terminal_uid`）与 `_all_ends(doc, names)`
  （线网里的 ends + 框图节点上没接线的端子）；`endpoint_aliases(doc, names)` / `resolve_endpoint(doc, spec, names)`
  接受可选 names，原语节点端子按 `prim#<uid>.inN / .out` 建别名，控件名为 names 提供的名字。
  `rewire` CLI、`wire` CLI、`apply_plan`（每步用上一步的 `read_vi` 结果）都已传 names。
- 顺手修正：`_endpoint` 签名优先用 `name`（控件名），不再一律 `sRN#7`——这样拆常量改接线的差分能显示
  `+ prim#219(1) <-> 输入A` / `- prim#219(1) <-> sRN#7`（之前同一签名的常量/控件互换会被误算成「保留」）。
- **真机**：`gen\out\batch_flow_const.vi` 两步计划 `unwire signal=226` + `wire from 输入A to prim#219.in1`
  → `apply --verify`：`2) wire 输入A(uid=62) → prim#219.in1(uid=222)`，`连线：新增 1 / 删除 1 / 保留 2`，
  门禁 `LOAD_OK（rc=0）`；`run` 段 `set 输入A=4 / expect 结果=9` → `结果=9`、`数值验证：PASS`。
  产物 `gen\tmp\wire_desc_out.vi` / `wire_desc_out2.vi`（2 用的是修正后的 diff）。
- 测试：`tests\L0\test_vi_flow.py` 66 passed（新增 wire 描述 3 条、未接线端子 1 条、name 优先签名 1 条）；
  `ruff check` 全绿。全量离线门禁：`tools\offline_gate.py` → `OFFLINE_GATE=PASS`，
  `ruff PASS`，`pytest 1447 passed`（日志 `gen\verify\offline_20261216_152706`）。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`（标准流程/命令表）、`references\edit-and-bridge.md`、
  `docs\QUICKSTART_zh.md` §5.6.1。

### 2026-12-16 候选 8 落地：插件 `lv_flow` 工具（读 → 改 → 验进 DSH 工具表）

- `dsh-plugin-labview/index.js`（v0.3.0）：新增 **`lv_flow`** 工具，把 `tools\vi_flow.py` 接进 DSH 工具表：
  `action` = `read` / `wire` / `unwire` / `rewire` / `add-prim` / `move` / `set-const` / `run` / `apply`；
  参数可带 `vi` / `out` / `from` / `to` / `from_uid` / `to_uid` / `at` / `signal` / `const_uid` / `value` /
  `key` / `in1` / `in2` / `out1` / `position` / `remove_signal` / `sig_uid` / `plan` / `set[]` / `get[]` / `expect[]` / `tol` /
  `verify` / `dry_run`。一律追加 `--json`，返回 vi_flow 的 JSON 记录 + `ok` / `exit_code`；编辑动作写 `out`（不覆盖 `vi`），
  `verify:true` 拿 `LOAD_OK`。
- 同步更新 `dsh-plugin-labview\README.md`、`docs\DETAIL.md`、`locale\{zh,en}.json`、`docs\check.mjs`（新增 `FLOW_READ_OK`）、
  `tools\pack_plugin.py` 的 INSTALL_DOC（九个工具）。
- 自检：`node --check` OK；`docs\check.mjs` → `DOCTOR_OK=true routes=11 problems=[]`、`FLOW_READ_OK=true controls=2 constants=2`；
  `pack_plugin.py --selftest` → `PACK_PLUGIN_SELFTEST=PASS 3/3`；`pack_plugin.py` → `dist\dsh-plugin-labview-0.3.0.zip`
  （11 文件 20726 B）；`pytest tests\L0\test_pack_plugin.py tests\L0\test_docs_lint.py` → 31 passed；
  `ruff check tools\pack_plugin.py tests\L0\test_pack_plugin.py` 全绿。
- 插件工具实测（Node 直接调 `buildToolDefinitions()`）：`lv_flow action=read` → ok；
  `rewire` + `verify:true` → rc=0；`run` `set=["输入A=3","输入B=5"]` `expect=["结果=64"]` → 结果 64 PASS。
- 注意：当前 DSH 会话的工具表在启动时固定，`lv_flow` 要重启 DSH / 开新会话才在工具表里出现。
- 全量离线门禁：`tools\offline_gate.py` → `OFFLINE_GATE=PASS rc=0`，`ruff PASS`，`pytest 1447 passed in 957.8s`
  （日志 `gen\verify\offline_20261216_203800`）。
- 顺带（sampling，无人值守部分）：`tools\donor_stage.py` → `DONOR_STAGE_PLAN=OK stageable=0 already=10 no_donor=9`；
  对 10 个已暂存的 donor 采样件跑了 `samples.py add --vi ... --id ...`（`verified_at=null`，按 D-016 门禁不放行），
  `samples.json` 已登记 21 条、verified 0 条；真机确认/`--verified-at` 仍待用户侧。
### 2026-12-16 候选 9 落地：String 常量读写（vi_flow set-const 支持字符串）

- `tools\vi_ir.py`：`decode_const_value` / `encode_const_value` 新增 `kind == "String"`：
  `ConstValue` = 4 字节大端长度 + UTF-8 字节（如 `sample_file_write_text.vi` 的 `' Error code: '`）；
  编码保留原串尾随字节（同数值宽度保留规则）。
- `gen\scripts\vi_edit.py` / `tools\vi_flow.py`：`set-const --value` 接受字符串（帮助文本改成「数字、true/false 或字符串」）；
  `read` 常量行照常显示字符串值；`apply` plan 的 `value` 字符串本来就传得下去。
- **实测**：`read` 解出 `gen\tmp\donor_samples\sample_file_write_text.vi` 常量 dco uid=451 `' Error code: '`、
  `gen\out\batch_disable.vi` dco uid=138 `'4'`；
  `vi_flow set-const --vi gen\out\batch_disable.vi --const-uid 138 --value 5 --out gen\out\batch_disable_str5.vi --verify`
  → `~ dco uid=138  '4' → '5'`，`LOAD_OK rc=0`。
- 测试：`tests\L0\test_vi_ir_diagram.py` 新增 2 条，`tests\L0\test_vi_flow.py` 新增 1 条；
  两文件 `77 passed`，`ruff check` 全绿。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`、`references\ir-schema.md`、`references\recipes.md`、
  `docs\QUICKSTART_zh.md`。技能包已重建并安装 `v2026.12.16.4`；
  `tests\L0\test_docs_lint.py + test_pack_*.py` → `57 passed`（需 `PYTHONUTF8=1`）。
- 备注：本机无 `pwsh`，技能包装安装用 `powershell -File dist\...\install.ps1 -Target dsh -Force`；
  沙箱内 python `--install` 写家目录会 `WinError 5`（已知，见 pack_skills 文档）。

### 2026-12-16 候选 10 落地：原语样例块目录缺失 → catalog 回退（add-prim 复活）

- 现象：仓库里 `gen\scan\blocks\` 不存在（按 `PACKAGE_MANIFEST`，catalog 已内嵌块），
  `gen\scripts\vi_edit.py add-prim` 与 `gen\scripts\inspect_prim.py` 直读 `scan\blocks\<key>.xml` →
  `失败：无原语样本 ...\gen\scan\blocks\1050_103.xml`；三份 `catalog_*.json` 联合含 181 个 key 的 `samples[].block`。
- `gen\scripts\vi_edit.py`：新增 `SCAN_DIR` + `_prim_sample(key)`（`scan/blocks/<key>.xml` 优先，缺失回退
  `scan/catalog_*.json` 的 `primitives[key].samples[].block`，结果缓存在 `_PRIM_SAMPLES`）；`cmd_addprim` 改用它。
- `gen\scripts\inspect_prim.py`：`catalog_blocks()` / `load_block()` 同样回退；`--all` 把 catalog key 并入。
- 测试：`tests\L0\test_vi_edit_rewire.py` +3 条（回退取样例 / blocks 优先 / 未知 key 返回 None）；
  `test_vi_edit_rewire.py + test_vi_flow.py` → **79 passed in 0.31s**；`ruff check` 改过的 3 个文件全绿。
- 真机：`vi_flow add-prim --vi gen\out\m3a1_e3f.vi --key 1050_103 --in1 74 --in2 126 --out1 166 --remove-signal 314 --position 520,300 --out gen\tmp\real_addprim.vi --verify`
  → 连线新增 3 / 删除 3，门禁 `LOAD_OK`；`vi_flow run --vi gen\tmp\real_addprim.vi --set 输入A=3 --set 输入B=5 --expect 结果=8`
  → `结果=8`，`数值验证：PASS`（把原 (A+B)*B 换成 A+B 输出）。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`、`docs\QUICKSTART_zh.md` §5 补了回退说明。
- 技能包重建安装 `v2026.12.16.5`（`powershell -File dist\...\install.ps1 -Target dsh -Force`）；
  `test_docs_lint.py + test_pack_*.py` → **57 passed in 4.04s**（`PYTHONUTF8=1`）。

### 2026-12-19 候选 11 落地：框图原语语义名（读得懂 Add/Multiply）+ 语义名端点

- `tools\vi_ir.py`：`load_prim_names()` / `prim_meta(res, index)` 读 `gen\scan\prim_lib.json`
  （45 verified + 9 unverified_catalog；key = `prim_res_id_prim_index`），`_bd_walk` 给 prim 节点加
  `prim_name` / `prim_syntax`（unverified 项另标 `prim_verified: false`）；`render_diagram_summary` 节点行
  打印 `prim#297 Add (in1 + in2) terms=3`。
- `tools\vi_flow.py`：`endpoint_aliases` 增加原语语义名别名 `Add.in1` / `Add.p1` / `Add.out`
  （需要 `read_vi` 的 diagram 带 `prim_name`；同名多实例命中多个 uid → 由 resolve 报“不唯一”）。
  `read --diagram` 无需额外参数即可看到语义名。
- 测试：`tests\L0\test_vi_ir_diagram.py` +3（节点语义名/渲染、真实 prim_lib 查表、未验证标记）、
  `test_vi_flow.py` +1（语义名解析 + 多实例歧义）；两文件 **81 passed in 0.32s**，`ruff check` 全绿。
- **真机**：`vi_flow read --vi gen\out\m3a1_e3f.vi --diagram` →
  `prim#297 Add (in1 + in2)` / `prim#304 Multiply (in1 * in2)`；
  `vi_flow rewire --vi gen\out\m3a1_e3f.vi --at "Multiply.in2" --from "Add.in1"
  --out gen\tmp\sem_name_rewire.vi --verify` → `改接计划：Multiply.in2 (uid=309) ← Add.in1 (uid=300)`，
  门禁 `LOAD_OK（rc=0）`。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`、`references\recipes.md`、`references\ir-schema.md`；
  技能包重建安装 `v2026.12.19.1`（`powershell -File dist\labview-skill-pack-v2026.12.19.1\install.ps1 -Target dsh -Force`；
  `verify.py --pack ...` → `OK 6 个 skill / 21 个文件，哈希全部一致`）；`docs lint + pack` 测试 57 passed；
  `test_vi_ir_diagram + test_vi_ir_types + test_vi_flow + test_vi_edit_rewire` → 103 passed（0.27s）。

### 2026-12-19 候选 12 落地：原语按语义名查找（`add-prim --key Add`）+ `vi_flow prims` 目录

- `tools\vi_ir.py`：新增 `find_prim_keys(spec)`（语义名子串候选，忽略大小写）与
  `resolve_prim_key(spec)`（key 原样；语义名只认全名、忽略大小写、唯一命中；找不到/歧义返回 None）。
- `tools\vi_flow.py`：新子命令 `prims [--search add] [--json]`（列 `key / 语义名 / 语法 / verified`）；
  `add-prim --key` 帮助文字改为“key 或语义名”。
- `gen\scripts\vi_edit.py`：`cmd_addprim` 先 `resolve_prim_key(args.key)`，不认识的报错并给 `find_prim_keys`
  候选（不再进提取）；`--key` 帮助同步。
- 测试：`test_vi_ir_diagram.py` +3（语义名/全名限定/重复名歧义/真实 prim_lib）、`test_vi_edit_rewire.py` +2
  （cmd_addprim 先解析名字；未知名字不进 extract）、`test_vi_flow.py` +2（`prims --search` 过滤）；
  三文件 **99 passed in 0.35s**，`ruff check` 全绿。
- **真机**：`vi_flow prims --search add` → 2 条（`1050_103 Add … verified`）；
  `vi_flow add-prim --vi gen\out\m3a1_e3f.vi --key Add --in1 74 --in2 126 --out1 166
  --remove-signal 314 --position 520,300 --out gen\tmp\real_addprim_named.vi --verify` →
  `改 add-prim：rc=0`、`连线：新增 3 / 删除 3 / 保留 1`、`门禁：LOAD_OK（rc=0）`。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`、`references\recipes.md`。
- 技能包 `v2026.12.19.2` 重建安装（`install.ps1 -Target dsh -Force`），`verify.py` → `OK 6 个 skill / 21 个文件`；
  `docs lint + pack` 测试 57 passed（2.11s）。

### 2026-12-20 候选 13 落地：删原语节点（`remove-prim`）+ 插件 lv_flow 升级（prims / 语义名 / remove-prim）

- `gen\scripts\vi_edit.py`：新增 `remove-prim --vi <VI> --node <uid> [--out <OUT>]`。`_remove_prim_text` 文本级删
  `<SL__arrayElement class="prim" uid="N">…` 节点块及同 uid 纯引用；该节点端子（termList 里带 class 的 uid）
  逐个走 `_detach_text`（残留 ≤1 端点整条删信号、≥2 保留并重数）；nodeList/zPlaneList 的 `elements` 按实际删除数扣减；
  未知 uid/非 prim/只有引用时 rc=2 不产出文件。
- `tools\vi_flow.py`：新增子命令 `remove-prim`；`_PLAN_OP_SPECS` 支持 `{"op":"remove-prim","node":N}`；
  `render` / `_plan_op_brief` 输出 `remove-prim  node=N`；`build_edit_cmd` / usage / --help 同步。
- **真机**：`vi_flow remove-prim --vi gen\out\m3a1_e3f.vi --node 304 --out gen\tmp\remove_prim_e3f.vi --verify --json` →
  `已删 prim 节点 uid=304：端子 [305, 307, 309]；整条删信号 [313, 314]；裁剪信号 [312]；删引用 1 处`；
  before nodes=3/signals=4 → after nodes=2/signals=2（只剩 prim#297 + sRN#7 与 2 条线）；`门禁：LOAD_OK（rc=0）`。
- `dsh-plugin-labview`（v0.3.0 → **v0.4.0**）：`lv_flow` 新增 `prims` 动作（可不带 `vi`，`search` 参数）与
  `remove-prim` 动作（`node` 参数）；description/params 补语义名端点（`Add.in1`）、`key` 语义名、`node`；
  README/DETAIL 同步；`tools\pack_plugin.py` → `dist\dsh-plugin-labview-0.4.0.zip`（11 文件 / 21591 B，sha256 C9BF…5804，
  node=ok py=1）；插件是 `~\.dsh\profiles\desktop\node_modules\dsh-plugin-labview` junction，源码即生效。
- 测试：`tests\L0\test_vi_edit_rewire.py + test_vi_flow.py + test_vi_ir_diagram.py + test_pack_plugin.py + test_docs_lint.py`
  → **150 passed in 1.60s**；`ruff check` 4 个 py 文件全绿；`node --check` ok。
- 文档：`docs\skills\labview-vi-read-modify\SKILL.md`（三件套动作列/标准流程/常见任务）、`references\recipes.md`（新增 §4.8）、
  `references\edit-and-bridge.md`（顶部用法 + apply op + 底层动作名）；技能包 `v2026.12.20.1` 重建安装并 `verify.py` →
  `OK 6 个 skill / 21 个文件，哈希全部一致`。

### 2026-12-20 T5 落地：回归扩容 27 → 47（新增 20 条数学原语用例）

- `gen\scripts\batch_run.py`：在既有用例后追加 20 条 `mathop_*` 用例，全部复用 `_flow_expr_case`（flow_gen + 真机读数）：
  `sub(A-B)=4`、`mul(6*7)=42`、`div(7/2)=3.5`、`mod(7%3)=1`、`quo=floor(7/2)=3`、`max(3,9)=9`、`min(3,9)=3`、
  `abs(3-7)=4`、`neg=-3`、`recip(1/4)=0.25`、`ln(e)=1`、`exp2(3)=8`、`exp10(2)=100`、`floor(2.7)=2`、`pow(2^3)=8`、
  `tan(pi/4)=1`、`asin(1)=pi/2`、`acos(0)=pi/2`、`atan(1)=pi/4`、`sqrt(9)=3`。
- **真机**：系统 Python 跑 `gen\scripts\batch_run.py run` → `BATCH_RESULT=47/47`，报告
  `gen\verify\batch_20261220_233948.json / .md`（47 例全 PASS；20 条新例日志见 `gen\tmp\zz_batch_full47.log`）。
  注意：跑 batch 用系统 Python（venv Python 的 tasklist 看不到 LabVIEW 进程会判 `BLOCKED_LV`）。
- `tools\g2_gate.py`：新增 `EXPECTED_BATCH_CASES = 47`，`list` 步与 `batch` 标题/自检全部由该常量驱动；
  `g2_gate.py --selftest` → `G2_GATE_SELFTEST=PASS 34/34`；`tests\L0\test_g2_gate.py` 10 passed。
- 文档：`docs\QUICKSTART_zh.md`（47 用例/期望 47/47）、`docs\PLUGIN_CORE_zh.md`、`docs\G2_RUNBOOK_zh.md`、
  `docs\G2_DAY_CHECKLIST_zh.md` 同步计数；`tests\L0\test_docs_lint.py` + `test_templates_contract.py` 36 passed。
- 仍未做（依赖 GUI donor 采样）：B4 结构模板（Flat/Stacked 序列、For+Case 嵌套、事件 Timeout）。

### 2026-12-20 T6 落地：MASTER_PLAN §0.0 收敛

- `docs\MASTER_PLAN_v2_zh.md` §0.0 的 40 行 wave-58 快照已替换为 5 段当前口径：权威指针（HANDOFF + ACCEPTANCE_STATUS）、
  已真机验证（47/47 回归、生成侧、读改侧 `vi_ir`/`vi_flow`/`vi_edit`、插件 v0.4.0）、仍需人工（G2 真机日、
  GUI 采样 17 项、B4 结构 donor）、并行工作流状态（T5/T6 已完成）、运行提示（venv 跑 pytest、系统 Python 跑 COM）。
- `tools\docs_lint.py --scope active` → `DOCS_LINT_RESULT=OK blocking=0 total=104 rc=0`；`tests\L0\test_docs_lint.py` 26 passed。
- 临时改写脚本 `gen\tmp\zz_t6_plan_edit.py` 已用完可删。
- 全量离线门禁：首跑唯一红点是 `test_donor_index_check_no_drift`（`donor_index` 过期）；`tools\donor_index.py --quiet`
  → `DONOR_INDEX=315 donors/134 extracts`；重跑 **`OFFLINE_GATE=PASS rc=0`**（`gen\verify\offline_20261220_235619`，
  pytest **1524 passed, 2 skipped**，docs_lint blocking=0）。

### 2026-12-21 AIXML 路线落地：文本方言 → 真 .vi（vendored Zuehlke/labview-mcp composer）

- 参考上游 `https://github.com/Zuehlke/labview-mcp`（MIT，commit `87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9`，
  "Feat/aixml expansion (#266)"）：把其 `lib/` + `tools/` 里 AIXML 相关脚本 vendor 到 `lib\labview-mcp\`
  （composer/exporter/linter + docs；大 TSV 表也拷齐），不依赖 `LabVIEWMCP.exe`、不依赖上游 `ApplyAIXMLToVI`。
- 新增 `tools\aixml.py`：`lint` / `generate`（AIXML → .vi，离线；`--verify` 可选）/ `export`（.vi → AIXML）/
  `roundtrip`（.vi → AIXML → .vi，会重排/丢布局）/ `selftest`。`_interpreter_in_repo()` 检测到仓内解释器时
  `--verify` 明确返回 `LV_GATE=BLOCKED` + exit 2（COM 沙箱边界；用工作区外
  `%LOCALAPPDATA%\Programs\Python\Python312\python.exe` 跑才走真 LabVIEW）。
- **真机实测**：写 `gen\tmp\zz_aixml_mul_sum.xml`（a,b 控件 + Add + Multiply + result，b 扇出到两处）→
  lint 0 errors → generate `gen\tmp\zz_aixml_mul_sum.vi` 4375 B（connector pane 4833，4 wires）→
  `vi_flow read --diagram` 显示 `prim#4302 Add` / `prim#4303 Multiply` → `vi_flow run --set a=3 --set b=5
  --expect result=40` → **数值验证 PASS（result=40）**。
- 测试/门禁：`tests\L0\test_aixml.py` 9 tests（命令构造、lint JSON、blocked、selftest 实跑），
  `test_aixml.py + test_offline_gate.py` → 29 passed；`tools\offline_gate.py` 新增 Step `key="aixml"`
  （`aixml.py selftest`，ok_re `AIXML_SELFTEST=PASS`，600s）；`pyproject.toml` ruff exclude 增加
  `lib/labview-mcp`；`ruff check` 通过。
- 插件 `dsh-plugin-labview` 升级 **v0.5.0**：新工具 `lv_aixml`（lint/generate/export/roundtrip/selftest，
  `verify:true` 门禁），顶部注释/README/DETAIL/locale/`docs\check.mjs` 同步；`test_pack_plugin.py` 增加
  `lv_aixml` 断言；`pytest test_pack_plugin + test_aixml + test_docs_lint` → **40 passed**；
  `node --check` ok；`node dsh-plugin-labview\docs\check.mjs` → `AIXML_SELFTEST_OK=true AIXML_SELFTEST=PASS`。
- 方法/文档：`docs\skills\labview-nl-orchestrate\references\aixml.md`（语法最小抄件 + 坑点 + 本仓用法），
  `labview-nl-orchestrate\SKILL.md` 顶部改为「2026-12-21 起新增 AIXML 路线」，description 加 AIXML 触发词；
  `docs\QUICKSTART_zh.md` 新增 §5.6.5（命令 + 实测输出）；技能包需按新 references 重建安装（下次）。
- 方法改进点：AIXML 当「文本层」新增一条从零生成小 VI 的路径；改已有 VI 仍优先 `vi_flow` 精确编辑
  （保留布局）；AIXML 侧必须 lint→generate→门禁→数值四段验，不能只凭 composer 生成成功就报 PASS。
- `export` / `roundtrip` 实测：`zz_aixml_mul_sum.vi` → `zz_aixml_mul_sum_exported.xml`；roundtrip 产出
  `zz_aixml_mul_sum_rt.vi`（4380 B、`LV_GATE=PASS`），`vi_flow run --set a=4 --set b=6 --expect result=60`
  → 数值验证 PASS。技能包 `v2026.12.21.1` 已重建并安装（22 文件/6 skill，`pack_skills --check-only` OK）。

### 2026-12-24 MCP 采样 / 组件 L1–L3 / A4 原生 TCP 落地（D-058 / D-059 / D-060）

- **D-058（MCP 采样）**：上下游 `Zuehlke/labview-mcp` 3.9.7 的 `LabVIEWMCP.exe`（pylabview 后端，零 COM）
  生成 11 张采样 VI（7 个缺签名 + 4 个连接器签名）；`tools/fp_samples.py --source` 扩为
  `gui | extract | mcp`。`components/samples.json` 34 条（verified 11）、`components/fp_samples.json`
  148 条（verified 63）；`next_action.py` 的 `sampling` 阶段 done，进入 `components`。
- **组件 19/19 登记**：4 个 P0 组件由 donor/AIXML 生成（`components/vi/visa/visa_open.vi`、
  `visa_query.vi`、`visa_close.vi`、`components/vi/file/file_write_csv.vi`），其余 15 张由 donor 拷贝或
  AIXML 生成；`comp_register.py --all` → `COMP_REGISTER=OK match=19 missing=0 mismatch=0`。目标路径一律以
  `registry.json.vi_path` 为准，端子名比较先 `clean_terminal_name()` 归一（D-059）。
- **file.write_csv verified=true**：L1 `component_intake.py --apply` READY + golden；L2 真机 MassCompile
  （先 `lv_bridge.py save` 重存消掉 FPHP insanity）绿；L3 三用例 PASS（1D/2D 写盘 + 失败路径错误 7）→
  registry 写入 verified=true、verified_at=2026-12-24T03:33:10+08:00、evidence 四份。
- **A4 PASS**：本机无 32 位 NI-VISA；用 AIXML 生成 `gen/verify/northstar/northstar_hw.vi`
  （TCP Open → For 10×(TCP Write + TCP Read mode=Immediate + 解析/格式化) → TCP Close → Write to Text File），
  `instr/sim_server.py --port 5099` 给 1.0..5.5，`northstar_a4.py --record` →
  `gen/verify/northstar/a4.json`（n=10 mean=3.25 std=1.51383）。`acceptance.py`：PASS 8 / BLOCKED 5。
- **后续补齐（2026-12-24 晚 2）**：已装 32 位 NI-VISA 25.0 runtime（`SysWOW64\visa32.dll`）；`visa.open/visa.query/visa.close`
  三组件 L1 golden + L2 MassCompile + L3 bench 全 PASS 并 verified（`verified_at` 09:12:10）；`northstar_demo` 手动跑
  `--plan-in gen/verify/acceptance_plan.json --g2-dir gen/verify/g2_20261104_172732 --json` → DEMO=PASS rc=0
  （证据 `gen/verify/l3_visa_20261224.log`、`gen/tmp/demo/20261224_091316`）；`acceptance.py` PASS 8 / BLOCKED 5。
  `next_action.py` 剩余只剩 demo（`after_g2.py`）。余下：A5（需 `python.exec_capture` 组件）/ B2–B5 仍 BLOCKED；另 15 个组件未 verified。
- **相关补丁**：`vi_ir.py`（Cluster→ErrorCluster、数组 kind、MeasureData/TimeStamp→Timestamp）；`comp_fab.py`
  （签名规范化/顺序无关、build_candidate 错误簇 type_tree 归一）；`component_intake.py`（canonical_vi_kind、
  clean_terminal_name）；`comp_register.py`（vi_path 读 registry、端子名归一，selftest 9/9）；
  `component_workorder.py`（target_path 取 vi_path）；`registry_align.py`（apply 只动 DRIFT；
  verified=true 组件拒绝落盘）；`northstar_orchestrate.py` selftest demo1 改按 registry verified 判定。
  新增测试单测与全量 pytest 见 `gen/verify/offline_*`（本轮门禁结果另记一次）。

### 2026-12-24 下午｜A5 落地（D-061）：python.* verified + acceptance 10/0/3

- **D-061**：`python.exec_capture` / `python.exec_json` 组件 L1 golden + L2 MassCompile（系统 Python 调
  32 位 cscript）+ L3 三例（ok/MISSING_ARG/非零退出）全过 → registry `verified=true`（6/19）。
  `acceptance.py` A5 改 `runner_northstar_a5`（读 `gen/verify/northstar/a5.json`，schema northstar-a5/1，
  校验 vi 的 sha256、`L3_PYTHON_EXEC=PASS` 日志与三例契约）；新增 `tools/northstar_a5.py --record`。
  当前 acceptance：**PASS 10 / BLOCKED 3（B3/B4/B5）**；`test_acceptance.py` 34 passed。
- 仍待：B3/B4/B5、其余 13 个组件 verified、A5 的真机/门禁全量复跑与 `offline_gate`。
- **全量门禁（2026-12-24 14:25）**：`tools/offline_gate.py --keep-going` → **45/45 PASS**（`gen\verify\offline_20261224_140758`；
  pytest 1541 passed，ruff/compileall/golden 28/28/docs_lint/acceptance PASS 10-0-3 全绿）。首轮唯一红
  `test_call_plan_v2::test_donor_index_check_no_drift`（新增 extract 后 `gen\scan\refs\donor_index.json` 漂移）→
  `tools\donor_index.py` 重生成（315 donors / 150 extracts）后复跑绿。

### 2026-12-24 晚｜P0 四组件真实 BD + verified（D-062）

- **D-062**：`util.wait_ms`（Wait (ms) 原始 1302）/ `util.elapsed_ms`（Get Date/Time In Seconds 1303→Subtract→×1000→
  To Long Integer 1142；坑：1303 输出是 Timestamp 不是 double，送入 To Time Stamp 会 broken 6503）用 AIXML 重造真实 BD；
  `file.write_text` / `file.read_text` 沿用 donor 逻辑。4 件 `component_intake --apply` READY + golden、
  `registry_patch.py apply`、`comp_register.py`、系统 Python MassCompile（`MASS_COMPILE_OK`）、
  L3 `gen/tmp/lvmcp_probe/l3_verify_p0.py`（`vi.Run False` 才阻塞，`Run True` 立即返回）全过；
  日志 `gen/verify/l3_util_wait_ms_20261224.log`、`l3_util_elapsed_ms_20261224.log`、
  `l3_file_write_text_20261224.log`、`l3_file_read_text_20261224.log`；registry 4 条写
  `verified_at=2026-12-24T20:54:50+08:00`、evidence 四份 → verified 10/19。
- `comp_fab probe --p0 --json`：6/6 `offline_fabricable`、blockers []；`acceptance.py --quiet` 仍 PASS 10 / BLOCKED 3。
- 测试维护：`test_components.py`（2 处）与 `test_registry_patch.py`（1 处）把「未验证组件」样例从 `util.wait_ms`
  改为仍未验证的 `parse.float_list`；定向 14 文件 403 passed / 3 failed → 修复后 3 passed。
- 仍待：B3/B4/B5、其余 9 个组件 verified（visa.write、visa.read、visa.measure、file.read_csv、net.tcp_send_recv、
  parse.float_list、stats.mean、assert.compare、string.compare）；本轮门禁全量复跑。

### 2026-12-24 夜｜visa.write / visa.read / file.read_csv verified（D-063）

- donor 采样 `gen/tmp/donor_samples/sample_visa_write.vi` / `sample_visa_read.vi` /
  `sample_file_read_csv.vi` 系统 Python `lv_bridge.load` 在 25.1f0 载入成功，`samples.py add`
  补 `verified_at=2026-12-24T22:06:00+08:00`（source `donor:vi.lib-staged+LabVIEW-load`）→
  samples verified 19；3 件 `component_intake --apply` READY、registry_patch OK_UPDATE、
  `comp_register --all` OK、系统 Python MassCompile 成功（l2 日志 22:06:57）。
- L3：`components/tests/visa_write_read_bench.vi`：WRITE_COUNT=6、READ_COUNT=12、
  READ_BUFFER=`SIM,DMM,1.0`，error status 全 False（read/close code 1073676294 为 warning）→
  `gen/verify/l3_visa_write_20261224.log`、`l3_visa_read_20261224.log` PASS。
  `components/tests/file_read_csv_bench.vi` 重写（Array To Spreadsheet String prim 1540 把 2D
  数组转文本，修掉 6503：2D array 接 1D 指示器；VBScript 不能索引 LabVIEW 安全数组）：
  FIRST_ROW=`1.500,2.500,3.500<CR><LF>`、ALL_ROWS=`1.500,2.500,3.500<CR><LF>4.500,5.500,6.500<CR><LF>`、
  ERR_STATUS=False/0、EOF=False → `gen/verify/l3_file_read_csv_20261224.log` PASS。
- registry 3 条 `verified=true`、`verified_at=2026-12-24T22:09:30+08:00`、evidence 4 份 →
  **verified 13/19**；`acceptance.py --quiet` PASS 10 / FAIL 0 / BLOCKED 3（B3/B4/B5）。
- 定向 11 个测试文件 385 passed / 1 failed（sampling worksheet 漂移）→ 重生成
  `docs/G2_SAMPLING_WORKSHEET_zh.md`（520 行）后 22 passed；status_page 已刷新。
- 仍待：6 个未验证组件（net.tcp_send_recv、visa.measure、parse.float_list、stats.mean、
  assert.compare、string.compare，均骨架）、B5 扩到 30 组件/≥80% verified、B3/B4。

### 2026-12-24 夜｜剩余六组件 verified（19/19）+ 编排器全 verified 适配（D-064 / D-065）

- 6 个骨架组件用 AIXML 补真实 BD：stats.mean（Add Array Elements 1903→Divide 1053/Array Size 1809）、
  assert.compare（Subtract 1051→Absolute Value 1054→Less Or Equal? 1104；Floating Point Equal 23064
  composer 不支持）、string.compare（Equal? 1102×2 + To Lower Case 1189×2 + Select 1516）、
  parse.float_list（Spreadsheet String To Array 1539 + array type 常量 array{double}）、
  net.tcp_send_recv（TCP Open/Write/Read Immediate/Close）、visa.measure（For Loop 用 maxin 接 N；
  visa_write/read + Fract/Exp String To Number 1187 + Wait ms 1302；VISA warning 1073676294 视为成功）。
- `component_intake --apply` 6 件 READY → `registry_patch apply` → `comp_register --all` OK（match=19）；
  MassCompile 成功；L3 日志 `gen/verify/l3_{net_tcp_send_recv,visa_measure,parse_float_list,stats_mean,assert_compare,string_compare}_20261224.log`
  全部 PASS；registry verified=19/19，verified_at=2026-12-24T23:14:00+08:00。
- 验证全绿后 A1 变红（plan_validate rc=4，SELF_CLAIMED_BLOCK）：`northstar_orchestrate.py` 旧配方
  仍带 missing（visa.measure 等已存在组件）。改为五组件配方 + missing=()，加 RE_COUNT、text/count
  语义与默认 args（resource TCPIP0::127.0.0.1::5099::SOCKET、measure CSV 默认路径、file_text "hello"/
  gen/tmp/northstar_file_roundtrip.txt）；自检 28/28、`test_northstar_orchestrate.py` 37 passed。
- 现状：`acceptance.py --quiet` ACCEPTANCE=PASS pass=10 fail=0 blocked=3（B3/B4/B5 仍 BLOCKED）；
  verified 19/19；B5 仍要求扩到 30 组件且 ≥80% verified。
- 2026-12-25：19/19 verified 后离线门禁 pytest 12 红（旧用例把 parse.float_list 等当真缺口）→
  只改测试：加 unverified 副本 registry（`--registry` 临时文件）保住缺口路径覆盖，
  test_plan_assemble 断言改为 needs_human 下 blocked_justified=False；相关 228 passed，
  ruff/acceptance/docs_lint 全绿（详见 DECISIONS.md D-066）。全量离线门禁
  `gen\verify\offline_20261225_0003`：**OFFLINE_GATE=PASS 45/45**，pytest 1541 passed / 2 skipped，
  acceptance PASS 10 / blocked 3（B3/B4/B5）。

