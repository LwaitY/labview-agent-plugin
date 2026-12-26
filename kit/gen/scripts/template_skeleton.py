#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 GUI 真做的模板 VI 提取目录，转成 prim_gen 可用的「真骨架」。

## 为什么需要这个

骨架 `gen/extract/skeleton` 的前面板连接器是 **12 槽全 Void** 的空盘子
（FPHb `cons elements=12`，12 个子项全部 `TypeID=0` 指向 Void 行）。
想让它变成 3 端子数值连接器，必须同时改主 XML 的 `Pattern`/子项 TypeID 与
FPHb 的 `cons`/`ConpaneConnection`；实测在 LabVIEW 25.1 上这条路打不通：

| 变体 | FPHb | 主 XML | 真机 |
|---|---|---|---|
| 骨架原样 | 12 槽/0 子项 | 原样 | LOAD_OK |
| E2 全移植 | 3 槽/3 子项 | 已补丁 | 5502 |
| E4a | 12 槽/3 子项 | 已补丁 | 5502 |
| E4b | 3 槽/0 子项 | 已补丁 | 5502 |
| E5 | 12 槽/0 子项（=原件） | 已补丁 | 5502 |
| E10 | 3 槽/3 子项 | 原件 | 5542 |

（`pylabview` 对 E2 的连接器枚举是「3 个 NumFloat64、flags 0x900/0x800/0x800」，
结构自洽却仍 5502 —— 说明校验的是 LabVIEW 侧的语义一致性，不是 XML 结构。）

## 改用真骨架

模板 VI 是**在 GUI 里做的**，它的 FPHb + 主 XML 连接器天生自洽，
所以不做任何连接器移植，只把它的接线清空当骨架用：

    prepare(donor)  →  skl 目录 + term_uids
    prim_gen.build(name, netlist, skeleton=skl, fp_terms=names→term_uids)

实测结果（`gen/tmp/m3a1/e3a`）：4168 B，`LOAD_OK`，3 + 5 = **8.0**。

## 两个必须一起做的配套动作

1. **改名要连主 XML 内部引用一起改**：主 XML 里写死了兄弟文件名
   （`<donor>_LVSR_Field90.bin` 等），只改文件名会让 readRSRC 抛
   `FileNotFoundError`。
2. **连线端点必须换**：`prim_gen.FP_TERMS` 默认是骨架的 62/89/203，
   模板的 fPTerm uid 是别的值（本模板 74/126/166）。不换就会让 signal
   指向不存在的端子 —— 表现是 LabVIEW **进程直接崩**（0x800706BE
   RPC_S_CALL_FAILED），不是报错码。所以 `prepare()` 一定把 term_uids
   从 BDHb 里读出来，交给 build 当 fp_terms。
"""
import argparse
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import prim_gen  # noqa: E402
import skeleton_build_spike as spk  # noqa: E402

STEM = "skl"
ROOT = Path(__file__).resolve().parents[2]


def _fpt_uids(bdh_path):
    """按文档顺序取 BDHb 里所有 fPTerm 的 uid（= 前面板控件建库顺序）。"""
    root = ET.parse(bdh_path).getroot()
    out = []
    for el in root.iter():
        if el.tag == "SL__arrayElement" and el.get("class") == "fPTerm":
            uid = el.get("uid")
            if uid and int(uid) not in out:
                out.append(int(uid))
    return out


def prepare(donor_dir, dest, names=("IN_A", "IN_B", "RESULT")):
    """把 donor 提取目录复制成 prim_gen 骨架（改名 + 改引用 + BDHb 归零）。

    返回 {"skeleton": Path, "term_uids": [uid...], "renamed": n,
          "fp_terms": {名称: uid}, "fp_terms_json": Path}
    term_uids 与 donor 前面板控件的创建顺序一致（模板 = 输入A/输入B/结果）。
    names 按同一顺序对齐；落盘的 dest/fp_terms.json 供 batch_run / flow_gen --fp 直接复用。
    """
    donor_dir = Path(donor_dir)
    dest = Path(dest)
    mains = [p for p in donor_dir.glob("*.xml")
             if not p.name.endswith(("_BDHb.xml", "_FPHb.xml"))]
    if len(mains) != 1:
        raise SystemExit("donor 目录里应恰好有一个主 XML，实际: %s" % [p.name for p in mains])
    stem = mains[0].stem

    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for f in donor_dir.iterdir():
        if f.is_dir() or f.suffix == ".vi":
            continue
        rest = f.name[len(stem):] if f.name.startswith(stem) else f.suffix
        new = (STEM + ".xml") if rest == ".xml" else (STEM + rest)
        shutil.copy2(f, dest / new)

    main_xml = dest / (STEM + ".xml")
    text = main_xml.read_text(encoding="utf-8")
    renamed = text.count(stem)
    main_xml.write_text(text.replace(stem, STEM), encoding="utf-8", newline="\n")

    bdh = dest / (STEM + "_BDHb.xml")
    new_text, info = spk.zero_wire_bdhb(bdh.read_text(encoding="utf-8"))
    bdh.write_text(new_text, encoding="utf-8", newline="\n")

    term_uids = _fpt_uids(bdh)
    fp_terms = dict(zip(names, term_uids))
    fp_json = dest / "fp_terms.json"
    fp_json.write_text(json.dumps(fp_terms, ensure_ascii=False, indent=1),
                       encoding="utf-8", newline="\n")
    return {"skeleton": dest, "term_uids": term_uids, "renamed": renamed,
            "donor_stem": stem, "fpt_from_spike": info["fpt_uids"],
            "fp_terms": fp_terms, "fp_terms_json": fp_json}


def build(name, netlist, donor_dir, dest, names=("IN_A", "IN_B", "RESULT"),
          out_root=None, normalize=True):
    """真骨架构建：返回 (ok, vi_path, out_dir, prep_info)。

    prepare() 会把 {端子名: uid} 落成 dest/fp_terms.json，与
    batch_run.py:180 / flow_gen.py --fp / skeleton_gen.py:271 的既有约定一致，
    因此生成的骨架可以直接被这三条路径复用，不必再手工拼 fp_terms。
    """
    prep = prepare(donor_dir, dest, names)
    uids = prep["term_uids"]
    if len(uids) < len(names):
        raise SystemExit("模板端子数 %d < 需要的 %d" % (len(uids), len(names)))
    fp_terms = prep["fp_terms"]
    ok, vi, out = prim_gen.build(name, netlist, rebuild=True, normalize=normalize,
                                 skeleton=str(prep["skeleton"]), fp_terms=fp_terms,
                                 out_root=out_root)
    return ok, vi, out, prep


def main():
    ap = argparse.ArgumentParser(description="GUI 模板 VI → prim_gen 真骨架")
    ap.add_argument("--donor", default="gen/extract/sub_add_template")
    ap.add_argument("--dest", default="gen/tmp/skl3")
    a = ap.parse_args()
    donor = Path(a.donor) if Path(a.donor).is_absolute() else ROOT / a.donor
    dest = Path(a.dest) if Path(a.dest).is_absolute() else ROOT / a.dest
    info = prepare(donor, dest)
    print("骨架:", info["skeleton"])
    print("改名引用:", info["renamed"], "处")
    print("term_uids:", info["term_uids"])


if __name__ == "__main__":
    main()
