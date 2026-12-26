#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""嵌套模板核对（nest_check）

提取一个 VI，输出：
  - 前面板控件名 -> fPDCO uid / 框图 fPTerm uid
  - 所有结构的层级（For / Case / While ...）、端子、隧道、帧、帧内节点/信号
  - 未接线端子清单
结果写入 gen/verify/<tag>_nest_check.json，并打印可读摘要。

用法:
  python nest_check.py --vi <模板.vi> [--tag nested_for_case_template]
"""
import argparse
import json
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from fixtext import decode_lv  # noqa: E402

STRUCTS = {"forLoop", "whileLoop", "select", "timedLoop", "event", "disable",
           "mba", "seq", "flatSeq", "class", "inPlace"}


def uid_of(e):
    v = e.get("uid")
    return int(v) if v is not None and v.isdigit() else v


def brief(e):
    cls = e.get("class")
    return ("%s#%s" % (cls, e.get("uid"))) if cls else ("uid#%s" % e.get("uid"))


def text_of(e):
    t = e.find(".//text")
    if t is None or not t.text:
        return None
    raw = t.text.strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    return decode_lv(raw)


def extract(vi, tag):
    vi = Path(vi).resolve()
    work = GEN_DIR / "extract" / tag
    if work.exists():
        for p in work.iterdir():
            if p.is_file():
                p.unlink()
    work.mkdir(parents=True, exist_ok=True)
    main = work / (tag + ".xml")
    rc, log = run_pylabview(["-i", str(vi), "-x", "-m", str(main), "-v"],
                            GEN_DIR / "verify" / ("%s_extract.log" % tag))
    if not main.exists():
        raise RuntimeError("提取失败 rc=%d，日志: %s" % (rc, GEN_DIR / "verify" / ("%s_extract.log" % tag)))
    return work, main


def fp_controls(work):
    cands = sorted(work.glob("*FPHb.xml"))
    if not cands:
        return {}, {}
    doc = ET.parse(str(cands[0])).getroot()
    names, types = {}, {}
    for e in doc.iter():
        if e.tag == "SL__arrayElement" and e.get("class") == "fPDCO":
            u = uid_of(e)
            names[u] = text_of(e)
            td = e.find(".//typeDesc")
            types[u] = td.text if td is not None else None
    return names, types


def fp_terms(work, names):
    cands = sorted(work.glob("*BDHb.xml"))
    doc = ET.parse(str(cands[0])).getroot()
    out = {}
    for e in doc.iter():
        if e.tag == "SL__arrayElement" and e.get("class") in ("fPTerm", "term"):
            dco = e.find("dco")
            if dco is None:
                continue
            fp_uid = uid_of(dco)
            if fp_uid in names:
                td = dco.findtext("typeDesc")
                out[uid_of(e)] = {"name": names[fp_uid], "fp_uid": fp_uid, "type": td}
    return out


def frame_label(diag):
    zl = diag.find("zPlaneList")
    if zl is None:
        return None
    for e in list(zl):
        if e.get("class") == "label":
            t = text_of(e)
            if t:
                return t
    return None


def struct_info(e):
    info = {
        "class": e.get("class"),
        "uid": uid_of(e),
        "terms": [],
        "tunnels": [],
        "sr": [],
        "loop_index": None,
        "loop_limit": None,
        "frames": [],
    }
    for c in list(e):
        if c.tag == "termList":
            for t in list(c):
                if t.tag != "SL__arrayElement":
                    continue
                dco = t.find("dco")
                info["terms"].append({
                    "uid": uid_of(t),
                    "type": dco.findtext("typeDesc") if dco is not None else None,
                    "dco_class": dco.get("class") if dco is not None else None,
                    "dco_uid": uid_of(dco) if dco is not None else None,
                    "index": (dco.findtext("parmIndex") or dco.findtext("paramIdx"))
                    if dco is not None else None,
                })
        elif c.tag == "tunnelList":
            info["tunnels"] = [uid_of(x) for x in list(c) if x.tag == "SL__arrayElement"]
        elif c.tag == "srDCOList":
            info["sr"] = [uid_of(x) for x in list(c) if x.tag == "SL__arrayElement"]
        elif c.tag == "loopIndexDCO":
            info["loop_index"] = uid_of(c)
        elif c.tag == "loopLimitDCO":
            info["loop_limit"] = uid_of(c)
        elif c.tag == "diagramList":
            for d in list(c):
                if d.tag != "SL__arrayElement":
                    continue
                zl = d.find("zPlaneList")
                nl = d.find("nodeList")
                sl = d.find("signalList")
                sigs = []
                if sl is not None:
                    for s in list(sl):
                        if s.tag != "SL__arrayElement":
                            continue
                        sigs.append({
                            "uid": uid_of(s),
                            "terms": [uid_of(x) for x in
                                      s.findall("./termList/SL__arrayElement")],
                        })
                info["frames"].append({
                    "uid": uid_of(d),
                    "label": frame_label(d),
                    "zPlane": [brief(x) for x in list(zl)] if zl is not None else [],
                    "nodes": [brief(x) for x in list(nl)] if nl is not None else [],
                    "signals": sigs,
                })
    return info


def collect(struct, path, out):
    info = struct_info(struct)
    info["path"] = path
    out.append(info)
    for fr in info["frames"]:
        for x in fr["zPlane"] + fr["nodes"]:
            pass
    diags = {}
    dl = struct.find("diagramList")
    if dl is not None:
        for d in list(dl):
            if d.tag == "SL__arrayElement":
                diags[uid_of(d)] = d
    for fr in info["frames"]:
        d = diags.get(fr["uid"])
        if d is None:
            continue
        for e in d.iter():
            if e.tag == "SL__arrayElement" and e.get("class") in STRUCTS:
                collect(e, path + "/" + brief(e), out)


def scan(work):
    bd = sorted(work.glob("*BDHb.xml"))[0]
    doc = ET.parse(str(bd)).getroot()
    top = doc.find("./root")
    if top is None:
        top = doc
    structs = []
    for tag in ("zPlaneList", "nodeList"):
        lst = top.find("./" + tag)
        if lst is None:
            continue
        for e in list(lst):
            if e.tag == "SL__arrayElement" and e.get("class") in STRUCTS:
                collect(e, brief(e), structs)

    all_terms, wired = set(), set()
    for e in top.iter():
        if e.tag == "SL__arrayElement" and e.get("class") in ("term", "fPTerm"):
            all_terms.add(uid_of(e))
        if e.tag == "SL__arrayElement" and e.get("class") == "signal":
            for x in e.findall("./termList/SL__arrayElement"):
                wired.add(uid_of(x))
    for s in structs:
        for fr in s["frames"]:
            for sig in fr["signals"]:
                wired.update(sig["terms"])
    return structs, sorted(all_terms - wired)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vi", required=True)
    ap.add_argument("--tag", default="nested_for_case_template")
    ap.add_argument("--no-extract", action="store_true")
    args = ap.parse_args()

    vi = Path(args.vi)
    if not vi.exists():
        print("FAIL: 模板不存在: %s" % vi)
        return 2
    work = GEN_DIR / "extract" / args.tag
    if not args.no_extract:
        work, _ = extract(vi, args.tag)

    names, types = fp_controls(work)
    terms = fp_terms(work, names)
    structs, unwired = scan(work)

    report = {
        "vi": str(vi),
        "extract": str(work),
        "fp_controls": {str(k): {"name": v, "type": types.get(k)} for k, v in names.items()},
        "fp_terms": {str(k): v for k, v in terms.items()},
        "structs": structs,
        "unwired_terms": unwired,
    }
    out = GEN_DIR / "verify" / ("%s_nest_check.json" % args.tag)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    print("VI: %s" % vi)
    print("FP 控件: %s" % ", ".join("%s(%s)" % (v["name"], k) for k, v in
                                  report["fp_controls"].items()))
    print("FP 端子在框图: %s" % ", ".join("%s=%s" % (v["name"], k) for k, v in terms.items()))
    for s in structs:
        print("结构 %-10s uid=%-5s path=%s" % (s["class"], s["uid"], s["path"]))
        if s["terms"]:
            print("  terms: %s" % ", ".join("%s:%s%s" % (
                t["uid"], t["type"], ("/%s" % t["index"]) if t["index"] else "") for t in s["terms"]))
        if s["tunnels"]:
            print("  tunnels: %s" % s["tunnels"])
        if s["sr"]:
            print("  shift-register dco: %s" % s["sr"])
        if s["loop_index"] is not None:
            print("  loop index dco: %s" % s["loop_index"])
        for fr in s["frames"]:
            print("    frame %s(%s) zPlane=%s nodes=%s" % (
                fr["uid"], fr["label"], fr["zPlane"], fr["nodes"]))
            for sig in fr["signals"]:
                print("      sig %s: %s" % (sig["uid"], sig["terms"]))
    print("未接线端子: %s" % (unwired if unwired else "无"))
    print("报告: %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
