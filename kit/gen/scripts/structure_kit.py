#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S0 结构工具箱（structure_kit）：donor 登记 + 结构对象清点

为 S1~S4 的结构生成器打底：登记各结构 donor 的提取目录，并清点其中
结构对象（forLoop/whileLoop/select/timeLoop/flatSequence/...）内部组成
（diag 帧、lpTun/selTun/seqTun 隧道、term 端子、lSR/rSR 移位寄存器）。

用法:
  python structure_kit.py donors                     # 列出 donor
  python structure_kit.py inventory --dir <提取目录>  # 清点单个 donor
  python structure_kit.py scan-all                   # 全部 donor 清点 -> scan/structure_inventory.json

只读：不修改任何 VI，不调用 COM。
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import GEN_DIR  # noqa: E402

SCAN = GEN_DIR / "scan"

# 结构对象类（可作为生成目标）
STRUCT_CLASSES = {
    "forLoop": "For 循环",
    "whileLoop": "While 循环",
    "select": "Case 结构",
    "timeLoop": "Timed Loop",
    "flatSequence": "平铺序列",
    "stackSequence": "层叠序列",
    "feedbackNode": "反馈节点",
    "commentNode": "Diagram/Conditional Disable 结构",
    "eventStruct": "事件结构",
    "disableStruct": "禁用结构",
}
# 结构内部元件类
PARTS = ("diag", "lpTun", "selTun", "seqTun", "commentTun", "innerLpTun",
         "lSr", "lSR", "rSR", "lCnt", "lTst", "lTiming", "term", "sequenceFrame",
         "caseSel", "sRN", "dIdx", "activeDiag",
         "conditionalFeedbackDCO", "leftFeedback", "rightFeedback", "hiddenFBNode",
         "initFeedback", "slaveFBInputNode")

# donor 登记：名称 -> (相对 GEN_DIR 的提取目录, 说明)
DONORS = {
    "add_forloop":    ("extract/add", "T3 For 循环蓝本（forLoop + auto-index 隧道）"),
    "while_template": ("extract/while_template", "T10 While 模板（whileLoop + lCnt/lTst）"),
    "while_ptbypt":   ("tmp/while_probe/ptbypt", "PtByPt（whileLoop + lSR/rSR + select）"),
    "case_bool":      ("scan/refs/case1", "T6b Case donor（select 布尔 2 帧 + selTun）"),
    "seq_timedloop":  ("tmp/while_probe/timedloop", "Timed Loop Mode（timeLoop + flatSequence/sequenceFrame/seqTun）"),
    "tunnel_modes":   ("tmp/while_probe/tunnelmodes", "Loop Tunnel Modes（forLoop + lpTun/innerLpTun/indArr）"),
    "flatseq_demo":   ("tmp/seq_probe/flatseq", "VI Scripting Flat Sequence（实为 forLoop 脚本，无真实 flatSequence）"),
    "disable":        ("tmp/seq_probe/disable", "Diagram Disable Structure（commentNode + commentTun）"),
    "feedback":       ("tmp/seq_probe/feedback", "Feedback Node - Enable Terminal（反馈节点）"),
    "stackseq_demo":  ("tmp/seq_probe/stackseq", "VI Scripting Stacked Sequence（脚本演示，无真实结构）"),
}


def find_bdhb(path):
    p = Path(path)
    if not p.is_absolute():
        p = GEN_DIR / p
    if p.is_dir():
        cands = sorted(p.glob("*BDHb.xml"))
        if not cands:
            return None
        return cands[0]
    return p if p.exists() else None


def inventory(path):
    """清点一个提取目录里的结构对象与内部元件。"""
    bd = find_bdhb(path)
    if bd is None:
        return {"ok": False, "err": "未找到 *BDHb.xml", "path": str(path)}
    try:
        root = ET.parse(str(bd)).getroot()
    except ET.ParseError as ex:
        return {"ok": False, "err": "XML 解析失败: %s" % ex, "path": str(bd)}
    structures = {}
    all_classes = Counter()
    for el in root.iter():
        cls = el.get("class")
        if not cls:
            continue
        all_classes[cls] += 1
        if cls in STRUCT_CLASSES:
            desc = Counter(c.get("class") for c in el.iter() if c is not el)
            structures.setdefault(cls, []).append({
                "uid": el.get("uid"),
                "direct_children": [c.get("class") for c in list(el)],
                "parts": {k: desc[k] for k in PARTS if desc.get(k)},
            })
    return {
        "ok": True,
        "bdhb": str(bd),
        "structures": structures,
        "parts_totals": {k: all_classes[k] for k in PARTS if all_classes.get(k)},
    }


def cmd_donors(args):
    print("结构 donor 登记：")
    for name, (rel, desc) in DONORS.items():
        p = find_bdhb(rel)
        mark = "OK " if p else "缺 "
        print("  [%s] %-14s %-52s %s" % (mark, name, rel, desc))
    return 0


def cmd_inventory(args):
    info = inventory(args.dir)
    if not info["ok"]:
        print("失败：%s（%s）" % (info.get("err"), info.get("path")))
        return 2
    print("BDHb: %s" % info["bdhb"])
    if not info["structures"]:
        print("（无已知结构对象）")
    for cls, items in info["structures"].items():
        print("  结构 %-13s（%s） x%d" % (cls, STRUCT_CLASSES.get(cls, "?"), len(items)))
        for it in items:
            parts = ", ".join("%s=%d" % (k, v) for k, v in sorted(it["parts"].items()))
            print("    uid=%-6s parts: %s" % (it["uid"], parts or "-"))
    parts_t = ", ".join("%s=%d" % (k, v) for k, v in sorted(info["parts_totals"].items()))
    print("  元件合计: %s" % (parts_t or "-"))
    return 0


def cmd_scan_all(args):
    result = {"version": 1, "donors": {}}
    ok_any = True
    for name, (rel, desc) in DONORS.items():
        info = inventory(rel)
        info["dir"] = rel
        info["desc"] = desc
        result["donors"][name] = info
        status = "OK" if info["ok"] else "MISS"
        n_struct = sum(len(v) for v in info.get("structures", {}).values()) if info["ok"] else 0
        print("  [%s] %-14s 结构对象 %d" % (status, name, n_struct))
        ok_any = ok_any and info["ok"]
    SCAN.mkdir(parents=True, exist_ok=True)
    out = SCAN / "structure_inventory.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("清点结果: %s" % out)
    return 0 if ok_any else 5


def main():
    ap = argparse.ArgumentParser(description="S0 结构工具箱")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("donors", help="列出 donor")
    p = sub.add_parser("inventory", help="清点单个 donor")
    p.add_argument("--dir", required=True)
    sub.add_parser("scan-all", help="全部 donor 清点")
    args = ap.parse_args()
    if args.cmd == "donors":
        return cmd_donors(args)
    if args.cmd == "inventory":
        return cmd_inventory(args)
    if args.cmd == "scan-all":
        return cmd_scan_all(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
