#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""g2_triage.py —— G2 门禁失败分诊：把 g2 证据里的红色步骤翻成"下一步做什么"。

为什么需要它：`tools/g2_gate.py` 已经能判定红/绿并给出 PASSBACK 回贴材料，但真机
出红时（6503 / 5574 / 5005 / COM 未启动 / 宿主假死 …）用户仍需自己去 4 份文档里
翻对应处置。分诊器把"标记 → 诊断 → 下一步命令 → 相关机制文档"做成一张表，机器判、
人执行。

判据来源（只认证据，不猜）：
  * `gen/verify/g2_<ts>/summary.json` 里每个步骤的 `status/rc/marker/reason/log_path`
  * 该步骤的 `.log` 尾部（最多 400 行）
  * 失败用例清单直接读 batch JSON（`BATCH_RESULT=n/m` 非全绿时）

绝不宣布通过：只有全部步骤 `status=="pass"` 才 `TRIAGE=PASS`；任何 blocked →
`TRIAGE=BLOCKED`；任何 fail → `TRIAGE=FAIL`；没有证据 → `TRIAGE=ERROR`。

退出码：0=PASS / 1=FAIL / 3=BLOCKED 或没有证据 / 2=用法错误

用法：
  python -X utf8 tools\\g2_triage.py                       # 最近一次 g2 证据
  python -X utf8 tools\\g2_triage.py --dir gen\\verify\\g2_20261024_101500
  python -X utf8 tools\\g2_triage.py --json --no-write
  python -X utf8 tools\\g2_triage.py --selftest             # 纯离线自检
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DEFAULT_VERIFY = REPO / "gen" / "verify"
TRIAGE_SCHEMA = "g2_triage/1"
LOG_TAIL_LINES = 400
EXIT_PASS, EXIT_FAIL, EXIT_USAGE, EXIT_BLOCKED = 0, 1, 2, 3

BATCH_RE = re.compile(r"BATCH_RESULT=(\d+)/(\d+)")
VIBE_RE = re.compile(r"VIBE_VERDICT=(PASS|FAIL)")


# --------------------------------------------------------------------------- #
# 规则表：pattern（正则，命中 marker / reason / 日志尾部任一）→ 诊断与下一步
# 顺序重要：先具体后笼统。每条最多命中一次（同一段文本按顺序取第一条）。
# --------------------------------------------------------------------------- #
RULE = {
    "id": str,
    "pattern": str,
    "diagnosis": str,
    "next": list,
    "docs": list,
}

RULES: list[dict[str, Any]] = [
    {
        "id": "COM_NOT_AVAILABLE",
        "pattern": r"(LabVIEW COM|COM 未启动|ActiveX|VI 服务器|VI Server)",
        "diagnosis": "LabVIEW 没在跑，或 VI 服务器未启用 ActiveX —— 所有需要真机的步骤都会红在这里。",
        "next": [
            "打开 LabVIEW 2025（32 位），并勾选 工具 → 选项 → VI 服务器 → 启用 ActiveX",
            "python -X utf8 setup_check.py    # 期望 RESULT=PASS",
            "python -X utf8 tools\\g2_gate.py  # 再跑一次 G2（不要并行跑第二个 COM 脚本）",
        ],
        "docs": ["docs\\G2_RUNBOOK_zh.md", "docs\\SESSION_PLAN_zh.md"],
    },
    {
        "id": "COM_HANG",
        "pattern": r"(RPC failed|COM 假死|假死|timed out|超时（)",
        "diagnosis": "宿主 COM 假死：通常是坏 VI 被加载过（每次 COM 调用都会等约 1 分钟）。",
        "next": [
            "关闭 LabVIEW（确认没有残留进程：Get-Process LabVIEW）",
            "重新启动宿主脚本 hold_lv.vbs 后再跑",
            "用 python -X utf8 tools\\vi_ir.py <坏的.vi> 先做静态校验，不要直接喂给 LabVIEW",
        ],
        "docs": ["docs\\G2_RUNBOOK_zh.md", "docs\\skills\\labview-vi-heap\\references\\connector-conpane.md"],
    },
    {
        "id": "LV_6503",
        "pattern": r"\b6503\b",
        "diagnosis": "6503：子 VI 调用/受保护库调用不被允许 —— 生成端「调用一个现成 VI」的能力仍有缺口（M3-a2/M4-c）。",
        "next": [
            "python -X utf8 tools\\call_plan.py plan --callee <callee.vi> --json    # 先看 plan 是否 READY",
            "python -X utf8 tools\\plan_assemble.py gen\\verify\\acceptance_plan.json --json",
            "若 plan READY 仍 6503：记录该 callee + 端子签名，转 R12/连接器采样（D-014/D-016）",
        ],
        "docs": ["docs\\review\\R12_CONNECTOR.md", "docs\\review\\M3A1_SKELETON_result.md"],
    },
    {
        "id": "LV_5574",
        "pattern": r"\b5574\b",
        "diagnosis": "5574：VI 的 raw 段被破坏 —— 生成器对 raw 段做了等长填充或其他改写。",
        "next": [
            "不要手改 raw 段：重新从骨架/模板生成该 VI",
            "python -X utf8 tools\\vi_ir.py <vi> --json    # 静态校验结构是否自洽",
            "记录触发该 VI 的生成命令，作为回归用例",
        ],
        "docs": ["docs\\REPORT.md", "docs\\skills\\labview-vi-heap\\SKILL.md"],
    },
    {
        "id": "LV_5005",
        "pattern": r"\b5005\b",
        "diagnosis": "5005：控件名/类型表不一致 —— 新增控件时 fPDCO+ddo 未成对写、或 FlatTypeID.Label 未对齐。",
        "next": [
            "python -X utf8 tools\\vi_ir.py <vi> --json    # 看 controls[].on_connector / terminal_index",
            "检查该 VI 的控件是否来自骨架（骨架自带控件名有效）",
        ],
        "docs": ["docs\\skills\\labview-vi-heap\\references\\connector-conpane.md"],
    },
    {
        "id": "GEN_FAILED",
        "pattern": r"(GEN_VERDICT=FAILED|normalize|wireTable|wire table|线表)",
        "diagnosis": "生成/规范化阶段失败：线表或结构校验没过（VI 未进入可加载状态）。",
        "next": [
            "看该步骤日志里最后一条 GEN_VERDICT / 异常行",
            "python -X utf8 tools\\vi_ir.py <vi> --json    # 静态结构校验",
            "必要时用 gen\\scripts\\vibe.py list 找到该用例，单独重跑",
        ],
        "docs": ["docs\\REPORT.md", "docs\\skills\\labview-verify\\SKILL.md"],
    },
    {
        "id": "RUN_FAIL",
        "pattern": r"(VERDICT=RUN_FAIL|RUN_FAIL)",
        "diagnosis": "VI 能加载但跑出来的数不对：测试值/期望值/接线末端有问题。",
        "next": [
            "看 gen\\verify\\vibe_*.json 里的 rows / formula / note",
            "核对期望是否同源（D-010 之后期望在 gen\\verify\\expectations\\<case>.json）",
            "python -X utf8 gen\\scripts\\batch_run.py run --only <case>",
        ],
        "docs": ["docs\\skills\\labview-verify\\SKILL.md"],
    },
    {
        "id": "BATCH_PARTIAL",
        "pattern": r"BATCH_RESULT=(\d+)/(\d+)",
        "diagnosis": "批量回归没有全绿：BATCH_RESULT 的分子小于分母。",
        "next": [
            "读该步骤日志里的 FAIL/verdict 行，或用下面的失败用例清单",
            "python -X utf8 gen\\scripts\\batch_run.py run --only <第一个失败用例>",
            "别再跑全量：坏 VI 会让 COM 假死、且会掩盖第一个错误",
        ],
        "docs": ["docs\\skills\\labview-verify\\SKILL.md"],
    },
    {
        "id": "VIBE_FAIL",
        "pattern": r"VIBE_VERDICT=FAIL",
        "diagnosis": "一句话生成/验证没通过（VIBE_VERDICT=FAIL）。",
        "next": [
            "看 gen\\verify\\vibe_*.json",
            "python -X utf8 gen\\scripts\\vibe.py run --req \"算一下 (7+3)*(7-3)\"",
        ],
        "docs": ["docs\\QUICKSTART_zh.md"],
    },
    {
        "id": "GOLDEN_DRIFT",
        "pattern": r"(GOLDEN_RESULT=(?!28/28)|golden.*(drift|mismatch|差异))",
        "diagnosis": "golden 快照与当前产物不一致（真回归，或快照本身该更新）。",
        "next": [
            "python -X utf8 gen\\scripts\\golden.py check --out gen\\verify\\golden_check",
            "确属有意变更才 snapshot：python -X utf8 gen\\scripts\\golden.py snapshot --case <case>",
        ],
        "docs": ["docs\\BASELINES.md", "docs\\skills\\labview-verify\\SKILL.md"],
    },
    {
        "id": "GATE_BLOCKED_LV",
        "pattern": r"(BLOCKED_LV|rc=78|blocked:no_labview)",
        "diagnosis": "步骤是「阻塞」而不是「失败」：当前没有 LabVIEW，或该步骤明确要求真机。",
        "next": [
            "打开 LabVIEW（32 位 + ActiveX）后重跑该步骤",
            "离线时这一步应当 blocked，不要当成通过",
        ],
        "docs": ["docs\\G2_RUNBOOK_zh.md"],
    },
]

UNKNOWN_RULE: dict[str, Any] = {
    "id": "UNKNOWN",
    "pattern": "",
    "diagnosis": "没有匹配到已知失败模式 —— 需要人工看日志。",
    "next": [
        "打开该步骤日志（下方 log 路径）看最后 30 行",
        "python -X utf8 tools\\vi_ir.py <vi> --json    # 若涉及某个 VI",
    ],
    "docs": ["docs\\G2_RUNBOOK_zh.md"],
}


# --------------------------------------------------------------------------- #
# 证据定位
# --------------------------------------------------------------------------- #
def latest_gate_dir(root: Path = DEFAULT_VERIFY, explicit: str | None = None) -> Path | None:
    """返回含 summary.json 的 g2 目录。explicit 可以是目录 / summary.json / 父目录。"""
    if explicit:
        p = Path(explicit)
        if p.is_file() and p.name == "summary.json":
            return p.parent
        if p.is_dir():
            if (p / "summary.json").is_file():
                return p
            children = sorted(p.glob("g2_*/summary.json"), key=lambda x: x.stat().st_mtime, reverse=True)
            if children:
                return children[0].parent
        return None
    if not root.is_dir():
        return None
    found = sorted(root.glob("g2_*/summary.json"), key=lambda x: x.stat().st_mtime, reverse=True)
    return found[0].parent if found else None


def load_summary(gate_dir: Path) -> dict[str, Any] | None:
    path = gate_dir / "summary.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_log(path_str: str, limit: int = LOG_TAIL_LINES) -> str:
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.is_absolute():
        p = REPO / p
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines = text.splitlines()
    return "\n".join(lines[-limit:])


def _float_safe(val: Any) -> str:
    return "" if val is None else str(val)


# --------------------------------------------------------------------------- #
# 分诊（纯函数）
# --------------------------------------------------------------------------- #
def triage_step(step: dict[str, Any]) -> dict[str, Any]:
    """对单个步骤分诊：返回 {key,title,status,rc,marker,reason,rule,diagnosis,next,docs,log}。"""
    key = str(step.get("key") or "?")
    title = str(step.get("title") or key)
    status = str(step.get("status") or "unknown")
    text = "\n".join([
        _float_safe(step.get("marker")),
        _float_safe(step.get("reason")),
        read_log(_float_safe(step.get("log_path"))),
    ])
    rule = UNKNOWN_RULE
    extra: dict[str, Any] = {}
    if status != "pass":
        for cand in RULES:
            m = re.search(str(cand["pattern"]), text, re.MULTILINE | re.IGNORECASE)
            if m:
                rule = cand
                if cand["id"] == "BATCH_PARTIAL":
                    passed, total = int(m.group(1)), int(m.group(2))
                    extra = {
                        "batch_passed": passed,
                        "batch_total": total,
                        "failed_cases": failed_cases_from_log(text),
                    }
                break
    return {
        "key": key,
        "title": title,
        "status": status,
        "rc": step.get("rc"),
        "marker": str(step.get("marker") or ""),
        "reason": str(step.get("reason") or ""),
        "rule": rule["id"],
        "diagnosis": rule["diagnosis"],
        "next": list(rule["next"]),
        "docs": list(rule["docs"]),
        "log_path": str(step.get("log_path") or ""),
        **extra,
    }


def failed_cases_from_log(text: str, limit: int = 8) -> list[str]:
    """从 batch 日志里抠失败用例名（`FAIL <case>` 或 `[FAIL] <case>` 之类）。"""
    names: list[str] = []
    for line in text.splitlines():
        m = re.search(r"(?:^|\s)(?:FAIL|FAILED|\[FAIL\])\s*[:\-]?\s*([A-Za-z0-9_.\-]+)", line)
        if not m:
            continue
        name = m.group(1)
        if name.lower() in {"result", "batch", "verdict"}:
            continue
        if name not in names:
            names.append(name)
        if len(names) >= limit:
            break
    return names


def diagnose(summary: dict[str, Any]) -> dict[str, Any]:
    """整体判定 + 每步分诊。"""
    steps = summary.get("steps")
    steps = steps if isinstance(steps, list) else []
    reports = [triage_step(s) for s in steps if isinstance(s, dict)]
    statuses = [r["status"] for r in reports]
    if not reports:
        verdict, rc = "ERROR", EXIT_BLOCKED
    elif all(s == "pass" for s in statuses):
        verdict, rc = "PASS", EXIT_PASS
    elif any(s == "fail" or s == "error" for s in statuses):
        verdict, rc = "FAIL", EXIT_FAIL
    else:
        verdict, rc = "BLOCKED", EXIT_BLOCKED
    return {
        "schema": TRIAGE_SCHEMA,
        "verdict": verdict,
        "rc": rc,
        "gate_dir": str(summary.get("__gate_dir__") or ""),
        "steps": reports,
        "red": [r["key"] for r in reports if r["status"] not in ("pass",)],
        "rules": sorted({r["rule"] for r in reports if r["rule"] != "UNKNOWN"}),
        "unmatched": [r["key"] for r in reports if r["rule"] == "UNKNOWN" and r["status"] != "pass"],
        "failed_cases": sorted({c for r in reports for c in r.get("failed_cases", [])}),
    }


# --------------------------------------------------------------------------- #
# 渲染
# --------------------------------------------------------------------------- #
def render(report: dict[str, Any]) -> str:
    lines = [
        "# G2 分诊（自动生成，请勿手改）",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        "| 判定 | **%s** |" % report["verdict"],
        "| 证据目录 | %s |" % (report["gate_dir"] or "（未指定）"),
        "| 红色步骤 | %s |" % (", ".join(report["red"]) if report["red"] else "（无）"),
        "| 命中规则 | %s |" % (", ".join(report["rules"]) if report["rules"] else "（无）"),
    ]
    if report["failed_cases"]:
        lines.append("| 失败用例 | %s |" % ", ".join(report["failed_cases"]))
    lines.append("")
    if not report["red"]:
        lines += [
            "全部步骤 pass —— 无需分诊。下一步：`python -X utf8 tools\\after_g2.py`。",
            "",
            "---",
            "",
            "末行标记：`TRIAGE=%s`（rc=%d）" % (report["verdict"], report["rc"]),
        ]
        return "\n".join(lines) + "\n"
    for r in report["steps"]:
        if r["status"] == "pass":
            continue
        lines += [
            "## %s · %s（status=%s, rc=%s, rule=%s）" % (r["key"], r["title"], r["status"], r["rc"], r["rule"]),
            "",
            "**诊断**：%s" % r["diagnosis"],
            "",
            "**下一步**：",
            "",
        ]
        lines += ["%d. `%s`" % (i + 1, cmd) for i, cmd in enumerate(r["next"])]
        if r["docs"]:
            lines += ["", "**相关文档**：" + "、".join("`%s`" % d for d in r["docs"])]
        if r.get("batch_total"):
            lines += ["", "**BATCH_RESULT**：`%s/%s`" % (r.get("batch_passed"), r["batch_total"])]
        if r.get("failed_cases"):
            lines += ["", "**失败用例**：" + "、".join("`%s`" % c for c in r["failed_cases"])]
        if r["log_path"]:
            lines += ["", "**日志**：`%s`" % r["log_path"]]
        lines.append("")
    lines += ["---", "", "末行标记：`TRIAGE=%s`（rc=%d）" % (report["verdict"], report["rc"])]
    return "\n".join(lines) + "\n"


def write_triage(gate_dir: Path, report: dict[str, Any], out: Path | None = None) -> Path:
    path = (out or gate_dir) / "TRIAGE.md"
    path.write_text(render(report), encoding="utf-8", newline="\n")
    return path


# --------------------------------------------------------------------------- #
# 自检（不依赖真实 g2 证据）
# --------------------------------------------------------------------------- #
def selftest() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, ok: bool) -> None:
        checks.append((name, ok))

    # 1) 规则表基本形状
    check("规则 ≥10 条", len(RULES) >= 10)
    check("规则 id 唯一", len({r["id"] for r in RULES}) == len(RULES))
    check("每条规则有 next", all(r["next"] for r in RULES))
    for r in RULES:
        re.compile(str(r["pattern"]))

    # 2) 全绿 → PASS
    ok_summary = {"steps": [{"key": "setup", "status": "pass", "rc": 0, "marker": "RESULT=PASS"},
                            {"key": "batch", "status": "pass", "rc": 0, "marker": "BATCH_RESULT=27/27"}]}
    rep = diagnose(ok_summary)
    check("全绿 → PASS", rep["verdict"] == "PASS" and rep["rc"] == EXIT_PASS)
    check("全绿无红步骤", rep["red"] == [])

    # 3) COM 未启动
    com = {"steps": [{"key": "setup", "status": "fail", "rc": 1,
                      "marker": "FAIL LabVIEW COM / VI Server", "reason": "COM 未启动"}]}
    rep = diagnose(com)
    check("COM → FAIL", rep["verdict"] == "FAIL" and rep["rc"] == EXIT_FAIL)
    check("COM 命中 COM_NOT_AVAILABLE", rep["steps"][0]["rule"] == "COM_NOT_AVAILABLE")

    # 4) 6503 / 5574 / 5005 分别命中
    for code, rule in (("6503", "LV_6503"), ("5574", "LV_5574"), ("5005", "LV_5005")):
        rep = diagnose({"steps": [{"key": "batch", "status": "fail", "rc": 1, "marker": "error %s" % code}]})
        check("%s 命中 %s" % (code, rule), rep["steps"][0]["rule"] == rule)

    # 5) batch 25/27 → 抓失败用例
    batch = {"steps": [{"key": "batch", "status": "fail", "rc": 1,
                        "marker": "BATCH_RESULT=25/27",
                        "log_path": ""}]}
    rep = diagnose(batch)
    st = rep["steps"][0]
    check("batch 命中 BATCH_PARTIAL", st["rule"] == "BATCH_PARTIAL")
    check("batch 计数解析", st.get("batch_passed") == 25 and st.get("batch_total") == 27)
    names = failed_cases_from_log("FAIL file_read\n[FAIL] subvi_call3\nFAIL verdict\n")
    check("失败用例抽取", names == ["file_read", "subvi_call3"])

    # 6) blocked 不折算 pass
    rep = diagnose({"steps": [{"key": "skeleton", "status": "blocked", "rc": 78,
                               "marker": "BLOCKED_LV"}]})
    check("阻塞态不折算通过", rep["verdict"] == "BLOCKED" and rep["rc"] == EXIT_BLOCKED)
    check("阻塞态命中 GATE 类规则", rep["steps"][0]["rule"] == "GATE_BLOCKED_LV")

    # 7) 无证据
    rep = diagnose({})
    check("无步骤 → ERROR", rep["verdict"] == "ERROR")

    # 8) 未知标记 → UNKNOWN + 仍红
    rep = diagnose({"steps": [{"key": "x", "status": "fail", "rc": 1, "marker": "something odd"}]})
    check("未知 → UNKNOWN", rep["steps"][0]["rule"] == "UNKNOWN")
    check("未知仍在 unmatched", rep["unmatched"] == ["x"])

    # 9) 渲染含关键行
    txt = render(diagnose(com))
    check("渲染含判定行", "判定 | **FAIL**" in txt)
    check("渲染含下一步", "**下一步**" in txt)
    check("渲染含末行标记", "TRIAGE=FAIL" in txt)

    # 10) 目录解析（临时目录，不污染 gen/verify）
    tmp = REPO / "gen" / "tmp" / "triage_selftest"
    gdir = tmp / "g2_20990101_000000"
    try:
        gdir.mkdir(parents=True, exist_ok=True)
        (gdir / "summary.json").write_text(json.dumps(ok_summary), encoding="utf-8")
        check("latest_gate_dir 显式目录", latest_gate_dir(tmp, str(gdir)) == gdir)
        check("latest_gate_dir 父目录", latest_gate_dir(tmp, str(tmp)) == gdir)
        check("latest_gate_dir 默认根", latest_gate_dir(tmp) == gdir)
        p = write_triage(gdir, diagnose(ok_summary))
        check("写 TRIAGE.md", p.is_file() and "TRIAGE=PASS" in p.read_text(encoding="utf-8"))
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok in checks if ok)
    for name, ok in checks:
        print("[%s] %s" % ("PASS" if ok else "FAIL", name))
    print("G2_TRIAGE_SELFTEST=%s %d/%d" % ("PASS" if passed == len(checks) else "FAIL", passed, len(checks)))
    return 0 if passed == len(checks) else 1


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G2 失败分诊（只认证据，不宣布通过）")
    parser.add_argument("--dir", help="g2 证据目录 / summary.json / 含 g2_* 的父目录（默认最近一次）")
    parser.add_argument("--out", help="TRIAGE.md 输出目录（默认写回证据目录）")
    parser.add_argument("--json", action="store_true", help="stdout 只打 JSON")
    parser.add_argument("--no-write", action="store_true", help="不写 TRIAGE.md")
    parser.add_argument("--selftest", action="store_true", help="纯离线自检")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    gate_dir = latest_gate_dir(DEFAULT_VERIFY, args.dir)
    if gate_dir is None:
        msg = "没有找到 g2 证据（%s 下无 g2_*/summary.json）——先跑 g2.bat" % (
            args.dir or str(DEFAULT_VERIFY))
        if args.json:
            print(json.dumps({"schema": TRIAGE_SCHEMA, "verdict": "ERROR", "error": msg}, ensure_ascii=False))
        else:
            print("[triage] %s" % msg, file=sys.stderr)
        print("TRIAGE=ERROR")
        return EXIT_BLOCKED

    summary = load_summary(gate_dir)
    if summary is None:
        print("[triage] 证据不可读：%s" % (gate_dir / "summary.json"), file=sys.stderr)
        print("TRIAGE=ERROR")
        return EXIT_BLOCKED

    summary["__gate_dir__"] = gate_dir.as_posix()
    report = diagnose(summary)

    out_dir = Path(args.out) if args.out else gate_dir
    triage_path: Path | None = None
    if not args.no_write:
        try:
            triage_path = write_triage(out_dir, report)
        except OSError as exc:
            print("[triage] 写 TRIAGE.md 失败：%s" % exc, file=sys.stderr)

    if args.json:
        payload = dict(report)
        payload["triage_path"] = triage_path.as_posix() if triage_path else None
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        print("TRIAGE=%s" % report["verdict"], file=sys.stderr)
        return report["rc"]

    print(render(report))
    if triage_path is not None:
        print("[triage] 已写：%s" % triage_path)
    print("TRIAGE=%s rc=%d" % (report["verdict"], report["rc"]))
    return report["rc"]


if __name__ == "__main__":
    raise SystemExit(main())
