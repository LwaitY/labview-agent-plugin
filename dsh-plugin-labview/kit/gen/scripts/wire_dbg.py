#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断：列出 signal 对象全部字段；搜索全堆的 wire 相关 tag"""
import sys
import types
from pathlib import Path

PYLAB = Path(__file__).resolve().parents[2] / "lib" / "pylabview"
sys.path.insert(0, str(PYLAB))
from pylabview.LVrsrcontainer import VI  # noqa: E402
from pylabview import LVheap  # noqa: E402


def make_po():
    po = types.SimpleNamespace()
    for k, v in [("typedesc_list_limit", 4095), ("array_data_limit", (2 ** 28) - 1),
                 ("store_as_data_above", 4095), ("verbose", 0), ("keep_names", False),
                 ("raw_connectors", False), ("print_map", None), ("filebase", "x"),
                 ("xml", ""), ("rsrc", ""), ("textcp", "mac_roman")]:
        setattr(po, k, v)
    return po


def main():
    vi_path = sys.argv[1]
    with open(vi_path, "rb") as fh:
        vi = VI(make_po(), rsrc_fh=fh, text_encoding="mac_roman")
        vi.forceCompleteReadRSRC()
        bdh = vi.blocks[b"BDHb"]
        bdh.parseData(0)
        section = bdh.sections[0]
        for obj in section.objects:
            cls = obj.attribs.get(LVheap.SL_SYSTEM_ATTRIB_TAGS.SL__class.value)
            if cls is None:
                continue
            try:
                clsname = LVheap.SL_CLASS_TAGS(cls).name[4:]
            except ValueError:
                clsname = str(cls)
            if clsname == "signal":
                print("== signal uid=%s ==" % obj.attribs.get(
                    LVheap.SL_SYSTEM_ATTRIB_TAGS.SL__uid.value))
                for ch in obj.childs:
                    c = getattr(ch, "content", None)
                    hexs = c.hex().upper() if isinstance(c, (bytes, bytearray)) else str(c)
                    print("   %-28s = %s" % (ch.tagEn.name, hexs[:80]))
        # 全堆搜索 wireTable
        for obj in section.objects:
            if obj.tagEn == LVheap.OBJ_FIELD_TAGS.OF__wireTable:
                c = getattr(obj, "content", None)
                hexs = c.hex().upper() if isinstance(c, (bytes, bytearray)) else str(c)
                print("*** 发现未压缩 wireTable 于对象（父 tag=%s）= %s" % (
                    obj.parent.tagEn.name if obj.parent else "?", hexs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
