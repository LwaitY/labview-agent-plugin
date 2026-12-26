#!/usr/bin/env python3
"""subvi_nt_term_audit — subvi_gen 任意端子数（N 端子）BD 装配就绪度审计（零 COM、只读）

回答 task-34 的三问（证据全部来自仓内文件，不执行 LabVIEW）：
  Q1 子 VI 调用块的「端子数无关」能力：类型闭包导入 / 堆槽与类型槽 / LIvi+VIVI / LIbd+IUVI
     哪些是泛化的、哪些写死（FP 控件 uid 62/89/203、TermMap 语义角色、2 端点连线、数值常量）
  Q2 现成 iUse donor 的端子数分布 —— 哪些端子数能直接复用块、哪些必须先人工采 donor
  Q3 未接线的端子（error cluster 线先不接）在 GUI 样本里是否常见（→ 结构合法性线索）

用法（本仓约定用 venv 解释器）：
  gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\subvi_nt_term_audit.py
  ... --refs gen\\scan\\refs --json
  ... --callee gen\\out\\batch_subvi_call3_callee.vi     # 按被调 VI 的连接器算所需端子数
  ... --require-arity 11                                  # CI 断言（无 donor 时 rc=4）
  ... -o gen\\tmp\\subvi_nt_term_audit.json

退出码：0 审计通过 · 2 用法/输入错误 · 4 存在缺口（--require-arity 无 donor）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_REFS = REPO / "gen" / "scan" / "refs"
DEFAULT_SUBVI_GEN = REPO / "gen" / "scripts" / "subvi_gen.py"

SCHEMA_VERSION = 1

# 端子方向位：0x8000 = 输入侧（0x9000 亦为输入），无该位 = 输出侧（如 0x1000=4096）
FLAG_INPUT = 0x8000

# 与 subvi_gen 的契约（name, 正则, kind, 说明）；必须各命中一次，否则 rc=4
GEN_CONTRACT = (
    ("arity check", r"len\(term_info\)\s*!=\s*len\(conn_children\)", "generic",
     "调用块端子数必须等于连接器端子数（:214-216）"),
    ("type closure", r"collect_import_order\(", "generic",
     "callee 类型闭包后序遍历导入（:107/:173）"),
    ("vctp spans", r"vctp_def_spans\(", "generic",
     "VCTP 定义 span 解析（:82）"),
    ("slot loop", r"for k, t in enumerate\(term_info\)", "generic",
     "每个端子一个堆槽（:244-263）"),
    ("connector slot", r"slot_base \+ len\(term_info\)", "generic",
     "末尾追加连接器 Function 槽（:262-263）"),
    ("livi relink", r"_relink\(", "generic",
     "LIvi/VIVI 链接改写（:375-433）"),
    ("li bd/uvi", r"LinkOffsetList", "generic",
     "LIbd/IUVI 调用点偏移=节点 uid（:435-456）"),
    ("term map default", r'term_map\s*or\s*\{"out":\s*0,\s*"in_a":\s*2,\s*"in_b":\s*3\}',
     "hardcoded", "角色→块内端子下标写死 3 端子语义（:149）"),
    ("fp uid out", r'\(tterm\("out"\),\s*203\)', "hardcoded",
     "输出 FP 端子 uid 写死 203（:319/:323/:327）"),
    ("fp uid in", r'\(62,\s*tterm\("in_a"\)\)', "hardcoded",
     "输入 FP 端子 uid 写死 62/89（:325-326）"),
    ("two endpoint wire", r"make_signal_lines\(", "hardcoded",
     "每条线固定 2 端点、无扇出/无 error 线（:312-328）"),
    ("numeric const", r'"const":\s*float\(cv\)', "hardcoded",
     "常量只支持数值 F64（:296-310）"),
)

TD_TERM_RE = re.compile(
    r'<SL__arrayElement class="term" uid="(\d+)">(.*?)</SL__arrayElement>', re.S)
SIGNAL_RE = re.compile(
    r'<SL__arrayElement class="signal" uid="(\d+)">\s*<termList elements="\d+">'
    r'(.*?)</termList>', re.S)
ENDPOINT_RE = re.compile(r'<SL__arrayElement uid="(\d+)" />')
IUSE_RE = re.compile(r'class="(iUse|polyIUse)" uid="(\d+)"')


class AuditError(RuntimeError):
    """输入不可用（路径/格式），对应退出码 2。"""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:  # noqa: PERF203 - 只读审计，直接折成用法错误
        raise AuditError(f"读取失败: {path} ({exc})") from exc


def find_block_bounds(lines: list[str], uid: int) -> tuple[int, int] | None:
    """定位 uid 的 SL__arrayElement 块行号（优先复用 gen/scripts/clip_add_prim.find_block）。"""
    try:
        sys.path.insert(0, str(REPO / "gen" / "scripts"))
        from clip_add_prim import find_block  # type: ignore
    except Exception:  # noqa: BLE001 - 允许退化为本地平衡扫描
        find_block = None
    if find_block is not None:
        try:
            return find_block(lines, uid)
        except Exception:  # noqa: BLE001
            return None
    text = "\n".join(lines)
    match = re.search(rf'<SL__arrayElement class="[A-Za-z]+" uid="{uid}">', text)
    if not match:
        return None
    depth = 0
    for tok in re.finditer(r"<SL__arrayElement\b[^>]*?/?>|</SL__arrayElement>", text[match.start():]):
        raw = tok.group(0)
        if raw.startswith("</"):
            depth -= 1
            if depth == 0:
                end = match.start() + tok.end()
                return text.count("\n", 0, match.start()), text.count("\n", 0, end)
        elif raw.endswith("/>"):
            continue
        else:
            depth += 1
    return None


def parse_donors(bdh: Path) -> list[dict]:
    """解析一个 BDHb.xml 里所有 iUse/polyIUse 块的端子表（arity/paramIdx/方向/接线状态）。"""
    text = _read(bdh)
    lines = text.split("\n")
    wired: set[int] = set()
    for sig in SIGNAL_RE.finditer(text):
        wired.update(int(x) for x in ENDPOINT_RE.findall(sig.group(2)))
    out: list[dict] = []
    for match in IUSE_RE.finditer(text):
        uid = int(match.group(2))
        bounds = find_block_bounds(lines, uid)
        if bounds is None:
            continue
        block = "\n".join(lines[bounds[0]:bounds[1] + 1])
        terms = []
        for term_uid, body in TD_TERM_RE.findall(block):
            pidx = re.search(r"<paramIdx>(\d+)</paramIdx>", body)
            flags = re.search(r"<objFlags>(\d+)</objFlags>", body)
            terms.append({
                "term_uid": int(term_uid),
                "param_idx": int(pidx.group(1)) if pidx else 0,
                "obj_flags": int(flags.group(1)) if flags else None,
                "wired": int(term_uid) in wired,
            })
        conn_tm = re.search(r"<connectorTM>TypeID\((\d+)\)</connectorTM>", block)
        labels = re.findall(r'<text>"([^"]*)"</text>', block)
        type_ids = {int(x) for x in re.findall(r"<TypeID>(\d+)</TypeID>", block)}
        param_order = [t["param_idx"] for t in terms]
        out.append({
            "ref": bdh.parent.name,
            "uid": uid,
            "kind": match.group(1),
            "label": labels[0] if labels else "",
            "arity": len(terms),
            "connector_tm": int(conn_tm.group(1)) if conn_tm else None,
            "terms": terms,
            "param_idx_ascending": param_order == sorted(param_order),
            "param_idx_complete": (
                sorted(param_order) == list(range(len(terms)))
            ),
            "type_id_count": len(type_ids),
            "unwired_inputs": sum(
                1 for t in terms
                if not t["wired"] and (t["obj_flags"] or 0) & FLAG_INPUT
            ),
            "unwired_outputs": sum(
                1 for t in terms
                if not t["wired"] and not (t["obj_flags"] or 0) & FLAG_INPUT
            ),
        })
    return out


def donor_inventory(refs: Path) -> list[dict]:
    if not refs.is_dir():
        raise AuditError(f"--refs 不是目录: {refs}")
    donors: list[dict] = []
    for sub in sorted(p for p in refs.iterdir() if p.is_dir()):
        bdh = sub / "main_BDHb.xml"
        if bdh.is_file():
            donors.extend(parse_donors(bdh))
    if not donors:
        raise AuditError(f"{refs} 下没有可解析的 main_BDHb.xml")
    return donors


def static_contract(src: Path) -> list[dict]:
    """在 subvi_gen.py 中核对「泛化 / 写死」契约；返回命中情况。"""
    if not src.is_file():
        raise AuditError(f"--subvi-gen 不存在: {src}")
    lines = _read(src).split("\n")
    result = []
    for name, pattern, kind, why in GEN_CONTRACT:
        hit = None
        for idx, line in enumerate(lines, 1):
            if re.search(pattern, line):
                hit = {"line": idx, "snippet": line.strip()}
                break
        result.append({
            "name": name,
            "kind": kind,
            "why": why,
            "found": hit is not None,
            "line": hit["line"] if hit else None,
            "snippet": hit["snippet"] if hit else None,
        })
    return result


def callee_arity(vi: Path) -> dict:
    """按被调 VI 的连接器算所需端子数（复用 tools/vi_ir.py，只读）。"""
    if not vi.is_file():
        raise AuditError(f"--callee 不存在: {vi}")
    if vi.suffix.lower() not in (".vi", ".vit", ".ctl", ".ctt"):
        raise AuditError(f"--callee 需要 .vi: {vi}")
    sys.path.insert(0, str(REPO / "tools"))
    import vi_ir  # type: ignore  # 只读复用，禁止修改该文件

    ir = vi_ir.analyze(vi)
    conn = ir.get("connector") or {}
    return {
        "vi": str(vi),
        "vi_name": ir.get("vi_name"),
        "pattern": conn.get("pattern"),
        "con_id": conn.get("con_id"),
        "slot_count": conn.get("slot_count"),
        "terminal_count": conn.get("terminal_count"),
        "terminal_types": [t.get("type") for t in conn.get("terminals") or []],
        "direction": [t.get("direction") for t in conn.get("terminals") or []],
    }


def assess(donors: list[dict], arity: int | None) -> dict:
    by_arity: dict[int, list[dict]] = {}
    for d in donors:
        by_arity.setdefault(d["arity"], []).append(d)
    arities = sorted(by_arity)
    usable = {
        a: [d for d in by_arity[a] if d["param_idx_complete"] and d["param_idx_ascending"]]
        for a in arities
    }
    verdict = "NO_ARITY"
    route = ""
    if arity is not None:
        if arity in usable and usable[arity]:
            verdict = "DONOR_AVAILABLE"
            route = "donor swap: subvi_gen.build(..., donor_uid=<uid>, donor_dir=<ref>)"
        else:
            verdict = "NO_DONOR"
            route = "G2: 在 LabVIEW 里摆一个 N 端子调用节点后提取 donor（gen/scan/refs/iuseN）"
    return {
        "donor_arities": arities,
        "usable_arities": sorted(a for a in usable if usable[a]),
        "donor_count": len(donors),
        "donors_per_arity": {str(a): len(by_arity[a]) for a in arities},
        "required_arity": arity,
        "verdict": verdict,
        "route": route,
        "unwired_terminal_samples": sum(
            1 for d in donors if d["unwired_inputs"] or d["unwired_outputs"]
        ),
        "unwired_input_total": sum(d["unwired_inputs"] for d in donors),
        "unwired_output_total": sum(d["unwired_outputs"] for d in donors),
    }


def build_report(args) -> dict:
    refs = Path(args.refs)
    donors = donor_inventory(refs)
    contract = static_contract(Path(args.subvi_gen))
    callee = callee_arity(Path(args.callee)) if args.callee else None
    arity = args.require_arity
    if arity is None and callee and callee.get("terminal_count") is not None:
        arity = int(callee["terminal_count"])
    summary = assess(donors, arity)
    missing = [c["name"] for c in contract if not c["found"]]
    hardcoded = [c for c in contract if c["kind"] == "hardcoded"]
    ready = summary["verdict"] in ("NO_ARITY", "DONOR_AVAILABLE") and not missing
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "subvi_nt_term_audit",
        "inputs": {
            "refs": str(refs),
            "subvi_gen": str(Path(args.subvi_gen)),
            "callee": str(Path(args.callee)) if args.callee else None,
        },
        "status": "PASS" if ready else "GAP",
        "summary": summary,
        "callee": callee,
        "contract": contract,
        "contract_missing": missing,
        "hardcoded_count": len(hardcoded),
        "generic_count": sum(1 for c in contract if c["kind"] == "generic"),
        "donors": donors,
    }


def render(doc: dict) -> str:
    s = doc["summary"]
    lines = [
        f"SUBVI_NTERM_AUDIT={doc['status']}",
        f"REF_FILES_DONORS={s['donor_count']}",
        f"DONOR_ARITIES={','.join(str(a) for a in s['donor_arities'])}",
        f"USABLE_ARITIES={','.join(str(a) for a in s['usable_arities'])}",
        "DONORS_PER_ARITY=" + ",".join(
            f"{k}:{v}" for k, v in s["donors_per_arity"].items()),
        f"UNWIRED_TERMINAL_SAMPLES={s['unwired_terminal_samples']}"
        f" (in={s['unwired_input_total']}, out={s['unwired_output_total']})",
        f"REQUIRED_ARITY={s['required_arity']}",
        f"VERDICT={s['verdict']}",
        f"ROUTE={s['route'] or '-'}",
        f"CONTRACT=generic:{doc['generic_count']},hardcoded:{doc['hardcoded_count']}"
        f",missing:{len(doc['contract_missing'])}",
    ]
    for item in doc["contract"]:
        if not item["found"]:
            lines.append(f"CONTRACT_MISSING={item['name']}")
    if doc.get("callee"):
        c = doc["callee"]
        lines.append(
            f"CALLEE={c.get('vi_name')} pattern={c.get('pattern')}"
            f" slots={c.get('slot_count')} terminals={c.get('terminal_count')}")
    lines.append("ROW_HEADER=ref,uid,label,arity,param_ok,unwired_in,unwired_out")
    for d in doc["donors"]:
        lines.append(
            f"ROW={d['ref']},{d['uid']},{d['label']},{d['arity']},"
            f"{int(d['param_idx_complete'] and d['param_idx_ascending'])},"
            f"{d['unwired_inputs']},{d['unwired_outputs']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="subvi_nt_term_audit",
        description="subvi_gen N 端子 BD 装配就绪度审计（只读、零 COM）")
    parser.add_argument("--refs", default=str(DEFAULT_REFS), help="iUse donor 提取根目录")
    parser.add_argument("--subvi-gen", default=str(DEFAULT_SUBVI_GEN), help="被审计的生成器")
    parser.add_argument("--callee", default=None, help="可选：按该 .vi 连接器算所需端子数")
    parser.add_argument("--require-arity", type=int, default=None,
                        help="断言所需端子数（无 donor 时 rc=4，CI 用）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("-o", "--out", default=None, help="JSON 写入文件")
    args = parser.parse_args(argv)

    try:
        doc = build_report(args)
    except AuditError as exc:
        print(f"SUBVI_NTERM_AUDIT=ERROR {exc}", file=sys.stderr)
        return 2

    payload = json.dumps(doc, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    print(payload if args.json else render(doc))
    return 0 if doc["status"] == "PASS" else 4


if __name__ == "__main__":
    raise SystemExit(main())
