"""FP 控件组装器（fp-assemble）：把 donor 控件拼成 target 的 FPHb/BDHb 片段。

这是 D-036 顺序里的第 2、3 步：`fp_clone_probe`（uid 计划）+ `vi_type_import`（类型编号）
之后，把三处对象真正拼到一起：

  * 前面板 `<fPDCO>`（含 `ddo`/`partsList`/`label`）→ 追加进 target 的 `zPlaneList`，
    并往 `ddoList` 里加引用、把两个计数 +1；
  * 框图 `<fPTerm>`（内含 `<dco uid=…>` 指回面板控件）→ 追加进 target 的 `termList`，
    计数 +1；
  * 类型：`typeDesc`/`TypeID(k)` 按 `vi_type_import` 的映射改写，并输出 `types.xml`。

**仍然不写 .vi**：产物是 XML 片段（落 `gen/tmp` 或指定目录），供后续 `fp_construct` 使用；
能不能被 LabVIEW 接受，只有真机 `save_vi` + 回读才算数（D-036）。

内置 `check()`：把产物重新读回来，逐条断言"三处一致"——uid 不重复、计数等于实际子元素数、
每个 `fPTerm.dco` 都能找到对应 `fPDCO`、所有 `TypeID` 都在类型表里。**拼错了在这里就该红**，
不要等到真机。

用法：
    python -X utf8 tools\\fp_assemble.py \\
        --target-vi gen\\templates\\skeleton_io.vi --target-extract gen\\extract\\skeleton \\
        --donor-vi gen\\templates\\sub_add_template.vi --donor-extract gen\\extract\\sub_add_template \\
        --pick 输入A --pick 输入B --out gen\\tmp\\fp_asm\\case1

    python -X utf8 tools\\fp_assemble.py --selftest
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "fp-assembly/1"
EXIT_OK, EXIT_ISSUES, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3

RE_UID = re.compile(r'\buid="(\d+)"')
RE_TYPEID_ATTR = re.compile(r'TypeID="(\d+)"')
RE_TYPEID_REF = re.compile(r"TypeID\((\d+)\)")


class AssembleError(Exception):
    """结构性错误：拼不起来（缺块/缺类型/uid 冲突）。"""


def _load(name: str, filename: str):
    path = REPO / "tools" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssembleError(f"无法加载 {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _probe():
    return _load("_fp_clone_probe_for_assemble", "fp_clone_probe.py")


def _type_import():
    return _load("_vi_type_import_for_assemble", "vi_type_import.py")


# --------------------------------------------------------------------------
# 读 XML 文本与结构
# --------------------------------------------------------------------------
def find_xml(extract_dir: Path, suffix: str) -> Path:
    cands = sorted(Path(extract_dir).glob(f"*{suffix}.xml"))
    if len(cands) != 1:
        raise AssembleError(f"{extract_dir} 里找不到唯一的 *{suffix}.xml（候选 {len(cands)}）")
    return cands[0]


def max_uid_in(extract_dir: Path) -> int:
    """该提取目录**所有** XML 里的最大 uid。

    注意：FPHb 与 BDHb 共用同一个 VI uid 空间，只看 FPHb 会撞号——
    而 uid 重复在 LabVIEW 里是**崩溃**，不是报错（B 报告 M 系列）。
    """
    top = 0
    for p in sorted(Path(extract_dir).glob("*.xml")):
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in RE_UID.finditer(text):
            top = max(top, int(m.group(1)))
    return top


def _indent_of(text: str, needle: str) -> tuple[int, int]:
    """返回 (needle 出现的行首偏移, 该行缩进宽度)。"""
    idx = text.find(needle)
    if idx < 0:
        raise AssembleError(f"找不到插入锚点：{needle}")
    line_start = text.rfind("\n", 0, idx) + 1
    indent = len(text[line_start:idx]) - len(text[line_start:idx].lstrip(" "))
    return line_start, indent


def insert_before_close(text: str, close_tag: str, blocks: list[str], bump: int = 1) -> str:
    """把 blocks 插到 `close_tag` 所在行之前，并把同族计数 `elements="N"` 加上 bump。"""
    if not blocks:
        return text
    line_start, indent = _indent_of(text, close_tag)
    inner = " " * (indent + 2)
    payload = "\n".join(inner + b.strip().replace("\n", "\n" + inner) for b in blocks) + "\n"
    text = text[:line_start] + payload + text[line_start:]

    # 计数：同一父块里的 elements="N" 出现在 close_tag 之前
    head = text[:line_start]
    m = None
    for m2 in re.finditer(r'(<%s[^>]*?elements=")(\d+)(")' % re.escape(close_tag.lstrip("</").rstrip(">")), head):
        m = m2
    if m is None:
        # 退一步：找该 close_tag 对应的开标签（同一缩进）
        open_tag = close_tag.replace("</", "<").rstrip(">") + " "
        seg_start = text.rfind(open_tag, 0, line_start)
        if seg_start < 0:
            raise AssembleError(f"找不到 {close_tag} 的计数开标签")
        seg = text[seg_start:line_start]
        m3 = re.search(r'elements="(\d+)"', seg)
        if m3 is None:
            raise AssembleError(f"{close_tag} 的开标签没有 elements 属性")
        new = str(int(m3.group(1)) + bump)
        seg2 = seg[: m3.start(1)] + new + seg[m3.end(1):]
        return text[:seg_start] + seg2 + text[line_start:]
    new = str(int(m.group(2)) + bump)
    return text[: m.start(2)] + new + text[m.end(2):]


def rewrite_typeids(text: str, mapping: dict[int, int]) -> str:
    """把 `TypeID="k"` / `TypeID(k)` 按映射改写（未映射原样保留）。"""

    def sub_attr(m: re.Match) -> str:
        old = int(m.group(1))
        return f'TypeID="{mapping.get(old, old)}"'

    def sub_ref(m: re.Match) -> str:
        old = int(m.group(1))
        return f"TypeID({mapping.get(old, old)})"

    return RE_TYPEID_REF.sub(sub_ref, RE_TYPEID_ATTR.sub(sub_attr, text))


def remap_block_uids(block: str, offset: int) -> str:
    def sub(m: re.Match) -> str:
        return f'uid="{int(m.group(1)) + offset}"'

    return RE_UID.sub(sub, block)


RE_ONE_TYPEID_REF = re.compile(r"TypeID\((\d+)\)")


def typeid_refs(block: str) -> list[dict]:
    """块内的 `TypeID(k)` 引用，按缩进区分**端子类型**（`fPDCO` 自己）与**数据类型**（`ddo`）。

    实测（`gen\\extract\\skeleton\\skl_FPHb.xml`）：一个控件有两条引用，浅缩进那条挂在
    `fPDCO` 上（端子类型，`Function`），深缩进那条在 `ddo` 里（数据/外观类型）。
    两者是**不同槽位**，写错槽位文件照样能拼、`check` 也过，但类型是错的（D-037）。
    """
    refs: list[dict] = []
    for m in RE_ONE_TYPEID_REF.finditer(block):
        line_start = block.rfind("\n", 0, m.start()) + 1
        indent = len(block[line_start:m.start()]) - len(block[line_start:m.start()].lstrip())
        refs.append({"index": int(m.group(1)), "pos": m.start(), "indent": indent})
    if not refs:
        return refs
    shallow = min(r["indent"] for r in refs)
    for r in refs:
        r["slot"] = "terminal" if r["indent"] == shallow else "data"
    return refs


def _tl_lookup(target_types: dict) -> dict[str, int]:
    """target 现有 TopLevel：`类型指纹 → 第一个 TopLevel Index`。"""
    ti = _type_import()
    by_ft = {d["flat_type_id_int"]: d for d in (target_types.get("types") or [])}
    out: dict[str, int] = {}
    for idx, hex_ft in (target_types.get("toplevel_table") or {}).items():
        d = by_ft.get(int(hex_ft, 16))
        if d is None:
            continue
        sig = ti.type_signature(d)
        out.setdefault(sig, int(idx))
    return out


def plan_toplevel(target_types: dict, donor_types: dict, type_plan: dict,
                  needed: dict[int, str]) -> dict:
    """把"donor 的 FlatTypeID"换算成**要写进 `TypeID(k)` 的 TopLevel Index**。

    `needed` 是 `donor_ft -> 用途（terminal|data）`。同一指纹复用已有 TopLevel；
    没有就新分配一个 Index（排在现有最大值之后），并给出要插入 `<TopLevel>` 的行。
    """
    ti = _type_import()
    lookup = _tl_lookup(target_types)
    donor_by_ft = {d["flat_type_id_int"]: d for d in (donor_types.get("types") or [])}
    mapping = {int(k): v for k, v in (type_plan.get("mapping") or {}).items()}
    next_index = max([int(k) for k in (target_types.get("toplevel_table") or {})] or [0]) + 1

    assigned: dict[int, int] = {}
    appended: list[dict] = []
    rows: list[dict] = []
    for donor_ft, slot in sorted(needed.items()):
        d = donor_by_ft.get(donor_ft)
        if d is None:
            raise AssembleError(f"donor 没有 FlatTypeID={donor_ft}")
        sig = ti.type_signature(d)
        if sig in lookup:
            idx, how = lookup[sig], "reuse"
        elif donor_ft in assigned:
            idx, how = assigned[donor_ft], "reuse_new"
        else:
            idx, how = next_index, "append"
            next_index += 1
            assigned[donor_ft] = idx
            appended.append({
                "index": idx,
                "flat_type_id": mapping.get(donor_ft),
                "donor_flat_type_id": donor_ft,
                "type": d.get("type"),
                "label": d.get("label"),
                "signature": sig,
            })
        mapping[donor_ft] = mapping.get(donor_ft, donor_ft)
        rows.append({"donor_ft": donor_ft, "slot": slot, "toplevel_index": idx,
                     "how": how, "type": d.get("type"), "label": d.get("label")})
    return {
        "rows": rows,
        "appended": appended,
        "by_donor_ft": {r["donor_ft"]: r["toplevel_index"] for r in rows},
    }


def rename_fp_label(block_xml: str, new_name: str) -> str:
    """把前面板块里 label part 的 `<text>` 换成新控件名（LabVIEW 私有编码，用 fixtext 编码）。"""
    sys.path.insert(0, str(REPO / "gen" / "scripts"))
    import fixtext  # noqa: PLC0415 - 仅在需要改名时导入

    lab = re.search(r'<SL__arrayElement class="label"[^>]*>.*?</SL__arrayElement>', block_xml, re.S)
    if lab is None:
        return block_xml
    seg = lab.group(0)
    m = re.search(r"(<text>)(.*?)(</text>)", seg, re.S)
    if m is None:
        return block_xml
    # LabVIEW 里字符串标签在 XML 中一律带双引号包裹：<text>"…"</text>
    encoded = '"' + fixtext.encode_lv(new_name) + '"'
    for ch, rep in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;")):
        encoded = encoded.replace(ch, rep)
    new_seg = seg[:m.start(2)] + encoded + seg[m.end(2):]
    return block_xml[:lab.start()] + new_seg + block_xml[lab.end():]


def index_shift(extract_dir: Path) -> int:
    """目标主 XML 的 `<TypeDescSlice IndexShift="N">`（控制台块里 TypeID 是 consolidated 号）。"""
    for p in sorted(Path(extract_dir).glob("*.xml")):
        t = p.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'<TypeDescSlice IndexShift="(\d+)"', t)
        if m and "<VCTP" in t:
            return int(m.group(1))
    return 3


def render_appended_types_xml(appended: list[dict]) -> str:
    """把 appended 类型渲染成要插进 `<VCTP>` 的 `<TypeDesc ...>` 行（顺序=appended 顺序）。"""
    out = []
    for a in appended:
        ft = a.get("flat_type_id")
        text = (a.get("vctp_text") or "").strip()
        if ft is None or not text:
            continue
        text = re.sub(r'FlatTypeID="(\d+)"', 'FlatTypeID="%d"' % int(ft), text, count=1)
        out.append(text)
    return "\n".join(out) + ("\n" if out else "")


def render_toplevel_xml(appended: list[dict]) -> str:
    """要插到 `<TopLevel>` 里的行（Index → FlatTypeID）。"""
    lines = []
    for a in appended:
        ft = a.get("flat_type_id")
        if ft is None:
            continue
        lines.append('            <TypeDesc Index="%d" FlatTypeID="0x%02X" />' % (a["index"], ft))
    return "\n".join(lines) + ("\n" if lines else "")



def blocks_of(path: Path, cls: str, tag: str = "SL__arrayElement") -> list[str]:
    """取出所有 `class=<cls>` 的块原文（保留缩进前的内容，去掉外层缩进）。"""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    out = []
    for m in re.finditer(r'<%s class="%s" uid="\d+">' % (tag, re.escape(cls)), text):
        start = m.start()
        depth = 0
        i = start
        while True:
            lt = text.find("<", i)
            if lt < 0:
                raise AssembleError(f"{cls} 块没有闭合")
            if text.startswith("</%s>" % tag, lt):
                depth -= 1
                i = lt + len("</%s>" % tag)
                if depth == 0:
                    out.append(text[start:i])
                    break
            elif text.startswith("<%s" % tag, lt) and text[lt:lt + len(tag) + 1] != "</" and _is_open_tag(text, lt):
                depth += 1
                i = lt + 1
            else:
                i = lt + 1
    return out


def _is_open_tag(text: str, pos: int) -> bool:
    """粗略判断 pos 处是否是 `<tag ...>` 的开标签（非自闭合）。"""
    end = text.find(">", pos)
    if end < 0:
        return False
    return not text[pos:end + 1].endswith("/>")


# --------------------------------------------------------------------------
# 组装
# --------------------------------------------------------------------------
def assemble(target_vi: Path, target_extract: Path, donor_vi: Path, donor_extract: Path,
             picks: list[str], out_dir: Path | None = None,
             labels: dict[str, str] | None = None) -> dict:
    probe = _probe()
    ti = _type_import()

    target_page = probe.read_page(target_extract)
    donor_page = probe.read_page(donor_extract)
    elements = {}
    for c in donor_page["controls"]:
        elements[c["label"]] = probe.control_element(donor_extract, c["uid"])

    plan = probe.build_plan(donor_page, target_page, picks, elements)

    target_types = ti.load_types(target_vi)
    donor_types = ti.load_types(donor_vi)

    # 先把"克隆块引用了 donor 的哪些 FlatTypeID"算出来，再一次性交给 plan_import。
    # 顺序很关键：如果先 import 再发现新引用，就会出现"计划里说追加 Boolean、types.xml 里却是别的"
    # 这种两本账（wave-56 实测踩过）。
    donor_tl = {int(k): int(v, 16) for k, v in (donor_types.get("toplevel_table") or {}).items()}
    needed: dict[int, str] = {}
    refs_by_pick: dict[str, list[dict]] = {}
    for r in plan["rows"]:
        if r["status"] != "CLONE_PLANNED":
            continue
        refs = typeid_refs(r["xml"])
        for ref in refs:
            ref["donor_ft"] = donor_tl.get(ref["index"])
            if ref["donor_ft"] is not None:
                needed.setdefault(ref["donor_ft"], ref["slot"])
        refs_by_pick[r["pick"]] = refs

    picks = list(dict.fromkeys(
        list(plan["type_indices_to_import"] or []) + sorted(needed)))
    type_plan = ti.plan_import(target_types, donor_types, picks)
    type_map = {int(k): v for k, v in type_plan["mapping"].items()}

    fphb_path = find_xml(target_extract, "_FPHb")
    bdhb_path = find_xml(target_extract, "_BDHb")
    donor_bdhb = find_xml(donor_extract, "_BDHb")

    fphb_text = fphb_path.read_text(encoding="utf-8", errors="replace")
    bdhb_text = bdhb_path.read_text(encoding="utf-8", errors="replace")

    # ---- 类型号换算：写进 TypeID(k) 的是 TopLevel Index，不是 FlatTypeID（D-037）----
    # donor 块里的 `TypeID(k)` 是 **donor 的 TopLevel Index**，先换成 donor 的 FlatTypeID，
    # 再由 plan_toplevel 换算成 target 的 TopLevel Index。
    tl_plan = plan_toplevel(target_types, donor_types, type_plan, needed) if needed else {
        "rows": [], "appended": [], "by_donor_ft": {}}
    # types.xml 必须与 toplevel_appended **一一对应**（同一本账）：按 appended 的顺序，
    # 从 donor 类型表取该 FlatTypeID 的 VCTP 定义原文。
    donor_by_ft = {d["flat_type_id_int"]: d for d in (donor_types.get("types") or [])}
    appended_types: list[dict] = []
    for a in (tl_plan.get("appended") or []):
        d = donor_by_ft.get(a.get("donor_flat_type_id"))
        if d is None or a.get("flat_type_id") is None:
            continue
        appended_types.append({
            "index": a["index"],
            "flat_type_id": a["flat_type_id"],
            "donor_flat_type_id": a.get("donor_flat_type_id"),
            "type": d.get("type"),
            "label": d.get("label"),
            "vctp_text": (d.get("raw_def") or {}).get("text") or "",
        })
    # 新控件名要写进 **类型条目的 Label**（vi_ir 的 control name 取自 FlatTypeID.Label），
    # 不是前面板 label part 的文本（wave-58 实测：只改块文本，读回仍是 donor 名）。
    if labels:
        sys.path.insert(0, str(REPO / "gen" / "scripts"))
        import fixtext  # noqa: PLC0415

        want: dict[int, str] = {}
        for pick_name, new_name in labels.items():
            for ref in refs_by_pick.get(pick_name) or []:
                if ref.get("donor_ft") is not None:
                    want[int(ref["donor_ft"])] = new_name
        for row in appended_types:
            new_name = want.get(int(row.get("donor_flat_type_id") or -1))
            if not new_name:
                continue
            enc = fixtext.encode_lv(new_name)
            row["label"] = new_name
            row["vctp_text"] = re.sub(r'(Label=")([^"]*)(")', lambda m, e=enc: m.group(1) + e + m.group(3),
                                      row["vctp_text"], count=1)

    tl_map = tl_plan["by_donor_ft"]
    block_map = {ref["index"]: tl_map[ref["donor_ft"]]
                 for refs in refs_by_pick.values() for ref in refs
                 if ref.get("donor_ft") is not None and ref["donor_ft"] in tl_map}
    # 数值/簇类控件在 fPDCO 里带**两个**类型槽位（`terminal` 与 `data`）。donor 里 terminal 槽常指向
    # 别的类型（如 error 簇的 Boolean `status`），而 `vi_ir` 判控件类型/名字走的是 terminal 槽
    # （wave-58 实测：只换 data 槽 → 类型对了、名字仍是 donor 的）。这里把 terminal 槽对齐到
    # 同一控件的 data 槽（同型本来就是同一个号，不会改变 Boolean/String/Path 的既有结果）。
    for _refs in refs_by_pick.values():
        _data = next((r for r in _refs if r.get("slot") == "data"), None)
        if not _data or _data.get("index") not in block_map:
            continue
        _dt = (donor_by_ft.get(_data.get("donor_ft")) or {}).get("type") or ""
        for r in _refs:
            # 只对齐"terminal 槽指的是 error 簇 Boolean、data 槽是数值"这种 donor 常态；
            # Path/String 等两槽本来就各自有效，动了反而坏（wave-58 回归）
            _tt = (donor_by_ft.get(r.get("donor_ft")) or {}).get("type") or ""
            if r.get("slot") == "terminal" and _tt.lower() == "boolean" and _dt.lower().startswith("num"):
                block_map[r["index"]] = block_map[_data["index"]]
    # 前面板块（fPDCO）里的 `TypeID(k)` 是 **consolidated 号**：vi_ir 用 `idx = k + shift - 1`
    # 去查 TopLevel，所以写进块的必须是 `toplevel_index - shift + 1`（wave-58 实测：
    # 直接写 TopLevel Index 会落到不存在的条目上 → 读回 fp_object_type_unresolved）。
    shift = index_shift(target_extract)
    heap_map = {k: (v - shift + 1) for k, v in block_map.items()}

    # uid 空间：FPHb + BDHb 共享，从**两者**最大值往上走；且必须越过 probe 已分配的 uid
    planned_max = max((r.get("uid_range_new", [0, 0])[-1] for r in plan["rows"] if r.get("uid_range_new")), default=0)
    planned_max = max([planned_max] + [(r.get("new_uid") or 0) for r in plan["rows"]])
    next_uid = max(target_page["max_uid"], max_uid_in(target_extract), planned_max) + 1

    donor_terms = {}
    for blk in blocks_of(donor_bdhb, "fPTerm"):
        m = re.search(r'<dco uid="(\d+)"', blk)
        if m:
            donor_terms[int(m.group(1))] = blk

    fp_blocks: list[str] = []
    bd_blocks: list[str] = []
    rows = []
    for r in plan["rows"]:
        if r["status"] != "CLONE_PLANNED":
            rows.append({"pick": r["pick"], "status": r["status"], "detail": r.get("detail")})
            continue
        donor_uid = r["donor_uid"]
        new_uid = r["new_uid"]

        # 1) 前面板块：`r["xml"]` 里的 uid 已由 probe 重编号（不要再加一次偏移——加两次
        #    会得到"看起来唯一但对不上计划"的号，检查能过、语义已错），只需改 TypeID。
        #    TypeID 要写成 TopLevel Index（端子/数据两个槽位都要改），不是 FlatTypeID。
        fp_xml = rewrite_typeids(r["xml"], heap_map)
        if labels and labels.get(r["pick"]):
            fp_xml = rename_fp_label(fp_xml, labels[r["pick"]])
        # 自证：改写后的块里，每条引用的槽位与目标 Index 必须和计划一致（写错槽位=语义错）
        for ref in typeid_refs(fp_xml):
            # 前面板块整块都写 consolidated 号，对照表用 heap_map（键同样是 donor Index）
            want = heap_map.get(ref["index"])
            if want is not None and ref["index"] != want:
                raise AssembleError("%s: %s 槽位写成 TypeID(%d)，计划是 TypeID(%d)"
                                    % (r["pick"], ref["slot"], ref["index"], want))
        fp_blocks.append(fp_xml)

        # 2) 框图端子：uid 重新分配（term 与 label 都要新号），dco 指向新面板 uid
        term_src = donor_terms.get(donor_uid)
        if term_src is None:
            rows.append({"pick": r["pick"], "status": "NO_FPTERM", "detail": f"donor BDHb 里没有 dco uid={donor_uid} 的 fPTerm", "new_uid": new_uid})
            continue
        used = sorted({int(x) for x in RE_UID.findall(term_src)})
        term_offset = next_uid - min(used) if used else 0
        term_xml = remap_block_uids(term_src, term_offset)
        term_xml = re.sub(r'<dco uid="\d+"', f'<dco uid="{new_uid}"', term_xml, count=1)
        term_xml = rewrite_typeids(term_xml, block_map)
        bd_blocks.append(term_xml)
        term_uids = [u + term_offset for u in used]
        next_uid = max(next_uid + (max(used) - min(used) + 1 if used else 1), max(term_uids) + 1)

        rows.append(
            {
                "pick": r["pick"],
                "status": "ASSEMBLED",
                "donor_uid": donor_uid,
                "new_uid": new_uid,
                "fptrm_uids": term_uids,
                "type_index_donor": r["type_index_donor"],
                "type_index_target": type_map.get(r["type_index_donor"]),
                "type_refs": [dict(x) for x in refs_by_pick.get(r["pick"]) or []],
                "toplevel_refs": {x["slot"]: tl_map.get(x["donor_ft"]) for x in refs_by_pick.get(r["pick"]) or [] if x.get("donor_ft") is not None},
                # 前面板块实际写下的号是 consolidated 号（wave-58），键是 donor 侧的 `index`
                "heap_refs": {x["slot"]: heap_map.get(x["index"]) for x in refs_by_pick.get(r["pick"]) or []},
                "label": r["label"],
            }
        )

    fphb_out = insert_before_close(fphb_text, "</zPlaneList>", fp_blocks, bump=len(fp_blocks))
    # ddoList 里补引用（每加一个控件 +1）
    ddo_refs = ["<SL__arrayElement uid=\"%d\" />" % r["new_uid"] for r in rows if r["status"] == "ASSEMBLED"]
    fphb_out = insert_before_close(fphb_out, "</ddoList>", ddo_refs, bump=len(ddo_refs))
    bdhb_out = insert_before_close(bdhb_text, "</termList>", bd_blocks, bump=len(bd_blocks))

    result = {
        "schema": SCHEMA,
        "target": {"vi": str(target_vi.name), "extract": str(target_extract).replace("\\", "/")},
        "donor": {"vi": str(donor_vi.name), "extract": str(donor_extract).replace("\\", "/")},
        "picks": picks,
        "rows": rows,
        "type_mapping": {str(k): v for k, v in sorted(type_map.items())},
        "type_plan": {"reuse": len(type_plan["reuse"]), "append": len(type_plan["append"]), "new_count": type_plan["new_count"]},
        "index_shift": shift,
        "toplevel_plan": tl_plan["rows"],
        "toplevel_appended": tl_plan["appended"],
        "toplevel_xml": render_toplevel_xml(tl_plan["appended"]),
        "assembled": [r for r in rows if r["status"] == "ASSEMBLED"],
        "problems": [r for r in rows if r["status"] != "ASSEMBLED"],
        "fphb_text": fphb_out,
        "bdhb_text": bdhb_out,
        "types_append": appended_types,
        "types_xml": render_appended_types_xml(appended_types),
    }
    result["ready"] = bool(result["assembled"]) and not result["problems"]

    if out_dir:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{fphb_path.stem}_patched.xml").write_text(fphb_out, encoding="utf-8")
        (out_dir / f"{bdhb_path.stem}_patched.xml").write_text(bdhb_out, encoding="utf-8")
        (out_dir / "types.xml").write_text(result["types_xml"], encoding="utf-8")
        (out_dir / "toplevel.xml").write_text(result["toplevel_xml"], encoding="utf-8")
        (out_dir / "assembly.json").write_text(
            json.dumps({k: v for k, v in result.items() if not k.endswith("_text") and k not in ("types_xml", "toplevel_xml")}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (out_dir / "ASSEMBLY.md").write_text(render(result) + "\n", encoding="utf-8")
    return result


def check(out_dir: Path, type_ids_known: set[int] | None = None) -> dict:
    """把产物重新读回来做一致性断言（"拼错了在这里就该红"）。"""
    out_dir = Path(out_dir)
    fphb = next(iter(sorted(out_dir.glob("*_FPHb_patched.xml"))), None) or next(iter(sorted(out_dir.glob("*FPHb*patched.xml"))), None)
    bdhb = next(iter(sorted(out_dir.glob("*_BDHb_patched.xml"))), None) or next(iter(sorted(out_dir.glob("*BDHb*patched.xml"))), None)
    if fphb is None or bdhb is None:
        raise AssembleError(f"{out_dir} 里没有成对的 patched XML")

    problems: list[str] = []

    f_root = ET.parse(fphb).getroot()
    b_root = ET.parse(bdhb).getroot()

    # 关键区分：`uid=` 有两种用法——**定义**（这个对象在这）和**引用**（指向别处的对象）。
    # `<dco uid>`、`<SL__arrayElement uid="N" />`（列表项）都是引用，不能算重复定义。
    REF_TAGS = {"dco", "dcoKeywords", "owner", "DiagramDisable"}

    def split_uids(root: ET.Element) -> tuple[list[int], list[int]]:
        defs, refs = [], []
        for el in root.iter():
            u = el.get("uid")
            if not (u or "").isdigit():
                continue
            n = int(u)
            if el.tag in REF_TAGS or (el.tag == "SL__arrayElement" and len(list(el)) == 0):
                refs.append(n)
            else:
                defs.append(n)
        return defs, refs

    fp_defs, fp_refs = split_uids(f_root)
    bd_defs, bd_refs = split_uids(b_root)
    fp_uids = fp_defs + fp_refs
    bd_uids = bd_defs + bd_refs

    # 1) FPHb 内部定义唯一
    dup_fp = sorted({u for u in fp_defs if fp_defs.count(u) > 1})
    if dup_fp:
        problems.append(f"FPHb uid 重复定义：{dup_fp}")
    # 2) BDHb 内部定义唯一
    dup_bd = sorted({u for u in bd_defs if bd_defs.count(u) > 1})
    if dup_bd:
        problems.append(f"BDHb uid 重复定义：{dup_bd}")
    # 3) 跨文件不撞号（只比定义；引用本来就跨文件指向）
    cross = sorted(set(fp_defs) & set(bd_defs))
    if cross:
        problems.append(f"FPHb/BDHb 跨文件 uid 重复定义：{cross}")

    # 4) 计数 == 实际子元素数
    def count_of(root: ET.Element, tag: str) -> tuple[int, int]:
        node = root.find(".//" + tag)
        if node is None:
            return -1, -1
        declared = int(node.get("elements", "-1"))
        actual = len([c for c in list(node) if isinstance(c.tag, str)])
        return declared, actual

    for tag in ("zPlaneList", "ddoList"):
        d, a = count_of(f_root, tag)
        if d != a:
            problems.append(f"FPHb {tag} elements={d} 但实际 {a} 个子元素")
    for tag in ("termList",):
        d, a = count_of(b_root, tag)
        if d != a:
            problems.append(f"BDHb {tag} elements={d} 但实际 {a} 个子元素")

    # 5) 每个 fPTerm.dco 都能找到 fPDCO
    fp_uids_set = set(fp_uids)
    for term in b_root.iter("SL__arrayElement"):
        if term.get("class") != "fPTerm":
            continue
        dco = term.find("dco")
        if dco is None or not (dco.get("uid") or "").isdigit():
            problems.append(f"fPTerm uid={term.get('uid')} 没有 dco uid")
            continue
        if int(dco.get("uid")) not in fp_uids_set:
            problems.append(f"fPTerm uid={term.get('uid')} 指向不存在的 fPDCO uid={dco.get('uid')}")

    # 6) ddoList 的引用都存在
    ddl = f_root.find(".//ddoList")
    if ddl is not None:
        refs = [int(c.get("uid")) for c in list(ddl) if (c.get("uid") or "").isdigit()]
        missing = [r for r in refs if r not in fp_uids_set]
        if missing:
            problems.append(f"ddoList 引用了不存在的 uid：{missing}")

    # 7) 类型引用都在已知集合里（给了才查）
    if type_ids_known:
        used = set()
        for p in (fphb, bdhb):
            used |= {int(x) for x in RE_TYPEID_ATTR.findall(p.read_text(encoding="utf-8", errors="replace"))}
            used |= {int(x) for x in RE_TYPEID_REF.findall(p.read_text(encoding="utf-8", errors="replace"))}
        unknown = sorted(used - set(type_ids_known))
        if unknown:
            problems.append(f"TypeID 引用了类型表里没有的编号：{unknown}")

    return {
        "schema": "fp-assembly-check/1",
        "fphb": fphb.name,
        "bdhb": bdhb.name,
        "counts": {"fphb_uids": len(fp_uids), "bdhb_uids": len(bd_uids)},
        "problems": problems,
        "ok": not problems,
    }


def render(result: dict) -> str:
    lines = [
        "# FP 控件组装",
        "",
        f"- target：`{result['target']['extract']}`（{result['target']['vi']}）",
        f"- donor：`{result['donor']['extract']}`（{result['donor']['vi']}）",
        f"- 类型：复用 {result['type_plan']['reuse']} / 追加 {result['type_plan']['append']} → 类型表 {result['type_plan']['new_count']}",
        f"- 结论：`ready={result['ready']}`",
        "",
        "| pick | 状态 | donor uid | 新面板 uid | 新端子 uid | TypeID donor→target | 标签 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in result["rows"]:
        lines.append(
            f"| {r['pick']} | {r['status']} | {r.get('donor_uid', '-')} | {r.get('new_uid', '-')} | "
            f"{r.get('fptrm_uids', '-')} | {r.get('type_index_donor', '-')}→{r.get('type_index_target', '-')} | {r.get('label', '-')} |"
        )
    if result["problems"]:
        lines += ["", "## 未完成", ""]
        for p in result["problems"]:
            lines.append(f"- `{p['status']}` {p.get('pick')}：{p.get('detail', '')}")
    lines += [
        "",
        "## 产物",
        "",
        "- `*_FPHb_patched.xml`：前面板（zPlaneList/ddoList 已加块并 +1 计数）",
        "- `*_BDHb_patched.xml`：框图（termList 已加 fPTerm，`dco uid` 指回新面板控件）",
        "- `types.xml`：需要追加进 VCTP 的类型定义",
        "- `assembly.json`：机器可读计划与结果",
        "",
        "> 仍不是 .vi：写盘/打包属 `fp_construct`，且必须真机 `save_vi` 回读才算通过（D-036）。",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 自检
# --------------------------------------------------------------------------
def _selftest() -> int:
    checks: list[tuple[str, bool, str]] = []

    def ok(name: str, cond, detail: str = "") -> None:
        checks.append((name, bool(cond), detail))

    import uuid

    out = REPO / "gen" / "tmp" / f"asm_self_{uuid.uuid4().hex[:8]}"
    res = assemble(
        REPO / "gen" / "templates" / "skeleton_io.vi",
        REPO / "gen" / "extract" / "skeleton",
        REPO / "gen" / "templates" / "sub_add_template.vi",
        REPO / "gen" / "extract" / "sub_add_template",
        ["输入A"],
        out_dir=out,
    )
    ok("组装 ready", res["ready"] is True, str(res["problems"]))
    ok("有产物文件", all((out / n).exists() for n in ("assembly.json", "ASSEMBLY.md", "types.xml")), "")

    known = {int(d["flat_type_id_int"]) for d in _type_import().load_types(REPO / "gen" / "templates" / "skeleton_io.vi")["types"]}
    known |= set(res["type_mapping"].values())
    chk = check(out, known)
    ok("回读一致性 ok", chk["ok"] is True, str(chk["problems"]))
    ok("UID 有新增", chk["counts"]["fphb_uids"] > 0 and chk["counts"]["bdhb_uids"] > 0, str(chk["counts"]))

    # 篡改实验：把 termList 计数改错，check 必须红
    bad = REPO / "gen" / "tmp" / f"asm_bad_{uuid.uuid4().hex[:8]}"
    bad.mkdir(parents=True, exist_ok=True)
    for p in out.glob("*_patched.xml"):
        target = bad / p.name
        target.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    bd = next(iter(sorted(bad.glob("*BDHb*patched.xml"))), None)
    if bd is not None:
        t = bd.read_text(encoding="utf-8")
        t = re.sub(r'<termList elements="(\d+)"', lambda m: f'<termList elements="{int(m.group(1)) + 3}"', t, count=1)
        bd.write_text(t, encoding="utf-8")
        chk2 = check(bad, known)
        ok("计数篡改被抓到", chk2["ok"] is False and any("elements" in p for p in chk2["problems"]), str(chk2["problems"]))

    # 类型引用篡改：TypeID 指向不存在的编号
    bad2 = REPO / "gen" / "tmp" / f"asm_bad2_{uuid.uuid4().hex[:8]}"
    bad2.mkdir(parents=True, exist_ok=True)
    for p in out.glob("*_patched.xml"):
        (bad2 / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    fp = next(iter(sorted(bad2.glob("*FPHb*patched.xml"))), None)
    if fp is not None:
        t = fp.read_text(encoding="utf-8")
        t = re.sub(r"TypeID\(\d+\)", "TypeID(9999)", t, count=1)
        fp.write_text(t, encoding="utf-8")
        chk3 = check(bad2, known)
        ok("未知 TypeID 被抓到", chk3["ok"] is False and any("9999" in p for p in chk3["problems"]), str(chk3["problems"]))

    ok("render 有表格", "| pick |" in render(res), "")

    bad_n = sum(1 for _, c, _ in checks if not c)
    for name, cond, detail in checks:
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not cond else ""))
    print(f"FP_ASSEMBLE_SELFTEST={'PASS' if bad_n == 0 else 'FAIL'} {len(checks) - bad_n}/{len(checks)}")
    return EXIT_OK if bad_n == 0 else EXIT_ISSUES


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FP 控件组装器（产物是 XML 片段，不写 .vi）")
    ap.add_argument("--target-vi", type=Path)
    ap.add_argument("--target-extract", type=Path)
    ap.add_argument("--donor-vi", type=Path)
    ap.add_argument("--donor-extract", type=Path)
    ap.add_argument("--pick", action="append", default=[], help="donor 控件名（可重复）")
    ap.add_argument("--out", type=Path, help="产物目录（默认 gen/tmp/fp_assembly）")
    ap.add_argument("--check", type=Path, help="只对已有产物目录做一致性检查")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    if args.check:
        try:
            chk = check(args.check)
        except (AssembleError, Exception) as exc:  # noqa: BLE001
            print(f"FP_ASSEMBLY_CHECK=ERROR {exc}", file=sys.stderr)
            return EXIT_REFUSED
        if args.json:
            print(json.dumps(chk, ensure_ascii=False, indent=2))
        else:
            for p in chk["problems"]:
                print(f"[FAIL] {p}")
        print(f"FP_ASSEMBLY_CHECK={'PASS' if chk['ok'] else 'FAIL'} problems={len(chk['problems'])}")
        return EXIT_OK if chk["ok"] else EXIT_ISSUES

    if not (args.target_vi and args.target_extract and args.donor_vi and args.donor_extract and args.pick):
        ap.print_usage(sys.stderr)
        return EXIT_USAGE

    out = args.out or (REPO / "gen" / "tmp" / "fp_assembly")
    try:
        res = assemble(args.target_vi, args.target_extract, args.donor_vi, args.donor_extract, args.pick, out_dir=out)
    except (AssembleError, Exception) as exc:  # noqa: BLE001
        print(f"FP_ASSEMBLY=ERROR {exc}", file=sys.stderr)
        return EXIT_REFUSED

    touched = [r for r in res["rows"] if r["status"] == "ASSEMBLED"]
    (out / "GATE_NOTE.md").write_text(
        "# 为什么这还不是 .vi\n\n"
        "本目录只是把三处对象的 XML 片段拼对（并回读断言一致）。要变成能加载的 .vi，还需要：\n\n"
        "1. 把 `types.xml` 追加进 VCTP 并更新类型计数（`fp_construct` 待做）；\n"
        "2. 重新打 RSRC 容器（`readRSRC`/`prim_gen` 那条链路）；\n"
        "3. 真机 `save_vi` 规范化 + 回读对比（D-036 第 4 步）。\n\n"
        "任何一步缺失，产物在 LabVIEW 里都不可信；不要手工当成品用。\n",
        encoding="utf-8",
    )

    if args.json:
        print(json.dumps({k: v for k, v in res.items() if not k.endswith("_text") and k != "types_xml"}, ensure_ascii=False, indent=2))
    else:
        print(render(res))

    print(f"FP_ASSEMBLY={'OK' if res['ready'] else 'ISSUES'} picks={len(args.pick)} assembled={len(touched)} problems={len(res['problems'])} out={out}")
    return EXIT_OK if res["ready"] else EXIT_ISSUES


if __name__ == "__main__":
    raise SystemExit(main())
