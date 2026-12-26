"""一页纸状态：把"现在到哪了 / 卡在哪 / 需要人做什么"从证据里生成出来。

为什么要有：项目跑了很多轮，状态散在 BASELINES（基线）、ACCEPTANCE_STATUS（验收）、
next_action（队列）、vi_index（组件登记）四处。人隔一周回来，第一件事是"我该干什么"。
本工具只做**汇总**，不产生新判断：每个数字都能指回一个文件或一次命令。

用法：
    python -X utf8 tools/status_page.py            # 生成/刷新 docs/STATUS_zh.md
    python -X utf8 tools/status_page.py --check     # 只比对，不一致 rc=1（CI/门禁用）
    python -X utf8 tools/status_page.py --stdout    # 打到 stdout，不写文件
    python -X utf8 tools/status_page.py --selftest

末行：STATUS_PAGE=OK|DRIFT rc=0|1
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DOC = REPO / "docs" / "STATUS_zh.md"
PY = sys.executable


def _run(*args: str, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, "-X", "utf8", *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _git() -> dict[str, Any]:
    def _out(*args: str) -> str:
        try:
            return subprocess.run(
                ["git", *args],
                cwd=REPO,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).stdout.strip()
        except Exception as exc:  # noqa: BLE001
            return f"(git 不可用: {exc})"

    head = _out("-c", "i18n.logOutputEncoding=UTF-8", "log", "--oneline", "-1")
    return {"head": head or "(无提交)"}


def _latest_gate() -> dict[str, Any]:
    # 目录名有两代：旧 wave 名 offline_w76c 与时间戳名 offline_YYYYMMDD_HHMMSS；
    # 名字倒序会把 'w' 排在 '2' 后面，选中旧的 wave 目录。按 summary.json 的 mtime 取最新。
    candidates = []
    for d in (REPO / "gen" / "verify").glob("offline_*"):
        summary = d / "summary.json"
        if summary.is_file():
            candidates.append((summary.stat().st_mtime, d))
    for _, d in sorted(candidates, key=lambda item: item[0], reverse=True):
        summary = d / "summary.json"
        try:
            doc = json.loads(summary.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        results = doc.get("results") or []
        pytest_count = None
        log = d / "pytest.log"
        if log.is_file():
            m = re.findall(r"(\d+) passed", log.read_text(encoding="utf-8", errors="replace"))
            pytest_count = int(m[-1]) if m else None
        return {
            "dir": d.name,
            "steps": len(results),
            "pass": sum(1 for r in results if r.get("status") == "pass"),
            "pytest": pytest_count,
        }
    return {"dir": None, "steps": 0, "pass": 0, "pytest": None}


def _acceptance() -> list[dict[str, str]]:
    p = _run("tools/acceptance.py", "--json", timeout=240)
    text = p.stdout.strip()
    start = text.find("{")
    if start < 0:
        return []
    try:
        doc = json.loads(text[start:])
    except Exception:  # noqa: BLE001
        return []
    return [{"id": r.get("id", "?"), "verdict": r.get("status", "?")} for r in doc.get("results") or []]


def _queue() -> dict[str, Any]:
    p = _run("tools/next_action.py", "--json", timeout=240)
    text = p.stdout.strip()
    start = text.find("{")
    if start < 0:
        return {"current": "?", "phases": []}
    try:
        doc = json.loads(text[start:])
    except Exception:  # noqa: BLE001
        return {"current": "?", "phases": []}
    phases = []
    for key, ph in (doc.get("phases") or {}).items():
        phases.append(
            {
                "key": key,
                "state": ph.get("state", "?"),
                "evidence": ph.get("evidence", ""),
                "actions": len(ph.get("actions") or []),
                "minutes": ph.get("minutes", 0),
            }
        )
    return {"current": doc.get("current", "?"), "phases": phases}


def _components() -> dict[str, Any]:
    path = REPO / "components" / "vi_index.json"
    if not path.is_file():
        return {"present": False, "match": 0, "total": 0}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"present": False, "match": 0, "total": 0}
    rows = doc.get("rows") or []
    return {
        "present": True,
        "match": sum(1 for r in rows if r.get("status") == "MATCH"),
        "total": len(rows),
    }


NEEDS_HUMAN = [
    "按 `docs/COMPONENT_GUI_ORDER_zh.md` 另存组件 VI（每个 2 分钟；存完跑 `tools/comp_register.py --id <组件>`）",
    "开 LabVIEW 2025（32 位）+ 启用 ActiveX，跑一次 `g2.bat`（真机门禁）",
    "A 轴：装 NI-VISA 32 位 Runtime 或确认只用 TCP 直连假仪器（`tools/instr_cli.py sim`）",
]


def build() -> str:
    git = _git()
    gate = _latest_gate()
    acc = _acceptance()
    queue = _queue()
    comp = _components()

    verdicts: dict[str, int] = {}
    for r in acc:
        verdicts[r["verdict"]] = verdicts.get(r["verdict"], 0) + 1

    lines = [
        "# 项目状态（自动生成，勿手改）",
        "",
        "> 生成器：`tools/status_page.py`（`--check` 会比对，改了要重生成）。",
        "> 每个数字都能指回一个文件：门禁=最近一次 `gen/verify/offline_*/summary.json`；",
        "> 验收=`tools/acceptance.py`；队列=`tools/next_action.py`；组件=`components/vi_index.json`。",
        "",
        "## 一句话",
        "",
    ]
    if gate["dir"] and gate["steps"] and gate["pass"] == gate["steps"]:
        lines.append(
            f"离线门禁 **{gate['pass']}/{gate['steps']} PASS**（pytest {gate['pytest'] or '?'}），"
            f"验收 PASS {verdicts.get('PASS', 0)} / BLOCKED {verdicts.get('BLOCKED', 0)}；"
            f"当前卡在 `{queue['current']}`。"
        )
    else:
        lines.append(f"⚠️ 最近一次离线门禁不是全绿：{gate['pass']}/{gate['steps']}（{gate['dir']}）。")

    lines += ["", "## 证据", "", "| 项 | 值 |", "|---|---|"]
    lines.append(f"| HEAD | `{git['head']}` |")
    lines.append(f"| 离线门禁 | {gate['dir'] or '（无记录）'}：{gate['pass']}/{gate['steps']} 步通过 |")
    lines.append(f"| pytest | {gate['pytest'] or '?'} passed |")
    acc_cell = "、".join(f"{k} {v}" for k, v in sorted(verdicts.items())) if verdicts else "（未取到）"
    lines.append(f"| 验收 | {acc_cell} |")
    lines.append(f"| 组件 VI 登记 | {comp['match']}/{comp['total']}（另存后跑 comp_register） |")

    lines += ["", "## 队列（机器从证据推出）", "", "| 阶段 | 状态 | 证据 | 动作 | 分钟 |", "|---|---|---|---|---|"]
    for ph in queue["phases"]:
        lines.append(
            f"| `{ph['key']}` | {ph['state']} | {ph['evidence'][:90]} | {ph['actions']} | {ph['minutes']} |"
        )

    lines += ["", "## 需要人做的事（我不能替）", ""]
    for i, item in enumerate(NEEDS_HUMAN, 1):
        lines.append(f"{i}. {item}")

    lines += [
        "",
        "## 现在不要做的事",
        "",
        "- 不要文件级造前面板（`0x1A7102DF` fpsane 崩溃会让 LabVIEW 直接退出，D-054）",
        "- 不要把离线“能生成、能读回”当成“LabVIEW 能加载”（需真机门禁）",
        "- 不要改 `components/registry.json` 的 `verified` 来让门禁变绿（D-010/D-018）",
        "",
    ]
    return "\n".join(lines)


def _selftest() -> int:
    checks = [
        ("生成含标题", "自动生成，勿手改" in build()),
        ("含需要人做的事", "需要人做的事" in build()),
        ("含不要做的事", "不要做的事" in build()),
    ]
    bad = [n for n, ok in checks if not ok]
    print(f"STATUS_PAGE_SELFTEST={'PASS' if not bad else 'FAIL'} {len(checks) - len(bad)}/{len(checks)}")
    for n in bad:
        print(f"[FAIL] {n}")
    return 0 if not bad else 1


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return _selftest()
    text = build()
    if "--stdout" in argv:
        print(text)
        print("STATUS_PAGE=OK rc=0")
        return 0
    if "--check" in argv:
        current = DOC.read_text(encoding="utf-8") if DOC.is_file() else ""
        if current.strip() == text.strip():
            print("STATUS_PAGE=OK rc=0")
            return 0
        print("STATUS_PAGE=DRIFT（docs/STATUS_zh.md 与证据不一致，重跑本工具）")
        return 1
    DOC.write_text(text, encoding="utf-8", newline="\n")
    print(f"STATUS_PAGE=OK 写入 {DOC.relative_to(REPO).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
