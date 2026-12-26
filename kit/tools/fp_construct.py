#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fp_construct —— 把 fp_assemble 拼好的 XML 写回真 .vi（离线，不需要 LabVIEW）。

D-036 的最后一步：`fp_assemble` 产出的是 patched XML 片段；这里负责

    目标 VI → 提取 → 用 patched 块覆盖 → readRSRC -c 重建 → **再提取** → 逐块比对

验收口径（诚实版）：

* **OK**：重建出的 .vi 被 readRSRC 再提取后，我们写进去的 FPHb/BDHb
  **归一化结构逐节点一致**（忽略缩进与属性顺序），且计数/uid/类型引用不变量全过。
  这只证明"pylabview 能把我们的 XML 原样写进去、原样读回来"，
  **不证明 LabVIEW 能加载它**——加载只能在真机上验（D-001/D-037）。
* **MISMATCH**：重建成功但读回来的东西和写进去的不一样（写盘层丢信息）。
* **BLOCKED**：需要改主 XML（VCTP/TopLevel/DTHP）的情形——本工具 v0 不做，
  因为那属于 TypeDesc 表结构改写，先要 D-037 的槽位语义定论。

用法：
    python -X utf8 tools\\fp_construct.py --target-vi gen\\templates\\skeleton_io.vi \\
        --assembly gen\\tmp\\<assembly out dir> --out gen\\tmp\\constructed.vi

    python -X utf8 tools\\fp_construct.py --selftest
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GEN_DIR = REPO / "gen"
GEN_TMP = GEN_DIR / "tmp"
PYLABVIEW_DIR = REPO / "lib" / "pylabview"
READRSRC = PYLABVIEW_DIR / "pylabview" / "readRSRC.py"
SCHEMA = "fp-construct/1"

EXIT_OK, EXIT_MISMATCH, EXIT_USAGE, EXIT_BLOCKED = 0, 1, 2, 3


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / filename)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _assemble():
    return _load("fp_assemble_mod", "fp_assemble.py")


class ConstructError(Exception):
    """策略性失败（不可继续），与单次重建失败区分开。"""


def _env():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PYLABVIEW_DIR)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _run(args, log_path: Path, timeout: float = 600.0):
    try:
        r = subprocess.run(
            [sys.executable, "-X", "utf8", str(READRSRC)] + args,
            cwd=str(PYLABVIEW_DIR), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, env=_env(),
        )
        rc, out, err = r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        rc, out, err = -1, "", "TIMEOUT %.0fs" % timeout
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        "cmd: python %s\nrc: %d\n--- stdout ---\n%s\n--- stderr ---\n%s\n" % (
            " ".join(args), rc, out, err), encoding="utf-8")
    return rc, out + "\n" + err


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _find_block(dir_path: Path, marker: str) -> Path | None:
    for p in sorted(dir_path.iterdir()):
        if p.is_file() and p.name.endswith(marker):
            return p
    return None


def _counts(xml_path: Path) -> dict:
    """回读三类列表的 elements 与真实子元素数。"""
    out = {}
    try:
        root = ET.parse(str(xml_path)).getroot()
    except ET.ParseError as ex:  # noqa: BLE001
        return {"parse_error": str(ex)}
    for tag in ("zPlaneList", "ddoList", "termList"):
        for el in root.iter(tag):
            declared = el.get("elements")
            if declared is None:
                continue
            out[tag] = {"declared": int(declared), "actual": len(list(el)),
                        "ok": int(declared) == len(list(el))}
            break
    return out


UID_DEF = re.compile(r'<SL__arrayElement class="([^"]+)" uid="(\d+)"')


def _canonical(path: Path):
    """归一化结构指纹：忽略缩进/属性顺序/空白，只比"结构 + 值"。

    为什么不用字节比较：readRSRC 写回时会重排缩进（我们拼的块是 8 空格缩进，
    它写的是自己的一套），字节必然不同，但结构应当一致。字节比较会制造
    "假红"，而假红比漏红更伤——它让人开始不信门禁。
    """
    root = ET.parse(str(path)).getroot()

    def norm(el):
        text = (el.text or "").strip()
        kids = tuple(norm(c) for c in el)
        return (el.tag, tuple(sorted(el.attrib.items())), text, kids)

    return norm(root)


def _first_diff(a, b, path=""):
    """返回第一个结构差异的可读描述（便于定位），无差异返回 None。"""
    tag_a, attr_a, text_a, kids_a = a
    tag_b, attr_b, text_b, kids_b = b
    here = path + "/" + str(tag_a)
    if tag_a != tag_b:
        return "%s: tag %r != %r" % (here, tag_a, tag_b)
    if attr_a != attr_b:
        return "%s: attrs %s != %s" % (here, dict(attr_a), dict(attr_b))
    if text_a != text_b:
        return "%s: text %r != %r" % (here, text_a[:40], text_b[:40])
    if len(kids_a) != len(kids_b):
        return "%s: children %d != %d" % (here, len(kids_a), len(kids_b))
    for ka, kb in zip(kids_a, kids_b, strict=False):
        d = _first_diff(ka, kb, here)
        if d:
            return d
    return None



def _uid_defs(xml_path: Path) -> list:
    """定义型 uid（列表项开标签），不是引用。"""
    text = xml_path.read_text(encoding="utf-8", errors="replace")
    return [(m.group(1), int(m.group(2))) for m in UID_DEF.finditer(text)]


def _types_entries(assembly_dir: Path) -> list[str]:
    """装配目录 `types.xml` 里每条 `<TypeDesc .../>` 原文（含 Label）。"""
    path = assembly_dir / "types.xml"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    return [ln.strip() for ln in text.splitlines() if ln.strip().startswith("<TypeDesc")]


def patch_appended(main_xml: Path, assembly_dir: Path, appended: list) -> dict:
    """把装配计划里"要追加的类型"真正写进主 XML（VCTP + TopLevel + DTHP 计数）。

    DTHP 没有字节，只是 `<TypeDescSlice IndexShift Count>` 映射：`Count = 最大 TopLevel 索引 - IndexShift + 1`。
    """
    text = main_xml.read_text(encoding="utf-8", errors="replace")
    entries = _types_entries(assembly_dir)
    if len(entries) < len(appended):
        raise ConstructError("types.xml 条目数(%d)少于要追加的类型数(%d)" % (len(entries), len(appended)))
    # 现有 FlatTypeID 数 = VCTP 里 TypeDesc 条目数（0 基连续）
    vctp_start = text.find("<VCTP")
    top_start = text.find("<TopLevel")
    if vctp_start < 0 or top_start < 0:
        raise ConstructError("主 XML 里找不到 VCTP/TopLevel")
    import re as _re2
    top_seg = text[top_start:text.find("</TopLevel>")]
    pairs = _re2.findall(r'<TypeDesc Index="(\d+)" FlatTypeID="(\d+)"', top_seg)
    indices = sorted(int(a) for a, _ in pairs)
    # FlatTypeID 是 **VCTP 条目序号**（0 基连续），不是 TopLevel 里出现过的最大值
    # （TopLevel 可能有指向别处的条目，用 max+1 会算出 15 这种不存在的号 —— wave-57 实测踩过）
    existing = len(_re2.findall(r'<TypeDesc Type=', text[vctp_start:top_start]))
    next_index = (indices[-1] + 1) if indices else 1

    vctp_lines, top_lines, heap_lines, rows = [], [], [], []
    ft = existing
    for i, item in enumerate(appended):
        entry = entries[i]
        if 'Label="' not in entry:
            label = item.get("label")
            if label:
                esc = (label.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;"))
                entry = entry.replace("/>", ' Label="%s" />' % esc, 1)
        idx = int(item.get("index") or next_index)
        vctp_lines.append("      " + entry)
        top_lines.append('        <TypeDesc Index="%d" FlatTypeID="%d" />' % (idx, ft))
        heap_lines.append("      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->"
                          % (idx - _slice_shift(text) + 1, idx, item.get("type") or "?"))
        rows.append({"index": idx, "flat_type_id": ft, "type": item.get("type"),
                     "label": item.get("label")})
        ft += 1
        next_index = max(next_index, idx + 1)

    # 1) VCTP 追加条目（插在 <TopLevel> 前）
    line_start = text.rfind("\n", 0, top_start) + 1
    text = text[:line_start] + "\n".join(vctp_lines) + "\n" + text[line_start:]
    # 2) TopLevel 追加索引（插在 </TopLevel> 前）
    close = text.find("</TopLevel>")
    close_line = text.rfind("\n", 0, close) + 1
    text = text[:close_line] + "\n".join(top_lines) + "\n" + text[close_line:]
    # 3) DTHP：**整块重建**，不做增量
    # 只补注释/只改 Count 都会留下"堆号多于类型表"的残余（wave-70 的 fpsane 崩溃就是这种）：
    # LabVIEW 的 ReportInsanities 会按 heap 1..Count 逐个取类型，取到表尾之外即判致命 insanity。
    # 重建规则（来自真实文件 skeleton_io.vi / System Exec.vi 的一致形状）：
    #   heap k 的 consolidated 号 = k + IndexShift - 1，k 从 1 到 M，M = VCTP 条目数 - IndexShift + 1
    text, dthp = rewrite_dthp(text)
    main_xml.write_text(text, encoding="utf-8")
    return {"rows": rows, "dthp_count": dthp["count"], "dthp_shift": dthp["shift"]}


def rewrite_dthp(text: str) -> tuple:
    """按 VCTP 条目数重写 DTHP 的 heap 注释与 `<TypeDescSlice>`，使其自洽。

    这是 `fpsane.cpp` 那类堆自检的前提：`Count` 必须等于"堆条目个数"，
    且每条的 consolidated 号不得超过 VCTP 条目数。
    """
    import re as _re

    vctp_start = text.find("<VCTP")
    top_start = text.find("<TopLevel")
    if vctp_start < 0 or top_start < 0:
        raise ConstructError("主 XML 里找不到 VCTP/TopLevel")
    entries = len(_re.findall(r"<TypeDesc Type=", text[vctp_start:top_start]))
    shift = _slice_shift(text)
    count = entries - shift + 1
    if count < 0:
        raise ConstructError("VCTP 条目数(%d)少于 IndexShift(%d)" % (entries, shift))

    # 保留已有的 kind 标注（按 consolidated 号对齐），没有就不写后缀
    kinds = {}
    for m in _re.finditer(r"Heap TypeID\s+(\d+)\s*=\s*Consolidated TypeID\s+(\d+):\s*(\S+)", text):
        kinds[int(m.group(2))] = m.group(3)

    lines = []
    for k in range(1, count + 1):
        consolidated = k + shift - 1
        kind = kinds.get(consolidated)
        if kind:
            lines.append(
                "      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->"
                % (k, consolidated, kind)
            )
        else:
            lines.append(
                "      <!-- Heap TypeID %2d = Consolidated TypeID %2d -->" % (k, consolidated)
            )
    lines.append('      <TypeDescSlice IndexShift="%d" Count="%d" />' % (shift, count))

    dthp_m = _re.search(r"(<DTHP[^>]*>)(.*?)(</DTHP>)", text, _re.S)
    if not dthp_m:
        raise ConstructError("主 XML 里找不到 DTHP")
    body = dthp_m.group(2)
    # 只替换 Section 里"注释 + TypeDescSlice"那段，保留 Section 标签本身
    sec_m = _re.search(r"(<Section[^>]*>)(.*?)(</Section>)", body, _re.S)
    if sec_m:
        new_sec = sec_m.group(1) + "\n" + "\n".join(lines) + "\n      " + sec_m.group(3)
        body = body[: sec_m.start()] + new_sec + body[sec_m.end() :]
    else:
        body = "\n" + "\n".join(lines) + "\n    "
    text = text[: dthp_m.start(2)] + body + text[dthp_m.end(2) :]
    return text, {"count": count, "shift": shift, "entries": entries}


def _slice_shift(text: str) -> int:
    import re as _re
    m = _re.search(r'<TypeDescSlice IndexShift="(\d+)"', text)
    return int(m.group(1)) if m else 3


def construct(target_vi, assembly_dir, out_vi, work_dir=None, timeout=600.0,
              allow_append=False):
    """执行一次"写回 + 再提取"闭环，返回 report dict。"""
    target_vi = Path(target_vi)
    assembly_dir = Path(assembly_dir)
    out_vi = Path(out_vi)
    if not target_vi.is_file():
        raise ConstructError("目标 VI 不存在：%s" % target_vi)
    if not (assembly_dir / "assembly.json").is_file():
        raise ConstructError("装配目录缺 assembly.json：%s" % assembly_dir)

    plan = json.loads((assembly_dir / "assembly.json").read_text(encoding="utf-8"))
    rows = [r for r in plan.get("rows", []) if r.get("status") == "ASSEMBLED"]
    appended = plan.get("toplevel_appended") or []
    work = Path(work_dir) if work_dir else (GEN_TMP / ("fc_" + os.urandom(4).hex()))
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    report = {"schema": SCHEMA, "target_vi": str(target_vi), "out_vi": str(out_vi),
              "assembly_dir": str(assembly_dir), "picked": [r.get("pick") for r in rows],
              "status": "OK", "problems": [], "blocks": {}, "counts": {},
              "verdict": None, "note": ""}

    # 1) 提取目标 VI
    ex1 = work / "ex1"
    ex1.mkdir()
    rc1, log1 = _run(["-i", str(target_vi), "-x", "-m", str(ex1 / "t.xml"), "-v"],
                     work / "extract.log", timeout)
    report["extract_rc"] = rc1
    if not (ex1 / "t.xml").is_file():
        report["status"] = "BLOCKED"
        report["problems"].append("EXTRACT_FAILED rc=%d（%s）" % (rc1, log1.strip()[-200:]))
        report["verdict"] = "FP_CONSTRUCT=BLOCKED"
        return report

    # 1b) 装配计划要求追加类型：默认仍然 BLOCKED（v0 语义不变）；`allow_append=True` 才真补。
    #     实测（wave-56）补出来的控件其 fPDCO 类型仍读不回，见 docs/review/FP_NEW_KIND_CHAIN.md。
    if appended and not allow_append:
        report["status"] = "BLOCKED"
        report["problems"].append(
            "NEEDS_MAIN_XML_PATCH：需要往 VCTP/TopLevel/DTHP 追加 %d 条类型条目；"
            "传 allow_append=True（CLI --append-types）才试写，且试写结果尚未被真机验证" % len(appended))
        report["verdict"] = "FP_CONSTRUCT=BLOCKED"
        return report
    if appended:
        try:
            report["main_patch"] = patch_appended(ex1 / "t.xml", assembly_dir, appended)
        except ConstructError as exc:
            report["status"] = "BLOCKED"
            report["problems"].append("MAIN_XML_PATCH_FAILED：%s" % exc)
            report["verdict"] = "FP_CONSTRUCT=BLOCKED"
            return report

    # 2) 用 patched 块覆盖
    fp_src = _find_block(assembly_dir, "FPHb_patched.xml")
    bd_src = _find_block(assembly_dir, "BDHb_patched.xml")
    if not fp_src or not bd_src:
        raise ConstructError("装配目录缺 patched FPHb/BDHb")
    shutil.copyfile(fp_src, ex1 / "t_FPHb.xml")
    shutil.copyfile(bd_src, ex1 / "t_BDHb.xml")
    report["written"] = {"FPHb": fp_src.name, "BDHb": bd_src.name}

    # 3) 重建
    out_vi.parent.mkdir(parents=True, exist_ok=True)
    rc2, log2 = _run(["-c", "-m", str(ex1 / "t.xml"), "-i", str(out_vi)],
                     work / "rebuild.log", timeout)
    report["rebuild_rc"] = rc2
    if not out_vi.is_file():
        report["status"] = "BLOCKED"
        report["problems"].append("REBUILD_FAILED rc=%d（%s）" % (rc2, log2.strip()[-200:]))
        report["verdict"] = "FP_CONSTRUCT=BLOCKED"
        return report
    report["vi_size"] = out_vi.stat().st_size

    # 4) 再提取（验收：读回来的必须等于写进去的）
    ex2 = work / "ex2"
    ex2.mkdir()
    rc3, log3 = _run(["-i", str(out_vi), "-x", "-m", str(ex2 / "r.xml"), "-v"],
                     work / "reextract.log", timeout)
    report["reextract_rc"] = rc3
    r_fp = ex2 / "r_FPHb.xml"
    r_bd = ex2 / "r_BDHb.xml"
    if not r_fp.is_file() or not r_bd.is_file():
        report["status"] = "BLOCKED"
        report["problems"].append("REEXTRACT_MISSING rc=%d" % rc3)
        report["verdict"] = "FP_CONSTRUCT=BLOCKED"
        return report

    for name, wrote, read in (("FPHb", ex1 / "t_FPHb.xml", r_fp),
                              ("BDHb", ex1 / "t_BDHb.xml", r_bd)):
        a, b = _sha(wrote), _sha(read)
        try:
            ca, cb = _canonical(wrote), _canonical(read)
            same = ca == cb
            diff = None if same else _first_diff(ca, cb)
        except ET.ParseError as ex:  # noqa: BLE001
            same, diff = False, "PARSE_ERROR %s" % ex
        report["blocks"][name] = {
            "wrote_sha256": a[:16], "read_sha256": b[:16],
            "byte_equal": a == b, "same": same, "first_diff": diff}
        if not same:
            report["problems"].append("%s_ROUNDTRIP_DIFF %s" % (name, diff))

    # 5) 不变量：计数 + uid 不重复（跨两文件也不许撞）
    seen, dups = {}, []
    for name, path in (("FPHb", r_fp), ("BDHb", r_bd)):
        report["counts"][name] = _counts(path)
        for tag, c in report["counts"][name].items():
            if isinstance(c, dict) and not c.get("ok", True):
                report["problems"].append("%s_%s_COUNT_MISMATCH(declared=%s,actual=%s)" % (
                    name, tag, c["declared"], c["actual"]))
        for cls, uid in _uid_defs(path):
            key = uid
            if key in seen:
                dups.append((uid, seen[key], (name, cls)))
            seen[key] = (name, cls)
    report["uid_definitions"] = len(seen)
    if dups:
        report["problems"].append("UID_DUPLICATE %s" % (dups[:5],))

    # 6) 控件仍在（patched 里的每个新 uid 都能在回读里找到）
    missing = [r["new_uid"] for r in rows
               if r.get("new_uid") and r["new_uid"] not in seen]
    if missing:
        report["problems"].append("CONTROL_LOST %s" % (missing[:8],))

    report["status"] = "OK" if not report["problems"] else "MISMATCH"
    report["verdict"] = "FP_CONSTRUCT=%s" % report["status"]
    report["note"] = (
        "OK 只证明 readRSRC 能原样写回并原样读回我们拼的块；"
        "LabVIEW 能否加载/显示仍需真机 save_vi 回读（D-001/D-037）。")
    return report


def render(report: dict) -> str:
    lines = ["# fp_construct 报告（%s）" % report["schema"], ""]
    lines.append("| 项 | 值 |")
    lines.append("|---|---|")
    lines.append("| 目标 VI | `%s` |" % report["target_vi"])
    lines.append("| 装配目录 | `%s` |" % report["assembly_dir"])
    lines.append("| 产物 | `%s` |" % report["out_vi"])
    lines.append("| 结论 | **%s** |" % (report["verdict"] or "?"))
    lines.append("| 控件 | %s |" % (", ".join(map(str, report["picked"])) or "—"))
    for name, b in (report.get("blocks") or {}).items():
        lines.append("| %s 往返 | 结构%s（字节%s） |" % (
            name, "一致" if b["same"] else "**不一致**",
            "相同" if b.get("byte_equal") else "不同"))
    if report.get("problems"):
        lines += ["", "## 问题", ""] + ["- `%s`" % p for p in report["problems"]]
    if report.get("note"):
        lines += ["", "> " + report["note"]]
    return "\n".join(lines) + "\n"


def _selftest() -> int:
    checks = []

    def chk(name, cond):
        checks.append((name, bool(cond)))

    target = REPO / "gen" / "templates" / "sub_add_template.vi"
    chk("模板存在", target.is_file())
    chk("readRSRC 存在", READRSRC.is_file())
    # 缺目标 → 明确异常
    try:
        construct(REPO / "gen" / "templates" / "__nope__.vi", GEN_TMP, GEN_TMP / "x.vi")
        chk("缺目标应抛错", False)
    except ConstructError:
        chk("缺目标应抛错", True)
    # 缺 assembly.json → 明确异常
    try:
        construct(target, GEN_TMP, GEN_TMP / "x.vi")
        chk("缺装配应抛错", False)
    except ConstructError:
        chk("缺装配应抛错", True)
    # appended 非空 → BLOCKED 而不是硬写
    fake = GEN_TMP / ("fc_fake_" + os.urandom(3).hex())
    fake.mkdir(parents=True, exist_ok=True)
    (fake / "assembly.json").write_text(json.dumps({
        "schema": "fp-assembly/1", "rows": [], "toplevel_appended": [5]}), encoding="utf-8")
    rep = construct(target, fake, GEN_TMP / "x.vi")
    # 装配目录缺 types.xml 时"要追加类型"必须判 BLOCKED（能补才补，补不了要明说）
    chk("默认不补类型（仍 BLOCKED）",
        rep["status"] == "BLOCKED" and "NEEDS_MAIN_XML_PATCH" in " ".join(rep["problems"]))
    rep2 = construct(target, fake, GEN_TMP / "x2.vi", allow_append=True)
    chk("allow_append 且缺 types.xml → MAIN_XML_PATCH_FAILED",
        rep2["status"] == "BLOCKED" and "MAIN_XML_PATCH_FAILED" in " ".join(rep2["problems"]))
    chk("verdict 有前缀", rep["verdict"].startswith("FP_CONSTRUCT="))
    chk("render 有表格", "| 结论 |" in render(rep))

    ok = sum(1 for _, c in checks if c)
    for name, c in checks:
        print("[%s] %s" % ("PASS" if c else "FAIL", name))
    print("FP_CONSTRUCT_SELFTEST=%s %d/%d" % ("PASS" if ok == len(checks) else "FAIL",
                                              ok, len(checks)))
    return EXIT_OK if ok == len(checks) else EXIT_MISMATCH


def main(argv=None):
    ap = argparse.ArgumentParser(description="把 fp_assemble 的产物写回真 .vi（离线）")
    ap.add_argument("--target-vi")
    ap.add_argument("--assembly")
    ap.add_argument("--out")
    ap.add_argument("--work")
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out-md")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return _selftest()
    if not (a.target_vi and a.assembly and a.out):
        ap.print_help()
        return EXIT_USAGE
    try:
        rep = construct(a.target_vi, a.assembly, a.out, work_dir=a.work, timeout=a.timeout,
                        allow_append=getattr(a, "append_types", False))
    except ConstructError as ex:
        print("FP_CONSTRUCT=BLOCKED 原因：%s" % ex, file=sys.stderr)
        return EXIT_BLOCKED

    md = render(rep)
    if a.out_md:
        Path(a.out_md).write_text(md, encoding="utf-8")
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(md)
    print(rep["verdict"])
    if rep["status"] == "OK":
        return EXIT_OK
    if rep["status"] == "BLOCKED":
        return EXIT_BLOCKED
    return EXIT_MISMATCH


if __name__ == "__main__":
    sys.exit(main())
