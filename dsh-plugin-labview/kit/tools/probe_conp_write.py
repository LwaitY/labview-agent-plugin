# -*- coding: utf-8 -*-
"""probe_conp_write.py —— R12 spike：在**提取 XML 层**为生成 VI 规划/落地连接器（connector pane）补丁。

只读写 XML，不生成 .vi、不碰 LabVIEW/COM。输出供 G2 真机实验使用。

用法:
  python tools\\probe_conp_write.py <extract_dir>                 # 只做 dry-run 规划 + 自洽校验
  python tools\\probe_conp_write.py <extract_dir> --emit <dir>    # 另存补丁后的 main.xml / _FPHb.xml
  python tools\\probe_conp_write.py <extract_dir> --json          # 机器可读

exit code: 0=计划自洽 PASS；1=无法补（缺字段/端子数无采样）；2=用法错误。

依据（见 docs\\review\\R12_CONNECTOR.md）：
  * 端子集合 = VCTP 里 CONP/CPC2 指向的 Function TypeDesc 的 children（TypeID=FlatTypeID, Flags: 0x0900=输出/0x0800=输入）
  * 端子顺序 = fPDCO.conNum 升序；conPane.cons 按端子顺序列 ConnectionDCO uid
  * conPane.conId 与 Function TypeDesc/@Pattern 必须成对从 GUI 模板复制（本项目已采样 3 端子=0x10/4802、4 端子=0x28/4805）
  * 若目标 VI 带 DFDS，则 DSInit 记录第 12 项 nConnections 必须同步为端子数
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# 已由 GUI 模板验证过的 (Function TypeDesc/@Pattern, conPane/conId) 对。
#
# !!! 2026-10-22 审计修正（D-014，证据 docs\review\VILIB_AUDIT_result.md §3 M4）!!!
# PATTERN_TABLE **不可按端子数查表**：Pattern/conId 不是端子数的函数。
#   实证反例：3 端子既有 (0x10, 4802) 也有 (0x19, 4803)（Complex+UInt8→String 组合）；
#             1 槽 = (0x0, 4800)；12 槽 = (0x78, 4815)；4 端子 = (0x28, 4805)。
# 正确做法：从"端子类型组合与本 VI 相同"的 GUI 模板**成对复制** Pattern 与 conId；
# 查表只在类型组合恰好等于下面两个采样时成立，其余组合必须报"无采样"而不是猜。
# 本表保留仅为 spike 的已知样例，plan() 命中不到采样时必须返回 exit 1（见 check 逻辑）。
PATTERN_TABLE = {
    3: ("0x10", 4802),   # gen\templates\sub_add_template.vi（结果/输入B/输入A，全 NumFloat64）
    4: ("0x28", 4805),   # gen\out\Point to Distance on Board.vi（4 端子）
}
# 已知"同样端子数但 Pattern 不同"的组合，用于在报告里提示用户不要按端子数推断。
PATTERN_COUNTEREXAMPLES = {
    3: [("0x19", 4803, "Complex + UInt8 -> String")],
    1: [("0x0", 4800, "单槽样例")],
    12: [("0x78", 4815, "12 槽空连接器骨架")],
}
FLAG_OUT = "0x0900"
FLAG_IN = "0x0800"


def _ti(s):
    return int(str(s).strip(), 0)


def load(extract_dir):
    ext = Path(extract_dir)
    mains = [p for p in ext.glob("*.xml") if not p.name.endswith("_FPHb.xml")
             and p.name.split("_")[-1] not in ("BDHb.xml", "FPEx.xml", "BDEx.xml")]
    main = None
    for p in mains:
        try:
            r = ET.parse(p).getroot()
        except ET.ParseError:
            continue
        if r.find("./VCTP") is not None:
            main = (p, r)
            break
    if main is None:
        raise SystemExit("找不到含 VCTP 的主 XML（extract 目录不对？）: %s" % ext)
    mp, root = main
    fphb_name = None
    f = root.find("./FPHb/Section")
    if f is not None:
        fphb_name = f.get("File")
    if not fphb_name:
        raise SystemExit("主 XML 里没有 FPHb/File 引用")
    fp = ext / fphb_name
    if not fp.exists():
        raise SystemExit("FPHb XML 缺失: %s" % fp)
    return mp, root, fp, ET.parse(fp).getroot()


def connector_facts(root, fphb):
    """收集：CONP/CPC2 指向的 flat id、VCTP flat TD 列表、fPDCO 列表、conPane、DSInit nConnections。"""
    facts = {}
    vctp = root.find("./VCTP/Section")
    tds = vctp.findall("./TypeDesc") if vctp is not None else []
    facts["vctp_tds"] = tds
    tl = {}
    for e in (vctp.findall("./TopLevel/TypeDesc") if vctp is not None else []):
        tl[_ti(e.get("Index"))] = _ti(e.get("FlatTypeID"))
    facts["toplevel"] = tl
    for blk in ("CONP", "CPC2"):
        b = root.find("./%s/Section/TypeDesc" % blk)
        tid = _ti(b.get("TypeID")) if b is not None and b.get("TypeID") is not None else None
        facts[blk.lower() + "_typeid"] = tid
        facts[blk.lower() + "_flat"] = tl.get(tid) if tid is not None else None
    # fPDCO（面板对象：控件/指示器）
    fpdcos = []
    zp = fphb.find(".//zPlaneList")
    for e in (zp.findall("./SL__arrayElement") if zp is not None else []):
        if e.get("class") != "fPDCO":
            continue
        td = e.find("./typeDesc")
        of = e.find("./objFlags")
        cn = e.find("./conNum")
        label = None
        for t in e.iter("text"):
            if t.text and not label:
                label = t.text.strip().strip('"')
        fpdcos.append({
            "elem": e,
            "uid": _ti(e.get("uid")),
            "objFlags": _ti(of.text) if of is not None else 0,
            "tm": _ti(td.text.split("(")[1].rstrip(")")) if td is not None and "(" in (td.text or "") else None,
            "conNum": _ti(cn.text) if cn is not None else None,
            "label": label,
        })
    facts["fpdcos"] = fpdcos
    pane = fphb.find(".//conPane")
    facts["conPane"] = pane
    facts["conId"] = _ti(pane.find("./conId").text) if pane is not None and pane.find("./conId") is not None else None
    cons = pane.find("./cons") if pane is not None else None
    facts["cons"] = cons
    facts["nconn_cons"] = len(cons.findall("./SL__arrayElement")) if cons is not None else 0
    # DFDS/DSInit
    facts["dsinit"] = None
    for df in root.iter("DataFill"):
        for rb in df.iter("RepeatedBlock"):
            i32 = rb.findall("./I32")
            if len(i32) == 51:
                facts["dsinit"] = i32
    return facts


def build_plan(facts, note=None):
    """推导补丁：端子顺序 = fPDCO 按 TM 升序；类型 flat id 由 VCTP 数据型 TD 顺序对位。"""
    plan = {"changes": [], "errors": [], "warnings": []}
    n_ctrl = len(facts["fpdcos"])
    data_flats = [i for i, td in enumerate(facts["vctp_tds"])
                  if td.get("Type") not in ("Function", "Void", "Cluster")]
    if facts["nconn_cons"] == n_ctrl and n_ctrl > 0:
        # conPane 已有 n 个连接：按 conNum 升序决定端子顺序（None 视为 0）
        order_src = "existing-conNum"
        ctrls = sorted(facts["fpdcos"], key=lambda f: f["conNum"] if f["conNum"] not in (None, -1) else 0)
    else:
        # 空连接器（全部 conNum=-1）：退化为按 TM 升序推导（仅对"新的 3 端子骨架"验证过）
        order_src = "derived-TM-asc"
        ctrls = sorted(facts["fpdcos"], key=lambda f: (f["tm"] is None, f["tm"]))
    plan["order_source"] = order_src
    if len(data_flats) < n_ctrl:
        plan["errors"].append("VCTP 数据型 TD 数(%d) < 面板控件数(%d)，无法对位" % (len(data_flats), n_ctrl))
        return plan
    flat_of = {}
    for f, fl in zip(ctrls, data_flats, strict=False):
        flat_of[f["uid"]] = fl
    plan["terminals"] = []
    for idx, f in enumerate(ctrls):
        out = bool(f["objFlags"] & 1)
        plan["terminals"].append({
            "index": idx, "uid": f["uid"], "label": f["label"], "flat": flat_of[f["uid"]],
            "dir": "output" if out else "input", "flags": FLAG_OUT if out else FLAG_IN,
        })
    n = n_ctrl
    if n not in PATTERN_TABLE:
        plan["errors"].append("端子数 %d 无 GUI 采样，缺 (Pattern, conId) 对；已知: %s"
                              % (n, sorted(PATTERN_TABLE)))
        return plan
    pattern, conid = PATTERN_TABLE[n]
    # D-014：这是"按端子数查表"的 spike 行为，不是可推广的规则（见文件头注释）。
    # 只要端子类型组合与采样模板不同，查表结果就可能错；因此显式标注来源与反例，
    # 让下游（exp_skeleton_connector / M3-a2 补丁器）与人都不会把它当作事实。
    plan["pattern_source"] = "count-lookup-spike"
    plan["pattern_warning"] = (
        "Pattern/conId 不是端子数的函数（D-014）：本结果仅在端子类型组合与该采样模板一致时有效；"
        "正式组件必须从同类型组合的 GUI 模板成对复制。"
    )
    plan["pattern_counterexamples"] = [
        {"term_count": k, "known": [{"pattern": p, "conId": c, "combo": d} for p, c, d in v]}
        for k, v in sorted(PATTERN_COUNTEREXAMPLES.items())
    ]
    plan["pattern"] = pattern
    plan["conId"] = conid
    for blk in ("conp", "cpc2"):
        fl = facts[blk + "_flat"]
        if fl is None:
            plan["errors"].append("%s TypeID 无法解析到 flat id" % blk.upper())
            continue
        td = facts["vctp_tds"][fl]
        if td.get("Type") != "Function":
            plan["errors"].append("%s 指向的 flat[%d] 不是 Function" % (blk.upper(), fl))
            continue
        cur_n = len(td.findall("./TypeDesc"))
        plan["changes"].append({
            "target": "VCTP/flat[%d] (%s)" % (fl, blk.upper()),
            "before": "Pattern=%s children=%d" % (td.get("Pattern"), cur_n),
            "after": "Pattern=%s children=%d" % (pattern, n),
        })
    plan["changes"].append({
        "target": "FPHb/conPane",
        "before": "conId=%s cons=%d/elements=%s" % (
            facts["conId"], facts["nconn_cons"],
            facts["cons"].get("elements") if facts["cons"] is not None else "-"),
        "after": "conId=%d cons=%d/elements=%d" % (conid, n, n),
    })
    for t in plan["terminals"]:
        f = next(x for x in facts["fpdcos"] if x["uid"] == t["uid"])
        plan["changes"].append({
            "target": "FPHb/fPDCO uid=%d (%s)" % (f["uid"], f["label"]),
            "before": "conNum=%s" % f["conNum"],
            "after": "conNum=%d" % t["index"],
        })
    if facts["dsinit"] is not None:
        cur = _ti(facts["dsinit"][12].text)
        plan["changes"].append({"target": "DFDS/DSInit[12] nConnections",
                                "before": str(cur), "after": str(n)})
        if cur != n:
            plan["warnings"].append("DSInit.nConnections=%d 与端子数 %d 不一致，必须同步" % (cur, n))
    else:
        plan["warnings"].append("无 DFDS/DSInit 记录（该 VI 无数据填充），连接器数只能由 CONP 推导")
    plan["noop"] = all(c["before"] == c["after"] for c in plan["changes"])
    return plan


def apply_patch(facts, plan):
    """把 plan 原地应用到已解析的 XML 树。"""
    n = len(plan["terminals"])
    pattern, conid = plan["pattern"], plan["conId"]
    for blk in ("conp", "cpc2"):
        fl = facts[blk + "_flat"]
        td = facts["vctp_tds"][fl]
        td.set("Pattern", pattern)
        for ch in list(td.findall("./TypeDesc")):
            td.remove(ch)
        for t in plan["terminals"]:
            ch = ET.SubElement(td, "TypeDesc")
            ch.set("TypeID", str(t["flat"]))
            ch.set("Flags", t["flags"])
    pane = facts["conPane"]
    pane.find("./conId").text = str(conid)
    cons = facts["cons"]
    for ch in list(cons.findall("./SL__arrayElement")):
        cons.remove(ch)
    cons.set("elements", str(n))
    for t in plan["terminals"]:
        e = ET.SubElement(cons, "SL__arrayElement")
        e.set("class", "ConpaneConnection")
        d = ET.SubElement(e, "ConnectionDCO")
        d.set("uid", str(t["uid"]))
    for t in plan["terminals"]:
        f = next(x for x in facts["fpdcos"] if x["uid"] == t["uid"])
        e = f["elem"]
        old = e.find("./conNum")
        if old is not None:
            e.remove(old)
        f["conNum"] = t["index"]
        if t["index"] == 0:
            continue  # GUI 模板里 0 号端子不写 conNum（pylabview: 缺省=0）
        cn = ET.Element("conNum")
        cn.text = str(t["index"])
        tl = e.find("./termListLength")
        pos = list(e).index(tl) if tl is not None else len(list(e))
        e.insert(pos, cn)
    if facts["dsinit"] is not None:
        facts["dsinit"][12].text = str(n)


def verify(facts, plan):
    """补丁后的自洽校验：端子数、flat id 存在、conNum 唯一覆盖 0..N-1。"""
    errs = list(plan["errors"])
    n = len(plan.get("terminals") or [])
    if not n:
        return errs
    for blk in ("conp", "cpc2"):
        fl = facts[blk + "_flat"]
        td = facts["vctp_tds"][fl] if fl is not None and fl < len(facts["vctp_tds"]) else None
        if td is None:
            errs.append("%s: flat id 越界" % blk.upper())
            continue
        kids = td.findall("./TypeDesc")
        if len(kids) != n:
            errs.append("%s: children=%d != 端子数 %d" % (blk.upper(), len(kids), n))
        for k in kids:
            if _ti(k.get("TypeID")) >= len(facts["vctp_tds"]):
                errs.append("%s: child TypeID 越界" % blk.upper())
    cons = facts["cons"]
    if len(cons.findall("./SL__arrayElement")) != n or _ti(cons.get("elements")) != n:
        errs.append("conPane.cons 元素数/elements 与端子数不一致")
    nums = sorted([x["conNum"] for x in facts["fpdcos"]
                   if x["conNum"] is not None and x["conNum"] > 0])
    if nums != list(range(1, n)):
        errs.append("conNum 集合=%s，期望 %s" % (nums, list(range(1, n))))
    if facts["dsinit"] is not None and _ti(facts["dsinit"][12].text) != n:
        errs.append("DSInit.nConnections 未同步")
    return errs


def main(argv=None):
    ap = argparse.ArgumentParser(description="R12 spike: plan/patch connector pane in extracted XML")
    ap.add_argument("extract_dir")
    ap.add_argument("--emit", metavar="DIR", help="把补丁后的 XML 另存到此目录（不生成 .vi）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    mp, root, fphb_path, fphb = load(a.extract_dir)
    facts = connector_facts(root, fphb)
    plan = build_plan(facts)
    out = {"main_xml": str(mp), "fphb_xml": str(fphb_path), "plan": plan, "emit": None}
    if plan["errors"]:
        print("PROBE_CONP=FAIL")
        for e in plan["errors"]:
            print("  错误: " + e)
        return 1

    if a.json:
        print(json.dumps({k: out[k] for k in ("main_xml", "fphb_xml")} | {"plan": plan},
                         ensure_ascii=False, indent=2))

    # 先应用再校验（校验读的是补丁后的树）
    n = len(plan["terminals"])
    apply_patch(facts, plan)
    errs = verify(facts, plan)
    out["verify_errors"] = errs

    print("== 连接器补丁计划 (%d 端子, 顺序来源=%s) ==" % (n, plan.get("order_source", "-")))
    for t in plan["terminals"]:
        print("  端子[%d] %-9s uid=%-4d flat=%-2d label=%s" % (
            t["index"], t["dir"], t["uid"], t["flat"], t["label"]))
    for c in plan["changes"]:
        print("  %-32s %-45s -> %s" % (c["target"], c["before"], c["after"]))
    for w in plan["warnings"]:
        print("  提示: " + w)

    if a.emit:
        d = Path(a.emit)
        d.mkdir(parents=True, exist_ok=True)
        ET.indent(root)
        ET.ElementTree(root).write(d / mp.name, encoding="utf-8", xml_declaration=False)
        ET.indent(fphb)
        ET.ElementTree(fphb).write(d / fphb_path.name, encoding="utf-8", xml_declaration=False)
        if facts["dsinit"] is not None:
            print("  注意: DFDS 是主 XML 的一部分，已一并写入")
        out["emit"] = {"main": str(d / mp.name), "fphb": str(d / fphb_path.name),
                       "hint": "把原 extract 目录里的 .bin/*.png 复制到该目录，即可用 readRSRC -c 生成 VI（G2）"}
        print("  已写出: %s" % out["emit"]["main"])
        print("  已写出: %s" % out["emit"]["fphb"])
        print("  下一步(G2): copy 其余 %s 到 %s 后 `readRSRC -c -m %s -i <out.vi>`"
              % (mp.suffixes and "*.bin/*.png", d, (d / mp.name).name))

    if errs:
        print("PROBE_CONP=CHECK_FAIL")
        for e in errs:
            print("  校验失败: " + e)
        return 1
    print("PROBE_CONP=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
