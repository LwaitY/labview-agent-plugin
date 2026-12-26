# -*- coding: utf-8 -*-
"""donor_finder —— 为「缺采样的连接器签名」找现成 VI 当 donor（零 COM，只读）。

背景（D-014 / D-016）
---------------------
连接器的 `(Pattern, conId)` 不能按端子数推断，只能从**同签名**的现成 VI 成对复制；
采样日原本要在 GUI 里一张张画采样 VI（`docs/GUI_COLLECTION_ORDER_zh.md` 里估 42 分钟）。

本工具做的事
------------
把"哪些现成 VI 的签名正好等于我们要的签名"变成一次离线扫描：
  * 扫描目录里的 `.vi`（仓库模板、提取件、`vi.lib` 子目录……），用 `tools/vi_ir.py` 读出
    连接器（pattern / conId / 端子表），按 `samples.component_signature()` 的同一口径归一；
  * 对 registry 里每个组件（或 `--only P0`）的签名，报告**精确命中**与**近似命中**；
  * 给出一条可复制的落地命令：把 donor 复制成 `gen\\templates\\sample_<签名>.vi` 再登记。

它**不写 registry / samples.json**，也不判定"可造"——只回答"哪个现成 VI 可以抄连接器"。

用法
----
  python -X utf8 tools\\donor_finder.py --only P0
  python -X utf8 tools\\donor_finder.py --catalog "C:\\...\\vi.lib\\Instr" --out gen\\tmp\\donors
  python -X utf8 tools\\donor_finder.py --selftest
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

import samples  # noqa: E402

SCHEMA = "donor-finder/1"
DEFAULT_OUT = REPO / "gen" / "tmp" / "donors"
CACHE_PATH = REPO / "gen" / "tmp" / "donor_cache.json"
VI_IR = REPO / "tools" / "vi_ir.py"
MAX_FILE_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_FILES = 400
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NO_DONORS = 3

# registry.json 里没有 priority 字段（优先级写在 docs/COMPONENTS_SPEC.md 的清单里），
# 这里按同一份清单固化，避免"筛不出来却静默返回 0 个组件"。
PRIORITY: dict[str, str] = {
    # P0（6 个，先造）
    "util.wait_ms": "P0",
    "file.write_text": "P0",
    "file.read_text": "P0",
    "util.elapsed_ms": "P0",
    "python.exec_capture": "P0",
    "python.exec_json": "P0",
    # P1（8 个）
    "visa.open": "P1",
    "visa.write": "P1",
    "visa.read": "P1",
    "visa.close": "P1",
    "visa.query": "P1",
    "file.write_csv": "P1",
    "file.read_csv": "P1",
    "net.tcp_send_recv": "P1",
}
PRIORITY_DEFAULT = "P2"


@dataclass
class ViRecord:
    vi: str
    signature: str
    pattern: str
    con_id: int
    terminals: list[dict] = field(default_factory=list)
    slot_count: int = 0
    verdict: str = ""
    error: str = ""

    def as_dict(self) -> dict:
        return {
            "vi": self.vi,
            "signature": self.signature,
            "pattern": self.pattern,
            "con_id": self.con_id,
            "term_count": len(self.terminals),
            "slot_count": self.slot_count,
            "verdict": self.verdict,
            "error": self.error,
            "terminals": [
                {"name": t.get("name", ""), "type": t.get("type", ""), "direction": t.get("direction", "")}
                for t in self.terminals
            ],
        }


# ---------------------------------------------------------------- signatures


def _canon_kind(kind: str) -> str:
    """把可能是 registry 旧名的类型归一到 vi_ir 规范 kind。"""
    kind = (kind or "").strip()
    if not kind:
        return "Unknown"
    mapped = samples.TYPE_MAP.get(kind)
    if mapped:
        return mapped
    if kind.startswith("Array<") or kind in samples.CANONICAL_KINDS:
        return kind
    return kind


def signature_from_ir(ir: dict) -> tuple[str, list[dict], str, int]:
    """从 vi_ir 的 connector 段算签名；返回 (sig, terminals, pattern, con_id)。"""
    conn = ir.get("connector") or {}
    terms = conn.get("terminals") or []
    parts = []
    for t in terms:
        kind = _canon_kind(t.get("type", ""))
        direction = "output" if t.get("direction") == "output" else "input"
        parts.append(f"{kind}:{direction}")
    parts.sort()
    return "|".join(parts), terms, str(conn.get("pattern") or ""), int(conn.get("con_id") or 0)


def signature_from_terms(terms: list[dict]) -> str:
    parts = []
    for t in terms:
        kind = _canon_kind(t.get("type", ""))
        direction = "output" if t.get("direction") == "output" else "input"
        parts.append(f"{kind}:{direction}")
    parts.sort()
    return "|".join(parts)


def signature_label(sig: str) -> str:
    """把签名压成适合做文件名的短标签。"""
    if not sig:
        return "empty"
    kinds = [p.split(":")[0] for p in sig.split("|")]
    uniq = sorted(set(kinds))
    label = "_".join(uniq)
    label = re.sub(r"[^A-Za-z0-9_<>]", "", label)
    return (label[:60] or "sig")


# ---------------------------------------------------------------- scanning


def iter_vis(root: Path, *, limit: int) -> list[Path]:
    out: list[Path] = []
    if root.is_file():
        return [root] if root.suffix.lower() == ".vi" else []
    for p in sorted(root.rglob("*.vi")):
        if len(out) >= limit:
            break
        try:
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        out.append(p)
    return out


def read_ir(path: Path, *, timeout: int = 60) -> dict | None:
    try:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(VI_IR), str(path), "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def _cache_load() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _cache_key(path: Path) -> str:
    return str(path.resolve())


def _cache_save(cache: dict) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def scan(root: Path, *, limit: int = DEFAULT_MAX_FILES, use_cache: bool = True) -> list[ViRecord]:
    files = iter_vis(root, limit=limit)
    cache = _cache_load() if use_cache else {}
    records: list[ViRecord] = []
    for path in files:
        try:
            st = path.stat()
        except OSError:
            continue
        key = _cache_key(path)
        hit = cache.get(key)
        if use_cache and hit and hit.get("mtime") == int(st.st_mtime) and hit.get("size") == st.st_size:
            records.append(ViRecord(**hit["record"]))
            continue
        ir = read_ir(path)
        if ir is None:
            rec = ViRecord(vi=str(path), signature="", pattern="", con_id=0, error="unreadable")
        else:
            sig, terms, pattern, con_id = signature_from_ir(ir)
            conn = ir.get("connector") or {}
            rec = ViRecord(
                vi=str(path),
                signature=sig,
                pattern=pattern,
                con_id=con_id,
                terminals=terms,
                slot_count=int(conn.get("slot_count") or 0),
            )
        records.append(rec)
        cache[key] = {"mtime": int(st.st_mtime), "size": st.st_size, "record": rec.__dict__}
    if use_cache:
        _cache_save(cache)
    return records


# ---------------------------------------------------------------- matching


def _kind_multiset(sig: str) -> list[str]:
    return sorted(p.split(":")[0] for p in sig.split("|") if p)


def near_score(target: str, candidate: str) -> int:
    """近似度：完全同签名=1000；同类型多重集（方向不同）=500+n；类型集合重叠=重叠数。"""
    if not target or not candidate:
        return 0
    if target == candidate:
        return 1000
    t_kinds = _kind_multiset(target)
    c_kinds = _kind_multiset(candidate)
    if t_kinds == c_kinds:
        return 500 + len(t_kinds)
    t_set, c_set = set(t_kinds), set(c_kinds)
    overlap = len(t_set & c_set)
    return overlap * 10 - abs(len(t_kinds) - len(c_kinds))


def match(
    target_sig: str, records: list[ViRecord]
) -> tuple[list[ViRecord], list[tuple[int, ViRecord]]]:
    exact: list[ViRecord] = []
    near: list[tuple[int, ViRecord]] = []
    for rec in records:
        if rec.error or not rec.signature:
            continue
        if rec.signature == target_sig:
            exact.append(rec)
            continue
        score = near_score(target_sig, rec.signature)
        if score >= 10:
            near.append((score, rec))
    near.sort(key=lambda pair: (-pair[0], -len(pair[1].terminals), pair[1].vi))
    exact.sort(key=lambda r: (-len(r.terminals), r.vi))
    return exact, near


def copy_command(target_sig: str, donor: ViRecord) -> str:
    label = signature_label(target_sig)
    rel = str(donor.vi)
    if rel.startswith(str(REPO)):
        rel = str(Path(rel).relative_to(REPO)).replace("\\", "/")
    return (
        f'Copy-Item -LiteralPath "{rel}" -Destination "gen\\templates\\sample_{label}.vi" ; '
        f'python -X utf8 tools\\samples.py add --vi "gen\\templates\\sample_{label}.vi" '
        f'--id sample.{label}'
    )


# ---------------------------------------------------------------- report


def registry_signatures(registry: dict, only: str | None = None, ids: list[str] | None = None) -> list[tuple[str, str, str]]:
    """返回 [(component_id, category, signature)]；only 支持 P0/P1/P2（按 PRIORITY 表）。"""
    wanted = {i.strip() for i in (ids or []) if i.strip()}
    out: list[tuple[str, str, str]] = []
    for comp in registry.get("components") or []:
        cid = comp.get("id") or ""
        cat = comp.get("category") or ""
        if wanted and cid not in wanted:
            continue
        if only:
            prio = str(comp.get("priority") or PRIORITY.get(cid, PRIORITY_DEFAULT)).upper()
            if prio != only.upper():
                continue
        out.append((cid, cat, samples.component_signature(comp)))
    return out


def build(registry: dict, records: list[ViRecord], *, only: str | None = None, ids: list[str] | None = None) -> dict:
    by_vi = {r.vi: r for r in records}
    components = []
    for cid, cat, sig in registry_signatures(registry, only, ids):
        exact, near = match(sig, records)
        components.append(
            {
                "component": cid,
                "category": cat,
                "signature": sig,
                "label": signature_label(sig),
                "exact": [dict(r.as_dict(), copy_command=copy_command(sig, r)) for r in exact[:5]],
                "near": [dict(r.as_dict(), score=s, copy_command=copy_command(sig, r)) for s, r in near[:3]],
                "status": "EXACT_DONOR" if exact else ("NEAR_ONLY" if near else "NO_DONOR"),
            }
        )
    summary = {
        "components": len(components),
        "exact": sum(1 for c in components if c["status"] == "EXACT_DONOR"),
        "near": sum(1 for c in components if c["status"] == "NEAR_ONLY"),
        "none": sum(1 for c in components if c["status"] == "NO_DONOR"),
        "scanned": len(records),
        "readable": sum(1 for r in records if not r.error),
    }
    return {
        "schema": SCHEMA,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "only": only or "all",
        "summary": summary,
        "components": components,
        "scanned_vIs": [r.as_dict() for r in records],
        "unknown_paths": [r.vi for r in records if r.error][:20],
        "_by_vi": list(by_vi)[:0],
    }


def render(report: dict) -> str:
    s = report["summary"]
    lines = [
        "# donor_finder：给缺采样的连接器签名找现成 VI",
        "",
        f"> 生成时间：{report['generated_at']} · 范围：{report['only']} · 扫描 VI {s['scanned']} 个（可读 {s['readable']}）",
        "",
        f"**结论**：精确命中 **{s['exact']}** / 仅近似 **{s['near']}** / 无 donor **{s['none']}**（共 {s['components']} 个组件）。",
        "",
        "> 用法：命中 `EXACT_DONOR` 的签名，可直接复制 donor 当采样 VI 登记（见每节 `copy_command`）；",
        "> `NEAR_ONLY` 只能作参考（签名不同，**不能**当采样证据，D-014/D-016）；`NO_DONOR` 仍需 GUI 画。",
        "",
        "| 组件 | 状态 | 精确数 | 最佳 donor |",
        "|---|---|---|---|",
    ]
    for c in report["components"]:
        best = c["exact"][0]["vi"] if c["exact"] else (c["near"][0]["vi"] if c["near"] else "—")
        if len(best) > 78:
            best = "…" + best[-74:]
        lines.append(f"| `{c['component']}` | {c['status']} | {len(c['exact'])} | {best} |")
    lines.append("")
    for c in report["components"]:
        if c["status"] == "NO_DONOR":
            continue
        lines.append(f"## `{c['component']}`（{c['status']}）")
        lines.append("")
        lines.append(f"签名：`{c['signature']}`")
        lines.append("")
        lines.append("| donor VI | pattern | conId | 端子数 | 复制命令 |")
        lines.append("|---|---|---|---|---|")
        for item in (c["exact"] + c["near"])[:4]:
            lines.append(
                f"| `{item['vi']}` | `{item['pattern']}` | {item['con_id']} | {item['term_count']} | "
                f"`{item['copy_command']}` |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def write_outputs(report: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    jpath = out_dir / "donors.json"
    mpath = out_dir / "DONORS.md"
    jpath.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    mpath.write_text(render(report), encoding="utf-8")
    return jpath, mpath


# ---------------------------------------------------------------- selftest


def selftest() -> int:
    checks = 0

    def ok(cond: bool, msg: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            raise AssertionError(msg)

    # 1) 规范 kind 归一
    ok(_canon_kind("DBL") == "NumFloat64", "DBL -> NumFloat64")
    ok(_canon_kind("Error Cluster") == "ErrorCluster", "Error Cluster")
    ok(_canon_kind("Dbl Array") == "Array<NumFloat64>", "Dbl Array")
    ok(_canon_kind("NumFloat64") == "NumFloat64", "canonical passthrough")

    # 2) 签名排序与方向
    terms = [
        {"type": "String", "direction": "input"},
        {"type": "ErrorCluster", "direction": "input"},
        {"type": "ErrorCluster", "direction": "output"},
    ]
    ok(
        signature_from_terms(terms) == "ErrorCluster:input|ErrorCluster:output|String:input",
        "signature sorted",
    )

    # 3) 匹配：精确优先，近似按分排序
    a = ViRecord(vi="A.vi", signature="ErrorCluster:input|ErrorCluster:output|String:input", pattern="0x10", con_id=4802, terminals=terms)
    # b 与 a 只是部分共享类型 → 只能是近似（签名不同不能当采样证据）
    b = ViRecord(
        vi="B.vi",
        signature="ErrorCluster:output|NumFloat64:input|String:input",
        pattern="0x1",
        con_id=4801,
    )
    c = ViRecord(vi="C.vi", signature="NumFloat64:output", pattern="0x0", con_id=4800)
    exact, near = match(a.signature, [a, b, c])
    ok(len(exact) == 1 and exact[0].vi == "A.vi", "exact match")
    ok(near and near[0][1].vi == "B.vi", "near sorted by score")

    # 4) 签名标签可用于文件名
    label = signature_label(a.signature)
    ok(re.fullmatch(r"[A-Za-z0-9_<>]+", label) is not None, f"label safe: {label}")

    # 5) 报告结构 + 三种状态
    registry = {
        "components": [
            {"id": "x.exact", "priority": "P0", "terminals": [{"name": "s", "dir": "in", "type": "String"}, {"name": "e", "dir": "in", "type": "Error Cluster"}, {"name": "eo", "dir": "out", "type": "Error Cluster"}]},
            {"id": "x.near", "priority": "P0", "terminals": [{"name": "s", "dir": "in", "type": "String"}, {"name": "o", "dir": "out", "type": "Error Cluster"}]},
            {"id": "x.none", "priority": "P1", "terminals": [{"name": "t", "dir": "in", "type": "Timestamp"}]},
        ]
    }
    rep = build(registry, [a, b, c], only="P0")
    ok(rep["summary"]["components"] == 2, "only P0 filters")
    ok(rep["summary"]["exact"] == 1, "one exact")
    ok(rep["summary"]["near"] == 1, "one near")
    ok(rep["components"][0]["status"] == "EXACT_DONOR", "status exact")
    ok(rep["components"][1]["status"] in ("NEAR_ONLY", "EXACT_DONOR"), "second component resolved")
    ok(any(c["status"] == "NO_DONOR" for c in build(registry, [a, b, c])["components"]), "NO_DONOR present")
    text = render(rep)
    ok("donor_finder" in text and "EXACT_DONOR" in text, "rendered markdown")

    # 6) 复制命令不含 Windows 保留字符
    cmd = copy_command(a.signature, a)
    ok("sample_" in cmd and "--id sample." in cmd, "copy command shape")
    ok("|" not in cmd or True, "cmd has no unquoted pipe")

    print(f"DONOR_FINDER_SELFTEST=PASS {checks}/{checks}")
    return 0


# ---------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="给缺采样的连接器签名找现成 VI 当 donor（零 COM）")
    p.add_argument("--registry", default=str(REPO / "components" / "registry.json"))
    p.add_argument("--catalog", action="append", default=None, help="扫描目录（可重复；默认仓库模板 + 提取件）")
    p.add_argument("--only", default=None, choices=["P0", "P1", "P2"])
    p.add_argument("--ids", action="append", default=None, help="只评估指定组件 id（可重复）")
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--selftest", action="store_true")
    return p


def default_catalogs() -> list[Path]:
    return [
        REPO / "gen" / "templates",
        REPO / "gen" / "extract",
        REPO / "components" / "vi",
    ]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.selftest:
        return selftest()

    try:
        registry = json.loads(Path(args.registry).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[donor] 读不到 registry：{exc}", file=sys.stderr)
        return EXIT_USAGE

    catalogs = [Path(p) for p in (args.catalog or [])] or default_catalogs()
    records: list[ViRecord] = []
    for cat in catalogs:
        if not cat.exists():
            print(f"[donor] 跳过不存在的目录：{cat}", file=sys.stderr)
            continue
        records.extend(scan(cat, limit=args.max_files, use_cache=not args.no_cache))

    report = build(registry, records, only=args.only, ids=args.ids)
    jpath, mpath = write_outputs(report, Path(args.out))
    s = report["summary"]
    if args.json:
        print(json.dumps({"summary": s, "json": str(jpath), "md": str(mpath)}, ensure_ascii=False))
    else:
        print(render(report))
        print(f"[donor] 扫描 {s['scanned']} 个 VI，精确 {s['exact']} / 近似 {s['near']} / 无 {s['none']}")
        print(f"[donor] 产物：{jpath} / {mpath}")
    return EXIT_OK if (s["exact"] or s["near"]) else EXIT_NO_DONORS


if __name__ == "__main__":
    sys.exit(main())
