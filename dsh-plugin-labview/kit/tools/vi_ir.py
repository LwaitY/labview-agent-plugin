#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vi_ir.py --- 任意 LabVIEW VI 的只读「接口 IR」提取器（M3-a 静态半程）

用途
----
不启动 LabVIEW、不调用 COM/VBS，把一个 `.vi` 文件解析成 JSON：
连接器端子（位置 / 名称 / 类型 / 方向 / DCO uid）、前面板控件与指示器、
以及该 VI 依赖的子 VI（LIvi 的 VIVI + LIbd 的 IUVI/PUPV 链接对象）。

原理（每一步都在 `docs/review/IR_result.md` 有实测依据）
-------------------------------------------------------
1. 用 vendored `lib/pylabview` 的 `readRSRC.py -x` 把 VI 的 RSRC 段导出成 XML
   （只读；产物写 `%TEMP%`；`PYTHONPATH` 指向 `lib/pylabview`，不复制、不安装）。
2. `main.xml`:
   - `<LVSR>`         → VI 名 + LabVIEW 保存版本；
   - `<CONP>`         → 连接器类型（TypeID 即 `<TopLevel>` 的 Index）；
   - `<VCTP>`         → `FlatTypeID n` 的类型定义（`Type=` 与 `Label=`），
                        其中 `Type="Function"` 的那条就是连接器，其子 `<TypeDesc>` 顺序
                        = 端子槽位，`Flags` 的 `0x0100` 位 = 输出（实测 3 个 VI / 7 端子）；
   - `<TopLevel>`     → `Index → FlatTypeID` 映射；
   - `<DTHP>`         → `Heap TypeID → Consolidated TypeID(=Index)` 映射
                        （注释行给出；缺失时按 `TypeDescSlice IndexShift` 推算 `Index = heap + IndexShift - 1`）；
   - `<LIvi>/<LIbd>`  → 依赖的 VI 链接对象（VIVI / IUVI / PUPV）。
3. `main_FPHb.xml`（前面板堆）:
   - `<conPane uid=...><cons elements=N>` 的每一项 `<ConpaneConnection index=k><ConnectionDCO uid=u>`；
   - `u` 指向 `class="fPDCO" uid=u` 的前面板对象：`objFlags` 的 bit0 = 指示器、
     `typeDesc` 是 heap TypeID、`conNum` 是端子槽位（0 会被序列化省略）。
   注意 `elements=N` 是**槽位数**而不是数组长度，必须按 `index`/`conNum` 读。

文本编码
--------
LabVIEW 中文版把控件名按系统代码页（GBK）存成字节；pylabview 用 `mac_roman`
解码后写出 UTF-8 XML（RSRC 根节点 `Encoding="mac_roman"` 即此意）。
因此 `Label` 需要 `label.encode("mac_roman").decode("gbk")` 还原，
与仓库既有 `gen/scripts/fixtext.py:22` 的规则一致。JSON 同时保留 `name_raw`。

用法
----
    python -X utf8 tools/vi_ir.py "<vi 路径>"              # 人读摘要
    python -X utf8 tools/vi_ir.py "<vi 路径>" --json       # 完整 JSON（stdout）
    python -X utf8 tools/vi_ir.py "<vi 路径>" --json -o out.json
    python -X utf8 tools/vi_ir.py "<vi 路径>" --keep       # 保留 %TEMP% 解包目录

退出码：0 成功 · 2 参数/文件错误 · 3 UNSUPPORTED（.llb 目录等不可静态解析的输入）

只读保证
--------
不写输入文件；解包目录建在 `%TEMP%/vi_ir_*` 并在退出时删除（`--keep` 除外）；
`source_sha256` 记录输入指纹，输出里另有 `source_changed_after_extract` 自检位。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PYLABVIEW_DIR = REPO_ROOT / "lib" / "pylabview"
READRSRC_PY = PYLABVIEW_DIR / "pylabview" / "readRSRC.py"
TEXT_ENCODING_DEFAULT = "mac_roman"

# ---------------------------------------------------------------- 正则（XML 是
# pylabview 生成的固定形状，用正则比 ElementTree 更稳：需要保留注释里的 FlatTypeID 序号）
RE_VERSION = re.compile(r"<Version\s([^/>]*)/>")
RE_RSRC_ATTRS = re.compile(r"<RSRC\s([^>]*)>")
RE_LVSR_NAME = re.compile(r"<LVSR>.*?<Section[^>]*Name=\"([^\"]*)\"", re.S)
RE_CONP_TID = re.compile(
    r"<CONP>\s*(?:<!--.*?-->\s*)?<Section[^>]*>\s*<TypeDesc TypeID=\"(\d+)\"", re.S)
RE_CPC2_TID = re.compile(
    r"<CPC2>\s*(?:<!--.*?-->\s*)?<Section[^>]*>\s*<TypeDesc TypeID=\"(\d+)\"", re.S)
RE_TL_ROW = re.compile(r"<TypeDesc Index=\"(\d+)\" FlatTypeID=\"(\d+)\" />")
RE_DTHP_ROW = re.compile(r"<!--\s*Heap TypeID\s+(\d+) = Consolidated TypeID\s+(\d+)")
RE_DTHP_SLICE = re.compile(r"<TypeDescSlice IndexShift=\"(\d+)\"")
RE_DEF_SPLIT = re.compile(r"<!-- FlatTypeID (\d+): ")
RE_FLAT_NUM = re.compile(r"<TypeDesc TypeID=\"(\d+)\" Flags=\"(0x[0-9A-Fa-f]+)\" />")
RE_CONPANE = re.compile(r"<conPane class=\"conPane\" uid=\"(\d+)\">")
RE_CONS_ATTRS = re.compile(r"<cons\b([^>]*)>")
RE_ELEMENTS_ATTR = re.compile(r"elements=\"(\d+)\"")
RE_CON_ID = re.compile(r"<conId>(\d+)</conId>")
RE_ITEM = re.compile(r"<SL__arrayElement class=\"ConpaneConnection\"([^>]*)>\s*"
                     r"<ConnectionDCO uid=\"(\d+)\"")
RE_INDEX_ATTR = re.compile(r"index=\"(\d+)\"")
RE_FPDCO_OPEN = re.compile(r"<SL__arrayElement class=\"fPDCO\" uid=\"(\d+)\">")
RE_DDO_TID = re.compile(r"<ddo class=\"[^\"]*\" uid=\"\d+\">(.*?)</ddo>", re.S)
RE_STR = re.compile(r"<String>(.*?)</String>", re.S)
RE_STR_OR_EMPTY = re.compile(r"<String\s*/>|<String>(.*?)</String>", re.S)
RE_OFFSET = re.compile(r"<Offset>([^<]+)</Offset>")
RE_TYPE_ATTR = re.compile(r"Type=\"(\w+)\"")
RE_LABEL_ATTR = re.compile(r"Label=\"([^\"]*)\"")
RE_PATTERN = re.compile(r"Pattern=\"(0x[0-9A-Fa-f]+)\"")
# 依赖链接对象块：VIVI(VI 引用) / IUVI(IUse 子VI 调用) / PUPV(PIUse 多态调用)
RE_LINK_BLOCK = re.compile(r"<(VIVI|IUVI|PUPV)\b([^>]*)>(.*?)</\1>", re.S)
RE_QUAL_NAME = re.compile(r"<LinkSaveQualName>\s*<String>(.*?)</String>", re.S)
RE_PATHREF = re.compile(r"<LinkSavePathRef\b([^>]*)>(.*?)</LinkSavePathRef>", re.S)
RE_TID = re.compile(r"<TypeDesc TypeID=\"(\d+)\" />")
RE_TD_TOKEN = re.compile(r'<TypeDesc\b([^>]*?)(/?)>|</TypeDesc>')
RE_DIMENSION = re.compile(r"<Dimension\b([^>]*?)/>")
RE_ATTR_KV = re.compile(r'(\w+)="([^"]*)"')

# 输出端口标志位：Flags 的 0x0100（3 个 VI / 7 端子实测一致；见报告「方向判定」）
OUTPUT_FLAG = 0x0100
INDICATOR_OBJFLAG = 0x1
# 类型树递归深度上限：正常 VI 的簇嵌套远低于此，超了基本是引用打转
_TYPE_TREE_MAX_DEPTH = 8


class ViIrError(RuntimeError):
    """可预期错误（文件不存在 / 解析失败），exit 2。"""


class Unsupported(ViIrError):
    """输入形态无法静态解析（.llb 目录 / 非 .vi），exit 3。"""


# ----------------------------------------------------------------- utilities
def log(msg: str) -> None:
    print("[vi_ir] %s" % msg, file=sys.stderr)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_label(raw: str, encoding: str = TEXT_ENCODING_DEFAULT) -> tuple[str, bool]:
    """mac_roman 中转的 GBK 标签还原。返回 (文本, 是否成功还原)。

    属性值是正则从 XML 原文抠出来的，XML 字符实体（&quot; / &amp; / &lt; / &gt; /
    &apos;，pylabview 序列化带引号的标签时会产生）先还原——否则 `write buffer
    ("*IDN?")` 会读成 `write buffer (&quot;*IDN?&quot;)`。
    """
    if raw is None:
        return None, True
    raw = _xml_unescape(raw)
    try:
        data = raw.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return raw, False
    for cp in ("gbk", "gb18030"):
        try:
            return data.decode(cp), True
        except UnicodeDecodeError:
            continue
    return raw, False


# ---------------------------------------------------------------- 类型图（VCTP）
def _parse_td_block(text: str, start: int) -> dict:
    """从 text[start] 的 `<TypeDesc` 起平衡扫描一个类型描述元素。

    返回 {"attrs": dict, "self_closing": bool, "inner": str, "end": int}。
    """
    m = RE_TD_TOKEN.match(text, start)
    if not m or m.group(1) is None:
        raise ViIrError("TypeDesc 解析失败（start=%d）" % start)
    attrs = dict(RE_ATTR_KV.findall(m.group(1)))
    if m.group(2) == "/":
        return {"attrs": attrs, "self_closing": True, "inner": "", "end": m.end()}
    depth = 1
    pos = m.end()
    inner_start = pos
    close_start = pos
    while depth:
        m2 = RE_TD_TOKEN.search(text, pos)
        if not m2:
            raise ViIrError("TypeDesc 标签不平衡")
        if m2.group(0).startswith("</"):
            depth -= 1
            close_start = m2.start()
        elif m2.group(2) != "/":
            depth += 1
        pos = m2.end()
    return {"attrs": attrs, "self_closing": False,
            "inner": text[inner_start:close_start], "end": pos}


def _td_children(inner: str) -> list[dict]:
    """直接子 `<TypeDesc>` 的属性（文档顺序，不递归进子元素）。"""
    out: list[dict] = []
    pos = 0
    while True:
        m = RE_TD_TOKEN.search(inner, pos)
        if not m:
            break
        if m.group(0).startswith("</"):
            pos = m.end()
            continue
        out.append(dict(RE_ATTR_KV.findall(m.group(1))))
        pos = m.end() if m.group(2) == "/" else _parse_td_block(inner, m.start())["end"]
    return out


def _hex_ft(ft: int) -> str:
    return "0x%02X" % ft if ft < 256 else "0x%X" % ft


def _import_order(types_by_ft: dict, root) -> list:
    """后序闭包（叶子先、连接器后，去重）；与 subvi_gen.collect_import_order 同语义。"""
    order: list[int] = []
    seen: set[int] = set()

    def visit(ft: int) -> None:
        if ft in seen or ft not in types_by_ft:
            return
        seen.add(ft)
        for ch in types_by_ft[ft]["children"]:
            cid = ch.get("flat_type_id")
            if cid:
                visit(int(cid, 16))
        order.append(ft)

    if root is not None:
        visit(int(root))
    return order


def build_types(main: MainXml) -> dict:
    """VCTP 类型表闭包：FlatTypeID → {Type, children, raw def} + import_order。

    输出 schema（供 `subvi_gen.collect_import_order` 消费 / M3-a 深拷贝用）::

        {"toplevel_index": int,           # CONP 引用的 TopLevel Index
         "toplevel_table": {"Index": "0x.."},
         "connector_flat_type_id": "0x..", "connector_pattern": "0x..",
         "roots": ["0x.."],               # 连接器端子类型（Void 占位已剔除）
         "import_order": ["0x.."],        # 后序闭包（含连接器 Function 节点）
         "types": [{"flat_type_id": "0x..", "type": "NumFloat64", "label": "结果",
                    "pattern": null, "children": [{"index":0,"flat_type_id":"0x..",
                    "flags":null,"type":"NumFloat64"}],
                    "dimension": null, "raw_def": {"text": "...", "line_count": N}}],
         "count": int}
    """
    types: list[dict] = []
    by_ft: dict[int, dict] = {}
    for ft in sorted(main.defs):
        raw = main.defs[ft]
        idx = raw.find("<TypeDesc")
        if idx < 0:
            continue
        td = _parse_td_block(raw, idx)
        attrs = td["attrs"]
        label_raw = attrs.get("Label")
        label = None
        label_ok = None
        if label_raw is not None:
            label, label_ok = decode_label(label_raw, main.text_encoding)
        children = []
        for k, child_attrs in enumerate(_td_children(td["inner"])):
            cid = child_attrs.get("TypeID")
            cft = int(cid) if cid is not None else None
            children.append({"index": k,
                             "flat_type_id": _hex_ft(cft) if cft is not None else None,
                             "flags": child_attrs.get("Flags"),
                             "type": main.type_name(cft) if cft is not None else None})
        dim = None
        dm = RE_DIMENSION.search(td["inner"])
        if dm:
            dim = dict(RE_ATTR_KV.findall(dm.group(1)))
        entry = {
            "flat_type_id": _hex_ft(ft),
            "flat_type_id_int": ft,
            "type": attrs.get("Type"),
            "label": label,
            "label_raw": label_raw,
            "label_decode_ok": label_ok,
            "pattern": attrs.get("Pattern"),
            "func_flags": attrs.get("FuncFlags"),
            "has_thrall": attrs.get("HasThrall"),
            "attrs": attrs,
            "children": children,
            "children_count": len(children),
            "dimension": dim,
            "raw_def": {"text": raw[idx:td["end"]],
                        "comment": raw[:idx].strip(),
                        "line_count": len(raw[idx:td["end"]].splitlines())},
        }
        types.append(entry)
        by_ft[ft] = entry
    conn = main.connector()
    conn_ft = conn["flat_type_id"]
    conn_entry = by_ft.get(conn_ft) if conn_ft is not None else None
    roots: list[int] = []
    if conn_entry is not None:
        for ch in conn_entry["children"]:
            cid = ch.get("flat_type_id")
            if cid is None:
                continue
            cft = int(cid, 16)
            child = by_ft.get(cft)
            if child is None or child["type"] != "Void":
                roots.append(cft)
    order = _import_order(by_ft, conn_ft)
    return {
        "toplevel_index": main.conp_tid,
        "toplevel_table": {str(i): _hex_ft(ft) for i, ft in sorted(main.toplevel.items())},
        "connector_flat_type_id": _hex_ft(conn_ft) if conn_ft is not None else None,
        "connector_pattern": conn["pattern"],
        "roots": [_hex_ft(r) for r in roots],
        "roots_int": roots,
        "import_order": [_hex_ft(ft) for ft in order],
        "import_order_int": order,
        "count": len(types),
        "types": types,
    }


def _td_of(main: MainXml, ft: int | None) -> dict | None:
    """取一个 FlatTypeID 的 TypeDesc 块（main.defs 里的原始定义）。"""
    if ft is None:
        return None
    raw = main.defs.get(ft)
    if not raw:
        return None
    idx = raw.find("<TypeDesc")
    if idx < 0:
        return None
    return _parse_td_block(raw, idx)


def type_tree(main: MainXml, ft: int | None, depth: int = 0,
              seen: tuple[int, ...] = ()) -> dict | None:
    """把 FlatTypeID 递归展开成类型树：簇/数组/引用的内部结构都在这里。

    与 `build_types()` 的分工：那边给整张 VCTP 闭包（写盘用），这边给「一个控件到底长什么样」
    （读人的用）。`seen` 防递归类型（引用/自引用簇）打转，`_TYPE_TREE_MAX_DEPTH` 兜极端深度。
    """
    if ft is None:
        return None
    td = _td_of(main, ft)
    if td is None:
        return None  # 没有 TypeDesc 定义就没法展开，交给上层按 type 名兜底
    label_raw = td["attrs"].get("Label")
    label = None
    if label_raw is not None:
        label = decode_label(label_raw, main.text_encoding)[0]
    node = {
        "flat_type_id": _hex_ft(ft),
        "flat_type_id_int": ft,
        "type": main.type_name(ft),
        "label": label,
        "pattern": td["attrs"].get("Pattern") if td else None,
        "children": [],
    }
    if td is not None:
        dim = RE_DIMENSION.search(td["inner"])
        if dim:
            node["dimension"] = dict(RE_ATTR_KV.findall(dim.group(1)))
    if depth >= _TYPE_TREE_MAX_DEPTH or ft in seen or td is None:
        if ft in seen:
            node["cycle"] = True
        return node
    for child_attrs in _td_children(td["inner"]):
        cid = child_attrs.get("TypeID")
        if cid is None:
            continue
        child = type_tree(main, int(cid), depth + 1, seen + (ft,))
        if child is not None:
            child["flags"] = child_attrs.get("Flags")
            node["children"].append(child)
    return node


def tree_brief(node: dict | None) -> str | None:
    """类型树压成一行签名，例如 `簇{NumFloat64, 数组[NumFloat64]}`。"""
    if not node:
        return None
    name = node.get("type") or "?"
    dim = node.get("dimension")
    if dim:
        # FixedSize=0xFFFFFF 是「变长数组」的哨兵值，别当成 16777215 个元素
        size = dim.get("FixedSize")
        if size in (None, "0xFFFFFF", "16777215"):
            size = "?"
        elif size.lower().startswith("0x"):
            size = str(int(size, 16))
        name = "%s[%s]" % (name, size)
    kids = node.get("children") or []
    if not kids:
        return name
    return "%s{%s}" % (name, ", ".join(tree_brief(k) or "?" for k in kids))


def attach_type_trees(main: MainXml, *groups: list[dict]) -> None:
    """给 controls / indicators / terminals 各挂上 `type_tree` 与 `type_desc`（同一 FT 只算一次）。"""
    cache: dict[int, dict | None] = {}
    for group in groups:
        for rec in group or []:
            ft = rec.get("flat_type_id")
            if not isinstance(ft, int):
                continue
            if ft not in cache:
                cache[ft] = type_tree(main, ft)
            tree = cache[ft]
            if tree is None:
                continue
            rec["type_tree"] = tree
            rec["type_desc"] = tree_brief(tree)


def _make_tmpdir() -> Path:
    """创建一个**可写**的临时解包目录。

    不要首选 `tempfile.mkdtemp()`：它按 0o700 建目录，在受限文件沙箱
    （如本机 DSH 的 workspace-write 沙箱）下后续写入会被拒绝。这里先用默认
    权限建目录 + 写探针验证，全部失败才回退到 tempfile（普通机器可用）。
    """
    errs: list[str] = []
    roots: list[Path] = []
    for env_name in ("TEMP", "TMP"):
        val = os.environ.get(env_name)
        if val:
            roots.append(Path(val))
    # 受限环境里 %TEMP% 不可写、gettempdir() 会退回当前目录 → 把解包目录
    # 统一收进 <工作区>/.labview/tmp（可用 LVCORE_HOME 覆盖），
    # 不在工作区根目录散落 vi_ir_* 目录。
    lv_home = (os.environ.get("LVCORE_HOME") or "").strip()
    roots.append(Path(lv_home) / "tmp" if lv_home else Path.cwd() / ".labview" / "tmp")
    roots.append(Path(tempfile.gettempdir()))
    seen: set[str] = set()
    for root in roots:
        try:
            root = root.resolve()
        except OSError:
            pass
        key = str(root).lower()
        if key in seen:
            continue
        seen.add(key)
        cand = root / ("vi_ir_" + uuid.uuid4().hex[:8])
        try:
            cand.mkdir(parents=True)
            probe = cand / ".probe"
            probe.write_bytes(b"ok")
            probe.unlink()
            return cand
        except OSError as exc:
            errs.append("%s: %s" % (cand, exc))
            shutil.rmtree(cand, ignore_errors=True)
    try:
        return Path(tempfile.mkdtemp(prefix="vi_ir_"))
    except OSError as exc:
        errs.append("mkdtemp: %s" % exc)
    raise ViIrError("无法创建临时解包目录（候选 %d 个全失败）：%s"
                    % (len(errs), " | ".join(errs)))


def _balanced_block(text: str, start: int, tag: str) -> str:
    """从 start（`<tag ...>` 起始）取配对闭合的整块。"""
    pat = re.compile(r"<%s\b[^>]*?(/?)>|</%s>" % (tag, tag))
    depth = 0
    for m in pat.finditer(text, start):
        tok = m.group(0)
        if tok.startswith("</"):
            depth -= 1
            if depth == 0:
                return text[start:m.end()]
        elif tok.endswith("/>"):
            if depth == 0:
                return text[start:m.end()]
        else:
            depth += 1
    raise ViIrError("XML 块不配对: %s" % tag)


# ------------------------------------------------------------ pylabview 解包
def extract_rsrc(vi: Path, outdir: Path) -> tuple[Path, str]:
    """调用 vendored readRSRC.py -x 导出 XML。返回 (main.xml, stderr)。"""
    out_xml = outdir / "main.xml"
    env = dict(os.environ)
    prev = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(PYLABVIEW_DIR) + ((os.pathsep + prev) if prev else "")
    env["PYTHONPYCACHEPREFIX"] = str(outdir / "pycache")
    cmd = [sys.executable, "-X", "utf8", str(READRSRC_PY),
           "-i", str(vi), "-m", str(out_xml), "-x"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=str(REPO_ROOT))
    if not out_xml.exists():
        raise ViIrError("解包失败（readRSRC rc=%d）：%s"
                        % (proc.returncode, (proc.stderr or "").strip()[-300:]))
    return out_xml, (proc.stderr or "")


# ---------------------------------------------------------------- 解析 main.xml
class MainXml:
    """main.xml（RSRC 骨架）的结构化视图。"""

    def __init__(self, text: str):
        self.text = text
        m = RE_RSRC_ATTRS.search(text)
        attrs = dict(re.findall(r"(\w+)=\"([^\"]*)\"", m.group(1))) if m else {}
        self.rsrc_type = attrs.get("Type")
        self.text_encoding = attrs.get("Encoding") or TEXT_ENCODING_DEFAULT
        self.format_version = attrs.get("FormatVersion")
        self.vi_name = None
        name_m = RE_LVSR_NAME.search(text)
        if name_m:
            self.vi_name = decode_label(name_m.group(1), self.text_encoding)[0]
        self.lv_version, self.lv_version_raw = self._version()
        self.defs = self._flat_defs()
        self.toplevel = {int(a): int(b) for a, b in RE_TL_ROW.findall(self._vctp())}
        self.dthp = {int(a): int(b) for a, b in RE_DTHP_ROW.findall(text)}
        self.index_shift = self._index_shift()
        self.conp_tid = self._first_tid(RE_CONP_TID)
        self.cpc2_tid = self._first_tid(RE_CPC2_TID)

    # -- 版本
    def _version(self) -> tuple[str | None, dict]:
        m = RE_VERSION.search(self.text)
        if not m:
            return None, {}
        raw = dict(re.findall(r"(\w+)=\"([^\"]*)\"", m.group(1)))
        ver = "%s.%s.%s" % (raw.get("Major", "?"), raw.get("Minor", "?"),
                            raw.get("Bugfix", "?"))
        return ver, raw

    # -- VCTP
    def _vctp(self) -> str:
        i = self.text.find("<VCTP>")
        j = self.text.find("</VCTP>", i)
        return self.text[i:j] if i >= 0 else ""

    def _flat_defs(self) -> dict[int, str]:
        vctp = self._vctp()
        if not vctp:
            return {}
        k = vctp.find("<TopLevel>")
        body = vctp if k < 0 else vctp[:k]
        parts = RE_DEF_SPLIT.split(body)
        return {int(parts[n]): parts[n + 1] for n in range(1, len(parts) - 1, 2)}

    def _index_shift(self) -> int | None:
        m = RE_DTHP_SLICE.search(self.text)
        return int(m.group(1)) if m else None

    def _first_tid(self, regex: re.Pattern) -> int | None:
        m = regex.search(self.text)
        return int(m.group(1)) if m else None

    # -- 解析链
    def ft_of(self, tid: int) -> int | None:
        return self.toplevel.get(tid)

    def type_name(self, ft: int) -> str | None:
        raw = self.defs.get(ft)
        if raw is None:
            return None
        m = RE_TYPE_ATTR.search(raw)
        if not m:
            return None
        name = m.group(1)
        # LabVIEW 的时间戳在 VCTP 里写作 MeasureData + Flavor="TimeStamp"；
        # 规范 kind 是 Timestamp（registry/samples/comp_fab 的词表都用它）。
        if name == "MeasureData":
            idx = raw.find("<TypeDesc")
            if idx >= 0:
                try:
                    if _parse_td_block(raw, idx)["attrs"].get("Flavor") == "TimeStamp":
                        return "Timestamp"
                except ViIrError:
                    pass
        return name

    def array_element_ft(self, ft: int) -> int | None:
        """Array 的 FlatTypeID → 第一个非 Void 子元素 FlatTypeID（取不到返回 None）。"""
        raw = self.defs.get(ft)
        if not raw:
            return None
        start = raw.find("<TypeDesc")
        if start < 0:
            return None
        try:
            blk = _parse_td_block(raw, start)
        except ViIrError:
            return None
        if blk["self_closing"]:
            return None
        for child in _td_children(blk["inner"]):
            tid = child.get("TypeID")
            if tid is None:
                continue
            try:
                cft = int(tid)
            except ValueError:
                continue
            if self.type_name(cft) not in (None, "Void"):
                return cft
        return None

    def kind_name(self, ft: int, _depth: int = 0) -> str | None:
        """D-017 规范 kind：数组返回 `Array<元素>`，其它类型原样返回。"""
        name = self.type_name(ft)
        if name is None:
            return None
        if name != "Array":
            return name
        if _depth >= 8:
            return "Array"
        elem = self.array_element_ft(ft)
        elem_name = self.kind_name(elem, _depth + 1) if elem is not None else None
        if elem_name is None:
            return "Array"
        return "Array<%s>" % elem_name

    def label(self, ft: int) -> tuple[str | None, str | None, bool]:
        raw = self.defs.get(ft)
        if raw is None:
            return None, None, True
        m = RE_LABEL_ATTR.search(raw)
        if not m:
            return None, None, True
        raw_label = m.group(1)
        name, ok = decode_label(raw_label, self.text_encoding)
        return name, raw_label, ok

    def heap_to_ft(self, heap_tid: int) -> tuple[int | None, str]:
        """heap TypeID → FlatTypeID。返回 (ft, 依据)。"""
        if heap_tid in self.dthp:
            idx = self.dthp[heap_tid]
            return (self.toplevel.get(idx), "dthp_comment")
        if self.index_shift:
            idx = heap_tid + self.index_shift - 1
            return (self.toplevel.get(idx), "indexshift")
        return (None, "unknown")

    def connector(self) -> dict:
        """连接器 = CONP → Index → FlatTypeID → Type="Function" 的 VCTP 定义。"""
        out = {"conp_index": None, "flat_type_id": None, "pattern": None,
               "children": [], "ok": False, "reason": None}
        if self.conp_tid is None:
            out["reason"] = "CONP 段缺失"
            return out
        out["conp_index"] = self.conp_tid
        ft = self.ft_of(self.conp_tid)
        if ft is None:
            out["reason"] = "CONP TypeID=%d 不在 TopLevel 表" % self.conp_tid
            return out
        out["flat_type_id"] = ft
        raw = self.defs.get(ft) or ""
        if 'Type="Function"' not in raw:
            out["reason"] = "CONP 指向的类型不是 Function（Type=%s）" % self.type_name(ft)
            return out
        m = RE_PATTERN.search(raw)
        out["pattern"] = m.group(1) if m else None
        out["children"] = [{"flat_type_id": int(a), "flags": int(b, 16)}
                           for a, b in RE_FLAT_NUM.findall(raw)]
        out["ok"] = True
        return out


class FpHbXml:
    """main_FPHb.xml（前面板堆）的结构化视图。"""

    def __init__(self, text: str):
        self.text = text
        self.conpane = None
        m = RE_CONPANE.search(text)
        if m:
            items, total = self._items()
            self.conpane = {"uid": int(m.group(1)),
                            "cons_total": total,
                            "con_id": self._con_id(),
                            "items": items}

    def _con_id(self) -> int | None:
        i = self.text.find("<conPane")
        m = RE_CON_ID.search(self.text[i:i + 4000])
        return int(m.group(1)) if m else None

    def _items(self) -> tuple[list[dict], int | None]:
        i = self.text.find("<conPane")
        seg = self.text[i:i + 20000]
        total = None
        m_cons = RE_CONS_ATTRS.search(seg)
        if m_cons:
            m_el = RE_ELEMENTS_ATTR.search(m_cons.group(1))
            total = int(m_el.group(1)) if m_el else None
        items = [{"index_attr": int(RE_INDEX_ATTR.search(attrs).group(1))
                  if RE_INDEX_ATTR.search(attrs) else None,
                  "dco_uid": int(uid)}
                 for attrs, uid in RE_ITEM.findall(seg)]
        return items, total

    def fp_objects(self) -> dict[int, dict]:
        """uid → 前面板对象（fPDCO）：objFlags / heap typeDesc / conNum / ddo heap。"""
        objs = {}
        for m in RE_FPDCO_OPEN.finditer(self.text):
            uid = int(m.group(1))
            block = _balanced_block(self.text, m.start(), "SL__arrayElement")
            m_flags = re.search(r"<objFlags>(\d+)</objFlags>", block)
            m_td = re.search(r"<typeDesc>TypeID\((\d+)\)</typeDesc>", block)
            m_cn = re.search(r"<conNum>(\d+)</conNum>", block)
            m_tll = re.search(r"<termListLength>(\d+)</termListLength>", block)
            ddo_tid = None
            m_ddo = RE_DDO_TID.search(block)
            if m_ddo:
                m_dt = re.search(r"<typeDesc>TypeID\((\d+)\)</typeDesc>", m_ddo.group(1))
                if m_dt:
                    ddo_tid = int(m_dt.group(1))
            objs[uid] = {
                "uid": uid,
                "obj_flags": int(m_flags.group(1)) if m_flags else None,
                "heap_type_id": int(m_td.group(1)) if m_td else None,
                "ddo_heap_type_id": ddo_tid,
                "con_num": int(m_cn.group(1)) if m_cn else 0,  # 0 被序列化省略
                "term_list_length": int(m_tll.group(1)) if m_tll else None,
            }
        return objs


# ------------------------------------------------------------------ 构建 IR
def build_ir(vi: Path, main: MainXml, fphb_text: str | None,
             degradations: list[dict]) -> dict:
    fp = FpHbXml(fphb_text or "")
    degradations.extend(fp_degradations(fp))
    conn = main.connector()
    if not conn["ok"]:
        degradations.append({"code": "connector_unresolved", "detail": conn["reason"]})
    children = conn["children"]

    if fp.conpane is None:
        if main.cpc2_tid is not None:
            degradations.append({"code": "complex_conp_no_conpane",
                                 "detail": "有 CPC2 但 FPHb 无 conPane：复杂连接器形态未解析，"
                                           "端子表为空（不要当 0 端子）"})
        else:
            degradations.append({"code": "no_conpane", "detail": "FPHb 无 conPane 段"})

    objects = fp.fp_objects()
    terminals = []
    if fp.conpane is not None:
        terminals = _terminals(main, fp, conn, objects, degradations)
        if not fp.conpane["items"] and (conn["children"] or fp.conpane["cons_total"]):
            degradations.append({
                "code": "conpane_no_assignments",
                "detail": "conPane 声明 %s 个槽位但没有任何 ConnectionDCO 连接"
                          "（控件未上连接器；此处 0 端子 ≠ 该 VI 没有连接器）"
                          % (fp.conpane["cons_total"] or len(conn["children"]))})

    controls, indicators = _fp_lists(main, objects, terminals, degradations)
    attach_type_trees(main, controls, indicators, terminals)
    subvis = _subvi_refs(main, degradations)

    return {
        "vi": str(vi),
        "vi_name": main.vi_name,
        "source_sha256": None,  # 由调用方填
        "lv_version": main.lv_version,
        "lv_version_raw": main.lv_version_raw,
        "rsrc": {"type": main.rsrc_type, "format_version": main.format_version,
                 "text_encoding": main.text_encoding},
        "connector": {
            "conPane_uid": fp.conpane["uid"] if fp.conpane else None,
            "con_id": fp.conpane["con_id"] if fp.conpane else None,
            "conp_index": conn["conp_index"],
            "connector_flat_type_id": conn["flat_type_id"],
            "pattern": conn["pattern"],
            "cons_total": fp.conpane["cons_total"] if fp.conpane else None,
            "slot_count": len(children),
            "terminal_count": len(terminals),
            "terminals": terminals,
        },
        "controls": controls,
        "indicators": indicators,
        "subvi_refs": subvis,
        "degradations": degradations,
    }


def fp_degradations(fp: FpHbXml) -> list[dict]:
    out = []
    if fp.conpane is not None:
        total = fp.conpane["cons_total"]
        n_items = len(fp.conpane["items"])
        if total is not None and n_items and total != n_items:
            out.append({"code": "cons_total_ne_items",
                        "detail": "cons elements=%d 但只序列化了 %d 项（槽位数组语义，"
                                  "按 index/conNum 读）" % (total, n_items)})
    return out


def _terminals(main: MainXml, fp: FpHbXml, conn: dict, objects: dict[int, dict],
               degradations: list[dict]) -> list[dict]:
    """conPane.cons 的每一项 ↔ 前面板 fPDCO ↔ 连接器 Function 子槽位。"""
    children = conn["children"]
    used_slots: set[int] = set()
    out = []
    for pos, item in enumerate(fp.conpane["items"]):
        dco = item["dco_uid"]
        obj = objects.get(dco)
        if obj is None:  # 理论上 FPHb 里必有；防御
            degradations.append({"code": "dco_missing",
                                 "detail": "ConnectionDCO uid=%d 在 FPHb 找不到 fPDCO" % dco})
            continue
        heap_td = obj["heap_type_id"]
        ft, how = main.heap_to_ft(heap_td) if heap_td is not None else (None, "none")
        name, name_raw, dec_ok = main.label(ft) if ft is not None else (None, None, True)
        tname = main.kind_name(ft) if ft is not None else None
        if ft is None:
            degradations.append({"code": "type_unresolved",
                                 "detail": "uid=%d heap TypeID(%s) 无法解析到 FlatTypeID"
                                           % (dco, heap_td)})
        if not dec_ok:
            degradations.append({"code": "label_decode_failed",
                                 "detail": "uid=%d label %r 非 GBK 可解码，保留原文"
                                           % (dco, name_raw)})

        # 槽位：ConpaneConnection.index → conNum → 枚举位置；再用 FlatTypeID 校验
        slot = item["index_attr"] if item["index_attr"] is not None else obj["con_num"]
        if slot is None:
            slot = pos
        child = None
        if 0 <= slot < len(children) and children[slot]["flat_type_id"] == ft:
            child = slot
        else:
            for k, ch in enumerate(children):
                if k not in used_slots and ch["flat_type_id"] == ft:
                    child = k
                    break
            if child is None and ft is not None and ft == 0:
                child = slot  # Void 占位：保留位置信息
            if child is not None:
                degradations.append({"code": "slot_realigned",
                                     "detail": "uid=%d index/conNum=%s 与连接器子槽位不一致，"
                                               "按 FlatTypeID 对齐到槽位 %d" % (dco, slot, child)})
        flags = children[child]["flags"] if child is not None and child < len(children) else None
        if child is not None:
            used_slots.add(child)
        direction = None
        if flags is not None:
            direction = "output" if flags & OUTPUT_FLAG else "input"
        # 兜底：CONP 子槽位读不出 Flags 时（复杂 CONP 常见于 Refnum 端子），
        # 用 fPDCO.objFlags 的指示器位判方向，并留一条 degradation 供审计。
        if direction is None and obj["obj_flags"] is not None:
            direction = "output" if obj["obj_flags"] & INDICATOR_OBJFLAG else "input"
            degradations.append({"code": "direction_from_objflags",
                                 "detail": "uid=%d 连接器子槽位无 Flags，方向取自 "
                                           "fPDCO.objFlags=0x%04X（%s）"
                                           % (dco, obj["obj_flags"], direction)})
        # 双信号交叉验证：connector Flags 的 0x0100 vs fPDCO.objFlags bit0
        cross = None
        if flags is not None and obj["obj_flags"] is not None:
            flags_out = bool(flags & OUTPUT_FLAG)
            obj_out = bool(obj["obj_flags"] & INDICATOR_OBJFLAG)
            cross = (flags_out == obj_out)
            if not cross:
                degradations.append({"code": "direction_disagree",
                                     "detail": "uid=%d connector.Flags=%s 与 objFlags=%s "
                                               "判定方向不一致（取 Flags）"
                                               % (dco, hex(flags), hex(obj["obj_flags"]))})
        out.append({
            "index": slot,
            "child": child,
            "name": name,
            "name_raw": name_raw,
            "type": tname,
            "direction": direction,
            "flags": ("0x%04X" % flags) if flags is not None else None,
            "type_id": heap_td,
            "flat_type_id": ft,
            "dco_uid": dco,
            "conNum": obj["con_num"],
            "direction_crosscheck": cross,
            "on_connector": True,
        })
    out.sort(key=lambda t: (t["index"] is None, t["index"]))
    return out


def _fp_lists(main: MainXml, objects: dict[int, dict], terminals: list[dict],
              degradations: list[dict]) -> tuple[list[dict], list[dict]]:
    """全部前面板对象 → controls / indicators（含未上连接器的控件）。"""
    term_by_uid = {t["dco_uid"]: t for t in terminals}
    controls, indicators = [], []
    for uid, obj in objects.items():
        heap_td = obj["heap_type_id"]
        ft, _ = main.heap_to_ft(heap_td) if heap_td is not None else (None, "none")
        if ft is None and obj["ddo_heap_type_id"] is not None:
            ft, _ = main.heap_to_ft(obj["ddo_heap_type_id"])
        if ft is None:
            degradations.append({"code": "fp_object_type_unresolved",
                                 "detail": "fPDCO uid=%d 的类型无法解析" % uid})
            continue
        if ft == 0 and main.type_name(ft) == "Void":
            continue  # 空槽位
        name, name_raw, dec_ok = main.label(ft)
        if not dec_ok:
            degradations.append({"code": "label_decode_failed",
                                 "detail": "fPDCO uid=%d label %r 保留原文" % (uid, name_raw)})
        is_ind = bool((obj["obj_flags"] or 0) & INDICATOR_OBJFLAG)
        rec = {"name": name, "name_raw": name_raw, "type": main.kind_name(ft),
               "uid": uid, "flat_type_id": ft, "heap_type_id": heap_td,
               "on_connector": uid in term_by_uid,
               "terminal_index": term_by_uid[uid]["index"] if uid in term_by_uid else None}
        (indicators if is_ind else controls).append(rec)
    def _by_uid(rec: dict) -> int:
        return rec["uid"]

    controls.sort(key=_by_uid)
    indicators.sort(key=_by_uid)
    return controls, indicators


def _subvi_refs(main: MainXml, degradations: list[dict]) -> list[dict]:
    """LIvi 的 VIVI + LIbd 的 IUVI/PUPV → 依赖清单。

    同一目标在 LIvi（VI 引用）和 LIbd（IUse 调用）里各有一个链接对象，
    按 (name, path) 合并为一条，`kinds` 记录全部种类，`call_sites` 取并集。
    """
    refs: dict[tuple, dict] = {}
    for m in RE_LINK_BLOCK.finditer(main.text):
        tag, block = m.group(1), m.group(3)
        name = None
        m_qual = RE_QUAL_NAME.search(block)
        if m_qual:
            name = decode_label(_xml_unescape(m_qual.group(1)), main.text_encoding)[0]
        # LinkSavePathRef：<String /> 空串是合法分量（相对路径的根标记），不能丢
        path: list[str] = []
        path_kind = "unknown"
        m_path = RE_PATHREF.search(block)
        if m_path:
            attrs = dict(re.findall(r"(\w+)=\"([^\"]*)\"", m_path.group(1)))
            path = [decode_label(_xml_unescape(g or ""), main.text_encoding)[0]
                    for g in RE_STR_OR_EMPTY.findall(m_path.group(2))]
            if path and path[0] == "<vilib>":
                path_kind = "vilib"
            elif attrs.get("TpVal") == "1" or (path and path[0] == ""):
                path_kind = "relative"
            elif path:
                path_kind = "absolute"
        if not name and path:
            name = path[-1]
        key = (name, tuple(path))
        rec = refs.get(key)
        if rec is None:
            rec = {"name": name, "path": path, "path_kind": path_kind,
                   "kinds": [], "call_sites": [], "type_index": None,
                   "flat_type_id": None, "type": None}
            refs[key] = rec
        if tag not in rec["kinds"]:
            rec["kinds"].append(tag)
        offsets = [o.strip() for o in RE_OFFSET.findall(block)]
        rec["call_sites"].extend(o for o in offsets if o not in rec["call_sites"])
        m_tid = RE_TID.search(block)
        if m_tid:
            idx = int(m_tid.group(1))
            rec["type_index"] = idx
            ft = main.ft_of(idx)
            if ft is not None:
                rec["flat_type_id"] = ft
                rec["type"] = main.type_name(ft)
            elif idx != 0:
                degradations.append({"code": "ref_type_unresolved",
                                     "detail": "依赖 %r 的 TypeDesc TypeID=%d 不在 TopLevel"
                                               % (name, idx)})
    out = list(refs.values())
    for rec in out:
        rec["kinds"].sort()
        rec["kind"] = ("subvi_call" if "IUVI" in rec["kinds"] else
                       "poly_subvi_call" if "PUPV" in rec["kinds"] else "vi_ref")
    out.sort(key=lambda r: (r["name"] or "", r["path_kind"]))
    return out


def _xml_unescape(s: str) -> str:
    return (s.replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&"))


# ------------------------------------------------------------------- 顶层 API
def analyze(vi_path: str | Path, keep: bool = False,
            outdir: str | Path | None = None, with_types: bool = False) -> dict:
    """解析一个 VI，返回 IR dict。只读输入；解包目录默认删除。

    with_types=True 时额外在 ir["types"] 里给出 VCTP 类型表闭包（见 build_types）。
    """
    vi = Path(vi_path).expanduser()
    if not vi.exists():
        raise ViIrError("输入不存在: %s" % vi)
    if vi.is_dir() or vi.suffix.lower() == ".llb":
        hint = ""
        if vi.is_dir():
            try:
                names = [p.name for p in sorted(vi.iterdir())
                         if p.suffix.lower() in (".vi", ".ctl")][:5]
            except OSError:
                names = []
            if names:
                hint = "；该目录内的 VI 例如: " + ", ".join(names)
        raise Unsupported(
            "UNSUPPORTED: 无法解析 .llb 容器（本机 LabVIEW 2025 的 .llb 是目录；"
            "请传入目录内的单个 .vi 文件）%s" % hint)
    if vi.suffix.lower() not in (".vi", ".ctl", ".vit", ".ctt"):
        raise Unsupported("UNSUPPORTED: 只支持 .vi/.ctl/.vit/.ctt，输入后缀 %r" % vi.suffix)
    if not READRSRC_PY.exists():
        raise ViIrError("找不到 vendored readRSRC.py: %s" % READRSRC_PY)

    vi = vi.resolve()
    before = sha256_of(vi)
    explicit_dir = outdir is not None
    tmp = Path(outdir) if explicit_dir else _make_tmpdir()
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        main_xml, stderr = extract_rsrc(vi, tmp)
        main = MainXml(main_xml.read_text(encoding="utf-8", errors="replace"))
        fphb_path = tmp / "main_FPHb.xml"
        fphb_text = (fphb_path.read_text(encoding="utf-8", errors="replace")
                     if fphb_path.exists() else None)
        degradations = _stderr_degradations(stderr)
        ir = build_ir(vi, main, fphb_text, degradations)
        if with_types:
            ir["types"] = build_types(main)
        ir["source_sha256"] = before
        ir["source_changed_after_extract"] = sha256_of(vi) != before
        ir["status"] = "OK"
        return ir
    finally:
        if not keep and not explicit_dir:
            shutil.rmtree(tmp, ignore_errors=True)


BD_SECTION = "main_BDHb.xml"
# 端子类节点：它们的 uid 出现在 signalList 里，是「接线端点」
_BD_TERMINAL_CLASSES = ("term", "fPTerm")
# 纯装饰/内部 DCO：不是框图节点，混进来只会让输出变噪音
_BD_NOISE_CLASSES = {"signal", "label", "Image", "textHair", "fontRun", "diag",
                     "numLabel", "multiCosm", "cosm", "annex", "parm", "overridableParm",
                     "iUseDCO", "lpTun", "innerLpTun", "dco", "srDCO", "conditionDCO"}


def _bd_label_text(node) -> str | None:
    """节点上肉眼可见的标签；子VI 调用就靠它拿被调 VI 名。"""
    for el in node.iter("textRec"):
        raw = el.findtext("text")
        if raw:
            return decode_label(raw.strip().strip('"'))[0]
    return None


def _bd_control_of(ir: dict, control_uid) -> tuple[str | None, str | None]:
    """fPTerm 的 dco.uid 就是前面板控件的 uid，拿它换标签与类型。"""
    if control_uid is None:
        return None, None
    for key in ("controls", "indicators"):
        for c in ir.get(key) or []:
            if c.get("uid") == control_uid:
                return c.get("name"), c.get("type")
    return None, None


# 常量（bDConstDCO）：ConstValue 是按类型定长的大端 hex（String 是 4 字节长度 + 字节），
# 类型由 dco 的 typeDesc 经 MainXml.heap_to_ft -> kind_name 得到（同一个 NumFloat64 会落在不同的
# FlatTypeID 上）。
_CONST_PACK = {
    "NumInt8": "b", "NumUInt8": "B",
    "NumInt16": "h", "NumUInt16": "H",
    "NumInt32": "i", "NumUInt32": "I",
    "NumInt64": "q", "NumUInt64": "Q",
    "NumFloat32": "f", "NumFloat64": "d",
}


def decode_const_value(kind: str | None, raw_hex: str | None):
    """bDConstDCO 的 ConstValue hex → Python 值（数值/布尔/String）；不认识的类型/格式返回 None。"""
    if not kind or not raw_hex:
        return None
    if kind == "Boolean":
        try:
            return bool(int(raw_hex, 16))
        except ValueError:
            return None
    if kind == "String":
        try:
            data = bytes.fromhex(raw_hex)
        except ValueError:
            return None
        if len(data) < 4:
            return None
        n = int.from_bytes(data[:4], "big")
        if n > len(data) - 4:
            return None
        body = data[4:4 + n]
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            return body.decode("latin-1")
    fmt = _CONST_PACK.get(kind)
    if fmt is None:
        return None
    try:
        data = bytes.fromhex(raw_hex)
    except ValueError:
        return None
    size = struct.calcsize(">" + fmt)
    if len(data) < size:
        return None
    return struct.unpack(">" + fmt, data[:size])[0]


def encode_const_value(kind: str, value, old_hex: str = "") -> str:
    """把新值按 kind 编成 ConstValue hex（大端），按原串字节宽度补零（如 DBL 18 位）。

    值不合法 / 类型不支持时抛 ValueError。
    """
    if kind == "String":
        body = ("" if value is None else str(value)).encode("utf-8")
        tail = b""
        if old_hex:
            try:
                old = bytes.fromhex(old_hex)
            except ValueError:
                old = b""
            if len(old) >= 4:
                old_n = int.from_bytes(old[:4], "big")
                if len(old) > 4 + old_n:
                    tail = old[4 + old_n:]
        return (len(body).to_bytes(4, "big") + body + tail).hex().upper()
    if kind == "Boolean":
        s = str(value).strip().lower()
        if s in ("true", "1"):
            b = b"\x01"
        elif s in ("false", "0"):
            b = b"\x00"
        else:
            raise ValueError("布尔常量只接受 true/false：%r" % (value,))
        n = max(len(old_hex) // 2, len(b)) if old_hex else len(b)
        return (b + b"\x00" * (n - len(b))).hex().upper()
    fmt = _CONST_PACK.get(kind)
    if fmt is None:
        raise ValueError("不支持编辑的常量类型: %s" % kind)
    size = struct.calcsize(">" + fmt)
    data = bytes.fromhex(old_hex) if old_hex else b"\x00" * size
    if len(data) < size:
        raise ValueError("ConstValue 长度不足: %d < %d" % (len(data), size))
    try:
        if fmt in ("f", "d"):
            num = float(value)
        else:
            fv = float(value)
            if not fv.is_integer():
                raise ValueError("整型常量需要整数值：%r" % (value,))
            num = int(fv)
        packed = struct.pack(">" + fmt, num)
    except (ValueError, OverflowError, TypeError, struct.error) as exc:
        raise ValueError("值 %r 不适合 %s：%s" % (value, kind, exc)) from None
    return (packed + b"\x00" * (len(data) - size)).hex().upper()


_PRIM_NAMES_CACHE: dict[str, dict] | None = None


def load_prim_names() -> dict[str, dict]:
    """原语语义名表：`gen/scan/prim_lib.json` → `{"1050_103": {name, syntax, verified}}`。

    key 就是 `primResID + "_" + primIndex`（与 `node["prim_res_id"] / prim_index` 对齐）；
    文件缺失或坏了返回空表（语义名只是增强，读框图本身不受影响）。
    """
    global _PRIM_NAMES_CACHE
    if _PRIM_NAMES_CACHE is not None:
        return _PRIM_NAMES_CACHE
    table: dict[str, dict] = {}
    try:
        raw = json.loads((REPO_ROOT / "gen" / "scan" / "prim_lib.json").read_text(encoding="utf-8"))
        for key, v in (raw.get("prims") or {}).items():
            if isinstance(v, dict) and v.get("name"):
                table[str(key)] = {"name": v.get("name"), "syntax": v.get("syntax"),
                                   "verified": bool(v.get("verified", True))}
        for key, v in (raw.get("unverified_catalog") or {}).items():
            if isinstance(v, dict) and v.get("name") and str(key) not in table:
                table[str(key)] = {"name": v.get("name"), "syntax": None, "verified": False}
    except (OSError, ValueError, TypeError, AttributeError):
        table = {}
    _PRIM_NAMES_CACHE = table
    return table


def prim_meta(prim_res_id, prim_index) -> dict | None:
    """按 primResID / primIndex 查语义名（如 1050/103 → Add，`in1 + in2`）；查不到 None。"""
    if prim_res_id is None or prim_index is None:
        return None
    return load_prim_names().get("%s_%s" % (prim_res_id, prim_index))


def find_prim_keys(spec: str) -> list[str]:
    """按名字子串找原语 key（忽略大小写）—— 用来给人/agent 提供候选。"""
    q = str(spec or "").strip().casefold()
    if not q:
        return []
    table = load_prim_names()
    return sorted(k for k, v in table.items()
                  if q in str(v.get("name") or "").casefold())


def resolve_prim_key(spec: str) -> str | None:
    """原语 key（`1050_103`）原样返回；语义名（`Add` / `Multiply`）唯一命中返回 key，否则 None。

    语义名忽略大小写、只认全名相等（`Add` 不会误配 `Add Array Elements`）；
    找不到/有歧义由调用方用 `find_prim_keys()` 打候选。
    """
    s = str(spec or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d+_\d+", s):
        return s
    hits = find_prim_keys(s)
    exact = [k for k in hits
             if str(load_prim_names().get(k, {}).get("name") or "").casefold() == s.casefold()]
    if len(exact) == 1:
        return exact[0]
    return None


def _bd_term_desc(term, main=None) -> dict:
    dco = term.find("dco")
    desc = {
        "uid": int(term.get("uid")) if term.get("uid") else None,
        "class": term.get("class"),
        "dco_class": dco.get("class") if dco is not None else None,
        "dco_uid": int(dco.get("uid")) if dco is not None and dco.get("uid") else None,
        "type": dco.findtext("typeDesc") if dco is not None else None,
    }
    if dco is not None:
        for key in ("paramIdx", "parmIndex"):
            val = dco.findtext(key)
            if val:
                desc["param_index"] = int(val)
                break
        if dco.get("class") == "bDConstDCO":
            raw = (dco.findtext("ConstValue") or "").strip()
            if raw:
                desc["const_raw"] = raw
                kind = None
                m = re.search(r"TypeID\((\d+)\)", desc.get("type") or "")
                if m is not None and main is not None:
                    ft, _ = main.heap_to_ft(int(m.group(1)))
                    if ft is not None:
                        kind = main.kind_name(ft)
                desc["const_kind"] = kind
                desc["const_value"] = decode_const_value(kind, raw)
    return desc


def _bd_walk(diag, depth: int, owner: int | None, acc: list, ir: dict, main=None) -> None:
    """递归一张图（含结构内部的子图）：节点 + 端子 + 连线。"""
    rec = {"owner_uid": owner, "depth": depth, "nodes": [], "signals": []}
    for list_tag in ("zPlaneList", "nodeList"):
        container = diag.find(list_tag)
        for item in list(container if container is not None else []):
            cls, uid = item.get("class"), item.get("uid")
            if not uid or not cls or cls in _BD_NOISE_CLASSES:
                continue  # 无 class 的条目只是对别处节点的引用
            node = {"uid": int(uid), "class": cls, "label": _bd_label_text(item),
                    "bounds": item.findtext("bounds"), "terminals": []}
            for src, dst in (("primResID", "prim_res_id"), ("primIndex", "prim_index")):
                val = item.findtext(src)
                if val:
                    node[dst] = int(val)
            meta = prim_meta(node.get("prim_res_id"), node.get("prim_index"))
            if meta:
                node["prim_name"] = meta["name"]
                if meta.get("syntax"):
                    node["prim_syntax"] = meta["syntax"]
                if not meta.get("verified", True):
                    node["prim_verified"] = False
            term_list = item.find("termList")
            for term in list(term_list if term_list is not None else []):
                desc = _bd_term_desc(term, main)
                # 无 class 的 termList 条目只是对别处端子的引用，不是端点
                if desc["uid"] is None or not desc["class"]:
                    continue
                if desc["class"] == "fPTerm":
                    name, typ = _bd_control_of(ir, desc.get("dco_uid"))
                    desc["control_name"] = name
                    if typ:
                        desc["control_type"] = typ
                node["terminals"].append(desc)
            if not node["terminals"] and cls in _BD_TERMINAL_CLASSES:
                # 端子也能以独立节点出现（自带 dco，无 termList）
                desc = _bd_term_desc(item, main)
                if desc["uid"] is not None:
                    name, typ = _bd_control_of(ir, desc.get("dco_uid"))
                    desc["control_name"] = name
                    if typ:
                        desc["control_type"] = typ
                    node["terminals"].append(desc)
            rec["nodes"].append(node)
            for sub in item.findall("./diagramList/SL__arrayElement"):
                _bd_walk(sub, depth + 1, int(uid), acc, ir, main)
    sig_list = diag.find("signalList")
    for sig in list(sig_list if sig_list is not None else []):
        if sig.get("class") != "signal" or not sig.get("uid"):
            continue
        term_list = sig.find("termList")
        rec["signals"].append({
            "uid": int(sig.get("uid")),
            "terms": [int(t.get("uid")) for t in list(term_list if term_list is not None else [])
                      if t.get("uid")],
            "wire": sig.findtext("compressedWireTable"),
        })
    acc.append(rec)


def diagram(vi_path: str | Path, keep: bool = False,
            outdir: str | Path | None = None) -> dict:
    """只读解析框图拓扑：节点（prim/iUse/结构）+ 端子 + 连线，按子图分组。

    与 `analyze()` 的分工：那边给前面板与连接器，这边给框图；`links` 把每条线两端
    翻成人话（哪个控件的什么端子 → 哪个节点的哪号参数），这是「精确读 VI」缺的后半。
    """
    vi = Path(vi_path).expanduser()
    if not vi.exists():
        raise ViIrError("输入不存在: %s" % vi)
    vi = vi.resolve()
    explicit_dir = outdir is not None
    tmp = Path(outdir) if explicit_dir else _make_tmpdir()
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        ir = analyze(vi, keep=True, outdir=tmp)
        degradations = list(ir.get("degradations") or [])
        bdhb = tmp / BD_SECTION
        base = {"vi_name": ir.get("vi_name"), "vi": str(vi),
                "degradations": degradations}
        if not bdhb.exists():
            base.update({"status": "NO_DIAGRAM", "diagrams": [], "links": [],
                         "subvi_calls": [], "constants": [],
                         "counts": {"diagrams": 0, "nodes": 0, "signals": 0, "terminals": 0,
                                    "constants": 0}})
            base["degradations"].append({"code": "no_bdhb",
                                         "detail": "没有 BDHb 段（.ctl 或纯前面板 VI 属正常）"})
            return base
        main = None
        main_xml = tmp / "main.xml"
        if main_xml.exists():
            try:
                main = MainXml(main_xml.read_text(encoding="utf-8", errors="replace"))
            except Exception:  # 常量类型解析失败只影响 const_kind，不拖垮框图读取
                main = None
        root = ET.fromstring(bdhb.read_text(encoding="utf-8", errors="replace"))
        diag_root = root.find("./root")
        if diag_root is None:
            raise ViIrError("BDHb 结构异常：缺 ./root")
        acc: list[dict] = []
        _bd_walk(diag_root, 0, None, acc, ir, main)
        acc.sort(key=lambda r: (r["depth"], r["owner_uid"] or 0))  # 递归先收子图，按层排回来

        # uid -> 人话端点描述，供 links 用
        ends: dict[int, dict] = {}
        for rec in acc:
            for node in rec["nodes"]:
                own = "%s#%s" % (node["class"], node["uid"])
                if node["class"] in _BD_TERMINAL_CLASSES:
                    ends[node["uid"]] = {"uid": node["uid"], "role": node["class"],
                                         "owner": None, "name": node.get("control_name"),
                                         "type": node.get("control_type")}
                    continue
                for term in node["terminals"]:
                    ends[term["uid"]] = {
                        "uid": term["uid"],
                        "role": term["class"] or "term",
                        "owner": own,
                        "owner_label": node.get("label"),
                        "type": term.get("control_type") or term.get("type"),
                        "name": term.get("control_name"),
                        "param_index": term.get("param_index"),
                        "dco_class": term.get("dco_class"),
                    }
        links = []
        for rec in acc:
            for sig in rec["signals"]:
                links.append({"signal": sig["uid"],
                              "diagram_owner": rec["owner_uid"],
                              "ends": [ends.get(u, {"uid": u, "role": "<unresolved>", "owner": None})
                                       for u in sig["terms"]]})
        nodes = [n for rec in acc for n in rec["nodes"]]
        constants = []
        for rec in acc:
            for node in rec["nodes"]:
                for term in node["terminals"]:
                    if term.get("dco_class") != "bDConstDCO":
                        continue
                    constants.append({
                        "term_uid": term.get("uid"),
                        "dco_uid": term.get("dco_uid"),
                        "owner": "%s#%s" % (node["class"], node["uid"]),
                        "diagram_owner": rec["owner_uid"],
                        "type": term.get("type"),
                        "kind": term.get("const_kind"),
                        "value": term.get("const_value"),
                        "raw": term.get("const_raw"),
                    })
        counts = {"diagrams": len(acc), "nodes": len(nodes),
                  "signals": sum(len(r["signals"]) for r in acc),
                  "terminals": sum(len(n["terminals"]) for n in nodes),
                  "constants": len(constants)}
        base.update({
            "status": "OK",
            "diagrams": acc,
            "links": links,
            "subvi_calls": [{"node_uid": n["uid"], "class": n["class"], "target": n["label"]}
                            for n in nodes if n["class"] == "iUse"],
            "constants": constants,
            "counts": counts,
        })
        return base
    finally:
        if not keep and not explicit_dir:
            shutil.rmtree(tmp, ignore_errors=True)


def render_diagram_summary(doc: dict) -> str:
    """框图的人读摘要：节点 → 端子 → 连线。"""
    lines = ["VI: %s" % doc.get("vi_name"), "状态: %s" % doc.get("status"),
             "统计: %s" % json.dumps(doc.get("counts") or {}, ensure_ascii=False)]
    for c in doc.get("constants") or []:
        lines.append("  常量 dco_uid=%s term=%s %s = %r  [%s]"
                     % (c.get("dco_uid"), c.get("term_uid"), c.get("kind") or "?",
                        c.get("value"), c.get("owner")))
    for call in doc.get("subvi_calls") or []:
        lines.append("子VI 调用: %s -> %s" % (call["node_uid"], call["target"]))
    for rec in doc.get("diagrams") or []:
        head = "根图" if rec["owner_uid"] is None else "结构内部图(owner=%s)" % rec["owner_uid"]
        lines.append("--- %s depth=%d ---" % (head, rec["depth"]))
        for node in rec["nodes"]:
            label = " %r" % node["label"] if node.get("label") else ""
            pname = ""
            if node.get("prim_name"):
                pname = " " + str(node["prim_name"])
                if node.get("prim_syntax"):
                    pname += " (%s)" % node["prim_syntax"]
                if node.get("prim_verified") is False:
                    pname += " [未验证]"
            lines.append("  %s#%s%s%s terms=%d" % (node["class"], node["uid"], pname, label,
                                                   len(node["terminals"])))
        for sig in rec["signals"]:
            lines.append("  线 %s: %s" % (sig["uid"], sig["terms"]))
    for link in doc.get("links") or []:
        parts = []
        for end in link["ends"]:
            who = end.get("name") or end.get("owner") or "?"
            param = end.get("param_index")
            parts.append("%s%s" % (who, "(%s)" % param if param is not None else ""))
        lines.append("  连线 %s: %s" % (link["signal"], " -> ".join(parts)))
    for deg in doc.get("degradations") or []:
        lines.append("降级 %s: %s" % (deg.get("code"), deg.get("detail")))
    return "\n".join(lines)


def _stderr_degradations(stderr: str) -> list[dict]:
    out = []
    if "Parsing failed for block b'VITS'" in stderr or "b'VITS'" in stderr:
        out.append({"code": "vits_raw",
                     "detail": "VITS 段违反 LV8+ 约束，pylabview 回退 raw（不影响端子/依赖）"})
    for line in stderr.splitlines():
        if "SyntaxWarning" in line or "invalid escape sequence" in line:
            continue  # vendored LVheap.py 的既有告警，与输入 VI 无关
        if "Warning:" in line and "VITS" not in line:
            text = line.strip()[:200]
            if not any(d["detail"] == text for d in out):
                out.append({"code": "pylabview_warning", "detail": text})
    return out


# ------------------------------------------------------------------------ CLI
def render_summary(ir: dict) -> str:
    lines = ["VI   : %s" % ir["vi"],
             "name : %s   LV %s   (%s)" % (ir["vi_name"], ir["lv_version"],
                                           ir["rsrc"]["text_encoding"]),
             "sha256: %s%s" % (ir["source_sha256"][:16],
                              "   [WARN 输入在提取期间被改动!]" if ir.get("source_changed_after_extract") else "")]
    c = ir["connector"]
    lines.append("连接器: conPane uid=%s conId=%s pattern=%s slots=%d 端子=%d (cons elements=%s)"
                 % (c["conPane_uid"], c["con_id"], c["pattern"], c["slot_count"],
                    c["terminal_count"], c["cons_total"]))
    if c["terminals"]:
        lines.append("  idx  child dir     type         name")
        for t in c["terminals"]:
            lines.append("  %-4s %-5s %-7s %-12s %s"
                         % (t["index"], t["child"], t["direction"], t["type"], t["name"]))
    else:
        lines.append("  (无端子：见 degradations)")
    lines.append("控件 %d 个 / 指示器 %d 个" % (len(ir["controls"]), len(ir["indicators"])))
    for rec in ir["controls"] + ir["indicators"]:
        lines.append("  %s uid=%-4s %-12s %s%s%s"
                     % ("[指示器]" if rec in ir["indicators"] else "[控件]",
                        rec["uid"], rec["type"], rec["name"],
                        "" if not rec["on_connector"] else "  (端子 %s)" % rec["terminal_index"],
                        "" if rec.get("type_desc") in (None, rec["type"])
                        else "  <%s>" % rec["type_desc"]))
    lines.append("子VI 依赖 %d 个：" % len(ir["subvi_refs"]))
    for r in ir["subvi_refs"]:
        lines.append("  [%s] %s  path_kind=%s call_sites=%d"
                     % ("+".join(r["kinds"]), r["name"], r["path_kind"],
                        len(r["call_sites"])))
        if r["path"]:
            lines.append("        path=%s" % " / ".join(p if p else "(root)" for p in r["path"]))
    if ir["degradations"]:
        lines.append("降级/告警 %d 条：" % len(ir["degradations"]))
        for d in ir["degradations"]:
            lines.append("  - %s: %s" % (d["code"], d["detail"]))
    return "\n".join(lines)


def _ensure_utf8_stdout() -> None:
    """GBK 控制台下避免中文/表格字符崩（与 console_out 同策略，自包含实现）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:  # pragma: no cover - 老环境降级
            pass


def render_types_summary(doc: dict) -> str:
    lines = ["类型表(VCTP): %d 个  TopLevel Index=%s  连接器 ft=%s  pattern=%s"
             % (doc["count"], doc["toplevel_index"], doc["connector_flat_type_id"],
                doc["connector_pattern"]),
             "  roots=%s  import_order=%s"
             % (",".join(doc["roots"]) or "(无)", ",".join(doc["import_order"]) or "(无)"),
             "  ft    type           ch  label / children"]
    for t in doc["types"]:
        kids = ",".join(ch["flat_type_id"] or "-" for ch in t["children"])
        lines.append("  %-5s %-14s %-3d %s%s"
                     % (t["flat_type_id"], t["type"], t["children_count"],
                        t["label"] or "",
                        "" if not kids else "   [%s]" % kids))
    return "\n".join(lines)


def main(argv=None) -> int:
    _ensure_utf8_stdout()
    ap = argparse.ArgumentParser(description="任意 VI 的只读接口 IR 提取器（无需 LabVIEW）")
    ap.add_argument("vi", help=".vi/.ctl 文件路径")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON（stdout）")
    ap.add_argument("-o", "--out", help="另存 JSON 到文件（UTF-8 无 BOM）")
    ap.add_argument("--types", action="store_true",
                    help="额外导出 VCTP 类型表闭包（--json 时在 JSON 里加 types 键）")
    ap.add_argument("--diagram", action="store_true",
                    help="额外解析框图拓扑（节点/端子/连线，JSON 里加 diagram 键）")
    ap.add_argument("--types-out", metavar="FILE",
                    help="把类型表闭包单独写成 JSON 文件（隐含 --types）")
    ap.add_argument("--keep", action="store_true", help="保留 %%TEMP%% 解包目录（调试用）")
    ap.add_argument("--tmpdir", help="指定解包目录（隐含 --keep）")
    args = ap.parse_args(argv)
    want_types = bool(args.types or args.types_out)
    try:
        ir = analyze(args.vi, keep=args.keep, outdir=args.tmpdir, with_types=want_types)
        if args.diagram:
            ir["diagram"] = diagram(args.vi, keep=args.keep, outdir=args.tmpdir)
    except Unsupported as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except ViIrError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    text = json.dumps(ir, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8", newline="\n")
    if args.types_out:
        doc = json.dumps(ir["types"], ensure_ascii=False, indent=2)
        Path(args.types_out).write_text(doc + "\n", encoding="utf-8", newline="\n")
    if args.json:
        print(text)
    else:
        print(render_summary(ir))
        if want_types:
            print()
            print(render_types_summary(ir["types"]))
        if args.diagram:
            print()
            print(render_diagram_summary(ir["diagram"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
