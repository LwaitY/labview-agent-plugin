"""组件 VI 前面板批量生成（M4-a 离线半程）。

把一个 registry 组件的**全部端子**逐个变成前面板控件：
每个端子跑一次 `tools/fp_newkind_chain.py`（追加类型 → 克隆 donor 控件 → 写回 → 读回），
控件名 = registry 端子名。链路上一次的输出作为下一次的目标 VI。

不做的事（诚实边界，见 D-036 / R12 / E3）：
- **不写连接器**（conPane / cons）：文件级补连接器后仍可能不可被调用（E3 实测 6503/5574）；
- **不接框图**（BD 里没有调用节点，也没有连线）；
- 因此产物是"前面板齐了的候选 VI"，不是可用组件。判据只到"控件按名字/类型/方向存在"。

用法：
  python -X utf8 tools/component_fp.py --id file.write_text --out gen/tmp/comp/fwt
  python -X utf8 tools/component_fp.py --id file.write_text --list-terminal
  python -X utf8 tools/component_fp.py --selftest
退出码：0 = 全部端子成功；1 = 部分成功（PARTIAL）；2 = 用法错误；3 = 前置缺失/全部失败（BLOCKED）。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
PY = sys.executable
CHAIN = REPO / "tools" / "fp_newkind_chain.py"
REGISTRY = REPO / "components" / "registry.json"
GEN_TMP = REPO / "gen" / "tmp"

SCHEMA = "component-fp/1"
EXIT_OK, EXIT_PARTIAL, EXIT_USAGE, EXIT_BLOCKED = 0, 1, 2, 3

# registry 类型词 → vi_ir kind
TYPE_TO_KIND = {
    "Bool": "Boolean",
    "Boolean": "Boolean",
    "I32": "NumInt32",
    "U32": "NumUInt32",
    "U16": "NumUInt16",
    "DBL": "NumFloat64",
    "String": "String",
    "Path": "Path",
    "Error Cluster": "ErrorCluster",
    "Cluster": "Cluster",
    "Timestamp": "Timestamp",
    "VISA Refnum": "Refnum",
    "Refnum": "Refnum",
    "Dbl Array": "Array<NumFloat64>",
}


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_component(component_id: str, registry_path: Path = REGISTRY) -> dict[str, Any]:
    doc = json.loads(registry_path.read_text(encoding="utf-8"))
    for comp in doc.get("components", []):
        if comp.get("id") == component_id:
            return comp
    raise KeyError(component_id)


def terminals_of(comp: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for t in comp.get("terminals", []):
        out.append(
            {
                "name": t["name"],
                "dir": t["dir"],
                "type": t["type"],
                "kind": TYPE_TO_KIND.get(t["type"], t["type"]),
            }
        )
    return out


def unsupported(terms: list[dict[str, Any]], kinds: list[str]) -> list[dict[str, Any]]:
    """哪些端子当前链路造不出来（donor 里没有该 kind 的控件）。"""
    have = set(kinds)
    return [t for t in terms if t["kind"] not in have]


def _safe_label(name: str) -> str:
    """控件名只能是 ASCII（LabVIEW 标签编码 + 生成器 ASCII 纪律）。"""
    keep = [ch for ch in name if 32 <= ord(ch) < 127]
    label = "".join(keep).strip() or "ctrl"
    return label[:60]


def available_kinds(chain, vi_ir) -> list[str]:
    """哪些 kind 在 donor 池里真有控件（与链路同一判定：chain._donor_for_kind）。"""
    out = []
    for kind in sorted(set(TYPE_TO_KIND.values())):
        try:
            if chain._donor_for_kind(vi_ir, kind) is not None:  # noqa: SLF001 - 复用链路口径
                out.append(kind)
        except Exception:  # noqa: BLE001 - 单 kind 探测失败不影响其它
            continue
    return out


def run_chain(chain, kind: str, label: str, target: Path, out_dir: Path, donor: Path | None,
              allow_duplicate: bool = False) -> dict:
    try:
        rep = chain.run(kind, label, target, donor, out_dir, allow_duplicate=allow_duplicate)
    except Exception as exc:  # noqa: BLE001 - 单端子失败要如实记录，不中断整条链
        return {"kind": kind, "label": label, "status": "FAIL", "out_vi": None, "error": str(exc)}
    return {
        "kind": kind,
        "label": label,
        "status": rep.get("status"),
        "out_vi": rep.get("out_vi"),
        "problems": rep.get("problems") or [],
    }


def build(component_id: str, out_dir: Path, target: Path | None = None, donor: str | None = None,
          allow_duplicate: bool = False) -> dict[str, Any]:
    chain = _load("fp_newkind_chain", "fp_newkind_chain.py")
    vi_ir = _load("vi_ir_cfp", "vi_ir.py")
    comp = load_component(component_id)
    terms = terminals_of(comp)
    kinds = available_kinds(chain, vi_ir)
    gaps = unsupported(terms, kinds)
    donor_vi = Path(donor) if donor else chain._donor()  # noqa: SLF001 - 默认 donor 由链路决定

    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "work"
    if work.is_dir():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    if target is None:
        target = REPO / "gen" / "templates" / "skeleton_io.vi"
    cur = out_dir / "start.vi"
    shutil.copyfile(target, cur)

    steps: list[dict[str, Any]] = []
    ok = 0
    for i, t in enumerate(terms, 1):
        if t in gaps:
            steps.append({**t, "status": "UNSUPPORTED_KIND", "rc": None, "verdict": None})
            continue
        label = _safe_label(t["name"])
        step_out = work / f"s{i:02d}_{t['kind'].replace('<', '').replace('>', '')}"
        res = run_chain(chain, t["kind"], label, cur, step_out, donor_vi, allow_duplicate)
        out_vi = res.get("out_vi")
        status = "OK" if (res["status"] == "OK" and out_vi and Path(out_vi).is_file()) else "FAILED"
        if status == "OK":
            cur = Path(out_vi)
            ok += 1
        steps.append({**t, "label": label, "status": status, "problems": res.get("problems") or []})

    final = out_dir / f"{component_id.replace('.', '_')}_fp.vi"
    if cur.is_file():
        shutil.copyfile(cur, final)

    if ok == len(terms):
        verdict = "OK"
    elif ok == 0:
        verdict = "BLOCKED"
    else:
        verdict = "PARTIAL"
    return {
        "schema": SCHEMA,
        "component": component_id,
        "target_template": str(target),
        "out_vi": str(final),
        "terminals": len(terms),
        "ok": ok,
        "unsupported": [t["name"] for t in gaps],
        "steps": steps,
        "verdict": verdict,
    }


def render(report: dict[str, Any]) -> str:
    lines = [
        f"# 组件前面板生成：{report['component']}",
        "",
        f"- 结论：**{report['verdict']}**（{report['ok']}/{report['terminals']} 个端子成功）",
        f"- 目标模板：`{report['target_template']}`",
        f"- 产物：`{report['out_vi']}`",
        "- 边界：**不含连接器、不含框图调用节点**（R12/E3：文件级补连接器仍可能不可调用）",
        "",
        "| # | 端子 | 方向 | 类型 | kind | 结果 |",
        "|---|---|---|---|---|---|",
    ]
    for i, s in enumerate(report["steps"], 1):
        lines.append(f"| {i} | {s['name']} | {s['dir']} | {s['type']} | {s['kind']} | {s['status']} |")
    if report["unsupported"]:
        lines += ["", f"缺 donor 控件的端子：{', '.join(report['unsupported'])}"]
    return "\n".join(lines) + "\n"


def _selftest() -> int:
    checks = 0

    def ok(cond: bool, what: str) -> None:
        nonlocal checks
        if not cond:
            raise AssertionError(f"selftest failed: {what}")
        checks += 1

    comp = load_component("file.write_text")
    terms = terminals_of(comp)
    ok(len(terms) == 5, "file.write_text 有 5 个端子")
    ok(terms[0]["kind"] in ("Boolean", "Path", "String"), "类型映射可用")
    ok(TYPE_TO_KIND["I32"] == "NumInt32", "I32→NumInt32")
    ok(TYPE_TO_KIND["Error Cluster"] == "ErrorCluster", "error 簇映射")
    ok(_safe_label("a b\tc") == "a bc", "标签去掉不可打印字符")
    ok(_safe_label("") == "ctrl", "空名兜底")
    ok(len(_safe_label("x" * 100)) == 60, "标签截断到 60")
    gaps = unsupported([{"name": "t", "dir": "in", "type": "Timestamp", "kind": "Timestamp"}], ["Boolean"])
    ok(len(gaps) == 1, "缺 kind 能被识别")
    ok(unsupported([], ["Boolean"]) == [], "空端子表无缺口")
    r = render(
        {
            "component": "x.y",
            "verdict": "PARTIAL",
            "ok": 1,
            "terminals": 2,
            "target_template": "t.vi",
            "out_vi": "o.vi",
            "unsupported": ["b"],
            "steps": [{"name": "a", "dir": "in", "type": "Bool", "kind": "Boolean", "status": "OK"}],
        }
    )
    ok("PARTIAL" in r and "缺 donor 控件的端子" in r, "render 含结论与缺口")
    print(f"COMPONENT_FP_SELFTEST=PASS {checks}/{checks}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="组件 VI 前面板批量生成（不含连接器/框图）")
    ap.add_argument("--id", help="registry 组件 id，例如 file.write_text")
    ap.add_argument("--out", help="输出目录（默认 gen/tmp/comp/<id>）")
    ap.add_argument("--target", help="起始模板 VI（默认 gen/templates/skeleton_io.vi）")
    ap.add_argument("--donor", help="强制使用某个 donor VI（只在同 kind 控件缺失时用）")
    ap.add_argument("--list-terminal", action="store_true", help="只打印端子表")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--allow-duplicate-type", action="store_true",
                    help="实验（D-052）：同 kind 多控件时允许追加重复类型条目")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not args.id:
        ap.print_usage()
        return EXIT_USAGE
    try:
        comp = load_component(args.id)
    except KeyError:
        print(f"未知组件：{args.id}")
        return EXIT_USAGE

    terms = terminals_of(comp)
    if args.list_terminal:
        for t in terms:
            print(f"{t['dir']:>3}  {t['type']:<14} {t['kind']:<20} {t['name']}")
        return EXIT_OK

    out_dir = Path(args.out) if args.out else GEN_TMP / "comp" / args.id.replace(".", "_")
    target = Path(args.target) if args.target else None
    report = build(args.id, out_dir, target=target, donor=args.donor,
                   allow_duplicate=args.allow_duplicate_type)

    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "REPORT.md").write_text(render(report), encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render(report))
    print(f"COMPONENT_FP={report['verdict']} ok={report['ok']}/{report['terminals']} out={report['out_vi']}")
    return {"OK": EXIT_OK, "PARTIAL": EXIT_PARTIAL}.get(report["verdict"], EXIT_BLOCKED)


if __name__ == "__main__":
    sys.exit(main())
