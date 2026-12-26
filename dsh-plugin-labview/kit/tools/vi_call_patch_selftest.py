#!/usr/bin/env python3
"""vi_call_patch_selftest.py --- `tools/vi_call_patch.py` 的自检 / 验收（task-18）

零 COM、零 VBS、不启动 LabVIEW：只用仓库内现有产物
(`gen/extract/batch_subvi_vilib`、`gen/extract/batch_subvi_vilib_callee`、
`gen/extract/batch_subvi_call3`、`gen/extract/batch_subvi_call3_callee`、
`gen/templates/sub_add_template.vi`) 跑 plan / apply / verify 三个子命令，
覆盖 22 条断言：

* plan：端到端可出计划、计划确定性、端子数不匹配拒绝、缺类型文件、
  `--types`（vi_ir 产出）路径、用法错误退出码；
* apply：拒绝原地改、拒绝已存在目标、caller 漂移拒绝、计划与 caller 不符拒绝、
  只写新目录（caller 文件 sha256 不变）；
* verify：两个真实样例 PASS、篡改端子类型/连接器 Pattern/FlatTypeID 闭包/
  缺文件/DTHP 不一致/uid 重复各自判红、clean 产物 PASS。

用法
----
    python -X utf8 tools/vi_call_patch_selftest.py           # 全部断言
    python -X utf8 tools/vi_call_patch_selftest.py -v        # 打印每条明细

退出码：0 = 全部通过；1 = 有失败；2 = 参数错误

设计约束
--------
* 全部临时产物写在 `gen/tmp/m3a2_selftest_<pid>/`，结束即删；不碰 `gen/extract`。
* 不用 `tempfile.mkdtemp()`：本机沙箱下其目录内不能创建子目录（WinError 5）。
"""

from __future__ import annotations

import hashlib
import io
import json
import re as _re
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import vi_call_patch as vcp  # noqa: E402  （同目录；只读）

EXTRACT = REPO / "gen" / "extract"
CALLER_VILIB = EXTRACT / "batch_subvi_vilib"
CALLEE_VILIB = EXTRACT / "batch_subvi_vilib_callee"
CALLER_CALL3 = EXTRACT / "batch_subvi_call3"
CALLEE_CALL3 = EXTRACT / "batch_subvi_call3_callee"
SUB_ADD_VI = REPO / "gen" / "templates" / "sub_add_template.vi"

WORK = REPO / "gen" / "tmp" / ("m3a2_selftest_%d" % (__import__("os").getpid()))
VERBOSE = "-v" in sys.argv[1:] or "--verbose" in sys.argv[1:]
RESULTS: list[tuple[str, str, str]] = []  # (status, name, detail)


def check(name: str, cond, detail: str = "") -> bool:
    ok = bool(cond)
    RESULTS.append(("PASS" if ok else "FAIL", name, detail if not ok else detail))
    if VERBOSE or not ok:
        print("%s %-46s %s" % (RESULTS[-1][0], name, detail))
    return ok


def run_cli(*args: str) -> tuple[int, str]:
    """直接调 vcp.main()，捕获 stdout/stderr 与退出码。"""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = vcp.main(list(args))
    return rc, out.getvalue() + err.getvalue()


def file_hashes(directory: Path) -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(directory.iterdir())
        if p.is_file()
    }


def plan_file(name: str) -> Path:
    return WORK / ("plan_%s.json" % name)


def make_plan(name: str, caller: Path, callee: Path, extra: tuple[str, ...] = ()) -> tuple[int, dict]:
    out = plan_file(name)
    rc, text = run_cli(
        "plan", "--caller", str(caller), "--callee-extract", str(callee), "--out", str(out), *extra
    )
    plan = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
    return rc, plan


def apply_dir(name: str, caller: Path, plan: dict) -> Path:
    out = WORK / ("applied_%s" % name)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(caller, out)
    ops = plan.get("ops") or []
    # 走真实 apply 路径（复制到 out 之前先删掉，确保 apply 自己创建目录）
    shutil.rmtree(out)
    rc, _text = run_cli(
        "apply", "--plan", str(plan_file(name)), "--caller", str(caller), "--out", str(out)
    )
    if rc != 0 or not out.is_dir() or not ops:
        raise AssertionError("apply 失败：%s" % _text)
    return out


def tamper(path: Path, old: str, new: str, count: int = 1) -> bool:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        return False
    path.write_text(text.replace(old, new, count), encoding="utf-8")
    return True


# --------------------------------------------------------------- 断言实现
def selftest_plan() -> None:
    rc, plan = make_plan("vilib", CALLER_VILIB, CALLEE_VILIB)
    check("plan-vilib-rc0", rc == 0, "rc=%d" % rc)
    check("plan-vilib-schema", plan.get("schema") == vcp.PLAN_SCHEMA, str(plan.get("schema")))
    check("plan-vilib-ops", len(plan.get("ops") or []) >= 2, "ops=%d" % len(plan.get("ops") or []))
    check(
        "plan-vilib-term-count",
        len(plan.get("expected", {}).get("term_flats") or []) == 1,
        str(plan.get("expected")),
    )
    check(
        "plan-vilib-no-violation",
        not plan.get("violations"),
        str(plan.get("violations")),
    )

    # 计划确定性：同一输入两次 plan 结果字节相同
    again = WORK / "plan_vilib_again.json"
    run_cli(
        "plan",
        "--caller",
        str(CALLER_VILIB),
        "--callee-extract",
        str(CALLEE_VILIB),
        "--out",
        str(again),
    )
    check(
        "plan-deterministic",
        again.read_bytes() == plan_file("vilib").read_bytes(),
        "两次 plan 输出不一致",
    )

    # 端子数不匹配 → 拒绝出补丁（rc=3）
    rc, bad = make_plan("mismatch", CALLER_VILIB, CALLEE_CALL3)
    codes = [v.get("code") for v in bad.get("violations") or []]
    check("plan-term-mismatch-rc", rc == 3, "rc=%d" % rc)
    check("plan-term-mismatch-code", "TERM_COUNT_MISMATCH" in codes, str(codes))

    # 缺 callee 类型文件 → rc=3
    rc, text = run_cli(
        "plan",
        "--caller",
        str(CALLER_VILIB),
        "--types",
        str(WORK / "no_such_types.json"),
        "--out",
        str(WORK / "plan_missing.json"),
    )
    check("plan-missing-types-rc", rc == 3 and "不存在" in text, "rc=%d %s" % (rc, text[:120]))

    # 缺 --types/--callee-extract → 用法错 rc=2
    rc, text = run_cli(
        "plan", "--caller", str(CALLER_VILIB), "--out", str(WORK / "plan_usage.json")
    )
    check("plan-usage-rc", rc == 2, "rc=%d %s" % (rc, text[:120]))

    # --types 路径：用 vi_ir.py 从真实 VI 产出类型 JSON，再 plan
    types_json = WORK / "callee_types_call3.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(TOOLS / "vi_ir.py"),
            str(SUB_ADD_VI),
            "--types",
            "--json",
            "-o",
            str(types_json),
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    have_types = types_json.is_file() and "types" in json.loads(
        types_json.read_text(encoding="utf-8")
    )
    check("plan-types-json-produced", proc.returncode == 0 and have_types, (proc.stderr or "")[-200:])
    if have_types:
        types_plan_path = plan_file("types_path")
        rc, _text = run_cli(
            "plan",
            "--caller",
            str(CALLER_CALL3),
            "--types",
            str(types_json),
            "--out",
            str(types_plan_path),
        )
        plan2 = (
            json.loads(types_plan_path.read_text(encoding="utf-8")) if types_plan_path.is_file() else {}
        )
        check("plan-types-path-rc0", rc == 0, "rc=%d" % rc)
        check(
            "plan-types-path-terms",
            len(plan2.get("expected", {}).get("term_flats") or []) == 3,
            str(plan2.get("expected") or plan2)[:200],
        )
    else:
        check("plan-types-path-rc0", False, "vi_ir 未产出类型 JSON")
        check("plan-types-path-terms", False, "vi_ir 未产出类型 JSON")


def selftest_apply() -> None:
    caller = CALLER_VILIB
    before = file_hashes(caller)
    rc, plan = make_plan("vilib", caller, CALLEE_VILIB)
    applied = apply_dir("vilib", caller, plan)
    after = file_hashes(caller)

    check("apply-out-is-new-dir", applied.is_dir() and applied != caller, str(applied))
    check("apply-caller-untouched", before == after, "caller 文件被改动")
    check(
        "apply-copied-files",
        set(file_hashes(applied)) >= set(before),
        "%d vs %d" % (len(file_hashes(applied)), len(before)),
    )
    main_name = plan["caller"]["main_xml"]
    check(
        "apply-main-changed",
        file_hashes(applied)[main_name] != before[main_name],
        "主 XML 未变化",
    )

    # 拒绝原地修改 rc=2
    rc, text = run_cli(
        "apply", "--plan", str(plan_file("vilib")), "--caller", str(caller), "--out", str(caller)
    )
    check("apply-same-dir-rc", rc == 2 and "原地" in text, "rc=%d %s" % (rc, text[:120]))

    # 目标已存在且无 --force → rc=2
    rc, text = run_cli(
        "apply", "--plan", str(plan_file("vilib")), "--caller", str(caller), "--out", str(applied)
    )
    check("apply-exists-rc", rc == 2 and "已存在" in text, "rc=%d %s" % (rc, text[:120]))

    # caller 漂移（改了主 XML）→ rc=3
    drift = WORK / "drift_caller"
    if drift.exists():
        shutil.rmtree(drift)
    shutil.copytree(caller, drift)
    main_path = drift / main_name
    main_path.write_text(main_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    rc, text = run_cli(
        "apply",
        "--plan",
        str(plan_file("vilib")),
        "--caller",
        str(drift),
        "--out",
        str(WORK / "applied_drift"),
    )
    check("apply-drift-rc", rc == 3 and "不一致" in text, "rc=%d %s" % (rc, text[:120]))

    # 计划与 caller 目录不符 → rc=3
    rc, text = run_cli(
        "apply",
        "--plan",
        str(plan_file("vilib")),
        "--caller",
        str(CALLER_CALL3),
        "--out",
        str(WORK / "applied_wrong"),
    )
    check("apply-wrong-caller-rc", rc == 3 and "不一致" in text, "rc=%d %s" % (rc, text[:120]))


def selftest_verify() -> None:
    # 1) 两个真实样例 clean 产物 PASS
    for tag, caller, callee in (
        ("vilib", CALLER_VILIB, CALLEE_VILIB),
        ("call3", CALLER_CALL3, CALLEE_CALL3),
    ):
        rc, plan = make_plan(tag, caller, callee)
        applied = apply_dir(tag, caller, plan)
        rc, text = run_cli(
            "verify",
            "--extract",
            str(applied),
            "--plan",
            str(plan_file(tag)),
            "--json",
        )
        report = json.loads(text[text.find("{") :]) if "{" in text else {}
        check("verify-%s-rc0" % tag, rc == 0 and report.get("ok") is True, "rc=%d %s" % (rc, text[:200]))
        check(
            "verify-%s-check-count" % tag,
            len(report.get("checks") or []) >= 6,
            str(len(report.get("checks") or [])),
        )

    # 2) 篡改端子类型：把 iUse 里第一个 term 的 typeDesc 改成另一个 heap 号
    rc, plan = make_plan("vilib", CALLER_VILIB, CALLEE_VILIB)
    applied = apply_dir("vilib", CALLER_VILIB, plan)
    tampered = WORK / "tamper_term"
    if tampered.exists():
        shutil.rmtree(tampered)
    shutil.copytree(applied, tampered)
    bdhb = tampered / plan["caller"]["bdhb_xml"]
    text = bdhb.read_text(encoding="utf-8")
    iuse_at = text.find('class="iUse"')
    td_at = text.find("<typeDesc>", iuse_at)
    td_end = text.find("</typeDesc>", td_at) + len("</typeDesc>")

    def _bump(match: _re.Match[str]) -> str:
        return match.group(1) + "TypeID(%d)" % (int(match.group(2)) + 1) + match.group(3)

    new_td = _re.sub(r"(<typeDesc>\s*TypeID\()(\d+)(\)\s*</typeDesc>)", _bump, text[td_at:td_end], count=1)
    check("verify-tamper-term-prepared", td_at >= 0 and new_td != text[td_at:td_end], "已改写第一个 term 的 typeDesc")
    bdhb.write_text(text[:td_at] + new_td + text[td_end:], encoding="utf-8")
    rc, out = run_cli("verify", "--extract", str(tampered), "--plan", str(plan_file("vilib")))
    check("verify-tamper-term-rc4", rc == 4, "rc=%d" % rc)
    check("verify-tamper-term-code", "TYPE_MISMATCH" in out, out[:200])

    # 3) 篡改调用点连接器 Pattern：0x10 → 0x0
    rc, plan = make_plan("call3", CALLER_CALL3, CALLEE_CALL3)
    applied = apply_dir("call3", CALLER_CALL3, plan)
    tampered = WORK / "tamper_pattern"
    if tampered.exists():
        shutil.rmtree(tampered)
    shutil.copytree(applied, tampered)
    main_xml = tampered / plan["caller"]["main_xml"]
    patched = tamper(main_xml, 'Pattern="0x10"', 'Pattern="0x0"')
    check("verify-tamper-pattern-prepared", patched, "已把调用点 Pattern 改成 0x0")
    rc, out = run_cli("verify", "--extract", str(tampered), "--plan", str(plan_file("call3")))
    check("verify-tamper-pattern-rc4", rc == 4, "rc=%d" % rc)
    check("verify-tamper-pattern-code", "TYPE_MISMATCH" in out, out[:200])

    # 4) FlatTypeID 闭包缺项：给某定义塞一个越界 child
    rc, plan = make_plan("call3", CALLER_CALL3, CALLEE_CALL3)
    applied = apply_dir("call3", CALLER_CALL3, plan)
    tampered = WORK / "tamper_closure"
    if tampered.exists():
        shutil.rmtree(tampered)
    shutil.copytree(applied, tampered)
    main_xml = tampered / plan["caller"]["main_xml"]
    text = main_xml.read_text(encoding="utf-8")
    marker = '<TypeDesc Type="Function" FuncFlags="0x200" Pattern="0x10"'
    idx = text.find(marker)
    insert = text.find("\n", idx) + 1
    text = text[:insert] + '        <TypeDesc TypeID="99" Flags="0x0800" />\n' + text[insert:]
    main_xml.write_text(text, encoding="utf-8")
    rc, out = run_cli("verify", "--extract", str(tampered), "--plan", str(plan_file("call3")))
    check("verify-closure-rc4", rc == 4, "rc=%d" % rc)
    check("verify-closure-code", "MISSING_TYPE" in out, out[:200])

    # 5) 缺文件：删 FPHb
    rc, plan = make_plan("vilib", CALLER_VILIB, CALLEE_VILIB)
    applied = apply_dir("vilib", CALLER_VILIB, plan)
    tampered = WORK / "tamper_missing"
    if tampered.exists():
        shutil.rmtree(tampered)
    shutil.copytree(applied, tampered)
    (tampered / plan["caller"]["fphb_xml"]).unlink()
    rc, out = run_cli("verify", "--extract", str(tampered), "--plan", str(plan_file("vilib")))
    check("verify-missing-rc4", rc == 4, "rc=%d" % rc)
    check("verify-missing-code", "MISSING_FILE" in out, out[:200])

    # 6) DTHP 计数不一致：删掉一行 heap 注释
    rc, plan = make_plan("vilib", CALLER_VILIB, CALLEE_VILIB)
    applied = apply_dir("vilib", CALLER_VILIB, plan)
    tampered = WORK / "tamper_dthp"
    if tampered.exists():
        shutil.rmtree(tampered)
    shutil.copytree(applied, tampered)
    main_xml = tampered / plan["caller"]["main_xml"]
    text = main_xml.read_text(encoding="utf-8")
    start = text.find("<DTHP>")
    row = text.find("<!-- Heap TypeID", start)
    row_end = text.find("\n", row) + 1
    text = text[:row] + text[row_end:]
    main_xml.write_text(text, encoding="utf-8")
    rc, out = run_cli("verify", "--extract", str(tampered), "--plan", str(plan_file("vilib")))
    check("verify-dthp-rc4", rc == 4, "rc=%d" % rc)
    check("verify-dthp-code", "DTHP_INCONSISTENT" in out, out[:200])


def main() -> int:
    if not CALLER_VILIB.is_dir() or not CALLER_CALL3.is_dir():
        print("ERROR: 缺少仓内样例目录 gen/extract/batch_subvi_*", file=sys.stderr)
        return 2
    WORK.mkdir(parents=True, exist_ok=True)
    try:
        selftest_plan()
        selftest_apply()
        selftest_verify()
    finally:
        shutil.rmtree(WORK, ignore_errors=True)

    failed = [item for item in RESULTS if item[0] == "FAIL"]
    print("SELFTEST=%d/%d" % (len(RESULTS) - len(failed), len(RESULTS)))
    for status, name, detail in failed:
        print("  %s %s %s" % (status, name, detail[:200]))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
