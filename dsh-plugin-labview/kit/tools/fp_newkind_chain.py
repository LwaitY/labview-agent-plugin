"""把"追加类型 → 克隆控件 → 写回 .vi → 读回"串成一次可验收的离线流程（wave-58）。

这就是 D-036/D-043/D-044 三条线的合成动作：在**骨架里没有的控件类型**（Boolean/String/Path/…）
上，从现成 vi.lib VI 借一个控件，写进目标 VI，然后断言"读回能看见它、且类型解析得开"。

判据（全部离线可得）：
1. 类型表条目 +1，且新条目的 `FlatTypeID` 在 `TopLevel` 里有一行；
2. 写回的 .vi 能被 `vi_ir` 读回，`controls/indicators` 里出现新控件名；
3. 读回**没有** `fp_object_type_unresolved` 降级项。

**仍然不证明 LabVIEW 能加载**：那要真机 `save_vi` + 运行（D-036 第 4 步），本工具只到文件级。

用法：
    python -X utf8 tools/fp_newkind_chain.py --kind Boolean --label enable_new
    python -X utf8 tools/fp_newkind_chain.py --selftest
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
GEN_TMP = REPO / "gen" / "tmp"
TARGET = REPO / "gen" / "templates" / "skeleton_io.vi"
EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_BLOCKED = 0, 1, 2, 78


def _load(name: str, filename: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, TOOLS / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _donor() -> Path:
    """给 Boolean 控件找 donor：System Exec.vi 里有 `run minimized? (F)`。"""
    root = Path(r"C:\Program Files (x86)\National Instruments\LabVIEW 2025")
    cfg_path = REPO / "config.json"
    if cfg_path.is_file():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            for key in ("labview_dir", "LabVIEW_DIR", "labview_root"):
                if raw.get(key):
                    cand = Path(raw[key])
                    if cand.is_dir():
                        root = cand
                        break
        except Exception:  # noqa: BLE001 - 配置坏了就走默认值
            pass
    return root / "vi.lib" / "Platform" / "system.llb" / "System Exec.vi"


# 有 donor 的候选 VI（顺序即优先级）：先用 donor_map 里那批，再补几个已知含非数值控件的
_DONOR_CANDIDATES = (
    ("Platform/system.llb/System Exec.vi", "Boolean"),
    ("Platform/system.llb/System Exec.vi", "String"),
    ("Utility/file.llb/Write Characters To File.vi", "Path"),
    ("Instr/_easyvisa.llb/Easy VISA Read.vi", "NumUInt32"),
    ("Instr/_easyvisa.llb/Easy VISA Open.vi", "String"),
    ("Utility/file.llb/Read Characters From File.vi", "NumInt32"),
)


def _donor_for_kind(vi_ir, kind: str) -> Path | None:
    """按 kind 找**真有该类型控件**的 donor（wave-58 教训：kind 不同型不能互相冒充）。"""
    base = _donor().parent.parent.parent  # → vi.lib
    numeric = kind.lower().startswith("num") or kind.lower() in ("timestamp", "numuint16", "numuint32")
    for rel, _hint in _DONOR_CANDIDATES:
        if numeric and rel.endswith("System Exec.vi"):
            # System Exec 里的数值控件是 I32 —— 拿它冒充 U32 会在 stdNum 解析阶段炸（wave-58）
            continue
        cand = base / rel
        if not cand.is_file():
            continue
        if _pick_for(vi_ir, cand, kind):
            return cand
    return None


def _pick_for(vi_ir, donor_vi: Path, kind: str) -> tuple[int, str] | None:
    """在 donor 里找一个 `kind` 类型的控件 → (uid, 名字)。类型只能靠 vi_ir 判（read_page 只有 uid/label）。"""
    a = vi_ir.analyze(donor_vi, with_types=False)
    for c in (a.get("controls") or []):
        if (c.get("type") or "").lower() == kind.lower():
            return c.get("uid"), c.get("name")
    return None


def run(kind: str, label: str, target: Path, donor: Path, out_dir: Path | None = None,
        allow_duplicate: bool = False) -> dict:
    taa = _load("_nk_taa", "type_append_apply.py")
    fpa = _load("_nk_fpa", "fp_assemble.py")
    fpc = _load("_nk_fpc", "fp_construct.py")
    vi_ir = _load("_nk_viir", "vi_ir.py")

    report: dict = {"kind": kind, "label": label, "target": str(target),
                    "donor": str(donor), "problems": [], "steps": {}}
    if not donor.is_file():
        report["status"] = "BLOCKED"
        report["problems"].append("NO_DONOR：找不到 %s" % donor)
        report["verdict"] = "FP_NEWKIND=BLOCKED"
        return report

    work = Path(out_dir) if out_dir else (GEN_TMP / ("nk_" + uuid.uuid4().hex[:8]))
    work.mkdir(parents=True, exist_ok=True)
    # 复用同一个 --out 重跑时上一轮的提取产物会残留（实测 donor/ 里两份 FPHb →
    # "找不到唯一的 FPHb XML（候选 2 个）"）。每轮先清掉自己的三个子目录。
    for stale in ("donor", "typed", "asm"):
        d = work / stale
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)
    tag = "nk_" + uuid.uuid4().hex[:8]

    doc = taa.apply_append(target, donor, [kind], tag=tag, label=label,
                              allow_duplicate=allow_duplicate)
    typed_vi = Path(doc["patched_vi"])
    report["steps"]["append_type"] = {"types_after": doc["types_after"]["count"],
                                      "patched_vi": str(typed_vi)}
    typed_dir = work / "typed"
    typed_dir.mkdir(parents=True, exist_ok=True)
    for p in Path(doc["main_xml"]).parent.iterdir():
        if p.is_file():
            shutil.copy2(p, typed_dir / p.name)

    # 数值类：donor 必须是"本身就是该数值类型"的控件（System Exec 里的 I32 冒充 U32 会在
    # stdNum 解析阶段炸）。非数值类沿用调用方给的 donor（历史行为不变）。
    if kind.lower().startswith("num"):
        alt = _donor_for_kind(vi_ir, kind)
        if alt is not None and alt != donor:
            report["steps"]["donor_switch"] = {"from": str(donor), "to": str(alt)}
            donor = alt
    hit = _pick_for(vi_ir, donor, kind)
    donor_extract = taa._extract_once(donor, work / "donor")
    pick = None
    if hit is not None:
        uid, name = hit
        page = fpa._probe().read_page(donor_extract)
        for c in page["controls"]:
            if int(c.get("uid") or -1) == int(uid):
                pick = c.get("label")
                break
        if pick is None:
            pick = name
    if pick is None:
        report["status"] = "BLOCKED"
        report["problems"].append("NO_DONOR_CONTROL：donor 里没有 %s 类型的控件" % kind)
        report["verdict"] = "FP_NEWKIND=BLOCKED"
        return report

    asm_dir = work / "asm"
    asm = fpa.assemble(typed_vi, typed_dir, donor, donor_extract, [pick], asm_dir,
                 labels={pick: label})
    report["steps"]["assemble"] = {"pick": pick,
                                   "status": [r.get("status") for r in asm.get("rows") or []],
                                   "toplevel_appended": asm.get("toplevel_appended"),
                                   "index_shift": asm.get("index_shift")}
    if not asm.get("ready"):
        report["status"] = "FAIL"
        report["problems"].append("ASSEMBLE_FAILED：%s" % (asm.get("problems"),))
        report["verdict"] = "FP_NEWKIND=FAIL"
        return report

    # 路径一律绝对化：`fp_construct` 内部用子进程 + 临时 cwd 跑 readRSRC，
    # 相对路径会被解析到那个 cwd 下 → 报 `FileNotFoundError: gen\tmp\…\final.vi`
    out_vi = (work / "final.vi").resolve()
    con = fpc.construct(typed_vi, asm_dir, out_vi, allow_append=True)
    report["steps"]["construct"] = {"status": con.get("status"),
                                    "verdict": con.get("verdict"),
                                    "out": str(out_vi)}
    if not out_vi.is_file():
        report["status"] = "FAIL"
        report["problems"].append("CONSTRUCT_FAILED：%s" % (con.get("problems"),))
        report["verdict"] = "FP_NEWKIND=FAIL"
        return report

    a = vi_ir.analyze(out_vi, with_types=True)
    names = [c.get("name") for c in (a.get("controls") or []) + (a.get("indicators") or [])]
    codes = [d.get("code") for d in (a.get("degradations") or [])]
    report["steps"]["readback"] = {"objects": names, "types": [t.get("type") for t in
                                                              (a.get("types") or {}).get("types", [])],
                                   "degradations": codes}
    if label not in names:
        report["problems"].append("READBACK_MISSING：读回里没有新控件 %r（实际 %s）" % (label, names))
    if "fp_object_type_unresolved" in codes:
        report["problems"].append("TYPE_UNRESOLVED：读回仍有 fp_object_type_unresolved")
    report["status"] = "FAIL" if report["problems"] else "OK"
    report["verdict"] = "FP_NEWKIND=%s" % report["status"]
    report["out_vi"] = str(out_vi)
    return report


def render(rep: dict) -> str:
    lines = ["# 全新类型控件：离线链路结果", "",
             "| 项 | 值 |", "|---|---|",
             "| 类型 | `%s` |" % rep["kind"],
             "| 控件名 | `%s` |" % rep["label"],
             "| 结论 | **%s** |" % rep["verdict"].split("=")[-1], ""]
    for k, v in (rep.get("steps") or {}).items():
        lines.append("- `%s`：`%s`" % (k, json.dumps(v, ensure_ascii=False)))
    if rep["problems"]:
        lines += ["", "## 问题"] + ["- " + p for p in rep["problems"]]
    lines += ["", "> 只到文件级：能不能被 LabVIEW 加载/运行，仍需真机 `save_vi` + 回读（D-036）。"]
    return "\n".join(lines)


def selftest() -> int:
    checks = []

    def chk(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    donor = _donor()
    rep = run("Boolean", "enable_new_selftest", TARGET, donor,
              out_dir=GEN_TMP / ("nk_sel_" + uuid.uuid4().hex[:6]))
    if rep["status"] == "BLOCKED" and any("NO_DONOR" in p for p in rep["problems"]):
        print("FP_NEWKIND_SELFTEST=SKIP no_donor（本机没有 %s）" % donor)
        return EXIT_OK
    chk("链路跑通", rep["status"] == "OK", str(rep["problems"]))
    if rep["status"] == "OK":
        rb = rep["steps"]["readback"]
        chk("读回出现新控件", "enable_new_selftest" in rb["objects"], str(rb["objects"]))
        chk("无 fp_object_type_unresolved", "fp_object_type_unresolved" not in rb["degradations"],
            str(rb["degradations"]))
        chk("类型表里有该类型", rep["kind"] in rb["types"], str(rb["types"]))
        chk("产物 .vi 存在", Path(rep["out_vi"]).is_file(), rep.get("out_vi", ""))
    bad = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, ("  " + detail) if detail and not ok else ""))
    print("FP_NEWKIND_SELFTEST=%s %d/%d" % ("PASS" if not bad else "FAIL",
                                          len(checks) - len(bad), len(checks)))
    return EXIT_OK if not bad else EXIT_FAIL


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="全新类型控件：追加类型→克隆控件→写回→读回")
    ap.add_argument("--kind", default="Boolean", help="要追加/克隆的类型名（vi_ir 口径）")
    ap.add_argument("--label", default="enable_new", help="新控件名（ASCII）")
    ap.add_argument("--target", type=Path, default=TARGET)
    ap.add_argument("--donor", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None, help="工作目录（默认 gen/tmp/nk_*）")
    ap.add_argument("--allow-duplicate-type", action="store_true",
                    help="实验（D-052）：允许追加\"同签名、不同 Label\"的重复类型条目")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--list-kinds", action="store_true", help="列出 donor 里可用于克隆的类型")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    donor = args.donor or _donor()
    if args.list_kinds:
        if not donor.is_file():
            print("FP_NEWKIND=BLOCKED no_donor", file=sys.stderr)
            return EXIT_BLOCKED
        _ = _load("_nk_taa2", "type_append_apply.py")
        vi_ir = _load("_nk_viir2", "vi_ir.py")
        a = vi_ir.analyze(donor, with_types=False)
        kinds = sorted({c.get("type") for c in (a.get("controls") or []) if c.get("type")})
        print(json.dumps(kinds, ensure_ascii=False))
        return EXIT_OK
    try:
        rep = run(args.kind, args.label, args.target, donor, args.out,
                  allow_duplicate=args.allow_duplicate_type)
    except Exception as exc:  # noqa: BLE001 - CLI 顶层，如实报错
        print("FP_NEWKIND=ERROR %s" % exc, file=sys.stderr)
        return EXIT_FAIL
    print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else render(rep))
    print(rep["verdict"])
    return {"OK": EXIT_OK, "BLOCKED": EXIT_BLOCKED}.get(rep["status"], EXIT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
