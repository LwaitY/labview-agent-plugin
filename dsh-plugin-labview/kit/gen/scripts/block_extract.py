#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提取 BDHb 中指定对象的 XML 块（或所有 prim 块列表）
用法:
  python block_extract.py <BDHb.xml> <uid>
  python block_extract.py <BDHb.xml> --list       # 列出所有 prim 的 uid/resID/primIndex
  python block_extract.py <BDHb.xml> --first      # 输出第一个 prim 的完整块
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block, INDENT_OF  # noqa: E402


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    p = Path(sys.argv[1])
    lines = p.read_text(encoding="utf-8").split("\n")
    arg = sys.argv[2]
    prim_lines = []
    for i, ln in enumerate(lines):
        m = re.search(r'class="prim" uid="(\d+)"', ln)
        if m:
            prim_lines.append((i, int(m.group(1))))
    if arg == "--list":
        for i, uid in prim_lines:
            loc = find_block(lines, uid)
            blk = "\n".join(lines[loc[0]:loc[1] + 1])
            rid = re.search(r"<primResID>([^<]*)</primResID>", blk)
            pidx = re.search(r"<primIndex>([^<]*)</primIndex>", blk)
            nterm = blk.count('class="term"') // 1
            print("uid=%-6d resID=%-6s primIndex=%-5s terms=%d line=%d" % (
                uid, rid.group(1) if rid else "?", pidx.group(1) if pidx else "-",
                nterm, i + 1))
        return 0
    if arg == "--first":
        if not prim_lines:
            print("无 prim")
            return 2
        uid = prim_lines[0][1]
    else:
        uid = int(arg)
    loc = find_block(lines, uid)
    if not loc:
        print("找不到 uid=%s 的块" % uid)
        return 2
    print("\n".join(lines[loc[0]:loc[1] + 1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
