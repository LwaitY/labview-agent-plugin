#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T8a 节点样本扫描：propNode / invokeNode / stdRefNum 常量 清点

对 exp/ 与 gen/extract/ 中的提取目录扫描 BDHb，登记：
  - propNode：nodeName/oMId + 每个 propItem（PropItemName/Code/dataType/端子方向/端子uid）
  - invokeNode：nodeName/oMId + methName/methCode + invokeItem 数量与类型
  - stdRefNum 常量：所在 ddo、类型、ConstValue（This VI 判别）

类型解析：主 XML 的 DTHP 注释（Heap TypeID -> 类型名） + VCTP 定义（FlatTypeID -> 定义）+ TopLevel

用法:
  python scan_nodes.py [--dirs exp gen/extract] [--out scan/node_samples.json]
  python scan_nodes.py --list-props        # 打印全部属性名清单（去重）
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent
HEAP_RE = re.compile(r'Heap TypeID\s+(\d+) = Consolidated TypeID\s+(\d+):\s*([\w ]+?)\s*-->')
SLICE_RE = re.compile(r'<TypeDescSlice IndexShift="(\d+)" Count="(\d+)" />')
ROW_RE = re.compile(r'<TypeDesc Index="(\d+)" FlatTypeID="(\d+)" />')
TD_TOKEN = re.compile(r'<TypeDesc\b[^>]*?(/?)>|</TypeDesc>')


class MainTypes:
    """主 XML 类型解析：heap -> (list_name, consolidated) ; TopLevel ; VCTP defs"""

    def __init__(self, main_xml):
        self.text = Path(main_xml).read_text(encoding="utf-8", errors="replace")
        self.heap = {int(a): (int(b), c) for a, b, c in HEAP_RE.findall(self.text)}
        m = SLICE_RE.search(self.text)
        self.ishift = int(m.group(1)) if m else 3
        i = self.text.index("<TopLevel>")
        j = self.text.index("</TopLevel>", i)
        self.toplevel = {int(a): int(b) for a, b in ROW_RE.findall(self.text[i:j])}
        # VCTP 定义（顶层 TypeDesc 顺序 = FlatTypeID）
        vi = self.text.index("<VCTP>")
        tl = self.text.index("<TopLevel>", vi)
        self.defs = []
        pos = vi
        for a, b in self._blocks(self.text[vi:tl]):
            self.defs.append(self.text[vi + a:vi + b])
        self.vctp_start = vi

    @staticmethod
    def _blocks(text):
        out = []
        i = 0
        while True:
            m = TD_TOKEN.search(text, i)
            if not m:
                break
            s = m.start()
            depth = 0
            j = s
            while True:
                m2 = TD_TOKEN.search(text, j)
                if not m2:
                    raise ValueError("TypeDesc 不平衡")
                tok = m2.group(0)
                j = m2.end()
                if tok.startswith("</"):
                    depth -= 1
                    if depth == 0:
                        out.append((s, j))
                        break
                elif tok.endswith("/>"):
                    if depth == 0:
                        out.append((s, j))
                        break
                else:
                    depth += 1
            i = j
        return out

    def resolve(self, heap_tid):
        """heap TypeID -> dict(name, consolidated, flat, type, label)"""
        name, cons = None, None
        if heap_tid in self.heap:
            cons, name = self.heap[heap_tid]
        flat = self.toplevel.get(cons) if cons is not None else None
        tattr, label = None, None
        if flat is not None and 0 <= flat < len(self.defs):
            raw = self.defs[flat]
            m = re.search(r'Type="(\w+)"', raw)
            tattr = m.group(1) if m else None
            m = re.search(r'Label="([^"]*)"', raw)
            label = m.group(1) if m else None
        return {"heap": heap_tid, "name": name, "consolidated": cons,
                "flat": flat, "type": tattr, "label": label}


def balanced_block(lines, start, tag="SL__arrayElement"):
    depth = 0
    open_re = re.compile(r'<%s\b' % tag)
    close_re = re.compile(r'</%s>' % tag)
    selfclose_re = re.compile(r'<%s\b[^>]*/>' % tag)
    for j in range(start, len(lines)):
        opens = len(open_re.findall(lines[j])) - len(selfclose_re.findall(lines[j]))
        depth += opens - len(close_re.findall(lines[j]))
        if depth == 0:
            return "\n".join(lines[start:j + 1])
    return None


TID_TAG_RE = re.compile(r"TypeID\((\d+)\)")


def _resolve_type_str(mt, td_text):
    m = TID_TAG_RE.search(td_text or "")
    return mt.resolve(int(m.group(1))) if m else None


def scan_bdh(bdh_path, mt):
    text = Path(bdh_path).read_text(encoding="utf-8", errors="replace")
    lines = text.split("\n")
    out = {"propNodes": [], "invokeNodes": [], "refnumConsts": []}
    for i, ln in enumerate(lines):
        if 'class="propNode"' in ln:
            uid = re.search(r'uid="(\d+)"', ln)
            blk = balanced_block(lines, i)
            out["propNodes"].append(parse_prop_node(uid.group(1) if uid else "?",
                                                    blk, mt))
        elif 'class="invokeNode"' in ln:
            uid = re.search(r'uid="(\d+)"', ln)
            blk = balanced_block(lines, i)
            out["invokeNodes"].append(parse_invoke_node(uid.group(1) if uid else "?",
                                                        blk, mt))
        elif '<dco class="bDConstDCO"' in ln:
            blk = balanced_block(lines, i, tag="dco")
            if not blk or 'class="stdRefNum"' not in blk:
                continue
            owner = None
            for k in range(i - 1, max(i - 4, 0), -1):
                m = re.search(r'class="term" uid="(\d+)"', lines[k])
                if m:
                    owner = int(m.group(1))
                    break
            root = ET.fromstring(blk)
            ddo = root.find("ddo")
            out["refnumConsts"].append({
                "term_uid": owner,
                "carrier_uid": int(root.get("uid")),
                "ddo_uid": int(ddo.get("uid")) if ddo is not None else None,
                "ddo_type": _resolve_type_str(mt, root.findtext("typeDesc")),
                "const_value": root.findtext("ConstValue"),
                "label": (ddo.findtext(".//text") if ddo is not None else None),
            })
    return out


def parse_prop_node(uid, blk, mt):
    root = ET.fromstring(blk)
    node = {"uid": uid, "nodeName": root.findtext("nodeName"),
            "oMId": root.findtext("oMId"), "perm": [], "items": []}
    for term in root.find("termList"):
        dco = term.find("dco")
        if dco is None:
            continue
        cls = dco.get("class")
        flags = term.findtext("objFlags")
        entry = {"term_uid": int(term.get("uid")), "dco": cls,
                 "dco_uid": int(dco.get("uid")),
                 "term_obj_flags": int(flags) if flags else None,
                 "type": _resolve_type_str(mt, dco.findtext("typeDesc"))}
        if cls == "propItem":
            plist = dco.find("propList")
            for pi in (plist if plist is not None else []):
                if pi.get("class") != "propItemInfo":
                    continue
                entry["prop_name"] = strip_quotes(pi.findtext("PropItemName"))
                entry["prop_code"] = pi.findtext("PropItemCode")
                entry["omid"] = _resolve_type_str(mt, pi.findtext("omidTypeDesc"))
                entry["data"] = _resolve_type_str(mt, pi.findtext("dataTypeDesc"))
            entry["direction"] = ("get" if entry["term_obj_flags"] == 4096 else "set")
            node["items"].append(entry)
        else:
            node["perm"].append(entry)
    return node


def parse_invoke_node(uid, blk, mt):
    root = ET.fromstring(blk)
    node = {"uid": uid, "nodeName": root.findtext("nodeName"),
            "oMId": root.findtext("oMId"), "methName": root.findtext("methName"),
            "methCode": root.findtext("methCode"), "invokeFlags": root.findtext("invokeFlags"),
            "items": []}
    for term in root.find("termList"):
        dco = term.find("dco")
        if dco is None or dco.get("class") != "invokeItem":
            continue
        flags = term.findtext("objFlags")
        node["items"].append({
            "term_uid": int(term.get("uid")),
            "dco_uid": int(dco.get("uid")),
            "term_obj_flags": int(flags) if flags else None,
            "type": _resolve_type_str(mt, dco.findtext("typeDesc")),
        })
    return node


def strip_quotes(s):
    return s.strip().strip('"') if s else s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="*",
                    default=["exp", "gen/extract"])
    ap.add_argument("--out", default=str(GEN / "scan" / "node_samples.json"))
    ap.add_argument("--list-props", action="store_true")
    args = ap.parse_args()

    bdh_files = []
    for d in args.dirs:
        base = GEN / d
        if not base.exists():
            base = GEN.parent / d
        bdh_files += sorted(base.glob("**/*_BDHb.xml"))
    bdh_files = [p for p in bdh_files if "_r2" not in p.name and "backport" not in str(p)]

    report = {"files": {}}
    name_cache = {}
    for bdh in bdh_files:
        main_xml = Path(str(bdh).replace("_BDHb.xml", ".xml"))
        if not main_xml.exists():
            continue
        try:
            if str(main_xml) not in name_cache:
                name_cache[str(main_xml)] = MainTypes(main_xml)
            res = scan_bdh(bdh, name_cache[str(main_xml)])
        except (ValueError, ET.ParseError) as ex:
            continue
        if any(res[k] for k in res):
            report["files"][str(bdh.relative_to(GEN.parent))] = res

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    n_pn = sum(len(v["propNodes"]) for v in report["files"].values())
    n_in = sum(len(v["invokeNodes"]) for v in report["files"].values())
    n_rf = sum(len(v["refnumConsts"]) for v in report["files"].values())
    print("扫描文件 %d 个：propNode %d，invokeNode %d，stdRefNum 常量 %d"
          % (len(report["files"]), n_pn, n_in, n_rf))
    print("输出: %s" % out)
    for f, v in report["files"].items():
        print("  %s: prop=%d inv=%d ref=%d" % (
            f, len(v["propNodes"]), len(v["invokeNodes"]), len(v["refnumConsts"])))

    if args.list_props:
        props = {}
        for v in report["files"].values():
            for pn in v["propNodes"]:
                for it in pn["items"]:
                    key = (it.get("prop_name"), it.get("prop_code"),
                           (it.get("data") or {}).get("name"),
                           (it.get("data") or {}).get("flatLabel"))
                    props.setdefault(key, 0)
                    props[key] += 1
        print("\n属性清单（PropItemName | code | 类型 | 标签）:")
        for (nm, cd, ty, lb), cnt in sorted(props.items(), key=lambda x: str(x[0])):
            print("  %-60s | %-6s | %-12s | %s" % (nm, cd, ty, lb))
    return 0


if __name__ == "__main__":
    sys.exit(main())
