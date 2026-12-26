#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VCTP 类型表探针（只读、零 COM）

回答一个绕不开的问题：**FP 控件/BD 端点引用的类型号，到底指哪张表**。

已确认的事实（见 docs/review/VCTP_TYPE_REFS.md）：

* 主 XML 的 `<VCTP>` 里有 N 个 `<TypeDesc ...>`（按出现顺序即 FlatTypeID 0..N-1），
  其后是 `<TopLevel>`：`<TypeDesc Index="k" FlatTypeID="f" />`，即 **k → f** 的映射。
* FP/BD 块里写的是 `<typeDesc>TypeID(k)</typeDesc>` —— 注意是**文本**不是属性，
  且 `k` 是 **TopLevel 的 Index**，不是 FlatTypeID。
* `<DTHP>` 的 `<TypeDescSlice IndexShift="s" Count="c" />` 表示"堆使用 VCTP 末尾那段"，
  实测两个模板都满足 **s + c == |TopLevel| + 1**（这条是本仓从样本反推的经验不变式，
  不是 NI 文档，故工具里只作"报告项"，可被 `--strict` 升级为失败）。

用法::

    python tools/vctp_probe.py --vi gen\\templates\\skeleton_io.vi
    python tools/vctp_probe.py --vi <vi> --extract gen\\extract\\skeleton --json
    python tools/vctp_probe.py --selftest
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

SCHEMA = "vctp-probe/1"

FLAT_RE = re.compile(r"<!--\s*FlatTypeID\s+(\d+):")
TOPLEVEL_RE = re.compile(r'<TypeDesc\s+Index="(\d+)"\s+FlatTypeID="(\d+)"')
DTHP_RE = re.compile(r'<TypeDescSlice\s+IndexShift="(\d+)"\s+Count="(\d+)"')
TYPEID_RE = re.compile(r"TypeID\((\d+)\)")


class ProbeError(RuntimeError):
    """输入不满足探针前置条件。"""


# --------------------------------------------------------------------------
# 解析
# --------------------------------------------------------------------------
def _stem_from_extract(extract_dir: Path, vi: Path | None) -> Path:
    """提取目录里主 XML 的文件名：优先 vi 同名，否则找唯一的 *_FPHb.xml 反推。"""
    if vi is not None:
        cand = extract_dir / (vi.stem + ".xml")
        if cand.is_file():
            return cand
    fphb = sorted(extract_dir.glob("*_FPHb.xml"))
    if fphb:
        stem = fphb[0].name[: -len("_FPHb.xml")]
        cand = extract_dir / (stem + ".xml")
        if cand.is_file():
            return cand
    mains = [p for p in sorted(extract_dir.glob("*.xml"))
             if not re.search(r"_(FPHb|BDHb|HIST|LIvi|LIbd)\.xml$", p.name, re.I)]
    if len(mains) == 1:
        return mains[0]
    if not mains:
        raise ProbeError("提取目录里没有主 XML：%s" % extract_dir)
    raise ProbeError("提取目录里有多份候选主 XML：%s"
                     % ", ".join(p.name for p in mains))


def parse_main(main_xml: Path) -> dict:
    text = main_xml.read_text(encoding="utf-8", errors="replace")
    flat = [int(m.group(1)) for m in FLAT_RE.finditer(text)]
    top = {int(i): int(f) for i, f in TOPLEVEL_RE.findall(text)}
    dthp = DTHP_RE.search(text)
    return {
        "flat_ids": sorted(set(flat)),
        "flat_count": len(set(flat)),
        "toplevel": dict(sorted(top.items())),
        "toplevel_count": len(top),
        "dthp": ({"shift": int(dthp.group(1)), "count": int(dthp.group(2))}
                 if dthp else None),
    }


def parse_refs(xml_path: Path) -> list[int]:
    if not xml_path.is_file():
        return []
    text = xml_path.read_text(encoding="utf-8", errors="replace")
    return sorted({int(m.group(1)) for m in TYPEID_RE.finditer(text)})


OBJ_TYPEID_RE = re.compile(r"<typeDesc>\s*TypeID\((\d+)\)\s*</typeDesc>")


def parse_objects(xml_path: Path, toplevel: dict[int, int]) -> list[dict]:
    """按"对象"归集类型引用（用 XML 树，不靠缩进/行序猜归属）。

    实测（`gen\\extract\\skeleton\\skl_FPHb.xml`）：一个数字控件至少有两条
    `<typeDesc>TypeID(k)</typeDesc>`——一条挂在 `fPDCO` 自己身上（端子类型），
    一条挂在它内嵌的 `ddo` 上（数据/外观类型）。行扫描会把后者错归给 `annex` 部件，
    因此这里必须走 ElementTree。
    """
    if not xml_path.is_file():
        return []
    import xml.etree.ElementTree as ET

    root = ET.parse(xml_path).getroot()
    out: list[dict] = []
    for parent in root.iter():
        for child in list(parent):
            if child.tag != "typeDesc" or not child.text:
                continue
            m = re.fullmatch(r"\s*TypeID\((\d+)\)\s*", child.text)
            if not m:
                continue
            idx = int(m.group(1))
            out.append({
                "owner": parent.tag,
                "class": parent.get("class") or "",
                "uid": parent.get("uid") or "",
                "index": idx,
                "flat_type_id": toplevel.get(idx),
            })
    return out



def probe(vi: str | Path | None, extract_dir: str | Path) -> dict:
    ex = Path(extract_dir)
    if not ex.is_dir():
        raise ProbeError("提取目录不存在：%s" % ex)
    vi_p = Path(vi) if vi else None
    main_xml = _stem_from_extract(ex, vi_p)
    stem = main_xml.stem
    info = parse_main(main_xml)
    refs = {"fphb": parse_refs(ex / (stem + "_FPHb.xml")),
            "bdhb": parse_refs(ex / (stem + "_BDHb.xml"))}
    objects = parse_objects(ex / (stem + "_FPHb.xml"), info["toplevel"])

    checks: list[dict] = []

    def add(code: str, ok: bool, detail: str, level: str = "error") -> None:
        checks.append({"code": code, "ok": bool(ok), "level": level,
                       "detail": detail})

    # 1) FlatTypeID 连续 0..n-1
    flat = info["flat_ids"]
    add("FLAT_CONTIGUOUS",
        flat == list(range(len(flat))),
        "FlatTypeID=%s" % (flat if len(flat) <= 12 else "%d 项" % len(flat)))

    # 2) 每个 TopLevel 指向的 FlatTypeID 都存在
    bad = sorted({f for f in info["toplevel"].values() if f not in set(flat)})
    add("TOPLEVEL_TARGETS_EXIST", not bad,
        "未解析的 FlatTypeID=%s" % bad if bad else
        "TopLevel %d 项全部指向已定义类型" % info["toplevel_count"])

    # 3) FP/BD 里出现的 TypeID(k) 必须是 TopLevel 的键
    keys = set(info["toplevel"])
    for where in ("fphb", "bdhb"):
        missing = [r for r in refs[where] if r not in keys]
        add("%s_REFS_RESOLVE" % where.upper(), not missing,
            "越界 TypeID=%s（TopLevel 键 %s..%s）"
            % (missing, min(keys) if keys else "-", max(keys) if keys else "-")
            if missing else "引用 %d 个，全部在 TopLevel 范围内" % len(refs[where]))

    # 4) 经验不变式：shift + count == |TopLevel| + 1（报告项，非硬判）
    dthp = info["dthp"]
    if dthp:
        total = dthp["shift"] + dthp["count"]
        add("DTHP_TOTAL", total == info["toplevel_count"] + 1,
            "shift+count=%d，|TopLevel|+1=%d" % (total, info["toplevel_count"] + 1),
            level="warning")
    else:
        add("DTHP_TOTAL", False, "没找到 TypeDescSlice", level="warning")

    # 5) 是否有 FP/BD 端点引用（0 个通常意味着提取不全，不是好事）
    for where in ("fphb", "bdhb"):
        add("%s_HAS_REFS" % where.upper(), bool(refs[where]),
            "0 个 TypeID 引用（FP/BD 为空或提取不全）" if not refs[where]
            else "%d 个引用" % len(refs[where]), level="warning")

    # 6) 逐对象归集：控件自身 vs 内嵌 ddo 的 data 类型（两类引用不能混为一谈）
    obj_missing = [o for o in objects if o["flat_type_id"] is None]
    add("OBJECT_REFS_RESOLVE", not obj_missing,
        "无法解析的对象引用=%s" % obj_missing[:4] if obj_missing else
        "%d 个对象类型引用全部解析到 FlatTypeID" % len(objects))
    if objects:
        kinds: dict[str, int] = {}
        for o in objects:
            key = "%s.%s" % (o["owner"], o["class"] or "-")
            kinds[key] = kinds.get(key, 0) + 1
        add("OBJECT_SLOTS_Q1", True,
            "对象类型引用分布：%s" % ", ".join("%s×%d" % (k, v)
                                              for k, v in sorted(kinds.items())),
            level="info" if False else "warning")

    errors = [c for c in checks if not c["ok"] and c["level"] == "error"]
    warnings = [c for c in checks if not c["ok"] and c["level"] == "warning"]
    return {
        "schema": SCHEMA,
        "vi": str(vi_p) if vi_p else None,
        "extract": str(ex),
        "main_xml": main_xml.name,
        "vctp": info,
        "refs": refs,
        "objects": objects,
        "checks": checks,
        "errors": len(errors),
        "warnings": len(warnings),
        "verdict": "OK" if not errors else "ISSUES",
    }


def render(report: dict) -> str:
    info = report["vctp"]
    lines = ["# VCTP 类型表探针  %s" % (report["vi"] or report["extract"]), ""]
    lines.append("| 项 | 值 |")
    lines.append("|---|---|")
    lines.append("| 主 XML | `%s` |" % report["main_xml"])
    lines.append("| FlatTypeID | %s |" % info["flat_ids"])
    lines.append("| TopLevel | %d 项 |" % info["toplevel_count"])
    d = info["dthp"]
    lines.append("| DTHP | %s |" % ("shift=%d count=%d" % (d["shift"], d["count"])
                                    if d else "缺失"))
    lines.append("| FPHb 引用 | %s |" % (report["refs"]["fphb"] or "—"))
    lines.append("| BDHb 引用 | %s |" % (report["refs"]["bdhb"] or "—"))
    lines.append("")
    objs = report.get("objects") or []
    if objs:
        lines.append("## 逐对象归属（谁持有这条 TypeID 引用）")
        lines.append("")
        lines.append("| 持有者 | class | uid | TypeID | FlatTypeID |")
        lines.append("|---|---|---|---|---|")
        for o in objs:
            lines.append("| `%s` | %s | %s | %d | %s |"
                         % (o["owner"], o["class"] or "-", o["uid"] or "—", o["index"],
                            o["flat_type_id"] if o["flat_type_id"] is not None else "?"))
        lines.append("")
    lines.append("| 检查 | 结果 | 说明 |")
    lines.append("|---|---|---|")
    for c in report["checks"]:
        mark = "PASS" if c["ok"] else ("WARN" if c["level"] == "warning" else "FAIL")
        lines.append("| `%s` | %s | %s |" % (c["code"], mark, c["detail"]))
    lines.append("")
    lines.append("结论：`VCTP_PROBE=%s errors=%d warnings=%d`"
                 % (report["verdict"], report["errors"], report["warnings"]))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# 自检
# --------------------------------------------------------------------------
def _selftest() -> int:
    ok = 0
    total = 0

    def chk(cond: bool, label: str) -> None:
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("  SELFTEST FAIL: %s" % label)

    cases = [
        ("gen/templates/skeleton_io.vi", "gen/extract/skeleton"),
        ("gen/templates/sub_add_template.vi", "gen/extract/sub_add_template"),
    ]
    for vi, ex in cases:
        p_vi, p_ex = REPO / vi, REPO / ex
        if not p_vi.is_file() or not p_ex.is_dir():
            chk(False, "样本缺失 %s / %s" % (vi, ex))
            continue
        r = probe(p_vi, p_ex)
        chk(r["verdict"] == "OK", "%s 有 error 级问题" % vi)
        chk(r["vctp"]["flat_count"] >= 3, "%s FlatTypeID 太少" % vi)
        chk(bool(r["refs"]["fphb"]), "%s FPHb 无 TypeID 引用" % vi)
        chk(all(0 <= x for x in r["refs"]["fphb"]), "%s 引用为负" % vi)
        dthp = r["vctp"]["dthp"]
        chk(dthp is not None, "%s 缺 DTHP" % vi)
        if dthp:
            chk(dthp["shift"] + dthp["count"] == r["vctp"]["toplevel_count"] + 1,
                "%s DTHP 不变式不成立" % vi)
        chk("VCTP_PROBE=OK" in render(r), "%s render 缺结论行" % vi)

    # 坏输入：目录不存在要抛错
    try:
        probe(None, REPO / "gen/tmp/__no_such_dir__")
        chk(False, "不存在的目录未抛错")
    except ProbeError:
        chk(True, "不存在目录")

    print("VCTP_PROBE_SELFTEST=%s %d/%d"
          % ("PASS" if ok == total else "FAIL", ok, total))
    return 0 if ok == total else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="VCTP 类型表探针（只读）")
    ap.add_argument("--vi", default=None, help="VI 路径（用于推断主 XML 名）")
    ap.add_argument("--extract", default=None, help="提取目录")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--out", default=None, help="报告路径（默认打印）")
    ap.add_argument("--strict", action="store_true", help="warning 也算失败（rc=1）")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not args.extract:
        print("用法错误：需要 --extract（或 --selftest）", file=sys.stderr)
        return 2
    try:
        report = probe(args.vi, args.extract)
    except ProbeError as ex:
        print("VCTP_PROBE=ERROR %s" % ex, file=sys.stderr)
        return 3

    text = json.dumps(report, ensure_ascii=False, indent=2) if args.json else render(report)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print("VCTP_PROBE=%s errors=%d warnings=%d out=%s"
              % (report["verdict"], report["errors"], report["warnings"], args.out))
    else:
        print(text)
    bad = report["errors"] or (args.strict and report["warnings"])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
