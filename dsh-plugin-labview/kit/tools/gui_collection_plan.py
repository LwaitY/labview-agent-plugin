#!/usr/bin/env python3
"""gui_collection_plan —— 把「只能在 GUI/真机做的人工采集项」合并成一份按价值排序的工单。

背景
----
用户开一次 LabVIEW 的机会成本很高（D-001）。当前需要人工在 GUI 里做的事散在四处：

1. 6 张 P0 组件采样 VI —— 已有独立工单 `docs/G2_SAMPLING_WORKSHEET_zh.md`
   （`tools/sampling_worksheet.py` 生成，**本工具不重写、只引用章节号**）；
2. donor 端子数缺口 —— `gen/scan/refs/donor_index.json` 实测库存 {1,3,4,5,8,10,12}，
   缺 2/6/7/9/11（`docs/review/SUBVI_GEN_NTERM_AUDIT.md` §1）；
3. String 顶层隧道 3 条 —— String/Path 对象与线只来自模板继承，没有程序化布线样本
   （`docs/review/SUBVI_GEN_NTERM_AUDIT.md` §4）；
4. error cluster 线 —— 116 个输出端子悬空的静态证据已有，缺「error 线本身可保存」的
   真机样本（同报告 §3，`[待验证]`）。

本工具把这四类合成**单一**工单，每项 8 个字段（id / 目的 / 新建 VI 名称 / 具体操作 /
保存路径 / 登记命令 / 验证命令 / 失败判定），并按「解锁下游数量 ÷ 采集成本」排序。
排序口径分两层：

* **采集分** `score = unlocks / cost_min` —— 只看"在 GUI 里做这一项要多久"；
* **有效分** `score_eff = unlocks / (cost_min + assembly_min)` —— 把这项解锁的下游
  装配成本也算进去（例如 11 端子 donor 采集只要 4 分钟，但装配 System Exec 的 11 条线
  要 ~30 分钟）。**工单按有效分排序**，避免"便宜的采集把昂贵的装配排到前面去"。

生成物是**派生物**：`docs/GUI_COLLECTION_ORDER_zh.md`，随时可重生成；
`--check` 做幂等校验（与仓内文件逐字节比对，漂移 rc=1）。

用法
----
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\gui_collection_plan.py
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\gui_collection_plan.py --check
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\gui_collection_plan.py --json
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\gui_collection_plan.py --priority P0

退出码
------
    0 成功（含 --check：与仓内文件一致）
    1 --check 漂移（文件缺失/内容不同）
    2 用法错误（未知 priority / 输出路径是目录）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO / "docs" / "GUI_COLLECTION_ORDER_zh.md"
SCHEMA = "gui_collection_plan/v1"
TOOL_VERSION = "1.0"
PY = r"gen\tmp\.venv\Scripts\python.exe"
ISO_HINT = "2026-10-23T10:00:00+08:00"

EXIT_OK = 0
EXIT_DRIFT = 1
EXIT_USAGE = 2


def _samples_add(vi: str, comp_id: str) -> str:
    """组件采样的登记命令（D-016）。"""
    return (
        f"& {PY} -X utf8 tools\\samples.py add --vi {vi} "
        f"--id {comp_id} --verified-at {ISO_HINT} --host-version 25.1f0"
    )


def _register_evidence(vi: str, name: str) -> str:
    """证据类 VI 的登记命令：提取到 gen\\extract\\<name>（进 donor 索引库）。"""
    return (
        "$env:PYTHONPATH = \"D:\\labviewAI\\lib\\pylabview\"\n"
        f"New-Item -ItemType Directory -Force -Path gen\\extract\\{name} | Out-Null\n"
        f"& {PY} -X utf8 D:\\labviewAI\\lib\\pylabview\\pylabview\\readRSRC.py -x "
        f"-i {vi} -m gen\\extract\\{name}\\{name}.xml\n"
        f"& {PY} -X utf8 tools\\donor_index.py   # 若该 VI 内有调用节点，块自动进索引"
    )


def _donor_register(vi: str, name: str) -> str:
    """donor 的登记命令：建目录 → 提取 → 重建索引 → 审计复核（没有 samples.json 语义）。"""
    return (
        "$env:PYTHONPATH = \"D:\\labviewAI\\lib\\pylabview\"\n"
        f"New-Item -ItemType Directory -Force -Path gen\\scan\\refs\\{name} | Out-Null\n"
        f"& {PY} -X utf8 D:\\labviewAI\\lib\\pylabview\\pylabview\\readRSRC.py -x "
        f"-i {vi} -m gen\\scan\\refs\\{name}\\{name}.xml\n"
        f"& {PY} -X utf8 tools\\donor_index.py\n"
        f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py --require-arity "
        f"{_donor_arity(vi)}"
    )


def _donor_arity(vi: str) -> str:
    digits = "".join(ch for ch in vi if ch.isdigit())
    return digits or "?"


ITEMS: list[dict] = [
    # --------------------------------------- P0：G2 当天必做（价值最高的一项排最前）
    {
        "id": "Z1",
        "priority": "P0",
        "kind": "fp_control_sample",
        "purpose": "**一颗 VI 解决所有「骨架 FP 只有 NumFloat64」的缺口**。"
        "`gen/scripts/call_plan.py plan --callee ...System Exec.vi --vilib` 实测阻塞项里有 4 条 "
        "`NEEDS_FP_CONTROL_SAMPLE(build)`：boolean / cluster / path / string 都没有可用的骨架 "
        "FP 控件样本（现有骨架只有 3 个 NumFloat64，见 `gen/extract/skeleton/skl_FPHb.xml`）。"
        "它同时卡住 `visa.*`（String/Path/ErrorCluster）、`python.exec_capture`（String）、"
        "`assert.compare`（Boolean）、`net.tcp_send_recv`（String/Cluster）。"
        "**注意**：这是「控件工厂」样本，不是 connector 采样；采到它不等于能装 System Exec"
        "（多输入多输出布局另属代码层工作，见 §6 第 3 条）。",
        "vi_name": "fp_control_zoo.vi",
        "operation": "新建 VI；FP 放**成对**的控件（输入）+ 指示器（输出），每种类型各一对，"
        "名字用 `<kind>_in` / `<kind>_out`（全 ASCII）：`NumFloat64`、`NumInt32`、`Boolean`、"
        "`String`、`Path`、`ErrorCluster`、`Array<NumFloat64>`、`Array<NumInt32>`，共 16 个对象；"
        "**不要连线、不接连接器、BD 留空**；保存后关闭（仅作样本，不参与回归）",
        "save_path": r"gen\templates\fp_control_zoo.vi",
        "register_cmd": f"& {PY} -X utf8 tools\\vi_ir.py "
        r"gen\templates\fp_control_zoo.vi --json -o gen\verify\fp_control_zoo.ir.json"
        "\n"
        "# 16 个对象**一次全登记**（add-all：控件→input、指示器→output；非规范 kind 自动跳过并打印 SKIP）"
        "\n"
        f"& {PY} -X utf8 tools\\fp_samples.py add-all --vi gen\\templates\\fp_control_zoo.vi --source gui"
        "\n"
        f"& {PY} -X utf8 tools\\fp_samples.py validate      # 期望 FP_SAMPLES_VALIDATE=OK",
        "verify_cmd": f"& {PY} -X utf8 tools\\vi_ir.py "
        r"gen\templates\fp_control_zoo.vi --json "
        r"| Select-String -Pattern 'NumFloat64','NumInt32','Boolean','String','Path','ErrorCluster','Array'",
        "fail_judge": "① `vi_ir` 读回 `controls`+`indicators` 总数 < 16 → 有对象漏放，补齐；"
        "② 某类型读成 `Unresolved`/空 → 控件不是标准类型（例如用了变体），换标准控件重建；"
        "③ `ErrorCluster` 必须用 Controls»Modern»Error In/Error Out 标准控件（不是手拼 Cluster），"
        "否则类型名不是 `ErrorCluster`；④ 保存弹 `0x2` → 记错误码并停（该 VI 无逻辑，保存失败"
        "说明对象本身有问题）",
        "cost_min": 10,
        "assembly_min": 0,
        "unlocks": 6,
        "unlocks_note": "解锁 6 类非数值端子的 FP 控件样本（String/Path/ErrorCluster/Boolean/"
        "Array 族），是 `NEEDS_FP_CONTROL_SAMPLE` 的唯一解法；**不解锁布局**；"
        "**登记了 FP 样本 ≠ 能造 FP 控件**（`comp_fab.matrix` 的 `fp_construct` 仍为 false，见 D-018）",
        "depends_on": [],
        "ref": "`gen/scripts/call_plan.py` 的 `NEEDS_FP_CONTROL_SAMPLE(build)` 实测输出"
        "（Lead 2026-10-22 实跑）、`gen/extract/skeleton/skl_FPHb.xml`（仅 3 个 NumFloat64）",
        "g2_required": True,
    },
    # ---------------------------------------------------------------- P0：采集与证据
    {
        "id": "E1",
        "priority": "P0",
        "kind": "error_wire",
        "purpose": "拿到 error cluster 的**布线样本**：error in → error out 一条线。"
        "它同时是 `subvi_gen` 装配时 error 端子「接或不接」两种模式的对照证据"
        "（`SUBVI_GEN_NTERM_AUDIT.md` §3 的 `[待验证]`）。",
        "vi_name": "wire_error_passthrough.vi",
        "operation": "新建 VI；FP 放 1 个标准 Error In 控件（名 `error in`）+ 1 个标准 "
        "Error Out 指示器（名 `error out`）；BD 用线把 `error in` 的 error out 端子直连"
        "`error out` 的 error in 端子；FP 不接其他控件，BD 不放常量/循环；"
        "连接器不用分配（本项不取连接器知识）",
        "save_path": r"gen\templates\wire_error_passthrough.vi",
        "register_cmd": _register_evidence(
            r"gen\templates\wire_error_passthrough.vi", "wire_error_passthrough"
        ),
        "verify_cmd": f"& {PY} -X utf8 tools\\vi_ir.py "
        r"gen\templates\wire_error_passthrough.vi --json",
        "fail_judge": "① 保存时弹 `0x2`/`-488` 一类结构错误 → 记错误码，本项作废；"
        "② `vi_ir` 读回 `degradations` 含 `label_decode_failed` 或端子类型不是 "
        "`Cluster` → 控件不是标准 error cluster，重建；③ 读回没有 `Path`/`Cluster` 线样本"
        "（`source_changed_after_extract` 非空）→ 文件被 GUI 改过，重存一次",
        "cost_min": 4,
        "assembly_min": 2,
        "unlocks": 1,
        "unlocks_note": "解锁 `subvi_gen` 装配 error 线（14 个组件的 error in/out 都走它）",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §3（`:86-104`）",
        "g2_required": True,
    },
    {
        "id": "C1",
        "priority": "P0",
        "kind": "component_sample",
        "purpose": "组件 `util.wait_ms` 的连接器采样（3 端子，含 ErrorCluster 输入/输出）。"
        "采到后 `comp_fab` 才能离线造该组件（D-016）。",
        "vi_name": "sample_util_wait_ms.vi",
        "operation": "**照 `docs\\G2_SAMPLING_WORKSHEET_zh.md` §3.1 逐格做**"
        "（控件名/方向/类型表在该节；BD 留空；连接器按 slot 顺序 0→2 分配）。本工单不复制表格。",
        "save_path": r"gen\templates\sample_util_wait_ms.vi",
        "register_cmd": _samples_add(r"gen\templates\sample_util_wait_ms.vi", "util.wait_ms"),
        "verify_cmd": f"& {PY} -X utf8 tools\\samples.py lookup --id util.wait_ms\n"
        f"& {PY} -X utf8 tools\\comp_fab.py probe --id util.wait_ms",
        "fail_judge": "① `samples.py add` rc=1 → 签名与 registry 不符（逐字打印差异，别改 "
        "registry）；② `vi_ir` 读回 `terminal_count` ≠ 3 或 `conpane_no_assignments` → "
        "连接器格子没点满，返工；③ 端子名带 ` 2` 后缀 → 重名控件，删除重建",
        "cost_min": 8,
        "assembly_min": 6,
        "unlocks": 1,
        "unlocks_note": "解锁 `util.wait_ms` 组件（P0 里最简单，先拿到「组件可造」的完整链路）",
        "depends_on": [],
        "ref": "`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.1（`:51-116`）",
        "g2_required": True,
    },
    {
        "id": "C2",
        "priority": "P0",
        "kind": "component_sample",
        "purpose": "组件 `file.write_text` 的连接器采样（4 端子：Path + String + ErrorCluster×2）。",
        "vi_name": "sample_file_write_text.vi",
        "operation": "**照 `docs\\G2_SAMPLING_WORKSHEET_zh.md` §3.2**（4 端子是最小图案与"
        "12 槽图案的分水岭：采到的 `(Pattern, conId)` 是唯一事实来源）",
        "save_path": r"gen\templates\sample_file_write_text.vi",
        "register_cmd": _samples_add(r"gen\templates\sample_file_write_text.vi", "file.write_text"),
        "verify_cmd": f"& {PY} -X utf8 tools\\samples.py lookup --id file.write_text\n"
        f"& {PY} -X utf8 tools\\comp_fab.py probe --id file.write_text",
        "fail_judge": "同 C1；额外：4 端子若采到 `0x78/4815`（12 槽）→ 图案选大了，"
        "返工选「能容纳 4 端子的最小图案」",
        "cost_min": 10,
        "assembly_min": 8,
        "unlocks": 1,
        "unlocks_note": "解锁 `file.write_text` 组件",
        "depends_on": [],
        "ref": "`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.2（`:118-184`）",
        "g2_required": True,
    },
    {
        "id": "C3",
        "priority": "P0",
        "kind": "component_sample",
        "purpose": "组件 `file.read_text` 的连接器采样（4 端子：Path + String 输出 + ErrorCluster×2）。",
        "vi_name": "sample_file_read_text.vi",
        "operation": "**照 `docs\\G2_SAMPLING_WORKSHEET_zh.md` §3.3**（注意 `text` 是"
        "**显示控件**，方向错会被 `samples.py add` 的签名比对挡住）",
        "save_path": r"gen\templates\sample_file_read_text.vi",
        "register_cmd": _samples_add(r"gen\templates\sample_file_read_text.vi", "file.read_text"),
        "verify_cmd": f"& {PY} -X utf8 tools\\samples.py lookup --id file.read_text\n"
        f"& {PY} -X utf8 tools\\comp_fab.py probe --id file.read_text",
        "fail_judge": "同 C2；额外：`text` 建成了输入控件 → `samples.py add` 报签名不符"
        "（缺 String:output）→ 改方向重建，别改 registry",
        "cost_min": 10,
        "assembly_min": 8,
        "unlocks": 1,
        "unlocks_note": "解锁 `file.read_text` 组件",
        "depends_on": [],
        "ref": "`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.3（`:186-252`）",
        "g2_required": True,
    },
    {
        "id": "C4",
        "priority": "P0",
        "kind": "component_sample",
        "purpose": "组件 `util.elapsed_ms` 的连接器采样（4 端子，含 **Timestamp** 输入——"
        "`COMP_BD_GAP_result.md` 判定 Timestamp 是最硬的类型缺口，这里是唯一采样机会）。",
        "vi_name": "sample_util_elapsed_ms.vi",
        "operation": "**照 `docs\\G2_SAMPLING_WORKSHEET_zh.md` §3.4**（`t0` 用 Timestamp "
        "Control；`elapsed_ms` 是 I32 显示控件）",
        "save_path": r"gen\templates\sample_util_elapsed_ms.vi",
        "register_cmd": _samples_add(r"gen\templates\sample_util_elapsed_ms.vi", "util.elapsed_ms"),
        "verify_cmd": f"& {PY} -X utf8 tools\\samples.py lookup --id util.elapsed_ms\n"
        f"& {PY} -X utf8 tools\\comp_fab.py probe --id util.elapsed_ms",
        "fail_judge": "同 C1；额外：`t0` 若用了 Numeric(Double) 代替 Timestamp → 签名变成 "
        "`NumFloat64:input`，`add` rc=1；`elapsed_ms` 用了 DBL → 同上",
        "cost_min": 10,
        "assembly_min": 8,
        "unlocks": 1,
        "unlocks_note": "解锁 `util.elapsed_ms` 组件（也是仓库第一个 Timestamp 连接器样本）",
        "depends_on": [],
        "ref": "`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.4（`:254-320`）",
        "g2_required": True,
    },
    {
        "id": "C5",
        "priority": "P0",
        "kind": "component_sample",
        "purpose": "组件 `python.exec_capture` 的连接器采样（5 端子：String×2 + I32 + "
        "ErrorCluster×2；5 端子在本仓**没有先例**，是本轮最有信息量的一张）。",
        "vi_name": "sample_python_exec_capture.vi",
        "operation": "**照 `docs\\G2_SAMPLING_WORKSHEET_zh.md` §3.5**；连接器图案不要假设与 "
        "3/4 端子同构（D-014），选好后把实际 `(Pattern, conId)` 记下来",
        "save_path": r"gen\templates\sample_python_exec_capture.vi",
        "register_cmd": _samples_add(
            r"gen\templates\sample_python_exec_capture.vi", "python.exec_capture"
        ),
        "verify_cmd": f"& {PY} -X utf8 tools\\samples.py lookup --id python.exec_capture\n"
        f"& {PY} -X utf8 tools\\comp_fab.py probe --id python.exec_capture",
        "fail_judge": "① 5 端子连接器图案选不出来/分不满 5 个格子 → 换图案重试一次，仍不行"
        "就记「5 端子无标准图案」并停（这张失败会改写 M4-a 路线）；② 其余同 C1",
        "cost_min": 12,
        "assembly_min": 30,
        "unlocks": 1,
        "unlocks_note": "解锁 `python.exec_capture` 组件（装配还要 D11 donor + S1-S3 String 线）",
        "depends_on": ["D11", "S1", "S2"],
        "ref": "`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.5（`:322-391`）",
        "g2_required": True,
    },
    {
        "id": "C6",
        "priority": "P0",
        "kind": "component_sample",
        "purpose": "组件 `python.exec_json` 的连接器采样（5 端子，签名与 C5 相同，"
        "**不能复用 C5 的采样**——D-016 按签名登记，但两者签名一致时以先采到的那张为准，"
        "本项只补 `verified_at` 与候选 VI）。",
        "vi_name": "sample_python_exec_json.vi",
        "operation": "**照 `docs\\G2_SAMPLING_WORKSHEET_zh.md` §3.6**；若 C5 已采到同签名，"
        "本项可只保留「登记一条 `python.exec_json`」——先看 §5 可砍清单",
        "save_path": r"gen\templates\sample_python_exec_json.vi",
        "register_cmd": _samples_add(
            r"gen\templates\sample_python_exec_json.vi", "python.exec_json"
        ),
        "verify_cmd": f"& {PY} -X utf8 tools\\samples.py lookup --id python.exec_json\n"
        f"& {PY} -X utf8 tools\\comp_fab.py probe --id python.exec_json",
        "fail_judge": "同 C5。若 C5 与 C6 签名完全一致而 `samples.py lookup` 对 C6 仍报 "
        "`none`，说明签名比对本该命中却未命中 → 贴 `--json` 输出回来，**不要手改 "
        "samples.json**",
        "cost_min": 12,
        "assembly_min": 30,
        "unlocks": 1,
        "unlocks_note": "解锁 `python.exec_json` 组件",
        "depends_on": ["D11", "S1", "S2"],
        "ref": "`docs/G2_SAMPLING_WORKSHEET_zh.md` §3.6（`:393-464`）",
        "g2_required": True,
    },
    # ---------------------------------------------------------------- P1：装配阶段前置
    {
        "id": "S1",
        "priority": "P1",
        "kind": "string_wire",
        "purpose": "证据项 ①：String 控件 → 调用块 String 输入端子（单线）。"
        "`subvi_gen.py:312-328` 的线端点只碰过数值/布尔，String 线从没被程序化建过；"
        "没有这条样本，`python.exec_capture` 的 `command line` 没法接。",
        "vi_name": "wire_string_in.vi",
        "operation": "新建 VI；FP 1 个字符串输入控件（名 `in_str`）+ 1 个显示控件"
        "（名 `out_str`）；BD 放一个调用节点（Functions»Select a VI… 选 "
        "`vi.lib\\Platform\\system.llb\\System Exec.vi`），把 `in_str` 连到 "
        "`command line` 输入端子、`standard output` 连到 `out_str`；连接器不用分配",
        "save_path": r"gen\templates\wire_string_in.vi",
        "register_cmd": _register_evidence(r"gen\templates\wire_string_in.vi", "wire_string_in"),
        "verify_cmd": f"& {PY} -X utf8 tools\\vi_ir.py "
        r"gen\templates\wire_string_in.vi --json",
        "fail_judge": "① 保存时 `0x2` → 记错误码并停（说明 String 线本身不被 LabVIEW 接受，"
        "要改路线）；② `vi_ir` 读回 `subvi_refs` 为空 → 调用节点没建成，重做；"
        "③ `degradations` 含 `type_unresolved` → 类型没解析出来，贴 JSON 回来",
        "cost_min": 4,
        "assembly_min": 0,
        "unlocks": 1,
        "unlocks_note": "解锁 System Exec 的 String 输入线（C5/C6 装配的前置）",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §4（`:105-122`）",
        "g2_required": True,
    },
    {
        "id": "S2",
        "priority": "P1",
        "kind": "string_wire",
        "purpose": "证据项 ②：String 输出端子 → String 指示器（单线）。与 S1 成对，"
        "缺一条就不能断言「String 双向线都能建」。",
        "vi_name": "wire_string_out.vi",
        "operation": "新建 VI；FP 1 个字符串显示控件（名 `out_str`）；BD 放 "
        "`System Exec.vi` 调用节点，把 `standard output` 连到 `out_str`；"
        "其余端子悬空（这本身就是 §3 要证的「悬空合法」）",
        "save_path": r"gen\templates\wire_string_out.vi",
        "register_cmd": _register_evidence(r"gen\templates\wire_string_out.vi", "wire_string_out"),
        "verify_cmd": f"& {PY} -X utf8 tools\\vi_ir.py "
        r"gen\templates\wire_string_out.vi --json",
        "fail_judge": "同 S1；额外：若悬空 10 个端子导致保存 `0x2`，则「悬空合法」不成立，"
        "记下是哪几个端子被迫接线，回贴",
        "cost_min": 4,
        "assembly_min": 0,
        "unlocks": 1,
        "unlocks_note": "解锁 String 输出线 + 悬空端子保存判据",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §4（`:105-122`）",
        "g2_required": True,
    },
    {
        "id": "S3",
        "priority": "P1",
        "kind": "string_wire",
        "purpose": "证据项 ③：同一条 String 线带分支（一个输出接两个指示器）→ 验"
        "「一信号多端点」是否只在 F64 上成立（M5 机制）。",
        "vi_name": "wire_string_branch.vi",
        "operation": "新建 VI；FP 2 个字符串显示控件（`out_a`/`out_b`）；BD 放 "
        "`System Exec.vi`，把 `standard output` 用**分支线**同时接到两个显示控件（先连 "
        "`out_a`，再从线上拖一条到 `out_b`）",
        "save_path": r"gen\templates\wire_string_branch.vi",
        "register_cmd": _register_evidence(r"gen\templates\wire_string_branch.vi", "wire_string_branch"),
        "verify_cmd": f"& {PY} -X utf8 tools\\vi_ir.py "
        r"gen\templates\wire_string_branch.vi --json",
        "fail_judge": "若 LabVIEW 拒绝把分支线接在 String 上（或保存 `0x2`）→ 记「String "
        "分支不成立」，这会把 M5 分支机制的适用范围收窄到数值/布尔",
        "cost_min": 5,
        "assembly_min": 0,
        "unlocks": 1,
        "unlocks_note": "解锁 String 分支线（M5 机制的 String 侧验证）",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §4 第 3 条（`:122`）",
        "g2_required": True,
    },
    {
        "id": "D11",
        "priority": "P1",
        "kind": "donor",
        "purpose": "补 **11 端子 donor**：`subvi_gen.py:214-216` 要求 donor 端子数 = callee "
        "端子数，System Exec 是 11 端子，现在直接失败（`VERDICT=NO_DONOR`）。"
        "这是 `python.exec_capture`/`exec_json` 的唯一硬阻断。"
        "**注意**：S1/S2/S3 里有 System Exec 调用节点，提取进 `gen\\extract` 后 "
        "`donor_index` 可能已收录 11 端子块 —— 先做 S1–S3 再跑审计，若已 "
        "`VERDICT=DONOR_AVAILABLE` 则本项可跳过（省 5 分钟）。",
        "vi_name": "donor_11term.vi",
        "operation": "新建 VI（FP 可空）；BD 只放**一个**调用节点：Functions»Select a VI… "
        "选 `vi.lib\\Platform\\system.llb\\System Exec.vi`（自动带 11 个端子）；"
        "**不要连线、不要放常量/循环/局部变量**；保存后关闭（此 VI 只做 donor，不参与运行）",
        "save_path": r"gen\scan\refs\donor_11term.vi",
        "register_cmd": _donor_register(r"gen\scan\refs\donor_11term.vi", "donor_11term"),
        "verify_cmd": f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py --require-arity 11",
        "fail_judge": "① `VERDICT=NO_DONOR` 仍在 → 提取目录不在 `gen/scan/refs` 下或 "
        "`readRSRC` 没跑成功；② `VERDICT=NO_PARAMIDX`/`param_ok=0` → 块内 paramIdx 不连续，"
        "**不要手改 XML**，重建 donor；③ 审计输出 `ACCEPT` 但 `arity` 不是 11 → 选错 VI",
        "cost_min": 5,
        "assembly_min": 30,
        "unlocks": 2,
        "unlocks_note": "解锁 `python.exec_capture` + `python.exec_json` 两个组件的 BD 装配",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §1/§2（`:43-84`）、`donor_index.json` `by_term_count`",
        "g2_required": True,
    },
    {
        "id": "D6",
        "priority": "P1",
        "kind": "donor",
        "purpose": "补 **6 端子 donor**：`net.tcp_send_recv`（6 端子组件）与 "
        "`Easy VISA Write.vi`（6 端子 callee）都落在缺口上。",
        "vi_name": "donor_6term.vi",
        "operation": "新建 VI；BD 只放一个调用节点：`vi.lib\\Instr\\_easyvisa.llb\\"
        "Easy VISA Write.vi`（实测 6 端子）；不连线；保存",
        "save_path": r"gen\scan\refs\donor_6term.vi",
        "register_cmd": _donor_register(r"gen\scan\refs\donor_6term.vi", "donor_6term"),
        "verify_cmd": f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py --require-arity 6",
        "fail_judge": "同 D11；额外：Easy VISA 系列若是 private scope 放不上 BD → 换 "
        "`vi.lib\\Platform\\system.llb` 里任一 6 端子 VI（用 "
        "`tools\\vilib_audit.py --scan <dir>` 找 `terms=6`）",
        "cost_min": 4,
        "assembly_min": 12,
        "unlocks": 1,
        "unlocks_note": "解锁 `visa.write`/`net.tcp_send_recv` 的 BD 装配（P1）",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）",
        "g2_required": True,
    },
    {
        "id": "D7",
        "priority": "P1",
        "kind": "donor",
        "purpose": "补 **7 端子 donor**：`visa.read` 的 callee `Easy VISA Read.vi` 实测 7 端子。",
        "vi_name": "donor_7term.vi",
        "operation": "新建 VI；BD 只放一个调用节点：`vi.lib\\Instr\\_easyvisa.llb\\"
        "Easy VISA Read.vi`（实测 7 端子）；不连线；保存",
        "save_path": r"gen\scan\refs\donor_7term.vi",
        "register_cmd": _donor_register(r"gen\scan\refs\donor_7term.vi", "donor_7term"),
        "verify_cmd": f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py --require-arity 7",
        "fail_judge": "同 D11",
        "cost_min": 4,
        "assembly_min": 12,
        "unlocks": 1,
        "unlocks_note": "解锁 `visa.read` 的 BD 装配（P1）",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）",
        "g2_required": True,
    },
    {
        "id": "D9",
        "priority": "P1",
        "kind": "donor",
        "purpose": "补 **9 端子 donor**：`visa.query` 的 callee `Easy VISA Write & Read.vi` "
        "实测 9 端子。",
        "vi_name": "donor_9term.vi",
        "operation": "新建 VI；BD 只放一个调用节点：`vi.lib\\Instr\\_easyvisa.llb\\"
        "Easy VISA Write & Read.vi`（实测 9 端子）；不连线；保存",
        "save_path": r"gen\scan\refs\donor_9term.vi",
        "register_cmd": _donor_register(r"gen\scan\refs\donor_9term.vi", "donor_9term"),
        "verify_cmd": f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py --require-arity 9",
        "fail_judge": "同 D11",
        "cost_min": 4,
        "assembly_min": 15,
        "unlocks": 1,
        "unlocks_note": "解锁 `visa.query` 的 BD 装配（P1）",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）",
        "g2_required": True,
    },
    {
        "id": "D2",
        "priority": "P1",
        "kind": "donor",
        "purpose": "补 **2 端子 donor**（最低价值）：registry 里没有任何组件需要 2 端子 callee，"
        "只有 `visa.close`（无 VI，`NEEDS_NEW_PRIM`）将来可能需要。**默认砍掉**。",
        "vi_name": "donor_2term.vi",
        "operation": "新建 VI；BD 只放一个调用节点：`vi.lib\\Platform\\3dgraph.llb\\"
        "Convert OLE Color.vi`（实测 2 端子）；不连线；保存",
        "save_path": r"gen\scan\refs\donor_2term.vi",
        "register_cmd": _donor_register(r"gen\scan\refs\donor_2term.vi", "donor_2term"),
        "verify_cmd": f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py --require-arity 2",
        "fail_judge": "同 D11；若 `_easyvisa` 里有 2 端子 VI 更合适（`vilib_audit --scan` 找 "
        "`terms=2`），优先用业务相关的那个",
        "cost_min": 3,
        "assembly_min": 8,
        "unlocks": 0,
        "unlocks_note": "不解锁任何现有组件（纯补齐全集）",
        "depends_on": [],
        "ref": "`SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）",
        "g2_required": True,
    },
]

FIELDS = (
    "id",
    "purpose",
    "vi_name",
    "operation",
    "save_path",
    "register_cmd",
    "verify_cmd",
    "fail_judge",
)


def score(item: dict) -> float:
    """采集分 = 解锁数 ÷ 采集成本。"""
    return round(item["unlocks"] / max(1, item["cost_min"]), 3)


def score_eff(item: dict) -> float:
    """有效分 = 解锁数 ÷（采集成本 + 下游装配成本）。工单按这个排序。"""
    return round(item["unlocks"] / max(1, item["cost_min"] + item.get("assembly_min", 0)), 3)


def order(items: list[dict], priority: str = "all") -> list[dict]:
    """P0 组先于 P1 组；组内按有效分降序，同分按采集成本升序、再按 id。"""
    selected = [i for i in items if priority == "all" or i["priority"] == priority]
    return sorted(
        selected,
        key=lambda i: (0 if i["priority"] == "P0" else 1, -score_eff(i), i["cost_min"], i["id"]),
    )


def summary(items: list[dict]) -> dict:
    """统计：条目数、耗时、优先级分布、按 kind 分布。"""
    total = sum(i["cost_min"] for i in items)
    by_kind: dict[str, int] = {}
    for i in items:
        by_kind[i["kind"]] = by_kind.get(i["kind"], 0) + 1
    return {
        "count": len(items),
        "p0_count": sum(1 for i in items if i["priority"] == "P0"),
        "p1_count": sum(1 for i in items if i["priority"] == "P1"),
        "total_minutes": total,
        "p0_minutes": sum(i["cost_min"] for i in items if i["priority"] == "P0"),
        "p1_minutes": sum(i["cost_min"] for i in items if i["priority"] == "P1"),
        "cut_minutes": sum(i["cost_min"] for i in items if i["unlocks"] == 0),
        "by_kind": dict(sorted(by_kind.items())),
    }


def to_payload(items: list[dict], priority: str = "all") -> dict:
    """机器可读载荷（--json）。"""
    ordered = order(items, priority)
    return {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "priority": priority,
        "summary": summary(ordered),
        "order": [i["id"] for i in ordered],
        "items": [
            {
                **{k: i[k] for k in FIELDS},
                "priority": i["priority"],
                "kind": i["kind"],
                "cost_min": i["cost_min"],
                "assembly_min": i.get("assembly_min", 0),
                "unlocks": i["unlocks"],
                "unlocks_note": i["unlocks_note"],
                "score": score(i),
                "score_eff": score_eff(i),
                "depends_on": list(i.get("depends_on", [])),
                "ref": i["ref"],
                "g2_required": bool(i["g2_required"]),
            }
            for i in ordered
        ],
    }


def _md_escape(text: str) -> str:
    return text.replace("|", r"\|")


def render_markdown(items: list[dict], priority: str = "all") -> str:
    ordered = order(items, priority)
    stats = summary(ordered)
    lines: list[str] = []
    add = lines.append
    add("# 一次性 GUI 采集工单（按价值排序）")
    add("")
    add("> **生成物，不要手改**：重生成 = "
        f"`{PY} -X utf8 tools\\gui_collection_plan.py`；"
        "漂移校验 = `--check`（rc=1 表示有人手改了）。")
    add(f"> schema `{SCHEMA}` v{TOOL_VERSION}；"
        f"条目 **{stats['count']}**（P0 {stats['p0_count']} / P1 {stats['p1_count']}）；"
        f"预计总耗时 **{stats['total_minutes']} 分钟**"
        f"（P0 {stats['p0_minutes']} / P1 {stats['p1_minutes']}）。")
    add("> 组件采样的具体控件表**不在本页重复**，看 [G2_SAMPLING_WORKSHEET_zh.md]"
        "(G2_SAMPLING_WORKSHEET_zh.md) 对应章节（§3.1–§3.6）。")
    add("")
    add("## 0 顺序铁律：先跑完 G2，再做采集")
    add("")
    add("**G2 六步门禁（`tools\\g2_gate.py`）必须在任何采集动作之前跑完并回填 S1。**")
    add("")
    add("1. **失败归因**：G2 红了是「既有能力坏了」，采集红了是「新采的东西不对」。"
        "一次开机里混着做，出红时无法判断是环境（COM/宿主）还是新 VI；")
    add("2. **台账干净**：S1 记录的是**当前仓库状态**的 27/27 + golden 28/28；采集会改"
        "`components\\samples.json` 与 `gen\\scan\\refs\\donor_index.json`（两者都有漂移检测："
        "`samples.py validate`、`donor_index.py --check`）。先 G2 再采集，S1 对应的是"
        "「未掺入新采样」的状态，事后做 diff 才分得清是回归坏了还是采样变了；")
    add("3. **代价不对称**：G2 只 8–12 分钟且能自动停手（`g2_gate.py` 一步红就停），"
        "采集各项互相独立、可中断，天然适合排在后面。")
    add("")
    add("**例外（必须先于 G2 做的项）**：本工单没有任何一项需要在 G2 之前做。"
        "唯一需要提前准备的是**离线**命令（`readRSRC` 提取、`vi_ir` 读回），"
        "它们不占 LabVIEW，可在开机前先跑一遍验证脚本可用。")
    add("")
    add("## 1 排序总表（按「有效分」降序；P0 整组先于 P1）")
    add("")
    add("> 有效分 = 解锁下游数量 ÷（采集分钟 + 下游装配分钟）。"
        "只看采集分的纯比值另列「采集分」供对照。")
    add("")
    add("| # | id | 优先级 | 类别 | 新建 VI | 采集min | 装配min | 解锁 | 有效分 | 采集分 |")
    add("|---|----|--------|------|---------|--------:|--------:|-----:|-------:|-------:|")
    for n, i in enumerate(ordered, 1):
        add(f"| {n} | `{i['id']}` | {i['priority']} | {i['kind']} | `{i['vi_name']}` | "
            f"{i['cost_min']} | {i.get('assembly_min', 0)} | {i['unlocks']} | "
            f"{score_eff(i)} | {score(i)} |")
    add("")
    add("## 2 逐项工单（每项 8 个字段）")
    add("")
    for n, i in enumerate(ordered, 1):
        add(f"### {n}. `{i['id']}` — {i['vi_name']}（{i['priority']}，"
            f"采集 {i['cost_min']} 分钟 + 下游装配 {i.get('assembly_min', 0)} 分钟）")
        add("")
        add(f"- **目的（解锁什么）**：{i['purpose']}")
        add(f"- **新建 VI 名称**：`{i['vi_name']}`")
        add(f"- **具体操作**：{i['operation']}")
        add(f"- **保存路径**：`{i['save_path']}`")
        add("- **登记命令**（可直接复制）：")
        add("")
        add("```powershell")
        for cmd_line in i["register_cmd"].split("\n"):
            add(cmd_line)
        add("```")
        add("")
        add("- **验证命令**：")
        add("")
        add("```powershell")
        for cmd_line in i["verify_cmd"].split("\n"):
            add(cmd_line)
        add("```")
        add("")
        add(f"- **若失败的判定**：{i['fail_judge']}")
        add(f"- **依赖**：{'、'.join('`' + d + '`' for d in i.get('depends_on', [])) or '无'}"
            f"；**依据**：{i['ref']}；**需 LabVIEW 在场**：{'是' if i['g2_required'] else '否'}")
        add("")
    add("## 3 依赖与建议执行顺序")
    add("")
    deps = [(i["id"], i.get("depends_on", [])) for i in ordered if i.get("depends_on")]
    if deps:
        add("| 项 | 依赖 | 说明 |")
        add("|----|------|------|")
        for item_id, dep_list in deps:
            joined = "、".join("`" + d + "`" for d in dep_list)
            add(f"| `{item_id}` | {joined} | 依赖只表示「装配时需要」，采集本身可任意顺序 |")
    else:
        add("（无依赖）")
    add("")
    add("推荐批次（每批可独立中断）：")
    add("")
    add("1. **G2 六步 + S1**（8–12 分钟，`tools\\g2_gate.py`）；")
    add("2. **P0 最小集**：`Z1` → `E1` → `C1` → `C2` → `C3`（约 "
        f"{sum(i['cost_min'] for i in ordered if i['id'] in {'Z1', 'E1', 'C1', 'C2', 'C3'})} 分钟）；")
    add("3. **P0 余项**：`C4` → `C5` → `C6`；")
    add("4. **P1**：String 三条（`S1`–`S3`）→ donor 四件（`D6`/`D7`/`D9`/`D11`）→ `D2` 默认不做。")
    add("")
    add("## 4 统一登记与验收（每项做完立刻跑，别攒到最后）")
    add("")
    add("**先看这里：采完可一条命令登记全部**（wave-29，D-025；扫 `gen\\templates\\sample_*.vi`、按签名自动对组件、多匹配报 AMBIGUOUS 要求 `--map`、不猜）：")
    add("")
    add("```powershell")
    add(f"& {PY} -X utf8 tools\\sample_register.py scan --from gen\\templates")
    add(f"& {PY} -X utf8 tools\\sample_register.py scan --from gen\\templates "
        f"--verified-at {ISO_HINT} --host-version 25.1f0 --apply")
    add("")
    add("# FP 控件采样（Z1）走另一条通道（D-018）")
    add(f"& {PY} -X utf8 tools\\fp_samples.py add-all --vi gen\\templates\\fp_control_zoo.vi")
    add(f"& {PY} -X utf8 tools\\fp_samples.py validate")
    add("```")
    add("")
    add("**单项手工登记**（等价；AMBIGUOUS 时用 `--map` 显式指定。D-016 唯一事实来源是 `components\\samples.json`）：")
    add("**组件采样登记**（D-016，唯一事实来源是 `components\\samples.json`）：")
    add("")
    add("```powershell")
    add(f"& {PY} -X utf8 tools\\samples.py add --vi <采样 VI> --id <组件 id> "
        f"--verified-at {ISO_HINT} --host-version 25.1f0")
    add(f"& {PY} -X utf8 tools\\samples.py lookup --id <组件 id>   # 期望 status=exact")
    add("```")
    add("")
    add("**donor 登记**（先提取，再重建索引，再审计）：")
    add("")
    add("```powershell")
    add('$env:PYTHONPATH = "D:\\labviewAI\\lib\\pylabview"')
    add(f"& {PY} -X utf8 D:\\labviewAI\\lib\\pylabview\\pylabview\\readRSRC.py -x "
        "-i <donor VI> -m gen\\scan\\refs\\<name>\\<name>.xml")
    add(f"& {PY} -X utf8 tools\\donor_index.py")
    add(f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py --require-arity <N>   "
        "# 期望 VERDICT=DONOR_AVAILABLE")
    add("```")
    add("")
    add("**收尾总验收**（全部做完后，离线跑）：")
    add("")
    add("```powershell")
    add(f"& {PY} -X utf8 tools\\samples.py validate          # 期望覆盖 P0 6/6")
    add(f"& {PY} -X utf8 tools\\subvi_nt_term_audit.py        # 期望 DONOR_ARITIES 含 6,7,9,11")
    add(f"& {PY} -X utf8 tools\\gui_collection_plan.py --check # 期望 rc=0")
    add("```")
    add("")
    add("## 5 可砍清单（时间不够时从这里砍）")
    add("")
    cut = [i for i in ordered if i["unlocks"] == 0]
    if cut:
        add("| id | 为什么可砍 |")
        add("|----|------------|")
        for i in cut:
            add(f"| `{i['id']}` | {i['unlocks_note']} |")
        add("")
    add("- `Z1`（控件工厂）**不可砍**：它排第一不是因为便宜，是因为 `NEEDS_FP_CONTROL_SAMPLE` "
        "卡住 6 类端子，砍掉它等于把 `visa.*`/`python.exec_*` 全部推迟一整轮；")
    add("- `C6` 与 `C5` 签名相同：若 `C5` 已让 `samples.py lookup --id python.exec_capture` "
        "变 `exact`，`C6` 只需补登记（省约 12 分钟），除非要独立的多态调用链样本；")
    add("- `S3`（String 分支）可推迟到 M5 分支机制那轮，不影响 `python.exec_*` 装配；")
    add("- `D11`（11 端子 donor）**可能不必单独建**：S1/S2/S3 里就有 System Exec 调用节点，"
        "提取后先跑 `tools\\subvi_nt_term_audit.py --require-arity 11`，"
        "已 `DONOR_AVAILABLE` 就跳过（省 5 分钟）；")
    add("- `D7`/`D9`（VISA Read/Query donor）只在做 P1 `visa.*` 时需要，A 轴可先走 TCP 直连。")
    add("")
    add("## 6 与 Lead 判断的差异（数据说话）")
    add("")
    add("1. **「4 端子 donor 价值最高」在 donor 口径不成立**："
        "4 端子 donor **已存在**（`gen\\scan\\refs\\squares` uid=247，"
        "`SUBVI_GEN_NTERM_AUDIT.md` §1），不需要采。它的价值在**组件采样**口径成立："
        "`C2`/`C3`/`C4` 三张 4 端子采样 VI 同时解锁 3 个 P0 组件，"
        "并且是 4→N 端子装配的最小增量载体（§2 最小可验证增量）。")
    add("2. **「11 端子 donor 最低」在采集口径不成立、在装配口径成立**："
        "建一张 11 端子 donor 只要 4–5 分钟（放一个 `System Exec.vi` 调用节点即可，"
        "不用接线）；真正昂贵的是它的**装配**（11 条线 + String 常量 + 输出解析，约 30 分钟）。"
        "本工单用「有效分」把下游装配成本计入，`D11` 因此排到 P1 靠后，与你的直觉一致；"
        "纯采集分会让它排到 P1 第一。")
    add("3. **新增：`Z1`（控件工厂）应当是 P0 第 1 位（本工单已排）**。你转述的实测 "
        "`NEEDS_FP_CONTROL_SAMPLE(build)` 比 connector 采样更底层：`gen/extract/skeleton/"
        "skl_FPHb.xml` 只有 3 个 NumFloat64 控件，任何非数值端子的 callee 都装配不了。"
        "一颗 16 对象的 zoo VI（10 分钟）一次性解开 String/Path/ErrorCluster/Boolean/Array 五族，"
        "有效分 0.6，是全表最高。**但要说清它不解锁布局**：`call_plan` 的 "
        "`UNSUPPORTED_LAYOUT(build)` 说明现有 call-site 骨架只支持「1 输出」或「1 输出+2 输入」，"
        "System Exec（11 端子、多进多出）即使类型齐了也装不上，那是代码层工作。"
        "所以**不要承诺「采了 zoo 就能装 System Exec」**。")
    add("4. **String 三条不是纯 P1**：它们是 `C5`/`C6` 装配的**前置**（`depends_on` 已标注），"
        "但**不阻塞采样**——采样 VI 的 BD 是空的，不需要任何 String 线。"
        "所以它们可以安心排在 G2 之后、装配之前。")
    add("")
    add("## 7 证据索引")
    add("")
    add("- donor 库存与缺口：`gen/scan/refs/donor_index.json`（`donor_index/v1`）、"
        "`docs/review/SUBVI_GEN_NTERM_AUDIT.md` §1（`:43-63`）")
    add("- `subvi_gen` 硬约束：`gen/scripts/subvi_gen.py:214-216`（端子数必须相等）、"
        "`:244-263`（每端子一槽）、`:312-328`（线端点写死 3 条）")
    add("- String/error 待验证项：`docs/review/SUBVI_GEN_NTERM_AUDIT.md` §3（`:86-104`）、"
        "§4（`:105-122`）")
    add("- 采样登记 schema：`components/samples.json`、`tools/samples.py`（`labview-samples/v1`）")
    add("- G2 前置与判据：`docs/G2_RUNBOOK_zh.md`（`:43-80`）、"
        "`docs/G2_DAY_CHECKLIST_zh.md`（`:43-71`）")
    add("- 已测 callee 端子数：`docs/review/VILIB_AUDIT_result.md`、"
        "`docs/review/COMP_BD_GAP_result.md`（`_easyvisa.llb` 8 个 VI 实测 4/5/6/7/9/14 端子）")
    add("")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gui_collection_plan.py",
        description="合并 4 类 GUI 人工采集项 → 单一按优先级排序的工单（文档 GUI_COLLECTION_ORDER_zh.md）",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出路径（默认 docs/GUI_COLLECTION_ORDER_zh.md）")
    parser.add_argument("--check", action="store_true", help="幂等校验：与仓内文件比对，漂移 rc=1")
    parser.add_argument("--json", action="store_true", help="打印机器可读 JSON（不写盘）")
    parser.add_argument(
        "--priority",
        choices=("P0", "P1", "all"),
        default="all",
        help="只输出某一优先级（P0/P1）或全部（all）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.check:
        if not args.out.exists():
            print(f"GUI_COLLECTION_PLAN=MISSING {args.out}")
            return EXIT_DRIFT
        expected = render_markdown(ITEMS, "all")
        actual = args.out.read_text(encoding="utf-8")
        if expected == actual:
            print(f"GUI_COLLECTION_PLAN=OK {args.out}")
            return EXIT_OK
        print(f"GUI_COLLECTION_PLAN=DRIFT {args.out}（重跑工具重生成）")
        return EXIT_DRIFT

    if args.json:
        payload = to_payload(ITEMS, args.priority)
        print(json.dumps(payload, ensure_ascii=True, indent=2))
        return EXIT_OK

    text = render_markdown(ITEMS, args.priority)
    try:
        args.out.write_text(text, encoding="utf-8", newline="\n")
    except IsADirectoryError:
        print(f"错误：输出路径是目录 {args.out}")
        return EXIT_USAGE
    stats = summary(order(ITEMS, args.priority))
    print(
        f"GUI_COLLECTION_PLAN=WRITTEN {args.out} items={stats['count']} "
        f"minutes={stats['total_minutes']}"
    )
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
