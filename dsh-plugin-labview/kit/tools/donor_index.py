#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/donor_index.py —— 扫描本仓已有的 iUse/polyIUse donor，产出可重生成的索引。

背景（task-31）：`gen/scripts/call_plan.py` 旧版把 donor 写死成 1 端子（iuse1）与
3 端子（iuse3）两张表，并假设「端子数 → donor」；这导致 ≥4 端子的 callee
（System Exec.vi 11 端子、Open Venv Python Session.vi 5 端子）直接 `NEEDS_DONOR`。
D-014 明确要求按**类型签名**选 donor，不得按端子数猜。本工具负责把「本仓到底有
哪些 donor、每个 donor 的调用点端子签名长什么样」变成一份机器可读的构建产物：

    gen/scan/refs/donor_index.json      # schema = donor_index/v1

索引来源：`gen/scan/refs/**` 与 `gen/extract/**` 里任何含 iUse/polyIUse 节点的
提取目录（每个目录 = 一次 `readRSRC -x` 的产物，主 XML + `*_BDHb.xml`）。

每个 donor 条目记录：
  donor_id / donor_dir        提取目录（相对仓库路径）
  main_xml / bdhb_xml       主 XML 与 BD 堆 XML 文件名
  fphb_xml / con_id         若存在 FPHb：该 VI 自身连接器的 conId（参考值）
  iuse_uid / label          iUse 节点 uid 与标签文本（被调 VI 名）
  term_count                调用点端子数
  terms[]                   每端子：order/param_idx/kind/type/flat/flags/direction
  signature {count, items, key}
                             每端子 (LabVIEW 类型名, direction) 排序后的多重集——
                             **与 tools/samples.py::signature_key() 逐字节同构**，
                             例 `NumFloat64:input|NumFloat64:input|NumFloat64:output`
  signature_kind {count, items, key}
                             每端子 (kind, direction) 的粗粒度分桶（D-016 分桶口径，
                             call_plan 的 partial 差异明细用它）
  call_site {pattern, ...}  调用点连接器（connectorTM → VCTP Function）的图案与
                            每端子 flags，供 build 阶段写回/校验使用
  source_vi                 该 donor 来自哪个 VI（存在时给相对路径，否则 null）

口径约定（与 components/samples.json D-016 对齐）：
  * `signature.items` 是排序后的 `"<LabVIEW 类型名>:<direction>"` 字符串多重集
    （与 `tools/samples.py::signature_key()` / `components/samples.json` 的
    `signature` 串同一写法，可逐串对拍）；
  * `signature_kind.items` 是同一串的 kind 版本（`numeric:input` 等），
    仅用于粗粒度分桶与 partial 差异；
  * `pattern`/`conId` 字段名与 D-016 完全一致（`pattern`、`conId`）；
  * 本文件是**构建产物**，可随时 `python tools/donor_index.py` 重生成。

CLI:
  python tools/donor_index.py                     # 重写 gen/scan/refs/donor_index.json
  python tools/donor_index.py --json              # 打印索引到 stdout（不写盘）
  python tools/donor_index.py --check             # 与仓内索引比对，漂移则 rc=1
  python tools/donor_index.py --root gen/extract  # 只扫指定根（可重复）

退出码：0 OK / 1 --check 发现漂移 / 2 用法或 IO 错误。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GEN = REPO / "gen"
DEFAULT_ROOTS = (GEN / "scan" / "refs", GEN / "extract")
DEFAULT_OUT = GEN / "scan" / "refs" / "donor_index.json"

SCHEMA = "donor_index/v1"

EXIT_OK = 0
EXIT_DRIFT = 1
EXIT_USAGE = 2

# 类型名前缀 → kind（与 gen/scripts/call_plan.py::terminal_kind 保持同一口径，
# 并补齐 donor 里可能出现的 Array/TypeDef/PtrTo 等）。
KIND_MAP = {
    "Num": "numeric",
    "Boolean": "boolean",
    "String": "string",
    "Path": "path",
    "Cluster": "cluster",
    "Refnum": "refnum",
    "Void": "void",
    "Array": "array",
    "TypeDef": "typedef",
    "PtrTo": "ptr",
}

_TYPEDESC_RE = re.compile(r"TypeID\((\d+)\)")
_IUSE_CLASSES = ("iUse", "polyIUse")
_BLOCK_SUFFIXES = ("_BDHb.xml", "_FPHb.xml", "_BDEx.xml", "_FPEx.xml")


def terminal_kind(type_name: str | None) -> str:
    """LabVIEW 类型名 → 类别（NumFloat64 → numeric）。"""
    for prefix, kind in KIND_MAP.items():
        if (type_name or "").startswith(prefix):
            return kind
    return "other"


def _as_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_int_auto(value, default=None):
    """接受 int / '3' / '0x0900' 三种写法。"""
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            return int(text, 16) if text.lower().startswith("0x") else int(text)
        except ValueError:
            return default
    if value is None:
        return default
    return _as_int(value, default)


def find_main_xml(extract_dir: Path) -> Path | None:
    """提取目录的主 XML：优先 skl.xml / main.xml，其次唯一的非块 XML。"""
    for name in ("skl.xml", "main.xml"):
        candidate = extract_dir / name
        if candidate.is_file():
            return candidate
    loose = [p for p in sorted(extract_dir.glob("*.xml"))
             if not p.name.endswith(_BLOCK_SUFFIXES)]
    return loose[0] if len(loose) == 1 else None


def find_block_xml(extract_dir: Path, suffix: str) -> Path | None:
    hits = sorted(extract_dir.glob("*" + suffix))
    return hits[0] if hits else None


class MainIndex:
    """主 XML 的三套编号空间：VCTP FlatTypeID / TopLevel Index / heap TypeID。"""

    def __init__(self, text: str):
        root = ET.fromstring(text)
        section = root.find(".//VCTP/Section")
        if section is None:
            raise ValueError("主 XML 缺少 VCTP/Section")
        self.defs = []
        for index, elem in enumerate(list(section)):
            if elem.tag != "TypeDesc":
                continue
            children = []
            for child in list(elem):
                if child.tag != "TypeDesc":
                    continue
                children.append({
                    "type_id": _as_int(child.get("TypeID"), 0),
                    "flags": child.get("Flags") or "0x0000",
                })
            self.defs.append({
                "index": index,
                "type": elem.get("Type") or "Void",
                "pattern": elem.get("Pattern"),
                "func_flags": elem.get("FuncFlags"),
                "label": elem.get("Label") or "",
                "children": children,
            })
        dthp = root.find(".//DTHP/Section/TypeDescSlice")
        if dthp is None:
            raise ValueError("主 XML 缺少 DTHP/TypeDescSlice")
        self.index_shift = _as_int(dthp.get("IndexShift"), 0) or 0
        self.dthp_count = _as_int(dthp.get("Count"), 0) or 0
        self.toplevel: dict[int, int] = {}
        for row in root.findall(".//TopLevel/TypeDesc"):
            index = _as_int(row.get("Index"))
            flat = _as_int(row.get("FlatTypeID"))
            if index is not None and flat is not None:
                self.toplevel[index] = flat

    def heap_to_flat(self, heap_type_id: int) -> int | None:
        return self.toplevel.get(heap_type_id + self.index_shift - 1)

    def flat_type(self, flat: int | None) -> str | None:
        if flat is None or not (0 <= flat < len(self.defs)):
            return None
        return self.defs[flat]["type"]

    def flat_kind(self, flat: int | None, _depth: int = 0) -> str | None:
        """D-017 规范 kind：Array → `Array<元素>`（取第一个非 Void 子 TypeID）。"""
        name = self.flat_type(flat)
        if name is None or name != "Array" or _depth >= 8:
            return name
        elem = None
        for child in self.defs[flat]["children"]:
            cft = child.get("type_id")
            if self.flat_type(cft) not in (None, "Void"):
                elem = cft
                break
        if elem is None:
            return "Array"
        elem_kind = self.flat_kind(elem, _depth + 1)
        return f"Array<{elem_kind}>" if elem_kind else "Array"


def _direction_from_flags(flags: str | None) -> str:
    """连接器子项 Flags：0x0100 位 = 输出方向（IR_TYPES_result.md §3.2）。

    实测：0x0900/0x0D08 → output；0x0800/0x0A00/0x0200/0x1200 → input。
    """
    value = _as_int_auto(flags, 0) or 0
    return "output" if value & 0x0100 else "input"


def parse_iuse_nodes(bdhb_text: str, main: MainIndex) -> list[dict]:
    """解析 BD 堆 XML 里所有 iUse/polyIUse 节点（termList + connectorTM）。

    用 ElementTree 做真正的嵌套解析（不能用非贪婪正则：term 元素本身也以
    `</SL__arrayElement>` 结尾，会把 iUse 的 body 提前截断——task-31 踩过）。
    """
    try:
        root = ET.fromstring(bdhb_text)
    except ET.ParseError as exc:
        raise ValueError(f"BD 堆 XML 解析失败: {exc}") from exc
    nodes = []
    for elem in root.iter("SL__arrayElement"):
        if elem.get("class") not in _IUSE_CLASSES:
            continue
        uid = _as_int(elem.get("uid"))
        term_list = elem.find("termList")
        if term_list is None:
            continue
        conn_text = elem.findtext("connectorTM") or ""
        conn_match = _TYPEDESC_RE.search(conn_text)
        call_site = None
        conn_heap = None
        if conn_match:
            conn_heap = _as_int(conn_match.group(1))
            flat = main.heap_to_flat(conn_heap)
            definition = main.defs[flat] if flat is not None else None
            call_site = {
                "connector_flat_type_id": flat,
                "pattern": definition["pattern"] if definition else None,
                "func_flags": definition["func_flags"] if definition else None,
                "child_flags": [c["flags"] for c in definition["children"]]
                if definition else [],
                "connector_heap_type_id": conn_heap,
            }
        terms = []
        for order, term in enumerate(term_list.findall("SL__arrayElement")):
            dco = term.find("dco")
            if dco is None:
                continue
            td = _TYPEDESC_RE.search(dco.findtext("typeDesc") or "")
            heap = _as_int(td.group(1)) if td else None
            flat = main.heap_to_flat(heap) if heap is not None else None
            param = _as_int(dco.findtext("paramIdx"))
            obj = _as_int(term.findtext("objFlags"), 0) or 0
            flags = call_site["child_flags"][order] if (
                call_site and order < len(call_site["child_flags"])) else None
            if flags is not None:
                direction = _direction_from_flags(flags)
            else:
                # 回退：term 级 objFlags 的 0x8000 位在实测样本里只出现在输出端子
                direction = "output" if obj & 0x8000 else "input"
            type_name = main.flat_kind(flat)
            terms.append({
                "order": order,
                "param_idx": 0 if param is None else param,
                "term_uid": _as_int(term.get("uid")),
                "heap_type_id": heap,
                "flat_type_id": flat,
                "type": type_name,
                "kind": terminal_kind(type_name),
                "flags": flags,
                "direction": direction,
            })
        terms.sort(key=lambda t: (t["param_idx"], t["order"]))
        # 跨文件签名口径（与 tools/samples.py::signature_key() 逐字节同构）：
        # 每端子 (LabVIEW 类型名, direction) 排序多重集。
        signature = {
            "count": len(terms),
            "items": sorted(f"{t['type']}:{t['direction']}" for t in terms),
        }
        signature["key"] = "|".join(signature["items"])
        # 粗粒度 kind 口径（D-016 分桶；call_plan 的 partial 差异明细用它）。
        signature_kind = {
            "count": len(terms),
            "items": sorted(f"{t['kind']}:{t['direction']}" for t in terms),
        }
        signature_kind["key"] = "|".join(signature_kind["items"])
        label = elem.findtext("label/textRec/text") or ""
        label = label.strip().strip('"') or None
        nodes.append({
            "node_class": elem.get("class"),
            "iuse_uid": uid,
            "label": label,
            "term_count": len(terms),
            "terms": terms,
            "signature": signature,
            "signature_kind": signature_kind,
            "call_site": call_site,
        })
    return nodes


def _donor_con_id(fphb: Path | None) -> int | None:
    if fphb is None or not fphb.is_file():
        return None
    text = fphb.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"<conId>(\d+)</conId>", text)
    return _as_int(match.group(1)) if match else None


def _source_vi(extract_dir: Path, repo: Path) -> str | None:
    """donor 来自哪个 VI：优先 gen/out、gen/templates 下的同名 VI。"""
    for folder in ("out", "templates"):
        candidate = repo / "gen" / folder / (extract_dir.name + ".vi")
        if candidate.is_file():
            return candidate.relative_to(repo).as_posix()
    return None


# 不计入索引的易变目录前缀（实验/试跑产物，每次运行都可能出现或消失）
VOLATILE_PREFIXES = ("m3a1_", "vibe_")


def scan_extract(extract_dir: Path, repo: Path = REPO) -> list[dict]:
    """扫一个提取目录，返回若干 donor 条目（可能含多个 iUse 节点）。"""
    main_xml = find_main_xml(extract_dir)
    bdhb = find_block_xml(extract_dir, "_BDHb.xml")
    if main_xml is None or bdhb is None:
        return []
    try:
        main = MainIndex(main_xml.read_text(encoding="utf-8", errors="replace"))
    except (ET.ParseError, ValueError, OSError):
        return []
    nodes = parse_iuse_nodes(
        bdhb.read_text(encoding="utf-8", errors="replace"), main)
    if not nodes:
        return []
    fphb = find_block_xml(extract_dir, "_FPHb.xml")
    con_id = _donor_con_id(fphb)
    rel_dir = extract_dir.relative_to(repo).as_posix() if (
        extract_dir.is_relative_to(repo)) else extract_dir.as_posix()
    entries = []
    for node in nodes:
        node.update({
            "donor_id": extract_dir.name,
            "donor_dir": rel_dir,
            "main_xml": main_xml.name,
            "bdhb_xml": bdhb.name,
            "fphb_xml": fphb.name if fphb else None,
            "con_id": con_id,
            "source_vi": _source_vi(extract_dir, repo),
        })
        entries.append(node)
    return entries


def scan(roots: tuple[Path, ...] | list[Path] = DEFAULT_ROOTS,
         repo: Path = REPO) -> dict:
    """扫描所有根目录，返回完整索引 dict（确定性顺序）。"""
    donors: list[dict] = []
    scanned = 0
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for extract_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            if extract_dir.name.startswith(VOLATILE_PREFIXES):
                # 实验/试跑产物（如 exp_skeleton_connector 的 m3a1_caller*、离线生成的 vibe_*）
                # 会随每次运行出现或消失；把它们算进索引会让 `--check` 永远 DRIFT。
                continue
            scanned += 1
            donors.extend(scan_extract(extract_dir, repo=repo))
    donors.sort(key=lambda d: (d["donor_dir"], d["iuse_uid"], d["node_class"]))
    by_signature: dict[str, int] = {}
    by_term_count: dict[str, int] = {}
    for donor in donors:
        by_signature[donor["signature"]["key"]] = (
            by_signature.get(donor["signature"]["key"], 0) + 1)
        key = str(donor["term_count"])
        by_term_count[key] = by_term_count.get(key, 0) + 1
    return {
        "schema": SCHEMA,
        "generated_by": "tools/donor_index.py",
        "roots": [Path(r).as_posix() for r in roots],
        "summary": {
            "extracts_scanned": scanned,
            "donors": len(donors),
            "with_iuse": len(donors),
            "max_term_count": max((d["term_count"] for d in donors), default=0),
            "by_term_count": dict(sorted(by_term_count.items(),
                                         key=lambda kv: int(kv[0]))),
            "by_signature": dict(sorted(by_signature.items())),
            "signature_scheme": (
                "每端子 (LabVIEW 类型名, direction) 排序多重集，与 "
                "tools/samples.py::signature_key() 同串；另附 signature_kind "
                "(kind, direction) 分桶"),
        },
        "donors": donors,
    }


def dumps(index: dict) -> str:
    return json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="扫描 iUse/polyIUse donor 并生成索引")
    ap.add_argument("--root", action="append", default=None,
                    help="扫描根目录（可重复；默认 gen/scan/refs + gen/extract）")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="输出索引路径")
    ap.add_argument("--json", action="store_true", help="把索引打到 stdout")
    ap.add_argument("--check", action="store_true",
                    help="只与仓内索引比对，漂移返回 1")
    ap.add_argument("--quiet", action="store_true", help="只打最后一行摘要")
    args = ap.parse_args(argv)

    roots = tuple(Path(r) for r in args.root) if args.root else DEFAULT_ROOTS
    try:
        index = scan(roots)
    except OSError as exc:
        print(f"DONOR_INDEX=ERROR {exc}")
        return EXIT_USAGE
    text = dumps(index)
    summary = index["summary"]
    line = ("DONOR_INDEX=%d donors/%d extracts max_term_count=%d out=%s"
            % (summary["donors"], summary["extracts_scanned"],
               summary["max_term_count"], Path(args.out)))
    if args.json:
        sys.stdout.write(text)
        print(line, file=sys.stderr)
        return EXIT_OK
    if args.check:
        out = Path(args.out)
        if not out.is_file():
            print(f"DONOR_INDEX=DRIFT 索引不存在: {out}")
            return EXIT_DRIFT
        current = out.read_text(encoding="utf-8")
        if current != text:
            print(f"DONOR_INDEX=DRIFT 索引与重生成结果不一致: {out}")
            return EXIT_DRIFT
        print(f"DONOR_INDEX=OK 索引可重生成且一致: {out}")
        return EXIT_OK
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    if args.quiet:
        print(line)
    else:
        print(line)
        print("BY_TERM_COUNT=%s"
              % json.dumps(summary["by_term_count"], sort_keys=True))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
