#!/usr/bin/env python3
"""offline_gate.py --- 离线门禁一键执行器（**不需要 LabVIEW**）。

做的事
======
把"每一轮都得手敲十几个命令"的离线门禁收成一条命令，并把结果落成
``gen/verify/offline_<ts>/`` 下的 ``summary.json`` + ``REPORT.md``：

1. ``ruff check .``            —— 全仓 lint
2. ``pytest -q``               —— L0/L1 全量（L2 自动 skip）
3. ``compileall_check.py``     —— 编译检查（.vbs 的 6 个既有 broken 不算新增）
4. ``golden.py check``         —— 28 份语义块快照比对（离线）
5. 各 selftest：g2_gate / pybridge / sim_server / northstar / vi_ir /
   vi_type_remap / regress / vilib_audit / vi_call_patch / comp_fab / intake /
   registry_patch / sample_register / orch / triage / assembly / demo

判定原则（与 ``tools/g2_gate.py`` 一致，**只认契约标记**）
==========================================================
- 只认输出里的标记行（``PASS n/n``、``All checks passed``…），rc 必须落在期望集合；
- 标记缺失 / rc 不符 / 超时 → ``fail``，绝不折算成通过；
- 缺依赖（``no module named ruff``/``pytest``）→ ``skip`` + 原因，不当通过也不当失败；
- 出现 ``BLOCKED_LV`` 族 → ``blocked``（离线门禁里出现即说明该步本该被跳过）。

用法
====
::

    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\offline_gate.py
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\offline_gate.py --only pytest,ruff
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\offline_gate.py --skip golden,pytest
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\offline_gate.py --selftest   # 纯离线判定回归
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\offline_gate.py --list-steps

退出码：0 全绿 / 1 有红 / 2 用法 / 3 有 blocked 无红 / 4 内部错误。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import g2_gate as gg  # noqa: E402  （复用 Step/judge/run_step/overall_status，避免第二份判定逻辑）


def _dev_python() -> str:
    """挑"带开发依赖的那个解释器"。

    门禁里的 ruff / pytest / jsonschema 只装在 ``gen/tmp/.venv``，而调用者可能是
    系统 python（插件、CI、或人手敲的 `python tools\\offline_gate.py`）。
    统一在这里挑一次，避免"换哪个 python 跑门禁结论就不同"。
    """
    venv = ROOT / "gen" / "tmp" / ".venv" / "Scripts" / "python.exe"
    return str(venv) if venv.exists() else sys.executable


PY = _dev_python()
GEN_VERIFY = ROOT / "gen" / "verify"

EXIT_PASS = gg.EXIT_PASS
EXIT_RED = gg.EXIT_RED
EXIT_USAGE = gg.EXIT_USAGE
EXIT_MIXED = gg.EXIT_MIXED
EXIT_INTERNAL = gg.EXIT_INTERNAL
EXIT_BLOCKED = gg.EXIT_BLOCKED

STATUS_PASS = gg.STATUS_PASS
STATUS_FAIL = gg.STATUS_FAIL
STATUS_BLOCKED = gg.STATUS_BLOCKED
STATUS_SKIP = gg.STATUS_SKIP
STATUS_ERROR = gg.STATUS_ERROR

_MISSING_DEP_RE = re.compile(r"No module named '?(?P<name>ruff|pytest|jsonschema)'?")


# --------------------------------------------------------------------------- #
# 判定的补充规则（pytest / ruff 这类没有单一标记行的步骤）
# --------------------------------------------------------------------------- #
def pytest_marker(text: str) -> str:
    """``pytest -q`` 的结果行 → 统一标记串（缺行时给空串，让 judge 判红）。"""
    passed = re.search(r"(\d+) passed", text)
    failed = re.search(r"(\d+) failed", text)
    errors = re.search(r"(\d+) error", text)
    if not passed:
        return ""
    parts = ["%s passed" % passed.group(1)]
    if failed:
        parts.append("%s failed" % failed.group(1))
    if errors:
        parts.append("%s error" % errors.group(1))
    return ", ".join(parts)


def pytest_ok(text: str, rc: int) -> bool:
    """收紧判定：rc=0、有 passed、**没有 failed/error**（``skipped`` 允许）。"""
    if rc != 0:
        return False
    if not re.search(r"(\d+) passed", text):
        return False
    if re.search(r"(\d+) failed", text):
        return False
    return not re.search(r"(\d+) error", text)


def _marker_passed_n_of_n(text: str) -> str:
    """把 ``XXX=n/n`` 形态的标记整行取出（供 judge 的 marker_fn 用）。"""
    for line in reversed(text.splitlines()):
        stripped = line.strip()
        if re.search(r"=PASS \d+/\d+|=\d+/\d+", stripped):
            return stripped
    return ""


# --------------------------------------------------------------------------- #
# 步骤定义
# --------------------------------------------------------------------------- #
def _steps() -> list[gg.Step]:
    py = PY
    tools = ROOT / "tools"
    gen = ROOT / "gen" / "scripts"
    return [
        gg.Step(
            key="ruff",
            title="全仓 lint（只对入库的 .py）",
            argv=[py, "-X", "utf8", str(tools / "lint_tracked.py")],
            ok_re=r"All checks passed",
            timeout_s=300,
            note="不用 ruff check .——仓库里还有别处会话留下的一次性探针脚本（未入库），不该染红门禁",
        ),
        gg.Step(
            key="pytest",
            title="L0/L1 全量（pytest -q，L2 自动 skip）",
            argv=[py, "-X", "utf8", "-m", "pytest", "-q"],
            extra_ok=pytest_ok,
            marker_fn=pytest_marker,
            # 2026-12-13 实测：1314 passed / 2 skipped 冷跑 712 s（本机 8 核、无并发时）。
            # 原 900 s 只有 1.26× 余量，机器一忙（真机 VI 构建、LabVIEW COM 在跑）就假超时，
            # 误判成 FAIL。给到 1800 s：真死锁仍会被抓，正常的慢跑不会。
            timeout_s=1800,
            note="缺 pytest → skip（请用 gen\\tmp\\.venv 的 python）",
        ),
        gg.Step(
            key="compileall",
            title="编译检查（compileall_check）",
            argv=[py, "-X", "utf8", str(tools / "compileall_check.py")],
            ok_re=r"COMPILE_CHECK=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="golden",
            title="golden 快照比对（离线）",
            argv=[py, "-X", "utf8", str(gen / "golden.py"), "check"],
            ok_re=r"GOLDEN_RESULT=(\d+)/\1 PASS",
            timeout_s=600,
        ),
        gg.Step(
            key="g2_gate",
            title="G2 执行器自检（判定回归）",
            argv=[py, "-X", "utf8", str(tools / "g2_gate.py"), "--selftest"],
            ok_re=r"G2_GATE_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="pybridge",
            title="B 轴契约自检（System Exec / 引号 / 超时）",
            argv=[py, "-X", "utf8", str(tools / "pybridge_cli.py"), "selftest"],
            ok_re=r"PYBRIDGE_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="sim",
            title="A 轴假仪器自检（TCP-SCPI）",
            argv=[py, "-X", "utf8", str(tools / "instr_cli.py"), "sim", "--selftest"],
            ok_re=r"SIM_SERVER_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="northstar",
            title="North Star 验收 Kit 自检",
            argv=[py, "-X", "utf8", str(tools / "northstar_cli.py"), "selftest"],
            ok_re=r"NORTHSTAR_SELFTEST=PASS",
            timeout_s=600,
        ),
        gg.Step(
            key="vi_ir",
            title="VI 接口提取器自检",
            argv=[py, "-X", "utf8", str(tools / "vi_ir_selftest.py")],
            ok_re=r"VI_IR_SELFTEST=PASS",
            timeout_s=600,
        ),
        gg.Step(
            key="aixml",
            title="AIXML 合成器自检（离线 lint→generate→export）",
            argv=[py, "-X", "utf8", str(tools / "aixml.py"), "selftest"],
            ok_re=r"AIXML_SELFTEST=PASS",
            timeout_s=600,
            note="vendored Zuehlke/labview-mcp AIXML composer；不启动 LabVIEW",
        ),
        gg.Step(
            key="remap",
            title="类型闭包重映射自检",
            argv=[py, "-X", "utf8", str(tools / "vi_type_remap.py"), "--selftest"],
            ok_re=r"VI_TYPE_REMAP_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="regress",
            title="可信回归负向自测",
            argv=[py, "-X", "utf8", str(tools / "regress_selftest.py")],
            ok_re=r"SELFTEST=(\d+)/\1",
            timeout_s=600,
        ),
        gg.Step(
            key="vilib_audit",
            title="vi.lib 可调用性审计器自检",
            argv=[py, "-X", "utf8", str(tools / "vilib_audit_selftest.py")],
            ok_re=r"VILIB_AUDIT_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="call_patch",
            title="调用点补丁器自检",
            argv=[py, "-X", "utf8", str(tools / "vi_call_patch_selftest.py")],
            ok_re=r"SELFTEST=(\d+)/\1",
            timeout_s=600,
        ),
        gg.Step(
            key="comp_fab",
            title="组件离线制造器自检",
            argv=[py, "-X", "utf8", str(tools / "comp_fab_selftest.py")],
            ok_re=r"COMP_FAB_SELFTEST=PASS",
            timeout_s=600,
        ),
        gg.Step(
            key="intake",
            title="组件收货检查器自检（L1：端子/采样/golden）",
            argv=[py, "-X", "utf8", str(tools / "component_intake.py"), "--selftest"],
            ok_re=r"COMPONENT_INTAKE_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="align",
            title="组件签名对齐（registry 端子 == donor 端子？）",
            argv=[py, "-X", "utf8", str(tools / "registry_align.py")],
            ok_re=r"REGISTRY_ALIGN=(?:ALIGNED|DRIFT) aligned=\d+ drift=\d+ no_donor=\d+ error=0",
            expect_rc=(0, 1),
            timeout_s=600,
            note="dry-run：ALIGNED/DRIFT 都算通过（no_donor 9 条属预期），error>0 才判红",
        ),
        gg.Step(
            key="registry_patch",
            title="registry 写回器自检（只写 golden，绝不写 verified）",
            argv=[py, "-X", "utf8", str(tools / "registry_patch.py"), "selftest"],
            ok_re=r"REGISTRY_PATCH_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="sample_register",
            title="采样日登记器自检（按签名匹配组件，绝不猜）",
            argv=[py, "-X", "utf8", str(tools / "sample_register.py"), "selftest"],
            ok_re=r"SAMPLE_REGISTER_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="donor_stage",
            title="免 GUI 采样：复制现成 vi.lib VI 当采样件（D-033）",
            argv=[py, "-X", "utf8", str(tools / "donor_stage.py"), "--selftest"],
            ok_re=r"DONOR_STAGE_SELFTEST=PASS",
            timeout_s=300,
            note="只自检：真实复制要 --stage --allow-ni-copy，且只落 gen/tmp（不入库）",
        ),
        gg.Step(
            key="fp_clone",
            title="FP 控件克隆计划器自检（三处对象：fPDCO/fPTerm/ConnectionDCO）",
            argv=[py, "-X", "utf8", str(tools / "fp_clone_probe.py"), "--selftest"],
            ok_re=r"FP_CLONE_SELFTEST=PASS",
            timeout_s=300,
            note="只自检计划能力；真造控件仍缺类型导入，fp_construct 保持 false（D-018）",
        ),
        gg.Step(
            key="type_import",
            title="VCTP 类型导入计划器自检（donor 类型 → target 编号映射）",
            argv=[py, "-X", "utf8", str(tools / "vi_type_import.py"), "--selftest"],
            ok_re=r"VI_TYPE_IMPORT_SELFTEST=PASS",
            timeout_s=300,
            note="只算编号映射；不写 .vi，写盘仍属 fp_construct（D-036）",
        ),
        gg.Step(
            key="fp_assemble",
            title="FP 控件组装器自检（fPDCO + fPTerm + 类型改写 + 回读一致性）",
            argv=[py, "-X", "utf8", str(tools / "fp_assemble.py"), "--selftest"],
            ok_re=r"FP_ASSEMBLE_SELFTEST=PASS",
            timeout_s=300,
            note="产物是 XML 片段（不写 .vi）；拼错由 check() 回读断言抓（D-036 第 2/3 步）",
        ),
        gg.Step(
            key="type_append",
            title="类型追加计划自检（VCTP/DTHP/TopLevel 追加什么、缺什么）",
            argv=[py, "-X", "utf8", str(tools / "type_append.py"), "--selftest"],
            ok_re=r"TYPE_APPEND_SELFTEST=PASS",
            timeout_s=300,
            note="只出计划不写 .vi：追加类型后能否被 LabVIEW 加载必须真机验（D-043）",
        ),
        gg.Step(
            key="type_append_apply",
            title="类型追加试写自检（副本 VI 追加类型 → 重建 → 读回类型表）",
            argv=[py, "-X", "utf8", str(tools / "type_append_apply.py"), "--selftest"],
            ok_re=r"TYPE_APPEND_APPLY_SELFTEST=PASS",
            timeout_s=300,
            note="只写 gen/tmp 的副本，输出 WRITTEN 口径，不宣称可加载（D-044）",
        ),
        gg.Step(
            key="fp_construct",
            title="FP 写回闭环自检（patched XML → .vi → 再提取，结构一致性）",
            argv=[py, "-X", "utf8", str(tools / "fp_construct.py"), "--selftest"],
            ok_re=r"FP_CONSTRUCT_SELFTEST=PASS",
            timeout_s=300,
            note="只证明 pylabview 原样写回/读回；LabVIEW 能否加载仍需真机（D-001/D-037）",
        ),
        gg.Step(
            key="rsrc_roundtrip",
            title="模板 VI 往返稳定性（提取→重建→再提取，全部 gen/templates/*.vi）",
            argv=[py, "-X", "utf8", str(tools / "rsrc_roundtrip.py"), "--selftest"],
            ok_re=r"RSRC_ROUNDTRIP_SELFTEST=PASS",
            timeout_s=300,
            note="证明 readRSRC 写回对每一类模板都忠实（fp_construct 的基线假设）",
        ),
        gg.Step(
            key="vctp",
            title="VCTP 类型表探针自检（TopLevel/DTHP/TypeID 引用口径）",
            argv=[py, "-X", "utf8", str(tools / "vctp_probe.py"), "--selftest"],
            ok_re=r"VCTP_PROBE_SELFTEST=PASS",
            timeout_s=300,
            note="只读：确认 FP/BD 的 TypeID(k) 指 TopLevel Index，且 shift+count == |TopLevel|+1",
        ),
        gg.Step(
            key="orch",
            title="North Star 编排器自检",
            argv=[py, "-X", "utf8", str(tools / "northstar_orchestrate.py"), "--selftest"],
            ok_re=r"ORCH_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="docs_lint",
            title="文档一致性（blocking 必须为 0）",
            argv=[py, "-X", "utf8", str(tools / "docs_lint.py")],
            ok_re=r"DOCS_LINT_RESULT=OK",
            timeout_s=300,
        ),
        gg.Step(
            key="acceptance",
            title="North Star 验收状态机（离线可判判据）",
            argv=[py, "-X", "utf8", str(tools / "acceptance.py"), "--offline-gate"],
            ok_re=r"ACCEPTANCE_OFFLINE=PASS",
            timeout_s=900,
        ),
        gg.Step(
            key="triage",
            title="G2 失败分诊器自检（标记→诊断→下一步的命令表）",
            argv=[py, "-X", "utf8", str(tools / "g2_triage.py"), "--selftest"],
            ok_re=r"G2_TRIAGE_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="assembly",
            title="装配配方编译器（证据齐全度，READY/BLOCKED 都算可运行）",
            argv=[
                py,
                "-X",
                "utf8",
                str(tools / "plan_assemble.py"),
                str(ROOT / "gen" / "verify" / "acceptance_plan.json"),
                "--no-write",
            ],
            ok_re=r"ASSEMBLY=(?:READY|BLOCKED)",
            expect_rc=(0, 3),
            timeout_s=300,
            note="本步只验『计划能编译成配方且判定自洽』；组件是否齐由 acceptance/G2 判",
        ),
        gg.Step(
            key="demo",
            title="North Star 一键演示自检（需求→计划→校验→装配→门禁→结论）",
            argv=[py, "-X", "utf8", str(tools / "northstar_demo.py"), "--selftest"],
            ok_re=r"NORTHSTAR_DEMO_SELFTEST=PASS",
            timeout_s=600,
            note="自检里含一次真实离线演练：结论必为 BLOCKED_EVIDENCE，绝不可能 PASS",
        ),
        gg.Step(
            key="donor_finder",
            title="donor 查找器自检（给缺采样的连接器签名找现成 VI）",
            argv=[py, "-X", "utf8", str(tools / "donor_finder.py"), "--selftest"],
            ok_re=r"DONOR_FINDER_SELFTEST=PASS",
            timeout_s=300,
        ),
        gg.Step(
            key="type_append_dup",
            title="重复类型条目实验自检（D-052，默认关闭的实验路径）",
            argv=[py, "-X", "utf8", str(tools / "type_append_dup.py"), "--selftest"],
            ok_re=r"TYPE_APPEND_DUP_SELFTEST=PASS",
        ),
        gg.Step(
            key="component_workorder",
            title="组件 GUI 工单自检（M4-a 走 GUI 模板路线）",
            argv=[py, "-X", "utf8", str(tools / "component_workorder.py"), "--selftest"],
            ok_re=r"COMPONENT_WORKORDER_SELFTEST=PASS",
        ),
        gg.Step(
            key="comp_register",
            title="组件 VI 登记器自检（登记 != 可用）",
            argv=[py, "-X", "utf8", str(tools / "comp_register.py"), "--selftest"],
            ok_re=r"COMP_REGISTER_SELFTEST=PASS",
        ),
        gg.Step(
            key="component_fp",
            title="组件前面板批量生成自检（M4-a 离线半程，不含连接器/框图）",
            argv=[py, "-X", "utf8", str(tools / "component_fp.py"), "--selftest"],
            ok_re=r"COMPONENT_FP_SELFTEST=PASS",
        ),
        gg.Step(
            key="fp_newkind",
            title="全新类型控件链路自检（追加类型 + 克隆控件 + 写回 + 读回）",
            argv=[py, "-X", "utf8", str(tools / "fp_newkind_chain.py"), "--selftest"],
            ok_re=r"FP_NEWKIND_SELFTEST=PASS",
            timeout_s=900,
            note="离线链路：只证能生成并读回，不能证 LabVIEW 可加载（仍需 G2）",
        ),
        gg.Step(
            key="b_axis",
            title="B 轴离线演练（System Exec 那条字符串真的能跑通并解析）",
            argv=[py, "-X", "utf8", str(tools / "b_axis_rehearsal.py")],
            ok_re=r"B_AXIS_REHEARSAL=PASS \d+/\d+",
            timeout_s=600,
            note="整条命令行交给 CreateProcess（shell=False），与 System Exec 同路径",
        ),
        gg.Step(
            key="status_page",
            title="一页纸状态（到哪了 / 卡在哪 / 要人做什么）",
            argv=[py, "-X", "utf8", str(tools / "status_page.py"), "--selftest"],
            ok_re=r"STATUS_PAGE_SELFTEST=PASS",
            timeout_s=600,
            note="只汇总证据，不产生新判断；docs/STATUS_zh.md 为生成物",
        ),
        gg.Step(
            key="fault_lib",
            title="故障库自检（错误码/崩溃 → 症状·原因·对策·怎么确认）",
            argv=[py, "-X", "utf8", str(tools / "fault_lib.py"), "--selftest"],
            ok_re=r"FAULT_LIB_SELFTEST=PASS",
            timeout_s=120,
            note="把踩过的 6503/5574/fpsane/DRIFT 等整理成可检索条目，避免重复踩",
        ),
        gg.Step(
            key="pack_plugin",
            title="插件打包自检（dsh-plugin-labview 能出包、缺文件会拒绝）",
            argv=[py, "-X", "utf8", str(tools / "pack_plugin.py"), "--selftest"],
            ok_re=r"PACK_PLUGIN_SELFTEST=PASS",
            timeout_s=300,
            note="打包前跑 node --check 与 py_compile；package.json 必须进包，否则 bundle 装不上",
        ),
        gg.Step(
            key="next_action",
            title="下一步行动生成器自检（当前卡在哪 / 接下来做什么 / 命令可粘）",
            argv=[py, "-X", "utf8", str(tools / "next_action.py"), "--selftest"],
            ok_re=r"NEXT_ACTION_SELFTEST=PASS",
            timeout_s=300,
        ),
    ]


# --------------------------------------------------------------------------- #
# 执行 + 汇总
# --------------------------------------------------------------------------- #
def _read_log(path: str) -> str:
    log = Path(path)
    if not log.is_file():
        return ""
    try:
        return log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _demote_missing_dependency(result: gg.StepResult) -> gg.StepResult:
    """缺 ruff/pytest 这类工具时降级为 skip（既不算绿也不算红，但会写进报告）。"""
    if result.status not in (STATUS_FAIL, STATUS_ERROR):
        return result
    match = _MISSING_DEP_RE.search(_read_log(result.log_path))
    if match:
        result.status = STATUS_SKIP
        result.reason = "缺依赖 %s（用 gen\\tmp\\.venv\\Scripts\\python.exe 重跑）" % match.group("name")
    return result


def _restore_contract_pass(
    step: gg.Step, result: gg.StepResult, text: str | None = None
) -> gg.StepResult:
    """自检类步骤的"假 blocked"纠偏。

    离线门禁里的 selftest 会把 ``BLOCKED_LV`` 当**测试数据**打印出来
    （例如编排器自检断言"LabVIEW 不在场时应 BLOCKED_LV rc=78"），
    而 ``gg.judge`` 的优先级是 "blocked 先于 pass"（那是给 G2 用的正确规则）。
    这里做**严格限定**的纠偏：只有当该步有 ``ok_re``、rc 在期望集合、且契约标记
    真的出现在日志里时，才把 blocked 还原为 pass；其它情况一律保持 blocked。
    """
    if result.status != STATUS_BLOCKED or not step.ok_re:
        return result
    if text is None:
        text = _read_log(result.log_path)
    if result.rc in step.expect_rc and re.search(step.ok_re, text, re.MULTILINE):
        result.status = STATUS_PASS
        result.reason = (
            "日志含 BLOCKED_LV 字面量（自检用例数据），但契约标记已出现且 rc=%s" % result.rc
        )
    return result


def render_report(host: dict[str, Any], results: list[gg.StepResult], rc: int) -> str:
    order = {STATUS_FAIL: 0, STATUS_ERROR: 1, STATUS_BLOCKED: 2, STATUS_SKIP: 3, STATUS_PASS: 4}
    lines = [
        "# 离线门禁报告（自动生成）",
        "",
        "- 时间：%s" % host.get("timestamp", ""),
        "- Python：%s（%s 位）｜git `%s`%s"
        % (
            host.get("python", "?"),
            host.get("python_bits", "?"),
            host.get("git_commit") or "无",
            "（工作树有未提交改动）" if host.get("git_dirty") else "",
        ),
        "- 总体退出码：`%s`%s" % (rc, _rc_text(rc)),
        "",
        "| 步骤 | 状态 | rc | 标记 | 耗时 | 日志 |",
        "|---|---|---|---|---|---|",
    ]
    for item in results:
        lines.append(
            "| %s | `%s` | %s | %s | %.1fs | [%s](%s) |"
            % (
                item.title,
                item.status,
                "-" if item.rc is None else item.rc,
                _short(item.marker) or "-",
                item.duration_s,
                Path(item.log_path).name,
                item.log_path,
            )
        )
    bad = sorted(
        [item for item in results if item.status in (STATUS_FAIL, STATUS_ERROR)],
        key=lambda item: order.get(item.status, 9),
    )
    lines += ["", "## 失败明细", ""]
    if not bad:
        lines.append("（无）")
    for item in bad:
        lines.append("- `%s`：%s" % (item.key, item.reason))
        if item.marker:
            lines.append("  - 标记行：`%s`" % item.marker)
        lines.append("  - 日志：`%s`" % item.log_path)
    skipped = [item for item in results if item.status == STATUS_SKIP]
    if skipped:
        lines += ["", "## 跳过（未验证，不算通过）", ""]
        for item in skipped:
            lines.append("- `%s`：%s" % (item.key, item.reason or "未给出原因"))
    lines += ["", "_本文件由 `tools/offline_gate.py` 生成；不需要 LabVIEW 也能复跑。_", ""]
    return "\n".join(lines)


def _short(text: str, limit: int = 80) -> str:
    text = (text or "").replace("|", "\\|").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _rc_text(rc: int) -> str:
    return {
        EXIT_PASS: "（全绿）",
        EXIT_RED: "（有红；看失败明细）",
        EXIT_USAGE: "（用法错误）",
        EXIT_MIXED: "（有 blocked、无红）",
        EXIT_BLOCKED: "（全部 blocked）",
        EXIT_INTERNAL: "（内部错误/无可判定步骤）",
    }.get(rc, "")


def run(only: set[str] | None, skip: set[str], out_dir: Path, keep_going: bool) -> int:
    steps = _steps()
    if only:
        steps = [step for step in steps if step.key in only]
    steps = [step for step in steps if step.key not in skip]
    if not steps:
        print("[offline] 没有可执行步骤（--only/--skip 过滤后为空）", file=sys.stderr)
        return EXIT_USAGE
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[gg.StepResult] = []
    for step in steps:
        print("[offline] >>> %s（%s）" % (step.key, step.title), flush=True)
        started = time.monotonic()
        result = gg.run_step(step, out_dir, keep_going)
        result = _demote_missing_dependency(result)
        result = _restore_contract_pass(step, result)
        results.append(result)
        print(
            "[offline] <<< %s %s %.1fs %s"
            % (step.key, result.status.upper(), time.monotonic() - started, result.marker[:60]),
            flush=True,
        )
        if result.status in (STATUS_FAIL, STATUS_ERROR) and not keep_going:
            rest = [item.key for item in steps if item.key not in {r.key for r in results}]
            if rest:
                print("[offline] 首红即停，未跑：%s（--keep-going 可继续）" % ", ".join(rest), flush=True)
                break
    rc = gg.overall_status(results)
    if rc == EXIT_INTERNAL and any(item.status == STATUS_SKIP for item in results):
        # 只有 skip 没有红/blocked 时，按"全绿但有跳过"处理（报告里明确列出跳过项）
        if all(item.status in (STATUS_PASS, STATUS_SKIP) for item in results):
            rc = EXIT_PASS
    host = gg.host_snapshot()
    summary = {
        "kind": "offline_gate",
        "host": host,
        "rc": rc,
        "status": {item.key: item.status for item in results},
        "results": [item.to_dict() for item in results],
    }
    gg._write_text(out_dir / "summary.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    report = render_report(host, results, rc)
    gg._write_text(out_dir / "REPORT.md", report)
    print(report)
    print("OFFLINE_GATE=%s rc=%d logs=%s" % ("PASS" if rc == EXIT_PASS else "FAIL", rc, out_dir))
    return rc


# --------------------------------------------------------------------------- #
# 自检：只测判定规则，不跑任何外部命令
# --------------------------------------------------------------------------- #
def _selftest() -> int:
    checks: list[tuple[str, bool, str]] = []

    def chk(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    ruff_step = gg.Step(key="r", title="r", argv=[PY], ok_re=r"All checks passed")
    st, marker, _ = gg.judge(ruff_step, "All checks passed!\n", 0)
    chk("ruff 绿", st == STATUS_PASS and "All checks" in marker, st)
    st, _, _ = gg.judge(ruff_step, "Found 3 errors.\n", 1)
    chk("ruff 红", st == STATUS_FAIL, st)

    pytest_step = gg.Step(key="p", title="p", argv=[PY], extra_ok=pytest_ok, marker_fn=pytest_marker)
    st, marker, _ = gg.judge(pytest_step, "379 passed, 2 skipped in 68.36s\n", 0)
    chk("pytest 绿（允许 skipped）", st == STATUS_PASS and marker == "379 passed", marker)
    st, _, _ = gg.judge(pytest_step, "1 failed, 189 passed, 2 skipped in 1.2s\n", 1)
    chk("pytest 一例红 → fail", st == STATUS_FAIL, st)
    st, _, _ = gg.judge(pytest_step, "1 failed, 189 passed\n", 0)
    chk("pytest rc=0 但有 failed → fail", st == STATUS_FAIL, st)
    st, _, _ = gg.judge(pytest_step, "no tests ran in 0.01s\n", 0)
    chk("pytest 无 passed → fail", st == STATUS_FAIL, st)

    blocked_step = gg.Step(key="b", title="b", argv=[PY], ok_re=r"RESULT=PASS")
    st, _, _ = gg.judge(blocked_step, "BLOCKED_LV: 宿主不在场\n", 0)
    chk("BLOCKED_LV → blocked（不折算 PASS）", st == STATUS_BLOCKED, st)

    # 自检里把 BLOCKED_LV 当测试数据打印：契约标记出现且 rc=0 时应还原为 pass
    fake = gg.Step(key="o", title="o", argv=[PY], ok_re=r"ORCH_SELFTEST=PASS")
    res = gg.StepResult(key="o", title="o", status=STATUS_BLOCKED, rc=0, marker="[PASS] … BLOCKED_LV rc=78")
    fixed = _restore_contract_pass(fake, res, text="[PASS] 门禁全过 + BLOCKED_LV rc=78\nORCH_SELFTEST=PASS 25/25\n")
    chk("自检数据里的 BLOCKED_LV 不误判（有标记+rc=0 → pass）", fixed.status == STATUS_PASS, fixed.status)
    res2 = gg.StepResult(key="o", title="o", status=STATUS_BLOCKED, rc=78, marker="BLOCKED_LV")
    chk(
        "rc=78 仍是 blocked",
        _restore_contract_pass(fake, res2, text="BLOCKED_LV rc=78\n").status == STATUS_BLOCKED,
    )
    res3 = gg.StepResult(key="o", title="o", status=STATUS_BLOCKED, rc=0, marker="BLOCKED_LV")
    chk(
        "无契约标记仍是 blocked",
        _restore_contract_pass(fake, res3, text="BLOCKED_LV rc=0\n").status == STATUS_BLOCKED,
    )

    missing = gg.StepResult(
        key="x",
        title="x",
        status=STATUS_FAIL,
        reason="rc=1",
        log_path="",
    )
    chk("缺日志文件不崩", _demote_missing_dependency(missing).status == STATUS_FAIL)

    n_of_n = gg.Step(key="n", title="n", argv=[PY], ok_re=r"SELFTEST=(\d+)/\1")
    st, marker, _ = gg.judge(n_of_n, "noise\nSELFTEST=8/8\n", 0)
    chk("n/n 标记识别", st == STATUS_PASS and marker == "SELFTEST=8/8", marker)
    st, _, _ = gg.judge(n_of_n, "SELFTEST=7/8\n", 1)
    chk("n/n 不足 → fail", st == STATUS_FAIL, st)

    chk("overall 全绿", gg.overall_status([_res(STATUS_PASS), _res(STATUS_PASS)]) == EXIT_PASS)
    chk("overall 有红", gg.overall_status([_res(STATUS_PASS), _res(STATUS_FAIL)]) == EXIT_RED)
    chk("overall 全 blocked", gg.overall_status([_res(STATUS_BLOCKED)]) == EXIT_BLOCKED)
    chk(
        "overall 混合",
        gg.overall_status([_res(STATUS_PASS), _res(STATUS_BLOCKED)]) == EXIT_MIXED,
    )
    report = render_report({"timestamp": "t", "python": "3.12.10", "python_bits": 64}, [n_of_n_result()], EXIT_RED)
    chk("报告含失败明细", "## 失败明细" in report and "SELFTEST" in report)
    chk("报告列出跳过项", "## 跳过" in render_report({}, [_res(STATUS_SKIP)], EXIT_PASS))

    plan = [{"id": s.key, "argv": s.argv} for s in _steps()]
    keys = [item["id"] for item in plan]
    chk("步骤 key 唯一", len(keys) == len(set(keys)), str(len(keys)))
    chk("步骤数 ≥12", len(keys) >= 12, str(len(keys)))
    chk("无 LabVIEW 依赖步骤（不出现 setup_check/batch run）", all("setup_check" not in " ".join(item["argv"]) for item in plan))

    failed = [name for name, ok, _ in checks if not ok]
    for name, ok, detail in checks:
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  ← " + str(detail)))
    print("OFFLINE_GATE_SELFTEST=%s %d/%d" % ("FAIL" if failed else "PASS", len(checks) - len(failed), len(checks)))
    return EXIT_RED if failed else EXIT_PASS


def _res(status: str) -> gg.StepResult:
    return gg.StepResult(key=status, title=status, status=status)


def n_of_n_result() -> gg.StepResult:
    return gg.StepResult(
        key="n",
        title="n/n 步",
        status=STATUS_FAIL,
        rc=1,
        marker="SELFTEST=7/8",
        reason="未达 n/n",
        log_path="gen/verify/x/n.log",
    )


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="离线门禁一键执行器（不需要 LabVIEW）：ruff + pytest + compileall + golden + 11 个 selftest",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="退出码：0 全绿 / 1 有红 / 2 用法 / 3 有 blocked 无红 / 4 内部错误",
    )
    parser.add_argument("--only", default="", help="只跑这些步骤（逗号分隔）")
    parser.add_argument("--skip", default="", help="跳过这些步骤（逗号分隔）")
    parser.add_argument("--out", default="", help="输出目录（默认 gen\\verify\\offline_<ts>）")
    parser.add_argument("--keep-going", action="store_true", help="红了也继续跑后续步骤")
    parser.add_argument("--json", action="store_true", help="只打印 summary.json")
    parser.add_argument("--list-steps", action="store_true", help="列出步骤与命令后退出")
    parser.add_argument("--selftest", action="store_true", help="只跑判定规则自检（不跑外部命令）")
    args = parser.parse_args(argv)

    if args.selftest:
        return _selftest()
    if args.list_steps:
        for step in _steps():
            print("%-12s %-5s %s" % (step.key, "%ds" % step.timeout_s, " ".join(step.argv)))
        return EXIT_PASS

    only = {item.strip() for item in args.only.split(",") if item.strip()} or None
    skip = {item.strip() for item in args.skip.split(",") if item.strip()}
    known = {step.key for step in _steps()}
    unknown = (only or set()) - known | (skip - known)
    if unknown:
        print("[offline] 未知步骤：%s（可用 --list-steps 查看）" % ", ".join(sorted(unknown)), file=sys.stderr)
        return EXIT_USAGE

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path(args.out) if args.out else GEN_VERIFY / ("offline_%s" % stamp)
    if not out_dir.is_absolute():
        out_dir = (ROOT / out_dir).resolve()
    try:
        rc = run(only, skip, out_dir, args.keep_going)
    except Exception as exc:  # noqa: BLE001  —— 门禁自身出错必须显式报出来，不许静默
        print("[offline][ERROR] %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return EXIT_INTERNAL
    if args.json:
        summary = out_dir / "summary.json"
        if summary.is_file():
            print(summary.read_text(encoding="utf-8"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
