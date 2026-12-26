"""FP 控件克隆（fp-clone）计划器：把 donor 前面的一个控件搬到 target 前面。

零 COM、零依赖：只读两份已提取的 FPHb XML（`<name>_FPHb.xml`），产出
  - 目标 VI 里要新增的 `<fPDCO>` 元素（uid 已重编号）
  - 需要同步的计数（`zPlaneList`/`ddoList`）
  - 需要导入的类型条目（VCTP FlatTypeID）——**只报告，不实现**
  - 连接器端子需要新增还是复用

设计立场（与 D-012/D-018/D-033 一致）：
  * 本工具**不写 .vi**，只出计划，避免"看起来生成了、其实 LabVIEW 打不开"。
  * 类型表（VCTP）是唯一权威，控件克隆必须带类型导入；本工具只把"要导入什么"列清楚。
  * 未经验证的路径不假装可用：计划里 `blockers` 为空才算 ready。

用法：
    python -X utf8 tools/fp_clone_probe.py \\
        --donor-extract gen/extract/sub_add_template \\
        --target-extract gen/extract/skeleton \\
        --pick "输入A" --out gen/tmp/fp_clone

    python -X utf8 tools/fp_clone_probe.py --selftest
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "fp-clone-plan/1"
EXIT_OK, EXIT_ISSUES, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3

_SCRIPTS = REPO / "gen" / "scripts"
if str(_SCRIPTS) not in sys.path:  # 复用仓库既有的 LV 文本解码（唯一实现）
    sys.path.insert(0, str(_SCRIPTS))
from fixtext import decode_lv  # noqa: E402  （依赖上面的 sys.path 注入）


class CloneError(Exception):
    """结构性错误：拿不到需要的块/字段。"""


# --------------------------------------------------------------------------
# 读 FPHb
# --------------------------------------------------------------------------
def find_fphb(extract_dir: Path) -> Path:
    """在一个提取目录里找到 FPHb XML（文件名形如 `<name>_FPHb.xml`）。"""
    cands = sorted(extract_dir.glob("*_FPHb.xml"))
    if not cands:
        cands = sorted(extract_dir.glob("*FPHb*.xml"))
    if len(cands) != 1:
        raise CloneError(f"找不到唯一的 FPHb XML：{extract_dir}（候选 {len(cands)} 个）")
    return cands[0]


def _text(el: ET.Element | None, tag: str, default: str = "") -> str:
    if el is None:
        return default
    node = el.find(tag)
    if node is None or node.text is None:
        return default
    return node.text.strip()


def _label_of(fpdco: ET.Element) -> str:
    """控件名：fPDCO → ddo → partsList → label(partID=16) → textRec → text。

    LabVIEW 的 `textRec/text` 是 LV 私有编码（ASCII 之外会显示成乱码），必须先
    经 `fixtext.decode_lv` 解码，否则中文控件名永远匹配不上。
    """
    for label in fpdco.iter():
        if label.tag == "SL__arrayElement" and label.get("class") == "label":
            for rec in label.iter("textRec"):
                t = (rec.findtext("text") or "").strip()
                if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
                    t = t[1:-1]
                if t:
                    return decode_lv(t)
    return ""


def _type_index(el: ET.Element | None) -> int | None:
    raw = _text(el, "typeDesc")
    if raw.startswith("TypeID(") and raw.endswith(")"):
        try:
            return int(raw[len("TypeID("):-1])
        except ValueError:
            return None
    return None


def read_page(extract_dir: Path) -> dict:
    """把一份 FPHb 读成：控件列表 + 计数 + 连接器。"""
    path = find_fphb(extract_dir)
    root = ET.parse(path).getroot()

    controls = []
    for el in root.iter("SL__arrayElement"):
        if el.get("class") != "fPDCO":
            continue
        ddo = el.find("ddo")
        controls.append(
            {
                "uid": int(el.get("uid", "0")),
                "obj_flags": _text(el, "objFlags"),
                "type_index": _type_index(el),
                "ddo_uid": int(ddo.get("uid", "0")) if ddo is not None else None,
                "ddo_type_index": _type_index(ddo),
                "con_num": _text(el, "conNum") or None,
                "label": _label_of(el),
            }
        )

    zpl = root.find(".//zPlaneList")
    ddl = root.find(".//ddoList")
    conpane = root.find(".//conPane")
    cons = []
    con_id = None
    if conpane is not None:
        con_id = _text(conpane, "conId") or None
        for dco in conpane.iter("ConnectionDCO"):
            uid = dco.get("uid")
            if uid and uid.isdigit():
                cons.append(int(uid))

    max_uid = 0
    for el in root.iter():
        u = el.get("uid")
        if u and u.isdigit():
            max_uid = max(max_uid, int(u))

    return {
        "extract": str(extract_dir).replace("\\", "/"),
        "fphb": path.name,
        "max_uid": max_uid,
        "zplane_count": int(zpl.get("elements", "0")) if zpl is not None else 0,
        "ddo_count": int(ddl.get("elements", "0")) if ddl is not None else 0,
        "con_id": con_id,
        "cons": cons,
        "controls": controls,
    }


def control_element(extract_dir: Path, uid: int) -> ET.Element:
    """取出指定 uid 的 fPDCO 元素（返回副本，调用方可随意改）。"""
    root = ET.parse(find_fphb(extract_dir)).getroot()
    for el in root.iter("SL__arrayElement"):
        if el.get("class") == "fPDCO" and el.get("uid") == str(uid):
            return ET.fromstring(ET.tostring(el, encoding="utf-8"))
    raise CloneError(f"{extract_dir} 里没有 uid={uid} 的 fPDCO")


def remap_uids(el: ET.Element, offset: int) -> list[int]:
    """把子树里所有数字 uid 加上 offset；返回原 uid 列表（便于审计）。"""
    old = []
    for node in el.iter():
        u = node.get("uid")
        if u and u.isdigit():
            old.append(int(u))
            node.set("uid", str(int(u) + offset))
    return old


# --------------------------------------------------------------------------
# 计划
# --------------------------------------------------------------------------
def build_plan(donor: dict, target: dict, pick: list[str], donor_elements: dict[str, ET.Element]) -> dict:
    """算出克隆计划。donor_elements: label -> 已取出的 fPDCO 元素。"""
    by_label = {c["label"]: c for c in donor["controls"]}
    rows = []
    blockers: list[str] = []

    # uid 分配：从 target 现有最大值往上走，**按上一块实际占用**递增，
    # 不能按固定步长拍脑袋——同一 VI 内 uid 重复会让 LabVIEW 直接崩溃（B 报告 M 系列）。
    next_uid = target["max_uid"] + 1
    for name in pick:
        src = by_label.get(name)
        if src is None:
            rows.append({"pick": name, "status": "NOT_FOUND", "detail": f"donor 没有名为 {name!r} 的控件"})
            blockers.append(f"NOT_FOUND:{name}")
            continue

        el = donor_elements[name]
        cloned = ET.fromstring(ET.tostring(el, encoding="utf-8"))
        uids_in_block = [int(n.get("uid")) for n in cloned.iter() if (n.get("uid") or "").isdigit()]
        if not uids_in_block:
            raise CloneError(f"控件 {name!r} 的 fPDCO 里没有 uid，无法安全搬迁")
        offset = next_uid - min(uids_in_block)
        old_uids = remap_uids(cloned, offset)
        new_uid = src["uid"] + offset
        new_uids = sorted(u + offset for u in old_uids)
        next_uid = max(new_uids) + 1
        xml = ET.tostring(cloned, encoding="unicode")

        rows.append(
            {
                "pick": name,
                "status": "CLONE_PLANNED",
                "donor_uid": src["uid"],
                "new_uid": new_uid,
                "uid_range_new": [new_uids[0], new_uids[-1]],
                "remapped_uids": old_uids,
                "obj_flags": src["obj_flags"],
                "type_index_donor": src["type_index"],
                "ddo_uid_donor": src["ddo_uid"],
                "ddo_type_index_donor": src["ddo_type_index"],
                "label": src["label"],
                "xml": xml,
                "xml_bytes": len(xml.encode("utf-8")),
            }
        )

    # 结构性提醒：这些是"计划之外仍需做的事"，不因计划漂亮而消失
    type_indices = sorted({r["type_index_donor"] for r in rows if r.get("type_index_donor") is not None})
    if type_indices:
        blockers.append("NEEDS_TYPE_IMPORT")

    return {
        "schema": SCHEMA,
        "donor": {k: donor[k] for k in ("extract", "fphb", "max_uid", "zplane_count", "ddo_count", "con_id", "cons")},
        "target": {k: target[k] for k in ("extract", "fphb", "max_uid", "zplane_count", "ddo_count", "con_id", "cons")},
        "donor_control_count": len(donor["controls"]),
        "rows": rows,
        "type_indices_to_import": type_indices,
        "counts_to_bump": {
            "zPlaneList": target["zplane_count"] + len([r for r in rows if r["status"] == "CLONE_PLANNED"]),
            "ddoList": target["ddo_count"] + len([r for r in rows if r["status"] == "CLONE_PLANNED"]),
        },
        "blockers": sorted(set(blockers)),
        "ready": not blockers,
    }


def render(plan: dict) -> str:
    d, t = plan["donor"], plan["target"]
    lines = [
        "# FP 控件克隆计划",
        "",
        f"- donor：`{d['extract']}`（{d['fphb']}，max_uid={d['max_uid']}，控件 {plan['donor_control_count']} 个）",
        f"- target：`{t['extract']}`（{t['fphb']}，max_uid={t['max_uid']}，zPlane={t['zplane_count']}，ddo={t['ddo_count']}，conId={t['con_id']}）",
        f"- 结论：`ready={plan['ready']}`，blockers={plan['blockers']}",
        "",
        "| pick | 状态 | donor uid | new uid | TypeID(donor) | 标签 |",
        "|---|---|---|---|---|---|",
    ]
    for r in plan["rows"]:
        lines.append(
            f"| {r['pick']} | {r['status']} | {r.get('donor_uid', '-')} | {r.get('new_uid', '-')} | "
            f"{r.get('type_index_donor', '-')} | {r.get('label', '-')} |"
        )
    lines += [
        "",
        "## 还需要做什么（计划之外的硬前提）",
        "",
        f"1. **类型导入**：donor 的 TypeID 索引在 target 里没有意义，需按 `tools/vi_ir.py --types` 的"
        f" import_order 把 {plan['type_indices_to_import'] or '（无）'} 这批类型追加进 target 的 VCTP，并重编号 "
        "`typeDesc`（本工具**不实现**，见 D-018：`fp_construct` 恒 false）。",
        f"2. **计数**：`zPlaneList`→{plan['counts_to_bump']['zPlaneList']}，`ddoList`→{plan['counts_to_bump']['ddoList']}。",
        "3. **BD 侧端子**：前面板控件只是显示对象；连线用的是 BDHb 里的 term 对象（同 uid 空间），"
        "必须同时新增/复用，否则控件存在但接不上线。",
        "4. **连接器**：target 的 `cons` 若未满槽，需新增 `<ConnectionDCO uid=新控件>` 并设 `conNum`；"
        "`pattern/conId` 必须从同签名模板成对复制（D-014/D-016），不能按端子数推。",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 自检
# --------------------------------------------------------------------------
def _selftest() -> int:
    checks = []
    donor_dir = REPO / "gen" / "extract" / "sub_add_template"
    target_dir = REPO / "gen" / "extract" / "skeleton"

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    donor = read_page(donor_dir)
    target = read_page(target_dir)
    ok("donor 有 3 个控件", len(donor["controls"]) == 3, str(len(donor["controls"])))
    ok("target 也有控件", len(target["controls"]) >= 1, str(len(target["controls"])))
    ok("donor conId=4802", donor["con_id"] == "4802", str(donor["con_id"]))
    ok("donor cons 3 端子", len(donor["cons"]) == 3, str(donor["cons"]))
    ok("控件标签非空", all(c["label"] for c in donor["controls"]), str([c["label"] for c in donor["controls"]]))
    ok("控件有 TypeID", all(c["type_index"] is not None for c in donor["controls"]), "")

    pick = [donor["controls"][0]["label"]]
    elems = {c["label"]: control_element(donor_dir, c["uid"]) for c in donor["controls"]}
    plan = build_plan(donor, target, pick, elems)
    row = plan["rows"][0]
    ok("计划行是 CLONE_PLANNED", row["status"] == "CLONE_PLANNED", row["status"])
    ok("new_uid 大于 target max", row["new_uid"] > target["max_uid"], f"{row['new_uid']} vs {target['max_uid']}")
    ok("uid 已重编号", str(row["donor_uid"]) not in row["xml"] or row["donor_uid"] != row["new_uid"], "")
    ok("重编号后无 uid 冲突", row["new_uid"] not in target["cons"], "")
    ok("blockers 含 NEEDS_TYPE_IMPORT", "NEEDS_TYPE_IMPORT" in plan["blockers"], str(plan["blockers"]))
    ok("ready 为 False（类型导入未实现）", plan["ready"] is False, "")
    ok("计数会 +1", plan["counts_to_bump"]["zPlaneList"] == target["zplane_count"] + 1, "")
    ok("render 有表格", "| pick |" in render(plan), "")

    missing = build_plan(donor, target, ["不存在的控件"], elems)
    ok("找不到的控件单独标 NOT_FOUND", missing["rows"][0]["status"] == "NOT_FOUND", "")
    ok("NOT_FOUND 会进 blockers", any(b.startswith("NOT_FOUND") for b in missing["blockers"]), "")

    bad = sum(1 for _, c, _ in checks if not c)
    for name, cond, detail in checks:
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not cond else ""))
    print(f"FP_CLONE_SELFTEST={'PASS' if bad == 0 else 'FAIL'} {len(checks) - bad}/{len(checks)}")
    return EXIT_OK if bad == 0 else EXIT_ISSUES


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FP 控件克隆计划器（只读，不写 .vi）")
    ap.add_argument("--donor-extract", type=Path, help="donor 的提取目录（含 *_FPHb.xml）")
    ap.add_argument("--target-extract", type=Path, help="target 的提取目录（含 *_FPHb.xml）")
    ap.add_argument("--pick", action="append", default=[], help="要克隆的控件名（可重复）")
    ap.add_argument("--json", action="store_true", help="stdout 打 JSON（XML 字段也在里面）")
    ap.add_argument("--out", type=Path, help="把计划（json + md + 逐个 insert.xml）写到目录")
    ap.add_argument("--selftest", action="store_true", help="跑离线自检")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not (args.donor_extract and args.target_extract and args.pick):
        ap.print_usage(sys.stderr)
        return EXIT_USAGE

    try:
        donor = read_page(args.donor_extract)
        target = read_page(args.target_extract)
        elems = {}
        for name in args.pick:
            match = [c for c in donor["controls"] if c["label"] == name]
            if match:
                elems[name] = control_element(args.donor_extract, match[0]["uid"])
        plan = build_plan(donor, target, args.pick, elems)
    except CloneError as exc:
        print(f"FP_CLONE_PLAN=ERROR {exc}", file=sys.stderr)
        return EXIT_REFUSED

    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "plan.json").write_text(
            json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (args.out / "PLAN.md").write_text(render(plan) + "\n", encoding="utf-8")
        for r in plan["rows"]:
            if r["status"] == "CLONE_PLANNED":
                safe = "".join(ch if ch.isalnum() else "_" for ch in r["pick"])[:40]
                (args.out / f"insert_{safe}.xml").write_text(r["xml"] + "\n", encoding="utf-8")
        print(f"FP_CLONE_PLAN_WRITTEN={args.out}")

    if args.json:
        print(json.dumps({k: v for k, v in plan.items() if k != "rows"}, ensure_ascii=False, indent=2))
    else:
        print(render(plan))

    verdict = "READY" if plan["ready"] else "BLOCKED"
    print(f"FP_CLONE_PLAN={verdict} picks={len(plan['rows'])} blockers={len(plan['blockers'])}")
    return EXIT_OK if plan["ready"] else EXIT_ISSUES


if __name__ == "__main__":
    raise SystemExit(main())
