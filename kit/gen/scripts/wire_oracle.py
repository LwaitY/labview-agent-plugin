#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wireTable oracle：受控几何样本生成器
生成 -> LabVIEW 保存（重算路径）-> 提取 -> 收集 (几何, wiretable) 数据集

用法: python wire_oracle.py [--only prefix] [--out scan/wire/oracle_dataset.json]
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prim_gen as pg  # noqa: E402
from diff_regress import run_pylabview  # noqa: E402

GEN = Path(__file__).resolve().parent.parent
WIRE = GEN / "scan" / "wire"
from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
SAVE_VBS = Path(__file__).resolve().parent / "save_vi.vbs"


def net_one_wire(name, px, py, wire):
    if wire == "fp_fp":
        return {"name": name, "prims": [],
                "wires": [["IN_A", "RESULT"]]}
    prims = [{"id": "p0", "key": "1050_103", "position": [px, py]}]
    if wire == "A_in1":
        wires = [["IN_A", "p0.in1"]]
    elif wire == "B_in1":
        wires = [["IN_B", "p0.in1"]]
    elif wire == "B_in2":
        wires = [["IN_B", "p0.in2"]]
    elif wire == "out_res":
        wires = [["p0.out1", "RESULT"]]
    elif wire == "A_in2":
        wires = [["IN_A", "p0.in2"]]
    else:
        raise ValueError(wire)
    return {"name": name, "prims": prims, "wires": wires}


def build_cases():
    cases = []
    # 水平：输入A(62) -> in1，py=430 固定，px 变化（步长 25 找规律）
    for px in [290, 300, 325, 350, 400, 450, 500, 525, 550, 575, 600, 650]:
        cases.append(("h_%d" % px, px, 430, "A_in1"))
    # 垂直：px=460 固定，py 变化
    for py in [330, 380, 430, 480, 530, 580, 630]:
        cases.append(("v_%d" % py, 460, py, "A_in1"))
    # 近垂直（px=291 => in1 x ≈ 306 与 62 同列）
    for py in [330, 430, 530, 630]:
        cases.append(("p_%d" % py, 291, py, "A_in1"))
    # 对角线
    for px, py in [(300, 330), (500, 330), (300, 560), (500, 560), (560, 630)]:
        cases.append(("d_%d_%d" % (px, py), px, py, "A_in1"))
    # 输出 -> 结果指示器
    for px, py in [(300, 430), (400, 430), (500, 430), (400, 560), (500, 560), (300, 330), (560, 650)]:
        cases.append(("o_%d_%d" % (px, py), px, py, "out_res"))
    # 输入B -> in2
    for px, py in [(300, 430), (400, 430), (500, 430), (400, 560), (300, 330), (560, 650)]:
        cases.append(("b_%d_%d" % (px, py), px, py, "B_in2"))
    # 输入A -> in2
    for px, py in [(300, 430), (400, 430), (500, 430), (400, 560)]:
        cases.append(("a2_%d_%d" % (px, py), px, py, "A_in2"))
    # FP 直连（输入A -> 结果）
    cases.append(("fp_0", 0, 0, "fp_fp"))
    return cases


def parse_one_signal(bdh):
    root = ET.parse(bdh).getroot()
    parents = {c: p for p in root.iter() for c in p}
    uid_el = {}
    for e in root.iter():
        u = e.get("uid")
        if u is not None:
            uid_el.setdefault(u, e)
    sigs = [e for e in root.iter() if e.get("class") == "signal"]
    out = []
    for s in sigs:
        tl = s.find("termList")
        eps = []
        for c in tl:
            uid = c.get("uid")
            el = uid_el.get(uid)
            info = {"uid": uid}
            cur = el
            while cur is not None:
                if cur.get("class") and cur.find("bounds") is not None:
                    info["container"] = cur.get("class")
                    info["bounds"] = cur.find("bounds").text
                    break
                cur = parents.get(cur)
            if el is not None and el.find("bounds") is not None:
                info["self_bounds"] = el.find("bounds").text
            dco = el.find("dco") if el is not None else None
            if dco is not None:
                tb = dco.find("termBounds")
                if tb is not None:
                    info["term_bounds"] = tb.text
                else:
                    ref = uid_el.get(dco.get("uid") or "")
                    if ref is not None and ref.find("termBounds") is not None:
                        info["term_bounds"] = ref.find("termBounds").text
            eps.append(info)
        out.append({"sig": s.get("uid"), "table": (s.findtext("compressedWireTable") or "").upper(),
                    "endpoints": eps})
    return out


def build_cases_fine():
    cases = []
    # 细扫 v 系列（px=460，找 A 异常邻域）
    for py in range(490, 581, 10):
        cases.append(("f%d" % py, 460, py, "A_in1"))
    # B 源水平（无障碍）：B(89) -> in1
    for px in range(420, 621, 25):
        cases.append(("g%d" % px, px, 430, "B_in1"))
    # B 源垂直：B(89) -> in1, px=460
    for py in range(400, 651, 50):
        cases.append(("q%d" % py, 460, py, "B_in1"))
    # B 源 -> out->? 由 out 到结果
    cases.append(("r1", 300, 430, "B_in1"))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--set", default="base", choices=["base", "fine"])
    ap.add_argument("--out", default=str(WIRE / "oracle_dataset.json"))
    args = ap.parse_args()

    cases = build_cases() if args.set == "base" else build_cases_fine()
    cases = [c for c in cases if not args.only or c[0].startswith(args.only)]
    (WIRE / "logs").mkdir(parents=True, exist_ok=True)
    data = []
    for name, px, py, wire in cases:
        tag = "or_%s" % name
        net = net_one_wire(tag, px, py, wire)
        print("== %s (%d,%d,%s)" % (tag, px, py, wire), flush=True)
        ok, vi, _ = pg.build(tag, net, rebuild=True)
        if not ok:
            print("  生成失败")
            continue
        r = subprocess.run([CSCRIPT, "//Nologo", str(SAVE_VBS), str(vi)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        if "SAVED" not in ((r.stdout or "") + (r.stderr or "")):
            print("  保存失败: %s" % ((r.stdout or "")[-200:]))
            continue
        exdir = WIRE / "oracle_extract" / tag
        if exdir.exists():
            shutil.rmtree(exdir)
        exdir.mkdir(parents=True)
        rc, _ = run_pylabview(["-i", str(vi), "-x", "-m", str(exdir / "main.xml")],
                              WIRE / "logs" / ("%s_extract.log" % tag))
        bdh = exdir / "main_BDHB.xml"
        if not bdh.exists():
            bdh = exdir / "main_BDHb.xml"
        if not bdh.exists():
            print("  提取失败")
            continue
        sigs = parse_one_signal(bdh)
        entry = {"case": tag, "kind": wire, "px": px, "py": py,
                 "sigs": sigs}
        if sigs:
            entry["table"] = sigs[0]["table"]
            print("  table=%s" % sigs[0]["table"])
        data.append(entry)
        shutil.rmtree(exdir, ignore_errors=True)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("样本: %d -> %s" % (len(data), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
