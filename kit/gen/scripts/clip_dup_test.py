#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""附加实验：克隆时不换 uid（偷懒版）

在原始提取副本上克隆 prim(uid=70)，但保留全部旧 uid 不变（制造重复 uid）。
观察：pylabview 重建是否成功、是否自动修复、LabVIEW 能否加载。

用法: python clip_dup_test.py
"""
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block, find_container_line, INDENT_OF  # noqa: E402

GEN = Path(__file__).resolve().parent.parent
SRC = GEN / "extract" / "add"
DST = GEN / "extract" / "add_dup"
UID = 70
OFFSET = (150, 150)


def main():
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True)
    for p in SRC.iterdir():
        if p.is_file() and not p.name.endswith(".bak"):
            shutil.copy2(p, DST / p.name)

    bdh = DST / "add_BDHb.xml"
    lines = bdh.read_text(encoding="utf-8").split("\n")
    loc = find_block(lines, UID)
    if not loc:
        print("失败：找不到 prim")
        return 2
    start, end = loc
    ind = INDENT_OF(lines[start])
    block = "\n".join(lines[start:end + 1])
    print("prim 块: %d~%d 行" % (start + 1, end + 1))

    # bounds 偏移（uid 不变）
    bm = re.search(r"<bounds>\(([^)]*)\)</bounds>", block)
    vals = [int(x.strip()) for x in bm.group(1).split(",")]
    newb = "%d, %d, %d, %d" % (vals[0] + OFFSET[0], vals[1] + OFFSET[1],
                               vals[2] + OFFSET[0], vals[3] + OFFSET[1])
    block2 = block[:bm.start(1)] + newb + block[bm.end(1):]
    print("bounds -> (%s)  [uid 保持不变]" % newb)

    # 父 zPlaneList 计数 +1
    pz = find_container_line(lines, start, ind - 2, "zPlaneList")
    pm = re.search(r'elements="(\d+)"', lines[pz])
    old_c = int(pm.group(1))
    lines[pz] = lines[pz][:pm.start(1)] + str(old_c + 1) + lines[pz][pm.end(1):]
    print("zPlaneList elements %d -> %d" % (old_c, old_c + 1))

    # nodeList 引用（重复 uid 引用）
    ref_pat = re.compile(r'^\s*<SL__arrayElement uid="%d" />\s*$' % UID)
    ref_line = None
    for i in range(end + 1, len(lines)):
        if ref_pat.match(lines[i]):
            ref_line = i
            break
    nl = find_container_line(lines, ref_line, INDENT_OF(lines[ref_line]) - 2, "nodeList")
    nm = re.search(r'elements="(\d+)"', lines[nl])
    old_n = int(nm.group(1))
    lines[nl] = lines[nl][:nm.start(1)] + str(old_n + 1) + lines[nl][nm.end(1):]
    print("nodeList elements %d -> %d" % (old_n, old_n + 1))
    ref_ind = INDENT_OF(lines[ref_line])
    lines.insert(ref_line + 1, " " * ref_ind + '<SL__arrayElement uid="%d" />' % UID)
    print("已插入重复引用（uid=%d）" % UID)

    # 插入克隆块
    lines[end + 1:end + 1] = block2.split("\n")
    print("已插入克隆块（uid 与原件重复）")

    bdh.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("DUP_EDIT_OK: %s" % bdh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
