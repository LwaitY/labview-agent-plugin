#!/usr/bin/env python
"""把 `docs/NORTHSTAR_ACCEPTANCE_zh.md` 的判据变成**可执行、可复跑、不可自证**的验收状态机。

为什么需要它
------------
判据文档会漂：`✅` 是手写上去的，谁都能改成绿的；S 段基线也只记"门禁绿"，不记
"哪条验收项被哪条命令证明"。本工具把 A1–A8 / B1–B5 每一项绑定到**一条可复跑命令或
一条静态事实**，只认标记/数值，不认叙述：

- `PASS`：本机（离线）跑出来的证据成立；
- `BLOCKED`：前提不满足（需 G2 真机 / 需 GUI 采样 / 里程碑未开始），并打印**下一步命令**；
- `FAIL`：跑了但证据不成立（这就是要修的红点）；
- `SKIP`：`--no-run` 显式跳过执行（只做静态事实）。

**绝不允许**把 `BLOCKED` 折算成 `PASS`（沿用 G2 门禁/plan_validate 的同一纪律）。

用法
----
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\acceptance.py             # 跑一遍，写 docs/ACCEPTANCE_STATUS_zh.md
    ... tools\\acceptance.py --no-run        # 只算静态事实（不跑子命令，秒级）
    ... tools\\acceptance.py --only A7,A8    # 只跑指定项
    ... tools\\acceptance.py --json          # 机器可读
    ... tools\\acceptance.py --check         # 校验入库文档与当前状态一致（CI 用）
    ... tools\\acceptance.py --doc <path> --out <dir>

退出码
------
    0 无 FAIL（BLOCKED 是前提问题，不算失败）
    1 有 FAIL（离线证据不成立）
    2 用法/文件错误
    3 `--check` 发现文档与当前状态不一致
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DEFAULT_DOC = REPO / "docs" / "ACCEPTANCE_STATUS_zh.md"
DEFAULT_OUT = REPO / "gen" / "verify"
REGISTRY = REPO / "components" / "registry.json"
SAMPLES = REPO / "components" / "samples.json"
FP_SAMPLES = REPO / "components" / "fp_samples.json"

PY = sys.executable

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_DRIFT = 3
LIVE_IDS = ("A2", "A3", "A4", "A5")  # 只有真机能判的判据

PASS, FAIL, BLOCKED, SKIP = "PASS", "FAIL", "BLOCKED", "SKIP"


class UsageError(Exception):
    """用法/文件错误（→ rc=2）。"""


# --------------------------------------------------------------------------- 子命令执行
def run_cmd(argv: list[str], timeout: float = 120.0) -> dict[str, Any]:
    """跑一条命令，返回 {rc, out, err, cmd}（不抛：超时/异常折算成 rc=124/-1）。"""
    try:
        proc = subprocess.run(
            argv,
            cwd=str(REPO),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {"rc": proc.returncode, "out": proc.stdout, "err": proc.stderr, "cmd": argv}
    except subprocess.TimeoutExpired:
        return {"rc": 124, "out": "", "err": f"超时 {timeout}s", "cmd": argv}
    except OSError as exc:  # noqa: BLE001 — 启动失败也要给证据而不是崩
        return {"rc": -1, "out": "", "err": f"启动失败：{exc}", "cmd": argv}


def _tail(text: str, lines: int = 3) -> str:
    rows = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return " / ".join(rows[-lines:]) if rows else ""


def _find(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text or "", re.MULTILINE)
    return m.group(0) if m else None


def _cmd_line(argv: list[str]) -> str:
    def rel(part: str) -> str:
        try:
            return str(Path(part).resolve().relative_to(REPO)).replace("\\", "/")
        except (ValueError, OSError):
            return part

    return " ".join(rel(a) if a and (a.endswith(".py") or a.endswith(".json")) else a for a in argv)


# --------------------------------------------------------------------------- 静态事实
def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise UsageError(f"缺少文件：{path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UsageError(f"JSON 解析失败：{path}（{exc}）") from exc


def registry_metrics() -> dict[str, Any]:
    doc = read_json(REGISTRY)
    comps = doc.get("components") or []
    verified = [c for c in comps if c.get("verified") is True and c.get("golden")]
    return {"total": len(comps), "verified": len(verified)}


def sample_metrics() -> dict[str, Any]:
    def count(path: Path) -> dict[str, int]:
        if not path.is_file():
            return {"total": 0, "verified": 0}
        doc = read_json(path)
        rows = doc.get("samples") or []
        return {"total": len(rows), "verified": sum(1 for r in rows if r.get("verified_at"))}

    conn = count(SAMPLES)
    fp = count(FP_SAMPLES)
    return {
        "connector_total": conn["total"],
        "connector_verified": conn["verified"],
        "fp_total": fp["total"],
        "fp_verified": fp["verified"],
    }


def collect_metrics() -> dict[str, Any]:
    """所有静态事实一次算好（runner 与 blocked 项共用，避免重复读盘）。"""
    return {"registry": registry_metrics(), "samples": sample_metrics()}


# --------------------------------------------------------------------------- runners
def runner_plan_roundtrip(ctx: dict[str, Any]) -> dict[str, Any]:
    """A1：一句中文需求 → 计划 JSON → `plan_validate` 机器裁决（离线可证）。"""
    out_dir = Path(ctx["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    plan = out_dir / "acceptance_plan.json"
    req = "读 10 次电压求平均并保存成 CSV"
    gen = run_cmd(
        [PY, "-X", "utf8", str(TOOLS / "northstar_orchestrate.py"), "--req", req, "--plan-out", str(plan)],
        timeout=120,
    )
    if not plan.is_file():
        return {
            "status": FAIL,
            "cmd": _cmd_line(gen["cmd"]),
            "evidence": f"计划未产出（rc={gen['rc']}，{_tail(gen['err']) or _tail(gen['out'])}）",
        }
    val = run_cmd(
        [PY, "-X", "utf8", str(TOOLS / "plan_validate.py"), str(plan), "--json"], timeout=120
    )
    if val["rc"] != 0:
        return {
            "status": FAIL,
            "cmd": _cmd_line(val["cmd"]),
            "evidence": f"plan_validate rc={val['rc']}（{_tail(val['err']) or _tail(val['out'])}）",
        }
    try:
        report = json.loads(val["out"])
    except json.JSONDecodeError:
        return {"status": FAIL, "cmd": _cmd_line(val["cmd"]), "evidence": "plan_validate 输出不是 JSON"}
    just = report.get("blocked_justified")
    reasons = len(report.get("blocked_reasons") or [])
    verdict = report.get("verdict")
    ok = report.get("ok")
    blocked_ok = verdict == "blocked" and just is True and reasons > 0
    if not (ok is True or blocked_ok):
        return {
            "status": FAIL,
            "cmd": _cmd_line(val["cmd"]),
            "evidence": f"ok={ok} verdict={verdict} blocked_justified={just}",
        }
    return {
        "status": PASS,
        "cmd": _cmd_line(val["cmd"]),
        "evidence": f"ok={ok} verdict={verdict} blocked_justified={just} blocked_reasons={reasons}",
    }


def runner_explainable(ctx: dict[str, Any]) -> dict[str, Any]:
    """A6：阻塞必须可解释 —— `preflight` 零 COM 也给出可执行下一步。"""
    res = run_cmd([PY, "-X", "utf8", str(TOOLS / "preflight.py"), "--json"], timeout=180)
    if res["rc"] not in (0, 3):
        return {
            "status": FAIL,
            "cmd": _cmd_line(res["cmd"]),
            "evidence": f"preflight rc={res['rc']}（{_tail(res['err']) or _tail(res['out'])}）",
        }
    try:
        doc = json.loads(res["out"])
    except json.JSONDecodeError:
        return {"status": FAIL, "cmd": _cmd_line(res["cmd"]), "evidence": "preflight 输出不是 JSON"}
    checks = doc.get("checks") or []
    blocked = [c for c in checks if str(c.get("status", "")).upper() in ("BLOCK", "BLOCKED", "FAIL")]
    no_next = [
        c
        for c in blocked
        if not (c.get("next") or c.get("hint") or c.get("fix") or c.get("advice"))
    ]
    same_rc = res["rc"] == (0 if not blocked else 3)
    if blocked and no_next:
        return {
            "status": FAIL,
            "cmd": _cmd_line(res["cmd"]),
            "evidence": f"{len(blocked)} 条 BLOCKED 但缺下一步建议：{[c.get('id') for c in no_next][:3]}",
        }
    if not same_rc:
        return {
            "status": FAIL,
            "cmd": _cmd_line(res["cmd"]),
            "evidence": f"rc={res['rc']} 与 BLOCKED 数（{len(blocked)}）不一致",
        }
    return {
        "status": PASS,
        "cmd": _cmd_line(res["cmd"]),
        "evidence": f"rc={res['rc']} checks={len(checks)} 每条 BLOCK 均有下一步建议（advice）",
    }


def runner_gate_subset(ctx: dict[str, Any]) -> dict[str, Any]:
    """A7：一键离线门禁可复跑（这里跑成本最低的三步；全量门禁另有证据）。"""
    out_dir = Path(ctx["out_dir"]) / "acceptance_gate"
    res = run_cmd(
        [
            PY,
            "-X",
            "utf8",
            str(TOOLS / "offline_gate.py"),
            "--only",
            "ruff,compileall,golden",
            "--out",
            str(out_dir),
        ],
        timeout=300,
    )
    marker = _find(r"^OFFLINE_GATE=(PASS|FAIL) rc=(-?\d+)", res["out"])
    if not marker or res["rc"] != 0:
        return {
            "status": FAIL,
            "cmd": _cmd_line(res["cmd"]),
            "evidence": marker or f"rc={res['rc']}（{_tail(res['err']) or _tail(res['out'])}）",
        }
    return {"status": PASS, "cmd": _cmd_line(res["cmd"]), "evidence": f"{marker}（ruff+compileall+golden）"}


def runner_golden(ctx: dict[str, Any]) -> dict[str, Any]:
    """A8：golden 快照校验可复跑（生成物语义块未被悄悄改动）。"""
    res = run_cmd([PY, "-X", "utf8", str(REPO / "gen" / "scripts" / "golden.py"), "check"], timeout=120)
    marker = _find(r"^GOLDEN_RESULT=(\d+)/(\d+) (PASS|FAIL)", res["out"])
    if not marker or res["rc"] != 0:
        return {
            "status": FAIL,
            "cmd": _cmd_line(res["cmd"]),
            "evidence": marker or f"rc={res['rc']}（{_tail(res['err']) or _tail(res['out'])}）",
        }
    return {"status": PASS, "cmd": _cmd_line(res["cmd"]), "evidence": marker}


def runner_call_plan_v2(ctx: dict[str, Any]) -> dict[str, Any]:
    """B1 规划侧：`call_plan/v2` 按类型签名匹配 donor，支持 ≥4 端子（装配侧仍待 G2）。"""
    res = run_cmd(
        [
            PY,
            "-X",
            "utf8",
            str(TOOLS / "call_plan.py")
            if (TOOLS / "call_plan.py").is_file()
            else str(REPO / "gen" / "scripts" / "call_plan.py"),
            "plan",
            "--callee",
            str(REPO / "gen" / "templates" / "sub_add_template.vi"),
            "--json",
        ],
        timeout=120,
    )
    try:
        doc = json.loads(res["out"])
    except json.JSONDecodeError:
        return {
            "status": FAIL,
            "cmd": _cmd_line(res["cmd"]),
            "evidence": f"plan 输出不是 JSON（rc={res['rc']}，{_tail(res['err']) or _tail(res['out'])}）",
        }
    schema = doc.get("schema")
    slots = doc.get("slots") or doc.get("terminals") or []
    if schema != "call_plan/v2":
        return {"status": FAIL, "cmd": _cmd_line(res["cmd"]), "evidence": f"schema={schema!r}（期望 call_plan/v2）"}
    if not slots:
        return {"status": FAIL, "cmd": _cmd_line(res["cmd"]), "evidence": "计划里没有端子槽（slots 为空）"}
    return {
        "status": PASS,
        "cmd": _cmd_line(res["cmd"]),
        "evidence": f"schema={schema} slots={len(slots)}（装配侧需 G2，见 A2/A3）",
    }


# --------------------------------------------------------------------------- B2 采样 → 自动装配
_B2_P0_IDS = (
    "util.wait_ms",
    "file.write_text",
    "file.read_text",
    "util.elapsed_ms",
    "python.exec_capture",
    "python.exec_json",
)


def runner_b2_comp_fab_p0(ctx: dict[str, Any]) -> dict[str, Any]:
    """B2：6 张 P0 采样 VI 已登记 verified，comp_fab 可离线装配 6 个 P0 候选件。

    证据链：comp_fab probe --p0 全 6 个 offline_fabricable 且 sample.status=verified
    → samples.json 中 P0 签名的 verified 采样 ≥6 条、覆盖 6 张采样 VI
    → components/candidates/<id>/candidate.json 状态 candidate + self_check.ok + 候选 VI 存在。
    """
    res = run_cmd([PY, "-X", "utf8", str(TOOLS / "comp_fab.py"), "probe", "--p0", "--json"], timeout=300.0)
    cmd = _cmd_line(res["cmd"])
    if res["rc"] != 0:
        return {"status": FAIL, "cmd": cmd, "evidence": f"probe rc={res['rc']} {_tail(res['err']) or _tail(res['out'])}"}
    try:
        doc = json.loads(res["out"])
    except json.JSONDecodeError:
        return {"status": FAIL, "cmd": cmd, "evidence": f"probe 输出不是 JSON：{_tail(res['out'])}"}
    components = doc.get("components") or []
    if len(components) != 6:
        return {"status": FAIL, "cmd": cmd, "evidence": f"probe --p0 返回 {len(components)} 个组件（期望 6）"}
    bad: list[str] = []
    sigs: set[str] = set()
    for rec in components:
        comp = rec.get("component") or {}
        verdict = rec.get("component_verdict") or {}
        sample = verdict.get("sample") or {}
        cid = comp.get("id")
        pairs = comp.get("signature") or []
        sigs.add("|".join(sorted("%s:%s" % (k, d) for k, d in pairs)))
        if verdict.get("status") != "offline_fabricable" or sample.get("status") != "verified":
            bad.append(f"{cid}: verdict={verdict.get('status')} sample={sample.get('status')}")
    if bad:
        return {"status": FAIL, "cmd": cmd, "evidence": "P0 probe 未全绿：" + "；".join(bad)}
    try:
        sample_doc = read_json(SAMPLES)
    except UsageError as exc:
        return {"status": FAIL, "cmd": cmd, "evidence": str(exc)}
    verified = [s for s in (sample_doc.get("samples") or []) if s.get("signature") in sigs and s.get("verified_at")]
    sample_vis = {str(s.get("sample_vi") or "") for s in verified if s.get("sample_vi")}
    if len(verified) < 6 or len(sample_vis) < 6:
        return {
            "status": FAIL,
            "cmd": cmd,
            "evidence": f"P0 签名的 verified 采样 {len(verified)} 条 / {len(sample_vis)} 张（期望 ≥6 条且 6 张）",
        }
    cand_root = REPO / "components" / "candidates"
    missing: list[str] = []
    for cid in _B2_P0_IDS:
        cpath = cand_root / cid / "candidate.json"
        if not cpath.is_file():
            missing.append(f"{cid}: 缺 candidate.json")
            continue
        try:
            cdoc = json.loads(cpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            missing.append(f"{cid}: candidate.json 读不了（{exc}）")
            continue
        vi_rel = cdoc.get("vi")
        vi_ok = bool(vi_rel) and (REPO / str(vi_rel)).is_file()
        if cdoc.get("status") != "candidate" or (cdoc.get("self_check") or {}).get("ok") is not True or not vi_ok:
            missing.append(f"{cid}: candidate 不合规（status={cdoc.get('status')} vi_ok={vi_ok}）")
    if missing:
        return {
            "status": FAIL,
            "cmd": cmd,
            "evidence": "comp_fab 候选件不全（先跑 comp_fab.py build --p0）：" + "；".join(missing),
        }
    return {
        "status": PASS,
        "cmd": cmd,
        "evidence": (
            f"P0 6/6 offline_fabricable（sample=verified）；verified 采样 {len(verified)} 条 / "
            f"{len(sample_vis)} 张；候选件 6/6 在 components/candidates"
        ),
    }


# --------------------------------------------------------------------------- G2 证据（A2/A3）
_G2_BATCH_RE = re.compile(r"BATCH_RESULT=(\d+)/(\d+)")
_G2_VIBE_RE = re.compile(r"VIBE_VERDICT=(PASS|FAIL)")
_G2_PASS = "pass"  # tools/g2_gate.py 的步骤状态是小写
_G2_BLOCKED = "blocked"


def _rel_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO)).replace("\\", "/")
    except (ValueError, OSError):
        return str(path)


def g2_root(ctx: dict[str, Any]) -> Path:
    raw = ctx.get("g2_dir")
    return Path(raw) if raw else (REPO / "gen" / "verify")


def latest_g2_summary(ctx: dict[str, Any]) -> Path | None:
    """找最新的 `gen/verify/g2_<ts>/summary.json`（`--g2-dir` 可指向具体目录/文件）。"""
    root = g2_root(ctx)
    if root.is_file():
        return root
    if not root.is_dir():
        return None
    # `--g2-dir` 既接受 `gen/verify`（父目录，向下找最新 g2_*），也接受某个
    # `g2_<ts>` 目录本身（tools/after_g2.py 就是这么传的）。
    direct = root / "summary.json"
    if direct.is_file():
        return direct
    candidates = [p for p in root.glob("g2_*/summary.json") if p.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _g2_steps(path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    doc = read_json(path)
    steps: dict[str, dict[str, Any]] = {}
    for item in doc.get("steps") or []:
        if isinstance(item, dict) and item.get("key"):
            steps[str(item["key"])] = item
    return steps, doc


def _g2_common(ctx: dict[str, Any]) -> dict[str, Any] | None:
    """读一次 G2 证据；没有证据返回 None（调用方给 BLOCKED）。"""
    entry = latest_g2_summary(ctx)
    if entry is None:
        return None
    steps, doc = _g2_steps(entry)
    cmd = f"g2.bat / tools\\g2_gate.py（证据：{_rel_path(entry)}）"
    return {"entry": entry, "steps": steps, "doc": doc, "cmd": cmd}


def runner_g2_load(ctx: dict[str, Any]) -> dict[str, Any]:
    """A2：G2 真机证据里 setup + batch 全绿 → 生成的 VI 能被加载并跑完。"""
    common = _g2_common(ctx)
    if common is None:
        return {
            "status": BLOCKED,
            "evidence": f"未找到 G2 证据（{g2_root(ctx)}\\g2_*\\summary.json）；先跑 `g2.bat`（跑完用 `tools\\after_g2.py` 收尾）",
        }
    steps, doc, cmd = common["steps"], common["doc"], common["cmd"]
    batch = steps.get("batch") or {}
    setup = steps.get("setup") or {}
    marker = str(batch.get("marker") or "")
    match = _G2_BATCH_RE.search(marker)
    if batch.get("status") != _G2_PASS or not match:
        status = BLOCKED if batch.get("status") == _G2_BLOCKED else FAIL
        return {
            "status": status,
            "cmd": cmd,
            "evidence": f"batch={batch.get('status')} marker={marker or '—'} exit={doc.get('exit_code')}",
        }
    total, passed = int(match.group(2)), int(match.group(1))
    if passed != total or total == 0:
        return {"status": FAIL, "cmd": cmd, "evidence": f"batch 只过 {passed}/{total}"}
    if setup.get("status") != _G2_PASS:
        return {
            "status": BLOCKED if setup.get("status") == _G2_BLOCKED else FAIL,
            "cmd": cmd,
            "evidence": f"setup={setup.get('status')}（COM/VI Server 未就绪）",
        }
    return {
        "status": PASS,
        "cmd": cmd,
        "evidence": f"setup=PASS batch={passed}/{total} exit={doc.get('exit_code')}",
    }


def runner_g2_numeric(ctx: dict[str, Any]) -> dict[str, Any]:
    """A3：G2 证据里 batch 全绿 **且** 独立第二例 `vibe` 也 PASS（数值读回正确）。"""
    loaded = runner_g2_load(ctx)
    if loaded["status"] != PASS:
        return loaded
    common = _g2_common(ctx)
    assert common is not None  # runner_g2_load 已证明证据存在
    vibe = common["steps"].get("vibe") or {}
    marker = str(vibe.get("marker") or "")
    match = _G2_VIBE_RE.search(marker)
    if vibe.get("status") == _G2_BLOCKED:
        return {"status": BLOCKED, "cmd": common["cmd"], "evidence": f"vibe=blocked（{marker or '—'}）"}
    if vibe.get("status") != _G2_PASS or not match or match.group(1) != "PASS":
        return {
            "status": FAIL,
            "cmd": common["cmd"],
            "evidence": f"vibe={vibe.get('status')} marker={marker or '—'}（第二例未证数值正确）",
        }
    return {"status": PASS, "cmd": common["cmd"], "evidence": f"{loaded['evidence']}；vibe=PASS"}


# --------------------------------------------------------------------------- North Star A4 证据（D-023）
A4_SCHEMA = "northstar-a4/1"
A4_DEFAULT = REPO / "gen" / "verify" / "northstar" / "a4.json"
A4_MIN_SAMPLES = 2  # 证据至少要含 2 个已知读数；North Star 演示用 10 次（n 会写进证据串）
_CSV_HEADER = ("reading", "value")


def a4_evidence_path(ctx: dict[str, Any]) -> Path:
    raw = ctx.get("a4_path") or os.environ.get("NORTHSTAR_A4_EVIDENCE") or ""
    return Path(raw) if raw else A4_DEFAULT


def _read_csv_pairs(path: Path) -> list[tuple[str, float]]:
    """解析 `reading,value` 两列 CSV（UTF-8，可带 BOM）；坏格式抛 ValueError。"""
    text = path.read_text(encoding="utf-8-sig")
    rows = [line.strip() for line in text.splitlines() if line.strip()]
    if not rows:
        raise ValueError("CSV 为空")
    header = tuple(cell.strip() for cell in rows[0].split(","))
    if header != _CSV_HEADER:
        raise ValueError(f"表头={list(header)!r}（期望 ['reading', 'value']）")
    pairs: list[tuple[str, float]] = []
    for no, row in enumerate(rows[1:], start=2):
        cells = [cell.strip() for cell in row.split(",")]
        if len(cells) != 2:
            raise ValueError(f"第 {no} 行列数={len(cells)}（期望 2）")
        pairs.append((cells[0], float(cells[1])))
    if not pairs:
        raise ValueError("CSV 只有表头、没有读数")
    return pairs


def runner_northstar_a4(ctx: dict[str, Any]) -> dict[str, Any]:
    """A4：硬件轴端到端证据 —— 仪器**已知值** + 生成 VI + 落盘 CSV + 均值/标准差一致。

    证据不服者不许 PASS：`instrument.values` 是"仪器当时返回了什么"的独立记录（假仪器的脚本值或
    真机 SCPI 读数），CSV 必须逐点对上；`summary` 若给了均值/标准差也必须与已知值算出的结果一致。
    """
    path = a4_evidence_path(ctx)
    cmd = f"读 A4 证据 {_rel_path(path)}（schema={A4_SCHEMA}；生成用 tools\\northstar_a4.py）"
    if not path.is_file():
        return {"status": BLOCKED, "cmd": cmd, "evidence": f"未找到 A4 证据（{_rel_path(path)}）；真机日跑完硬件轴后用 tools\\northstar_a4.py 记录"}
    try:
        doc = read_json(path)
    except UsageError as exc:
        return {"status": FAIL, "cmd": cmd, "evidence": f"证据不可读：{exc}"}
    if doc.get("schema") != A4_SCHEMA:
        return {"status": FAIL, "cmd": cmd, "evidence": f"schema={doc.get('schema')!r}（期望 {A4_SCHEMA}）"}

    vi_rel = str(doc.get("vi_path") or "")
    if not vi_rel or not (REPO / vi_rel).is_file():
        return {"status": FAIL, "cmd": cmd, "evidence": f"vi_path={vi_rel!r} 不存在（证据必须指向真实 VI）"}
    instrument = doc.get("instrument") or {}
    try:
        known = [float(v) for v in instrument.get("values") or []]
    except (TypeError, ValueError):
        return {"status": FAIL, "cmd": cmd, "evidence": "instrument.values 不是数字数组"}
    if len(known) < A4_MIN_SAMPLES:
        return {"status": FAIL, "cmd": cmd, "evidence": f"instrument.values={len(known)} 个（至少 {A4_MIN_SAMPLES} 个已知读数）"}

    csv_rel = str(doc.get("csv_path") or "")
    csv_path = REPO / csv_rel if csv_rel else None
    if csv_path is None or not csv_path.is_file():
        return {"status": FAIL, "cmd": cmd, "evidence": f"csv_path={csv_rel!r} 不存在（VI 没把读数落盘）"}
    try:
        pairs = _read_csv_pairs(csv_path)
    except (ValueError, OSError) as exc:
        return {"status": FAIL, "cmd": cmd, "evidence": f"CSV 不合契约：{exc}"}
    if len(pairs) != len(known):
        return {"status": FAIL, "cmd": cmd, "evidence": f"CSV 行数={len(pairs)} ≠ 仪器已知读数={len(known)}"}

    tol = float(doc.get("tolerance") or 1e-6)
    for idx, ((reading, got), want) in enumerate(zip(pairs, known, strict=True), start=1):
        if abs(got - want) > tol:
            return {
                "status": FAIL,
                "cmd": cmd,
                "evidence": f"第 {idx} 行 {reading!r}：CSV={got:g} ≠ 仪器已知={want:g}（tol={tol:g}）",
            }
    n = len(known)
    mean = sum(known) / n
    std = (sum((x - mean) ** 2 for x in known) / (n - 1)) ** 0.5
    summary = doc.get("summary") or {}
    if summary:
        try:
            got_mean = float(summary["mean"])
            got_std = float(summary["std"])
        except (KeyError, TypeError, ValueError):
            return {"status": FAIL, "cmd": cmd, "evidence": "summary 需同时给 mean 与 std（数字）"}
        if abs(got_mean - mean) > tol or abs(got_std - std) > tol:
            return {
                "status": FAIL,
                "cmd": cmd,
                "evidence": f"summary=({got_mean:g}, {got_std:g}) ≠ 已知值算得 ({mean:g}, {std:g})（tol={tol:g}）",
            }
    return {
        "status": PASS,
        "cmd": cmd,
        "evidence": f"n={n} mean={mean:.6g} std={std:.6g}（ddof=1）csv={_rel_path(csv_path)} 逐点一致（tol={tol:g}）",
    }


# --------------------------------------------------------------------------- North Star A5 证据（D-061）
A5_SCHEMA = "northstar-a5/1"
A5_DEFAULT = REPO / "gen" / "verify" / "northstar" / "a5.json"
A5_LOG_MARKER = "L3_PYTHON_EXEC=PASS"


def a5_evidence_path(ctx: dict[str, Any]) -> Path:
    raw = ctx.get("a5_path") or os.environ.get("NORTHSTAR_A5_EVIDENCE") or ""
    return Path(raw) if raw else A5_DEFAULT


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def runner_northstar_a5(ctx: dict[str, Any]) -> dict[str, Any]:
    """A5：跨语言轴端到端 —— VI 实测日志 + pybridge 契约字段（ok/result/error.code）。

    证据不服者不许 PASS：三个用例（成功 / 缺参数错误 / 非零退出）的契约字段必须都能对上，
    日志里必须有 `L3_PYTHON_EXEC=PASS`，且证据里记的 VI sha256 必须等于当前文件。
    """
    path = a5_evidence_path(ctx)
    cmd = f"读 A5 证据 {_rel_path(path)}（schema={A5_SCHEMA}；生成用 tools\\northstar_a5.py）"
    if not path.is_file():
        return {
            "status": BLOCKED,
            "cmd": cmd,
            "evidence": f"未找到 A5 证据（{_rel_path(path)}）；跑通跨语言轴后用 tools\\northstar_a5.py --record 记录",
        }
    try:
        doc = read_json(path)
    except UsageError as exc:
        return {"status": FAIL, "cmd": cmd, "evidence": f"证据不可读：{exc}"}
    if doc.get("schema") != A5_SCHEMA:
        return {"status": FAIL, "cmd": cmd, "evidence": f"schema={doc.get('schema')!r}（期望 {A5_SCHEMA}）"}

    vi_rel = str(doc.get("vi_path") or "")
    if not vi_rel or not (REPO / vi_rel).is_file():
        return {"status": FAIL, "cmd": cmd, "evidence": f"vi_path={vi_rel!r} 不存在（证据必须指向真实 VI）"}
    log_rel = str(doc.get("log_path") or "")
    log_path = REPO / log_rel if log_rel else None
    if log_path is None or not log_path.is_file():
        return {"status": FAIL, "cmd": cmd, "evidence": f"log_path={log_rel!r} 不存在（缺运行日志）"}
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    if A5_LOG_MARKER not in log_text:
        return {"status": FAIL, "cmd": cmd, "evidence": f"日志缺 {A5_LOG_MARKER}（{log_rel}）"}

    hashes = doc.get("vi_sha256") or {}
    if not isinstance(hashes, dict) or not hashes:
        return {"status": FAIL, "cmd": cmd, "evidence": "证据缺 vi_sha256（无法确认绑定的 VI 没变）"}
    for rel, want in hashes.items():
        target = REPO / str(rel)
        if not target.is_file():
            return {"status": FAIL, "cmd": cmd, "evidence": f"vi_sha256 指向不存在的文件：{rel}"}
        if _sha256_file(target) != str(want):
            return {
                "status": FAIL,
                "cmd": cmd,
                "evidence": f"vi_sha256 与当前文件不一致：{rel}（VI 变了要重录证据）",
            }

    cases = {
        str(c.get("name")): c for c in (doc.get("cases") or []) if isinstance(c, dict)
    }
    ok_contract = (cases.get("ok") or {}).get("contract") or {}
    if ok_contract.get("v") != 1 or ok_contract.get("ok") is not True or ok_contract.get("result") != 3:
        return {"status": FAIL, "cmd": cmd, "evidence": "成功例契约不符（需 v=1、ok=true、result=3）"}
    bad_contract = (cases.get("missing_arg") or {}).get("contract") or {}
    bad_error = bad_contract.get("error") or {}
    if bad_contract.get("ok") is not False or bad_error.get("code") != "MISSING_ARG":
        return {"status": FAIL, "cmd": cmd, "evidence": "失败例契约不符（需 ok=false、error.code=MISSING_ARG）"}
    if str((cases.get("nonzero_exit") or {}).get("return_code")) != "3":
        return {
            "status": FAIL,
            "cmd": cmd,
            "evidence": f"非零退出例 return_code={(cases.get('nonzero_exit') or {}).get('return_code')!r}（期望 '3'）",
        }
    return {
        "status": PASS,
        "cmd": cmd,
        "evidence": (
            f"契约 v=1 ok=true result=3；错误 code=MISSING_ARG；非零退出 rc=3；"
            f"log={_rel_path(log_path)}（{A5_LOG_MARKER}）"
        ),
    }


# --------------------------------------------------------------------------- 判据表
def _criteria() -> list[dict[str, Any]]:
    return [
        {
            "id": "A1",
            "level": "A",
            "title": "一句中文需求 → 计划 JSON，且机器裁决通过",
            "runner": runner_plan_roundtrip,
            "blocked": None,
            "next": "—（离线已证；装配仍需 A2）",
        },
        {
            "id": "A2",
            "level": "A",
            "title": "计划 → 真实可加载 VI（无 6503/5574/0x2）",
            "runner": runner_g2_load,
            "blocked": None,
            "next": "`g2.bat` → 回贴 `gen\\verify\\g2_<ts>\\PASSBACK.md` → `tools\\s1_record.py`"
            "（本判据自动读最新 g2 证据，无需手改）",
        },
        {
            "id": "A3",
            "level": "A",
            "title": "生成的 VI 运行并产出正确数值",
            "runner": runner_g2_numeric,
            "blocked": None,
            "next": "同 A2；要求 batch 全绿 **且** 独立第二例 `vibe` PASS（两处读数都对）",
        },
        {
            "id": "A4",
            "level": "A",
            "title": "硬件轴端到端：读 10 次 → 均值/标准差 → 落 CSV",
            "runner": runner_northstar_a4,
            "blocked": None,
            "next": "造 `visa.open/query/close`+`file.write_csv` 组件 VI 并跑通第十次读数 → `tools\\northstar_a4.py --record`"
            " 记 A4 证据（仪器已知值 + CSV）→ 本判据自动读，无需手改 ✅",
        },
        {
            "id": "A5",
            "level": "A",
            "title": "跨语言轴端到端：VI → System Exec → Python → JSON 回传",
            "runner": runner_northstar_a5,
            "blocked": None,
            "next": "跑通跨语言轴（python_exec_capture/json 已在 registry verified）→ `tools\\northstar_a5.py --record`"
            " 记 A5 证据（契约 ok/result/error.code）→ 本判据自动读，无需手改 ✅",
        },
        {
            "id": "A6",
            "level": "A",
            "title": "失败可解释、不假绿：阻塞必须给出可执行下一步",
            "runner": runner_explainable,
            "blocked": None,
            "next": "—（离线已证）",
        },
        {
            "id": "A7",
            "level": "A",
            "title": "离线门禁一键可复跑",
            "runner": runner_gate_subset,
            "blocked": None,
            "next": "—（全量门禁见 `gen\\verify\\offline_*\\REPORT.md`，本步只跑成本最低的 3 步）",
        },
        {
            "id": "A8",
            "level": "A",
            "title": "可复现：golden 快照校验 + 除\"打开 LabVIEW\"外无人工步骤",
            "runner": runner_golden,
            "blocked": None,
            "next": "—（真机段的 S1 仍待 A2/A3）",
        },
        {
            "id": "B1",
            "level": "B",
            "title": "任意端子数（≥4）vi.lib 调用可规划 + 装配",
            "runner": runner_call_plan_v2,
            "blocked": None,
            "next": "规划侧离线可证；装配侧需 G2（连接器/FP 采样）→ `docs\\GUI_COLLECTION_ORDER_zh.md` 的 C1/C2/C3",
        },
        {
            "id": "B2",
            "level": "B",
            "title": "采样 VI 登记 → comp_fab 自动装配 P0 组件",
            "runner": runner_b2_comp_fab_p0,
            "blocked": None,
            "next": "缺证据时跑 `comp_fab.py build --p0`；P0 采样 VI 按 D-058 用 MCP 生成并登记（samples.py add --verified-at）",
        },
        {
            "id": "B3",
            "level": "B",
            "title": "String/Path/Error Cluster 隧道有样本并被验证",
            "runner": None,
            "blocked": "硬边界：仓库无 String 隧道样本（task-34 审计）",
            "next": "采 E1（error 线）＋ Z1（FP 对象）后由 `call_plan` 复测",
        },
        {
            "id": "B4",
            "level": "B",
            "title": "结构扩展：序列/事件/For+Case 嵌套全参数化",
            "runner": None,
            "blocked": "M5 未开始",
            "next": "见 `docs\\MASTER_PLAN_v2_zh.md` §6 阶段 3",
        },
        {
            "id": "B5",
            "level": "B",
            "title": "组件库达 30 个且 ≥80% verified",
            "runner": None,
            "blocked": "registry 组件全部未验证（见证据列）",
            "next": "G2 + 采样后，按 `docs\\COMPONENT_AUTHORING_SOP.md` 逐个转 verified",
        },
    ]


# --------------------------------------------------------------------------- 评估
def evaluate(criteria: list[dict[str, Any]], ctx: dict[str, Any], run: bool = True) -> list[dict[str, Any]]:
    results = []
    for crit in criteria:
        entry = {
            "id": crit["id"],
            "level": crit["level"],
            "title": crit["title"],
            "status": BLOCKED,
            "cmd": "—",
            "evidence": "",
            "next": crit.get("next") or "—",
        }
        if crit.get("blocked"):
            entry["status"] = BLOCKED
            entry["evidence"] = _blocked_evidence(crit["id"], ctx)
            entry["next"] = f"{crit['next']}｜阻塞：{crit['blocked']}"
            results.append(entry)
            continue
        if not run:
            entry["status"] = SKIP
            entry["evidence"] = "未执行（--no-run）"
            results.append(entry)
            continue
        runner: Callable[[dict[str, Any]], dict[str, Any]] = crit["runner"]
        try:
            outcome = runner(ctx)
        except UsageError as exc:
            outcome = {"status": FAIL, "cmd": "—", "evidence": f"错误：{exc}"}
        entry.update(
            status=outcome["status"],
            cmd=outcome.get("cmd", "—"),
            evidence=outcome.get("evidence", ""),
        )
        results.append(entry)
    return results


def _blocked_evidence(crit_id: str, ctx: dict[str, Any]) -> str:
    metrics = ctx.get("metrics") or {}
    reg = metrics.get("registry") or {}
    sam = metrics.get("samples") or {}
    if crit_id == "B2":
        return (
            f"连接器采样 verified={sam.get('connector_verified', 0)}/{sam.get('connector_total', 0)}；"
            f"FP 采样 verified={sam.get('fp_verified', 0)}/{sam.get('fp_total', 0)}"
        )
    if crit_id == "B5":
        return f"registry verified={reg.get('verified', 0)}/{reg.get('total', 0)}（门槛 30 个组件）"
    if crit_id == "B3":
        return f"FP 采样 total={sam.get('fp_total', 0)}（String/Path/ErrorCluster 样本需 Z1）"
    if crit_id == "A5":
        return f"registry verified={reg.get('verified', 0)}/{reg.get('total', 0)}；exec_capture 装配未通"
    return "—"


# --------------------------------------------------------------------------- 渲染
ICON = {PASS: "✅", FAIL: "❌", BLOCKED: "⛔", SKIP: "⏭"}

_TIME_LINE = re.compile(r"^> 生成时间：.*$", re.MULTILINE)


def normalize_doc(text: str) -> str:
    """去掉生成时间行后比较（`--check` 不能因为时间戳变化就报漂移）。"""
    return _TIME_LINE.sub("> 生成时间：<归一化>", (text or "").strip())


def render_doc(results: list[dict[str, Any]], generated_at: str, metrics: dict[str, Any]) -> str:
    counts = {key: 0 for key in (PASS, FAIL, BLOCKED, SKIP)}
    for row in results:
        counts[row["status"]] += 1
    reg = metrics.get("registry") or {}
    sam = metrics.get("samples") or {}
    lines = [
        "# 验收状态（由 `tools/acceptance.py` 生成，勿手改）",
        "",
        f"> 生成时间：{generated_at}　|　判据定义：`docs/NORTHSTAR_ACCEPTANCE_zh.md`",
        f"> 汇总：✅ PASS {counts[PASS]}　❌ FAIL {counts[FAIL]}　"
        f"⛔ BLOCKED {counts[BLOCKED]}　⏭ SKIP {counts[SKIP]}",
        "",
        "复跑：`python -X utf8 tools\\acceptance.py`（生成离线证据）；"
        "`--no-run` 只看静态事实；`--check` 校验本文档是否过期。",
        "",
        "| 判据 | 内容 | 状态 | 证据（命令 / 数值） | 下一步 |",
        "|---|---|---|---|---|",
    ]
    for row in results:
        evidence = row["evidence"].replace("|", "\\|")
        cmd = row["cmd"].replace("|", "\\|")
        if cmd and cmd != "—":
            evidence = f"`{cmd}` → {evidence}" if evidence else f"`{cmd}`"
        lines.append(
            f"| **{row['id']}** | {row['title']} | {ICON[row['status']]} {row['status']} | "
            f"{evidence} | {row['next'].replace('|', chr(92) + '|')} |"
        )
    lines += [
        "",
        "## 静态事实（每次重算，不缓存）",
        "",
        f"- registry：{reg.get('verified', 0)}/{reg.get('total', 0)} verified（`components/registry.json`）",
        f"- 连接器采样：{sam.get('connector_verified', 0)}/{sam.get('connector_total', 0)} verified"
        "（`components/samples.json`）",
        f"- FP 控件采样：{sam.get('fp_verified', 0)}/{sam.get('fp_total', 0)} verified"
        "（`components/fp_samples.json`）",
        "",
        "## 读法（防止误读）",
        "",
        "- **PASS 只表示\"这条离线证据成立\"**，不代表 North Star 达成；A2–A5 必须 G2 真机。",
        "- **BLOCKED 不是失败**，但它必须给出可执行下一步（A6 正是判这一点）。",
        "- 任何一项从 PASS 变 FAIL，离线门禁会红；改判据定义也要相应改 `tools/acceptance.py`。",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="North Star 验收状态机（零 COM；只认标记与数值）")
    parser.add_argument(
        "--doc",
        default=None,
        help="生成的验收状态文档路径（默认 docs/ACCEPTANCE_STATUS_zh.md；"
        "--only/--no-run 时默认写到 --out 下，避免覆盖入库文档）",
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="子命令产物目录")
    parser.add_argument(
        "--g2-dir",
        default=None,
        help="G2 证据目录或 summary.json（A2/A3 读；默认自动取 gen/verify/g2_* 里最新一份）",
    )
    parser.add_argument(
        "--a4-path",
        default=None,
        help="North Star A4 证据路径（默认 gen/verify/northstar/a4.json；也可用环境变量 NORTHSTAR_A4_EVIDENCE）",
    )
    parser.add_argument(
        "--a5-path",
        default=None,
        help="North Star A5 证据路径（默认 gen/verify/northstar/a5.json；也可用环境变量 NORTHSTAR_A5_EVIDENCE）",
    )
    parser.add_argument("--only", default=None, help="只评估这些 id（逗号分隔，如 A7,A8）")
    parser.add_argument("--no-run", action="store_true", help="只算静态事实，不跑子命令")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--check", action="store_true", help="校验文档与当前状态一致（不做写入）")
    parser.add_argument("--quiet", action="store_true", help="不打印表格，只打汇总")
    parser.add_argument(
        "--offline-gate",
        action="store_true",
        help="离线门禁模式：真机判据（LIVE_IDS）的 FAIL 记为 blocked，不写文档，末行 ACCEPTANCE_OFFLINE=",
    )
    return parser


def _select(criteria: list[dict[str, Any]], only: str | None) -> list[dict[str, Any]]:
    if only is None:
        return criteria
    want = [part.strip().upper() for part in only.split(",") if part.strip()]
    known = {c["id"] for c in criteria}
    unknown = [w for w in want if w not in known]
    if unknown:
        raise UsageError(f"--only 里有未知判据：{unknown}（可用：{sorted(known)}）")
    return [c for c in criteria if c["id"] in want]


def _resolve_doc(args: argparse.Namespace) -> Path:
    """决定写/校哪个文档：全量跑默认入库文档；--only/--no-run 默认写 --out 下的副本。"""
    if args.doc:
        return Path(args.doc)
    if args.check:
        return DEFAULT_DOC
    if args.only is None and not args.no_run:
        return DEFAULT_DOC
    return Path(args.out) / "ACCEPTANCE_STATUS_zh.md"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        ctx: dict[str, Any] = {
            "out_dir": args.out,
            "g2_dir": args.g2_dir,
            "a4_path": args.a4_path,
            "a5_path": args.a5_path,
            "metrics": collect_metrics(),
        }
        criteria = _select(_criteria(), args.only)
        results = evaluate(criteria, ctx, run=not args.no_run)
        live_red: list[dict[str, Any]] = []
        if getattr(args, "offline_gate", False):
            for row in results:
                if row["status"] == FAIL and row["id"] in LIVE_IDS:
                    live_red.append(row)
                    row["status"] = BLOCKED
        generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        doc_text = render_doc(results, generated_at, ctx["metrics"])
        counts = {key: sum(1 for r in results if r["status"] == key) for key in (PASS, FAIL, BLOCKED, SKIP)}
        summary = {
            "schema": "acceptance/1",
            "generated_at": generated_at,
            "counts": counts,
            "metrics": ctx["metrics"],
            "results": results,
        }
        if args.check:
            doc_path = _resolve_doc(args)
            if not doc_path.is_file():
                raise UsageError(f"--check 目标不存在：{doc_path}")
            current = doc_path.read_text(encoding="utf-8")
            if normalize_doc(current) != normalize_doc(doc_text):
                print(
                    "ACCEPTANCE_CHECK=DRIFT（文档与当前状态不一致，重跑 tools\\acceptance.py 覆盖）",
                    file=sys.stderr,
                )
                return EXIT_DRIFT
            print("ACCEPTANCE_CHECK=OK")
            return EXIT_OK
        if getattr(args, "offline_gate", False):
            # 离线门禁模式：真机判据（LIVE_IDS）的红不算“我们代码的红”，但也绝不写成 PASS。
            ids = ",".join(r["id"] for r in live_red) or "-"
            verdict = "PASS" if counts[FAIL] == 0 else "FAIL"
            print(
                "ACCEPTANCE_OFFLINE=%s pass=%d fail=%d blocked=%d skip=%d live_red=%s"
                % (verdict, counts[PASS], counts[FAIL], counts[BLOCKED], counts[SKIP], ids)
            )
            return EXIT_OK if counts[FAIL] == 0 else EXIT_FAIL
        doc_path = _resolve_doc(args)
        doc_path.parent.mkdir(parents=True, exist_ok=True)
        doc_path.write_text(doc_text, encoding="utf-8")
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        elif not args.quiet:
            for row in results:
                print(
                    "%s %s %-4s %s｜%s"
                    % (
                        ICON[row["status"]],
                        row["status"],
                        row["id"],
                        row["title"][:34],
                        (row["evidence"] or "")[:96],
                    )
                )
        print(
            "ACCEPTANCE=PASS pass=%d fail=%d blocked=%d skip=%d doc=%s"
            % (counts[PASS], counts[FAIL], counts[BLOCKED], counts[SKIP], doc_path)
            if counts[FAIL] == 0
            else "ACCEPTANCE=FAIL pass=%d fail=%d blocked=%d skip=%d doc=%s"
            % (counts[PASS], counts[FAIL], counts[BLOCKED], counts[SKIP], doc_path),
            file=sys.stderr if args.json else sys.stdout,
        )
        return EXIT_OK if counts[FAIL] == 0 else EXIT_FAIL
    except UsageError as exc:
        print(f"ERROR: {exc}（rc={EXIT_USAGE}）", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
