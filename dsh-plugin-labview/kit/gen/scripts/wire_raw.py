#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读取 VI 中 wire 相关字段原始字节（未压缩 wireTable=296 / compressed=456 / glyph=294 / id=295）

用法: python wire_raw.py <vi文件> [--all]
"""
import argparse
import sys
import types
from pathlib import Path

PYLAB = Path(__file__).resolve().parents[2] / "lib" / "pylabview"
sys.path.insert(0, str(PYLAB))
from pylabview.LVrsrcontainer import VI  # noqa: E402
from pylabview import LVheap  # noqa: E402

TAGS = {
    LVheap.OBJ_FIELD_TAGS.OF__wireGlyphID: "wireGlyphID",
    LVheap.OBJ_FIELD_TAGS.OF__wireID: "wireID",
    LVheap.OBJ_FIELD_TAGS.OF__wireTable: "wireTable(未压缩)",
    LVheap.OBJ_FIELD_TAGS.OF__compressedWireTable: "compressedWireTable",
}


def make_po():
    po = types.SimpleNamespace()
    po.typedesc_list_limit = 4095
    po.array_data_limit = (2 ** 28) - 1
    po.store_as_data_above = 4095
    po.verbose = 0
    po.keep_names = False
    po.raw_connectors = False
    po.print_map = None
    po.filebase = "x"
    po.xml = ""
    po.rsrc = ""
    po.textcp = "mac_roman"
    return po


def nearest_class(obj):
    cur = obj
    while cur is not None:
        cls = cur.attribs.get(LVheap.SL_SYSTEM_ATTRIB_TAGS.SL__class.value)
        if cls is not None:
            try:
                return LVheap.SL_CLASS_TAGS(cls).name[4:]
            except ValueError:
                return "cls%d" % cls
        cur = cur.parent
    return None


def nearest_uid(obj):
    if obj is None:
        return None
    return obj.attribs.get(LVheap.SL_SYSTEM_ATTRIB_TAGS.SL__uid.value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vi")
    args = ap.parse_args()
    with open(args.vi, "rb") as fh:
        vi = VI(make_po(), rsrc_fh=fh, text_encoding="mac_roman")
        try:
            vi.forceCompleteReadRSRC()
        except Exception as ex:  # noqa: BLE001
            print("forceCompleteReadRSRC: %s" % ex)
    print("blocks:", flush=True)
    for ident_b, blk in vi.blocks.items():
        print("   %r %s" % (ident_b, type(blk).__name__), flush=True)
    for ident in (b"BDHb", b"BDHc", b"BDHP", b"BDHx"):
        block = vi.blocks.get(ident)
        if block is None:
            continue
        print("== block %s ==" % ident.decode(), flush=True)
        for snum, section in block.sections.items():
            try:
                block.parseData(snum)
            except Exception as ex:  # noqa: BLE001
                print("   parseData(%d): %s" % (snum, ex), flush=True)
            objs = getattr(section, "objects", None)
            print("   section %d: storage=%s objects=%s" % (
                snum, getattr(section, "storage_format", "?"),
                len(objs) if objs is not None else None), flush=True)
            if not objs:
                continue
            for obj in objs:
                name = TAGS.get(obj.tagEn)
                if name is None:
                    continue
                cls = nearest_class(obj)
                uid = None
                cur = obj
                while cur is not None:
                    u = nearest_uid(cur)
                    if u is not None:
                        uid = u
                        break
                    cur = cur.parent
                rec = getattr(obj, "content", None)
                hexs = rec.hex().upper() if isinstance(rec, (bytes, bytearray)) else str(rec)
                print("  [%s] uid=%s class=%s %s = %s" % (section.storage_format, uid, cls, name, hexs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
