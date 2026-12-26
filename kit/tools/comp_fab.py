#!/usr/bin/env python
"""M4-a 组件 VI 的**离线制造能力**探针与候选件装配器（零 COM、零 VBS、不联网）。

回答一个问题：`components/registry.json` 里的组件，能不能在**不启动 LabVIEW** 的前提下
造出"端子数/方向/类型都对、连接器非空"的候选 VI？并把能造的那部分造成
`components/candidates/<id>/`。

三条硬规则（来自 D-006 / D-014 / 本任务约束）：

1. 连接器 `Pattern` / `conId` **不能按端子数推断**，只能从"端子类型组合完全相同"的
   GUI 采样成对复制（`docs/DECISIONS.md` D-014）。找不到同组合 → 判定"需 GUI 采样"，
   **不许猜**。
2. 前面板控件本身也不能离线新建：仓库里没有任何代码写 `fPDCO` / `ddoList` / `conNum`
   （只有 `prim_gen` 会往 VCTP 里插 TypeDesc）。离线只能**复用**已有骨架的 FP 对象。
3. 候选件永远是 `status="candidate"`、`verified=false`、`needs="G2"`；绝不写
   `components/vi/**`，绝不改 `components/registry.json`。

用法
----
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\comp_fab.py probe --id util.wait_ms
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\comp_fab.py probe --p0 --json
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\comp_fab.py matrix
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\comp_fab.py build --id util.wait_ms
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\comp_fab.py build --spec my.json --out gen/tmp/cand

退出码：0 成功 / 2 用法或 id 未知 / 3 probe 未全绿（未造）/ 4 造了但自检失败 / 5 registry 不可用。
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
GEN = REPO / "gen"
REGISTRY_PATH = REPO / "components" / "registry.json"
SAMPLES_PATH = REPO / "components" / "samples.json"
FP_SAMPLES_PATH = REPO / "components" / "fp_samples.json"  # D-018：FP 控件采样登记表
CANDIDATES_ROOT = REPO / "components" / "candidates"
PYLABVIEW_DIR = REPO / "lib" / "pylabview"
READRSRC = PYLABVIEW_DIR / "pylabview" / "readRSRC.py"
VI_IR = TOOLS / "vi_ir.py"

SCHEMA = "comp_fab/v1"
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_BUILD_FAIL = 4
EXIT_REGISTRY = 5


class UsageError(Exception):
    """命令行/路径用法错误（→ rc=2）。"""


class RegistryError(Exception):
    """registry 不可读/不可解析（→ rc=5）。"""


P0_IDS = (
    "util.wait_ms",
    "file.write_text",
    "file.read_text",
    "util.elapsed_ms",
    "python.exec_capture",
    "python.exec_json",
)

# 生成器对类型的支持（tunnel = 结构生成器能造出该类型的隧道/端子；路径见 COMP_FAB_result.md 矩阵）
TUNNEL_SUPPORT = {
    "NumFloat64": ["gen/scripts/loop_gen.py:27", "gen/scripts/while_gen.py:33",
                   "gen/scripts/case_gen.py:35", "gen/scripts/prim_gen.py:52"],
    "NumInt32": ["gen/scripts/loop_gen.py:27"],
    "NumUInt32": ["gen/scripts/loop_gen.py:27"],
    "Boolean": ["gen/scripts/case_gen.py:35", "gen/scripts/prim_gen.py:52"],
}

# registry 类型名 → vi_ir 的 LabVIEW 类型名（Error Cluster 需要子类型签名区分）
TYPE_MAP = {
    "I32": "NumInt32",
    "UInt16": "NumUInt16",
    "U16": "NumUInt16",
    "U32": "NumUInt32",
    "NumFloat64": "NumFloat64",
    "DBL": "NumFloat64",
    "String": "String",
    "Path": "Path",
    "Boolean": "Boolean",
    "Bool": "Boolean",
    "Dbl Array": "Array<NumFloat64>",
    "VISA Refnum": "Refnum",
    "Timestamp": "Timestamp",
    "Error Cluster": "ErrorCluster",
}
DIR_MAP = {"in": "input", "out": "output"}


def log(msg: str) -> None:
    print(msg, flush=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def _sig_key(signature: tuple) -> tuple:
    """签名比较键：端子 (kind, direction) 的有序多重集，不依赖端子列出顺序（D-014）。"""
    return tuple(sorted((str(k), str(d)) for k, d in signature))


# --------------------------------------------------------------------- 证据扫描
def _type_children(main, ft: int) -> list[str]:
    text = main.defs.get(ft) or ""
    ids = [int(x) for x in re.findall(r'<TypeDesc TypeID="(\d+)"', text)]
    return [main.type_name(i) or "?" for i in ids]


def type_kind(main, ft: int | None) -> str | None:
    """FlatTypeID → 类型类别；数组按元素展开为 Array<元素>，Cluster 细分出 ErrorCluster。"""
    if ft is None:
        return None
    name = main.kind_name(ft) if hasattr(main, "kind_name") else main.type_name(ft)
    if name == "Cluster":
        return "ErrorCluster" if _type_children(main, ft) == ["Boolean", "NumInt32", "String"] else "Cluster"
    return name


def _find_main_xml(d: Path) -> Path | None:
    names = {p.name for p in d.iterdir() if p.is_file()}
    for cand in ("skl.xml", "main.xml"):
        if cand in names:
            return d / cand
    for p in sorted(d.glob("*.xml")):
        if p.name.endswith("_FPHb.xml") or p.name.endswith("_BDHb.xml"):
            continue
        if (d / (p.name[:-4] + "_FPHb.xml")).exists():
            return p
    return None


class Sample:
    """一个可离线复用的 GUI 采样（提取目录）。"""

    def __init__(self, root: Path, source: str, main_xml: Path, main, ir: dict):
        self.root = root
        self.source = source
        self.main_xml = main_xml
        self.main = main
        conn = ir["connector"]
        self.pattern = conn["pattern"]
        self.con_id = conn["con_id"]
        self.cons_total = conn["cons_total"]
        self.terminals = [
            {"index": t["index"], "type": type_kind(main, t["flat_type_id"]),
             "direction": t["direction"], "name": t["name"]}
            for t in conn["terminals"]
        ]
        self.fp = []
        for lst, kind in ((ir["controls"], "control"), (ir["indicators"], "indicator")):
            for it in lst:
                self.fp.append({"kind": kind, "type": type_kind(main, it["flat_type_id"]),
                                "uid": it["uid"], "name": it["name"]})

    @property
    def signature(self) -> tuple:
        return tuple((t["type"], t["direction"]) for t in self.terminals)

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "pattern": self.pattern,
            "con_id": self.con_id,
            "cons_total": self.cons_total,
            "terminal_count": len(self.terminals),
            "terminals": self.terminals,
        }


class Evidence:
    """仓库内所有"可离线复用"的 GUI 采样（不启 LabVIEW）。

    两类证据：
      1) 提取件（`gen/extract`、`gen/scan/refs`）：前面板对象/类型定义/连接器组合的**物理**样本；
      2) 登记表（`components/samples.json`，D-016）：连接器 Pattern/conId 是否已被 G2
         **真机确认**（`verified_at` 非空）——这是 build 的数据驱动前置条件。
    """

    def __init__(
        self,
        repo: Path = REPO,
        samples_path: Path | None = None,
        fp_samples_path: Path | None = None,
    ):
        self.repo = repo
        self.samples: list[Sample] = []
        self.errors: list[str] = []
        self.samples_path = Path(samples_path) if samples_path is not None else repo / "components" / "samples.json"
        self.sample_doc: dict | None = None
        self.sample_error: str | None = None
        self._samples_mod = None
        # D-018：FP 控件采样登记表（与连接器采样分表；只增证据，不参与 build 放行）
        self.fp_samples_path = (
            Path(fp_samples_path) if fp_samples_path is not None else repo / "components" / "fp_samples.json"
        )
        self.fp_doc: dict | None = None
        self.fp_error: str | None = None
        self._fp_mod = None
        self._load_extracts()
        self._load_registered_samples()
        self._load_registered_fp_samples()

    def _load_registered_samples(self) -> None:
        """读 D-016 登记表；坏文件只记错误，不让 probe/build 崩。"""
        sys.path.insert(0, str(TOOLS))
        try:
            import samples as samples_mod  # noqa: PLC0415 — 延迟导入
        except (ImportError, OSError) as exc:
            self.sample_error = "tools/samples.py 不可导入：%r" % (exc,)
            return
        self._samples_mod = samples_mod
        if not self.samples_path.is_file():
            self.sample_error = "samples.json 不存在：%s" % self.samples_path
            return
        try:
            doc = samples_mod.load_samples(self.samples_path)
        except Exception as exc:  # noqa: BLE001 — 坏登记表不该中断证据扫描
            self.sample_error = "%s: %s" % (type(exc).__name__, exc)
            return
        problems = samples_mod.check_samples(doc)
        if problems:
            self.sample_error = "samples.json 不合法：" + "；".join(problems[:3])
            return
        self.sample_doc = doc

    # -- D-016 登记表查询
    def sample_status(self, signature: tuple) -> dict:
        """签名（(kind, direction) 元组）在 samples.json 里的状态。

        verified / synthetic / partial / none / unknown；partial 的差异写在 diff 里。
        """
        text = "|".join(sorted("%s:%s" % (kind, direction) for kind, direction in signature))
        info: dict = {
            "signature": text,
            "status": "unknown",
            "registered": 0,
            "verified": 0,
            "sample_vi": None,
            "pattern": None,
            "conId": None,
            "verified_at": None,
            "diff": [],
            "source": str(self.samples_path.relative_to(self.repo))
            if self.samples_path.is_relative_to(self.repo)
            else str(self.samples_path),
            "error": self.sample_error,
        }
        if self.sample_doc is None or self._samples_mod is None:
            return info
        samples = self.sample_doc.get("samples") or []
        exact = [item for item in samples if item.get("signature") == text]
        verified = [item for item in exact if item.get("verified_at")]
        info["registered"] = len(exact)
        info["verified"] = len(verified)
        same_count = [
            item
            for item in samples
            if self._samples_mod.signature_count(item.get("signature", ""))
            == self._samples_mod.signature_count(text)
        ]
        # 同签名条目就是零差异；只有 partial（无同签名条目）时才列最近候选差异，
        # 否则 verified 条目也会被别的同端子数采样污染出假的 SAMPLE_DIFF。
        if not exact:
            for item in same_count:
                for line in self._samples_mod.diff_signatures(text, item.get("signature", "")):
                    if line not in info["diff"]:
                        info["diff"].append(line)
        entry = verified[0] if verified else (exact[0] if exact else None)
        if verified:
            info["status"] = "verified"
        elif exact:
            info["status"] = "synthetic"
        else:
            info["status"] = "partial" if same_count else "none"
        if entry is not None:
            info.update(
                {
                    "sample_vi": entry.get("sample_vi"),
                    "pattern": entry.get("pattern"),
                    "conId": entry.get("conId"),
                    "verified_at": entry.get("verified_at"),
                }
            )
        return info

    # -- D-018 FP 控件采样登记表查询
    def _load_registered_fp_samples(self) -> None:
        """读 FP 控件采样登记表；坏文件只记错误，不让 probe/matrix 崩。"""
        sys.path.insert(0, str(TOOLS))
        try:
            import fp_samples as fp_mod  # noqa: PLC0415 — 延迟导入
        except (ImportError, OSError) as exc:
            self.fp_error = "tools/fp_samples.py 不可导入：%r" % (exc,)
            return
        self._fp_mod = fp_mod
        if not self.fp_samples_path.is_file():
            self.fp_error = "fp_samples.json 不存在：%s" % self.fp_samples_path
            return
        try:
            doc = fp_mod.load_doc(self.fp_samples_path)
        except Exception as exc:  # noqa: BLE001 — 坏登记表不该中断证据扫描
            self.fp_error = "%s: %s" % (type(exc).__name__, exc)
            return
        problems = fp_mod.check_fp_samples(doc)
        if problems:
            self.fp_error = "fp_samples.json 不合法：" + "；".join(problems[:3])
            return
        self.fp_doc = doc

    def fp_registered(self, kind: str, direction: str | None = None) -> list[dict]:
        """登记表里 kind(+direction) 命中的条目（D-018；source=registry）。"""
        out = []
        for entry in (self.fp_doc or {}).get("samples") or []:
            if entry.get("kind") != kind:
                continue
            if direction is not None and entry.get("direction") != direction:
                continue
            out.append(
                {
                    # `source` 与提取件条目保持同一语义：**仓库内真实存在的路径**
                    # （comp_fab 的自检会断言 REPO/source 存在）；登记来源见 sample_source。
                    "source": self._fp_rel(),
                    "origin": "registry",
                    "uid": None,
                    "kind": "control" if entry.get("direction") == "input" else "indicator",
                    "name": entry.get("control_name"),
                    "type": entry.get("kind"),
                    "fp_index": entry.get("fp_index"),
                    "sample_vi": entry.get("sample_vi"),
                    "sample_source": entry.get("source"),
                    "verified_at": entry.get("verified_at"),
                }
            )
        return out

    def _fp_rel(self) -> str:
        """登记表相对仓库的路径（用于 `source` 字段，保证是真实存在的路径）。"""
        try:
            return str(self.fp_samples_path.relative_to(self.repo))
        except ValueError:
            return str(self.fp_samples_path)

    def _load_extracts(self) -> None:
        sys.path.insert(0, str(TOOLS))
        import vi_ir  # 延迟导入：只在需要证据时付代价

        dirs = []
        for base in (self.repo / "gen" / "extract", self.repo / "gen" / "scan" / "refs"):
            if base.exists():
                dirs.extend(sorted(p for p in base.iterdir() if p.is_dir()))
        for d in dirs:
            main_xml = _find_main_xml(d)
            if main_xml is None:
                self.errors.append("%s: 找不到主 XML" % d.name)
                continue
            fphb = d / (main_xml.name[:-4] + "_FPHb.xml")
            if not fphb.exists():
                self.errors.append("%s: 缺 %s" % (d.name, fphb.name))
                continue
            try:
                main = vi_ir.MainXml(main_xml.read_text(encoding="utf-8", errors="replace"))
                ir = vi_ir.build_ir(d, main, fphb.read_text(encoding="utf-8", errors="replace"), [])
            except Exception as exc:  # noqa: BLE001 - 坏提取件不该中断扫描
                self.errors.append("%s: %r" % (d.name, exc))
                continue
            self.samples.append(Sample(d, str(d.relative_to(self.repo)), main_xml, main, ir))

    # -- 查询
    def fp_for(self, kind: str, direction: str | None = None) -> list[dict]:
        """FP 对象样本：**先查 D-018 登记表**，未命中再回落提取件（不改提取件判定语义）。"""
        want = "control" if direction == "input" else "indicator" if direction == "output" else None
        out = self.fp_registered(kind, direction if direction in ("input", "output") else None)
        for s in self.samples:
            for o in s.fp:
                if o["type"] != kind or (want and o["kind"] != want):
                    continue
                out.append(
                    {
                        "source": s.source,
                        "uid": o["uid"],
                        "kind": o["kind"],
                        "name": o["name"],
                        "type": o["type"],
                    }
                )
        return out

    def type_def_sources(self, kind: str) -> list[str]:
        out = []
        for s in self.samples:
            names = {type_kind(s.main, ft) for ft in s.main.defs}
            if kind in names:
                out.append(s.source)
        return out

    def combos(self) -> dict[tuple, list[Sample]]:
        groups: dict[tuple, list[Sample]] = {}
        for s in self.samples:
            if s.terminals:
                groups.setdefault(_sig_key(s.signature), []).append(s)
        return groups

    def find_combo(self, signature: tuple) -> list[Sample]:
        """按签名找同组合样本；签名是 (kind, direction) 多重集，与端子列出顺序无关（D-014）。"""
        return self.combos().get(_sig_key(signature), [])


# --------------------------------------------------------------------- probe
def _sampling_spec(comp: dict, signature: tuple, missing_fp: list[dict]) -> dict:
    steps = []
    for t in comp["terminals"]:
        direction = DIR_MAP.get(t["dir"], t["dir"])
        steps.append({
            "terminal": t["name"],
            "gui_control": _gui_control_name(t["type"], direction),
            "direction": direction,
            "type": t["type"],
        })
    return {
        "sample_vi": "gen/templates/sample_%s.vi" % comp["id"].replace(".", "_"),
        "terminal_layout": [
            {"slot": i, "name": t["name"], "type": t["type"], "direction": DIR_MAP[t["dir"]]}
            for i, t in enumerate(comp["terminals"])
        ],
        "gui_controls": steps,
        "connector": comp.get("connector", "?"),
        "then": [
            "在 LabVIEW 里按 terminal_layout 建 FP 控件（类型/方向见 gui_controls），"
            "并把它们全部连到连接器（选用能容纳 %d 个端子的最小标准图案）" % len(comp["terminals"]),
            "保存为 sample_%s.vi 到 gen\\templates\\" % comp["id"].replace(".", "_"),
            "python -X utf8 lib\\pylabview\\pylabview\\readRSRC.py -x -i gen\\templates\\sample_%s.vi -m gen\\extract\\sample_%s\\sample_%s.xml"
            % (comp["id"].replace(".", "_"), comp["id"].replace(".", "_"), comp["id"].replace(".", "_")),
            "python -X utf8 tools\\comp_fab.py probe --id %s  # 期望 status=offline_fabricable" % comp["id"],
        ],
        "missing_fp_types": missing_fp,
    }


def _gui_control_name(lv_type: str, direction: str) -> str:
    table = {
        ("I32", "input"): "数值输入控件（I32，Numeric Control）",
        ("I32", "output"): "数值显示控件（I32，Numeric Indicator）",
        ("NumUInt32", "input"): "数值输入控件（U32）",
        ("NumUInt32", "output"): "数值显示控件（U32）",
        ("NumUInt16", "input"): "数值输入控件（U16）",
        ("NumUInt16", "output"): "数值显示控件（U16）",
        ("NumFloat64", "input"): "数值输入控件（DBL）",
        ("NumFloat64", "output"): "数值显示控件（DBL）",
        ("String", "input"): "字符串输入控件（String Control）",
        ("String", "output"): "字符串显示控件（String Indicator）",
        ("Path", "input"): "路径输入控件（Path Control）",
        ("Path", "output"): "路径显示控件（Path Indicator）",
        ("Error Cluster", "input"): "错误输入簇（Error In，Cluster of Boolean+NumInt32+String）",
        ("Error Cluster", "output"): "错误输出簇（Error Out 指示器，Cluster）",
        ("Timestamp", "input"): "时间戳输入控件（Timestamp Control）",
        ("Timestamp", "output"): "时间戳显示控件（Timestamp Indicator）",
        ("Boolean", "input"): "布尔输入控件（Boolean Control）",
        ("Boolean", "output"): "布尔显示控件（Boolean Indicator）",
    }
    return table.get((lv_type, direction), "%s %s" % (lv_type, direction))


def probe(comp: dict, ev: Evidence) -> dict:
    """逐端子判定 + 组件级判定。"""
    signature = tuple((TYPE_MAP.get(t["type"], t["type"]), DIR_MAP[t["dir"]]) for t in comp["terminals"])
    matches = ev.find_combo(signature)
    combo = matches[0] if matches else None

    verdicts = []
    missing_fp = []
    for t in comp["terminals"]:
        kind = TYPE_MAP.get(t["type"], t["type"])
        direction = DIR_MAP[t["dir"]]
        fps = ev.fp_for(kind, direction)
        tds = ev.type_def_sources(kind)
        on_combo = bool(combo) and any(
            (x["type"] == kind and x["direction"] == direction) for x in combo.terminals
        )
        verdict = "offline" if (fps and on_combo) else "needs_gui"
        blockers = []
        if not fps:
            blockers.append({
                "code": "NO_FP_SAMPLE",
                "detail": "仓库内没有任何 GUI 采样的 %s %s 前面板对象（FP 控件不能离线新建）"
                          % (kind, "输入" if direction == "input" else "输出"),
            })
            missing_fp.append({"type": t["type"], "direction": direction})
        if not on_combo:
            blockers.append({
                "code": "NO_COMBO_SAMPLE",
                "detail": "没有任何 GUI 采样连接器的端子组合等于本组件签名 %s（D-014 禁止按端子数推断 pattern/conId）"
                          % (signature,),
            })
        verdicts.append({
            "name": t["name"],
            "dir": t["dir"],
            "type": t["type"],
            "mapped_type": kind,
            "direction": direction,
            "fp_samples": fps[:6],
            "type_def_sources": tds[:6],
            "combo_covered": on_combo,
            "verdict": verdict,
            "blockers": blockers,
        })

    blockers = []
    if not combo:
        blockers.append({
            "code": "NO_COMBO_SAMPLE",
            "detail": "需要一次 GUI 采样：端子组合 %s（当前仓库只有 %d 种组合采样）"
                      % (signature, len(ev.combos())),
        })
    for item in missing_fp:
        if not any(b["code"] == "NO_FP_SAMPLE" and item["type"] in b["detail"] for b in blockers):
            blockers.append({
                "code": "NO_FP_SAMPLE",
                "detail": "缺少 %s/%s 的前面板对象样本（FP 对象不能离线新建）"
                          % (item["type"], item["direction"]),
            })
    return {
        "component": {
            "id": comp["id"],
            "name_zh": comp.get("name_zh"),
            "category": comp.get("category"),
            "connector": comp.get("connector"),
            "terminal_count": len(comp["terminals"]),
            "signature": [list(x) for x in signature],
        },
        "terminal_verdicts": verdicts,
        "component_verdict": {
            "status": "offline_fabricable" if combo else "needs_gui_sample",
            "combo_matches": [s.to_dict() for s in matches[:5]],
            "blockers": blockers,
            "sample": ev.sample_status(signature) if hasattr(ev, "sample_status") else None,
            "sampling_spec": _sampling_spec(comp, signature, missing_fp) if not combo else None,
        },
        "evidence": {
            "samples_scanned": len(ev.samples),
            "errors": ev.errors,
            "samples_json": {
                "path": getattr(ev, "samples_path", None) and str(ev.samples_path),
                "registered": len((ev.sample_doc or {}).get("samples") or []),
                "error": getattr(ev, "sample_error", None),
            },
        },
    }


# --------------------------------------------------------------------- matrix
MATRIX_TYPES = ("I32", "NumFloat64", "String", "Path", "Error Cluster", "Timestamp", "Boolean")

# D-043：FP 控件离线克隆的写回链（wave-44/48 已落地，此前 matrix 里写死 "无 fPDCO 写入代码" 已过期）
FP_TOOLCHAIN = (
    REPO / "tools" / "fp_clone_probe.py",
    REPO / "tools" / "vi_type_import.py",
    REPO / "tools" / "fp_assemble.py",
    REPO / "tools" / "fp_construct.py",
)
FP_WRITEBACK_EVIDENCE = (
    "tools/fp_assemble.py（D-037）：克隆 fPDCO + fPTerm + 类型导入，七类不变量自证",
    "tools/fp_construct.py（D-038）：readRSRC 写回真 .vi → 再提取 → 归一化结构比对",
    "tools/rsrc_roundtrip.py（D-040）：15/15 模板往返一致（写回不失真的前提）",
)


def _fp_toolchain() -> dict:
    """写回链的现状：工具是否齐备 + 目标骨架提取是否就位。"""
    missing = [p.name for p in FP_TOOLCHAIN if not p.is_file()]
    skeleton = REPO / "gen" / "extract" / "skeleton"
    skel_ok = (skeleton / "skl_FPHb.xml").is_file() and (skeleton / "skl_BDHb.xml").is_file()
    return {
        "ok": not missing and skel_ok,
        "tools": [str(p.relative_to(REPO)) for p in FP_TOOLCHAIN if p.is_file()],
        "missing_tools": missing,
        "target_skeleton": "gen/extract/skeleton" if skel_ok else None,
    }


@functools.lru_cache(maxsize=1)
def _skeleton_type_names() -> tuple:
    """骨架类型表里**已经存在**的类型名（决定了能不能不改主 XML 就加控件）。

    `fp_construct` v0 只在"类型已存在、可复用"时写回；需要新增类型时返回
    `NEEDS_MAIN_XML_PATCH`（D-038）。所以"有 donor 控件样本" ≠ "能造"。
    """
    v = REPO / "gen" / "templates" / "skeleton_io.vi"
    if not v.is_file():
        return ()
    proc = subprocess.run(
        [_which_python(), "-X", "utf8", str(VI_IR), str(v), "--types", "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(REPO), timeout=300,
    )
    if proc.returncode != 0:
        return ()
    try:
        doc = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return ()
    names = [t.get("type") for t in ((doc.get("types") or {}).get("types") or []) if t.get("type")]
    # Function/Void 是结构类型，不是控件类型
    return tuple(sorted({n for n in names if n not in ("Void", "Function")}))


def matrix(ev: Evidence) -> dict:
    chain = _fp_toolchain()
    target_types = _skeleton_type_names()
    rows = {}
    for lv_type in MATRIX_TYPES:
        kind = TYPE_MAP[lv_type]
        control = ev.fp_for(kind, "input")
        indicator = ev.fp_for(kind, "output")
        tds = ev.type_def_sources(kind)
        combo_sigs = sorted(
            ["+".join("%s:%s" % (a, b) for a, b in sig) for sig in ev.combos() if any(t[0] == kind for t in sig)]
        )
        donor = control or indicator
        type_ready = lv_type in target_types
        rows[lv_type] = {
            "fp_construct": {
                # 能造 = 写回链齐备 + 有这个 kind 的控件样本 + 骨架类型表里已有该类型
                "ok": bool(donor) and chain["ok"] and type_ready,
                "donor_sample": donor[:4] if donor else [],
                "toolchain": chain["tools"],
                "missing_tools": chain["missing_tools"],
                "target_skeleton": chain["target_skeleton"],
                "type_in_skeleton": type_ready,
                "writeback": {"ok": chain["ok"], "evidence": list(FP_WRITEBACK_EVIDENCE)},
                "reason": (
                    None if (donor and chain["ok"] and type_ready)
                    else (
                        "NO_FP_SAMPLE_FOR_KIND" if not donor
                        else ("TOOLCHAIN_INCOMPLETE" if not chain["ok"] else "NEEDS_TYPE_APPEND")
                    )
                ),
                # 登记≠可造（D-018）：这块只描述"能不能造控件"，不放宽 build_gate
                "note": "FP 控件可离线克隆；新增类型需先补主 XML 类型表（fp_construct v0 不做）",
            },

            "fp_sample": {
                "ok": bool(control or indicator),
                "control": control[:4],
                "indicator": indicator[:4],
                # D-018：登记表来源（与提取件分列；ok 语义 = 仓库内存在可用样本）
                "registered": [
                    {
                        "kind": e.get("kind"),
                        "direction": e.get("direction"),
                        "control_name": e.get("control_name"),
                        "fp_index": e.get("fp_index"),
                        "sample_vi": e.get("sample_vi"),
                        "source": e.get("source"),
                        "verified_at": e.get("verified_at"),
                    }
                    for e in (ev.fp_doc or {}).get("samples") or []
                    if e.get("kind") == kind
                ],
                "registry_error": ev.fp_error,
            },
            "tunnel": {"ok": lv_type in TUNNEL_SUPPORT, "evidence": TUNNEL_SUPPORT.get(lv_type, [])},
            "terminal_declare": {"ok": bool(tds), "evidence": tds[:4]},
            "connector_copy": {"ok": bool(combo_sigs), "combos": combo_sigs[:6]},
        }
    return {"schema": SCHEMA, "types": rows, "samples_scanned": len(ev.samples),
            "combo_count": len(ev.combos()),
            "samples_json": {
                "path": str(ev.samples_path),
                "total": len((ev.sample_doc or {}).get("samples") or []),
                "verified": len(
                    [s for s in (ev.sample_doc or {}).get("samples") or [] if s.get("verified_at")]
                ),
                "error": ev.sample_error,
            }}


# --------------------------------------------------------------------- build


def build_gate(rec: dict) -> tuple[bool, str]:
    """build 的数据驱动前置条件（D-016）：probe 全绿 **且** 同签名采样已真机确认。

    返回 (allowed, reason)；reason ∈ READY / PROBE_NOT_GREEN / SYNTHETIC_SAMPLE_ONLY /
    SAMPLE_PARTIAL / MISSING_VERIFIED_SAMPLE / SAMPLES_UNAVAILABLE。
    """
    verdict = rec.get("component_verdict") or {}
    if verdict.get("status") != "offline_fabricable":
        return False, "PROBE_NOT_GREEN"
    sample = verdict.get("sample") or {}
    status = sample.get("status")
    if status == "verified":
        return True, "READY"
    if status == "synthetic":
        return False, "SYNTHETIC_SAMPLE_ONLY"
    if status == "partial":
        return False, "SAMPLE_PARTIAL"
    if status == "none":
        return False, "MISSING_VERIFIED_SAMPLE"
    return False, "SAMPLES_UNAVAILABLE"
def _which_python() -> str:
    return sys.executable


def _create_vi(main_xml: Path, out_vi: Path) -> tuple[bool, str]:
    """离线路径：pylabview readRSRC -c（纯 Python 写 RSRC，不碰 COM）。"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PYLABVIEW_DIR)
    out_vi.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [_which_python(), "-X", "utf8", str(READRSRC), "-c", "-m", str(main_xml), "-i", str(out_vi)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(PYLABVIEW_DIR), env=env, timeout=300,
    )
    ok = proc.returncode == 0 and out_vi.exists() and out_vi.stat().st_size > 0
    return ok, (proc.stdout or "") + (proc.stderr or "")


def _vi_ir(vi: Path) -> dict | None:
    proc = subprocess.run(
        [_which_python(), "-X", "utf8", str(VI_IR), str(vi), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO), timeout=300,
    )
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def _guard_out_root(out_root: Path) -> None:
    resolved = out_root.resolve()
    vi_root = (REPO / "components" / "vi").resolve()
    if resolved == vi_root or vi_root in resolved.parents:
        raise UsageError("禁止写 components/vi/**（候选件只能进 components/candidates）")
    allowed = [
        CANDIDATES_ROOT.resolve(),
        (REPO / "gen" / "tmp").resolve(),
    ]
    if not any(resolved == a or a in resolved.parents for a in allowed):
        raise UsageError("候选件只能写到 components/candidates 或 gen/tmp，拒绝 %s" % resolved)


def build_candidate(comp: dict, ev: Evidence, out_root: Path, registry_sha: str,
                    spec_source: str) -> dict:
    verdict = probe(comp, ev)
    allowed, gate_reason = build_gate(verdict)
    if not allowed:
        reason_text = {
            "PROBE_NOT_GREEN": "probe 未全绿（缺 FP/连接器组合采样）→ 见 component_verdict.blockers",
            "SYNTHETIC_SAMPLE_ONLY": "该签名只有 synthetic 采样（verified_at 为空）：D-016 要求"
            "先由 G2 在 GUI 里真机确认 Pattern/conId 并回填 samples.json",
            "SAMPLE_PARTIAL": "samples.json 里没有同签名采样（只有同端子数的，差异见 sample.diff）"
            "：先按 D-016 登记，不许按端子数猜（D-014）",
            "MISSING_VERIFIED_SAMPLE": "samples.json 里没有该签名的采样：先按 D-016 登记",
            "SAMPLES_UNAVAILABLE": "samples.json 不可用：见 evidence.samples_json.error",
        }[gate_reason]
        return {"ok": False, "rc": EXIT_BLOCKED, "probe": verdict,
                "gate_reason": gate_reason, "reason": reason_text}
    donor = ev.find_combo(tuple((t["mapped_type"], t["direction"]) for t in verdict["terminal_verdicts"]))[0]

    cid = comp["id"]
    cdir = out_root / cid
    if cdir.exists():
        shutil.rmtree(cdir)
    src = cdir / "src"
    shutil.copytree(donor.root, src)

    main_xml = _find_main_xml(src)
    text = main_xml.read_text(encoding="utf-8")
    text = re.sub(r'(<Section Index="0" Name=")[^"]*(")', r"\g<1>%s.vi\g<2>" % cid, text, count=1)
    main_xml.write_text(text, encoding="utf-8")

    out_vi = cdir / (cid + ".vi")
    ok, output = _create_vi(main_xml, out_vi)
    if not ok:
        return {"ok": False, "rc": EXIT_BUILD_FAIL, "probe": verdict,
                "reason": "pylabview create 失败", "output": output[-1200:]}

    ir = _vi_ir(out_vi)
    if ir is None:
        return {"ok": False, "rc": EXIT_BUILD_FAIL, "probe": verdict, "reason": "vi_ir 无法读取产物"}
    conn = ir["connector"]
    checks = []
    checks.append({"check": "terminal_count", "expected": len(comp["terminals"]),
                   "actual": conn["terminal_count"],
                   "ok": conn["terminal_count"] == len(comp["terminals"])})
    # 签名是 (kind,direction) 多重集，与连接器端子槽位顺序/控件名无关（D-014）。
    # registry 声明顺序常与槽位顺序不同（如 util.elapsed_ms 首端子 conNum=11），
    # 逐位 zip 会把正确产物误判成 mismatch，故按多重集计数逐个核销。
    from collections import Counter

    want_pairs = Counter(
        (TYPE_MAP.get(t["type"], t["type"]), DIR_MAP[t["dir"]]) for t in comp["terminals"]
    )

    def _conn_kind(term: dict) -> str:
        """vi_ir 连接器端子类型归一到签名词表（裸 Cluster 需区分 Error Cluster）。"""
        kind = TYPE_MAP.get(str(term.get("type")), str(term.get("type")))
        if kind == "Cluster":
            children = [c.get("type") for c in ((term.get("type_tree") or {}).get("children") or [])]
            if children == ["Boolean", "NumInt32", "String"]:
                return "ErrorCluster"
            if str(term.get("name", "")).lower().startswith("error"):
                return "ErrorCluster"
        return kind

    got_pairs = Counter((_conn_kind(t), t["direction"]) for t in conn["terminals"])
    checks.append({
        "check": "signature_multiset",
        "expected": "|".join(sorted("%s:%s" % pair for pair in want_pairs.elements())),
        "actual": "|".join(sorted("%s:%s" % pair for pair in got_pairs.elements())),
        "ok": want_pairs == got_pairs,
    })
    pool = Counter(got_pairs)
    for t in comp["terminals"]:
        want_type = TYPE_MAP.get(t["type"], t["type"])
        want_dir = DIR_MAP[t["dir"]]
        key = (want_type, want_dir)
        matched = pool[key] > 0
        if matched:
            pool[key] -= 1
        checks.append({
            "check": "terminal:%s" % t["name"],
            "expected": {"type": want_type, "direction": want_dir},
            "actual": {"type": "<matched>" if matched else None, "direction": "<matched>" if matched else None},
            "ok": matched,
        })
    checks.append({"check": "connector_non_empty", "expected": "cons_total>0",
                   "actual": conn["cons_total"], "ok": (conn["cons_total"] or 0) > 0})
    ok = all(c["ok"] for c in checks)

    candidate = {
        "schema": SCHEMA,
        "id": cid,
        "name_zh": comp.get("name_zh"),
        "source_registry_sha": registry_sha,
        "source_spec": spec_source,
        "status": "candidate",
        "verified": False,
        "needs": "G2",
        "terminal_verdicts": verdict["terminal_verdicts"],
        "connector_source": {
            "donor": donor.source,
            "pattern": donor.pattern,
            "con_id": donor.con_id,
            "cons_total": donor.cons_total,
            "signature": [list(x) for x in donor.signature],
        },
        "vi": str(out_vi.relative_to(REPO)) if out_vi.is_relative_to(REPO) else str(out_vi),
        "vi_size": out_vi.stat().st_size,
        "golden_sha256": sha256_file(out_vi),
        "self_check": {"ok": ok, "checks": checks, "degradations": [d["code"] for d in ir["degradations"]]},
        "created_by": "tools/comp_fab.py",
        "limits": [
            "BD 逻辑未实现（候选件 = 端子/连接器正确的骨架，不含组件语义）",
            "未加载、未运行、未 golden（needs=G2）",
        ],
    }
    (cdir / "candidate.json").write_text(
        json.dumps(candidate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": ok, "rc": EXIT_OK if ok else EXIT_BUILD_FAIL, "candidate": candidate,
            "candidate_dir": str(cdir)}


# --------------------------------------------------------------------- CLI
def load_registry(path: Path = REGISTRY_PATH) -> tuple[dict, str]:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError("registry 不可用：%r" % (exc,)) from exc
    return doc, sha256_file(path)


def _select(doc: dict, args) -> list[dict]:
    comps = doc.get("components") or []
    if getattr(args, "spec", None):
        try:
            spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise UsageError("--spec 不可读/不可解析：%r" % (exc,)) from exc
        return [spec]
    if getattr(args, "id", None):
        hit = [c for c in comps if c.get("id") == args.id]
        if not hit:
            raise UsageError("未知组件 id %r" % (args.id,))
        return hit
    if getattr(args, "p0", False):
        return [c for c in comps if c.get("id") in P0_IDS]
    return comps


def _print_probe(rec: dict) -> None:
    comp = rec["component"]
    verdict = rec["component_verdict"]
    log("COMPONENT=%s name=%s terminals=%d connector=%s"
        % (comp["id"], comp["name_zh"], comp["terminal_count"], comp["connector"]))
    for tv in rec["terminal_verdicts"]:
        log("  TERM %-14s %-6s %-14s -> %-12s verdict=%s"
            % (tv["name"], tv["dir"], tv["type"], tv["mapped_type"], tv["verdict"]))
        for b in tv["blockers"]:
            log("    [%s] %s" % (b["code"], b["detail"]))
    log("COMP_FAB_STATUS=%s" % verdict["status"])
    for b in verdict["blockers"]:
        log("  [%s] %s" % (b["code"], b["detail"]))
    if verdict["combo_matches"]:
        m = verdict["combo_matches"][0]
        log("COMBO_SOURCE=%s pattern=%s conId=%s cons=%s"
            % (m["source"], m["pattern"], m["con_id"], m["cons_total"]))
    sample = verdict.get("sample") or {}
    log("SAMPLE_STATUS=%s signature=%s sample_vi=%s"
        % (sample.get("status"), sample.get("signature"), sample.get("sample_vi")))
    if sample.get("diff"):
        log("  SAMPLE_DIFF %s" % "；".join(sample["diff"])[:300])


def cmd_probe(args) -> int:
    ev = _evidence_for(args)
    doc, _sha = load_registry()
    comps = _select(doc, args)
    recs = [probe(c, ev) for c in comps]
    if args.json:
        print(json.dumps({"schema": SCHEMA, "components": recs}, ensure_ascii=False, indent=2))
    else:
        for rec in recs:
            _print_probe(rec)
            log("")
    return EXIT_OK


def _evidence_for(args) -> Evidence:
    """CLI 统一构造 Evidence（--samples 可指向测试用登记表）。"""
    path = getattr(args, "samples", None)
    return Evidence(samples_path=Path(path) if path else None)


def cmd_matrix(args) -> int:
    ev = _evidence_for(args)
    doc = matrix(ev)
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return EXIT_OK
    log("TYPE_MATRIX (7 types x 4 capabilities; evidence = path:line or sample)")
    for lv_type in MATRIX_TYPES:
        row = doc["types"][lv_type]
        log("  %-14s fp_construct=%-5s fp_sample=%-5s tunnel=%-5s terminal_declare=%-5s connector_copy=%s"
            % (lv_type, row["fp_construct"]["ok"], row["fp_sample"]["ok"],
               row["tunnel"]["ok"], row["terminal_declare"]["ok"], row["connector_copy"]["ok"]))
    return EXIT_OK


def cmd_build(args) -> int:
    ev = _evidence_for(args)
    doc, sha = load_registry()
    spec_source = args.spec or "components/registry.json"
    comps = _select(doc, args)
    out_root = Path(args.out).resolve() if args.out else CANDIDATES_ROOT
    _guard_out_root(out_root)
    results = []
    for comp in comps:
        res = build_candidate(comp, ev, out_root, sha, spec_source)
        results.append(res)
        if not args.json:
            if res["ok"]:
                log("CANDIDATE=%s dir=%s" % (res["candidate"]["id"], res["candidate_dir"]))
                for c in res["candidate"]["self_check"]["checks"]:
                    log("  SELFCHECK %-24s ok=%s expected=%s actual=%s"
                        % (c["check"], c["ok"], c["expected"], c["actual"]))
            else:
                log("COMP_FAB_BUILD=BLOCKED rc=%d gate=%s reason=%s"
                    % (res["rc"], res.get("gate_reason"), res.get("reason")))
    if args.json:
        print(json.dumps({"schema": SCHEMA, "results": [r for r in results]}, ensure_ascii=False, indent=2))
    ok = [r for r in results if r["ok"]]
    blocked = [r for r in results if not r["ok"] and r["rc"] == EXIT_BLOCKED]
    failed = [r for r in results if not r["ok"] and r["rc"] != EXIT_BLOCKED]
    if failed:
        log("COMP_FAB=%d/%d BUILT, %d BLOCKED, %d FAILED"
            % (len(ok), len(results), len(blocked), len(failed)))
        return EXIT_BUILD_FAIL
    if blocked:
        log("COMP_FAB=%d/%d BUILT, %d BLOCKED（需 GUI 采样；见 probe 的 sampling_spec）"
            % (len(ok), len(results), len(blocked)))
        return EXIT_BLOCKED
    if not args.json:
        log("COMP_FAB=%d/%d BUILT" % (len(ok), len(results)))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M4-a 离线组件制造能力探针/候选件装配器（零 COM）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_probe = sub.add_parser("probe", help="逐端子判定离线可造性")
    p_probe.add_argument("--id", default=None, help="单个组件 id")
    p_probe.add_argument("--p0", action="store_true", help="只查 P0 6 个组件")
    p_probe.add_argument("--spec", default=None, help="用外部组件 spec JSON（测试用）")
    p_probe.add_argument("--samples", default=None, help="samples.json 路径（默认 components/samples.json）")
    p_probe.add_argument("--json", action="store_true")
    p_probe.set_defaults(func=cmd_probe)

    p_matrix = sub.add_parser("matrix", help="类型能力矩阵（7 类 × 4 能力）")
    p_matrix.add_argument("--samples", default=None)
    p_matrix.add_argument("--json", action="store_true")
    p_matrix.set_defaults(func=cmd_matrix)

    p_build = sub.add_parser("build", help="为 probe 全绿的组件装配候选 VI")
    p_build.add_argument("--id", default=None)
    p_build.add_argument("--p0", action="store_true")
    p_build.add_argument("--spec", default=None)
    p_build.add_argument("--samples", default=None)
    p_build.add_argument("--out", default=None, help="候选件根目录（默认 components/candidates）")
    p_build.add_argument("--json", action="store_true")
    p_build.set_defaults(func=cmd_build)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        print("ERROR: %s（rc=%d）" % (exc, EXIT_USAGE), file=sys.stderr)
        return EXIT_USAGE
    except RegistryError as exc:
        print("ERROR: %s（rc=%d）" % (exc, EXIT_REGISTRY), file=sys.stderr)
        return EXIT_REGISTRY


if __name__ == "__main__":
    sys.exit(main())
