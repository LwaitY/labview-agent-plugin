"""North Star A5 证据记录器：把"跨语言轴跑通了"记成一台机器可判的证据文件。

为什么需要它：A5（VI → System Exec → Python → JSON 回传）以前只是 `acceptance.py` 里的
静态 BLOCKED。D-061 把 A5 改成读证据的判据：证据里必须有**真实实测日志**（含
`L3_PYTHON_EXEC=PASS`）、绑定的 VI 文件 sha256，以及 pybridge 契约的三个关键字段：
`ok`、`result`（成功例）与 `error.code`（失败例 `MISSING_ARG`）。

证据文件（默认 `gen\\verify\\northstar\\a5.json`，schema `northstar-a5/1`）::

    {
      "schema": "northstar-a5/1",
      "req": "…",
      "vi_path": "components/vi/python/python_exec_capture.vi",
      "log_path": "gen/verify/l3_python_exec_capture_20261224.log",
      "vi_sha256": {"components/vi/python/python_exec_capture.vi": "…"},
      "cases": [
        {"name": "ok", "contract": {"v": 1, "ok": true, "result": 3}},
        {"name": "missing_arg", "contract": {"v": 1, "ok": false,
                                             "error": {"code": "MISSING_ARG"}}},
        {"name": "nonzero_exit", "return_code": "3"}
      ],
      "recorded_at": "…",
      "notes": "…"
    }

契约字段来自真实 stdout（从 L3 日志的 `CASE1 stdout=…` / `CASE2 stdout=…` / `CASE3 RC=…` 解析），
不是人手写上去的：`--record` 从日志里解析 JSON，解析不出来就拒绝写证据。

用法：
  python -X utf8 tools\\northstar_a5.py --record
  python -X utf8 tools\\northstar_a5.py --check
  python -X utf8 tools\\northstar_a5.py --selftest
退出码：0 = 记录/校验成功；2 = 用法错；3 = 日志/证据不合契约；4 = 判据未 PASS。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
DEFAULT_EVIDENCE = REPO / "gen" / "verify" / "northstar" / "a5.json"
DEFAULT_VI = REPO / "components" / "vi" / "python" / "python_exec_capture.vi"
DEFAULT_VI_JSON = REPO / "components" / "vi" / "python" / "python_exec_json.vi"
DEFAULT_LOG = REPO / "gen" / "verify" / "l3_python_exec_capture_20261224.log"

SCHEMA = "northstar-a5/1"
LOG_MARKER = "L3_PYTHON_EXEC=PASS"
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BAD = 3
EXIT_NOT_PASS = 4

_CASE1_RE = re.compile(r"^CASE1 stdout=(\{.*\})\s*$", re.MULTILINE)
_CASE2_RE = re.compile(r"^CASE2 stdout=(\{.*\})\s*$", re.MULTILINE)
_CASE3_RE = re.compile(r"^CASE3 RC=(\d+)", re.MULTILINE)


class UsageError(Exception):
    """命令行/输入不合契约（rc=2）。"""


class BadEvidenceError(Exception):
    """日志或证据不合契约（rc=3）。"""


def _load_acceptance() -> ModuleType:
    path = TOOLS / "acceptance.py"
    spec = importlib.util.spec_from_file_location("northstar_a5__acceptance", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rel(path: Path | str) -> str:
    try:
        return str(Path(path).resolve().relative_to(REPO)).replace("\\", "/")
    except (ValueError, OSError):
        return str(path)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_log(text: str) -> dict[str, Any]:
    """从 L3 日志解析三条用例的真实输出；缺标记/JSON 不合契约时抛 BadEvidenceError。"""
    if LOG_MARKER not in (text or ""):
        raise BadEvidenceError(f"日志缺 {LOG_MARKER}")
    m1 = _CASE1_RE.search(text)
    m2 = _CASE2_RE.search(text)
    m3 = _CASE3_RE.search(text)
    if not (m1 and m2 and m3):
        raise BadEvidenceError("日志缺 CASE1/CASE2/CASE3 行（需要 CASE1 stdout=、CASE2 stdout=、CASE3 RC=）")
    try:
        case1 = json.loads(m1.group(1))
        case2 = json.loads(m2.group(1))
    except json.JSONDecodeError as exc:
        raise BadEvidenceError(f"日志里的契约 JSON 解析失败：{exc}") from exc
    if not (isinstance(case1, dict) and isinstance(case2, dict)):
        raise BadEvidenceError("CASE stdout 不是 JSON 对象")
    if case1.get("v") != 1 or case1.get("ok") is not True or case1.get("result") != 3:
        raise BadEvidenceError(f"CASE1 契约不符（需 v=1/ok=true/result=3）：{case1!r}")
    err2 = case2.get("error") if isinstance(case2.get("error"), dict) else {}
    if case2.get("v") != 1 or case2.get("ok") is not False or err2.get("code") != "MISSING_ARG":
        raise BadEvidenceError(f"CASE2 契约不符（需 v=1/ok=false/error.code=MISSING_ARG）：{case2!r}")
    rc3 = m3.group(1)
    if rc3 != "3":
        raise BadEvidenceError(f"CASE3 return_code={rc3!r}（期望 3）")
    return {
        "ok": {"v": case1["v"], "ok": True, "result": case1["result"]},
        "missing_arg": {
            "v": case2["v"],
            "ok": False,
            "error": {"code": err2["code"], "path": err2.get("path")},
        },
        "nonzero_exit": {"return_code": rc3},
    }


def build_evidence(
    *,
    log_path: Path,
    vi_paths: list[Path],
    req: str,
    notes: str = "",
) -> dict[str, Any]:
    """按契约组装 A5 证据（契约字段全部来自日志解析，不接受手填）。"""
    if not log_path.is_file():
        raise UsageError(f"--log 不存在：{log_path}")
    cases = parse_log(log_path.read_text(encoding="utf-8", errors="replace"))
    hashes: dict[str, str] = {}
    for vi in vi_paths:
        if not vi.is_file():
            raise UsageError(f"--vi 不存在：{vi}")
        hashes[_rel(vi)] = sha256_file(vi)
    doc: dict[str, Any] = {
        "schema": SCHEMA,
        "req": req,
        "vi_path": _rel(vi_paths[0]),
        "log_path": _rel(log_path),
        "vi_sha256": hashes,
        "cases": [
            {"name": "ok", "contract": cases["ok"]},
            {"name": "missing_arg", "contract": cases["missing_arg"]},
            {"name": "nonzero_exit", "return_code": cases["nonzero_exit"]["return_code"]},
        ],
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if notes:
        doc["notes"] = notes
    return doc


def check_evidence(path: Path) -> dict[str, Any]:
    """用 `acceptance.py` 的 A5 runner 判一次（判定规则只有一份）。"""
    acc = _load_acceptance()
    ctx = {
        "out_dir": str(REPO / "gen" / "verify"),
        "g2_dir": None,
        "a4_path": None,
        "a5_path": str(path),
        "metrics": acc.collect_metrics(),
    }
    rows = acc.evaluate(acc._select(acc._criteria(), "A5"), ctx, run=True)
    row = rows[0]
    return {
        "status": row["status"],
        "evidence": row.get("evidence") or "",
        "next": row.get("next") or "",
        "pass_status": acc.PASS,
    }


def render_check(result: dict[str, Any]) -> str:
    return (
        f"A5 判据：{result['status']}\n"
        f"证据：{result['evidence']}\n"
        f"下一步：{result['next']}\n"
        f"NORTHSTAR_A5={result['status']}"
    )


def selftest() -> int:
    text = (
        "CASE1 stdout={\"v\":1,\"ok\":true,\"result\":3,\"stdout\":\"\",\"elapsed_ms\":0}\n"
        "CASE2 stdout={\"v\":1,\"ok\":false,\"error\":{\"code\":\"MISSING_ARG\",\"path\":\"args.b\"}}\n"
        "CASE3 RC=3 EC0=False EC1=0 EC2=\n"
        "L3_PYTHON_EXEC=PASS\n"
    )
    cases = parse_log(text)
    assert cases["ok"] == {"v": 1, "ok": True, "result": 3}
    assert cases["missing_arg"]["error"]["code"] == "MISSING_ARG"
    assert cases["nonzero_exit"]["return_code"] == "3"
    try:
        parse_log(text.replace("L3_PYTHON_EXEC=PASS", "L3_PYTHON_EXEC=FAIL"))
    except BadEvidenceError:
        pass
    else:
        raise AssertionError("缺 PASS 标记应被拒绝")
    print("NORTHSTAR_A5_SELFTEST=PASS 4/4")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="northstar_a5",
        description="记录/校验 North Star A5（跨语言轴：VI → System Exec → Python → JSON）证据",
    )
    parser.add_argument("--log", default=str(DEFAULT_LOG), help="L3 实测日志（需含 L3_PYTHON_EXEC=PASS）")
    parser.add_argument("--vi", default=str(DEFAULT_VI), help="实测用的 VI（必需）")
    parser.add_argument("--vi-extra", action="append", default=[], help="额外绑定 sha256 的 VI（可重复）")
    parser.add_argument("--vi-json", default=str(DEFAULT_VI_JSON), help="JSON 解析用的第二个 VI（可绑定）")
    parser.add_argument("--req", default="python 请求文件 → add → 契约 JSON 回传", help="证据对应的需求原文")
    parser.add_argument("--notes", default="", help="备注（写进证据）")
    parser.add_argument("--out", default=str(DEFAULT_EVIDENCE), help="证据路径（默认 gen\\verify\\northstar\\a5.json）")
    parser.add_argument("--record", action="store_true", help="写证据文件（不写就只做校验）")
    parser.add_argument("--check", action="store_true", help="校验 --out 指向的证据能否让 A5 判 PASS")
    parser.add_argument("--selftest", action="store_true", help="跑内置解析自检")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.selftest:
        return selftest()
    out = Path(args.out)
    if args.check:
        result = check_evidence(out)
        print(render_check(result))
        return EXIT_OK if result["status"] == result["pass_status"] else EXIT_NOT_PASS
    try:
        vi_paths = [Path(args.vi)]
        if args.vi_json:
            vi_paths.append(Path(args.vi_json))
        vi_paths.extend(Path(p) for p in args.vi_extra)
        doc = build_evidence(
            log_path=Path(args.log),
            vi_paths=vi_paths,
            req=args.req,
            notes=args.notes,
        )
    except UsageError as exc:
        print(f"ERROR：{exc}", file=sys.stderr)
        return EXIT_USAGE
    except BadEvidenceError as exc:
        print(f"BAD_EVIDENCE：{exc}", file=sys.stderr)
        return EXIT_BAD
    if not args.record:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        print(f"DRY_RUN=ok path={_rel(out)}（加 --record 才写盘）")
        return EXIT_OK
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"记录 A5 证据：{_rel(out)}")
    result = check_evidence(out)
    print(render_check(result))
    return EXIT_OK if result["status"] == result["pass_status"] else EXIT_NOT_PASS


if __name__ == "__main__":
    sys.exit(main())
