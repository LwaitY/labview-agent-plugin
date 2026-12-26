#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用工具：克隆一条 signal 并改终点（连线生成器核心函数）

用法:
  python clone_signal.py <BDHb.xml> <主XML> <源signal uid> <新uid> [新终点uid]

- 源 signal 的起点保持不变，终点可通过最后一个参数替换（默认保持）
- 自动更新 signalList 计数（该 signal 所在的那个 signalList）与 MUID
- 自动备份 .bak，编辑后 ElementTree 校验

示例（把 272 号线的终点从 82 改为 326）:
  python clone_signal.py lv_BDHb.xml lv.xml 272 329 326
"""
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block, find_container_line, INDENT_OF, UID_ATTR  # noqa: E402


def main():
    if len(sys.argv) < 5:
        print(__doc__)
        return 2
    bdh = Path(sys.argv[1])
    main_xml = Path(sys.argv[2])
    src_uid = int(sys.argv[3])
    new_uid = int(sys.argv[4])
    new_end = int(sys.argv[5]) if len(sys.argv) > 5 else None

    text = bdh.read_text(encoding="utf-8")
    lines = text.split("\n")
    loc = find_block(lines, src_uid)
    if not loc:
        print("失败：找不到 signal %d" % src_uid)
        return 2
    s, e = loc
    ind = INDENT_OF(lines[s])
    sl = find_container_line(lines, s, ind - 2, "signalList")
    if sl is None:
        print("失败：找不到 signalList 容器")
        return 2
    block = "\n".join(lines[s:e + 1])
    if block.count('uid="%d"' % src_uid) != 1:
        print("失败：块内 uid=%d 出现次数异常" % src_uid)
        return 2

    refs = re.findall(r'<SL__arrayElement uid="(\d+)" />', block)
    if len(refs) != 2:
        print("失败：块内引用数=%d（预期2）" % len(refs))
        return 2
    start_term, old_end_term = refs[0], refs[1]
    if new_end is None:
        new_end = int(old_end_term)

    # MUID
    main_text = main_xml.read_text(encoding="utf-8")
    muid_m = re.search(r"(<MUID>\s*<!--[^>]*-->\s*<Section Index=\"0\" Value=\")(\d+)(\")", main_text)
    if not muid_m:
        print("失败：主 XML 无 MUID")
        return 2
    muid = int(muid_m.group(2))
    if new_uid <= muid:
        print("失败：新 uid %d <= MUID %d" % (new_uid, muid))
        return 2

    for p in (bdh, main_xml):
        bak = p.with_suffix(p.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(p, bak)
            print("已备份: %s" % bak.name)

    # 克隆与替换：源 uid -> 新 uid；旧终点 -> 新终点
    new_block = block.replace('uid="%d"' % src_uid, 'uid="%d"' % new_uid)
    if int(old_end_term) != new_end:
        if new_block.count('<SL__arrayElement uid="%s" />' % old_end_term) != 1:
            print("失败：旧终点引用不唯一")
            return 3
        new_block = new_block.replace('<SL__arrayElement uid="%s" />' % old_end_term,
                                      '<SL__arrayElement uid="%d" />' % new_end)
    print("克隆 signal %d -> %d：起点=%s 终点=%s -> %s" % (
        src_uid, new_uid, start_term, old_end_term, new_end))

    # 计数 +1
    pm = re.search(r'elements="(\d+)"', lines[sl])
    old_cnt = int(pm.group(1))
    lines[sl] = lines[sl][:pm.start(1)] + str(old_cnt + 1) + lines[sl][pm.end(1):]
    print("signalList elements: %d -> %d" % (old_cnt, old_cnt + 1))

    # 插入
    ins = new_block.split("\n")
    lines[e + 1:e + 1] = ins
    print("插入新 signal 块 %d 行" % len(ins))

    new_text = "\n".join(lines)
    try:
        root = ET.fromstring(new_text)
    except ET.ParseError as ex:
        print("失败：XML 解析错误: %s" % ex)
        return 4
    for el in root.iter():
        if el.get("class") == "signal" and el.get("uid") == str(new_uid):
            tl = [c.get("uid") for c in el.find("termList")]
            print("校验: signal %d 端点=%s" % (new_uid, tl))
            break
    else:
        print("失败：新 signal 未出现在树中")
        return 4

    bdh.write_text(new_text, encoding="utf-8", newline="\n")
    main_new = main_text[:muid_m.start(2)] + str(new_uid) + main_text[muid_m.end(2):]
    main_xml.write_text(main_new, encoding="utf-8", newline="\n")
    print("MUID: %d -> %d" % (muid, new_uid))
    print("CLONE_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
