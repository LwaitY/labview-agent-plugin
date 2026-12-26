"""component_intake.py —— 组件 VI「收货检查」：GUI 刚造好的 VI 能不能进组件库。

为什么需要它：M4-a 的路径是「GUI 造 VI → 登记 → 才能被计划装配」。制造本身必须在
LabVIEW 里做（D-014/D-018），但**造完之后机械核对**完全可以离线：
  * 连接器里到底有几个端子、名字/方向/类型是否与 `components/registry.json` 一致
    （计划是按端子名接线的，名字错一个就装配不上）
  * 这个端子签名有没有 verified 的连接器采样（`components/samples.json`，D-016）
  * 有没有可复现的 golden 指纹（D-010 门禁要求 `golden` 非空且文件存在）

它**绝不宣布 verified**：D-010 要求 L2 MassCompile / L3 测试台证据，只能在 LabVIEW 现场做；
本工具只做 L1 级（离线可复现）检查 + 产出登记材料，并明确打印"还缺什么"。

退出码：0=READY（L1 通过，材料齐）/ 3=BLOCKED / 2=用法错误 / 4=组件 id 不存在

用法：
  python -X utf8 tools\\component_intake.py --id file.write_csv
  python -X utf8 tools\\component_intake.py --id file.write_csv --vi gen\\templates\\sub_add_template.vi --json
  python -X utf8 tools\\component_intake.py --id file.write_csv --apply      # 写 golden 指纹
  python -X utf8 tools\\component_intake.py --selftest
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import samples  # noqa: E402 - tools 不在包里，按需导入
import vi_ir  # noqa: E402

INTAKE_SCHEMA = "component_intake/1"
DEFAULT_REGISTRY = REPO / "components" / "registry.json"
DEFAULT_SAMPLES = REPO / "components" / "samples.json"
GOLDEN_DIR = REPO / "gen" / "verify" / "golden" / "components"
DEFAULT_OUT = REPO / "gen" / "tmp" / "intake"


def golden_root() -> Path:
    """golden 指纹目录；测试用 COMPONENT_INTAKE_GOLDEN_DIR 指向临时目录。"""
    override = os.environ.get("COMPONENT_INTAKE_GOLDEN_DIR")
    return Path(override) if override else GOLDEN_DIR

EXIT_READY, EXIT_USAGE, EXIT_BLOCKED, EXIT_UNKNOWN = 0, 2, 3, 4

SEV_ERROR, SEV_WARN, SEV_INFO = "error", "warn", "info"


# --------------------------------------------------------------------------- #
# 基础
# --------------------------------------------------------------------------- #
def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def find_component(registry: dict[str, Any], cid: str) -> dict[str, Any] | None:
    for entry in registry.get("components") or []:
        if entry.get("id") == cid:
            return entry
    return None


def clean_terminal_name(raw: Any) -> str:
    """端子名口径：HTML 实体与多余空白折叠（与 registry_align.clean_name 一致）。"""
    return " ".join(html.unescape(str(raw)).split())


def canonical_kind(type_name: str) -> str:
    """registry 的类型名 → vi_ir 的规范 kind（走 samples.TYPE_MAP，与 D-017 同一套）。"""
    raw = str(type_name or "").strip()
    return samples.TYPE_MAP.get(raw, raw)


def terminal_kind_is_known(kind: str) -> bool:
    return kind in samples.CANONICAL_KINDS


def expected_terminals(entry: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for term in entry.get("terminals") or []:
        out.append(
            {
                "name": clean_terminal_name(term.get("name") or ""),
                "dir": samples.DIR_MAP.get(str(term.get("dir") or "").strip(), "input"),
                "kind": canonical_kind(term.get("type")),
                "type_raw": term.get("type"),
                "required": bool(term.get("required", False)),
            }
        )
    return out


def vi_terminals(ir: dict[str, Any]) -> list[dict[str, Any]]:
    conn = ir.get("connector") or {}
    out: list[dict[str, Any]] = []
    for term in conn.get("terminals") or []:
        name = clean_terminal_name(term.get("name") or "")
        out.append(
            {
                "name": name,
                "dir": str(term.get("direction") or ""),
                # vi_ir 把错误簇读成 Cluster（type_desc=Cluster{Boolean,...}）；与
                # samples._canon_kind 同一套 error 前缀规则归一，否则所有真 VI 都会
                # 被误报 ERRORCluster/Cluster 不一致（D-031 的同一规则）。
                "kind": canonical_vi_kind(term.get("type"), name),
                "index": term.get("index"),
                "conNum": term.get("conNum"),
            }
        )
    return out


def canonical_vi_kind(raw_type: Any, name: str = "") -> str:
    """VI 端子的原始类型名 → 规范 kind（与 samples._canon_kind 一致）。"""
    raw = str(raw_type or "")
    kind = samples.TYPE_MAP.get(raw, raw)
    if kind == "Cluster" and str(name).lower().startswith("error"):
        return "ErrorCluster"
    return kind


def connector_summary(ir: dict[str, Any]) -> dict[str, Any]:
    conn = ir.get("connector") or {}
    return {
        "pattern": conn.get("pattern"),
        "con_id": conn.get("con_id"),
        "terminal_count": conn.get("terminal_count"),
        "slot_count": conn.get("slot_count"),
    }


# --------------------------------------------------------------------------- #
# 对比（纯函数）
# --------------------------------------------------------------------------- #
def diff_terminals(expected: list[dict[str, Any]], actual: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按**端子名**对齐（计划按名字接线，名字是契约）。返回 issue 列表。"""
    issues: list[dict[str, Any]] = []
    if not actual:
        issues.append(
            {
                "code": "CONNECTOR_EMPTY",
                "severity": SEV_ERROR,
                "detail": "VI 的连接器为空（0 个端子）——GUI 里还没把控件指派到连接器，或文件没保存",
            }
        )
        return issues

    names = [t["name"] for t in actual]
    dup = sorted({n for n in names if names.count(n) > 1})
    for name in dup:
        issues.append(
            {"code": "TERMINAL_NAME_DUPLICATE", "severity": SEV_ERROR, "terminal": name,
             "detail": "连接器上有重名端子"}
        )

    by_name = {t["name"]: t for t in actual}
    for exp in expected:
        got = by_name.get(exp["name"])
        if got is None:
            issues.append(
                {"code": "TERMINAL_MISSING", "severity": SEV_ERROR, "terminal": exp["name"],
                 "detail": "registry 要求端子 %r（%s/%s），连接器上找不到" % (exp["name"], exp["dir"], exp["kind"])}
            )
            continue
        if got["dir"] != exp["dir"]:
            issues.append(
                {"code": "DIRECTION_MISMATCH", "severity": SEV_ERROR, "terminal": exp["name"],
                 "detail": "方向不一致：registry=%s，VI=%s" % (exp["dir"], got["dir"])}
            )
        if got["kind"] != exp["kind"]:
            issues.append(
                {"code": "KIND_MISMATCH", "severity": SEV_ERROR, "terminal": exp["name"],
                 "detail": "类型不一致：registry=%s（%s），VI=%s" % (exp["kind"], exp.get("type_raw"), got["kind"])}
            )
        if got["kind"] and not terminal_kind_is_known(got["kind"]):
            issues.append(
                {"code": "UNKNOWN_KIND", "severity": SEV_WARN, "terminal": exp["name"],
                 "detail": "VI 端子的 kind=%r 不在规范 kind 集合里（vi_ir 未能解析？）" % got["kind"]}
            )

    expected_names = {e["name"] for e in expected}
    for name in names:
        if name not in expected_names:
            issues.append(
                {"code": "TERMINAL_EXTRA", "severity": SEV_ERROR, "terminal": name,
                 "detail": "VI 上多出连接器端子 %r —— 契约外的端子会让计划接线与实测不一致" % name}
            )
    return issues


def sample_report(samples_doc: dict[str, Any] | None, entry: dict[str, Any]) -> dict[str, Any]:
    if not samples_doc:
        return {
            "available": False,
            "status": "no_doc",
            "verified": [],
            "expected_signature": samples.component_signature(entry),
            "suggested_controls": [],
        }
    info = samples.lookup(samples_doc, entry)
    return {
        "available": True,
        "status": info.get("status"),
        "expected_signature": info.get("expected_signature"),
        "verified": info.get("verified") or [],
        "gate_hint": info.get("gate_hint"),
        "diff": info.get("diff") or [],
        "suggested_controls": info.get("suggested_controls") or [],
    }


def fingerprint(ir: dict[str, Any], *, canonical: bool = True) -> dict[str, Any]:
    """组件 VI 的语义指纹：连接器 + 端子表 + 前面板控件名 + 子VI 调用名（不含 uid）。"""
    conn = connector_summary(ir)
    terms = [
        {"name": t["name"], "dir": t["dir"], "kind": t["kind"], "conNum": t.get("conNum")}
        for t in vi_terminals(ir)
    ]
    controls = sorted(str(c.get("name") or "") for c in ir.get("controls") or [])
    call_sites = sorted(str(c.get("name") or c.get("vi_name") or "") for c in ir.get("call_sites") or [])
    body = {
        "connector": conn,
        "terminals": terms,
        "controls": controls,
        "call_sites": call_sites,
    }
    text = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if canonical:
        body["sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return body


# --------------------------------------------------------------------------- #
# 收货判定
# --------------------------------------------------------------------------- #
def intake(
    cid: str,
    *,
    vi_path: Path | None = None,
    registry_path: Path = DEFAULT_REGISTRY,
    samples_path: Path = DEFAULT_SAMPLES,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema": INTAKE_SCHEMA,
        "component": cid,
        "verdict": "BLOCKED",
        "issues": [],
        "checks": {},
        "fingerprint": None,
        "next_steps": [],
        "registry_patch": None,
    }
    issues: list[dict[str, Any]] = report["issues"]

    registry = load_json(registry_path) if registry_path.is_file() else {"components": []}
    entry = find_component(registry, cid)
    if entry is None:
        report["verdict"] = "UNKNOWN_COMPONENT"
        report["next_steps"] = ["先加进 components/registry.json（见 docs\\COMPONENTS_SPEC.md）"]
        return report

    samples_doc: dict[str, Any] | None = None
    if samples_path.is_file():
        try:
            samples_doc = load_json(samples_path)
        except ValueError:
            samples_doc = None

    target = vi_path or (REPO / str(entry.get("vi_path") or ""))
    report["vi"] = target.as_posix()
    report["registry_vi_path"] = entry.get("vi_path")
    report["expected_terminals"] = expected_terminals(entry)
    report["checks"]["vi_exists"] = target.is_file()

    if not target.is_file():
        issues.append(
            {"code": "VI_MISSING", "severity": SEV_ERROR,
             "detail": "找不到 VI：%s（GUI 里造好后放到 registry 的 vi_path）" % target}
        )
        report["next_steps"] = [
            "按 `python -X utf8 tools\\workorder.py --id %s` 的工单在 GUI 里造 VI" % cid,
            "造完保存到 `%s`，再重跑本命令" % (entry.get("vi_path") or "components/vi/..."),
        ]
        return report

    try:
        ir = vi_ir.analyze(str(target))
    except Exception as exc:  # noqa: BLE001 - 解析失败要给可读诊断而不是栈
        issues.append({"code": "VI_UNREADABLE", "severity": SEV_ERROR, "detail": "%s: %s" % (type(exc).__name__, exc)})
        report["next_steps"] = ["VI 可能不是合法 LabVIEW 文件，或版本不受支持（vi_ir 只读 20xx 格式）"]
        return report

    conn = connector_summary(ir)
    report["connector"] = conn
    actual = vi_terminals(ir)
    report["actual_terminals"] = actual
    report["checks"]["terminal_count"] = conn.get("terminal_count")
    report["checks"]["pattern"] = conn.get("pattern")
    report["checks"]["con_id"] = conn.get("con_id")

    term_issues = diff_terminals(report["expected_terminals"], actual)
    issues.extend(term_issues)
    report["checks"]["connector_ok"] = not any(i["severity"] == SEV_ERROR for i in term_issues)

    sample_info = sample_report(samples_doc, entry)
    report["sample"] = sample_info
    report["suggested_controls"] = sample_info.get("suggested_controls") or []
    report["checks"]["sample_ok"] = bool(sample_info.get("verified"))
    if not sample_info.get("verified"):
        issues.append(
            {
                "code": "SAMPLE_MISSING",
                "severity": SEV_ERROR,
                "detail": "该端子签名没有 verified 的连接器采样（%s）——comp_fab 造件与 D-010 门禁都会被拦"
                          % sample_info.get("expected_signature"),
            }
        )

    report["checks"]["golden_ok"] = False
    fp = fingerprint(ir)
    report["fingerprint"] = fp
    golden_dir = golden_root()
    report["fingerprint_path"] = (golden_dir / ("%s.json" % cid)).as_posix()
    report["checks"]["golden_ok"] = (golden_dir / ("%s.json" % cid)).is_file()
    if not report["checks"]["golden_ok"]:
        issues.append(
            {"code": "GOLDEN_MISSING", "severity": SEV_ERROR,
             "detail": "还没有 golden 指纹（D-010 门禁要求 golden 非空）：加 `--apply` 生成"}
        )

    errors = [i for i in issues if i["severity"] == SEV_ERROR]
    report["verdict"] = "READY" if not errors else "BLOCKED"
    report["next_steps"] = next_steps(cid, entry, report)
    report["registry_patch"] = build_patch(cid, entry, report, sample_info)
    return report


def build_patch(cid: str, entry: dict[str, Any], report: dict[str, Any], sample_info: dict[str, Any]) -> dict[str, Any]:
    """登记材料（不是自动改 registry）：把"事实字段"整理成可直接抄的 JSON + samples 命令。"""
    terms = report.get("actual_terminals") or []
    conn = report.get("connector") or {}
    term_ok = [
        {
            "name": t["name"],
            "dir": "in" if t["dir"] == "input" else "out",
            "kind": t["kind"],
            "conNum": t.get("conNum"),
        }
        for t in terms
    ]
    verified = sample_info.get("verified") or []
    sig = (verified[0]["signature"] if verified else sample_info.get("expected_signature"))
    from registry_patch import golden_rel_for, terminal_signature  # noqa: PLC0415  （避免顶层循环依赖）

    golden_rel = golden_rel_for(cid)
    golden_path = golden_root() / ("%s.json" % cid)
    if golden_path.is_file():
        # 与 golden_root() 保持一致：默认是 gen/verify/golden/components/<cid>.json，
        # 测试把 COMPONENT_INTAKE_GOLDEN_DIR 指到临时目录时，patch 记录实际相对路径。
        try:
            golden_rel = golden_path.resolve().relative_to(REPO).as_posix()
        except ValueError:
            golden_rel = golden_path.as_posix()
    return {
        "id": cid,
        "vi_path": entry.get("vi_path"),
        "actual_terminals": term_ok,
        "terminal_signature": terminal_signature(term_ok, kind_key="kind"),
        "connector": {"pattern": conn.get("pattern"), "con_id": conn.get("con_id"),
                      "terminal_count": conn.get("terminal_count")},
        "connector_sample": {"signature": sig,
                            "pattern": conn.get("pattern"),
                            "con_id": conn.get("con_id"),
                            "verified": bool(verified)},
        "golden_rel": golden_rel,
        "golden_exists": golden_path.is_file(),
        "verified": False,
        "samples_cmd": "python -X utf8 tools\\samples.py add --component %s --sample-vi %s --pattern %s --con-id %s"
                       % (cid, entry.get("vi_path"), conn.get("pattern"), conn.get("con_id")),
        "apply_cmd": "python -X utf8 tools\\registry_patch.py apply --patch <本目录>\\REGISTRY_PATCH.json",
        "registry_note": "本工具不改 registry；golden 用 registry_patch.py 安全写回，verified 只能由 L2/L3 证据置 true（D-010）",
    }


def next_steps(cid: str, entry: dict[str, Any], report: dict[str, Any]) -> list[str]:
    codes = {i["code"] for i in report["issues"]}
    steps: list[str] = []
    if "VI_MISSING" in codes:
        steps.append("按工单在 GUI 里造 VI：`python -X utf8 tools\\workorder.py --id %s`" % cid)
    if "CONNECTOR_EMPTY" in codes:
        steps.append("GUI 里把控件/指示器指派到连接器（右键控件 → 连接器窗格对应格），保存后重跑")
    if codes & {"TERMINAL_MISSING", "TERMINAL_EXTRA", "DIRECTION_MISMATCH", "KIND_MISMATCH", "TERMINAL_NAME_DUPLICATE"}:
        steps.append("端子表与 registry 不一致：改 VI 的控件名/方向/类型（名字即契约），或按契约变更流程同步 "
                     "`components\\registry.json` 与 `docs\\G2_SAMPLING_WORKSHEET_zh.md`")
    if "SAMPLE_MISSING" in codes:
        steps.append("采连接器样本并登记（D-016）：`python -X utf8 tools\\samples.py add --component %s --sample-vi <采样 VI> "
                     "--pattern <0xNN> --con-id <NNNN>`" % cid)
    if "GOLDEN_MISSING" in codes:
        steps.append("生成 golden 指纹：`python -X utf8 tools\\component_intake.py --id %s --apply`" % cid)
    if (REPO / ("gen/verify/golden/components/%s.json" % cid)).is_file():
        steps.append(
            "把 golden 写回 registry（只写 golden，绝不写 verified）："
            "`python -X utf8 tools\\registry_patch.py apply --patch gen\\tmp\\intake\\%s\\REGISTRY_PATCH.json`"
            % cid
        )
    steps.append("L1 过后仍需真机 L2 MassCompile / L3 测试台证据才能把 registry 的 verified 置 true（D-010）")
    if report["verdict"] == "READY":
        steps = ["L1 收货通过：材料齐，可按 `docs\\COMPONENT_AUTHORING_SOP.md` 做 L2/L3 并在真机日置 verified",
                 "把本报告与 `registry_patch` 一起贴回，供 Lead 复核后 commit"]
    return steps


# --------------------------------------------------------------------------- #
# 渲染
# --------------------------------------------------------------------------- #
def render(report: dict[str, Any]) -> str:
    lines = [
        "# 组件收货检查（自动生成，请勿手改）",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        "| 判定 | **%s** |" % report["verdict"],
        "| 组件 | `%s` |" % report["component"],
        "| VI | `%s` |" % report.get("vi"),
        "| registry vi_path | `%s` |" % report.get("registry_vi_path"),
        "| 连接器 | pattern=`%s` conId=`%s` 端子数=`%s` |"
        % (
            (report.get("connector") or {}).get("pattern"),
            (report.get("connector") or {}).get("con_id"),
            (report.get("connector") or {}).get("terminal_count"),
        ),
        "| 采样 | %s |" % (
            "verified" if report["checks"].get("sample_ok") else "缺 verified 连接器采样"
        ),
        "| golden | %s |" % ("已存在" if report["checks"].get("golden_ok") else "缺"),
        "",
    ]
    if report.get("expected_terminals"):
        lines += ["## 端子对照", "", "| 端子 | registry | VI 实测 |", "| --- | --- | --- |"]
        actual = {t["name"]: t for t in report.get("actual_terminals") or []}
        for exp in report["expected_terminals"]:
            got = actual.get(exp["name"])
            lines.append(
                "| `%s` | %s / %s | %s |"
                % (
                    exp["name"],
                    exp["dir"],
                    exp["kind"],
                    ("%s / %s" % (got["dir"], got["kind"])) if got else "**缺失**",
                )
            )
        lines.append("")
    if report["issues"]:
        lines += ["## 问题", ""]
        for issue in report["issues"]:
            lines.append("- `[%s] %s` %s" % (issue["severity"], issue["code"], issue.get("detail") or ""))
        lines.append("")
    if report.get("suggested_controls"):
        lines += ["## 前面板控件对照表（GUI 造 VI 时按这个摆控件并命名）", "",
                  "| 端子 | 方向 | 类型 | 应建的 LabVIEW 控件 |", "| --- | --- | --- | --- |"]
        for item in report["suggested_controls"]:
            lines.append(
                "| `%s` | %s | %s | %s |"
                % (item.get("terminal"), item.get("dir"), item.get("type"), item.get("lv_control"))
            )
        lines.append("")
    if report.get("next_steps"):
        lines += ["## 下一步", ""]
        lines += ["%d. %s" % (i + 1, s) for i, s in enumerate(report["next_steps"])]
        lines.append("")
    lines += [
        "---",
        "",
        "末行标记：`INTAKE=%s`" % report["verdict"],
    ]
    return "\n".join(lines) + "\n"


def write_outputs(report: dict[str, Any], out_dir: Path, *, apply_golden: bool) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    json_path = out_dir / "intake.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    written.append(json_path)
    md_path = out_dir / "INTAKE.md"
    md_path.write_text(render(report), encoding="utf-8", newline="\n")
    written.append(md_path)
    if report.get("registry_patch"):
        patch_path = out_dir / "REGISTRY_PATCH.json"
        patch_path.write_text(
            json.dumps(report["registry_patch"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        written.append(patch_path)
    if apply_golden and report.get("fingerprint"):
        golden_dir = golden_root()
        golden_dir.mkdir(parents=True, exist_ok=True)
        golden_path = golden_dir / ("%s.json" % report["component"])
        payload = {
            "schema": "component-golden/1",
            "component": report["component"],
            "vi": report.get("vi"),
            "fingerprint": report["fingerprint"],
            "note": "L1 语义指纹（连接器+端子表+控件名+子VI调用名）；由 tools/component_intake.py --apply 生成",
        }
        golden_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        report["checks"]["golden_ok"] = True
        written.append(golden_path)
    return written


# --------------------------------------------------------------------------- #
# 自检
# --------------------------------------------------------------------------- #
def selftest() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, ok: bool) -> None:
        checks.append((name, ok))

    # 1) 类型映射与方向映射
    check("I32→NumInt32", canonical_kind("I32") == "NumInt32")
    check("Error Cluster→ErrorCluster", canonical_kind("Error Cluster") == "ErrorCluster")
    check("规范 kind 直接透传", canonical_kind("NumFloat64") == "NumFloat64")
    check("DIR_MAP in→input", samples.DIR_MAP["in"] == "input")

    # 2) 端子对比：完全一致
    exp = [
        {"name": "a", "dir": "input", "kind": "NumFloat64"},
        {"name": "b", "dir": "input", "kind": "NumFloat64"},
        {"name": "out", "dir": "output", "kind": "NumFloat64"},
    ]
    act = [
        {"name": "a", "dir": "input", "kind": "NumFloat64", "conNum": 1},
        {"name": "b", "dir": "input", "kind": "NumFloat64", "conNum": 2},
        {"name": "out", "dir": "output", "kind": "NumFloat64", "conNum": 0},
    ]
    check("一致 → 无 issue", diff_terminals(exp, act) == [])

    # 3) 空连接器
    empty = diff_terminals(exp, [])
    check("空连接器 → CONNECTOR_EMPTY", [i["code"] for i in empty] == ["CONNECTOR_EMPTY"])

    # 4) 名字/方向/类型/多余/重名
    codes = {i["code"] for i in diff_terminals(exp, [{"name": "a", "dir": "input", "kind": "NumFloat64"}])}
    check("缺端子 → TERMINAL_MISSING", codes == {"TERMINAL_MISSING"})
    codes = {i["code"] for i in diff_terminals(exp, [
        {"name": "a", "dir": "output", "kind": "NumFloat64"},
        {"name": "b", "dir": "input", "kind": "NumFloat64"},
        {"name": "out", "dir": "output", "kind": "NumFloat64"},
    ])}
    check("方向错 → DIRECTION_MISMATCH", codes == {"DIRECTION_MISMATCH"})
    codes = {i["code"] for i in diff_terminals(exp, [
        {"name": "a", "dir": "input", "kind": "String"},
        {"name": "b", "dir": "input", "kind": "NumFloat64"},
        {"name": "out", "dir": "output", "kind": "NumFloat64"},
    ])}
    check("类型错 → KIND_MISMATCH", codes == {"KIND_MISMATCH"})
    codes = {i["code"] for i in diff_terminals(exp, act + [{"name": "x", "dir": "input", "kind": "NumFloat64"}])}
    check("多余端子 → TERMINAL_EXTRA", codes == {"TERMINAL_EXTRA"})
    codes = {i["code"] for i in diff_terminals(exp, [
        {"name": "a", "dir": "input", "kind": "NumFloat64"},
        {"name": "a", "dir": "input", "kind": "NumFloat64"},
        {"name": "b", "dir": "input", "kind": "NumFloat64"},
        {"name": "out", "dir": "output", "kind": "NumFloat64"},
    ])}
    check("重名 → TERMINAL_NAME_DUPLICATE", "TERMINAL_NAME_DUPLICATE" in codes)

    # 5) 真实模板：sub_add_template 有 3 个端子，指纹稳定
    tmpl = REPO / "gen" / "templates" / "sub_add_template.vi"
    if tmpl.is_file():
        ir = vi_ir.analyze(str(tmpl))
        terms = vi_terminals(ir)
        check("模板端子数 3", len(terms) == 3)
        fp1 = fingerprint(ir)
        fp2 = fingerprint(vi_ir.analyze(str(tmpl)))
        check("指纹稳定", fp1["sha256"] == fp2["sha256"])
        exp2 = [{"name": t["name"], "dir": t["dir"], "kind": t["kind"]} for t in terms]
        check("模板自对比无 issue", diff_terminals(exp2, terms) == [])
    else:
        check("模板不存在（跳过）", True)

    # 6) 空连接器模板
    flat = REPO / "gen" / "templates" / "file_read_template.vi"
    if flat.is_file():
        ir = vi_ir.analyze(str(flat))
        check("file_read_template 连接器为空", vi_terminals(ir) == [])

    # 7) 未知组件
    rep = intake("no.such.component", registry_path=DEFAULT_REGISTRY)
    check("未知组件 → UNKNOWN_COMPONENT", rep["verdict"] == "UNKNOWN_COMPONENT")

    passed = sum(1 for _, ok in checks if ok)
    for name, ok in checks:
        print("[%s] %s" % ("PASS" if ok else "FAIL", name))
    print("COMPONENT_INTAKE_SELFTEST=%s %d/%d" % ("PASS" if passed == len(checks) else "FAIL", passed, len(checks)))
    return 0 if passed == len(checks) else 1


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="组件 VI 收货检查（L1 离线；不宣布 verified）")
    parser.add_argument("--id", help="组件 id（components/registry.json 里的 id）")
    parser.add_argument("--vi", help="VI 路径（默认取 registry 的 vi_path）")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="registry 路径")
    parser.add_argument("--samples", default=str(DEFAULT_SAMPLES), help="连接器采样表路径")
    parser.add_argument("--out", help="报告输出目录（默认 gen/tmp/intake/<id>）")
    parser.add_argument("--apply", action="store_true", help="生成 golden 指纹（写 gen/verify/golden/components/<id>.json）")
    parser.add_argument("--json", action="store_true", help="stdout 只打 JSON")
    parser.add_argument("--quiet", action="store_true", help="不打印人读报告")
    parser.add_argument("--selftest", action="store_true", help="纯离线自检")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    if not args.id:
        print("[intake] 需要 --id（或用 --selftest）", file=sys.stderr)
        return EXIT_USAGE

    report = intake(
        args.id,
        vi_path=Path(args.vi) if args.vi else None,
        registry_path=Path(args.registry),
        samples_path=Path(args.samples),
    )
    out_dir = Path(args.out) if args.out else DEFAULT_OUT / args.id
    written = write_outputs(report, out_dir, apply_golden=args.apply)
    if args.apply and report["checks"].get("golden_ok"):
        # 有了 golden 之后重算一次判定（GOLDEN_MISSING 已解除）
        report = intake(
            args.id,
            vi_path=Path(args.vi) if args.vi else None,
            registry_path=Path(args.registry),
            samples_path=Path(args.samples),
        )
        written = write_outputs(report, out_dir, apply_golden=False)

    if args.json:
        payload = dict(report)
        payload["artifacts"] = [p.as_posix() for p in written]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        print("INTAKE=%s" % report["verdict"], file=sys.stderr)
    elif not args.quiet:
        print(render(report))
        print("[intake] 产物：" + "、".join(p.as_posix() for p in written))
        print("INTAKE=%s" % report["verdict"])

    if report["verdict"] == "READY":
        return EXIT_READY
    if report["verdict"] == "UNKNOWN_COMPONENT":
        return EXIT_UNKNOWN
    return EXIT_BLOCKED


if __name__ == "__main__":
    raise SystemExit(main())
