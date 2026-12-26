#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UID 引用图分析工具（阶段 0）

解析一个或多个 BDHb/FPHb XML（pylabview 提取产物），输出：
  - 对象定义（带 class 的元素）与引用（仅带 uid 的元素）统计
  - 悬空引用（引用的 uid 不存在于任何定义中）
  - 重复定义（同一 uid 被定义多次）
  - 各 class 频次、被引用次数排行
  - --tree     打印对象层次树（class/uid 摘要）
  - --obj UID  显示指定 uid 的定义子树 + 引用它的所有位置
  - --save F  把完整分析结果写入 JSON

用法:
  python uid_graph.py <fpbh.xml> [<bdhb.xml> ...] [--tree] [--obj 896] [--save out.json]
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path


def walk(elem, path, out):
    """递归遍历，记录 (元素, 路径)"""
    out.append((elem, path))
    idx_counter = {}
    for ch in elem:
        i = idx_counter.get(ch.tag, 0)
        idx_counter[ch.tag] = i + 1
        walk(ch, "%s/%s[%d]" % (path, ch.tag, i), out)


def build(paths):
    all_elems = []
    for p in paths:
        root = ET.parse(p).getroot()
        out = []
        walk(root, Path(p).stem, out)
        all_elems.append((str(p), out))
    return all_elems


def analyze(all_elems):
    defs = defaultdict(list)   # uid -> [(class, path, elem)]
    refs = []                  # (uid, path, tag)
    classes = Counter()
    for src, elems in all_elems:
        for elem, path in elems:
            attrib = elem.attrib
            if "class" in attrib:
                classes[attrib["class"]] += 1
                if "uid" in attrib:
                    try:
                        uid = int(attrib["uid"], 0)
                    except ValueError:
                        continue
                    defs[uid].append((attrib["class"], path, elem))
            elif "uid" in attrib:
                try:
                    uid = int(attrib["uid"], 0)
                except ValueError:
                    continue
                refs.append((uid, path, elem.tag))
    refcount = Counter(uid for uid, _, _ in refs)
    dangling = [(uid, path, tag) for uid, path, tag in refs if uid not in defs]
    duplicates = {uid: v for uid, v in defs.items() if len(v) > 1}
    return defs, refs, classes, refcount, dangling, duplicates


def print_summary(defs, refs, classes, refcount, dangling, duplicates):
    print("定义对象 %d 个 | 引用 %d 处 | class 种类 %d" % (
        sum(len(v) for v in defs.values()), len(refs), len(classes)))
    print("悬空引用: %d | 重复定义 uid: %d" % (len(dangling), len(duplicates)))
    print("")
    print("class 频次 top 20:")
    for name, cnt in classes.most_common(20):
        print("  %-28s %d" % (name, cnt))
    print("")
    print("被引用最多 top 12:")
    for uid, cnt in refcount.most_common(12):
        cls = defs[uid][0][0] if uid in defs else "???"
        print("  uid=%-6d %-24s 被引用 %d 次" % (uid, cls, cnt))
    if dangling:
        print("")
        print("悬空引用明细 (最多 20):")
        for uid, path, tag in dangling[:20]:
            print("  uid=%-6d <%s>  %s" % (uid, tag, path))
    if duplicates:
        print("")
        print("重复定义明细 (最多 20):")
        for uid, items in list(duplicates.items())[:20]:
            print("  uid=%d:" % uid)
            for cls, path, _ in items:
                print("    class=%-22s %s" % (cls, path))


def print_tree(all_elems, max_lines=800):
    """打印对象层次树：仅显示带 class 或 uid 的元素"""
    count = [0]

    def rec(elem, indent):
        if count[0] >= max_lines:
            return
        attrib = elem.attrib
        show = ("class" in attrib) or ("uid" in attrib)
        if show:
            label = elem.tag
            if "class" in attrib:
                label += " class=%s" % attrib["class"]
            if "uid" in attrib:
                label += " uid=%s" % attrib["uid"]
            extra = []
            if "elements" in attrib:
                extra.append("elements=%s" % attrib["elements"])
            txt = (elem.text or "").strip()
            if txt and len(txt) < 60 and not list(elem):
                extra.append(repr(txt))
            print("  " * indent + label + (("  " + " ".join(extra)) if extra else ""))
            count[0] += 1
            indent_new = indent + 1
        else:
            indent_new = indent
        for ch in elem:
            rec(ch, indent_new)

    for src, elems in all_elems:
        print("### %s" % src)
        rec(ET.Element("doc"), 0)
        root = None
        # 直接找顶层：all_elems 的第一项即 root
        root = elems[0][0] if elems else None
        if root is not None:
            rec(root, 0)
    if count[0] >= max_lines:
        print("... 已达到 %d 行上限，输出截断" % max_lines)


def print_obj(uid, defs, refs):
    if uid not in defs:
        print("uid=%d 无定义" % uid)
        return
    for cls, path, elem in defs[uid]:
        print("定义: class=%s" % cls)
        print("  路径: %s" % path)

        def rec(e, indent):
            a = e.attrib
            label = e.tag
            if "class" in a:
                label += " class=%s" % a["class"]
            if "uid" in a:
                label += " uid=%s" % a["uid"]
            txt = (e.text or "").strip()
            if txt and len(txt) < 80 and not list(e):
                label += "  %r" % txt
            print("  " * indent + label)
            if indent < 6:
                for ch in e:
                    rec(ch, indent + 1)
        rec(elem, 1)
    print("")
    hits = [(r_uid, path, tag) for r_uid, path, tag in refs if r_uid == uid]
    print("引用位置: %d 处" % len(hits))
    for _, path, tag in hits[:40]:
        print("  <%s>  %s" % (tag, path))


def main():
    ap = argparse.ArgumentParser(description="UID 引用图分析")
    ap.add_argument("xmls", nargs="+", help="BDHb/FPHb XML 文件")
    ap.add_argument("--tree", action="store_true", help="打印对象层次树")
    ap.add_argument("--obj", type=int, default=None, help="显示指定 uid 的对象")
    ap.add_argument("--save", default=None, help="保存 JSON 报告路径")
    args = ap.parse_args()

    for p in args.xmls:
        if not Path(p).exists():
            print("文件不存在: %s" % p)
            return 2

    all_elems = build(args.xmls)
    defs, refs, classes, refcount, dangling, duplicates = analyze(all_elems)

    print_summary(defs, refs, classes, refcount, dangling, duplicates)

    if args.tree:
        print("")
        print("=" * 60)
        print_tree(all_elems)

    if args.obj is not None:
        print("")
        print("=" * 60)
        print_obj(args.obj, defs, refs)

    if args.save:
        data = {
            "defs": {str(uid): [{"class": c, "path": p} for c, p, _ in v]
                     for uid, v in defs.items()},
            "refcount": {str(k): v for k, v in refcount.items()},
            "classes": dict(classes),
            "dangling": [{"uid": u, "path": p, "tag": t} for u, p, t in dangling],
            "duplicates": {str(uid): [{"class": c, "path": p} for c, p, _ in v]
                           for uid, v in duplicates.items()},
        }
        Path(args.save).write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
        print("")
        print("JSON 已写入: %s" % args.save)

    return 0


if __name__ == "__main__":
    sys.exit(main())
