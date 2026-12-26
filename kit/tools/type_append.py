#!/usr/bin/env python
"""往 VI 的类型表里**追加一个新类型**需要动什么（离线、只读、不写 .vi）。

## 为什么需要这个工具

组件 VI 的前面板需要 Boolean / String / Path / ErrorCluster 等控件，而仓库里唯一的
可造骨架 `gen/templates/skeleton_io.vi` 类型表里只有 `NumFloat64`：

```
$ python tools/vi_ir.py gen/templates/skeleton_io.vi --types
0 Void | 1 Function | 2 Function | 3 NumFloat64 结果 | 4 NumFloat64 输入B | 5 NumFloat64 输入A
```

`tools/fp_construct.py` v0 只在"类型已存在、可复用"时写回；要新增类型它返回
`NEEDS_MAIN_XML_PATCH`（D-038）。本工具把这个"补主 XML"的动作拆成可审阅的计划：
每个类型要往 `VCTP` 追加什么、要不要 `DTHP` 堆条目、`TopLevel` 索引取多少。

**它不写 .vi，也不改任何入库文件。** 理由：追加类型后的 VI 能否被 LabVIEW 加载，
离线**无法证明**（离线只能证明"XML 能重建、vi_ir 能读回"，D-018 的"登记≠可造"同样适用）。
所以这一步先把"要改什么、缺什么证据"列清楚，等 G2 当天用真机验证一次再放开写入。

## 用法

    python -X utf8 tools/type_append.py --target-vi gen/templates/skeleton_io.vi \
        --donor-vi "<LV>/vi.lib/Platform/system.llb/System Exec.vi" --json
    python -X utf8 tools/type_append.py --selftest

末行：`TYPE_APPEND_PLAN=READY|PARTIAL|BLOCKED appendable=N need_heap=M missing=K`，
退出码 0（计划产出）/ 1（有类型缺证据）/ 2（用法）/ 3（前置不成立）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GEN_TMP = REPO / "gen" / "tmp"
PYLABVIEW_DIR = REPO / "lib" / "pylabview"
READRSRC = PYLABVIEW_DIR / "pylabview" / "readRSRC.py"

SCHEMA = "type-append-plan/1"
EXIT_OK, EXIT_ISSUES, EXIT_USAGE, EXIT_PRECOND = 0, 1, 2, 3

# 叶子类型：VCTP 一条 <TypeDesc .../>，不需要堆数据
LEAF_KINDS = ("Boolean", "NumInt32", "NumUInt32", "NumUInt16", "NumFloat64", "NumFloat64")
# 需要堆数据的类型（String/Path 有 16 字节字符串头；Array/Cluster 有结构）
HEAP_KINDS = ("String", "Path", "Array", "Cluster", "Refnum", "Timestamp")


class AppendError(RuntimeError):
    pass


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PYLABVIEW_DIR)
    return env


def _run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(READRSRC)] + args,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(PYLABVIEW_DIR), env=_env(), timeout=600,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _extract(vi: Path, tag: str) -> Path:
    """把 VI 提取到 gen/tmp/typeplan_<tag>/，返回含主 XML 的目录。"""
    vi = Path(vi)
    if not vi.is_file():
        raise AppendError("VI 不存在：%s" % vi)
    out = GEN_TMP / ("typeplan_%s" % tag)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    # readRSRC -x 没有 -o：它把提取结果写到"当前工作目录/<VI 名>/"
    local = out / vi.name
    shutil.copy2(vi, local)
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(READRSRC), "-i", str(local), "-x"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(out), env=_env(), timeout=600,
    )
    if proc.returncode != 0:
        raise AppendError("readRSRC -x 失败（rc=%d）：%s" % (
            proc.returncode, ((proc.stdout or "") + (proc.stderr or ""))[-400:]))
    mains = sorted(out.rglob("*.xml"))
    mains = [p for p in mains if not re.search(r"_(BDHb|FPHb|VITS|LVSR|ICON|LIvi)\.xml$", p.name)]
    if not mains:
        raise AppendError("提取后找不到主 XML：%s" % out)
    return mains[0].parent


def _main_xml(extract_dir: Path) -> Path:
    cand = sorted(extract_dir.glob("*.xml"))
    cand = [p for p in cand if not re.search(r"_(BDHb|FPHb|VITS|LVSR|ICON|LIvi)\.xml$", p.name)]
    if not cand:
        raise AppendError("目录里没有主 XML：%s" % extract_dir)
    return cand[0]


def _strip_label(entry: str) -> str:
    return re.sub(r'\s+Label="[^"]*"', "", entry)


def vctp_entries(text: str) -> list[str]:
    """按 `<TypeDesc ...>` 顶层条目切分 VCTP（跳过缩进更深的子条目）。"""
    i = text.find("<VCTP")
    j = text.find("</VCTP>")
    if i < 0 or j < 0:
        raise AppendError("找不到 VCTP 段")
    body = re.sub(r"><", ">\n<", text[i:j])
    entries = []
    depth = 0
    buf = ""
    for line in body.split("\n"):
        stripped = line.strip()
        if stripped.startswith("<TypeDesc"):
            if depth == 0 and buf:
                entries.append(buf.strip())
                buf = ""
            buf += " " + stripped
            if not stripped.endswith("/>"):
                depth = 1
            continue
        if depth and stripped.startswith("</TypeDesc>"):
            buf += " " + stripped
            depth = 0
            entries.append(buf.strip())
            buf = ""
            continue
        if depth and stripped.startswith("<"):
            buf += " " + stripped
    if buf.strip():
        entries.append(buf.strip())
    # 第一条是 `<TypeDesc Type="Void" .../>` 之后的 Function 等，全部计入
    return entries


def toplevel_count(text: str) -> int:
    i = text.find("<TopLevel")
    j = text.find("</TopLevel>")
    if i < 0 or j < 0:
        raise AppendError("找不到 TopLevel 段")
    return len(re.findall(r'<TypeDesc\s+Index="\d+"', text[i:j]))


def dthp_kinds(text: str) -> dict:
    """DTHP 注释里 "Heap TypeID n = Consolidated TypeID m: Kind" 的映射。"""
    out = {}
    for m in re.finditer(r"Heap TypeID\s+(\d+)\s*=\s*Consolidated TypeID\s+(\d+):\s*([A-Za-z0-9]+)", text):
        out[int(m.group(2))] = m.group(3)
    return out


def _type_of(entry: str) -> str:
    m = re.search(r'Type="([^"]+)"', entry)
    return m.group(1) if m else ""


def toplevel_map(text: str) -> dict:
    """TopLevel：Consolidated TypeID(Index) → FlatTypeID。"""
    i = text.find("<TopLevel")
    j = text.find("</TopLevel>")
    if i < 0 or j < 0:
        raise AppendError("找不到 TopLevel 段")
    return {int(a): int(b) for a, b in
            re.findall(r'<TypeDesc\s+Index="(\d+)"\s+FlatTypeID="(\d+)"', text[i:j])}


def dthp_count(text: str) -> int:
    i = text.find("<DTHP")
    j = text.find("</DTHP>")
    if i < 0 or j < 0:
        raise AppendError("找不到 DTHP 段")
    m = re.search(r'<TypeDescSlice[^>]*Count="(\d+)"', text[i:j])
    return int(m.group(1)) if m else 0


def donor_shapes(donor_main: Path) -> dict:
    """donor 每种类型长什么样：VCTP 条目原文 + 占几个 TopLevel 索引 + 要几条堆记录。

    **不要按"类型名"猜要不要堆**：骨架里 `NumFloat64` 三个控件共占 6 个 TopLevel 索引、
    6 条堆记录；`Void`/`Function` 则一条都没有。所以"要几条"必须从 donor 数出来。
    """
    text = donor_main.read_text(encoding="utf-8", errors="replace")
    entries = vctp_entries(text)
    heap = dthp_kinds(text)          # Consolidated TypeID(TopLevel Index) → 堆里的类型名
    tops = toplevel_map(text)        # TopLevel Index → FlatTypeID
    by_flat: dict[int, list[int]] = {}
    for index, flat in tops.items():
        by_flat.setdefault(flat, []).append(index)

    shapes = {}
    for idx, entry in enumerate(entries):
        kind = _type_of(entry)
        if not kind:
            continue
        indices = sorted(by_flat.get(idx, []))
        heap_entries = [i for i in indices if i in heap]
        shapes.setdefault(kind, {
            "flat_type_id": idx,
            "vctp_entry": _strip_label(entry),
            "toplevel_indices": indices,
            "heap_entries": heap_entries,
            "has_heap": bool(heap_entries),
            "heap_kind": heap.get(heap_entries[0]) if heap_entries else None,
        })
    return shapes


def plan(target_vi: Path, donor_vi: Path, kinds: list[str] | None = None) -> dict:
    tdir = _extract(Path(target_vi), "target")
    ddir = _extract(Path(donor_vi), "donor")
    ttext = _main_xml(tdir).read_text(encoding="utf-8", errors="replace")
    t_entries = vctp_entries(ttext)
    t_count = len(t_entries)
    t_top = toplevel_count(ttext)
    t_dthp = dthp_count(ttext)
    shape = donor_shapes(_main_xml(ddir))

    present = sorted({_type_of(e) for e in t_entries if _type_of(e)})
    wanted = kinds or sorted(set(shape) | set(present))
    rows = []
    for kind in wanted:
        s = shape.get(kind)
        if kind in present:
            rows.append({"kind": kind, "status": "ALREADY_PRESENT", "note": "目标类型表里已有该类型"})
            continue
        if not s:
            rows.append({
                "kind": kind, "status": "NO_DONOR_SHAPE",
                "missing": "donor 里没有这个类型的 VCTP 条目，无法照抄",
            })
            continue
        needs_heap = bool(s.get("heap_entries"))
        # donor 条目里带子 TypeDesc → 它引用别的类型，必须先把子类型也追加/重映射
        needs_children = s["vctp_entry"].count("<TypeDesc") > 1
        status = "NEEDS_CHILD_TYPES" if needs_children else (
            "NEEDS_HEAP_ENTRY" if needs_heap else "APPENDABLE")
        rows.append({
            "kind": kind,
            "status": status,
            "flat_type_id": t_count + len([r for r in rows if r.get("flat_type_id") is not None]),
            "toplevel_index": t_top + len([r for r in rows if r.get("flat_type_id") is not None]),
            "vctp_entry": s["vctp_entry"],
            "donor_flat_type_id": s["flat_type_id"],
            "donor_has_heap": s["has_heap"],
            "toplevel_indices_needed": len(s.get("toplevel_indices") or []),
            "heap_entries_needed": len(s.get("heap_entries") or []),
            "needs_heap": needs_heap,
            "needs_children": needs_children,
            "why": ("叶子类型：VCTP 追加一条 + TopLevel 追加一条即可" if not needs_heap and not needs_children
                    else ("引用子类型：先追加/重映射子类型再追加本条" if needs_children
                          else "有堆数据：除 VCTP/TopLevel 外还要往 DTHP 追加堆条目并改 Count")),
        })

    appendable = [r for r in rows if r["status"] == "APPENDABLE"]
    need_heap = [r for r in rows if r["status"] in ("NEEDS_HEAP_ENTRY", "NEEDS_CHILD_TYPES")]
    missing = [r for r in rows if r["status"] == "NO_DONOR_SHAPE"]
    verdict = "BLOCKED" if missing and not appendable else ("PARTIAL" if (need_heap or missing) else "READY")
    return {
        "schema": SCHEMA,
        "target_vi": str(target_vi),
        "donor_vi": str(donor_vi),
        "target": {"extract": str(tdir), "flat_type_count": t_count,
                   "toplevel_count": t_top, "present_types": present},
        "rows": rows,
        "counts": {"appendable": len(appendable), "need_heap": len(need_heap),
                   "missing": len(missing), "total": len(rows),
                   "heap_entries_to_add": sum(r.get("heap_entries_needed") or 0
                                               for r in appendable + need_heap),
                   "toplevel_entries_to_add": sum(r.get("toplevel_indices_needed") or 0
                                                  for r in appendable + need_heap)},
        "target_dthp_count": t_dthp,
        "verdict": verdict,
        "offline_ceiling": (
            "本计划只能证明'XML 该怎么改'；追加类型后的 VI 能否被 LabVIEW 加载必须真机验一次，"
            "因此 tools/comp_fab.py 的 fp_construct.ok 不会因为本计划变成 true（D-018/D-043）"
        ),
    }


def render(doc: dict) -> str:
    t = doc["target"]
    lines = [
        "# 类型追加计划（%s）" % doc["verdict"],
        "",
        "目标 VI：`%s`" % doc["target_vi"],
        "donor VI：`%s`" % doc["donor_vi"],
        "目标类型表：FlatTypeID 0–%d（共 %d 条），TopLevel %d 条" % (
            t["flat_type_count"] - 1, t["flat_type_count"], t["toplevel_count"]),
        "现有类型：%s" % ", ".join(t["present_types"]),
        "",
        "| 类型 | 状态 | FlatTypeID | TopLevel 索引数 | 堆记录数 | 说明 |",
        "|---|---|---|---|---|---|",
    ]
    for r in doc["rows"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            r["kind"], r["status"], r.get("flat_type_id", "-"),
            r.get("toplevel_indices_needed", "-"), r.get("heap_entries_needed", "-"),
            r.get("why") or r.get("note") or r.get("missing") or "",
        ))
    lines += ["", "> " + doc["offline_ceiling"]]
    return "\n".join(lines) + "\n"


def check(doc: dict) -> list[str]:
    """回读断言：计划自洽（索引连续、叶子条目不含子条目、追加数 = 计数差）。"""
    problems = []
    t = doc["target"]
    seq = [r for r in doc["rows"] if r.get("flat_type_id") is not None]
    for n, r in enumerate(seq):
        if r["flat_type_id"] != t["flat_type_count"] + n:
            problems.append("FlatTypeID 不连续：%s 期望 %d 实际 %s" % (
                r["kind"], t["flat_type_count"] + n, r["flat_type_id"]))
        if (r.get("needs_heap") is False and not r.get("needs_children")
                and r["vctp_entry"].count("<TypeDesc") != 1):
            problems.append("叶子类型的 VCTP 条目不应含子条目：%s" % r["kind"])
    for r in doc["rows"]:
        if r["status"] == "APPENDABLE" and not r.get("vctp_entry"):
            problems.append("缺 vctp_entry：%s" % r["kind"])
    return problems


def _selftest() -> int:
    checks = []

    def ok(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    text = (
        '<VCTP>\n  <TypeDesc Type="Void" Format="inline" />\n'
        '  <TypeDesc Type="Function" Pattern="0x78">\n'
        '    <TypeDesc TypeID="0" />\n  </TypeDesc>\n'
        '  <TypeDesc Type="Boolean" Format="inline" Label="x" />\n'
        '</VCTP>\n'
    )
    entries = vctp_entries(text)
    ok("VCTP 切出 3 条", len(entries) == 3)
    ok("叶子条目只 1 个 TypeDesc", entries[2].count("<TypeDesc") == 1)
    ok("strips Label", "Label" not in _strip_label(entries[2]))
    ok("type_of", _type_of(entries[1]) == "Function")
    dth = '<DTHP>\n<!-- Heap TypeID  1 = Consolidated TypeID  3: String -->\n</DTHP>'
    ok("dthp 映射", dthp_kinds(dth) == {3: "String"})
    top = '<TopLevel>\n<TypeDesc Index="1" FlatTypeID="1" />\n<TypeDesc Index="2" FlatTypeID="2" />\n</TopLevel>'
    ok("toplevel count", toplevel_count(top) == 2)

    # 计划自洽（合成 donor/target，不碰真 VI）
    fake_target = {"flat_type_count": 3, "toplevel_count": 3, "present_types": ["Void", "Function"]}
    fake = {
        "schema": SCHEMA, "target_vi": "t.vi", "donor_vi": "d.vi",
        "target": fake_target,
        "rows": [
            {"kind": "Boolean", "status": "APPENDABLE", "flat_type_id": 3, "toplevel_index": 3,
             "vctp_entry": '<TypeDesc Type="Boolean" Format="inline" />', "needs_heap": False},
            {"kind": "String", "status": "NEEDS_HEAP_ENTRY", "flat_type_id": 4, "toplevel_index": 4,
             "vctp_entry": '<TypeDesc Type="String" Format="inline" />', "needs_heap": True},
        ],
        "counts": {"appendable": 1, "need_heap": 1, "missing": 0, "total": 2},
        "verdict": "PARTIAL", "offline_ceiling": "追加类型后能否被 LabVIEW 加载必须真机验",
    }
    ok("check 对自洽计划无问题", check(fake) == [])
    bad = json.loads(json.dumps(fake))
    bad["rows"][1]["flat_type_id"] = 7
    ok("check 抓不连续索引", bool(check(bad)))
    bad2 = json.loads(json.dumps(fake))
    bad2["rows"][0]["vctp_entry"] = '<TypeDesc Type="Boolean"><TypeDesc TypeID="0" /></TypeDesc>'
    ok("check 抓叶子含子条目", bool(check(bad2)))

    ok("render 有标题", render(fake).startswith("# 类型追加计划"))
    ok("render 含离线天花板", "加载" in render(fake))

    n_pass = sum(1 for _, c in checks if c)
    for name, cond in checks:
        print(("  ok   " if cond else "  FAIL ") + name)
    print("TYPE_APPEND_SELFTEST=%s %d/%d" % ("PASS" if n_pass == len(checks) else "FAIL", n_pass, len(checks)))
    return EXIT_OK if n_pass == len(checks) else EXIT_ISSUES


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="VI 类型表追加计划（离线、只读）")
    ap.add_argument("--target-vi", type=Path)
    ap.add_argument("--donor-vi", type=Path)
    ap.add_argument("--kind", action="append", default=[], help="只关心这些类型（可重复）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", type=Path, help="计划写到文件（.json 或 .md）")
    ap.add_argument("--check", action="store_true", help="对已产出的计划做自洽检查")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not (args.target_vi and args.donor_vi):
        ap.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        doc = plan(args.target_vi, args.donor_vi, args.kind or None)
    except (AppendError, OSError, subprocess.SubprocessError) as exc:  # noqa: BLE001
        print("TYPE_APPEND_PLAN=ERROR %s" % exc, file=sys.stderr)
        return EXIT_PRECOND

    problems = check(doc)
    doc["problems"] = problems
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        if args.out.suffix.lower() == ".md":
            args.out.write_text(render(doc), encoding="utf-8")
        else:
            args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print(render(doc))
    c = doc["counts"]
    print("TYPE_APPEND_PLAN=%s appendable=%d need_heap=%d missing=%d total=%d problems=%d" % (
        doc["verdict"], c["appendable"], c["need_heap"], c["missing"], c["total"], len(problems)))
    if problems:
        return EXIT_ISSUES
    return EXIT_OK if doc["verdict"] != "BLOCKED" else EXIT_ISSUES


if __name__ == "__main__":
    raise SystemExit(main())
