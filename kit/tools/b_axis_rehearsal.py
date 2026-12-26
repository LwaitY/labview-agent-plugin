"""B 轴离线演练：把“LabVIEW 里 System Exec 会拼出的那条命令行”真的执行一遍。

为什么需要它：`pybridge_cli selftest` 验的是 Python 侧的构造/解析函数，
而 LabVIEW 走的是**字符串**——System Exec 把一整条命令行交给 CreateProcess。
引号、空格、中文、反斜杠只要错一个字符，VI 侧就拿到 bad JSON 或空 stdout。
本工具用 `subprocess.run(cmd_string, shell=False)`（与 System Exec 同路径）
执行 `cmdline.build_command()` 产出的字符串，再用 `contract.decode_response()`
按契约校验，等于把 VI 侧那一步离线跑通。

用法：
    python -X utf8 tools/b_axis_rehearsal.py             # 跑全部场景
    python -X utf8 tools/b_axis_rehearsal.py --json      # 机器可读
    python -X utf8 tools/b_axis_rehearsal.py --selftest  # 自检（不执行子进程）

末行：B_AXIS_REHEARSAL=PASS n/n / FAIL n/m
退出码：0 全过 / 1 有失败 / 2 用法错
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
sys.path.insert(0, str(TOOLS))

from pybridge import cmdline, contract  # noqa: E402

DEMO = TOOLS / "pybridge" / "demo_ops.py"
PY = sys.executable


def _run_string(command: str, timeout: float = 60.0) -> subprocess.CompletedProcess:
    """与 LabVIEW System Exec 同路径：整条字符串交给 CreateProcess（shell=False）。"""
    return subprocess.run(
        command,
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _scenario_add() -> dict[str, Any]:
    req = contract.encode_request(contract.make_request("add", {"a": 2, "b": 3}))
    cmd = cmdline.build_command(script=str(DEMO), request_json=req, python_exe=PY)
    p = _run_string(cmd)
    resp = contract.decode_response(p.stdout)
    return {
        "name": "add 正常路径",
        "command": cmd,
        "rc": p.returncode,
        "ok": resp.get("ok") is True and resp.get("result") == 5,
        "detail": f"result={resp.get('result')!r}",
    }


def _scenario_missing_arg() -> dict[str, Any]:
    req = contract.encode_request(contract.make_request("read_text", {}))
    cmd = cmdline.build_command(script=str(DEMO), request_json=req, python_exe=PY)
    p = _run_string(cmd)
    resp = contract.decode_response(p.stdout)
    code = (resp.get("error") or {}).get("code")
    return {
        "name": "缺参数 → 契约错误码",
        "command": cmd,
        "rc": p.returncode,
        "ok": resp.get("ok") is False and code == "MISSING_ARG",
        "detail": f"error.code={code}",
    }


def _scenario_chinese_path() -> dict[str, Any]:
    """中文 + 空格路径：最容易在命令行拼接上翻车。"""
    tmp = REPO / "gen" / "tmp" / "b_axis_rehearsal"
    tmp.mkdir(parents=True, exist_ok=True)
    target = tmp / "读数 记录.txt"
    target.write_text("42\n43\n", encoding="utf-8")
    req = contract.encode_request(contract.make_request("read_text", {"path": str(target)}))
    cmd = cmdline.build_command(script=str(DEMO), request_json=req, python_exe=PY)
    p = _run_string(cmd)
    resp = contract.decode_response(p.stdout)
    text = (resp.get("result") or {}).get("text") if resp.get("ok") else None
    return {
        "name": "中文+空格路径",
        "command": cmd,
        "rc": p.returncode,
        "ok": resp.get("ok") is True and text == "42\n43\n",
        "detail": f"text={text!r}",
    }


def _scenario_bad_json() -> dict[str, Any]:
    """VI 侧拼错 JSON 时，必须拿到结构化 BAD_JSON，而不是崩掉或空 stdout。"""
    cmd = cmdline.build_command(script=str(DEMO), request_json="{not json", python_exe=PY)
    p = _run_string(cmd)
    resp = contract.decode_response(p.stdout)
    code = (resp.get("error") or {}).get("code")
    return {
        "name": "坏 JSON → BAD_JSON",
        "command": cmd,
        "rc": p.returncode,
        "ok": resp.get("ok") is False and code == "BAD_JSON",
        "detail": f"error.code={code}",
    }


def _scenario_nonzero_exit() -> dict[str, Any]:
    """子脚本非零退出时，VI 侧要能分辨“跑了但失败”。"""
    script = REPO / "gen" / "tmp" / "b_axis_rehearsal" / "exit3.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    cmd = cmdline.build_command(script=str(script), request_json="{}", python_exe=PY)
    p = _run_string(cmd)
    # demo_ops 之外的脚本不会输出契约响应 → 允许 stdout 为空，但退出码必须可读
    return {
        "name": "非零退出可观测",
        "command": cmd,
        "rc": p.returncode,
        "ok": p.returncode == 3,
        "detail": f"rc={p.returncode}（VI 侧据 rc 判 NONZERO_EXIT）",
    }


SCENARIOS = (
    _scenario_add,
    _scenario_missing_arg,
    _scenario_chinese_path,
    _scenario_bad_json,
    _scenario_nonzero_exit,
)


def rehearse() -> dict[str, Any]:
    rows = []
    for fn in SCENARIOS:
        try:
            rows.append(fn())
        except Exception as exc:  # noqa: BLE001 - 演练要如实记录异常
            rows.append({"name": fn.__name__, "command": "", "rc": None, "ok": False, "detail": f"{type(exc).__name__}: {exc}"})
    good = sum(1 for r in rows if r["ok"])
    return {"schema": "b-axis-rehearsal/1", "total": len(rows), "pass": good, "rows": rows}


def render(rep: dict[str, Any]) -> str:
    out = ["# B 轴离线演练（System Exec 命令行 → 契约响应）", ""]
    out.append("| 场景 | 结果 | 退出码 | 细节 |")
    out.append("|---|---|---|---|")
    for r in rep["rows"]:
        out.append(f"| {r['name']} | {'PASS' if r['ok'] else 'FAIL'} | {r['rc']} | {r['detail']} |")
    out.append("")
    out.append("命令行为**整条字符串**（`shell=False`），与 LabVIEW System Exec 同路径；")
    out.append("不含 LabVIEW 运行时，因此只证明“VI 侧拼出的这条命令行能被正确执行并解析”。")
    return "\n".join(out)


def _selftest() -> int:
    checks = [
        ("场景数 ≥5", len(SCENARIOS) >= 5),
        ("契约构造可用", contract.make_request("add", {"a": 1})["op"] == "add"),
        ("命令行可构造", "demo_ops.py" in cmdline.build_command(script=str(DEMO), request_json="{}", python_exe=PY)),
        ("render 有表头", "| 场景 |" in render({"rows": []})),
    ]
    bad = [n for n, ok in checks if not ok]
    verdict = "PASS" if not bad else "FAIL"
    print(f"B_AXIS_REHEARSAL_SELFTEST={verdict} {len(checks) - len(bad)}/{len(checks)}")
    for n in bad:
        print(f"[FAIL] {n}")
    return 0 if not bad else 1


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return _selftest()
    rep = rehearse()
    out_dir = REPO / "gen" / "verify"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "b_axis_rehearsal.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if "--json" in argv:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        print(f"B_AXIS_REHEARSAL={'PASS' if rep['pass'] == rep['total'] else 'FAIL'} "
              f"{rep['pass']}/{rep['total']}", file=sys.stderr)
    else:
        print(render(rep))
        print(f"B_AXIS_REHEARSAL={'PASS' if rep['pass'] == rep['total'] else 'FAIL'} "
              f"{rep['pass']}/{rep['total']}")
    return 0 if rep["pass"] == rep["total"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
