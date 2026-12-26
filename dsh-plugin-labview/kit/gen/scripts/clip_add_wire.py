#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验 2：把克隆的加法节点接入电路（连线编辑）

操作（基于 add_wire 工作副本，文件前缀 add_clone_*）：
  1) 修改 signal 261 终点：lSR端子(219) → 79 改为 → 324（克隆节点输入1）
  2) 克隆 signal 283 块 → 新 uid=328，端点改为 [322(克隆输出), 79(原节点输入1)]
  3) signalList elements 3→4；MUID 327→328

接线效果（加法接力）：
  lSR(219) ──> 克隆.in1(324)；克隆.out(322) ──> 原节点.in1(79)

用法:
  python clip_add_wire.py --analyze
  python clip_add_wire.py --apply
"""
import argparse
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block, find_container_line, ordered_uids, remap_uids, INDENT_OF  # noqa: E402

GEN = Path(__file__).resolve().parent.parent
BDH = GEN / "extract" / "add_wire" / "add_clone_BDHb.xml"
MAIN = GEN / "extract" / "add_wire" / "add_clone.xml"

SIG_MOD = 261   # 修改终点
SIG_SRC = 283   # 克隆源
NEW_UID = 328
TERM_A, TERM_B = 322, 79   # 新线端点（克隆输出 -> 原输入）
NEW_END = 324              # 261 的新终点（克隆输入1）


def locate():
    text = BDH.read_text(encoding="utf-8")
    lines = text.split("\n")
    loc_src = find_block(lines, SIG_SRC)
    loc_mod = find_block(lines, SIG_MOD)
    if not loc_src or not loc_mod:
        return None
    s_src, e_src = loc_src
    s_mod, e_mod = loc_mod
    ind_src = INDENT_OF(lines[s_src])
    sl_line = find_container_line(lines, s_src, ind_src - 2, "signalList")
    main_text = MAIN.read_text(encoding="utf-8")
    muid_m = re.search(r"(<MUID>\s*<!--[^>]*-->\s*<Section Index=\"0\" Value=\")(\d+)(\")", main_text)
    return {"lines": lines, "s_src": s_src, "e_src": e_src, "s_mod": s_mod, "e_mod": e_mod,
            "sl_line": sl_line, "main_text": main_text, "muid_m": muid_m}


def analyze():
    info = locate()
    if not info:
        print("失败：找不到 signal 块")
        return 2
    lines = info["lines"]
    print("signal %d 块: 第 %d~%d 行" % (SIG_SRC, info["s_src"] + 1, info["e_src"] + 1))
    print("signal %d 块: 第 %d~%d 行" % (SIG_MOD, info["s_mod"] + 1, info["e_mod"] + 1))
    print("signalList 行: %s -> %s" % (info["sl_line"] + 1,
                                        lines[info["sl_line"]].strip() if info["sl_line"] is not None else "?"))
    print("MUID: %s" % (info["muid_m"].group(2) if info["muid_m"] else "?"))
    print("")
    print("--- signal %d 块内容 ---" % SIG_SRC)
    for i in range(info["s_src"], info["e_src"] + 1):
        print("  %s" % lines[i])
    print("--- signal %d 块内容 ---" % SIG_MOD)
    for i in range(info["s_mod"], info["e_mod"] + 1):
        print("  %s" % lines[i])
    return 0


def apply_wire():
    info = locate()
    if not info or info["sl_line"] is None or info["muid_m"] is None:
        print("失败：关键位置缺失")
        return 2

    for p in (BDH, MAIN):
        bak = p.with_suffix(p.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(p, bak)
            print("已备份: %s" % bak.name)

    lines = info["lines"]
    s_src, e_src = info["s_src"], info["e_src"]
    s_mod, e_mod = info["s_mod"], info["e_mod"]
    muid = int(info["muid_m"].group(2))
    if NEW_UID <= muid:
        print("失败：新 uid %d 不大于 MUID %d" % (NEW_UID, muid))
        return 2

    # 1) signal 261 终点 79 -> 324（限定块内）
    mod_block = "\n".join(lines[s_mod:e_mod + 1])
    target = '<SL__arrayElement uid="79" />'
    if mod_block.count(target) != 1:
        print("失败：signal %d 块内 uid=79 引用数=%d（预期1）" % (SIG_MOD, mod_block.count(target)))
        return 3
    mod_new = mod_block.replace(target, '<SL__arrayElement uid="%d" />' % NEW_END)
    lines[s_mod:e_mod + 1] = mod_new.split("\n")
    print("signal %d 终点: 79 -> %d" % (SIG_MOD, NEW_END))

    # 2) 克隆 signal 283 -> 328，端点 [76,213] -> [322,79]
    src_block = "\n".join(lines[s_src:e_src + 1])
    mapping = {SIG_SRC: NEW_UID, 76: TERM_A, 213: TERM_B}
    new_block, unresolved = remap_uids(src_block, mapping)
    if unresolved:
        print("失败：块内存在未映射 uid: %s" % sorted(set(unresolved)))
        return 3
    # 校验新块端点
    ends = re.findall(r'<SL__arrayElement uid="(\d+)" />', new_block)
    if sorted(int(x) for x in ends) != sorted([TERM_A, TERM_B]):
        print("失败：新块端点 %s 不符合预期 [%d, %d]" % (ends, TERM_A, TERM_B))
        return 3
    print("克隆 signal %d -> %d，端点 [76,213] -> [%d,%d]" % (SIG_SRC, NEW_UID, TERM_A, TERM_B))

    # 3) signalList elements +1
    pm = re.search(r'elements="(\d+)"', lines[info["sl_line"]])
    old_cnt = int(pm.group(1))
    lines[info["sl_line"]] = lines[info["sl_line"]][:pm.start(1)] + str(old_cnt + 1) + lines[info["sl_line"]][pm.end(1):]
    print("signalList elements: %d -> %d" % (old_cnt, old_cnt + 1))

    # 4) 新块插入（注意 s_mod 行号因 261 块替换行数不变而保持）
    ins = new_block.split("\n")
    insert_at = e_src + 1
    lines[insert_at:insert_at] = ins
    print("已插入新 signal 块（%d 行，插入于第 %d 行后）" % (len(ins), insert_at))

    new_text = "\n".join(lines)

    # 5) ET 校验
    try:
        root = ET.fromstring(new_text)
    except ET.ParseError as e:
        print("失败：编辑后 XML 解析错误: %s" % e)
        return 4
    def termlist_of(sig_uid):
        for e in root.iter():
            if e.get("class") == "signal" and e.get("uid") == str(sig_uid):
                tl = e.find("termList")
                return [c.get("uid") for c in tl]
        return None
    tl328 = termlist_of(NEW_UID)
    tl261 = termlist_of(SIG_MOD)
    print("校验: signal %d 端点=%s；signal %d 端点=%s" % (NEW_UID, tl328, SIG_MOD, tl261))
    if tl328 != [str(TERM_A), str(TERM_B)] or tl261 != ["219", str(NEW_END)]:
        print("失败：终点校验不符")
        return 4
    # signalList 计数
    parents = {c: p for p in root.iter() for c in p}
    e328 = [e for e in root.iter() if e.get("class") == "signal" and e.get("uid") == str(NEW_UID)][0]
    sl = parents[e328]
    print("校验: signalList elements=%s 实际=%d" % (sl.get("elements"), len(sl)))
    if sl.get("elements") != str(old_cnt + 1) or len(sl) != old_cnt + 1:
        print("失败：signalList 计数不符")
        return 4

    BDH.write_text(new_text, encoding="utf-8", newline="\n")
    main_new = info["main_text"][:info["muid_m"].start(2)] + str(NEW_UID) + info["main_text"][info["muid_m"].end(2):]
    MAIN.write_text(main_new, encoding="utf-8", newline="\n")
    print("MUID: %d -> %d" % (muid, NEW_UID))
    print("APPLY_OK")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.apply:
        return apply_wire()
    return analyze()


if __name__ == "__main__":
    sys.exit(main())
