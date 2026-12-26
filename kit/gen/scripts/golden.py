#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""golden 快照（M1）：记录每个用例生成产物的关键块 sha256，检测「生成结果悄悄变了」

为什么需要：
  27/27 全绿本身不等于可信（见 docs\\review\\A_codebase_audit.md P0-02）。差分回归只能证明
  「重建前后一致」，不能证明「今天生成的东西和昨天生成的一样」。golden 快照补上后者：
  某个生成器改了常量/接线/槽位，导致 BDHb 变了，即使回提取仍然自洽，check 也会点名
  「哪个用例、哪个块变了」。

设计：
  * 快照文件 gen/verify/golden/<case>.sha256，纯文本、可 grep、可 code review
  * 默认只记录语义块 main.xml / BDHb.xml / FPHb.xml（--all-blocks 才把 SR/二进制块也记上）
  * 归一化说明写进快照头：快照来自 pylabview -i -x 的原样产物，未做 UID 重排/格式化
  * check 逐块比对；差异逐条打印 用例 + 块名 + 新旧 sha256 前 12 位 + 大小变化

用法:
  python gen\\scripts\\golden.py snapshot                        # 扫描 gen/extract/*_rdx 建快照
  python gen\\scripts\\golden.py snapshot --cases prim_add,loop_sum
  python gen\\scripts\\golden.py snapshot --dir gen\\extract\\prim_add_rdx --case prim_add
  python gen\\scripts\\golden.py check [--cases ...]             # 逐块比对
  python gen\\scripts\\golden.py list

退出码: 0 一致/写入成功；1 有差异或缺快照；2 用法错误
"""
import argparse
import hashlib
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import (  # noqa: E402
    GEN_DIR, GOLDEN_DIR, block_key, judge_extract, kind_for_case,
)

# 默认记录的语义块：这些块变了，说明生成结果真的变了
SEMANTIC_BLOCKS = ("main.xml", "BDHb.xml", "FPHb.xml")
# --all-blocks 时额外记录（SR/二进制段可能含 LabVIEW 缓存/顺序信息，默认不纳入，避免噪声）
EXTRA_BLOCKS = ("LVSR_Field90.bin", "BDEx.bin", "FPEx.bin", "VITS.bin",
                "VPDP.bin", "HIST.bin", "ICON.png", "icl8.png")

GOLDEN_FORMAT = "block<TAB>sha256<TAB>size"


def _all_files(dirpath):
    for p in sorted(Path(dirpath).iterdir()):
        if p.is_file():
            yield p


# main.xml 里有一部分属性是 LabVIEW 保存时自己重算的“内容/水印哈希”，
# 同一台机器上两次生成也会变（2026-11-04 真机实测：prim_branch 两次运行
# 只有 Instrument@Signature、Unknown@Field50Hash、Unknown@Field78Hash 三个值不同，
# 其余字节完全一致）。它们不代表生成结果变化，做快照前必须抹掉（D-048）。
VOLATILE_MAIN_ATTRS = ("Signature", "Field50Hash", "Field78Hash")


def normalize_main_xml(data):
    """把 main.xml 里 LabVIEW 重算的易变属性替换成空串，返回稳定字节。

    只在 main.xml 上做；BDHb/FPHb 等结构块按原样比对（它们不含这类属性）。
    """
    text = data.decode("utf-8", errors="surrogateescape")
    for attr in VOLATILE_MAIN_ATTRS:
        text = re.sub(r'(%s=")[^"]*(")' % re.escape(attr), r"\1\2", text)
    return text.encode("utf-8", errors="surrogateescape")


def block_bytes(p, key):
    """读块字节；main.xml 过一遍易变属性归一化。"""
    data = p.read_bytes()
    if key == "main.xml":
        return normalize_main_xml(data)
    return data


def hash_blocks(dirpath, blocks=SEMANTIC_BLOCKS):
    out = {}
    for p in _all_files(dirpath):
        key = block_key(p.name)
        if blocks is not None and key not in blocks:
            continue
        out[key] = {"sha256": hashlib.sha256(block_bytes(p, key)).hexdigest(),
                    "size": p.stat().st_size}
    return out


def golden_path(case, golden_dir=None):
    return Path(golden_dir or GOLDEN_DIR) / ("%s.sha256" % case)


def _rel(path):
    """仓库内相对路径（POSIX 风格），仓库外返回绝对路径"""
    p = Path(path).resolve()
    try:
        return p.relative_to(GEN_DIR.parent.resolve()).as_posix()
    except ValueError:
        return str(p)


def _parse_golden(p):
    meta, blocks = {}, {}
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            body = s.lstrip("#").strip()
            if "=" in body:
                k, v = body.split("=", 1)
                meta[k.strip()] = v.strip()
            continue
        parts = s.split("\t")
        if len(parts) < 2:
            continue
        size = None
        if len(parts) >= 3 and parts[2].strip().isdigit():
            size = int(parts[2].strip())
        blocks[parts[0].strip()] = {"sha256": parts[1].strip(), "size": size}
    return meta, blocks


def snapshot_case(case, dirpath=None, vi_rel=None, note=None,
                  blocks=SEMANTIC_BLOCKS, kind=None, golden_dir=None):
    """为一个用例写 golden 快照。返回 {"ok","case","path","count","messages"}"""
    d = Path(dirpath) if dirpath else (GEN_DIR / "extract" / (case + "_rdx"))
    kind = kind or kind_for_case(case)
    j = judge_extract(d, kind, require_main=True)
    if not j["ok"]:
        return {"ok": False, "case": case, "path": str(golden_path(case, golden_dir)),
                "count": 0, "messages": ["拒绝为不完整产物建快照: " + m for m in j["messages"]]}
    hashes = hash_blocks(d, blocks)
    if not hashes:
        return {"ok": False, "case": case, "path": str(golden_path(case, golden_dir)),
                "count": 0, "messages": ["目录里没有可记录的块: %s" % d]}
    vi = vi_rel or ("gen/out/%s.vi" % case)
    lines = [
        "# golden snapshot (M1) case=%s" % case,
        "# extract=%s" % _rel(d),
        "# vi=%s" % vi,
        "# created=%s" % datetime.now().isoformat(timespec="seconds"),
        "# kind=%s" % kind,
        "# normalization=none（pylabview -i -x 原样产物，未做 UID 重排/pretty 重置）",
        "# note=%s" % (note or "块级 sha256；check 时逐块比对"),
        "# format=%s" % GOLDEN_FORMAT,
    ]
    for k in sorted(hashes):
        lines.append("%s\t%s\t%d" % (k, hashes[k]["sha256"], hashes[k]["size"]))
    p = golden_path(case, golden_dir)
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"ok": True, "case": case, "path": str(p), "count": len(hashes), "messages": []}


def check_case(case, dirpath=None, golden_dir=None):
    """比对单个用例。

    返回 {"ok": True|False|None, "case", "diffs": [...], "messages": [...], "skipped": str|None}
    ok=None 表示没有快照（调用方按「未纳入 golden」处理，不算红也不算绿）。
    """
    gp = golden_path(case, golden_dir)
    if not gp.exists():
        return {"ok": None, "case": case, "diffs": [], "messages": [],
                "skipped": "无 golden 快照: %s" % gp}
    meta, want = _parse_golden(gp)
    d = Path(dirpath) if dirpath else (GEN_DIR.parent / meta.get("extract", "")
                                        if meta.get("extract") else GEN_DIR / "extract" / (case + "_rdx"))
    if not Path(d).is_dir():
        return {"ok": False, "case": case, "diffs": [],
                "messages": ["快照记录的提取目录不存在: %s" % d], "skipped": None}
    kind = meta.get("kind") or kind_for_case(case)
    j = judge_extract(d, kind, require_main=True)
    msgs = ["产物不完整: " + m for m in j["messages"]]
    now = hash_blocks(d, set(want))
    diffs = []
    for k in sorted(want):
        if k not in now:
            diffs.append({"block": k, "kind": "missing",
                          "old": want[k]["sha256"][:12], "new": None,
                          "old_size": want[k]["size"], "new_size": None})
            continue
        if now[k]["sha256"] != want[k]["sha256"]:
            diffs.append({"block": k, "kind": "changed",
                          "old": want[k]["sha256"][:12], "new": now[k]["sha256"][:12],
                          "old_size": want[k]["size"], "new_size": now[k]["size"]})
    ok = not diffs and not msgs
    return {"ok": ok, "case": case, "diffs": diffs, "messages": msgs, "skipped": None,
            "extract": str(d), "path": str(gp)}


def discover_cases(root=None):
    root = Path(root or (GEN_DIR / "extract"))
    cases = []
    for d in sorted(root.iterdir()):
        if not d.is_dir() or not d.name.endswith("_rdx"):
            continue
        cases.append(d.name[:-4])
    return cases


def cmd_snapshot(args):
    cases = ([c.strip() for c in args.cases.split(",") if c.strip()]
             if args.cases else discover_cases(args.root))
    if args.case:
        cases = [args.case]
    if not cases:
        print("没有找到可建快照的用例（gen/extract 下无 *_rdx 目录）")
        return 1
    blocks = SEMANTIC_BLOCKS + (EXTRA_BLOCKS if args.all_blocks else ())
    bad = 0
    for case in cases:
        r = snapshot_case(case, dirpath=args.dir, note=args.note, blocks=blocks)
        if r["ok"]:
            print("snapshot: %-20s -> %s (%d 块)" % (case, _rel(r["path"]), r["count"]))
        else:
            bad += 1
            print("snapshot FAIL: %-20s" % case)
            for m in r["messages"]:
                print("   [x] %s" % m)
    print("GOLDEN_SNAPSHOT=%d/%d" % (len(cases) - bad, len(cases)))
    return 0 if bad == 0 else 1


def cmd_check(args):
    cases = ([c.strip() for c in args.cases.split(",") if c.strip()]
             if args.cases else discover_cases(args.root))
    if args.case:
        cases = [args.case]
    if not cases:
        print("没有找到可校验的用例")
        return 1
    checked = matched = skipped = failed = 0
    for case in cases:
        r = check_case(case)
        if r["ok"] is None:
            skipped += 1
            continue
        checked += 1
        if r["ok"]:
            matched += 1
            continue
        failed += 1
        print("MISMATCH: %s  提取目录=%s" % (case, r.get("extract", "?")))
        for m in r["messages"]:
            print("   [x] %s" % m)
        for d in r["diffs"]:
            if d["kind"] == "missing":
                print("   [x] 块 %s 丢了（快照时 %s，%s bytes）" % (
                    d["block"], d["old"], d["old_size"]))
            else:
                print("   [~] 块 %s 变了: %s -> %s（%s -> %s bytes）" % (
                    d["block"], d["old"], d["new"], d["old_size"], d["new_size"]))
    print("GOLDEN_RESULT=%d/%d PASS（跳过无快照 %d）" % (matched, checked, skipped))
    return 0 if failed == 0 else 1


def cmd_list(args):
    files = sorted(Path(GOLDEN_DIR).glob("*.sha256"))
    if not files:
        print("(gen/verify/golden 下没有快照)")
        return 0
    for p in files:
        meta, blocks = _parse_golden(p)
        print("%-22s %2d 块  extract=%s  created=%s" % (
            p.stem, len(blocks), meta.get("extract", "?"), meta.get("created", "?")))
    print("GOLDEN_LIST=%d" % len(files))
    return 0


def main():
    ap = argparse.ArgumentParser(description="golden 快照（M1）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("snapshot", help="建快照")
    sp.add_argument("--cases", default=None, help="逗号分隔用例名（默认扫描 *_rdx）")
    sp.add_argument("--case", default=None, help="单个用例名")
    sp.add_argument("--dir", default=None, help="提取目录（配合 --case）")
    sp.add_argument("--root", default=None, help="扫描根（默认 gen/extract）")
    sp.add_argument("--note", default=None, help="写进快照头的备注")
    sp.add_argument("--all-blocks", action="store_true", help="连二进制块一起记录")
    sp.set_defaults(fn=cmd_snapshot)

    cp = sub.add_parser("check", help="逐块比对")
    cp.add_argument("--cases", default=None)
    cp.add_argument("--case", default=None)
    cp.add_argument("--root", default=None)
    cp.set_defaults(fn=cmd_check)

    lp = sub.add_parser("list", help="列出快照")
    lp.set_defaults(fn=cmd_list)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
