#!/usr/bin/env python3
"""骨架法 N 端子可调用 VI spike（离线，无 COM，不启动 LabVIEW）。

问题（task-36 Q2/Q3）：借一个"已有连接器"的 VI 当骨架、只把 BD 重写成零连线，
新 VI 的连接器/端子数是否保持？连接器空的 `gen/extract/skeleton` 能否移植别人的连接器？

两条策略：
  * `copy_skeleton`（默认，已验证）：把 donor .vi 回提取成骨架 → BDHb 归零
    （nodeList 只留根 sRN、zPlane 只留其 fPTerm、signalList 清空）→ `prim_gen.build` 空网表重建。
  * `port_connector`（诊断）：拿仓库骨架提取目录，把 donor 的 conPane/cons 搬过来
    （ConnectionDCO 按 conNum 映射到骨架自己的 fPDCO），再零连线重建 —— 用来证明
    "只搬 conPane 不够，VCTP 连接器类型不可原地改写"。

产物只写 `gen/tmp/spike/**`（`--apply` 时），否则用临时目录并清理。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
GEN_SCRIPTS = ROOT / "gen" / "scripts"
for _p in (TOOLS_DIR, GEN_SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import prim_gen  # noqa: E402
import vi_ir  # noqa: E402

PYTHON = sys.executable
READRSRC = ROOT / "lib" / "pylabview" / "pylabview" / "readRSRC.py"
SPIKE_ROOT = ROOT / "gen" / "tmp" / "spike"
PYLABVIEW_DIR = ROOT / "lib" / "pylabview"
RE_CONPANE = re.compile(r"(?P<indent>[ \t]*)<conPane class=\"conPane\".*?</conPane>", re.S)


class SpikeError(RuntimeError):
    """spike 前置条件/构建失败。"""


def _extract(vi_path: Path, dest: Path) -> Path:
    """回提取 .vi 到 dest（主 XML 必须直接叫 skl.xml：readRSRC 用 -m 的 basename 命名兄弟文件）。"""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PYLABVIEW_DIR)
    proc = subprocess.run(
        [PYTHON, "-X", "utf8", str(READRSRC), "-i", str(vi_path), "-m", str(dest / "skl.xml"), "-x"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=str(ROOT), timeout=300, check=False,
    )
    if proc.returncode != 0 or not (dest / "skl.xml").exists():
        tail = (proc.stderr or proc.stdout or "")[-500:]
        raise SpikeError(f"回提取失败 rc={proc.returncode}: {tail}")
    return dest


def zero_wire_bdhb(text: str) -> tuple[str, dict]:
    """把 BDHb 改写成"只有前面板端子、零连线"的形态（保留根 sRN）。"""
    root = ET.fromstring(text)
    diag = root.find("root")
    if diag is None:
        raise SpikeError("BDHb 缺少 <root class=\"diag\">")
    node_list = diag.find("nodeList")
    if node_list is None:
        raise SpikeError("BDHb 缺少 nodeList")
    srn = next((c for c in node_list if c.get("class") == "sRN"), None)
    if srn is None:
        raise SpikeError("BDHb nodeList 里没有 sRN 根节点")
    term_list = srn.find("termList")
    fpt_uids: list[int] = []
    if term_list is not None:
        for child in term_list:
            if child.get("class") == "fPTerm" and child.get("uid"):
                fpt_uids.append(int(child.get("uid")))
    idx = list(diag).index(node_list)
    diag.remove(node_list)
    new_node_list = ET.Element("nodeList", {"elements": "1"})
    new_node_list.append(srn)
    diag.insert(idx, new_node_list)

    zplane = diag.find("zPlaneList")
    if zplane is None:
        raise SpikeError("BDHb 缺少 zPlaneList")
    for child in list(zplane):
        zplane.remove(child)
    zplane.set("elements", str(len(fpt_uids)))
    for uid in fpt_uids:
        ET.SubElement(zplane, "SL__arrayElement", {"uid": str(uid)})

    signals = diag.find("signalList")
    signals_before = 0
    if signals is not None:
        try:
            signals_before = int(signals.get("elements", "0"))
        except ValueError:
            signals_before = 0
        for child in list(signals):
            signals.remove(child)
        # text 残留缩进会让 ET 输出 open/close 两行，prim_gen 的行级手术只认单行自闭合元素
        signals.text = None
        signals.set("elements", "0")
    ET.indent(root, space="  ")
    new_text = ET.tostring(root, encoding="unicode") + "\n"
    return new_text, {"fpt_uids": fpt_uids, "signals_before": signals_before}


def connector_of(ir: dict) -> dict:
    return ir.get("connector") or {}


def compare_connectors(base: dict, got: dict) -> list[str]:
    """对比连接器形状；返回差异列表（空 = 保持）。"""
    problems: list[str] = []
    if base.get("terminal_count") != got.get("terminal_count"):
        problems.append(f"端子数 {base.get('terminal_count')} -> {got.get('terminal_count')}")
    if base.get("pattern") != got.get("pattern"):
        problems.append(f"pattern {base.get('pattern')} -> {got.get('pattern')}")
    if base.get("con_id") != got.get("con_id"):
        problems.append(f"conId {base.get('con_id')} -> {got.get('con_id')}")
    base_terms = base.get("terminals") or []
    got_terms = got.get("terminals") or []
    if len(base_terms) == len(got_terms):
        for b, g in zip(base_terms, got_terms, strict=True):
            if b.get("direction") != g.get("direction"):
                problems.append(f"slot {b.get('index')} 方向 {b.get('direction')} -> {g.get('direction')}")
            if b.get("type") != g.get("type"):
                problems.append(f"slot {b.get('index')} 类型 {b.get('type')} -> {g.get('type')}")
    else:
        problems.append("端子槽位数量不同，无法逐项比对")
    return problems


def _prepare_out_dirs(out_root: Path) -> None:
    """prim_gen.build 只建 extract/<name>，不会建 out/，所以由调用方保证。"""
    (out_root / "out").mkdir(parents=True, exist_ok=True)


def build_zero_wire(donor: Path, name: str, workdir: Path, *, strategy: str = "copy_skeleton",
                    skeleton_dir: Path | None = None) -> dict:
    """借骨架重建一个零连线 VI；返回结果 dict（ok / 差异 / 产物路径）。"""
    workdir = Path(workdir)
    base_ir = vi_ir.analyze(donor)
    base = connector_of(base_ir)
    if not base.get("terminals"):
        raise SpikeError(f"donor 连接器没有端子: {donor}")
    if strategy == "copy_skeleton":
        skl = _extract(donor, workdir / "skl")
        bdhb = skl / "skl_BDHb.xml"
        new_text, info = zero_wire_bdhb(bdhb.read_text(encoding="utf-8"))
        bdhb.write_text(new_text, encoding="utf-8", newline="\n")
    elif strategy == "port_connector":
        if skeleton_dir is None:
            raise SpikeError("port_connector 需要 skeleton_dir（含 skl.xml 的提取目录）")
        skl = workdir / "skl"
        if skl.exists():
            shutil.rmtree(skl)
        shutil.copytree(skeleton_dir, skl)
        info = port_connector(donor, skl)
        bdhb = skl / "skl_BDHb.xml"
        if bdhb.exists():
            new_text, zero_info = zero_wire_bdhb(bdhb.read_text(encoding="utf-8"))
            bdhb.write_text(new_text, encoding="utf-8", newline="\n")
            info.update(zero_info)
    else:
        raise SpikeError(f"未知策略: {strategy}")

    out_root = workdir / "out"
    shutil.rmtree(out_root, ignore_errors=True)
    _prepare_out_dirs(out_root)
    ok, out_vi, out_dir = prim_gen.build(name, {"prims": [], "wires": []}, rebuild=True,
                                         normalize=False, skeleton=skl, out_root=out_root)
    result = {
        "name": name,
        "donor": str(donor),
        "strategy": strategy,
        "ok": bool(ok),
        "extract_dir": str(out_dir) if out_dir else None,
        "vi": str(out_vi) if out_vi else None,
        "base": {"terminal_count": base.get("terminal_count"), "pattern": base.get("pattern"),
                 "con_id": base.get("con_id")},
        "zero_wire": {k: v for k, v in info.items() if k in ("fpt_uids", "signals_before")},
        "problems": [],
    }
    if out_vi is None:
        result["problems"] = ["prim_gen.build 失败（见 gen/verify/<name>_rebuild.log）"]
        return result
    got = connector_of(vi_ir.analyze(out_vi))
    result["got"] = {"terminal_count": got.get("terminal_count"), "pattern": got.get("pattern"),
                     "con_id": got.get("con_id")}
    result["problems"] = compare_connectors(base, got)
    result["ok"] = bool(ok) and not result["problems"]
    return result


def port_connector(donor: Path, skeleton_dir: Path) -> dict:
    """把 donor 的 conPane/cons 搬到骨架 FPHb（按 conNum 映射 ConnectionDCO）——诊断用。"""
    skl_fphb = next(iter(sorted(skeleton_dir.glob("*_FPHb.xml"))), None)
    if skl_fphb is None:
        raise SpikeError("骨架目录缺少 *_FPHb.xml")
    donor_dir = _new_workdir("port")
    try:
        _extract(donor, donor_dir)
        donor_fphb = next(iter(sorted(donor_dir.glob("*_FPHb.xml"))), None)
        if donor_fphb is None:
            raise SpikeError("donor 提取目录缺少 *_FPHb.xml")
        donor_text = donor_fphb.read_text(encoding="utf-8")
        skl_text = skl_fphb.read_text(encoding="utf-8")
        donor_m = RE_CONPANE.search(donor_text)
        if donor_m is None:
            raise SpikeError("donor FPHb 里没有 <conPane>（连接器为空）")
        donor_block = donor_m.group(0)
        skl_fphb_ir = vi_ir.FpHbXml(skl_text)
        by_con_num = {obj.get("con_num"): uid
                      for uid, obj in skl_fphb_ir.fp_objects().items()
                      if obj.get("con_num") is not None}
        if not by_con_num:
            raise SpikeError("骨架 FPHb 没有带 conNum 的 fPDCO，无法映射端子")
        mapping: dict[int, int] = {}
        for uid_str in re.findall(r"<ConnectionDCO uid=\"(\d+)\"", donor_block):
            donor_uid = int(uid_str)
            obj = vi_ir.FpHbXml(donor_text).fp_objects().get(donor_uid) or {}
            con_num = obj.get("con_num")
            if con_num is None or con_num not in by_con_num:
                raise SpikeError(f"donor 端子 uid={donor_uid} 的 conNum={con_num} 在骨架里没有对应 fPDCO")
            mapping[donor_uid] = by_con_num[con_num]
        block = donor_block
        for old, new in mapping.items():
            block = block.replace(f'<ConnectionDCO uid="{old}"', f'<ConnectionDCO uid="{new}"')
        block = block.replace(donor_m.group("indent") + "<conPane", donor_m.group("indent") + "<conPane")
        new_text, n = re.subn(RE_CONPANE, lambda _m: block, skl_text, count=1)
        if n != 1:
            raise SpikeError("骨架 FPHb 里没有可替换的 <conPane>")
        skl_fphb.write_text(new_text, encoding="utf-8", newline="\n")
        return {"ported_uids": {str(k): v for k, v in mapping.items()},
                "donor_con_id": _first_int(block, r"<conId>(\d+)</conId>")}
    finally:
        shutil.rmtree(donor_dir, ignore_errors=True)


def _first_int(text: str, pattern: str) -> int | None:
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None


def _temp_root() -> Path:
    """临时根目录：用默认权限 mkdir（沙箱里 tempfile.mkdtemp 的 0700 目录子项不可写）。

    统一落在 <工作区>/.labview/tmp/skeleton_spike（可用 LVCORE_HOME 覆盖），
    不写工作区根目录 —— 受限环境里 %TEMP% 不可写时 tempfile.gettempdir()
    会退回当前目录，旧的实现就把 skeleton_spike/ 撒在了工作区根目录。
    """
    lv_home = (os.environ.get("LVCORE_HOME") or "").strip()
    base = Path(lv_home) if lv_home else Path.cwd() / ".labview"
    root = base / "tmp" / "skeleton_spike"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _new_workdir(stem: str) -> Path:
    """在 _temp_root 下建一个可写工作目录（不重复利用旧目录）。"""
    base = _temp_root()
    for i in range(1000):
        candidate = base / f"skl_{stem}_{os.getpid()}_{i}"
        if not candidate.exists():
            candidate.mkdir()
            return candidate
    raise SpikeError("无法创建临时工作目录")


def run_spike(donors: list[Path], *, apply: bool = False, strategy: str = "copy_skeleton",
              skeleton_dir: Path | None = None) -> list[dict]:
    """对每个 donor 跑一次；apply=False 时产物落临时目录并清理。"""
    results: list[dict] = []
    for donor in donors:
        stem = donor.stem.replace(" ", "_")
        if apply:
            workdir = SPIKE_ROOT / (stem + "_" + strategy)
            workdir.mkdir(parents=True, exist_ok=True)
        else:
            workdir = _new_workdir(stem)
        try:
            results.append(build_zero_wire(donor, stem,
                                           workdir, strategy=strategy, skeleton_dir=skeleton_dir))
        except SpikeError as exc:
            results.append({"name": donor.stem, "donor": str(donor), "strategy": strategy,
                            "ok": False, "problems": [str(exc)]})
        finally:
            if not apply:
                shutil.rmtree(workdir, ignore_errors=True)
    return results


def render_table(results: list[dict]) -> list[str]:
    out = [f"{'result':<6} {'strategy':<15} {'base':>6} {'got':>6} {'pattern':>10} name / problems"]
    out.append("-" * 78)
    for r in results:
        base = (r.get("base") or {}).get("terminal_count")
        got = (r.get("got") or {}).get("terminal_count")
        pattern = f"{(r.get('base') or {}).get('pattern')}->{(r.get('got') or {}).get('pattern')}"
        verdict = "PASS" if r.get("ok") else "FAIL"
        out.append(f"{verdict:<6} {r.get('strategy', ''):<15} {str(base):>6} {str(got):>6} "
                   f"{pattern:>10} {r.get('name')}")
        for p in r.get("problems") or []:
            out.append(f"       ! {p}")
    return out



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="骨架法 N 端子 spike（离线，无 COM）")
    parser.add_argument("--donor", action="append", default=None, help="donor .vi 路径，可重复")
    parser.add_argument("--strategy", choices=("copy_skeleton", "port_connector"),
                        default="copy_skeleton")
    parser.add_argument("--skeleton", type=Path, default=None,
                        help="port_connector 用的骨架提取目录（默认 gen/extract/skeleton）")
    parser.add_argument("--apply", action="store_true", help="产物写到 gen/tmp/spike/（默认临时目录）")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    donors = [Path(p) for p in (args.donor or [
        "gen/templates/sub_add_template.vi",
        "gen/out/Point to Distance on Board.vi",
        "gen/templates/Test-SubVI-Add.vi",
    ])]
    donors = [d if d.is_absolute() else ROOT / d for d in donors]
    skeleton = args.skeleton or (ROOT / "gen" / "extract" / "skeleton")
    results = run_spike(donors, apply=args.apply, strategy=args.strategy, skeleton_dir=skeleton)
    if args.json:
        sys.stdout.write(json.dumps({"schema": "skeleton-spike/1", "results": results},
                                    ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    else:
        for line in render_table(results):
            print(line)
    passed = sum(1 for r in results if r.get("ok"))
    print(f"SKELETON_SPIKE={passed}/{len(results)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
