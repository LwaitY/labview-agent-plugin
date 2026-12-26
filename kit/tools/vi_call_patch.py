#!/usr/bin/env python3
"""M3-a2 静态半程：vi.lib 调用点类型写回的离线补丁管道（零 COM）。

三个子命令
==========
``plan``
    读 caller 的提取目录（``gen/extract/<case>/``）与 callee 的类型闭包
    （``tools/vi_ir.py <vi> --types`` 产出的 JSON，或用 ``--callee-extract``
    现场从提取目录推导），调用 ``tools/vi_type_remap.py::plan_remap``，
    产出**确定性**补丁计划 JSON。

``apply``
    按计划把 caller 提取目录复制成**新目录**并写回类型。绝不原地修改；
    目标目录已存在时拒绝（``--force`` 才覆盖）。计划里记录的 caller 文件
    sha256 与当前 caller 不一致时拒绝执行。

``verify``
    对 apply 产物做静态复提取断言（与 ``tools/vi_ir.py`` 共用同一套解析器）：

    1. caller 连接器不变（CONP 指向的 Function、conPane conId/cons、
       ConpaneConnection 的 ConnectionDCO uid 列表全部与计划基线一致）；
    2. 子VI 调用点（BDHb ``class="iUse"`` 节点）的端子类型 == callee 端子类型，
       调用点 connector Function 的 Pattern / children Flags == callee 的值；
    3. FlatTypeID 闭包完整：VCTP 里每个 child TypeID、TopLevel 每一行的
       FlatTypeID、DTHP 每一行的 Consolidated TypeID 都能解析（缺一个即
       ``MISSING_TYPE``，rc=4）；
    4. uid 图无悬空、无重复定义（复用 ``gen/scripts/uid_graph.py``）。

退出码：0=OK，2=用法/输入缺失，3=计划不适用（callee types 缺失、caller 漂移、
端子数不匹配），4=verify 断言失败。

数据模型（三套编号空间）
========================
* **VCTP FlatTypeID**：``<VCTP><Section>`` 下第 N 个顶层 ``<TypeDesc>`` 即
  FlatTypeID=N（0=Void）。Function 的 children 用 ``TypeID="k"`` 指向 FlatTypeID。
* **TopLevel Index（= Consolidated TypeID）**：``<TopLevel>`` 里
  ``<TypeDesc Index="i" FlatTypeID="k" />``；同一数据类型通常占两行（"两行一型"布局）。
* **DTHP Heap TypeID**：``Heap TypeID h = Consolidated TypeID c``，映射
  ``c = h + IndexShift - 1``。BDHb/FPHb 里的 ``TypeID(n)`` 都是 Heap TypeID。

另：``conPane.cons`` 是槽位数组，``cons@elements`` = 连接器端口数而不是子项数；
连接器端子明细在 VCTP 的 connector Function（CONP 的 TypeID 指向它），
生成器从不写它（见 docs/review/R12_CONNECTOR.md），本工具也不改它。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import vi_ir  # noqa: E402  （tools/ 下的同仓模块，按路径加载）
from vi_type_remap import ft_of, hex_ft, plan_remap  # noqa: E402

PLAN_SCHEMA = "vi_call_patch.plan/v1"
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_INPUT = 3
EXIT_VERIFY = 4

RE_HEAP_COMMENT = re.compile(
    r"<!--\s*Heap TypeID\s+(\d+)\s*=\s*Consolidated TypeID\s+(\d+)\s*:\s*(\w+)\s*-->"
)
RE_SLICE = re.compile(r'<TypeDescSlice\b[^>]*/?>')
RE_TOPLEVEL_ROW = re.compile(r'<TypeDesc\s+Index="(\d+)"\s+FlatTypeID="(\d+)"\s*/>')
RE_IUSE_UID = re.compile(r'<SL__arrayElement class="iUse" uid="(\d+)">')
RE_TERM_UID = re.compile(r'<SL__arrayElement class="term" uid="(\d+)">')
RE_TYPE_DESC_REF = re.compile(r"<typeDesc>\s*TypeID\((\d+)\)\s*</typeDesc>")
RE_CONNECTOR_TM = re.compile(r"<connectorTM>\s*TypeID\((\d+)\)\s*</connectorTM>")
RE_CHILD_TYPEID = re.compile(r'TypeID="(\d+)"')
RE_CON_ID = re.compile(r"<conId>(\d+)</conId>")
RE_CONS = re.compile(r'<cons elements="(\d+)"')
RE_CONNECTION_DCO = re.compile(r'<ConnectionDCO uid="(\d+)"')


class PatchError(RuntimeError):
    """可预期的输入/计划错误（映射到 rc=2/3）。"""

    def __init__(self, message: str, code: int = EXIT_INPUT):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def discover_main_xml(extract_dir: Path) -> Path:
    """在一个提取目录里找主 XML（含 <VCTP> 的那个）。"""
    for name in ("skl.xml", "main.xml"):
        cand = extract_dir / name
        if cand.is_file():
            return cand
    for cand in sorted(extract_dir.glob("*.xml")):
        if cand.name.split("_")[-1].lower() in ("bdhb.xml", "fphb.xml"):
            continue
        text = read_text(cand)
        if "<VCTP>" in text:
            return cand
    raise PatchError("找不到主 XML（含 <VCTP> 的文件）：%s" % extract_dir)


def sibling_xml(main_xml: Path, suffix: str) -> Path:
    """由主 XML 名推导同名兄弟文件，如 skl.xml → skl_FPHb.xml。"""
    path = main_xml.parent / ("%s_%s.xml" % (main_xml.stem, suffix))
    if not path.is_file():
        raise PatchError("缺少提取产物：%s" % path)
    return path


def find_element_span(text: str, start: int) -> tuple[int, int]:
    """从 ``start``（某个元素 '<' 位置）起找配对的整块 [start, end)。"""
    depth = 0
    i = start
    while i < len(text):
        lt = text.find("<", i)
        if lt < 0:
            break
        if text.startswith("<!--", lt):
            end_comment = text.find("-->", lt)
            if end_comment < 0:
                break
            i = end_comment + 3
            continue
        gt = text.find(">", lt)
        if gt < 0:
            break
        tag = text[lt : gt + 1]
        closes = tag.startswith("</")
        self_closing = tag.rstrip().endswith("/>")
        if closes:
            depth -= 1
            i = gt + 1
            if depth == 0:
                return start, i
        elif self_closing:
            i = gt + 1
            if depth == 0:
                return start, i
        else:
            depth += 1
            i = gt + 1
    raise PatchError("无法配对元素块（offset=%d）" % start)


def parse_vctp_defs(text: str) -> dict[str, Any]:
    """解析 VCTP 段：返回段落区间 + 每个 FlatTypeID 的文本区间。"""
    vctp = text.find("<VCTP>")
    if vctp < 0:
        raise PatchError("主 XML 缺少 <VCTP> 段")
    section_open = text.find("<Section", vctp)
    if section_open < 0:
        raise PatchError("VCTP 段缺少 <Section>")
    content_start = text.find(">", section_open) + 1
    section_close = text.find("      </Section>", content_start)
    if section_close < 0:
        raise PatchError("VCTP 段缺少 </Section>")
    defs: list[dict[str, Any]] = []
    pos = content_start
    opener = re.compile(r"(?m)^      <TypeDesc\b")
    while True:
        m = opener.search(text, pos)
        if m is None or m.start() >= section_close:
            break
        start = m.start()
        _, end = find_element_span(text, start)
        defs.append(
            {
                "flat_type_id": len(defs),
                "start": start,
                "end": end,
                "text": text[start:end],
            }
        )
        pos = end
    return {
        "content_start": content_start,
        "insert_at": text.rfind("\n", 0, section_close) + 1,
        "defs": defs,
    }


def parse_toplevel(text: str) -> dict[str, Any]:
    tl = text.find("<TopLevel>")
    if tl < 0:
        raise PatchError("主 XML 缺少 <TopLevel>")
    end = text.find("</TopLevel>", tl)
    if end < 0:
        raise PatchError("主 XML 的 <TopLevel> 未闭合")
    rows = [(int(i), int(f)) for i, f in RE_TOPLEVEL_ROW.findall(text[tl:end])]
    return {"start": tl, "end": end, "rows": rows, "insert_at": text.rfind("\n", 0, end) + 1}


def parse_dthp(text: str) -> dict[str, Any]:
    dthp = text.find("<DTHP>")
    if dthp < 0:
        raise PatchError("主 XML 缺少 <DTHP>")
    section_open = text.find("<Section", dthp)
    if section_open < 0:
        raise PatchError("DTHP 段缺少 <Section>")
    content_start = text.find(">", section_open) + 1
    close = text.find("      </Section>", content_start)
    if close < 0:
        raise PatchError("DTHP 段缺少 </Section>")
    block = text[content_start:close]
    rows = [
        {"heap_type_id": int(h), "consolidated_type_id": int(c), "type": t}
        for h, c, t in RE_HEAP_COMMENT.findall(block)
    ]
    slice_m = RE_SLICE.search(block)
    index_shift = 4
    count = len(rows)
    if slice_m is not None:
        shift_m = re.search(r'IndexShift="(\d+)"', slice_m.group(0))
        count_m = re.search(r'Count="(\d+)"', slice_m.group(0))
        if shift_m is not None:
            index_shift = int(shift_m.group(1))
        if count_m is not None:
            count = int(count_m.group(1))
    return {
        "content_start": content_start,
        "content_end": close,
        "rows": rows,
        "index_shift": index_shift,
        "count": count,
        "slice_text": slice_m.group(0) if slice_m else None,
    }


def parse_fphb_connector(fphb_text: str) -> dict[str, Any]:
    conpane = fphb_text.find("<conPane")
    con_id = RE_CON_ID.search(fphb_text)
    cons = RE_CONS.search(fphb_text)
    conpane_uid = None
    if conpane >= 0:
        uid_m = re.search(r'uid="(\d+)"', fphb_text[conpane:])
        if uid_m is not None:
            conpane_uid = int(uid_m.group(1))
    return {
        "conpane_uid": conpane_uid,
        "con_id": int(con_id.group(1)) if con_id else None,
        "cons_total": int(cons.group(1)) if cons else None,
        "connection_dcos": [int(u) for u in RE_CONNECTION_DCO.findall(fphb_text)],
    }


def parse_iuse(bdhb_text: str) -> dict[str, Any]:
    m = RE_IUSE_UID.search(bdhb_text)
    if m is None:
        raise PatchError("BDHb 里找不到 iUse 节点")
    start = m.start()
    _, end = find_element_span(bdhb_text, start)
    block = bdhb_text[start:end]
    terms: list[dict[str, Any]] = []
    for tm in RE_TERM_UID.finditer(block):
        seg_start = tm.start()
        _, seg_end = find_element_span(block, seg_start)
        seg = block[seg_start:seg_end]
        td = RE_TYPE_DESC_REF.search(seg)
        pi = re.search(r"<paramIdx>(-?\d+)</paramIdx>", seg)
        of = re.search(r"<objFlags>(\d+)</objFlags>", seg)
        terms.append(
            {
                "uid": int(tm.group(1)),
                "type_desc_heap_type_id": int(td.group(1)) if td else None,
                "param_idx": int(pi.group(1)) if pi else None,
                "obj_flags": int(of.group(1)) if of else None,
            }
        )
    ct = RE_CONNECTOR_TM.search(block)
    return {
        "uid": int(m.group(1)),
        "start": start,
        "end": end,
        "block": block,
        "terms": terms,
        "connector_tm_heap_type_id": int(ct.group(1)) if ct else None,
    }


def normalize_def_text(raw: str, indent: int = 6) -> str:
    """把 callee 的 raw_def 文本整理成 caller 主 XML 的缩进风格。"""
    lines = [ln.rstrip() for ln in raw.replace("\r\n", "\n").split("\n")]
    out: list[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if idx == 0 or stripped.startswith("</"):
            out.append(" " * indent + stripped)
        else:
            out.append(" " * (indent + 2) + stripped)
    return "\n".join(out)


def load_types_doc(args: argparse.Namespace) -> dict[str, Any]:
    if getattr(args, "types", None):
        path = Path(args.types)
        if not path.is_file():
            raise PatchError("callee types 文件不存在：%s" % path, EXIT_INPUT)
        try:
            doc = json.loads(read_text(path))
        except (OSError, ValueError) as exc:
            raise PatchError("callee types 不是合法 JSON：%s (%s)" % (path, exc), EXIT_INPUT) from exc
        if not isinstance(doc, dict):
            raise PatchError("callee types 顶层不是对象：%s" % path, EXIT_INPUT)
        # 接受两种形状：裸类型闭包 {"types": [...]}，或 vi_ir 完整 IR {"types": {"types": [...]}}
        if isinstance(doc.get("types"), list):
            return doc
        nested = doc.get("types")
        if isinstance(nested, dict) and isinstance(nested.get("types"), list):
            return nested
        raise PatchError("callee types 缺少 types 列表：%s" % path, EXIT_INPUT)
    if getattr(args, "callee_extract", None):
        extract = Path(args.callee_extract)
        if not extract.is_dir():
            raise PatchError("callee 提取目录不存在：%s" % extract, EXIT_INPUT)
        main = discover_main_xml(extract)
        return vi_ir.build_types(vi_ir.MainXml(read_text(main)))
    raise PatchError("必须给 --types <file> 或 --callee-extract <dir>", EXIT_USAGE)


def heap_rows_by_flat(dthp: dict[str, Any], toplevel: dict[str, Any]) -> dict[int | None, list[int]]:
    flat_of_cons = {cons: flat for cons, flat in toplevel["rows"]}
    table: dict[int | None, list[int]] = {}
    for row in dthp["rows"]:
        flat = flat_of_cons.get(row["consolidated_type_id"])
        table.setdefault(flat, []).append(row["heap_type_id"])
    for value in table.values():
        value.sort()
    return table


def heap_to_flat(dthp: dict[str, Any], toplevel: dict[str, Any]) -> dict[int, int | None]:
    flat_of_cons = {cons: flat for cons, flat in toplevel["rows"]}
    return {row["heap_type_id"]: flat_of_cons.get(row["consolidated_type_id"]) for row in dthp["rows"]}


def type_entry(doc: dict[str, Any], flat: int | None) -> dict[str, Any] | None:
    if flat is None:
        return None
    for entry in doc.get("types") or []:
        if ft_of(entry.get("flat_type_id")) == flat:
            return entry
    return None


def connector_entry(doc: dict[str, Any]) -> dict[str, Any] | None:
    return type_entry(doc, ft_of(doc.get("connector_flat_type_id")))


def parse_def_header(def_text: str) -> dict[str, Any]:
    """从 VCTP 单个定义文本里读 Type/Pattern 与 children Flags（不依赖 build_types）。

    ``build_types`` 只返回"被使用的"类型子集，调用点 connector 定义可能不在其中，
    所以 verify 这一步直接读定义文本。
    """
    first_line = def_text[: def_text.find(">") + 1]
    type_m = re.search(r'\bType="([^"]+)"', first_line)
    pattern_m = re.search(r'\bPattern="([^"]+)"', first_line)
    func_flags_m = re.search(r'\bFuncFlags="([^"]+)"', first_line)
    child_flags = [
        "0x%04X" % int(raw, 16)
        for raw in re.findall(r'<TypeDesc\b[^>]*\bFlags="0x([0-9A-Fa-f]+)"', def_text)
    ]
    return {
        "type": type_m.group(1) if type_m else None,
        "pattern": pattern_m.group(1) if pattern_m else None,
        "func_flags": func_flags_m.group(1) if func_flags_m else None,
        "child_flags": child_flags,
    }


def child_flags(child: dict[str, Any]) -> str | None:
    value = child.get("flags_raw")
    if isinstance(value, str):
        return value
    value = child.get("flags")
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return "0x%04X" % value
    return None


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------


def build_plan(
    caller_dir: Path,
    callee_doc: dict[str, Any],
    roots: list[int] | None = None,
    match_labels: bool = False,
    callee_source: str | None = None,
) -> dict[str, Any]:
    main_xml = discover_main_xml(caller_dir)
    main_text = read_text(main_xml)
    bdhb_xml = sibling_xml(main_xml, "BDHb")
    fphb_xml = sibling_xml(main_xml, "FPHb")
    bdhb_text = read_text(bdhb_xml)
    main = vi_ir.MainXml(main_text)
    caller_doc = vi_ir.build_types(main)
    vctp = parse_vctp_defs(main_text)
    toplevel = parse_toplevel(main_text)
    dthp = parse_dthp(main_text)
    iuse = parse_iuse(bdhb_text)
    flat_by_heap = heap_to_flat(dthp, toplevel)

    conn_entry = connector_entry(callee_doc)
    if conn_entry is None:
        raise PatchError("callee types 里找不到连接器 Function 类型", EXIT_INPUT)
    callee_children = list(conn_entry.get("children") or [])
    callee_terms = [
        {
            "flat_type_id": ft_of(child.get("flat_type_id")),
            "flags": child_flags(child),
            "type": child.get("type"),
        }
        for child in callee_children
    ]

    violations: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    if len(iuse["terms"]) != len(callee_terms):
        violations.append(
            {
                "code": "TERM_COUNT_MISMATCH",
                "caller_terms": len(iuse["terms"]),
                "callee_terms": len(callee_terms),
                "detail": "调用点端子数与 callee 端子数不同；新增/删除端子需要在堆里增删 term 对象，"
                "属 G2 范围，本工具拒绝出补丁",
            }
        )

    remap = plan_remap(callee_doc, caller_doc, roots=roots, match_labels=match_labels)
    for violation in remap.get("violations") or []:
        if violation.get("code") == "ambiguous_reuse":
            warnings.append(violation)
        else:
            violations.append(violation)

    mapping = {
        ft_of(a["callee_ftid"]): ft_of(a["caller_ftid"]) for a in remap["assignments"]
    }
    expected_terms: list[dict[str, Any]] = []
    for idx, term in enumerate(callee_terms):
        expected_terms.append(
            {
                "index": idx,
                "callee_flat_type_id": hex_ft(term["flat_type_id"]),
                "caller_flat_type_id": hex_ft(mapping.get(term["flat_type_id"], term["flat_type_id"])),
                "flags": term["flags"],
                "type": term["type"],
            }
        )

    ops: list[dict[str, Any]] = []
    next_flat = max((d["flat_type_id"] for d in vctp["defs"]), default=-1) + 1
    for assignment in remap["assignments"]:
        if assignment["action"] != "append":
            continue
        callee_ft = ft_of(assignment["callee_ftid"])
        caller_ft = ft_of(assignment["caller_ftid"])
        entry = type_entry(callee_doc, callee_ft)
        if entry is None or caller_ft is None:
            continue
        children_map = {
            ft_of(k): ft_of(v) for k, v in (assignment.get("children_map") or {}).items()
        }
        raw_def = entry.get("raw_def") or {}
        raw = raw_def.get("text") or ""
        new_text = re.sub(
            r'TypeID="(\d+)"',
            lambda m, cm=children_map: 'TypeID="%d"' % (cm.get(int(m.group(1))) or int(m.group(1))),
            raw,
        )
        comment = raw_def.get("comment") or "Type Descriptor data -->"
        ops.append(
            {
                "op": "append_vctp_def",
                "order": len(ops),
                "flat_type_id": caller_ft,
                "callee_flat_type_id": hex_ft(callee_ft),
                "type": entry.get("type"),
                "comment": comment,
                "text": normalize_def_text(new_text),
            }
        )
        next_flat = max(next_flat, caller_ft + 1)

    # 调用点 connector Function：原地替换（不新增 heap 槽）
    call_site_flat = flat_by_heap.get(iuse["connector_tm_heap_type_id"])
    if call_site_flat is None:
        violations.append(
            {
                "code": "CONNECTOR_TM_UNRESOLVED",
                "heap_type_id": iuse["connector_tm_heap_type_id"],
                "detail": "iUse.connectorTM 指向的 Heap TypeID 在 DTHP 里解析不出来",
            }
        )
    else:
        existing = vctp["defs"][call_site_flat]
        callee_conn_text = (conn_entry.get("raw_def") or {}).get("text") or ""
        new_conn_text = re.sub(
            r'TypeID="(\d+)"',
            lambda m: 'TypeID="%d"' % (mapping.get(int(m.group(1))) or int(m.group(1))),
            callee_conn_text,
        )
        ops.append(
            {
                "op": "replace_vctp_def",
                "order": len(ops),
                "flat_type_id": call_site_flat,
                "role": "call_site_connector",
                "callee_flat_type_id": hex_ft(ft_of(conn_entry.get("flat_type_id"))),
                "old_text": existing["text"],
                "new_text": normalize_def_text(new_conn_text),
            }
        )

    # 端子类型：优先复用 caller 里同类型已有的 heap 槽；缺则新增（数据类型两行、Function 一行）
    heap_table = heap_rows_by_flat(dthp, toplevel)
    used: set[int] = set()
    next_heap = max((r["heap_type_id"] for r in dthp["rows"]), default=0) + 1
    next_cons = max((cons for cons, _ in toplevel["rows"]), default=0) + 1
    new_heap_rows: list[dict[str, Any]] = []
    for expected in expected_terms:
        caller_flat = ft_of(expected["caller_flat_type_id"])
        available = [h for h in heap_table.get(caller_flat, []) if h not in used]
        if available:
            expected["heap_type_id"] = available[0]
            used.add(available[0])
            continue
        entry = type_entry(caller_doc, caller_flat)
        type_name = (entry or {}).get("type") or "NumFloat64"
        rows_needed = 1 if type_name == "Function" else 2
        allocated: list[int] = []
        for _ in range(rows_needed):
            new_heap_rows.append(
                {
                    "heap_type_id": next_heap,
                    "consolidated_type_id": next_cons,
                    "flat_type_id": caller_flat,
                    "type": type_name,
                }
            )
            allocated.append(next_heap)
            next_heap += 1
            next_cons += 1
        expected["heap_type_id"] = allocated[0]
        used.add(allocated[0])
    if new_heap_rows:
        ops.append({"op": "append_heap_rows", "order": len(ops), "rows": new_heap_rows})

    for expected, term in zip(expected_terms, iuse["terms"], strict=False):
        old = term["type_desc_heap_type_id"]
        new = expected.get("heap_type_id")
        if old is None or new is None or old == new:
            continue
        ops.append(
            {
                "op": "rewrite_bdhb_typeid",
                "order": len(ops),
                "file": bdhb_xml.name,
                "iuse_uid": iuse["uid"],
                "role": "term_type_desc",
                "term_index": expected["index"],
                "term_uid": term["uid"],
                "old": old,
                "new": new,
            }
        )

    final_rows = [dict(r) for r in dthp["rows"]]
    for row in new_heap_rows:
        final_rows.append(
            {
                "heap_type_id": row["heap_type_id"],
                "consolidated_type_id": row["consolidated_type_id"],
                "type": row["type"],
            }
        )
    ops.append(
        {
            "op": "set_dthp",
            "order": len(ops),
            "index_shift": dthp["index_shift"],
            "rows": final_rows,
            "count": len(final_rows),
        }
    )

    connector_info = main.connector()
    connector_pattern = conn_entry.get("pattern")
    return {
        "schema": PLAN_SCHEMA,
        "caller": {
            "extract": str(caller_dir),
            "main_xml": main_xml.name,
            "bdhb_xml": bdhb_xml.name,
            "fphb_xml": fphb_xml.name,
            "sha256": {"main_xml": sha256_text(main_text), "bdhb_xml": sha256_text(bdhb_text)},
            "vctp": {
                "type_count": len(vctp["defs"]),
                "next_flat_type_id": next_flat,
                "toplevel_rows": [[cons, flat] for cons, flat in toplevel["rows"]],
            },
            "dthp": {
                "index_shift": dthp["index_shift"],
                "count": dthp["count"],
                "rows": dthp["rows"],
            },
            "connector": {
                "conp_index": connector_info.get("conp_index"),
                "flat_type_id": connector_info.get("flat_type_id"),
                "pattern": connector_info.get("pattern"),
                "fphb": parse_fphb_connector(read_text(fphb_xml)),
            },
            "call_site": {
                "iuse_uid": iuse["uid"],
                "terms": iuse["terms"],
                "connector_tm_heap_type_id": iuse["connector_tm_heap_type_id"],
                "connector_flat_type_id": call_site_flat,
            },
        },
        "callee": {
            "source": callee_source or "types-json",
            "connector_flat_type_id": hex_ft(ft_of(callee_doc.get("connector_flat_type_id"))),
            "pattern": connector_pattern,
            "func_flags": conn_entry.get("func_flags"),
            "roots": [hex_ft(ft_of(r)) for r in (callee_doc.get("roots_int") or [])],
            "terminal_types": [
                {
                    "flat_type_id": hex_ft(term["flat_type_id"]),
                    "flags": term["flags"],
                    "type": term["type"],
                }
                for term in callee_terms
            ],
        },
        "expected": {
            "term_flats": [item["caller_flat_type_id"] for item in expected_terms],
            "term_heap_type_ids": [item.get("heap_type_id") for item in expected_terms],
            "connector_pattern": connector_pattern,
            "connector_child_flags": [child_flags(child) for child in callee_children],
        },
        "remap": {
            "roots": remap.get("roots"),
            "signature_mode": remap.get("signature_mode"),
            "stats": remap.get("stats"),
            "assignments": remap.get("assignments"),
            "cross_refs": remap.get("cross_refs"),
            "next_ftid": remap.get("next_ftid"),
        },
        "ops": ops,
        "violations": violations,
        "warnings": warnings,
    }


def plan_ok(plan: dict[str, Any]) -> bool:
    return not plan.get("violations")


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------


def _insert(text: str, at: int, payload: str) -> str:
    return text[:at] + payload + text[at:]


def _replace_span(text: str, start: int, end: int, payload: str) -> str:
    return text[:start] + payload + text[end:]


def _rename_in_span(block: str, start: int, end: int, old: int, new: int) -> str:
    seg = block[start:end]
    new_seg = RE_TYPE_DESC_REF.sub(
        lambda m: m.group(0).replace("TypeID(%d)" % old, "TypeID(%d)" % new), seg, count=1
    )
    return block[:start] + new_seg + block[end:]


def _rewrite_bdhb(bdhb_text: str, op: dict[str, Any]) -> str:
    iuse = parse_iuse(bdhb_text)
    if op.get("iuse_uid") is not None and iuse["uid"] != op["iuse_uid"]:
        raise PatchError("BDHb iUse uid 与计划不一致")
    if op.get("role") == "connector_tm":
        new_block = RE_CONNECTOR_TM.sub(
            lambda m: m.group(0).replace("TypeID(%d)" % int(op["old"]), "TypeID(%d)" % int(op["new"])),
            iuse["block"],
            count=1,
        )
    else:
        matches = list(RE_TERM_UID.finditer(iuse["block"]))
        index = op.get("term_index")
        if index is None or index >= len(matches):
            raise PatchError("BDHb 里找不到第 %s 个 term" % index)
        seg_start = matches[index].start()
        _, seg_end = find_element_span(iuse["block"], seg_start)
        new_block = _rename_in_span(iuse["block"], seg_start, seg_end, int(op["old"]), int(op["new"]))
    return _replace_span(bdhb_text, iuse["start"], iuse["end"], new_block)


def apply_plan(plan: dict[str, Any], caller_dir: Path, out_dir: Path, force: bool = False) -> dict[str, Any]:
    if plan.get("schema") != PLAN_SCHEMA:
        raise PatchError("计划 schema 不匹配：%r" % plan.get("schema"))
    if not plan_ok(plan):
        codes = ",".join(v.get("code", "?") for v in plan.get("violations") or [])
        raise PatchError("计划含未解决的冲突（%s），拒绝 apply" % codes)
    planned_caller = Path(plan["caller"]["extract"])
    try:
        same = planned_caller.resolve() == caller_dir.resolve()
    except OSError:
        same = False
    if not same:
        raise PatchError("计划是为 %s 生成的，与 --caller %s 不一致" % (planned_caller, caller_dir))
    if out_dir.resolve() == caller_dir.resolve():
        raise PatchError("--out 不能与 --caller 相同：本工具绝不原地修改", EXIT_USAGE)
    if out_dir.exists():
        if not force:
            raise PatchError("目标目录已存在（--force 才覆盖）：%s" % out_dir, EXIT_USAGE)
        shutil.rmtree(out_dir)

    main_xml = caller_dir / plan["caller"]["main_xml"]
    bdhb_xml = caller_dir / plan["caller"]["bdhb_xml"]
    main_text = read_text(main_xml)
    bdhb_text = read_text(bdhb_xml)
    if sha256_text(main_text) != plan["caller"]["sha256"]["main_xml"]:
        raise PatchError("caller 主 XML 与计划基线不一致（文件被改动过）")
    if sha256_text(bdhb_text) != plan["caller"]["sha256"]["bdhb_xml"]:
        raise PatchError("caller BDHb 与计划基线不一致（文件被改动过）")

    shutil.copytree(caller_dir, out_dir)

    applied: list[dict[str, Any]] = []
    for op in plan["ops"]:
        kind = op["op"]
        if kind == "append_vctp_def":
            vctp = parse_vctp_defs(main_text)
            payload = (
                "      <!-- FlatTypeID %d: %s\n" % (op["flat_type_id"], op["comment"])
                + op["text"]
                + "\n"
            )
            main_text = _insert(main_text, vctp["insert_at"], payload)
            applied.append({"op": kind, "flat_type_id": op["flat_type_id"]})
        elif kind == "replace_vctp_def":
            vctp = parse_vctp_defs(main_text)
            target = vctp["defs"][op["flat_type_id"]]
            if target["text"].strip() != op["old_text"].strip():
                raise PatchError("调用点 connector 定义与计划里的 old_text 不一致")
            main_text = _replace_span(main_text, target["start"], target["end"], op["new_text"])
            applied.append({"op": kind, "flat_type_id": op["flat_type_id"]})
        elif kind == "append_heap_rows":
            toplevel = parse_toplevel(main_text)
            rows = sorted(op["rows"], key=lambda r: r["consolidated_type_id"])
            payload = "".join(
                '      <TypeDesc Index="%d" FlatTypeID="%d" />\n'
                % (row["consolidated_type_id"], row["flat_type_id"])
                for row in rows
            )
            main_text = _insert(main_text, toplevel["insert_at"], payload)
            applied.append({"op": kind, "rows": len(rows)})
        elif kind == "set_dthp":
            dthp = parse_dthp(main_text)
            lines = [
                "      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->"
                % (row["heap_type_id"], row["consolidated_type_id"], row["type"])
                for row in op["rows"]
            ]
            lines.append(
                '      <TypeDescSlice IndexShift="%d" Count="%d" />'
                % (op["index_shift"], op["count"])
            )
            body = "\n".join(lines) + "\n"
            main_text = _replace_span(main_text, dthp["content_start"], dthp["content_end"], body)
            applied.append({"op": kind, "count": op["count"]})
        elif kind == "rewrite_bdhb_typeid":
            bdhb_text = _rewrite_bdhb(bdhb_text, op)
            applied.append({"op": kind, "role": op["role"], "old": op["old"], "new": op["new"]})
        else:
            raise PatchError("未知 op：%r" % kind)

    (out_dir / plan["caller"]["main_xml"]).write_text(main_text, encoding="utf-8", newline="")
    (out_dir / plan["caller"]["bdhb_xml"]).write_text(bdhb_text, encoding="utf-8", newline="")
    return {"out": str(out_dir), "applied": applied, "ops": len(applied)}


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------


def _uid_analyze(extract_dir: Path) -> dict[str, Any]:
    path = REPO / "gen" / "scripts" / "uid_graph.py"
    if not path.is_file():
        return {"available": False}
    spec = importlib.util.spec_from_file_location("_vi_call_patch_uid_graph", path)
    if spec is None or spec.loader is None:
        return {"available": False}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    xmls = [
        p
        for p in sorted(extract_dir.glob("*.xml"))
        if p.name.split("_")[-1].lower() in ("bdhb.xml", "fphb.xml")
    ]
    if not xmls:
        return {"available": False}
    defs, _refs, _classes, _refcount, dangling, duplicates = module.analyze(module.build(xmls))
    return {
        "available": True,
        "files": [p.name for p in xmls],
        "dangling": [{"uid": uid, "path": p, "tag": tag} for uid, p, tag in dangling[:20]],
        "dangling_count": len(dangling),
        "duplicates": {str(uid): len(items) for uid, items in list(duplicates.items())[:20]},
        "duplicate_count": len(duplicates),
        "defs": len(defs),
    }


def verify_extract(plan: dict[str, Any], extract_dir: Path) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    codes: list[str] = []

    def add(name: str, ok: bool, code: str, detail: Any = None) -> None:
        checks.append({"name": name, "ok": ok, "code": None if ok else code, "detail": detail})
        if not ok and code not in codes:
            codes.append(code)

    main_xml = extract_dir / plan["caller"]["main_xml"]
    bdhb_xml = extract_dir / plan["caller"]["bdhb_xml"]
    fphb_xml = extract_dir / plan["caller"]["fphb_xml"]
    for path in (main_xml, bdhb_xml, fphb_xml):
        if not path.is_file():
            add("extract-files", False, "MISSING_FILE", str(path))
            return {"extract": str(extract_dir), "checks": checks, "codes": codes, "ok": False}

    main_text = read_text(main_xml)
    bdhb_text = read_text(bdhb_xml)
    main = vi_ir.MainXml(main_text)
    vctp = parse_vctp_defs(main_text)
    toplevel = parse_toplevel(main_text)
    dthp = parse_dthp(main_text)
    iuse = parse_iuse(bdhb_text)
    flat_by_heap = heap_to_flat(dthp, toplevel)

    # 1) 连接器不变
    baseline = plan["caller"]["connector"]
    current_conn = main.connector()
    fphb_conn = parse_fphb_connector(read_text(fphb_xml))
    conn_ok = (
        current_conn.get("flat_type_id") == baseline.get("flat_type_id")
        and current_conn.get("pattern") == baseline.get("pattern")
        and fphb_conn.get("con_id") == baseline["fphb"].get("con_id")
        and fphb_conn.get("cons_total") == baseline["fphb"].get("cons_total")
        and fphb_conn.get("connection_dcos") == baseline["fphb"].get("connection_dcos")
    )
    add(
        "connector-unchanged",
        conn_ok,
        "CONNECTOR_CHANGED",
        {
            "flat_type_id": [baseline.get("flat_type_id"), current_conn.get("flat_type_id")],
            "pattern": [baseline.get("pattern"), current_conn.get("pattern")],
            "con_id": [baseline["fphb"].get("con_id"), fphb_conn.get("con_id")],
            "cons_total": [baseline["fphb"].get("cons_total"), fphb_conn.get("cons_total")],
            "dcos": [baseline["fphb"].get("connection_dcos"), fphb_conn.get("connection_dcos")],
        },
    )

    # 2) FlatTypeID 闭包完整
    defined_flats = {d["flat_type_id"] for d in vctp["defs"]}
    missing: list[dict[str, Any]] = []
    for definition in vctp["defs"]:
        for raw in RE_CHILD_TYPEID.findall(definition["text"]):
            flat = int(raw)
            if flat not in defined_flats:
                missing.append(
                    {"where": "VCTP child", "flat_type_id": flat, "in_def": definition["flat_type_id"]}
                )
    for cons, flat in toplevel["rows"]:
        if flat not in defined_flats:
            missing.append({"where": "TopLevel", "index": cons, "flat_type_id": flat})
    cons_set = {cons for cons, _ in toplevel["rows"]}
    unknown_cons = [
        row["heap_type_id"] for row in dthp["rows"] if row["consolidated_type_id"] not in cons_set
    ]
    if unknown_cons:
        missing.append({"where": "DTHP", "heap_type_ids": unknown_cons[:20]})
    add("flattypeid-closure", not missing, "MISSING_TYPE", missing[:20])

    # 3) DTHP 与 TopLevel 一致性
    expected_count = len(toplevel["rows"]) - dthp["index_shift"] + 1
    dthp_ok = (
        dthp["count"] == len(dthp["rows"])
        and len(dthp["rows"]) == expected_count
        and dthp["count"] == expected_count
    )
    add(
        "dthp-consistency",
        dthp_ok,
        "DTHP_INCONSISTENT",
        {"slice_count": dthp["count"], "heap_rows": len(dthp["rows"]), "expected": expected_count},
    )

    # 4) 调用点端子类型 == callee 端子类型
    expected = plan["expected"]
    term_ok = len(iuse["terms"]) == len(expected["term_flats"])
    term_actual: list[dict[str, Any]] = []
    for term, want_flat_hex in zip(iuse["terms"], expected["term_flats"], strict=False):
        flat = flat_by_heap.get(term["type_desc_heap_type_id"])
        term_actual.append(
            {
                "term_uid": term["uid"],
                "heap_type_id": term["type_desc_heap_type_id"],
                "flat_type_id": hex_ft(flat) if flat is not None else None,
                "expected": want_flat_hex,
            }
        )
        if flat is None or hex_ft(flat) != want_flat_hex:
            term_ok = False
    add("call-site-terminal-types", term_ok, "TYPE_MISMATCH", term_actual)

    # 5) 调用点 connector Function 的 Pattern / children Flags
    call_site_flat = flat_by_heap.get(iuse["connector_tm_heap_type_id"])
    conn_ok2 = False
    conn_detail: dict[str, Any] = {"heap_type_id": iuse["connector_tm_heap_type_id"]}
    if call_site_flat is not None and call_site_flat < len(vctp["defs"]):
        header = parse_def_header(vctp["defs"][call_site_flat]["text"])
        conn_detail.update(
            {
                "flat_type_id": hex_ft(call_site_flat),
                "type": header["type"],
                "pattern": header["pattern"],
                "child_flags": header["child_flags"],
                "expected_pattern": expected["connector_pattern"],
                "expected_flags": expected["connector_child_flags"],
            }
        )
        conn_ok2 = (
            header["type"] == "Function"
            and header["pattern"] == expected["connector_pattern"]
            and header["child_flags"] == expected["connector_child_flags"]
        )
    else:
        conn_detail["detail"] = "connectorTM 的 Heap TypeID 解析不到 FlatTypeID"
    add("call-site-connector", conn_ok2, "TYPE_MISMATCH", conn_detail)

    # 6) uid 图
    uids = _uid_analyze(extract_dir)
    if not uids.get("available"):
        add("uid-graph", True, "UID_GRAPH_UNAVAILABLE", {"skipped": True})
    else:
        add("uid-dangling", uids["dangling_count"] == 0, "UID_DANGLING", uids["dangling"])
        add("uid-duplicates", uids["duplicate_count"] == 0, "UID_DUPLICATE", uids["duplicates"])

    return {
        "extract": str(extract_dir),
        "plan": plan["schema"],
        "checks": checks,
        "codes": codes,
        "ok": not codes,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def cmd_plan(args: argparse.Namespace) -> int:
    caller = Path(args.caller)
    if not caller.is_dir():
        raise PatchError("caller 提取目录不存在：%s" % caller, EXIT_USAGE)
    callee_doc = load_types_doc(args)
    roots = None
    if args.roots:
        roots = [ft_of(token.strip()) for token in args.roots.split(",") if token.strip()]
    plan = build_plan(
        caller,
        callee_doc,
        roots=roots,
        match_labels=args.match_labels,
        callee_source=str(args.types or args.callee_extract),
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    if args.json:
        _print_json(plan)
    else:
        print("PLAN_SAVED=%s" % out)
        print("PLAN_OPS=%d" % len(plan["ops"]))
        print("PLAN_VIOLATIONS=%d" % len(plan["violations"]))
        print("PLAN_WARNINGS=%d" % len(plan["warnings"]))
        for violation in plan["violations"]:
            print("  VIOLATION %s: %s" % (violation.get("code"), violation.get("detail")))
        for warning in plan["warnings"]:
            print("  WARNING %s: %s" % (warning.get("code"), warning.get("detail")))
    return EXIT_OK if plan_ok(plan) else EXIT_INPUT


def cmd_apply(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    if not plan_path.is_file():
        raise PatchError("计划文件不存在：%s" % plan_path, EXIT_USAGE)
    try:
        plan = json.loads(read_text(plan_path))
    except ValueError as exc:
        raise PatchError("计划不是合法 JSON：%s" % exc) from exc
    caller = Path(args.caller)
    if not caller.is_dir():
        raise PatchError("caller 提取目录不存在：%s" % caller, EXIT_USAGE)
    result = apply_plan(plan, caller, Path(args.out), force=args.force)
    if args.json:
        _print_json(result)
    else:
        print("APPLY_OUT=%s" % result["out"])
        print("APPLY_OPS=%d" % result["ops"])
        for item in result["applied"]:
            print("  %s" % json.dumps(item, ensure_ascii=False, sort_keys=True))
    return EXIT_OK


def cmd_verify(args: argparse.Namespace) -> int:
    extract = Path(args.extract)
    if not extract.is_dir():
        raise PatchError("提取目录不存在：%s" % extract, EXIT_USAGE)
    if not args.plan:
        raise PatchError("verify 需要 --plan（基线来自计划）", EXIT_USAGE)
    plan_path = Path(args.plan)
    if not plan_path.is_file():
        raise PatchError("计划文件不存在：%s" % plan_path, EXIT_USAGE)
    plan = json.loads(read_text(plan_path))
    report = verify_extract(plan, extract)
    if args.json:
        _print_json(report)
    else:
        print("VERIFY_RESULT=%s" % ("PASS" if report["ok"] else "FAIL"))
        passed = sum(1 for c in report["checks"] if c["ok"])
        print("VERIFY_CHECKS=%d/%d" % (passed, len(report["checks"])))
        if report["codes"]:
            print("VERIFY_CODES=%s" % ",".join(report["codes"]))
        for check in report["checks"]:
            if not check["ok"]:
                detail = json.dumps(check["detail"], ensure_ascii=False)
                print("  FAIL %s [%s] %s" % (check["name"], check["code"], detail[:600]))
    return EXIT_OK if report["ok"] else EXIT_VERIFY


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vi_call_patch",
        description="vi.lib 调用点类型写回：plan / apply / verify（零 COM，纯静态）",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_plan = sub.add_parser("plan", help="生成确定性补丁计划 JSON")
    p_plan.add_argument("--caller", required=True, help="caller 提取目录（含 <VCTP> 主 XML）")
    p_plan.add_argument("--types", help="callee 类型闭包 JSON（tools/vi_ir.py --types 产出）")
    p_plan.add_argument("--callee-extract", help="改用 callee 提取目录现场推导类型闭包")
    p_plan.add_argument("--roots", help="逗号分隔的 callee FlatTypeID 根（默认取连接器端子类型）")
    p_plan.add_argument("--match-labels", action="store_true", help="类型判同严格到 Label")
    p_plan.add_argument("--out", required=True, help="计划输出路径")
    p_plan.add_argument("--json", action="store_true", help="把计划打到 stdout")
    p_plan.set_defaults(func=cmd_plan)

    p_apply = sub.add_parser("apply", help="按计划生成新的 caller 提取目录")
    p_apply.add_argument("--plan", required=True)
    p_apply.add_argument("--caller", required=True)
    p_apply.add_argument("--out", required=True, help="新的 caller 提取目录（不得与 --caller 相同）")
    p_apply.add_argument("--force", action="store_true", help="目标目录已存在时先删除")
    p_apply.add_argument("--json", action="store_true")
    p_apply.set_defaults(func=cmd_apply)

    p_verify = sub.add_parser("verify", help="静态断言 apply 产物")
    p_verify.add_argument("--extract", required=True)
    p_verify.add_argument("--plan", required=True)
    p_verify.add_argument("--json", action="store_true")
    p_verify.set_defaults(func=cmd_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except PatchError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
