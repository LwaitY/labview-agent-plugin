#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回提取差分回归工具（阶段 0）+ 回归可信性判定（M1）

对单个 VI 执行完整闭环：
  1) pylabview 提取        -> gen/extract/<tag>/
  2) 从 XML 重建 VI        -> gen/out/<tag>.vi
  3) 对重建 VI 再提取      -> gen/extract/<tag>_r2/
  4) 对比两次提取产物（块级 sha256 + XML 行级 diff）
  5) 输出报告 verify/<tag>_report.txt / verify/<tag>_report.json

M1「可信回归」在本模块提供、并被 batch_run / golden / tools 复用的能力：
  * block_key()         把 <tag>_BDHb.xml / <tag>_r2_BDHb.xml / main_BDHb.xml 统一归一为
                        BDHb.xml（FPHb.xml 等同理）。旧 strip_prefix() 只按 tag 前缀剥离，
                        而 pylabview 实际产物叫 main.xml / main_BDHb.xml，tag 对不上时原名
                        返回 -> compare 的 key 成了 main_BDHb.xml；CORE_BLOCKS 却是裸名
                        BDHb.xml/FPHb.xml，查不到即取缺省 "absent"，旧判定又给 absent 放行。
                        这两条叠加 = 核心块从未真正比对过（见 docs/review/A_codebase_audit.md P0-02）。
  * judge_extract()     单目录「关键块齐套」检查：必需块存在且非空，缺哪个块直接点名；
                        结构类用例还校验 BDHb 中的结构标记（ForLoop/WhileLoop/Case/Disable/Tunnel）。
  * evaluate_closure()  闭环判定：两次提取的必需块必须齐套、核心块必须逐块 identical，
                        否则给出「哪个块、什么原因」的错误列表。
  * load_expectation()  期望值独立化：只读 gen/verify/expectations/<case>.json，
                        不再回落 verify/t6c_baseline.json（M1 之前期望值来自被测自己）。
  * probe_host()/guard_labview()  无需 COM 的 LabVIEW 在场检测；不在场时输出 BLOCKED_LV
                        并返回 EXIT_BLOCKED(78)，绝不静默假绿。

用法:
  python diff_regress.py <vi文件> [--tag 名称] [--kind generic|loop|while|case|disable|nest]
  python diff_regress.py --hostcheck                  # 只检查 LabVIEW 是否在场
  python diff_regress.py --judge <提取目录> [--kind ...]   # 只判断一个提取目录是否关键块齐套
  python diff_regress.py <vi> --require-lv            # 无 LabVIEW 时直接 BLOCKED（CI 用）

退出码: 0 通过 / 1 有差异 / 2 用法或输入错误 / 78 BLOCKED_LV（EXIT_BLOCKED）
"""
import argparse
import difflib
import json
import os
import shutil
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from lvibe_config import pylabview_dir  # noqa: E402

PYLABVIEW_DIR = pylabview_dir()
READRSRC = PYLABVIEW_DIR / "pylabview" / "readRSRC.py"
GEN_DIR = Path(__file__).resolve().parent.parent
VERIFY_DIR = GEN_DIR / "verify"
EXPECTATIONS_DIR = VERIFY_DIR / "expectations"
GOLDEN_DIR = VERIFY_DIR / "golden"

# 退出码（78 = sysexits EX_CONFIG，表示"环境不满足"，与"有差异(1)"区分开）
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 78

# 一个 VI 的提取产物被切成这些块；文件名形如 <tag>_BDHb.xml / <tag>_r2_BDHb.xml
BLOCK_SUFFIXES = (
    "LVSR_Field90.bin", "BDHb.xml", "FPHb.xml", "BDEx.bin", "FPEx.bin",
    "HIST.bin", "VITS.bin", "VPDP.bin", "ICON.png", "icl8.png",
)

# 语义核心块：必须逐块字节一致
CORE_BLOCKS = ("BDHb.xml", "FPHb.xml")
# 齐套要求：必须存在且非空
# 说明：本仓 pylabview（lib/pylabview）实际切出的块为
#   main.xml / BDHb.xml / FPHb.xml / BDEx.bin / FPEx.bin / VITS.bin / VPDP.bin /
#   HIST.bin / LVSR_Field90.bin / ICON.png / icl8.png
# 不存在 CONP/SR 命名的独立块（实测 gen/extract 下 70 个目录，见 docs/review/M1_result.md），
# 其中 LVSR_Field90.bin 就是 SR 段（含 _LVSR 数据），所以把它纳入齐套要求。
REQUIRED_BLOCKS = ("main.xml",) + CORE_BLOCKS + ("LVSR_Field90.bin",)
# 必须逐块字节一致的块（SR/二进制段只要求存在，不要求字节一致：其中可能含 LabVIEW 重算出的
# 顺序/缓存信息，硬要求一致会把真实回归噪声变成红灯）
IDENTICAL_BLOCKS = ("main.xml",) + CORE_BLOCKS

# 结构类用例：除齐套外还要能在 BDHb 里看到结构标记（否则"结构没生成"会被判成 PASS）
STRUCTURE_TOKENS = {
    # 标记取自 pylabview 实际抽取的 BDHb XML（区分大小写，已对 batch_*_rdx 实测）
    "loop": ("forLoop",),
    "while": ("whileLoop",),
    "case": ("case",),
    "disable": ("Disable",),
    "nest": ("forLoop", "case"),
}

# batch_run 用例名 -> 结构类型（golden.py / batch_run.py 复用；未知 = generic）
CASE_KINDS = {
    "loop_sum": "loop",
    "while_count": "while",
    "case_bool": "case",
    "nest_for_case": "nest",
    "nest_param": "nest",
    "disable": "disable",
}


def kind_for_case(name):
    return CASE_KINDS.get(name, "generic")


def block_key(filename):
    """文件名 -> 块名：<tag>_BDHb.xml、<tag>_r2_BDHb.xml、main_BDHb.xml 都 -> BDHb.xml

    不认识的（如 <tag>.xml / <tag>_r2.xml）-> main.xml。
    """
    name = Path(filename).name
    for suf in BLOCK_SUFFIXES:
        if name == suf or name.endswith("_" + suf):
            return suf
    return "main.xml"


def strip_prefix(name, tag):
    """兼容旧接口。现在统一走 block_key()：tag 参数仅保留调用签名，不参与归一化。"""
    return block_key(name)


def run_pylabview(args, log_path, timeout=None):
    """调用 pylabview 的 readRSRC.py，保存完整日志

    timeout：默认取环境变量 LVIBE_PYLABVIEW_TIMEOUT（秒，默认 600）。
    M1 之前这里没有超时，readRSRC 卡住会让整个回归永久挂起。
    """
    if timeout is None:
        try:
            timeout = float(os.environ.get("LVIBE_PYLABVIEW_TIMEOUT", "600"))
        except ValueError:
            timeout = 600.0
    try:
        r = subprocess.run(
            [sys.executable, str(READRSRC)] + args,
            cwd=str(PYLABVIEW_DIR), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        rc, out, err = r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        rc, out, err = -1, "", "TIMEOUT: readRSRC.py 超过 %.0fs 未返回" % timeout
    log_path.write_text(
        "cmd: python %s %s\nrc: %d\n--- stdout ---\n%s\n--- stderr ---\n%s\n" % (
            READRSRC, " ".join(args), rc, out, err),
        encoding="utf-8",
    )
    return rc, out + "\n" + err


def _iter_files(d):
    for p in sorted(d.iterdir()):
        if p.is_file() and not p.name.endswith(".bak"):
            yield p


def compare_dirs(dir1, tag1, dir2, tag2):
    files1 = {block_key(p.name): p for p in _iter_files(dir1)}
    files2 = {block_key(p.name): p for p in _iter_files(dir2)}
    rows = []
    for k in sorted(set(files1) | set(files2)):
        if k not in files1 or k not in files2:
            rows.append({"key": k, "status": "missing",
                         "only_in": "r1" if k in files1 else "r2"})
            continue
        b1 = files1[k].read_bytes()
        b2 = files2[k].read_bytes()
        if b1 == b2:
            rows.append({"key": k, "status": "identical", "size": len(b1)})
            continue
        row = {"key": k, "status": "different",
               "size1": len(b1), "size2": len(b2)}
        if k.endswith(".xml"):
            t1 = files1[k].read_text(encoding="utf-8", errors="replace").splitlines()
            t2 = files2[k].read_text(encoding="utf-8", errors="replace").splitlines()
            diff = list(difflib.unified_diff(t1, t2, lineterm="", n=0))
            changed = [l for l in diff
                       if l[:1] in "+-" and not l.startswith("---") and not l.startswith("+++")]
            row["changed_lines"] = len(changed)
            row["sample"] = [l[:200] for l in changed[:24]]
        rows.append(row)
    return rows


def scan_log_warnings(text):
    """从提取日志中收集可疑行（raw 回退 / 警告 / 错误）"""
    out = []
    for line in text.splitlines():
        low = line.lower()
        if any(k in low for k in ("raw", "warn", "error", "unrecognized", "skipped")):
            out.append(line.strip()[:200])
    return out


def judge_extract(dirpath, kind="generic", require_main=True):
    """判断一个提取目录是否「关键块齐套」

    返回 dict：ok / missing / empty / markers_missing / messages / found
    messages 里直接写清缺哪个块、缺哪个结构标记（M1 要求可据错误信息定位）。
    """
    d = Path(dirpath)
    found = {}
    if not d.is_dir():
        return {"ok": False, "dir": str(d), "found": [], "missing": ["<目录不存在>"],
                "empty": [], "markers_missing": [],
                "messages": ["提取目录不存在: %s" % d]}
    for p in _iter_files(d):
        found.setdefault(block_key(p.name), p)
    needed = list(REQUIRED_BLOCKS) if require_main else list(CORE_BLOCKS)
    missing = [b for b in needed if b not in found]
    empty = [b for b in needed if b in found and found[b].stat().st_size == 0]

    markers_missing = []
    tokens = STRUCTURE_TOKENS.get(kind)
    if tokens:
        bdhb = found.get("BDHb.xml")
        if bdhb is not None:
            text = bdhb.read_text(encoding="utf-8", errors="replace")
            markers_missing = [t for t in tokens if t not in text]
            if "Tunnel" not in text and "tunnel" not in text:
                markers_missing.append("Tunnel")
        # BDHb 缺失已在 missing 中点名，不再重复报标记

    messages = []
    for b in missing:
        messages.append("缺少必需块 %s" % b)
    for b in empty:
        messages.append("必需块内容为空 %s" % b)
    for t in markers_missing:
        messages.append("BDHb 缺少结构标记 %r（用例结构类型=%s，结构可能没生成）" % (t, kind))

    return {"ok": not messages, "dir": str(d), "kind": kind,
            "found": sorted(found), "missing": missing, "empty": empty,
            "markers_missing": markers_missing, "messages": messages}


def _delta_desc(row):
    if not row:
        return "状态未知"
    if row.get("status") == "missing":
        return "只存在于 %s" % row.get("only_in", "?")
    if "changed_lines" in row:
        return "大小 %s -> %s，%d 行差异" % (row.get("size1"), row.get("size2"),
                                            row.get("changed_lines"))
    if "size1" in row:
        return "大小 %s -> %s（二进制不同）" % (row.get("size1"), row.get("size2"))
    return "内容不同"


def evaluate_closure(dir1, tag1, dir2, tag2, kind="generic",
                     require_main=True, allow_main_diff=False):
    """闭环判定（M1 核心）：齐套 + 核心块逐块 identical

    与旧逻辑的区别：
      * 旧：core_status 缺省 "absent"，core_ok = all(status in ("identical","absent"))
            -> 块缺失算通过、且归一化 bug 让所有块恒 absent = 恒通过（假绿）
      * 新：先看齐套（judge_extract），再要求核心块 identical；absent 一律算错误
    """
    d1, d2 = Path(dir1), Path(dir2)
    rows = compare_dirs(d1, tag1, d2, tag2)
    by_key = {r["key"]: r for r in rows}
    j1 = judge_extract(d1, kind, require_main)
    j2 = judge_extract(d2, kind, require_main)

    errors, warnings = [], []
    for label, j in (("第一次提取", j1), ("再提取", j2)):
        for m in j["messages"]:
            errors.append("%s: %s" % (label, m))

    needed = list(REQUIRED_BLOCKS) if require_main else list(CORE_BLOCKS)
    core_status = {}
    for b in needed:
        row = by_key.get(b)
        status = row["status"] if row else "absent"
        core_status[b] = status
        if b in j1["missing"] or b in j2["missing"]:
            continue  # 已经在上面点名，避免重复报
        if status == "absent":
            errors.append("核心块 %s 在两次提取产物中都不存在" % b)
        elif status == "missing":
            errors.append("关键块 %s 只存在于一侧（%s）" % (b, row.get("only_in", "?")))
        elif status == "different":
            if b not in IDENTICAL_BLOCKS:
                warnings.append("%s 有差异（该块只要求存在，不要求字节一致）" % b)
            elif b == "main.xml" and allow_main_diff:
                warnings.append("main.xml 有差异（--allow-main-diff，按警告处理）")
            else:
                errors.append("核心块 %s 内容变了（%s）" % (b, _delta_desc(row)))

    return {"ok": not errors, "rows": rows, "core_status": core_status,
            "errors": errors, "warnings": warnings,
            "judge": {"extract1": j1, "extract2": j2},
            "kind": kind, "required": needed}


# ---------------------------------------------------------------------------
# LabVIEW 在场检测（无需 COM）
# ---------------------------------------------------------------------------
LV_PROCESS = "LabVIEW.exe"
LV_VISERVER_PORT = 3363  # LabVIEW VI Server（32 位默认）TCP 端口


def _lv_port_open(timeout=0.35):
    try:
        with socket.create_connection(("127.0.0.1", LV_VISERVER_PORT), timeout=timeout):
            return True
    except OSError:
        return False


def probe_host():
    """探测 LabVIEW 是否在场：① LVIBE_FORCE_BLOCK=1 强制降级 ② tasklist ③ VI Server 端口

    注意：这里刻意不碰 COM（COM 在 LabVIEW 未启动时会假死约 1 分钟），
    只用进程表 + TCP 端口两个旁路信号。
    """
    if os.environ.get("LVIBE_FORCE_BLOCK") == "1":
        return {"present": False, "running": False, "port": None,
                "method": "环境变量 LVIBE_FORCE_BLOCK=1",
                "detail": "强制判定 LabVIEW 不在场（自测/降级模式，不启动 COM）"}
    out, perr, proc = "", "", None
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % LV_PROCESS, "/NH"],
                           capture_output=True, text=True, errors="replace", timeout=30)
        out = (r.stdout or "") + (r.stderr or "")
        proc = LV_PROCESS.lower() in out.lower()
    except (OSError, subprocess.SubprocessError) as ex:  # 沙箱/无 tasklist 时降级
        perr = str(ex)
    port = _lv_port_open()
    running = bool(proc) or port
    if proc is None and perr and not port:
        return {"present": False, "running": False, "port": port,
                "method": "tasklist 不可用（%s）且 VI Server 端口 %d 未开" % (perr, LV_VISERVER_PORT),
                "detail": "两个旁路信号都失败，按不在场处理（fail closed）"}
    return {"present": running, "running": bool(proc), "port": port,
            "method": "tasklist /FI \"IMAGENAME eq %s\" + TCP 127.0.0.1:%d" % (
                LV_PROCESS, LV_VISERVER_PORT),
            "detail": "进程在=%s，VI Server 端口在=%s" % (bool(proc), port)}


def guard_labview():
    """返回 (ok, host, lines)；不在场时 lines 为 BLOCKED_LV 提示（调用方打印并退出 78）"""
    host = probe_host()
    if host["present"]:
        return True, host, []
    lines = [
        "BLOCKED_LV: 未检测到在运行的 LabVIEW，回归被阻断（不判定为 PASS）",
        "  检测方法: %s" % host["method"],
        "  细节    : %s" % host.get("detail", ""),
        "  建议命令: 启动 LabVIEW 2025（32 位）并勾选 工具→选项→VI 服务器（ActiveX）；"
        "然后重跑同一命令",
        "  退出码  : %d (EXIT_BLOCKED)" % EXIT_BLOCKED,
    ]
    return False, host, lines


# ---------------------------------------------------------------------------
# 期望值（M1：独立文件，禁止回落到被测自己的历史输出）
# ---------------------------------------------------------------------------
def load_expectation(case):
    """读 gen/verify/expectations/<case>.json

    文件必须自带 source / derivation 说明"为什么是这个期望值"；
    缺失时抛 FileNotFoundError，调用方必须判红，绝不能静默跳过。
    """
    p = EXPECTATIONS_DIR / ("%s.json" % case)
    if not p.exists():
        raise FileNotFoundError(
            "期望值文件缺失: %s（M1 要求期望值独立，不再回落到 verify/t6c_baseline.json）" % p)
    data = json.loads(p.read_text(encoding="utf-8"))
    vectors = data.get("vectors")
    if not isinstance(vectors, list) or not vectors:
        raise ValueError("期望值文件格式错误（缺非空 vectors）: %s" % p)
    if not data.get("source"):
        raise ValueError("期望值文件缺 source（来源说明）: %s" % p)
    return data


def expectation_vectors(case):
    return load_expectation(case)["vectors"]


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def _print_judge(tag, j):
    print("  齐套[%s] ok=%s 块=%s" % (tag, j["ok"], ",".join(j["found"])))
    for m in j["messages"]:
        print("    [x] %s" % m)


def main():
    ap = argparse.ArgumentParser(description="回提取差分回归（M1 可信版）")
    ap.add_argument("vi", nargs="?", help="输入 VI 文件路径")
    ap.add_argument("--tag", default=None, help="样本短名（默认取文件名）")
    ap.add_argument("--kind", default="generic",
                    choices=["generic"] + sorted(STRUCTURE_TOKENS),
                    help="用例结构类型：结构类用例会额外校验 BDHb 结构标记")
    ap.add_argument("--require-lv", action="store_true",
                    help="要求 LabVIEW 在场；不在场时输出 BLOCKED_LV 并退出 78（CI 用）")
    ap.add_argument("--hostcheck", action="store_true", help="只检查 LabVIEW 是否在场")
    ap.add_argument("--judge", metavar="DIR", default=None,
                    help="只判断一个提取目录是否关键块齐套")
    ap.add_argument("--allow-main-diff", action="store_true",
                    help="main.xml 差异降级为警告（G2 排查回提取不稳定时用）")
    args = ap.parse_args()

    if args.hostcheck:
        ok, host, lines = guard_labview()
        if ok:
            print("HOST_LV=present 方法=%s 细节=%s" % (host["method"], host.get("detail", "")))
            return EXIT_PASS
        for line in lines:
            print(line)
        return EXIT_BLOCKED

    if args.judge:
        j = judge_extract(args.judge, args.kind)
        print("JUDGE dir=%s kind=%s ok=%s" % (j["dir"], j["kind"], j["ok"]))
        _print_judge("dir", j)
        print("JUDGE_RESULT=%s" % ("PASS" if j["ok"] else "FAIL"))
        return EXIT_PASS if j["ok"] else EXIT_FAIL

    if not args.vi:
        ap.print_help()
        return EXIT_USAGE

    if args.require_lv:
        ok, host, lines = guard_labview()
        if not ok:
            for line in lines:
                print(line)
            return EXIT_BLOCKED
        print("HOST_LV=present 方法=%s" % host["method"])

    vi = Path(args.vi).resolve()
    if not vi.exists():
        print("FAIL: 输入 VI 不存在: %s" % vi)
        return EXIT_USAGE
    tag = args.tag or vi.stem.replace(" ", "_")
    kind = args.kind

    ex1 = GEN_DIR / "extract" / tag
    ex2 = GEN_DIR / "extract" / (tag + "_r2")
    out_vi = GEN_DIR / "out" / (tag + ".vi")
    vdir = VERIFY_DIR
    for d in (vdir, out_vi.parent):
        d.mkdir(parents=True, exist_ok=True)
    for d in (ex1, ex2):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    report = {"vi": str(vi), "tag": tag, "kind": kind,
              "started": datetime.now().isoformat(),
              "m1": {"block_key": "normalized", "absent_is_fail": True,
                     "required_blocks": list(REQUIRED_BLOCKS),
                     "structure_tokens": list(STRUCTURE_TOKENS.get(kind, ()))}}
    host = probe_host()
    report["host"] = host

    # 1) 提取
    rc1, log1 = run_pylabview(["-i", str(vi), "-x", "-m", str(ex1 / (tag + ".xml")), "-v"],
                              vdir / ("%s_extract1.log" % tag))
    main_xml = ex1 / (tag + ".xml")
    if not main_xml.exists():
        print("FAIL: 提取失败 rc=%d，日志: %s" % (rc1, vdir / ("%s_extract1.log" % tag)))
        return EXIT_USAGE
    report["extract1_rc"] = rc1
    report["extract1_warnings"] = scan_log_warnings(log1)

    # 2) 重建
    rc2, log2 = run_pylabview(["-c", "-m", str(main_xml), "-i", str(out_vi)],
                              vdir / ("%s_create.log" % tag))
    if not out_vi.exists():
        print("FAIL: 重建失败 rc=%d，日志: %s" % (rc2, vdir / ("%s_create.log" % tag)))
        return EXIT_USAGE
    report["create_rc"] = rc2
    report["create_warnings"] = scan_log_warnings(log2)

    # 3) 再提取
    rc3, log3 = run_pylabview(["-i", str(out_vi), "-x", "-m", str(ex2 / (tag + "_r2.xml")), "-v"],
                              vdir / ("%s_extract2.log" % tag))
    if not (ex2 / (tag + "_r2.xml")).exists():
        print("FAIL: 再提取失败 rc=%d，日志: %s" % (rc3, vdir / ("%s_extract2.log" % tag)))
        return EXIT_USAGE
    report["extract2_rc"] = rc3
    report["extract2_warnings"] = scan_log_warnings(log3)

    # 4) 对比 + M1 判定
    ev = evaluate_closure(ex1, tag, ex2, tag + "_r2", kind=kind,
                          allow_main_diff=args.allow_main_diff)
    report["compare"] = ev["rows"]
    core_status = ev["core_status"]
    identical = [r["key"] for r in ev["rows"] if r["status"] == "identical"]
    different = [r for r in ev["rows"] if r["status"] == "different"]
    missing = [r for r in ev["rows"] if r["status"] == "missing"]
    report["summary"] = {
        "identical": len(identical), "different": len(different), "missing": len(missing),
        "core_status": core_status, "required": ev["required"],
        "errors": ev["errors"], "warnings": ev["warnings"],
        "judged_kind": kind,
    }
    core_ok = ev["ok"]

    # 5) 报告
    lines = []
    lines.append("回提取差分报告（M1 可信版）  %s" % tag)
    lines.append("=" * 64)
    lines.append("源 VI    : %s" % vi)
    lines.append("重建 VI  : %s" % out_vi)
    lines.append("时间     : %s" % report["started"])
    lines.append("宿主     : %s" % ("LabVIEW 在场" if host["present"]
                                     else "未检测到 LabVIEW（本闭环为纯 Python，可离线运行；"
                                          "加 --require-lv 可在 CI 中强制 BLOCKED）"))
    lines.append("")
    lines.append("提取1 rc=%s 警告%d条 | 重建 rc=%s 警告%d条 | 提取2 rc=%s 警告%d条" % (
        rc1, len(report["extract1_warnings"]), rc2, len(report["create_warnings"]),
        rc3, len(report["extract2_warnings"])))
    lines.append("")
    _print_judge("extract1", ev["judge"]["extract1"])
    _print_judge("extract2", ev["judge"]["extract2"])
    lines.append("")
    lines.append("核心块状态: %s" % ", ".join("%s=%s" % (k, v) for k, v in core_status.items()))
    lines.append("规则      : 必需块=%s；核心块必须 identical；结构类型=%s%s" % (
        ",".join(ev["required"]), kind,
        ("；结构标记=" + ",".join(STRUCTURE_TOKENS[kind])) if kind in STRUCTURE_TOKENS else ""))
    lines.append("")
    lines.append("文件对比 (%d 相同 / %d 不同 / %d 缺失):" % (
        len(identical), len(different), len(missing)))
    for r in ev["rows"]:
        if r["status"] == "identical":
            lines.append("  [=] %-24s %d bytes" % (r["key"], r["size"]))
        elif r["status"] == "missing":
            lines.append("  [!] %-24s 仅存在于 %s" % (r["key"], r["only_in"]))
        else:
            if "changed_lines" in r:
                lines.append("  [~] %-24s 大小 %d -> %d，%d 行差异" % (
                    r["key"], r["size1"], r["size2"], r["changed_lines"]))
                for s in r.get("sample", [])[:12]:
                    lines.append("        %s" % s)
            else:
                lines.append("  [~] %-24s 二进制不同 %d -> %d bytes" % (
                    r["key"], r["size1"], r["size2"]))
    if ev["errors"]:
        lines.append("")
        lines.append("M1 判定错误（%d 条）:" % len(ev["errors"]))
        for e in ev["errors"]:
            lines.append("  [x] %s" % e)
    if ev["warnings"]:
        lines.append("")
        lines.append("警告（%d 条）:" % len(ev["warnings"]))
        for w in ev["warnings"]:
            lines.append("  [!] %s" % w)
    if report["extract1_warnings"]:
        lines.append("")
        lines.append("提取1 警告行(最多10):")
        for w in report["extract1_warnings"][:10]:
            lines.append("  %s" % w)
    lines.append("")
    lines.append("结论: %s" % ("通过（核心块一致）" if core_ok
                            else "不通过（见上方 M1 判定错误）"))
    text = "\n".join(lines)

    (vdir / ("%s_report.txt" % tag)).write_text(text, encoding="utf-8")
    with open(vdir / ("%s_report.json" % tag), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)

    print(text)
    print("")
    print("报告已写入: %s" % (vdir / ("%s_report.txt" % tag)))
    print("DIFF_RESULT=%s" % ("PASS" if core_ok else "FAIL"))
    return EXIT_PASS if core_ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
