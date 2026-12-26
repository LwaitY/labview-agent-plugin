#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用工具：给现有 signal 增加分支端子（termList 追加 + 路径值替换）

LabVIEW 的"从线拖分支" = 同一条 signal 的 termList 增加端子，
并用新的 compressedWireTable 编码分支路径。

用法:
  python branch_signal.py <BDHb.xml> <signal uid> <新端子uid> <新compressedWireTable值>

示例（272 加 326 分支）:
  python branch_signal.py lv_BDHb.xml 272 326 07000800000500032B363D468640
"""
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block  # noqa: E402


def main():
    if len(sys.argv) < 5:
        print(__doc__)
        return 2
    bdh = Path(sys.argv[1])
    sig_uid = int(sys.argv[2])
    new_term = int(sys.argv[3])
    new_wt = sys.argv[4]

    text = bdh.read_text(encoding="utf-8")
    lines = text.split("\n")
    loc = find_block(lines, sig_uid)
    if not loc:
        print("失败：找不到 signal %d" % sig_uid)
        return 2
    s, e = loc
    block = "\n".join(lines[s:e + 1])

    # termList elements 2->3 并追加端子
    tm = re.search(r'(<termList elements=")(\d+)(">)', block)
    if not tm:
        print("失败：找不到 termList")
        return 3
    old_cnt = int(tm.group(2))
    block = block[:tm.start(2)] + str(old_cnt + 1) + block[tm.end(2):]

    # 在 </termList> 行前插入新端子（缩进沿用上一项）
    tl_lines = block.split("\n")
    try:
        idx_close = next(i for i, l in enumerate(tl_lines) if l.strip() == "</termList>")
    except StopIteration:
        print("失败：找不到 </termList>")
        return 3
    prev = tl_lines[idx_close - 1]
    indent = prev[:len(prev) - len(prev.lstrip())]
    tl_lines.insert(idx_close, indent + '<SL__arrayElement uid="%d" />' % new_term)
    block = "\n".join(tl_lines)

    # 替换路径值
    wm = re.search(r'(<compressedWireTable>)([^<]*)(</compressedWireTable>)', block)
    if not wm:
        print("失败：找不到 compressedWireTable")
        return 3
    old_wt = wm.group(2)
    block = block[:wm.start(2)] + new_wt + block[wm.end(2):]

    for p in (bdh,):
        bak = p.with_suffix(p.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(p, bak)
            print("已备份: %s" % bak.name)

    lines[s:e + 1] = block.split("\n")
    new_text = "\n".join(lines)
    try:
        root = ET.fromstring(new_text)
    except ET.ParseError as ex:
        print("失败：XML 解析错误: %s" % ex)
        return 4
    for el in root.iter():
        if el.get("class") == "signal" and el.get("uid") == str(sig_uid):
            tl = [c.get("uid") for c in el.find("termList")]
            print("校验: signal %d 端点=%s（elements=%s）" % (
                sig_uid, tl, el.find("termList").get("elements")))
            break
    bdh.write_text(new_text, encoding="utf-8", newline="\n")
    print("分支已添加: signal %d + 端子 %d；路径 %s -> %s" % (sig_uid, new_term, old_wt, new_wt))
    print("BRANCH_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
