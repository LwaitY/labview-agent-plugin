#!/usr/bin/env python3
"""comp_bd_gap — 组件 BD 行为可行性的可执行清单（task-29，全离线、零 COM）

问题：即便 FP 与连接器采样齐了（见 docs/review/COMP_FAB_result.md），
每个组件*框图行为*需要的原语 / vi.lib VI，我们造得出来吗？

做法：把 `components/registry.json` 的 14 个组件的 BD 需求写成**声明式清单**
（`COMPONENTS`），再逐条核对证据是否真实存在 —— 而不是在报告里手写结论：

  prim     : `gen/scan/prim_lib.json` 的 `prims[key].verified` 必须为 true
  vilib    : `<LabVIEW>/vi.lib/<rel>` 必须存在（无 LabVIEW 时记 unverified，不判红）
  template : `gen/extract/<rel>` 必须存在
  const    : 数值常量（T6 已验证）；无 PrimID 可核对
  gap      : 已知能力缺口（无生成器路径），无需核对
  none     : 明确"全仓无"的能力，必须在 reason 里说明

结论四选一：
  CAN_GENERATE_OFFLINE : 现有生成器今天就能拼出（无需新代码）
  CAN_CALL_VILIB       : 依赖一个文件级可调用的 vi.lib VI，但需要通用 N 端子 vi.lib 调用能力
  NEEDS_NEW_PRIM       : 必须先在 GUI 采样新原语（原语无样本）
  NEEDS_HANDMADE       : 无生成器路径，只能 GUI 手搭模板

用法:
  python -X utf8 tools/comp_bd_gap.py            # 逐组件表 + 汇总
  python -X utf8 tools/comp_bd_gap.py --check    # 只做证据核对
  python -X utf8 tools/comp_bd_gap.py --json     # 机读
  python -X utf8 tools/comp_bd_gap.py --only python.exec_capture
退出码: 0 正常且证据一致 · 2 用法/输入错误 · 4 证据不一致（声称的 prim/模板/vi.lib 不存在）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = REPO / "components" / "registry.json"
PRIM_LIB = REPO / "gen" / "scan" / "prim_lib.json"
EXTRACT = REPO / "gen" / "extract"

VERDICTS = ("CAN_GENERATE_OFFLINE", "CAN_CALL_VILIB", "NEEDS_NEW_PRIM", "NEEDS_HANDMADE")
PRIORITIES = ("P0", "P1")

# ---------------------------------------------------------------------------
# 声明式清单：每个组件 BD 行为需要什么（证据由 _check 动态核对，不在此硬编码）
# ---------------------------------------------------------------------------
COMPONENTS: list[dict[str, Any]] = [
    {
        "id": "util.wait_ms",
        "p": "P0",
        "verdict": "CAN_CALL_VILIB",
        "reason": "BD=Multiply(ms×0.001) + 1 次 vi.lib 调用；两者都已在库/机上，缺的是 N 端子混合类型调用",
        "nodes": [
            {"kind": "vilib", "rel": "Utility/High Resolution Polling Wait.vi",
             "what": "秒级等待（3 端子：error out/in + seconds F64）"},
            {"kind": "prim", "key": "1052_105", "what": "ms → s 换算（乘 0.001）"},
            {"kind": "const", "what": "数值常量 0.001（常量路径 T6 已验证）"},
            {"kind": "gap", "what": "subvi_gen 只验过 3 端子全数值/1 端子 vilib，未验 Cluster 端子"},
        ],
        "boundary": "I32→F64 自动强制转换点是否被 wireTable 接受 [待验证]",
    },
    {
        "id": "file.write_text",
        "p": "P0",
        "verdict": "NEEDS_HANDMADE",
        "reason": "任意文本写需 Open File+ → Write File+ (string) → Close File+ 三段 refnum 链；"
                  "file_gen 的 write 模式写的是 2D DBL 的 TAB 分隔表（模板 callee 固定），不是任意文本",
        "nodes": [
            {"kind": "vilib", "rel": "Utility/file.llb/Write File+ (string).vi",
             "what": "写字符串（9 端子；需 Refnum in/out 串联）"},
            {"kind": "gap", "what": "Refnum/Path 常量与 Refnum 线无任何生成器代码"},
            {"kind": "none", "what": "refnum 链拼装（Open/Write/Close 三个 iUse 节点 + 类型闭包 ×3）"},
        ],
        "boundary": "Path 常量与 Refnum 类型在 VCTP 闭包里未验证；模板法只能整体手搭",
    },
    {
        "id": "file.read_text",
        "p": "P0",
        "verdict": "NEEDS_HANDMADE",
        "reason": "任意文本读需 Open File+ → Read File+ (string) → Close File+；同样受 refnum 链限制",
        "nodes": [
            {"kind": "vilib", "rel": "Utility/file.llb/Read File+ (string).vi",
             "what": "读字符串（12 端子；EOF/count/pos 等默认值）"},
            {"kind": "gap", "what": "refnum 链拼装 + Path 常量，均无代码"},
        ],
        "boundary": "同 file.write_text；示例缺口条 `Write Characters To File.vi` 因缺 General Error Handler.vi 直接 BLOCKED_MISSING_DEP",
    },
    {
        "id": "util.elapsed_ms",
        "p": "P0",
        "verdict": "NEEDS_HANDMADE",
        "reason": "Timestamp 类型在原语库/FP 样本/类型定义里全仓为零，BD 只能手搭（或产品上改签名为 I32 Tick Count）",
        "nodes": [
            {"kind": "none", "what": "Timestamp 类型：prim_lib 0 条、catalog 181 键中 0 条、FP 样本 0 个"},
            {"kind": "prim", "key": "1051_104", "what": "若改签名：Subtract 求差（减去后仍需 Timestamp→数值换算）"},
        ],
        "boundary": "Timestamp 是硬边界：无原语样本、无 FP 输出样本、无 ConstValue 编码样本",
    },
    {
        "id": "python.exec_capture",
        "p": "P0",
        "verdict": "CAN_CALL_VILIB",
        "reason": "BD=1 个 System Exec 标准调用；11 端子中只需接 5 个（command/standard output/return code/error in/error out），其余走默认值",
        "nodes": [
            {"kind": "vilib", "rel": "Platform/system.llb/System Exec.vi",
             "what": "执行命令（11 端子，pattern 0x78 / conId 4815，deps 0，types 54）"},
            {"kind": "gap", "what": "N 端子 vi.lib 调用泛化（type_import 54 类型闭包 vs 现验过 6 类型）"},
            {"kind": "gap", "what": "未接端子的默认值语义（LabVIEW 允许留空，但本仓库未验证过留空端子）"},
        ],
        "boundary": "String 与 I32 输出可走现有指示器；error cluster 直通线未验证",
    },
    {
        "id": "python.exec_json",
        "p": "P0",
        "verdict": "CAN_CALL_VILIB",
        "reason": "与 exec_capture 同一 BD（同一 System Exec 调用），差别只在第二输出槽名与语义",
        "nodes": [
            {"kind": "vilib", "rel": "Platform/system.llb/System Exec.vi",
             "what": "执行命令（同一 VI，输出即 JSON 文本）"},
            {"kind": "gap", "what": "同 exec_capture：N 端子 vi.lib 调用泛化"},
        ],
        "boundary": "JSON 解析（string→簇）不在组件范围内；组件只回传原始文本",
    },
    {
        "id": "visa.open",
        "p": "P1",
        "verdict": "CAN_CALL_VILIB",
        "reason": "vi.lib 有 Easy VISA Open.vi（4 端子）；VISA Open 原语无样本",
        "nodes": [
            {"kind": "vilib", "rel": "Instr/_easyvisa.llb/Easy VISA Open.vi",
             "what": "打开 VISA 会话（4 端子）"},
            {"kind": "gap", "what": "VISA Refnum 类型未在类型闭包里验证过"},
        ],
        "boundary": "运行期还需 NI-VISA 组件（本机 SysWOW64\\visa32.dll 缺失，见 MASTER_PLAN_v2_zh.md:50）",
    },
    {
        "id": "visa.write",
        "p": "P1",
        "verdict": "CAN_CALL_VILIB",
        "reason": "vi.lib 有 Easy VISA Write.vi；VISA Write 原语无样本",
        "nodes": [
            {"kind": "vilib", "rel": "Instr/_easyvisa.llb/Easy VISA Write.vi",
             "what": "写 VISA（session + data + error）"},
            {"kind": "gap", "what": "VISA Refnum 输入线（从 caller 的 session 控件到 iUse 端子）未验证"},
        ],
        "boundary": "同 visa.open 的运行期 VISA 依赖",
    },
    {
        "id": "visa.read",
        "p": "P1",
        "verdict": "CAN_CALL_VILIB",
        "reason": "vi.lib 有 Easy VISA Read.vi（7 端子）",
        "nodes": [
            {"kind": "vilib", "rel": "Instr/_easyvisa.llb/Easy VISA Read.vi",
             "what": "读 VISA（7 端子）"},
            {"kind": "gap", "what": "同 visa.write"},
        ],
        "boundary": "同 visa.open 的运行期 VISA 依赖",
    },
    {
        "id": "visa.close",
        "p": "P1",
        "verdict": "NEEDS_NEW_PRIM",
        "reason": "VISA Close 在 LabVIEW 里只有原语、全库无对应 VI（_visa.llb 只有 ctl/Property 类）；原语无样本",
        "nodes": [
            {"kind": "none", "what": "vi.lib 无 VISA Close.vi（仅 Instr/serial.llb/Close Serial Driver.vi，串口专用）"},
            {"kind": "gap", "what": "必须先 GUI 采样 VISA Close 原语，或改用 VISA Property + 手搭"},
        ],
        "boundary": "这是 P1 里唯一没有 vi.lib VI 兜底的组件",
    },
    {
        "id": "visa.query",
        "p": "P1",
        "verdict": "CAN_CALL_VILIB",
        "reason": "vi.lib 有 Easy VISA Write & Read.vi，一次调用覆盖 query 语义",
        "nodes": [
            {"kind": "vilib", "rel": "Instr/_easyvisa.llb/Easy VISA Write & Read.vi",
             "what": "写+读（query 组合）"},
            {"kind": "gap", "what": "同 visa.write 的 Refnum 线"},
        ],
        "boundary": "同 visa.open 的运行期 VISA 依赖",
    },
    {
        "id": "file.write_csv",
        "p": "P1",
        "verdict": "CAN_GENERATE_OFFLINE",
        "reason": "file_gen write 模式已端到端验证（batch_run 27/27 含 file_write）；但分隔符被模板锁成 TAB，delimiter 端子无法参数化",
        "nodes": [
            {"kind": "template", "rel": "file_write_template/file_write_template.xml",
             "what": "write 模板提取（callee = Write Delimited Spreadsheet (DBL).vi）"},
        ],
        "boundary": "模板行为锁定：add/transpose 可控，delimiter 不可控",
    },
    {
        "id": "file.read_csv",
        "p": "P1",
        "verdict": "CAN_GENERATE_OFFLINE",
        "reason": "file_gen read 模式已验证；同样被模板锁成 TAB",
        "nodes": [
            {"kind": "template", "rel": "file_read_template/file_read_template.xml",
             "what": "read 模板提取（callee = Read Delimited Spreadsheet (DBL).vi）"},
        ],
        "boundary": "同 file.write_csv",
    },
    {
        "id": "net.tcp_send_recv",
        "p": "P1",
        "verdict": "NEEDS_NEW_PRIM",
        "reason": "TCP Open/Write/Read/Close 均为原语（非 VI），全仓无任何样本（JSON 搜 TCP 关键词 0 命中）",
        "nodes": [
            {"kind": "none", "what": "TCP 原语族（Open Connection/Write/Read/Close）无采样、无 prim_lib 条目"},
            {"kind": "gap", "what": "需 GUI 采样 4 个原语 + U16 端口类型 + Refnum 链"},
        ],
        "boundary": "端口 U16、超时、错误簇都需新原语；比 visa.close 更重",
    },
    # --- North Star 缺口组件（task-38 补进 registry；BD 分档见 docs/review/REGISTRY_NORTHSTAR_result.md）---
    {
        "id": "visa.measure",
        "p": "P0",
        "verdict": "CAN_CALL_VILIB",
        "reason": "BD=Easy VISA Write & Read.vi（9 端子，pattern 0xD0/conId 4826）循环 N 次；"
                  "循环 + 数组累积可复用现有 loop_gen，VISA 调用是 9 端子混合类型",
        "nodes": [
            {"kind": "vilib", "rel": "Instr/_easyvisa.llb/Easy VISA Write & Read.vi",
             "what": "query 一次（写命令 + 读响应，9 端子）"},
            {"kind": "gap", "what": "9 端子 vi.lib 调用泛化（donor 无同签名；VISA Refnum/String 端子）"},
            {"kind": "gap", "what": "For 循环内调用子VI + 数组累积（现有 loop_gen 只在顶层直线验证过）"},
        ],
        "boundary": "运行期需 32 位 NI-VISA（SysWOW64\\visa32.dll 缺失）；返回 String 需 parse.float_list 衔接",
    },
    {
        "id": "parse.float_list",
        "p": "P0",
        "verdict": "NEEDS_NEW_PRIM",
        "reason": "SCPI 响应 → 数值数组需要 String→Array<NumFloat64> 解析；全仓无 Spreadsheet String to Array 原语样本，"
                  "也没有 String 常量/隧道样本",
        "nodes": [
            {"kind": "none", "what": "Spreadsheet String to Array 原语无采样、无 prim_lib 条目"},
            {"kind": "gap", "what": "String 常量（分隔符 \\n / ','）+ String 隧道均无样本"},
            {"kind": "gap", "what": "Array<NumFloat64> 类型闭包与输出指示器无 FP 样本"},
        ],
        "boundary": "D-014 下需 GUI 采样该原语与 String 常量；否则只能整体手工造",
    },
    {
        "id": "stats.mean",
        "p": "P0",
        "verdict": "CAN_CALL_VILIB",
        "reason": "BD=Mean (DBL).vi（3 端子，pattern 0x12/conId 4802）：数组入 + 均值出 + error 通",
        "nodes": [
            {"kind": "vilib", "rel": "Analysis/baseanly.llb/Mean (DBL).vi",
             "what": "数组均值（3 端子；pattern 0x12 与 0x10 同族但不同图案）"},
            {"kind": "gap", "what": "Dbl Array 输入线（从 parse.float_list 输出到本节点）未验证"},
        ],
        "boundary": "3 端子可规划（call_plan v2 已有 3 端子 exact donor），但 pattern 0x12 与既有 0x10 采样不同 → 需采样",
    },
    {
        "id": "assert.compare",
        "p": "P1",
        "verdict": "NEEDS_NEW_PRIM",
        "reason": "|actual-expected|<=tolerance 的减法/绝对值/比较链可由原语拼出，但需要 3 个数值原语 + Boolean 输出指示器样本",
        "nodes": [
            {"kind": "prim", "key": "1051_104", "what": "Subtract（原语已有样本）"},
            {"kind": "gap", "what": "Abs 与 Less Or Equal 原语未采样；Bool 输出指示器无 FP 样本"},
        ],
        "boundary": "Bool 端子在 `samples.py TYPE_MAP` 里也缺映射（D-017 已登记）",
    },
    {
        "id": "string.compare",
        "p": "P1",
        "verdict": "NEEDS_HANDMADE",
        "reason": "String 相等比较需 String 常量（expected 参数对比）与 Match Pattern/Equal 原语；String 族全无程序化布线样本",
        "nodes": [
            {"kind": "none", "what": "String 比较原语族无采样；String 常量无 ConstValue 编码样本"},
            {"kind": "gap", "what": "String 入线/出线/扇出三条样本（见 SUBVI_GEN_NTERM_AUDIT §4）必须先采"},
        ],
        "boundary": "与 parse.float_list 共用 String 边界；同一批采样可解锁两者",
    },
]


# ---------------------------------------------------------------------------
# 证据核对
# ---------------------------------------------------------------------------
def lv_lib_root() -> Path | None:
    """返回 vi.lib 根（存在才返回）。"""
    env = os.environ
    cands: list[Path] = []
    for key in ("LV_LIB_ROOT", "LABVIEW_DIR", "LV_ROOT"):
        raw = env.get(key)
        if raw:
            p = Path(raw)
            cands.append(p if p.name.lower().startswith("vi.lib") else p / "vi.lib")
    cands.append(Path(r"C:\Program Files (x86)\National Instruments\LabVIEW 2025") / "vi.lib")
    for c in cands:
        if c.is_dir():
            return c
    return None


def load_registry(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(f"registry 不存在: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"registry 解析失败: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("components"), list):
        raise SystemExit("registry 结构异常：缺 components 列表")
    return data


def load_prim_lib(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(f"prim_lib 不存在: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"prim_lib 解析失败: {exc}") from exc
    prims = data.get("prims")
    if not isinstance(prims, dict):
        raise SystemExit("prim_lib 结构异常：缺 prims 字典")
    return prims


def _check_node(node: dict[str, Any], prims: dict[str, Any], lvroot: Path | None) -> dict[str, Any]:
    """核对单个节点需求，返回 {'status': ok|missing|unverified|n/a, 'evidence': str}。"""
    kind = node.get("kind", "")
    if kind == "prim":
        key = str(node.get("key", ""))
        entry = prims.get(key)
        if entry is None:
            return {"status": "missing", "evidence": f"prim_lib 无 {key}"}
        if not entry.get("verified"):
            return {"status": "missing", "evidence": f"prim_lib {key} 未验证"}
        return {"status": "ok", "evidence": f"gen/scan/prim_lib.json prims[{key}].verified=true"}
    if kind == "vilib":
        rel = str(node.get("rel", ""))
        if lvroot is None:
            return {"status": "unverified", "evidence": "本机无 vi.lib 根（环境变量 LABVIEW_DIR 可覆盖）"}
        target = lvroot / rel
        if target.exists():
            return {"status": "ok", "evidence": str(target)}
        return {"status": "missing", "evidence": f"vi.lib 内不存在: {rel}"}
    if kind == "template":
        rel = str(node.get("rel", ""))
        target = EXTRACT / rel
        if target.exists():
            return {"status": "ok", "evidence": str(target)}
        return {"status": "missing", "evidence": f"gen/extract 内不存在: {rel}"}
    if kind == "const":
        return {"status": "ok", "evidence": "docs/REPORT.md T6（ConstValue 8 字节大端 IEEE754）"}
    if kind == "none":
        return {"status": "n/a", "evidence": "全仓无（见 reason/boundary）"}
    if kind == "gap":
        return {"status": "gap", "evidence": "能力缺口（无生成器路径）"}
    return {"status": "n/a", "evidence": f"未知 kind: {kind}"}


def audit(registry: dict[str, Any], prims: dict[str, Any], lvroot: Path | None) -> dict[str, Any]:
    reg_ids = [c.get("id") for c in registry["components"]]
    ours = [c["id"] for c in COMPONENTS]
    problems: list[str] = []
    missing_in_table = [i for i in reg_ids if i not in ours]
    extra_in_table = [i for i in ours if i not in reg_ids]
    if missing_in_table:
        problems.append(f"registry 有但清单缺: {missing_in_table}")
    if extra_in_table:
        problems.append(f"清单有但 registry 缺: {extra_in_table}")
    rows: list[dict[str, Any]] = []
    for comp in COMPONENTS:
        nodes = []
        for node in comp["nodes"]:
            res = _check_node(node, prims, lvroot)
            item = {"kind": node.get("kind"), "what": node.get("what", ""), **res}
            if node.get("rel"):
                item["rel"] = node["rel"]
            if node.get("key"):
                item["key"] = node["key"]
            nodes.append(item)
            if res["status"] == "missing":
                problems.append(f"{comp['id']}: {node.get('kind')} {node.get('rel') or node.get('key')}")
        rows.append({
            "id": comp["id"],
            "p": comp["p"],
            "verdict": comp["verdict"],
            "reason": comp["reason"],
            "boundary": comp.get("boundary", ""),
            "nodes": nodes,
        })
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in VERDICTS}
    by_p = {p: sum(1 for r in rows if r["p"] == p) for p in PRIORITIES}
    # 结论常量自检：verdict 必须属于四选一
    for r in rows:
        if r["verdict"] not in VERDICTS:
            problems.append(f"{r['id']}: 非法 verdict {r['verdict']}")
    return {
        "schema_version": 1,
        "tool": "comp_bd_gap",
        "registry": str(DEFAULT_REGISTRY.relative_to(REPO)).replace("\\", "/"),
        "labview_lib_root": str(lvroot) if lvroot else None,
        "total": len(rows),
        "by_priority": by_p,
        "counts": counts,
        "components": rows,
        "problems": problems,
        "evidence": "OK" if not problems else "MISMATCH",
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_table(result: dict[str, Any]) -> None:
    print("PRI ID                     VERDICT              NODES  REASON")
    for row in result["components"]:
        kinds: dict[str, int] = {}
        for node in row["nodes"]:
            kinds[node["kind"]] = kinds.get(node["kind"], 0) + 1
        mix = ",".join(f"{k}={v}" for k, v in sorted(kinds.items()))
        reason = row["reason"] if len(row["reason"]) <= 40 else row["reason"][:38] + ".."
        print(f"{row['p']:<3} {row['id']:<22} {row['verdict']:<20} {mix:<12} {reason}")
    c = result["counts"]
    print(
        "COMP_BD_GAP total=%d p0=%d p1=%d offline=%d vilib=%d new_prim=%d handmade=%d evidence=%s"
        % (
            result["total"],
            result["by_priority"]["P0"],
            result["by_priority"]["P1"],
            c["CAN_GENERATE_OFFLINE"],
            c["CAN_CALL_VILIB"],
            c["NEEDS_NEW_PRIM"],
            c["NEEDS_HANDMADE"],
            result["evidence"],
        )
    )


def _print_check(result: dict[str, Any]) -> None:
    for row in result["components"]:
        for node in row["nodes"]:
            if node["kind"] in ("none", "gap", "const"):
                continue
            label = node.get("rel") or node.get("key") or node["kind"]
            print(f"CHECK {row['id']:<22} {node['kind']:<8} {node['status']:<10} {label}")
    if result["problems"]:
        print("COMP_BD_GAP_EVIDENCE=MISMATCH")
        for p in result["problems"]:
            print(f"PROBLEM {p}")
    else:
        print("COMP_BD_GAP_EVIDENCE=OK")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="comp_bd_gap.py",
        description="组件 BD 行为可行性清单（只读 registry/prim_lib/vi.lib，零 COM）",
    )
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="registry.json 路径")
    parser.add_argument("--prim-lib", default=str(PRIM_LIB), help="prim_lib.json 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--check", action="store_true", help="只做证据核对（不打印表）")
    parser.add_argument("--only", default=None, help="只看某个组件 id（做表时过滤）")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse 用法错误 -> 2
        return int(exc.code) if isinstance(exc.code, int) else 2

    registry = load_registry(Path(args.registry))
    prims = load_prim_lib(Path(args.prim_lib))
    result = audit(registry, prims, lv_lib_root())

    if args.only:
        result["components"] = [r for r in result["components"] if r["id"] == args.only]
        if not result["components"]:
            print(f"UNKNOWN_COMPONENT: {args.only}")
            return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
    elif args.check:
        _print_check(result)
    else:
        _print_table(result)
        print(f"COMP_BD_GAP_LV_LIB={result['labview_lib_root'] or 'unavailable'}")
    return 4 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
