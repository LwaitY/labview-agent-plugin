#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vilib_audit_selftest.py --- `tools/vilib_audit.py` 的自检 / 验收（task-20）

零 COM、零 VBS、不启动 LabVIEW：只读本机 LabVIEW 2025 安装下的 `vi.lib`
样例 + 仓库内自造 `.vi`，覆盖 12 组断言（位宽/连接器/空连接器/复杂 CONP/
依赖/UNSUPPORTED/模板/只读性/JSON 契约/批量/CLI 退出码/错误路径）。

用法
----
    python -X utf8 tools/vilib_audit_selftest.py           # 全部断言
    python -X utf8 tools/vilib_audit_selftest.py -v        # 每项都打印明细

退出码：0 = 全部通过（允许 SKIP）；1 = 有失败；2 = 参数错误

设计约束
--------
* vi.lib 样例路径用 `LV_LIB_ROOT` / `LABVIEW_DIR` / `LV_ROOT` 覆盖，默认
  `C:\\Program Files (x86)\\National Instruments\\LabVIEW 2025\\vi.lib`；
  非本机/无 LabVIEW 时相关断言记 SKIP 而不是 FAIL（与 vi_ir_selftest 一致）。
* 全部断言只调用 `vilib_audit.audit()/scan()/main()`，不额外读写 .vi。
"""
from __future__ import annotations

import hashlib
import io
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import vilib_audit as va  # noqa: E402  (同目录；只读)

DEFAULT_LV = r"C:\Program Files (x86)\National Instruments\LabVIEW 2025"


def _lv_root() -> Path:
    for name in ("LV_LIB_ROOT", "LABVIEW_DIR", "LV_ROOT"):
        raw = os.environ.get(name, "").strip()
        if not raw:
            continue
        path = Path(raw)
        return path.parent if path.name.lower() == "vi.lib" else path
    return Path(DEFAULT_LV)


LV_ROOT = _lv_root()
VILIB = LV_ROOT / "vi.lib"
PY_VENV = VILIB / "Python" / "Open Venv Python Session.vi"
PY_VIRT = VILIB / "Python" / "Open Virtual Environment Session.vi"
VISA_LLB = VILIB / "Instr" / "_visa.llb"
LV_EXE = LV_ROOT / "LabVIEW.exe"

EMPTY_CONN = REPO / "gen" / "out" / "batch_prim_add.vi"
SUB_ADD = REPO / "gen" / "templates" / "sub_add_template.vi"
NON_PE = REPO / "lib" / "pylabview" / "pylabview" / "readRSRC.py"

RESULTS: list[tuple[str, str, str, str]] = []  # (status, group, name, detail)
VERBOSE = "-v" in sys.argv[1:] or "--verbose" in sys.argv[1:]

HAVE_LV = LV_EXE.is_file()


# --------------------------------------------------------------- 断言收集器
def check(group: str, name: str, cond, detail: str = "") -> bool:
    ok = bool(cond)
    RESULTS.append(("PASS" if ok else "FAIL", group, name, detail))
    if VERBOSE or not ok:
        print("  %-4s %-8s %-38s %s" % (RESULTS[-1][0], group, name, detail))
    return ok


def skip(group: str, name: str, why: str) -> None:
    RESULTS.append(("SKIP", group, name, why))
    print("  SKIP %-8s %-38s %s" % (group, name, why))


def eq(group: str, name: str, got, want) -> bool:
    return check(group, name, got == want, "got=%r want=%r" % (got, want))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def quiet_main(argv: list[str]) -> int:
    """跑 CLI 并吞掉输出；argparse 的 SystemExit 换算成退出码。"""
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return va.main(argv)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 2


# ------------------------------------------------------------------- 各组断言
def s1_bitness() -> None:
    if not HAVE_LV:
        skip("s1", "PE 位宽", "未找到 %s" % LV_EXE)
        return
    info = va.pe_bits(LV_EXE)
    eq("s1", "pe.machine", info.get("machine"), "0x014C")
    eq("s1", "pe.bits", info.get("bits"), 32)
    eq("s1", "pe.level", info.get("level"), "OK")
    non_pe = va.pe_bits(NON_PE)
    eq("s1", "非 PE 文件.bits", non_pe.get("bits"), None)
    eq("s1", "非 PE 文件.level", non_pe.get("level"), "WARN")
    check("s1", "非 PE 文件.detail 非空", bool(non_pe.get("detail")), non_pe.get("detail"))
    if PY_VENV.is_file():
        exe = va.find_lv_exe(PY_VENV)
        check(
            "s1",
            "find_lv_exe 命中安装根",
            exe is not None and exe.name == "LabVIEW.exe",
            "exe=%s" % exe,
        )


def s2_connector() -> None:
    if not PY_VENV.is_file():
        skip("s2", "vi.lib 连接器", "缺少样例 %s" % PY_VENV)
        return
    result = va.audit(PY_VENV, depth=1)
    conn = result["connector"]
    eq("s2", "verdict", result["verdict"], "CALLABLE_FILE_LEVEL")
    eq("s2", "terminal_count", conn["terminal_count"], 5)
    eq("s2", "slot_count", conn["slot_count"], 12)
    eq("s2", "pattern", conn["pattern"], "0x78")
    eq("s2", "con_id", conn["con_id"], 4815)
    eq("s2", "terminals.index", [t["index"] for t in conn["terminals"]], [0, 3, 8, 10, 11])
    eq(
        "s2",
        "terminals.direction",
        [t["direction"] for t in conn["terminals"]],
        ["output", "output", "input", "input", "input"],
    )
    eq(
        "s2",
        "terminals.type 去重",
        sorted({t["type"] for t in conn["terminals"]}),
        ["Cluster", "Path", "Refnum", "String"],
    )
    check("s2", "connector.usable", conn["usable"] is True)
    check("s2", "in_vilib", result.get("in_vilib") is True)
    eq("s2", "bitness.host_bits", (result["bitness"] or {}).get("host_bits"), 32)
    eq("s2", "generator_fit.call_gen_direct", result["generator_fit"]["call_gen_direct"], False)
    eq("s2", "route.primary", result["route"]["primary"], "file_level")
    check("s2", "route.next_steps>=3", len(result["route"]["next_steps"]) >= 3)
    eq("s2", "exit_code", va.exit_code_for(result), 0)


def s3_empty_connector() -> None:
    if not EMPTY_CONN.is_file():
        skip("s3", "空连接器裁决", "缺少样例 %s" % EMPTY_CONN)
        return
    result = va.audit(EMPTY_CONN, depth=0)
    conn = result["connector"]
    eq("s3", "verdict", result["verdict"], "BLOCKED_CONNECTOR")
    eq("s3", "terminal_count", conn["terminal_count"], 0)
    eq("s3", "slot_count", conn["slot_count"], 12)
    eq("s3", "con_id", conn["con_id"], 4815)
    check(
        "s3",
        "degradations 含 conpane_no_assignments",
        "conpane_no_assignments" in result["degradations"],
        str(result["degradations"]),
    )
    check(
        "s3",
        "degradations 不含 connector_unresolved",
        "connector_unresolved" not in result["degradations"],
    )
    eq("s3", "generator_fit.call_gen_direct", result["generator_fit"]["call_gen_direct"], False)
    eq("s3", "route.primary", result["route"]["primary"], "manual_component")
    eq("s3", "exit_code", va.exit_code_for(result), 4)


def s4_complex_conp() -> None:
    if not PY_VIRT.is_file():
        skip("s4", "复杂 CONP", "缺少样例 %s" % PY_VIRT)
        return
    result = va.audit(PY_VIRT, depth=0)
    conn = result["connector"]
    eq("s4", "verdict", result["verdict"], "BLOCKED_CONNECTOR_UNRESOLVED")
    eq("s4", "terminal_count", conn["terminal_count"], 0)
    eq("s4", "slot_count", conn["slot_count"], 0)
    check(
        "s4",
        "degradations 含 connector_unresolved",
        "connector_unresolved" in result["degradations"],
        str(result["degradations"]),
    )
    steps = "\n".join(result["route"]["next_steps"])
    check("s4", "next_steps 指向 LVblock.py:1454", "LVblock.py:1454" in steps)
    eq("s4", "exit_code", va.exit_code_for(result), 4)


def s5_depends() -> None:
    if not PY_VENV.is_file():
        skip("s5", "依赖解析", "缺少样例 %s" % PY_VENV)
        return
    result = va.audit(PY_VENV, depth=1)
    deps = result["depends_on"]
    eq("s5", "direct_count", deps["direct_count"], 1)
    eq("s5", "missing", len(deps["missing"]), 0)
    eq("s5", "status", deps["status"], "OK")
    resolved = Path(deps["direct"][0]["resolved"] or "")
    eq("s5", "依赖文件名", resolved.name, "Error Cluster From Error Code.vi")
    check("s5", "依赖 in_vilib", deps["direct"][0]["in_vilib"] is True)
    eq("s5", "closure.depth_reached", deps["closure"]["depth_reached"], 1)
    deep = va.audit(PY_VENV, depth=2)
    closure = deep["depends_on"]["closure"]
    check(
        "s5",
        "depth=2 递归解析",
        closure["nodes_analyzed"] >= 1 or bool(closure["errors"]),
        "nodes=%s errors=%s" % (closure["nodes_analyzed"], closure["errors"]),
    )
    check(
        "s5",
        "depth=2 depth_reached>=2",
        closure["depth_reached"] >= 2,
        "depth_reached=%s" % closure["depth_reached"],
    )


def s6_unsupported() -> None:
    if not VISA_LLB.is_dir():
        skip("s6", ".llb 目录 UNSUPPORTED", "缺少样例 %s" % VISA_LLB)
        return
    result = va.audit(VISA_LLB)
    eq("s6", "status", result["status"], "UNSUPPORTED")
    eq("s6", "verdict", result["verdict"], "UNSUPPORTED")
    eq("s6", "exit_code", va.exit_code_for(result), 3)
    joined = "\n".join(result["warnings"])
    check("s6", "warnings 含 UNSUPPORTED 提示", "UNSUPPORTED" in joined, joined[:120])
    check(
        "s6",
        "warnings 列出目录内样例",
        any(ext in joined for ext in (".vi", ".ctl")),
        joined[:120],
    )


def s7_template() -> None:
    if not SUB_ADD.is_file():
        skip("s7", "模板 VI 可调用性", "缺少样例 %s" % SUB_ADD)
        return
    result = va.audit(SUB_ADD, depth=0)
    conn = result["connector"]
    eq("s7", "verdict", result["verdict"], "CALLABLE_FILE_LEVEL")
    eq("s7", "terminal_count", conn["terminal_count"], 3)
    eq("s7", "pattern", conn["pattern"], "0x10")
    eq("s7", "con_id", conn["con_id"], 4802)
    eq("s7", "terminals.type 去重", sorted({t["type"] for t in conn["terminals"]}), ["NumFloat64"])
    eq("s7", "generator_fit.call_gen_direct", result["generator_fit"]["call_gen_direct"], True)
    eq("s7", "generator_fit.inputs", result["generator_fit"]["inputs"], 2)
    eq("s7", "generator_fit.outputs", result["generator_fit"]["outputs"], 1)
    eq("s7", "route.primary", result["route"]["primary"], "file_level")
    eq("s7", "in_vilib", result.get("in_vilib"), False)
    eq("s7", "exit_code", va.exit_code_for(result), 0)


def s8_readonly() -> None:
    targets = [p for p in (PY_VENV, SUB_ADD, EMPTY_CONN) if p.is_file()]
    if not targets:
        skip("s8", "只读性", "无可用样例")
        return
    for target in targets:
        before = sha256(target)
        va.audit(target, depth=0)
        eq("s8", "sha256 不变 %s" % target.name, sha256(target), before)


def s9_contract() -> None:
    if not SUB_ADD.is_file():
        skip("s9", "JSON 契约", "缺少样例 %s" % SUB_ADD)
        return
    result = va.audit(SUB_ADD, depth=0)
    top_keys = {
        "schema_version",
        "tool",
        "input",
        "status",
        "verdict",
        "route",
        "bitness",
        "connector",
        "depends_on",
        "types",
        "degradations",
        "generator_fit",
        "warnings",
        "vi",
        "vi_name",
        "lv_version",
        "elapsed_ms",
    }
    eq("s9", "顶层键齐全", top_keys - set(result), set())
    eq("s9", "schema_version", result["schema_version"], va.SCHEMA_VERSION)
    eq("s9", "tool", result["tool"], "vilib_audit")
    check("s9", "elapsed_ms>=0", isinstance(result["elapsed_ms"], int) and result["elapsed_ms"] >= 0)
    eq("s9", "types.status", result["types"]["status"], "OK")
    check("s9", "types.count>0", (result["types"]["count"] or 0) > 0, str(result["types"]["count"]))
    conn_keys = {
        "pattern",
        "con_id",
        "slot_count",
        "cons_total",
        "terminal_count",
        "usable",
        "terminals",
    }
    eq("s9", "connector 键齐全", conn_keys - set(result["connector"]), set())
    no_types = va.audit(SUB_ADD, depth=0, with_types=False)
    eq("s9", "--no-types -> SKIPPED", no_types["types"]["status"], "SKIPPED")


def s10_scan() -> None:
    if not PY_VENV.is_file():
        skip("s10", "批量扫描", "缺少样例 %s" % PY_VENV.parent)
        return
    summary = va.scan(PY_VENV.parent, limit=5, depth=0)
    eq("s10", "total_found", summary["total_found"], 3)
    eq("s10", "total_audited", summary["total_audited"], 3)
    eq("s10", "counts 总和", sum(summary["counts"].values()), 3)
    eq("s10", "CALLABLE_FILE_LEVEL", summary["counts"].get("CALLABLE_FILE_LEVEL"), 2)
    eq(
        "s10",
        "BLOCKED_CONNECTOR_UNRESOLVED",
        summary["counts"].get("BLOCKED_CONNECTOR_UNRESOLVED"),
        1,
    )
    eq("s10", "blocked", summary["blocked"], 1)
    eq("s10", "exit_code", va.exit_code_for_scan(summary), 4)


def s11_cli() -> None:
    if not SUB_ADD.is_file():
        skip("s11", "CLI 退出码", "缺少样例 %s" % SUB_ADD)
        return
    eq("s11", "CLI 模板 exit=0", quiet_main([str(SUB_ADD), "--depth", "0"]), 0)
    if EMPTY_CONN.is_file():
        eq("s11", "CLI 空连接器 exit=4", quiet_main([str(EMPTY_CONN), "--depth", "0"]), 4)
    else:
        skip("s11", "CLI 空连接器 exit=4", "缺少 %s" % EMPTY_CONN)
    if VISA_LLB.is_dir():
        eq("s11", "CLI .llb exit=3", quiet_main([str(VISA_LLB)]), 3)
    else:
        skip("s11", "CLI .llb exit=3", "缺少 %s" % VISA_LLB)
    eq(
        "s11",
        "CLI 路径不存在 exit=2",
        quiet_main([str(REPO / "gen" / "out" / "__no_such__.vi")]),
        2,
    )
    eq("s11", "CLI 缺参数 exit=2", quiet_main([]), 2)


def s12_errors() -> None:
    try:
        va.audit(REPO / "gen" / "out" / "__no_such__.vi")
    except FileNotFoundError:
        check("s12", "缺失输入抛 FileNotFoundError", True)
    else:
        check("s12", "缺失输入抛 FileNotFoundError", False, "未抛异常")
    try:
        va.scan(REPO / "gen" / "out" / "__no_such__.vi")
    except NotADirectoryError:
        check("s12", "scan 非目录抛 NotADirectoryError", True)
    else:
        check("s12", "scan 非目录抛 NotADirectoryError", False, "未抛异常")


# ------------------------------------------------------------------- main
def main() -> int:
    print("vilib_audit_selftest: LV_ROOT=%s (exists=%s)" % (LV_ROOT, LV_ROOT.is_dir()))
    for func in (
        s1_bitness,
        s2_connector,
        s3_empty_connector,
        s4_complex_conp,
        s5_depends,
        s6_unsupported,
        s7_template,
        s8_readonly,
        s9_contract,
        s10_scan,
        s11_cli,
        s12_errors,
    ):
        func()

    passed = sum(1 for status, *_ in RESULTS if status == "PASS")
    failed = [r for r in RESULTS if r[0] == "FAIL"]
    skipped = sum(1 for status, *_ in RESULTS if status == "SKIP")
    total = len(RESULTS)
    if failed:
        print("")
        print("失败明细：")
        for _, group, name, detail in failed:
            print("  FAIL %-8s %-38s %s" % (group, name, detail))
    print("")
    print(
        "VILIB_AUDIT_SELFTEST=%s %d/%d (skipped %d, failed %d)"
        % ("PASS" if not failed else "FAIL", passed, total, skipped, len(failed))
    )
    if failed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
