# 便携包清单与验证（D:\labviewAI）

> 生成：2026-10-21（**S0 时代清单快照**，2026-10-25 加"现在的入口"一节，其余内容保持历史原样）
> 用途：**不依赖 opencode**，用 Python 命令行即可生成并验证 LabVIEW VI。
> 验证结论：**环境自检 PASS**；**全量回归 27/27 全绿**（S0 历史记录，2026-10-21 在本目录独立运行所得；当前口径以 `docs\BASELINES.md` 的最新 S 段为准，可信的真机基线 **S1 已于 2026-11-04 由真机 G2 回填**（`gen\verify\g2_20261104_172732`，batch 27/27））。

## 0. 现在的入口（2026-10-25 起，以此为准）

> 下面第 1 节之后是 S0 快照，账号/目录/脚本都已演进（例如新增 `tools\` 全套、`components\`、22 步离线门禁）。
> **当前正确入口看 [`docs/QUICKSTART_zh.md`](QUICKSTART_zh.md) 与 [`docs/INDEX.md`](INDEX.md)**。

```powershell
cd D:\labviewAI
python -X utf8 tools\offline_gate.py                                  # ① 离线一键门禁（22 步，无需 LabVIEW）
python -X utf8 tools\northstar_demo.py --req "读 10 次电压求平均并保存成 CSV"   # ② 一句话端到端演示
g2.bat ; python -X utf8 tools\after_g2.py                             # ③ 真机日（先开 LabVIEW 2025 32 位 + 启用 ActiveX）
```

## 1. 一份命令即可跑
```powershell
cd D:\labviewAI
python setup_check.py                                  # 环境自检（Python/pywin32/Pillow/pylabview/cscript/LabVIEW COM）
run.bat run --req "算一下 (7+3)*(7-3)"                  # 一句话生成+验证
python gen\scripts\batch_run.py run                    # 全量回归（27 用例）
```
> 前提：LabVIEW 2025（32位）已打开，且 工具→选项→VI 服务器 勾选“启用 ActiveX”。

## 2. 验证记录（本目录实测，S0 时代）
- `setup_check.py`：Python / pywin32 / Pillow / pylabview 目录 / cscript / LabVIEW 目录 / **LabVIEW COM 25.1f0** 全部 PASS。
- `vibe.py run ... --out`：生成成功 `VIBE_VERDICT=PASS`。
- `batch_run.py run`：**27/27 PASS**（S0 历史记录；含表达式/循环/数组/嵌套/子VI/vi.lib/文件读写）。当前请以 `docs\BASELINES.md` S1 段为准。

## 3. 包含内容（S0 快照）
| 路径 | 内容 |
|---|---|
| `run.bat` | 一键入口（转调 `gen/scripts/vibe.py`） |
| `setup_check.py` | 环境自检 |
| `config.json` | 路径配置（LabVIEW / pylabview / cscript；可被同名环境变量覆盖） |
| `requirements.txt` | `pywin32`、`Pillow` |
| `lib/pylabview/` | VI 文件解析/重建库（内置，无需另装） |
| `gen/scripts/` | 全部生成器 + 验证脚本 + VBS（S0 时 80 个文件；现已更多） |
| `gen/templates/` | 模板 VI（骨架/While/数组/最值/嵌套/子VI/文件等） |
| `gen/extract/` | 模板提取（skeleton、skeleton4、array_*、nested_*、file_*、sub_add 等） |
| `gen/scan/` | 原语目录与 donor（catalog_*.json、refs/*；**block XML 已内嵌在 catalog**，无需 blocks 目录） |
| `gen/flows/` | 表达式 DAG 示例（batch flow_dag 用） |
| `gen/out/`、`gen/verify/` | 生成物与报告（运行时自动产生） |
| `docs/` | 文档入口见 `docs\INDEX.md`；编年史 `docs\REPORT.md`（T1~T26） |
| `tools/`（新增） | 门禁/验收/装配/工单/采样/收货等工具（S0 时不存在） |
| `components/`（新增） | `registry.json` + `samples.json` + `fp_samples.json`（组件库契约与采样证据） |

## 4. 未包含（非必需，避免膨胀）
- 开发/调试脚本与历史备份（`*.bak_com`）、通道 B（G-AI/MCP）相关脚本、`tmp/` 侦察产物、`scan/blocks/`（catalog 已内嵌块 XML）。
- 运行时缓存：`gen/out/`、`gen/tmp/`、`gen/verify/offline_*`、`gen/verify/g2_*` 均不入库（见 `.gitignore`）。

## 5. 已知限制
- **`polyIUse`（Write/Read Delimited Spreadsheet）运行 6503**：链接/类型导入/规范化 OK，但运行失败；文件能力现用**模板法**（`file_gen`）。
- 子 VI 调用覆盖 **3 端子模板法** + **vi.lib 调用计划（`call_plan/v2`）**；离线可造端子数 **{2,3,4}**，≥5 端子需补 donor + 连接器采样（G2 采样后）。
- 结构：For/While/Case/For+Case 嵌套；缺序列/事件等。
- 通道 B（改写已有工程/GUI）冻结。
- **任何 `visa.*` 组件当前不可运行**（D-019：A 轴先走 LabVIEW 原生 TCP 直连假仪器；32 位 NI-VISA 运行时未装）。

## 6. 迁移到别的机器
1. 整目录拷贝 `D:\labviewAI`；
2. 改 `config.json`（或设环境变量 `LABVIEW_DIR` / `PYLABVIEW_DIR` / `CSCRIPT`）；
3. `pip install -r requirements.txt`；`python setup_check.py`；开发/门禁另装 `requirements-dev.txt`（或复用 `gen\tmp\.venv`）；
4. 保持 LabVIEW 2025 打开，即可用；离线门禁不需要 LabVIEW：`python -X utf8 tools\offline_gate.py`。
