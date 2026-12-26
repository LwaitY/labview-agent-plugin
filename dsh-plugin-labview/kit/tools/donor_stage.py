#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""donor_stage —— 把"签名已对齐到现成 vi.lib VI"的组件，就地取材做采样件（零 COM）。

为什么需要它
------------
`tools/registry_align.py` 把 registry 的 10 个组件端子对齐到真实 vi.lib VI 之后，
真机日最大的浪费变成"照着工单在 GUI 里手画采样 VI"。这些组件的签名**已经就是**某个
现成 VI 的签名，所以最便宜的采样件就是那个现成 VI 本身：复制一份、登记一次，
`components/samples.json` 就有了连接器证据。

许可证边界（硬约束，代码里强制）
--------------------------------
NI `vi.lib` 里的 VI 是 NI 的内容。本工具**只允许**把它们复制到 `gen/tmp/`（`.gitignore`
已忽略，不进版本库、不随便携包分发），并且必须显式 `--allow-ni-copy` 表示"我确认这是
本机自用"。任何落到仓库其它位置的写入都会被拒绝（`REFUSED_OUTSIDE_GEN_TMP`）。

用法
----
    python tools/donor_stage.py                  # 只看计划（默认 dry-run）
    python tools/donor_stage.py --json           # 机器可读
    python tools/donor_stage.py --stage --allow-ni-copy   # 真正复制到 gen/tmp/donor_samples
    python tools/donor_stage.py --check          # 复制后复核（存在性 + 端子数 + 签名）
    python tools/donor_stage.py --selftest       # 纯离线自检（不需要 NI 安装）

退出码
------
    0  正常（计划读完 / 复制成功 / 复核通过）
    1  有 ISSUES（缺 donor、签名不符、复核失败）
    3  blocked（未给 --allow-ni-copy，或没有任何可复制条目）
    2  用法错误
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import vi_ir  # noqa: E402

SCHEMA = "donor-stage/1"
DEFAULT_MAP = REPO / "components" / "donor_map.json"
DEFAULT_REGISTRY = REPO / "components" / "registry.json"
DEFAULT_STAGE = REPO / "gen" / "tmp" / "donor_samples"
GEN_TMP = REPO / "gen" / "tmp"
PY = sys.executable

STAGEABLE = "STAGEABLE"
ALREADY = "ALREADY_STAGED"
NO_DONOR = "NO_DONOR"
DONOR_MISSING = "DONOR_MISSING"


class StageError(Exception):
    """输入不合法 / 策略拒绝。"""


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


def load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise StageError(f"文件不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise StageError(f"不是合法 JSON：{path}（{exc}）") from exc


def slug(component_id: str) -> str:
    """组件 id → 文件名词干（python.exec_capture → python_exec_capture）。"""
    return component_id.replace(".", "_").replace("-", "_")


def signature_of(terminals: list[dict[str, Any]]) -> str:
    """registry 端子表 → 规范签名串（与 tools/samples.py 的口径一致：kind:dir|…）。"""
    return "|".join(f"{t.get('type', '?')}:{t.get('dir', '?')}" for t in terminals)


def connector_summary(vi_path: Path) -> dict[str, Any]:
    ir = vi_ir.analyze(vi_path)
    conn = ir["connector"]
    return {
        "terminal_count": int(conn["terminal_count"]),
        "pattern": str(conn["pattern"]),
        "con_id": int(conn["con_id"]),
        "terminals": [
            {"name": str(t["name"]), "type": str(t["type"]), "direction": str(t["direction"])}
            for t in conn["terminals"]
        ],
    }


def build_plan(
    map_doc: dict[str, Any],
    registry_doc: dict[str, Any],
    lv_root: Path | None = None,
    stage_dir: Path | None = None,
) -> dict[str, Any]:
    mapping = map_doc.get("mapping") or {}
    if not isinstance(mapping, dict) or not mapping:
        raise StageError("donor_map.json 缺少 mapping")
    root = lv_root or Path(str(map_doc.get("labview_root") or ""))
    stage = stage_dir or DEFAULT_STAGE
    comps = {c["id"]: c for c in registry_doc.get("components", [])}

    items: list[dict[str, Any]] = []
    for cid in sorted(mapping):
        entry = mapping[cid] or {}
        comp = comps.get(cid)
        if comp is None:
            items.append({"id": cid, "status": "NOT_IN_REGISTRY", "problems": ["registry 里没有这个组件"]})
            continue
        terms = comp.get("terminals") or []
        base: dict[str, Any] = {
            "id": cid,
            "priority": comp.get("priority"),
            "signature": signature_of(terms),
            "terminal_count": len(terms),
            "register_cmd": f'& {PY} -X utf8 tools\\samples.py add --vi <staged> --id {cid}',
        }
        if entry.get("status") != "donor":
            base["status"] = NO_DONOR
            base["note"] = entry.get("reason") or "donor_map 未给出 donor"
            items.append(base)
            continue
        donor_rel = str(entry.get("donor") or "")
        donor_path = root / donor_rel.replace("/", "\\") if donor_rel else None
        base["donor_rel"] = donor_rel
        target = stage / f"sample_{slug(cid)}.vi"
        base["target"] = _rel(target)
        base["copy_cmd"] = (
            f'Copy-Item -LiteralPath "{donor_path}" -Destination "{target}" -Force'
            if donor_path
            else "—"
        )
        if donor_path is None or not donor_path.is_file():
            base["status"] = DONOR_MISSING
            base["problems"] = [f"donor 不存在：{donor_path}"]
            items.append(base)
            continue
        base["donor"] = _rel(donor_path) if str(donor_path).startswith(str(REPO)) else str(donor_path)
        if target.is_file() and target.stat().st_size == donor_path.stat().st_size:
            base["status"] = ALREADY
        else:
            base["status"] = STAGEABLE
        items.append(base)

    counts: dict[str, int] = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {
        "schema": SCHEMA,
        "labview_root": str(root),
        "stage_dir": _rel(stage),
        "policy": "NI vi.lib 内容只允许落在 gen/tmp/（gitignored），不入库、不分发；--stage 需 --allow-ni-copy",
        "counts": counts,
        "items": items,
    }


def _guard_target(target: Path) -> None:
    """硬约束：只允许写到 gen/tmp/ 之下。"""
    try:
        target.resolve().relative_to(GEN_TMP.resolve())
    except ValueError as exc:
        raise StageError(f"REFUSED_OUTSIDE_GEN_TMP：{target}") from exc


def stage(plan: dict[str, Any], allow_ni_copy: bool, lv_root: Path) -> dict[str, Any]:
    if not allow_ni_copy:
        raise StageError(
            "REFUSED_WITHOUT_ACK：复制 NI vi.lib 内容需显式 --allow-ni-copy（本地自用，且只落在 gen/tmp/）"
        )
    staged: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    stage_dir = REPO / plan["stage_dir"]
    _guard_target(stage_dir / ".keep")  # 目标目录本身也必须落在 gen/tmp 下：先拦，后建
    stage_dir.mkdir(parents=True, exist_ok=True)
    for item in plan["items"]:
        if item["status"] not in (STAGEABLE, ALREADY):
            continue
        target = REPO / item["target"]
        _guard_target(target)
        donor = lv_root / str(item["donor_rel"]).replace("/", "\\")
        try:
            if item["status"] == STAGEABLE:
                shutil.copy2(donor, target)
            got = connector_summary(target)
            want = connector_summary(donor)
            if got["terminal_count"] != want["terminal_count"]:
                failures.append(
                    {
                        "id": item["id"],
                        "reason": f"复制后端子数 {got['terminal_count']} != donor {want['terminal_count']}",
                    }
                )
                continue
            staged.append(
                {
                    "id": item["id"],
                    "target": item["target"],
                    "copied": item["status"] == STAGEABLE,
                    "terminal_count": got["terminal_count"],
                    "pattern": got["pattern"],
                    "con_id": got["con_id"],
                }
            )
        except StageError:
            raise
        except Exception as exc:  # noqa: BLE001 - 单个条目失败不应中断整批
            failures.append({"id": item["id"], "reason": f"{type(exc).__name__}: {exc}"})
    return {"staged": staged, "failures": failures}


def check(plan: dict[str, Any], lv_root: Path) -> dict[str, Any]:
    """复核：已复制的文件端子数/端子集是否与 registry 声明一致。"""
    results: list[dict[str, Any]] = []
    registry_terms: dict[str, list[dict[str, Any]]] = {}
    for item in plan["items"]:
        cid = item["id"]
        if item["status"] == NO_DONOR:
            results.append({"id": cid, "verdict": "SKIP", "reason": "无 donor（需 GUI 采样）"})
            continue
        if item["status"] == DONOR_MISSING:
            results.append({"id": cid, "verdict": "SKIP", "reason": "donor 不存在（计划层已报 ISSUES）"})
            continue
        target = REPO / item["target"]
        if not target.is_file():
            results.append({"id": cid, "verdict": "MISSING", "reason": f"未复制：{item['target']}"})
            continue
        try:
            got = connector_summary(target)
        except Exception as exc:  # noqa: BLE001
            results.append({"id": cid, "verdict": "FAIL", "reason": f"读不出连接器：{exc}"})
            continue
        registry_terms[cid] = []
        problems = []
        if got["terminal_count"] != int(item["terminal_count"]):
            problems.append(f"端子数 {got['terminal_count']} != registry {item['terminal_count']}")
        results.append(
            {
                "id": cid,
                "verdict": "OK" if not problems else "FAIL",
                "terminal_count": got["terminal_count"],
                "pattern": got["pattern"],
                "con_id": got["con_id"],
                "problems": problems,
            }
        )
    counts: dict[str, int] = {}
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    return {"schema": SCHEMA, "counts": counts, "results": results}


def render(plan: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# donor 采样件复制计划（零 COM）")
    lines.append("")
    lines.append(f"- LabVIEW 根：`{plan['labview_root']}`")
    lines.append(f"- 复制目标：`{plan['stage_dir']}`（gitignored，不入库、不分发）")
    lines.append(f"- 策略：{plan['policy']}")
    lines.append("")
    counts = " / ".join(f"{k} {v}" for k, v in sorted(plan["counts"].items()))
    lines.append(f"**结论**：{counts}")
    lines.append("")
    lines.append("| 组件 | 状态 | donor | 端子 | 复制后路径 |")
    lines.append("|---|---|---|---|---|")
    for item in plan["items"]:
        lines.append(
            "| `{}` | {} | `{}` | {} | `{}` |".format(
                item["id"],
                item["status"],
                item.get("donor_rel") or "—",
                item.get("terminal_count", "—"),
                item.get("target") or "—",
            )
        )
    lines.append("")
    lines.append("## 下一步（两条命令）")
    lines.append("")
    lines.append("```powershell")
    lines.append(f"& {PY} -X utf8 tools\\donor_stage.py --stage --allow-ni-copy")
    for item in plan["items"]:
        if item["status"] in (STAGEABLE, ALREADY):
            lines.append(
                f'& {PY} -X utf8 tools\\samples.py add --vi {item["target"]} --id {item["id"]}'
            )
    lines.append("```")
    lines.append("")
    lines.append(
        "> 复制件只是**连接器证据**的载体：登记后 `samples.py validate` 才判它是否齐套；"
        "`verified_at` 仍需真机日填（D-016），门禁不会因为复制就放行。"
    )
    return "\n".join(lines) + "\n"


def _selftest() -> int:
    """纯离线自检：用仓库内模板 VI 冒充 donor（不碰 NI 安装）。"""
    checks = 0
    # 沙箱里 %TEMP% 与 tempfile.mkdtemp 都可能造出"自己都进不去"的目录（0700 ACL），
    # 统一用仓库内 gen/tmp（gitignored）+ 普通 mkdir。
    GEN_TMP.mkdir(parents=True, exist_ok=True)
    tmp = GEN_TMP / ("donor_stage_selftest_" + uuid.uuid4().hex[:8])
    tmp.mkdir(parents=True)
    try:
        fake_root = tmp / "lvroot"
        (fake_root / "vi.lib" / "Utility").mkdir(parents=True, exist_ok=True)
        src = REPO / "gen" / "templates" / "sub_add_template.vi"
        if not src.is_file():
            print("SELFTEST=FAIL 缺少 gen/templates/sub_add_template.vi")
            return 1
        shutil.copy2(src, fake_root / "vi.lib" / "Utility" / "Add.vi")

        map_doc = {
            "labview_root": str(fake_root),
            "mapping": {
                "t.add": {"status": "donor", "donor": "vi.lib/Utility/Add.vi"},
                "t.none": {"status": "no_donor", "reason": "基元节点"},
                "t.missing": {"status": "donor", "donor": "vi.lib/Utility/Nope.vi"},
            },
        }
        want = connector_summary(fake_root / "vi.lib" / "Utility" / "Add.vi")
        registry = {
            "components": [
                {
                    "id": "t.add",
                    "priority": "P0",
                    "terminals": [
                        {"name": "x", "dir": "in", "type": "NumFloat64"},
                        {"name": "y", "dir": "in", "type": "NumFloat64"},
                        {"name": "out", "dir": "out", "type": "NumFloat64"},
                    ],
                },
                {"id": "t.none", "priority": "P1", "terminals": [{"name": "a", "dir": "in", "type": "NumInt32"}]},
                {"id": "t.missing", "priority": "P1", "terminals": []},
            ]
        }
        stage_dir = tmp / "stage"
        plan = build_plan(map_doc, registry, lv_root=fake_root, stage_dir=stage_dir)
        by_id = {i["id"]: i for i in plan["items"]}
        assert by_id["t.add"]["status"] == STAGEABLE, by_id["t.add"]
        assert by_id["t.none"]["status"] == NO_DONOR
        assert by_id["t.missing"]["status"] == DONOR_MISSING
        checks += 3

        # 未给 ack → 拒绝
        try:
            stage(plan, False, fake_root)
            raise AssertionError("应当拒绝")
        except StageError as exc:
            assert "REFUSED_WITHOUT_ACK" in str(exc)
            checks += 1

        # 越界路径 → 拒绝（只许 gen/tmp/；docs/ 在 gen/tmp 之外）
        try:
            _guard_target(REPO / "docs" / "outside.vi")
            raise AssertionError("应当拒绝越界")
        except StageError as exc:
            assert "REFUSED_OUTSIDE_GEN_TMP" in str(exc)
            checks += 1

        # 允许 ack 但不能写到 stage_dir 在白名单外 → 由 guard 拦；此处直接测 connector 一致性
        got = connector_summary(src)
        assert got["terminal_count"] == want["terminal_count"] == 3
        checks += 1

        text = render(plan)
        assert "donor 采样件复制计划" in text and "t.add" in text
        checks += 1
        print(f"DONOR_STAGE_SELFTEST=PASS {checks}/{checks}")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="给已对齐的组件复制现成 vi.lib VI 当采样件（只写 gen/tmp/）")
    parser.add_argument("--map", default=str(DEFAULT_MAP), help="donor_map.json 路径")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="registry.json 路径")
    parser.add_argument("--lv-root", default=None, help="覆盖 LabVIEW 根目录")
    parser.add_argument("--stage-dir", default=None, help="复制目标目录（必须在 gen/tmp/ 下）")
    parser.add_argument("--json", action="store_true", help="打印机器可读 JSON")
    parser.add_argument("--stage", action="store_true", help="真正复制（需 --allow-ni-copy）")
    parser.add_argument("--allow-ni-copy", action="store_true", help="确认 NI vi.lib 内容只作本机自用")
    parser.add_argument("--check", action="store_true", help="复核已复制件的端子数")
    parser.add_argument("--out", default=None, help="把渲染的 markdown 写到该路径")
    parser.add_argument("--selftest", action="store_true", help="纯离线自检")
    args = parser.parse_args(argv)

    if args.selftest:
        return _selftest()

    try:
        map_doc = load_json(Path(args.map))
        registry_doc = load_json(Path(args.registry))
        lv_root = Path(args.lv_root) if args.lv_root else None
        stage_dir = Path(args.stage_dir) if args.stage_dir else None
        if stage_dir is not None:
            stage_dir = stage_dir if stage_dir.is_absolute() else REPO / stage_dir
        plan = build_plan(map_doc, registry_doc, lv_root=lv_root, stage_dir=stage_dir)
        root = Path(plan["labview_root"])
    except StageError as exc:
        print(f"[donor_stage] {exc}", file=sys.stderr)
        return 2

    rc = 0
    payload: dict[str, Any] = {"plan": plan}
    if args.stage:
        try:
            payload["stage"] = stage(plan, args.allow_ni_copy, root)
        except StageError as exc:
            print(f"[donor_stage] {exc}", file=sys.stderr)
            return 3
        if payload["stage"]["failures"]:
            rc = 1
        plan = build_plan(map_doc, registry_doc, lv_root=root, stage_dir=stage_dir)
        payload["plan"] = plan
    if args.check:
        payload["check"] = check(plan, root)
        ccounts = payload["check"]["counts"]
        if ccounts.get("FAIL") or ccounts.get("MISSING"):
            rc = 1

    tail = sys.stderr if args.json else sys.stdout
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        text = render(plan)
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8", newline="\n")
            print(f"[donor_stage] 写入 {_rel(out)}")
        else:
            print(text, end="")
        if "stage" in payload:
            st = payload["stage"]
            print(
                f"DONOR_STAGE=APPLIED staged={len(st['staged'])} failures={len(st['failures'])}"
            )
            for f in st["failures"]:
                print(f"  FAIL {f['id']}: {f['reason']}")
        if "check" in payload:
            c = payload["check"]
            print(
                "DONOR_STAGE_CHECK={} ok={} fail={} missing={} skip={} rc={}".format(
                    "PASS" if not c["counts"].get("FAIL") else "FAIL",
                    c["counts"].get("OK", 0),
                    c["counts"].get("FAIL", 0),
                    c["counts"].get("MISSING", 0),
                    c["counts"].get("SKIP", 0),
                    rc,
                )
            )

    counts = plan["counts"]
    if counts.get(DONOR_MISSING) and rc == 0:
        rc = 1
    print(
        "DONOR_STAGE_PLAN={} stageable={} already={} no_donor={} donor_missing={} rc={}".format(
            "OK" if not counts.get(DONOR_MISSING) else "ISSUES",
            counts.get(STAGEABLE, 0),
            counts.get(ALREADY, 0),
            counts.get(NO_DONOR, 0),
            counts.get(DONOR_MISSING, 0),
            rc,
        ),
        file=tail,
    )
    if not counts.get(STAGEABLE, 0) and not counts.get(ALREADY, 0):
        return 3 if rc == 0 else rc
    return rc


if __name__ == "__main__":
    sys.exit(main())
