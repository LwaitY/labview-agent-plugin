"""离线试写：把 `tools/type_append.py` 的计划真正写进一份**副本** VI，并读回验证。

设计约束（与 D-018 / D-043 一致）：

* **只写 `gen/tmp/`**：目标 VI 会被复制到 `gen/tmp/`，仓库里的模板一个字节都不改；
* **只做能自证的事**：写完用 `readRSRC -c` 重建 `.vi`，再用 `tools/vi_ir.py --types` 读回，
  断言"新类型确实在类型表里、旧类型没丢、数量对得上"；
* **不宣称能加载**：LabVIEW 能否加载仍然只能真机验（`docs/review/TYPE_APPEND_EXPERIMENT.md`）。
  所以本工具输出 `TYPE_APPEND_APPLY=WRITTEN`，绝不输出 PASS/OK 之类"已验证"口径。

DTHP 的真实语义（round 74 实测，纠正之前"堆字节离线看不见"的猜测）：
`<DTHP>` 里**没有字节**，只有一张映射说明——`<TypeDescSlice IndexShift="3" Count="6" />`
表示"堆 TypeID 1..6 对应 Consolidated TypeID 3..8"，即
`Count = 最大 TopLevel 索引 - IndexShift + 1`。所以追加类型时只需改 `Count` 与注释，不涉及二进制。

用法：

    python -X utf8 tools/type_append_apply.py --target-vi gen/templates/skeleton_io.vi \
        --donor-vi "<LabVIEW>/vi.lib/Platform/system.llb/System Exec.vi" --kind Boolean
    python -X utf8 tools/type_append_apply.py --selftest
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
GEN_TMP = REPO / "gen" / "tmp"
READ_RSRC = REPO / "lib" / "pylabview" / "pylabview" / "readRSRC.py"

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2
EXIT_PRECOND = 3

SCHEMA = "type-append-apply/1"
MAIN_SUFFIX_SKIP = ("_BDHb", "_FPHb", "_VITS", "_LVSR", "_ICON", "_LIvi", "_LIbd", "_BDEx",
                    "_FPEx", "_VPDP", "_LVSR_Field90")


def _env() -> dict:
    """readRSRC.py 需要能 import pylabview（仓库内自带 lib\\pylabview）。"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "lib" / "pylabview") + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


class ApplyError(Exception):
    """试写前置条件不满足。"""


def _load(name: str, filename: str):
    path = TOOLS / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - 文件损坏才会走到
        raise ApplyError("无法加载 %s" % path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


def _ta():
    return _load("_ta_apply", "type_append.py")


def find_main_xml(extract_dir: Path) -> Path:
    """提取目录里的主 XML（排除 `_FPHb.xml` 这类分块文件）。"""
    cands = [p for p in sorted(extract_dir.glob("*.xml"))
             if not any(p.stem.endswith(sfx) for sfx in MAIN_SUFFIX_SKIP)]
    if len(cands) != 1:
        raise ApplyError("提取目录里找不到唯一主 XML：%s（候选 %s）" % (extract_dir, [c.name for c in cands]))
    return cands[0]


def _slice_info(text: str) -> dict:
    ta = _ta()
    i = text.find("<DTHP")
    j = text.find("</DTHP>")
    if i < 0 or j < 0:
        raise ApplyError("找不到 DTHP 段")
    seg = text[i:j]
    import re
    m = re.search(r'<TypeDescSlice IndexShift="(\d+)" Count="(\d+)"', seg)
    if not m:
        raise ApplyError("DTHP 里没有 TypeDescSlice")
    return {"shift": int(m.group(1)), "count": int(m.group(2)),
            "toplevel_max": max(ta.toplevel_map(text)) if ta.toplevel_map(text) else 0}


def _with_label(entry: str, label: str | None) -> str:
    """把 `<TypeDesc ... />` 的 Label 换成给定名字（None = 保持无 Label）。"""
    if not label:
        return entry
    import re
    esc = label.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    if re.search(r'Label="[^"]*"', entry):
        return re.sub(r'Label="[^"]*"', 'Label="%s"' % esc, entry, count=1)
    return entry.replace("/>", ' Label="%s" />' % esc, 1)


def patch_main(text: str, rows: list[dict], label: str | None = None) -> tuple[str, dict]:
    """把计划里的类型写进主 XML 文本（纯字符串操作，不解析 XML，保留原格式）。"""
    ta = _ta()
    todo = [r for r in rows if r["status"] in ("APPENDABLE", "NEEDS_HEAP_ENTRY")]
    if not todo:
        raise ApplyError("没有可追加的类型（全部 ALREADY_PRESENT / NEEDS_CHILD_TYPES / MISSING）")
    tops = ta.toplevel_map(text)
    info = _slice_info(text)
    shift = info["shift"]
    next_index = (max(tops) + 1) if tops else 1
    vctp_lines: list[str] = []
    top_lines: list[str] = []
    heap_comments: list[str] = []
    added: list[dict] = []
    for row in todo:
        vctp_lines.append("      " + _with_label((row["vctp_entry"] or "").strip(), label))
        n_indices = int(row.get("toplevel_indices_needed") or 0)
        if n_indices <= 0:
            raise ApplyError("%s 在 donor 里没有 TopLevel 索引，无法照抄" % row["kind"])
        indices = []
        for _ in range(n_indices):
            top_lines.append('        <TypeDesc Index="%d" FlatTypeID="%d" />'
                             % (next_index, int(row["flat_type_id"])))
            indices.append(next_index)
            if row.get("needs_heap"):
                heap_comments.append("      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->"
                                     % (next_index - shift + 1, next_index, row["kind"]))
            next_index += 1
        added.append({"kind": row["kind"], "flat_type_id": int(row["flat_type_id"]),
                      "toplevel_indices": indices, "needs_heap": bool(row.get("needs_heap"))})

    # 1) VCTP：新条目插在 <TopLevel> 之前
    anchor = text.find("<TopLevel")
    if anchor < 0:
        raise ApplyError("VCTP 里找不到 TopLevel")
    line_start = text.rfind("\n", 0, anchor) + 1
    text = text[:line_start] + "\n".join(vctp_lines) + "\n" + text[line_start:]

    # 2) TopLevel：新索引插在 </TopLevel> 之前
    close = text.find("</TopLevel>")
    close_line = text.rfind("\n", 0, close) + 1
    text = text[:close_line] + "\n".join(top_lines) + "\n" + text[close_line:]

    # 3) DTHP：改 Count（不涉及字节），并把新堆记录写成注释
    new_max = next_index - 1
    new_count = new_max - shift + 1
    text = text.replace('<TypeDescSlice IndexShift="%d" Count="%d" />' % (shift, info["count"]),
                        '<TypeDescSlice IndexShift="%d" Count="%d" />' % (shift, new_count), 1)
    if heap_comments:
        slice_at = text.find('<TypeDescSlice IndexShift="%d" Count="%d" />' % (shift, new_count))
        slice_line = text.rfind("\n", 0, slice_at) + 1
        text = text[:slice_line] + "\n".join(heap_comments) + "\n" + text[slice_line:]

    return text, {"added": added, "dthp": {"shift": shift, "count_before": info["count"],
                                           "count_after": new_count,
                                           "toplevel_max_after": new_max}}


def _extract_once(vi: Path, outdir: Path) -> Path:
    """跑 readRSRC 提取；`-x` 没有 `-o`，输出落在"当前目录/<VI 名>/"。"""
    if not READ_RSRC.is_file():
        raise ApplyError("找不到 readRSRC.py：%s" % READ_RSRC)
    outdir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(vi, outdir / vi.name)
    proc = subprocess.run([sys.executable, "-X", "utf8", str(READ_RSRC), "-x", "-i", vi.name],
                          cwd=str(outdir), capture_output=True, text=True, env=_env(),
                          encoding="utf-8", errors="replace", timeout=600)
    if proc.returncode != 0:
        raise ApplyError("提取失败 rc=%d：%s" % (proc.returncode, (proc.stderr or proc.stdout)[-400:]))
    if not (outdir / (vi.stem + ".xml")).is_file():
        raise ApplyError("提取后没有主 XML：%s" % (outdir / (vi.stem + ".xml")))
    return outdir


def _rebuild(main_xml: Path, out_vi: Path) -> None:
    proc = subprocess.run([sys.executable, "-X", "utf8", str(READ_RSRC), "-c",
                           "-m", str(main_xml), "-i", str(out_vi)],
                          capture_output=True, text=True, env=_env(),
                          encoding="utf-8", errors="replace", timeout=600)
    if proc.returncode != 0 or not out_vi.is_file():
        raise ApplyError("重建失败 rc=%d：%s" % (proc.returncode,
                                                (proc.stderr or proc.stdout)[-400:]))


def _types_of(vi: Path) -> dict:
    vi_ir = _load("_vi_ir_ta", "vi_ir.py")
    return vi_ir.analyze(vi, with_types=True)


def _type_list(analysis: dict) -> list:
    """vi_ir.analyze(with_types=True) 的 types 是 dict（含 `types` 列表与 `count`）。"""
    t = analysis.get("types") or {}
    if isinstance(t, dict):
        return list(t.get("types") or [])
    return list(t)


def _count_of(analysis: dict) -> int:
    t = analysis.get("types") or {}
    if isinstance(t, dict) and t.get("count") is not None:
        return int(t["count"])
    return len(_type_list(analysis))


def _kinds_of(analysis: dict) -> set[str]:
    out = set()
    for item in _type_list(analysis):
        if isinstance(item, dict):
            kind = item.get("type") or item.get("label")
            if kind:
                out.add(str(kind))
    return out


def apply_append(target_vi: Path, donor_vi: Path, kinds: list[str], tag: str | None = None,
                 label: str | None = None, allow_duplicate: bool = False) -> dict:
    """在目标 VI 的副本上追加类型，重建并读回验证。**不修改仓库里的任何模板。**"""
    target_vi = Path(target_vi).resolve()
    donor_vi = Path(donor_vi).resolve()
    if not target_vi.is_file():
        raise ApplyError("目标 VI 不存在：%s" % target_vi)
    if not donor_vi.is_file():
        raise ApplyError("donor VI 不存在：%s" % donor_vi)

    ta = _ta()
    doc = ta.plan(target_vi, donor_vi, kinds or None)
    wanted = set(kinds or [r["kind"] for r in doc["rows"]])
    rows = [r for r in doc["rows"] if r["kind"] in wanted]
    if not rows:
        raise ApplyError("计划里没有这些类型：%s" % sorted(wanted))
    if allow_duplicate:
        # 实验路径（D-052）：把已存在的 kind 强制当成 APPENDABLE，写第二条"同签名、不同 Label"的条目。
        # 字段必须来自 donor 实测（donor_shapes），不能按类型名猜。
        dup = _load("_dup_ta", "type_append_dup.py")
        shapes = ta.donor_shapes(find_main_xml(_extract_once(donor_vi, GEN_TMP / "dupdonor")))
        rows, _forced = dup.force_appendable(rows, sorted(wanted), shapes)

    work = GEN_TMP / ("tapply_" + (tag or uuid.uuid4().hex[:8]))
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    before = _types_of(target_vi)
    before_kinds = sorted(_kinds_of(before))

    ext = _extract_once(target_vi, work / "src")
    main_xml = find_main_xml(ext)
    text = main_xml.read_text(encoding="utf-8", errors="replace")
    patched, summary = patch_main(text, rows, label)
    main_xml.write_text(patched, encoding="utf-8")

    out_vi = work / (target_vi.stem + "_patched.vi")
    _rebuild(main_xml, out_vi)

    after = _types_of(out_vi)
    after_kinds = sorted(_kinds_of(after))
    added_kinds = [a["kind"] for a in summary["added"]]
    missing = [k for k in added_kinds if k not in after_kinds]
    lost = [k for k in before_kinds if k not in after_kinds]
    grew = int(_count_of(after)) - int(_count_of(before))
    expect_grew = len(summary["added"])

    problems = []
    if missing:
        problems.append("读回里没有新类型：%s" % missing)
    if lost:
        problems.append("读回里丢了原类型：%s" % lost)
    if grew != expect_grew:
        problems.append("类型条目数变化不对：before=%s after=%s 期望 +%d"
                        % (_count_of(before), _count_of(after), expect_grew))

    return {"schema": SCHEMA, "target_vi": str(target_vi), "donor_vi": str(donor_vi),
            "work_dir": str(work), "patched_vi": str(out_vi), "main_xml": str(main_xml),
            "added": summary["added"], "dthp": summary["dthp"],
            "types_before": {"count": _count_of(before), "kinds": before_kinds},
            "types_after": {"count": _count_of(after), "kinds": after_kinds},
            "grew": grew, "problems": problems,
            "caveat": "只证明 XML 写进去且能重建/读回；能否被 LabVIEW 加载必须真机验"}


def render(doc: dict) -> str:
    lines = ["# 类型追加试写（离线，副本）", "",
             "- 目标：`%s`" % doc["target_vi"],
             "- donor：`%s`" % doc["donor_vi"],
             "- 产物：`%s`" % doc["patched_vi"],
             "", "| 类型 | FlatTypeID | 新 TopLevel 索引 | 要堆记录 |", "|---|---|---|---|"]
    for a in doc["added"]:
        lines.append("| %s | %s | %s | %s |" % (a["kind"], a["flat_type_id"],
                                                ", ".join(str(i) for i in a["toplevel_indices"]),
                                                "是" if a["needs_heap"] else "否"))
    d = doc["dthp"]
    lines += ["", "DTHP：`IndexShift=%d`，`Count %d → %d`（最大 TopLevel 索引 %d）"
              % (d["shift"], d["count_before"], d["count_after"], d["toplevel_max_after"]),
              "", "读回：类型条目 %s → %s（+%s）" % (doc["types_before"]["count"],
                                                 doc["types_after"]["count"], doc["grew"]),
              "", "> %s" % doc["caveat"]]
    if doc["problems"]:
        lines += ["", "## 问题", ""] + ["- %s" % p for p in doc["problems"]]
    return "\n".join(lines) + "\n"


def _selftest() -> int:
    ok = 0
    fail = 0
    checks: list[tuple[str, bool]] = []
    fake_rows = [{"kind": "Boolean", "status": "NEEDS_HEAP_ENTRY", "flat_type_id": 14,
                  "vctp_entry": '<TypeDesc Type="Boolean" Prop1="0" Format="inline" />',
                  "toplevel_indices_needed": 2, "needs_heap": True}]
    text = ('<VCTP><Section Index="0" Format="inline">\n'
            '      <TypeDesc Type="NumFloat64" Prop1="0" Format="inline" />\n'
            '      <TopLevel>\n'
            '        <TypeDesc Index="1" FlatTypeID="1" />\n'
            '        <TypeDesc Index="2" FlatTypeID="1" />\n'
            '      </TopLevel>\n'
            '      </Section>\n'
            '    </VCTP>\n'
            '<DTHP><Section Index="0" Format="inline">\n'
            '      <TypeDescSlice IndexShift="3" Count="0" />\n'
            '      </Section></DTHP>')
    patched, summary = patch_main(text, fake_rows)
    checks.append(("新 VCTP 条目落在 TopLevel 之前",
                   patched.find('Type="Boolean"') < patched.find("<TopLevel")))
    checks.append(("新增 2 个 TopLevel 索引", summary["added"][0]["toplevel_indices"] == [3, 4]))
    checks.append(("DTHP Count 按 IndexShift 重算", summary["dthp"]["count_after"] == 2))
    checks.append(("堆注释写了两条", patched.count("Heap TypeID") == 2))
    checks.append(("原条目没被删", 'Type="NumFloat64"' in patched))
    checks.append(("Count 文本已更新", 'Count="2"' in patched and 'Count="0"' not in patched))
    checks.append(("render 有表头", "| 类型 | FlatTypeID |" in render({
        "target_vi": "t", "donor_vi": "d", "patched_vi": "p",
        "added": summary["added"], "dthp": summary["dthp"],
        "types_before": {"count": 6}, "types_after": {"count": 8}, "grew": 2,
        "problems": [], "caveat": "x"})))
    checks.append(("没有可追加类型时抛错", _raises(ApplyError, patch_main, text,
                                                  [{"kind": "NumFloat64", "status": "ALREADY_PRESENT"}])))

    for name, good in checks:
        if good:
            ok += 1
            print("  ok   %s" % name)
        else:
            fail += 1
            print("  FAIL %s" % name)
    print("TYPE_APPEND_APPLY_SELFTEST=%s %d/%d" % ("PASS" if fail == 0 else "FAIL", ok, ok + fail))
    return EXIT_OK if fail == 0 else EXIT_ISSUES


def _raises(exc, fn, *a, **kw) -> bool:
    try:
        fn(*a, **kw)
    except exc:
        return True
    except Exception:  # noqa: BLE001
        return False
    return False


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="离线试写：往副本 VI 追加类型并读回验证")
    ap.add_argument("--target-vi", type=Path)
    ap.add_argument("--donor-vi", type=Path)
    ap.add_argument("--kind", action="append", default=[])
    ap.add_argument("--tag", help="工作目录后缀（便于定位产物）")
    ap.add_argument("--label", help="给新类型条目写 Control/Indicator 名（FP 克隆用；ASCII 更安全）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    if not (args.target_vi and args.donor_vi):
        ap.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        doc = apply_append(args.target_vi, args.donor_vi, args.kind, args.tag, args.label)
    except (ApplyError, OSError, subprocess.SubprocessError) as exc:  # noqa: BLE001
        print("TYPE_APPEND_APPLY=ERROR %s" % exc, file=sys.stderr)
        return EXIT_PRECOND
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        if args.out.suffix.lower() == ".md":
            args.out.write_text(render(doc), encoding="utf-8")
        else:
            args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(doc, ensure_ascii=False, indent=2) if args.json else render(doc))
    print("TYPE_APPEND_APPLY=%s added=%d grew=%s problems=%d patched=%s" % (
        "WRITTEN" if not doc["problems"] else "ISSUES",
        len(doc["added"]), doc["grew"], len(doc["problems"]), doc["patched_vi"]))
    return EXIT_OK if not doc["problems"] else EXIT_ISSUES


if __name__ == "__main__":
    raise SystemExit(main())
