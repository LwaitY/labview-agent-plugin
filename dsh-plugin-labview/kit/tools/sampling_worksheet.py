"""生成 `docs/G2_SAMPLING_WORKSHEET_zh.md`：G2 采样可执行工单（幂等，零 COM）。

数据源（唯一，改这里不要手改生成的 md）：
- `components/registry.json`：P0 组件 id / 端子名 / 方向 / 类型；
- `tools/comp_fab.py`：P0 集合（`P0_IDS`）、类型映射（`TYPE_MAP`/`DIR_MAP`）、
  前面板对象名（`_gui_control_name`）。

用法：
    python -X utf8 tools/sampling_worksheet.py             # 写 docs/G2_SAMPLING_WORKSHEET_zh.md
    python -X utf8 tools/sampling_worksheet.py --check     # 只校验文档是否最新（rc=1 = 漂移）
    python -X utf8 tools/sampling_worksheet.py --out X.md  # 写到别处（测试用）
    python -X utf8 tools/sampling_worksheet.py --stdout    # 只打印，不落盘

退出码：0 = 一致/写入成功；1 = `--check` 发现漂移；2 = 用法错误。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DEFAULT_OUT = REPO / "docs" / "G2_SAMPLING_WORKSHEET_zh.md"

sys.path.insert(0, str(TOOLS))

import comp_fab  # noqa: E402  （同目录工具模块，生成器直接复用其契约常量）

VERSION = "sampling_worksheet/v1"
EXIT_OK = 0
EXIT_DRIFT = 1
EXIT_USAGE = 2

SAMPLES_JSON = "components\\samples.json"
PY = "gen\\tmp\\.venv\\Scripts\\python.exe"
READRSRC = "lib\\pylabview\\pylabview\\readRSRC.py"


# --------------------------------------------------------------------- 命名/命令
def sample_vi(component_id: str) -> str:
    """采样 VI 文件名（`gen\\templates\\` 下）。"""
    return "sample_%s.vi" % component_id.replace(".", "_")


def sample_dir(component_id: str) -> str:
    """提取目录名（`gen\\extract\\` 下）。"""
    return "sample_%s" % component_id.replace(".", "_")


def extract_cmd(component_id: str) -> str:
    name = sample_dir(component_id)
    return (
        f"{PY} -X utf8 {READRSRC} -x "
        f"-i gen\\templates\\{sample_vi(component_id)} "
        f"-m gen\\extract\\{name}\\{name}.xml"
    )


def probe_cmd(component_id: str) -> str:
    return f"{PY} -X utf8 tools\\comp_fab.py probe --id {component_id}"


def build_cmd(component_id: str) -> str:
    return f"{PY} -X utf8 tools\\comp_fab.py build --id {component_id}"


def vi_ir_cmd(vi_path: str) -> str:
    return f"{PY} -X utf8 tools\\vi_ir.py {vi_path} --json"


# --------------------------------------------------------------------- 组件事实
def _lv_type(term: dict) -> str:
    return comp_fab.TYPE_MAP.get(term["type"], term["type"])


def _direction(term: dict) -> str:
    return comp_fab.DIR_MAP[term["dir"]]


def _dir_zh(term: dict) -> str:
    return "输入" if _direction(term) == "input" else "输出"


def signature_text(comp: dict) -> str:
    """`NumInt32/input, ErrorCluster/input, ErrorCluster/output`。"""
    return ", ".join("%s/%s" % (_lv_type(t), _direction(t)) for t in comp["terminals"])


def _non_error_names(comp: dict) -> list[str]:
    return [t["name"] for t in comp["terminals"] if not t["name"].startswith("error")]


def _placement(term: dict, comp: dict) -> str:
    # 真实 vi.lib 端子的长名是 `error in (no error)` / `error out`，按前缀判，不按等值判。
    if term["name"].lower().startswith("error in"):
        return "最右列上格（`error out` 上方）"
    if term["name"].lower().startswith("error out"):
        return "最右列下格（`error in` 下方）"
    idx = _non_error_names(comp).index(term["name"])
    return "左侧第 %d 个（从左到右）" % (idx + 1)


def _stars(comp: dict) -> str:
    return {3: "★☆☆", 4: "★★☆", 5: "★★★"}.get(len(comp["terminals"]), "★☆☆")


def _samples_json_snippet(comp: dict) -> str:
    sig = ", ".join(
        '["%s", "%s"]' % (_lv_type(t), _direction(t)) for t in comp["terminals"]
    )
    return (
        "{\n"
        '  "signature": [%s],\n' % sig
        + '  "pattern": "<实际图案，如 0x10>",\n'
        '  "conId": "<实际数字>",\n'
        '  "sample_vi": "gen/templates/%s",\n' % sample_vi(comp["id"])
        + '  "source": "G2 <日期> LabVIEW 2025 手工采样",\n'
        '  "verified_at": "<ISO 日期>"\n'
        "}"
    )


# --------------------------------------------------------------------- 渲染
def _render_header(registry_sha: str, comps: list[dict]) -> list[str]:
    total = len(comps)
    return [
        "# G2 采样工单（%d 张采样 VI，照着点）" % total,
        "",
        "> 本文件由 `tools\\sampling_worksheet.py`**自动生成**（`%s`），请勿手改；"
        % VERSION,
        "> 改生成器或 registry 后重跑：`%s -X utf8 tools\\sampling_worksheet.py`。" % PY,
        "> 数据源：`components\\registry.json`（sha256 `%s`）+ `tools\\comp_fab.py`。" % registry_sha[:12],
        "",
        "## 0 这份工单解决什么问题",
        "",
        "`comp_fab.py probe --p0` 当前 6/6 都是 `needs_gui_sample`，根因两条：",
        "",
        "1. **没有同\"端子类型 + 方向\"组合的 GUI 采样连接器**——D-014 已证 `Pattern/conId` "
        "不是端子数的函数，不能按端子数推断；",
        "2. **前面板对象不能离线新建**——`Timestamp` 输入、`Error Cluster` 输出两个方向"
        "在全仓提取件里零样本（D-016 决定 `util.elapsed_ms` 不降级）。",
        "",
        "本工单 = 在真机 LabVIEW 里建 **%d 张采样 VI**（只要前面板控件 + 连接器，BD 可以为空），" % total,
        "每张一页，照表格点即可。采样完成后 `comp_fab.py build --p0` 就能离线造出候选 VI"
        "（仍是 `verified=false`，行为逻辑留 G2 后续填）。",
        "",
        "**与 `tools\\workorder.py` 的分工**：`workorder.py` 产的是**产品组件**"
        "（`components\\vi\\<category>\\<id>.vi`，要真功能、要过 L1–L4 门禁）；"
        "本工单产的是**采样模板**（`gen\\templates\\sample_<id>.vi`，只要 FP + 连接器），"
        "用途是给 `comp_fab` 补\"同签名连接器\"知识，**不是**交付组件。两者不要混。",
        "",
        "**红线（D-014）**：不要用脚本改 XML 造连接器（已证 LabVIEW 打开即无法保存）；"
        "不要按端子数猜图案；本工单只做手工采样，不做任何文件级补丁。",
        "",
        "## 1 通用规则（%d 张都适用）" % total,
        "",
        "1. 控件/指示器的 **Label 必须与表格\"控件名\"列逐字符一致**（含空格，如 `error in`）——"
        "`comp_fab` 直接拿 donor 的 FP 标签当端子名，差一个字符就得返工。",
        "2. 标签只用 ASCII 字母/数字/空格/下划线/连字符；**禁止中文、全角字符、`#`、`%`、`.`**。",
        "3. 同页不要有重名控件：LabVIEW 会自动加 ` 2` 后缀，端子名就错了；发现后删除重建。",
        "4. 方向：**输入 → 输入控件（Control）**，**输出 → 显示控件（Indicator）**。",
        "5. 类型照表格\"前面板对象\"列建：`I32` 用 Numeric(I32)，`Timestamp` 用 Timestamp Control，"
        "`Error Cluster` **用标准 Error In / Error Out，不要手搓簇**"
        "（可从 `gen\\scan\\refs\\case1` 复制 `错误` 控件再改方向/改名）。",
        "6. BD 可以为空；**不要**放循环/逻辑/局部变量/未连线控件，不要引入任何数据填充段。",
        "7. 连接器图案选\"能容纳 N 个端子的**最小图案**\"；`5` 端子在本仓**没有采样先例**，"
        "**不要**假设它与 3/4 端子同构，选好后把实际 `(Pattern, conId)` 填进\"记录\"片段。",
        "8. 端子分配顺序 = 表格 slot 顺序（连接器格子按左上→右下编号）；"
        "**逐个格子点一下、再点对应控件**，全部为实心才算分配完。",
        "9. 保存到 `gen\\templates\\sample_<id>.vi`；**保存后不改名、不移动**（`probe` 按此路径找证据）。",
        "10. 每建好一张**立刻**跑\"第 4 步 3 条命令\"，不要攒到最后；失败按 §5 排错，不要硬造。",
        "",
    ]


def _render_status_table(comps: list[dict]) -> list[str]:
    lines = [
        "## 2 状态总表（建好一张勾一行）",
        "",
        "| # | 组件 id | 采样 VI | 端子数 | 难度 | 状态 |",
        "|---|---|---|---|---|---|",
    ]
    for i, comp in enumerate(comps, 1):
        lines.append(
            "| %d | `%s` | `%s` | %d | %s | 待采样 |"
            % (i, comp["id"], sample_vi(comp["id"]), len(comp["terminals"]), _stars(comp))
        )
    lines += [
        "",
        "状态取值（手写勾选即可）：`待采样` → `已保存·待提取` → `已提取·待 probe` → "
        "`probe 绿·待 build` → `候选已出·待 G2 验证`。",
        "",
    ]
    return lines


def _render_page(index: int, comp: dict) -> list[str]:
    cid = comp["id"]
    name = sample_vi(cid)
    lines = [
        "---",
        "",
        "### 3.%d `%s` — 组件 `%s`（%d 端子，%s）"
        % (index, name, cid, len(comp["terminals"]), _stars(comp)),
        "",
        "| 项 | 值 |",
        "|---|---|",
        "| 组件 id | `%s` |" % cid,
        "| 中文名 | %s |" % comp.get("name_zh", "-"),
        "| 采样 VI | `gen\\templates\\%s` |" % name,
        "| 端子数 | %d |" % len(comp["terminals"]),
        "| registry 容量声明 | `%s`（**只是容量意图，不是图案事实**，D-016） |"
        % comp.get("connector", "?"),
        "| 目标签名 | `%s` |" % signature_text(comp),
        "",
        "**第 1 步：前面板摆控件**（行序 = 连接器端子序）",
        "",
        "| slot | 控件名（= 端子名，一字不差） | 方向 | registry 类型 | LV 类型 | 前面板对象 | 摆放 |",
        "|---|---|---|---|---|---|---|",
    ]
    for slot, term in enumerate(comp["terminals"]):
        lines.append(
            "| %d | `%s` | %s | %s | %s | %s | %s |"
            % (
                slot,
                term["name"],
                _dir_zh(term),
                term["type"],
                _lv_type(term),
                comp_fab._gui_control_name(term["type"], _direction(term)),
                _placement(term, comp),
            )
        )
    lines += [
        "",
        "**第 2 步：连连接器**",
        "",
        "- BD 右上角连接器窗格图标 → 右键 → 选图案：能容纳 **%d 个端子**的最小标准图案。"
        % len(comp["terminals"]),
        "- 按上表 slot 顺序 `0 → %d`：先点连接器图案里的格子，再点前面板对应控件。"
        % (len(comp["terminals"]) - 1),
        "- 全部格子变实心后再保存；有格子空着就会被 `probe` 判成 `NO_COMBO_SAMPLE`。",
        "",
    ]
    if len(comp["terminals"]) == 5:
        lines += [
            "> **5 端子注意**：本仓还没有 5 端子采样先例（D-014：不能按端子数推断图案）。"
            "选 LabVIEW 里实际可用的图案，连完后把 `(Pattern, conId)` 抄进本节\"记录\"——"
            "这两个值以后就是 5 端子组件的唯一事实来源。",
            "",
        ]
    if cid == "python.exec_json":
        lines += [
            "> **与 `python.exec_capture` 的关系**：两者签名完全相同（类型+方向），"
            "但第 2 槽端子名不同（`json` vs `stdout`）。**推荐单独建这一张**："
            "共享 `exec_capture` 的采样也能让 `probe` 变绿，但候选件标签会错，"
            "后续还得维护别名，成本更高。",
            "",
        ]
    lines += [
        "**第 3 步：保存**",
        "",
        "- 保存为 `gen\\templates\\%s`；**不要改名、不要移出 `gen\\templates\\`**。" % name,
        "",
        "**第 4 步：保存后 3 条命令**（全部离线，不碰 COM）",
        "",
        "```powershell",
        extract_cmd(cid),
        probe_cmd(cid),
        build_cmd(cid),
        "```",
        "",
        "期望输出关键字：",
        "",
        "1. 提取：`gen\\extract\\%s\\` 下出现 `%s.xml`、`%s_FPHb.xml` 等文件，"
        "**无 `Traceback`**。" % (sample_dir(cid), sample_dir(cid), sample_dir(cid),),
        "2. `probe`：`COMP_FAB_STATUS=offline_fabricable`，并打出一行 "
        "`COMBO_SOURCE=gen/extract/%s pattern=0x?? conId=????`。" % sample_dir(cid),
        "3. `build`：`COMP_FAB=1/1 BUILT` + 每个 `SELFCHECK ... ok=True`。",
        "",
        "**验收断言**（5 条全过才算这张完成）",
        "",
        "- [ ] `vi_ir` 读回 `terminal_count` == %d（命令：`%s`）"
        % (len(comp["terminals"]), vi_ir_cmd("gen\\templates\\" + name)),
        "- [ ] 端子序与表格一致：`connector.terminals[].name` 依次为 %s"
        % "、".join("`%s`" % t["name"] for t in comp["terminals"]),
        "- [ ] 方向一致：%s"
        % "、".join("`%s`=%s" % (t["name"], _direction(t)) for t in comp["terminals"]),
        "- [ ] `comp_fab.py probe --id %s` → `offline_fabricable`（无 `[NO_COMBO_SAMPLE]`、" % cid,
        "      `[NO_FP_SAMPLE]`）",
        "- [ ] `comp_fab.py build --id %s` → `CANDIDATE=%s`，且 "
        "`components\\candidates\\%s\\candidate.json` 里 `verified=false`、`needs=\"G2\"`"
        % (cid, cid, cid),
        "",
        "**记录**（G2 结束时把实际值填进 `%s`，schema 见 D-016；这是唯一事实来源）"
        % SAMPLES_JSON,
        "",
        "```json",
        _samples_json_snippet(comp),
        "```",
        "",
    ]
    return lines


def _render_tail(comps: list[dict]) -> list[str]:
    total = len(comps)
    lines = [
        "---",
        "",
        "## 4 全部采样完成后的收尾",
        "",
        "```powershell",
        f"{PY} -X utf8 tools\\comp_fab.py probe --p0",
        f"{PY} -X utf8 tools\\comp_fab.py build --p0",
        "```",
        "",
        "- `probe --p0` 期望 **%d/%d `offline_fabricable`**；" % (total, total),
        "- `build --p0` 期望 **`COMP_FAB=%d/%d BUILT`**，候选件在 `components\\candidates\\<id>\\`；" % (total, total),
        "- 候选件仍是 `status=\"candidate\"`、`verified=false`：**行为逻辑、加载、运行、golden "
        "都在 G2 后续**，别在这里标 verified；",
        "- 把每张的 `(Pattern, conId)` + `signature` + `sample_vi` 登记进 `%s`；" % SAMPLES_JSON,
        "- registry 的 `connector: \"4x2x2x4\"` **不用改**（D-016：它只是容量意图）。",
        "",
        "## 5 排错表",
        "",
        "| 现象 | 最可能原因 | 处理 |",
        "|---|---|---|",
        "| `vi_ir` 的 `terminal_count` 少/多 | 连接器没分配完，或有格子空着 | 重新逐格分配；空格子必须补 |",
        "| `cons_total = 0` | 控件没连到连接器 | 按第 2 步重做，全部格子实心 |",
        "| `probe` 仍 `[NO_COMBO_SAMPLE]` | 端子**类型或方向**与 registry 不符；"
        "或提取目录/主 XML 名不对 | 对照第 1 步表重做；用 `vi_ir <vi> --json` 看 terminals |",
        "| `probe` 报 `[NO_FP_SAMPLE]` | 控件类型建错（如 I32 建成 DBL） | 按\"前面板对象\"列重建 |",
        "| 控件名自动变 `xxx 2` | 同页重名 | 删除重复控件，按表格改名 |",
        "| `extract` 报 `VITS` 警告 | 采样 VI 的 VITS 段解析回退 | 可忽略（只要提取目录文件齐） |",
        "| `build` 报 donor 缺失 | 采样没进 `gen\\extract\\sample_<id>\\`，或签名不同 | 重跑提取命令；看 probe 的 blockers |",
        "",
        "## 6 附：`%s` 全集模板" % SAMPLES_JSON,
        "",
        "采样完成后创建该文件（D-016 schema），内容为下面各页\"记录\"片段的数组：",
        "",
        "```json",
        "{",
        '  "schema_version": 1,',
        '  "samples": [',
        "    <每张采样 VI 的记录片段，逗号分隔>",
        "  ]",
        "}",
        "```",
        "",
        "> 本工单只覆盖 **P0 的 %d 个组件**；`visa.*` / `file.write_csv` / `net.tcp_send_recv` 的采样"
        "可复用同一套流程（把 registry 里对应组件按同样格式加页即可）。" % total,
        "",
    ]
    return lines


def render() -> str:
    """渲染整份工单（确定性：同一 registry + 同一 comp_fab → 逐字节相同）。"""
    doc, sha = comp_fab.load_registry()
    by_id = {c.get("id"): c for c in doc.get("components") or []}
    comps = [by_id[cid] for cid in comp_fab.P0_IDS if cid in by_id]
    lines: list[str] = []
    lines += _render_header(sha, comps)
    lines += _render_status_table(comps)
    lines += ["## 3 采样页（%d 张）" % len(comps), ""]
    for i, comp in enumerate(comps, 1):
        lines += _render_page(i, comp)
    lines += _render_tail(comps)
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="生成 G2 采样可执行工单（幂等；数据源 registry + comp_fab）"
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出 md 路径")
    parser.add_argument("--check", action="store_true", help="只校验是否最新（rc=1 = 漂移）")
    parser.add_argument("--stdout", action="store_true", help="打印到 stdout，不写文件")
    args = parser.parse_args(argv)

    text = render()
    if args.stdout:
        sys.stdout.write(text)
        return EXIT_OK

    out = Path(args.out)
    if args.check:
        if not out.is_file():
            print("WORKSHEET_CHECK=DRIFT reason=missing %s" % out, file=sys.stderr)
            return EXIT_DRIFT
        current = out.read_text(encoding="utf-8")
        if current != text:
            print(
                "WORKSHEET_CHECK=DRIFT reason=stale %s（重跑：%s -X utf8 tools\\sampling_worksheet.py）"
                % (out, PY),
                file=sys.stderr,
            )
            return EXIT_DRIFT
        print("WORKSHEET_CHECK=OK %s" % out)
        return EXIT_OK

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print("WORKSHEET=%s lines=%d" % (out, text.count("\n")))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
