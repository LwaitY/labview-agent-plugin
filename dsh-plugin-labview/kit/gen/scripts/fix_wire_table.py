#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修改指定 signal 的 compressedWireTable 值（连线路径编码）

用法: python fix_wire_table.py <BDHb.xml> <signal uid> <新值>
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block  # noqa: E402


def main():
    xml = Path(sys.argv[1])
    uid = int(sys.argv[2])
    val = sys.argv[3]
    lines = xml.read_text(encoding="utf-8").split("\n")
    loc = find_block(lines, uid)
    if not loc:
        print("找不到 signal %d" % uid)
        return 2
    s, e = loc
    block = "\n".join(lines[s:e + 1])
    m = re.search(r"(<compressedWireTable>)([^<]*)(</compressedWireTable>)", block)
    if not m:
        print("块内无 compressedWireTable")
        return 2
    print("signal %d 路径: %s -> %s" % (uid, m.group(2), val))
    nb = block[:m.start(2)] + val + block[m.end(2):]
    lines[s:e + 1] = nb.split("\n")
    xml.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
