#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用 VI 编辑（文件级）：dump 端子 / wire 连线 / unwire 拆线 / rewire 改接 /
add-prim 插原语 / remove-prim 删原语节点 / set-const 改常量 / move 另存

做法与各生成器一致：提取 VI -> 改 BDHb（框图）XML -> 重建 -> LabVIEW 规范化/加载验证。
不修改源 VI：默认输出到 gen\\edit\\<名>_edited.vi（可用 --out 指定）。

用法:
  python vi_edit.py dump   --vi <VI>                       # 列出前面板控件与框图端子(uid/类型)
  python vi_edit.py wire   --vi <VI> --from <端子uid> --to <端子uid> [--out <VI>]
  python vi_edit.py unwire --vi <VI> --signal <信号uid> [--out <VI>]
  python vi_edit.py rewire --vi <VI> --from <新源端子uid> --to <被改接端子uid> [--out <VI>]
  python vi_edit.py add-prim --vi <VI> --key <原语key|名> --in1 <uid> --in2 <uid> --out1 <uid>
  python vi_edit.py remove-prim --vi <VI> --node <prim节点uid> [--out <VI>]
  python vi_edit.py set-const --vi <VI> --dco-uid <常量dco的uid> --value <新值> [--out <VI>]
  python vi_edit.py move   --vi <VI> --out <目标路径>        # 仅重建/另存（规范化）

说明：--from/--to 是"端子 uid"（dump 输出里 term / fPTerm 的 uid），不是控件名。
rewire = 把 --to 从它原来的信号里摘掉（旧信号残留 1 端点就整条删掉），再接到 --from 所在信号
（或新开一条）；分支按端点数量重算线表，signalList 的 elements 按实际条数重数。
remove-prim = 按节点 uid 删掉 <SL__arrayElement class="prim"> 节点块及其纯引用（同步扣
nodeList/zPlaneList 的 elements），并把该节点的端子从信号里摘掉（残留 <=1 端点整条删）。
"""
import argparse
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from fixtext import decode_lv  # noqa: E402
from prim_gen import log, normalize_vi  # noqa: E402
from skeleton_gen import shift_first_bounds  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from vi_ir import MainXml, encode_const_value, find_prim_keys, resolve_prim_key  # noqa: E402

EDIT = GEN_DIR / "edit"
# 分支（一条信号 >=3 端点）必须用"黄金路径"线表，否则框图 broken（交接经验）
BRANCH_WT = "07000800000500032B363D468640"
SIG_TPL_RE = re.compile(
    r"<signal[^>]*uid=\"(?P<uid>\d+)\">.*?"
    r"<compressedWireTable>(?P<wt>[^<]*)</compressedWireTable>\s*"
    r"<lastSignalKind>(?P<lk>[^<]*)</lastSignalKind>",
    re.S)


def extract(vi):
    vi = Path(vi)
    work = EDIT / vi.stem
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    rc, _ = run_pylabview(["-i", str(vi), "-x", "-m", str(work / "main.xml")],
                          GEN_DIR / "verify" / ("%s_edit_extract.log" % vi.stem))
    if not (work / "main.xml").exists():
        log("失败：提取失败 rc=%d" % rc)
        return None
    return work


def bdhb(work):
    c = sorted(work.glob("*BDHb.xml"))
    return c[0] if c else None


def cmd_dump(args):
    work = extract(args.vi)
    if not work:
        return 2
    bd = bdhb(work)
    print("BDHb:", bd)
    root = ET.parse(str(bd)).getroot()
    parent = {c: p for p in root.iter() for c in p}

    def owner(el):
        a = el
        while a in parent:
            a = parent[a]
            cls = a.get("class")
            if cls in ("prim", "iUse", "polyIUse", "bDConstDCO", "aBuild", "aIndx",
                       "select", "whileLoop", "forLoop", "propNode", "invokeNode"):
                return "%s#%s" % (cls, a.get("uid"))
        return "?"

    print("--- 框图端子 (term/fPTerm) ---")
    for e in root.iter():
        if e.tag == "SL__arrayElement" and e.get("class") in ("term", "fPTerm"):
            dco = e.find("dco")
            if dco is None:
                continue
            td = dco.findtext("typeDesc")
            print("  %-6s uid=%-6s objFlags=%-8s type=%-10s parmIdx=%-3s owner=%s" % (
                e.get("class"), e.get("uid"), e.findtext("objFlags"), td,
                dco.findtext("parmIndex") or dco.findtext("paramIdx") or "",
                owner(e)))
    print("--- 信号(连线) ---")
    sl = root.find("./root/signalList")
    if sl is not None:
        for s in list(sl):
            terms = [t.get("uid") for t in s.findall("./termList/SL__arrayElement")
                     if t.get("uid")]
            print("  signal uid=%s terms=%s" % (s.get("uid"), terms))
    # FP 控件名
    fphb = sorted(work.glob("*FPHb.xml"))
    if fphb:
        r = ET.parse(str(fphb[0])).getroot()
        print("--- 前面板控件 ---")
        for e in r.iter():
            if e.tag == "SL__arrayElement" and e.get("class") == "fPDCO":
                t = e.find(".//text")
                print("  fPDCO uid=%-6s name=%s" % (
                    e.get("uid"), decode_lv(t.text.strip('"')) if t is not None and t.text else None))
    return 0


def _first_sig_tpl(text):
    m = SIG_TPL_RE.search(text)
    if m:
        return m.group("wt"), m.group("lk")
    return "0208", "266"


def _do_edit(vi, out, mutate):
    work = extract(vi)
    if not work:
        return 2
    bd = bdhb(work)
    text = bd.read_text(encoding="utf-8")
    new_text = mutate(text)
    if new_text is None:
        return 2
    # 校验 XML
    try:
        ET.fromstring(new_text)
    except ET.ParseError as ex:
        log("失败：编辑后 XML 解析错误 %s" % ex)
        return 2
    bd.write_text(new_text, encoding="utf-8", newline="\n")
    main_f = work / "main.xml"
    out = Path(out) if out else (EDIT / (Path(vi).stem + "_edited.vi"))
    out.parent.mkdir(parents=True, exist_ok=True)
    rc, _ = run_pylabview(["-c", "-m", str(main_f), "-i", str(out)],
                          GEN_DIR / "verify" / ("%s_edit_rebuild.log" % Path(vi).stem))
    if not out.exists():
        log("失败：重建失败 rc=%d" % rc)
        return 2
    ok, msg = normalize_vi(out)
    log("重建+加载: %s（%s）" % ("OK" if ok else "FAIL", str(out)))
    if not ok:
        log(msg[-200:])
        return 5
    print("VI=%s" % out)
    return 0


def cmd_wire(args):
    def mutate(text):
        for u in (args.from_uid, args.to_uid):
            if ('uid="%s"' % u) not in text:
                log("失败：找不到端子 uid=%s" % u)
                return None
        # 1) 先删可选信号
        if args.remove_signal:
            for sid in str(args.remove_signal).split(","):
                pat = re.compile(
                    r'\s*<SL__arrayElement class="signal" uid="%s">.*?</SL__arrayElement>' % sid.strip(),
                    re.S)
                if pat.search(text):
                    text = pat.sub("", text, count=1)
                    log("已删连线：signal uid=%s" % sid.strip())
                else:
                    log("警告：找不到要删的 signal uid=%s" % sid.strip())
            m = re.search(r'<signalList elements="(\d+)">', text)
            n = len(re.findall(r'<SL__arrayElement class="signal"', text))
            text = text[:m.start(1)] + str(n) + text[m.end(1):]

        # 2) 若 from 已在某条信号的 termList 里 -> 追加（分支）
        for mm in re.finditer(r'(<SL__arrayElement class="signal" uid="(\d+)">)(.*?)(</SL__arrayElement>)',
                              text, re.S):
            body = mm.group(3)
            tl = re.search(r'(<termList elements="\d+">)(.*?)(</termList>)', body, re.S)
            if not tl:
                continue
            uids = re.findall(r'<SL__arrayElement uid="(\d+)" />', tl.group(2))
            if args.from_uid in uids:
                if args.to_uid in uids:
                    log("端子已在同一信号中，无需改动")
                    return text
                new_tl_elems = len(uids) + 1
                ind = "          "
                new_tl = '<termList elements="%d">' % new_tl_elems + tl.group(2) + \
                    ind + '<SL__arrayElement uid="%s" />\n' % args.to_uid + "          </termList>"
                new_body = body[:tl.start()] + new_tl + body[tl.end():]
                new_body = re.sub(r'<compressedWireTable>[^<]*</compressedWireTable>',
                                  '<compressedWireTable>%s</compressedWireTable>' % BRANCH_WT,
                                  new_body, count=1)
                text = text[:mm.start(3)] + new_body + text[mm.end(3):]
                log("已把 %s 追加到 signal(uid=%s) 的 termList（分支，共 %d 端点）"
                    % (args.to_uid, mm.group(2), new_tl_elems))
                return text

        # 3) 否则新建一条 2 端点信号
        m = re.search(r'<signalList elements="(\d+)">', text)
        n = int(m.group(1))
        wt, lk = _first_sig_tpl(text)
        block = (
            '      <SL__arrayElement class="signal" uid="%d">\n'
            '        <termList elements="2">\n'
            '          <SL__arrayElement uid="%s" />\n'
            '          <SL__arrayElement uid="%s" />\n'
            '          </termList>\n'
            '        <state>1</state>\n'
            '        <compressedWireTable>%s</compressedWireTable>\n'
            '        <lastSignalKind>%s</lastSignalKind>\n'
            '        </SL__arrayElement>\n' % (args.sig_uid, args.from_uid, args.to_uid, wt, lk)
        )
        text = text[:m.start(1)] + str(n + 1) + text[m.end(1):]
        close = text.rindex("</signalList>")
        text = text[:close] + block + text[close:]
        log("已加连线：%s <-> %s（新 signal uid=%d）" % (args.from_uid, args.to_uid, args.sig_uid))
        return text
    return _do_edit(args.vi, args.out, mutate)


def cmd_unwire(args):
    def mutate(text):
        m = re.search(r'<signalList elements="(\d+)">', text)
        if not m:
            log("失败：找不到 signalList")
            return None
        pat = re.compile(r'\s*<SL__arrayElement class="signal" uid="%s">.*?</SL__arrayElement>' % args.signal,
                         re.S)
        if not pat.search(text):
            log("失败：找不到 signal uid=%s" % args.signal)
            return None
        text2 = pat.sub("", text, count=1)
        m2 = re.search(r'<signalList elements="(\d+)">', text2)
        text2 = text2[:m2.start(1)] + str(max(0, int(m2.group(1)) - 1)) + text2[m2.end(1):]
        log("已删连线：signal uid=%s" % args.signal)
        return text2
    return _do_edit(args.vi, args.out, mutate)


PLAIN_WT = "0208"   # 两点信号的线表；>=3 端点（分支）用 BRANCH_WT

_SIGNAL_RE = re.compile(
    r'(?P<prefix>[ \t]*)<SL__arrayElement class="signal" uid="(?P<uid>\d+)">'
    r'(?P<body>.*?)</SL__arrayElement>', re.S)
_TERM_LIST_RE = re.compile(r'<termList elements="\d+">(?P<kids>.*?)</termList>', re.S)
_TERM_UID_RE = re.compile(r'<SL__arrayElement uid="(\d+)" />')
_SIGNAL_LIST_RE = re.compile(r'(<signalList elements=")(\d+)(">)(.*?)(</signalList>)', re.S)


def _recount_signal_lists(text):
    """每个 signalList 的 elements 重算成其直接子信号数。"""
    def fix(m):
        n = len(re.findall(r'<SL__arrayElement class="signal" uid="\d+">', m.group(4)))
        return m.group(1) + str(n) + m.group(3) + m.group(4) + m.group(5)

    return _SIGNAL_LIST_RE.sub(fix, text)


def _detach_text(text, to_uid):
    """把端子 to_uid 从它所在的信号里摘出来。返回 (新 text, 动过的信号数)。

    摘完只剩 <=1 端点的信号整条删掉；剩 2 端点用 PLAIN_WT，>=3 端点用 BRANCH_WT。
    """
    to = str(to_uid)
    out = []
    last = 0
    touched = 0
    for mm in _SIGNAL_RE.finditer(text):
        body = mm.group("body")
        tl = _TERM_LIST_RE.search(body)
        if not tl:
            continue
        uids = _TERM_UID_RE.findall(tl.group("kids"))
        if to not in uids:
            continue
        rest = [u for u in uids if u != to]
        touched += 1
        if len(rest) <= 1:
            start = mm.start()
            line_start = text.rfind("\n", 0, start) + 1
            if not text[line_start:start].strip():
                start = line_start
            end = mm.end()
            if text[end:end + 1] == "\n":
                end += 1
            out.append(text[last:start])
            last = end
            continue
        kids = "".join('          <SL__arrayElement uid="%s" />\n' % u for u in rest)
        new_tl = '<termList elements="%d">\n%s          </termList>' % (len(rest), kids)
        new_body = body[:tl.start()] + new_tl + body[tl.end():]
        wt = BRANCH_WT if len(rest) > 2 else PLAIN_WT
        new_body = re.sub(r'<compressedWireTable>[^<]*</compressedWireTable>',
                          '<compressedWireTable>%s</compressedWireTable>' % wt,
                          new_body, count=1)
        out.append(text[last:mm.start("body")])
        out.append(new_body)
        last = mm.end("body")
    if not touched:
        return text, 0
    out.append(text[last:])
    return _recount_signal_lists("".join(out)), touched


def _signal_of(text, uid):
    """返回端子 uid 所在信号的 uid（没有返回 None）。"""
    for mm in _SIGNAL_RE.finditer(text):
        tl = _TERM_LIST_RE.search(mm.group("body"))
        if tl and str(uid) in _TERM_UID_RE.findall(tl.group("kids")):
            return mm.group("uid")
    return None


def _rewire_text(text, from_uid, to_uid):
    """按「摘旧源 → 接新源」改一根线。返回 (新 text, 说明列表)。

    以旧端点的信号身份为准：to 摘掉后若 from 在它所在信号里，等价于把该信号改接到 from；
    若 to 原来没连线，则只是一根常规接线。
    """
    notes = []
    frm, to = str(from_uid), str(to_uid)
    if frm == to:
        return text, ["端子 %s 与 %s 是同一个，无需改动" % (frm, to)]
    if _signal_of(text, frm) and _signal_of(text, frm) == _signal_of(text, to):
        return text, ["端子 %s 与 %s 已在同一信号中，无需改动" % (frm, to)]
    text2, touched = _detach_text(text, to)
    if touched:
        notes.append("已把端子 %s 从 %d 条旧信号中摘出" % (to, touched))
    else:
        notes.append("端子 %s 原先没有连线" % to)
    counter = [max([int(u) for u in re.findall(r'uid="(\d+)"', text2)] or [0]) + 1]
    n_before = len(re.findall(r'<SL__arrayElement class="signal"', text2))
    new_text = _connect_text(text2, frm, to, counter)
    n_after = len(re.findall(r'<SL__arrayElement class="signal"', new_text))
    if n_after > n_before:
        notes.append("已新开信号 uid=%d 接入 %s <-> %s" % (counter[0], frm, to))
    elif new_text == text2:
        notes.append("端子 %s 与 %s 已在同一信号中，无需改动" % (frm, to))
    else:
        notes.append("已把端子 %s 接到端子 %s 所在信号（分支）" % (to, frm))
    return new_text, notes


def cmd_rewire(args):
    def mutate(text):
        frm, to = str(args.from_uid), str(args.to_uid)
        if frm == to:
            log("失败：--from 与 --to 是同一个端子 uid=%s" % to)
            return None
        for label, u in (("from", frm), ("to", to)):
            if ('uid="%s"' % u) not in text:
                log("失败：找不到端子 uid=%s（--%s）" % (u, label))
                return None
        new_text, notes = _rewire_text(text, frm, to)
        for n in notes:
            log(n)
        return new_text
    return _do_edit(args.vi, args.out, mutate)


def cmd_move(args):
    return _do_edit(args.vi, args.out, lambda t: t)


# ---- remove-prim：按节点 uid 删一个 prim 节点 ----
_NODE_CONTAINERS = ("nodeList", "zPlaneList")
_TAG_SCAN_RE = re.compile(
    r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|"
    r"<(?P<close>/)?(?P<name>[A-Za-z_][\w.:-]*)(?P<attrs>[^<>]*?)(?P<selfclose>/?)>",
    re.S)


def _tag_attr(attrs, name):
    m = re.search(r'(?:^|\s)%s="([^"]*)"' % re.escape(name), attrs or "")
    return m.group(1) if m else None


def _line_span(text, start, end):
    """[start, end) 前后只有空白时扩到整行（连换行一起删），避免留空行。"""
    line_start = text.rfind("\n", 0, start) + 1
    if not text[line_start:start].strip():
        start = line_start
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    if not text[end:line_end].strip():
        end = min(len(text), line_end + 1)
    return start, end


def _scan_nodes(text):
    """扫描 BDHb：nodeList/zPlaneList 直系子元素里的节点块(def)与纯引用(ref)。

    def = 带 class 的 <SL__arrayElement class="..." uid="N">…</SL__arrayElement>（或自闭合）；
    ref = 无 class 的 <SL__arrayElement uid="N" />。记录 span 及所在容器的开始标签偏移。
    """
    stack = []  # [(tag, start, record|None)]
    defs, refs = [], []
    for m in _TAG_SCAN_RE.finditer(text):
        name = m.group("name")
        if not name:
            continue  # 注释 / CDATA
        if m.group("close"):
            for i in range(len(stack) - 1, -1, -1):
                if stack[i][0] == name:
                    rec = stack[i][2]
                    if rec is not None:
                        rec["span"] = (rec["span"][0], m.end())
                    del stack[i:]
                    break
            continue
        rec = None
        if name == "SL__arrayElement" and stack and stack[-1][0] in _NODE_CONTAINERS:
            attrs = m.group("attrs") or ""
            uid_s = _tag_attr(attrs, "uid")
            cls = _tag_attr(attrs, "class")
            if uid_s and uid_s.isdigit():
                rec = {"uid": int(uid_s), "cls": cls, "span": (m.start(), m.end()),
                       "parent": stack[-1][0], "parent_start": stack[-1][1]}
                (defs if cls else refs).append(rec)
        if not m.group("selfclose"):
            stack.append((name, m.start(), rec))
    return defs, refs


def _block_terms(block):
    """prim 节点块 termList 里的端子 uid（带 class 的 SL__arrayElement）。"""
    m = re.search(r"<termList\b[^>]*>(.*?)</termList>", block, re.S)
    if not m:
        return []
    out = []
    for tm in _TAG_SCAN_RE.finditer(m.group(1)):
        if tm.group("name") != "SL__arrayElement" or tm.group("close"):
            continue
        attrs = tm.group("attrs") or ""
        uid_s = _tag_attr(attrs, "uid")
        if _tag_attr(attrs, "class") and uid_s and uid_s.isdigit():
            u = int(uid_s)
            if u not in out:
                out.append(u)
    return out


def _signal_map(text):
    """signal uid -> 端点 uid 列表快照（只读，用于报告删了/裁了哪些信号）。"""
    out = {}
    for mm in _SIGNAL_RE.finditer(text):
        tl = _TERM_LIST_RE.search(mm.group("body"))
        out[int(mm.group("uid"))] = (
            [int(u) for u in _TERM_UID_RE.findall(tl.group("kids"))] if tl else [])
    return out


def _remove_prim_text(text, node_uid):
    """文本级删一个 prim 节点，返回 (新 text | None, info)。

    1) 删节点块（nodeList 或 zPlaneList 里的 class="prim" uid=N 块）及它的纯引用；
       所在容器的 elements 同步减数（只动带删除项的容器）。
    2) 节点块 termList 里每个端子 uid 从所在信号摘除（_detach_text）：摘完残留 <=1
       端点的信号整条删掉，>=2 的保留并重数 termList/信号线表；signalList 的 elements
       随实际条数重数（_recount_signal_lists）。
    未知 uid / 不是 prim / 只有引用没有定义块时返回 None，info["error"] 说明原因。
    """
    node_uid = int(node_uid)
    info = {"ok": False, "node": node_uid, "error": None, "terms": [],
            "refs_removed": 0, "signals_removed": [], "signals_trimmed": []}
    defs, refs = _scan_nodes(text)
    hits = [d for d in defs if d["uid"] == node_uid]
    prims = [d for d in hits if d["cls"] == "prim"]
    if not prims:
        if hits:
            info["error"] = "节点 uid=%d 不是 prim 节点（class=%s）" % (node_uid, hits[0]["cls"])
        elif any(r["uid"] == node_uid for r in refs):
            info["error"] = "找不到 prim 节点 uid=%d 的定义块（只有引用）" % node_uid
        else:
            info["error"] = "找不到节点 uid=%d（nodeList/zPlaneList 里没有这个 uid）" % node_uid
        return None, info

    terms = []
    for d in prims:
        for u in _block_terms(text[d["span"][0]:d["span"][1]]):
            if u not in terms:
                terms.append(u)
    info["terms"] = terms

    ref_hits = [r for r in refs if r["uid"] == node_uid]
    info["refs_removed"] = len(ref_hits)
    edits = []
    deltas = {}
    for rec in list(prims) + ref_hits:
        s, e = _line_span(text, rec["span"][0], rec["span"][1])
        edits.append((s, e, ""))
        ps = rec.get("parent_start")
        if ps is not None:
            deltas[ps] = deltas.get(ps, 0) + 1
    for ps, n in deltas.items():
        m = re.match(r"<[A-Za-z_][\w.:-]*[^<>]*>", text[ps:])
        if not m:
            continue
        em = re.search(r'elements="(\d+)"', m.group(0))
        if not em:
            continue
        new_n = max(0, int(em.group(1)) - n)
        edits.append((ps + em.start(1), ps + em.end(1), str(new_n)))
    for s, e, rep in sorted(edits, key=lambda x: x[0], reverse=True):
        text = text[:s] + rep + text[e:]

    before_sig = _signal_map(text)
    for u in terms:
        text, _ = _detach_text(text, u)
    after_sig = _signal_map(text)
    info["signals_removed"] = sorted(s for s in before_sig if s not in after_sig)
    info["signals_trimmed"] = sorted(s for s in after_sig
                                     if s in before_sig and before_sig[s] != after_sig[s])
    info["ok"] = True
    return text, info


def cmd_removeprim(args):
    def mutate(text):
        new_text, info = _remove_prim_text(text, args.node)
        if new_text is None:
            log("失败：%s" % info.get("error"))
            return None
        log("已删 prim 节点 uid=%s：端子 %s；整条删信号 %s；裁剪信号 %s；删引用 %d 处"
            % (info["node"], info["terms"] or "无",
               info["signals_removed"] or "无", info["signals_trimmed"] or "无",
               info["refs_removed"]))
        return new_text
    return _do_edit(args.vi, args.out, mutate)


def _const_block_span(text, dco_uid):
    """返回 <dco class="bDConstDCO" ... uid="N"> ... </dco> 的 [start, end)。"""
    for m in re.finditer(r"<dco\b[^>]*>", text):
        tag = m.group(0)
        if 'class="bDConstDCO"' not in tag:
            continue
        u = re.search(r'\buid="(\d+)"', tag)
        if not u or int(u.group(1)) != int(dco_uid):
            continue
        if tag.endswith("/>"):
            return None
        depth = 1
        pos = m.end()
        while depth:
            mm = re.search(r"<dco\b[^>]*>|</dco>", text[pos:])
            if mm is None:
                return None
            if mm.group(0).startswith("</"):
                depth -= 1
            elif not mm.group(0).endswith("/>"):
                depth += 1
            pos += mm.end()
        return m.start(), pos
    return None


def _const_kind(main, block):
    m = re.search(r"<typeDesc>\s*TypeID\((\d+)\)\s*</typeDesc>", block)
    if not m:
        return None
    ft, _ = main.heap_to_ft(int(m.group(1)))
    if ft is None:
        return None
    return main.kind_name(ft)


def cmd_setconst(args):
    work = extract(args.vi)
    if not work:
        return 2
    main_f = work / "main.xml"
    if not main_f.exists():
        log("失败：提取结果缺 main.xml")
        return 2
    main = MainXml(main_f.read_text(encoding="utf-8", errors="replace"))
    bd = bdhb(work)
    text = bd.read_text(encoding="utf-8")
    span = _const_block_span(text, args.dco_uid)
    if span is None:
        log("失败：找不到常量 dco uid=%s" % args.dco_uid)
        return 2
    block = text[span[0]:span[1]]
    cv = re.search(r"<ConstValue>([0-9A-Fa-f]*)</ConstValue>", block)
    if not cv:
        log("失败：dco uid=%s 没有 ConstValue" % args.dco_uid)
        return 2
    kind = _const_kind(main, block)
    if not kind:
        log("失败：解不出 dco uid=%s 的常量类型" % args.dco_uid)
        return 2
    try:
        new_hex = encode_const_value(kind, args.value, cv.group(1))
    except ValueError as ex:
        log("失败：%s" % ex)
        return 2
    new_block = block[:cv.start(1)] + new_hex + block[cv.end(1):]
    new_text = text[:span[0]] + new_block + text[span[1]:]
    try:
        ET.fromstring(new_text)
    except ET.ParseError as ex:
        log("失败：编辑后 XML 解析错误 %s" % ex)
        return 2
    bd.write_text(new_text, encoding="utf-8", newline="\n")
    out = Path(args.out) if args.out else (EDIT / (Path(args.vi).stem + "_setconst.vi"))
    out.parent.mkdir(parents=True, exist_ok=True)
    rc, _ = run_pylabview(["-c", "-m", str(main_f), "-i", str(out)],
                          GEN_DIR / "verify" / ("%s_setconst_rebuild.log" % Path(args.vi).stem))
    if not out.exists():
        log("失败：重建失败 rc=%d" % rc)
        return 2
    ok, msg = normalize_vi(out)
    log("重建+加载: %s（%s）" % ("OK" if ok else "FAIL", str(out)))
    if not ok:
        log(msg[-200:])
        return 5
    print("VI=%s" % out)
    return 0


SCAN_DIR = GEN_DIR / "scan"
SCAN_BLOCKS = SCAN_DIR / "blocks"
_PRIM_SAMPLES = {}


def _prim_sample(key):
    """原语样例 XML：scan/blocks/<key>.xml 优先；目录缺失时回退到 catalog_*.json 内嵌的块。"""
    p = SCAN_BLOCKS / (key + ".xml")
    if p.exists():
        return p.read_text(encoding="utf-8")
    if key not in _PRIM_SAMPLES:
        blk = None
        for cat in sorted(SCAN_DIR.glob("catalog_*.json")):
            try:
                data = json.loads(cat.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for s in (data.get("primitives", {}).get(key) or {}).get("samples") or []:
                if s.get("block"):
                    blk = s["block"]
                    break
            if blk:
                break
        _PRIM_SAMPLES[key] = blk
    return _PRIM_SAMPLES[key]


def _term_type(work, uid):
    """返回端子 uid 的类型 TypeID(n) 的 n（fPTerm 通过 FPHb 的 fPDCO 解析）。"""
    bd = bdhb(work)
    root = ET.parse(str(bd)).getroot()
    for e in root.iter():
        if e.tag == "SL__arrayElement" and e.get("uid") == str(uid):
            dco = e.find("dco")
            if dco is None:
                continue          # 这是引用元素(uid 列表)，跳过
            td = dco.findtext("typeDesc")
            if td:
                m = re.search(r"TypeID\((\d+)\)", td)
                return int(m.group(1)) if m else None
            ref = dco.get("uid")
            if ref:
                for f in work.glob("*FPHb.xml"):
                    fr = ET.parse(str(f)).getroot()
                    for pe in fr.iter():
                        if (pe.tag == "SL__arrayElement" and pe.get("class") == "fPDCO"
                                and pe.get("uid") == ref):
                            td = pe.findtext("typeDesc")
                            m = re.search(r"TypeID\((\d+)\)", td)
                            return int(m.group(1)) if m else None
    return None


def _connect_text(text, src, dst, counter):
    """在 text 里连 src->dst（分支感知）。counter=[下一个信号uid]。返回新 text。"""
    for mm in re.finditer(r'(<SL__arrayElement class="signal" uid="(\d+)">)(.*?)(</SL__arrayElement>)',
                          text, re.S):
        body = mm.group(3)
        tl = re.search(r'(<termList elements="\d+">)(.*?)(</termList>)', body, re.S)
        if not tl:
            continue
        uids = re.findall(r'<SL__arrayElement uid="(\d+)" />', tl.group(2))
        if src in uids:
            if dst in uids:
                return text
            new_tl = ('<termList elements="%d">' % (len(uids) + 1) + tl.group(2)
                      + '          <SL__arrayElement uid="%s" />\n' % dst + '          </termList>')
            nb = body[:tl.start()] + new_tl + body[tl.end():]
            nb = re.sub(r'<compressedWireTable>[^<]*</compressedWireTable>',
                        '<compressedWireTable>%s</compressedWireTable>' % BRANCH_WT, nb, count=1)
            return text[:mm.start(3)] + nb + text[mm.end(3):]
    m = re.search(r'<signalList elements="(\d+)">', text)
    n = int(m.group(1))
    wt, lk = _first_sig_tpl(text)
    su = counter[0]
    counter[0] += 1
    block = (
        '      <SL__arrayElement class="signal" uid="%d">\n'
        '        <termList elements="2">\n'
        '          <SL__arrayElement uid="%s" />\n'
        '          <SL__arrayElement uid="%s" />\n'
        '          </termList>\n'
        '        <state>1</state>\n'
        '        <compressedWireTable>%s</compressedWireTable>\n'
        '        <lastSignalKind>%s</lastSignalKind>\n'
        '        </SL__arrayElement>\n' % (su, src, dst, wt, lk)
    )
    text = text[:m.start(1)] + str(n + 1) + text[m.end(1):]
    close = text.rindex("</signalList>")
    return text[:close] + block + text[close:]


def cmd_addprim(args):
    key = resolve_prim_key(args.key)
    if key is None:
        near = find_prim_keys(args.key)
        hint = ("；名字相近：" + " / ".join(near[:8])) if near else ""
        log("失败：找不到原语 %s（写 key 如 1050_103，或语义名 Add / Multiply%s）"
            % (args.key, hint))
        return 2
    args.key = key
    work = extract(args.vi)
    if not work:
        return 2
    sample = _prim_sample(args.key)
    if not sample:
        log("失败：无原语样本 %s（scan/blocks 与 catalog_*.json 都没有）" % args.key)
        return 2
    t_in1 = _term_type(work, args.in1)
    t_in2 = _term_type(work, args.in2)
    t_out = _term_type(work, args.out1)
    if None in (t_in1, t_in2, t_out):
        log("失败：无法解析伙伴端子类型 in1=%s in2=%s out=%s" % (t_in1, t_in2, t_out))
        return 2

    bd = bdhb(work)
    text = bd.read_text(encoding="utf-8")

    # 可选：先删信号
    if args.remove_signal:
        for sid in str(args.remove_signal).split(","):
            pat = re.compile(r'\s*<SL__arrayElement class="signal" uid="%s">.*?</SL__arrayElement>'
                             % sid.strip(), re.S)
            if pat.search(text):
                text = pat.sub("", text, count=1)
        m = re.search(r'<signalList elements="(\d+)">', text)
        n = len(re.findall(r'<SL__arrayElement class="signal"', text))
        text = text[:m.start(1)] + str(n) + text[m.end(1):]

    # 分配新 uid
    allu = [int(x) for x in re.findall(r'uid="(\d+)"', text)]
    base = max(allu) + 1 if allu else 900000
    olds = []
    for x in re.findall(r'uid="(\d+)"', sample):
        v = int(x)
        if v not in olds:
            olds.append(v)
    mp = {u: base + i for i, u in enumerate(olds)}
    blk = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % mp[int(m.group(1))], sample)
    # 端子类型：parm0=输出, parm1=in1, parm2=in2
    vals = iter([t_out, t_in1, t_in2])
    blk = re.sub(r"<typeDesc>TypeID\(\d+\)</typeDesc>",
                 lambda m: "<typeDesc>TypeID(%d)</typeDesc>" % next(vals, t_out), blk)
    if args.position:
        x, y = [int(v) for v in args.position.split(",")]
        blk = shift_first_bounds(blk, (x, y))

    # 解析新块端子（parm0 输出 / parm1 in1 / parm2 in2）
    frag = ET.fromstring("<r>" + blk + "</r>")
    term_out = term_i1 = term_i2 = None
    for t in frag.iter("SL__arrayElement"):
        if t.get("class") != "term":
            continue
        dco = t.find("dco")
        if dco is None:
            continue
        pi = dco.findtext("parmIndex")
        if pi == "1":
            term_i1 = t.get("uid")
        elif pi == "2":
            term_i2 = t.get("uid")
        elif pi is None:
            term_out = t.get("uid")
    prim_uid = olds[0] if olds else None
    if not (term_out and term_i1 and term_i2 and prim_uid):
        log("失败：无法解析新块端子 out=%s i1=%s i2=%s" % (term_out, term_i1, term_i2))
        return 2

    # 插入 zPlaneList
    i_zl = next(i for i, l in enumerate(text.split("\n")) if "<zPlaneList elements=" in l)
    lines = text.split("\n")
    m = re.search(r'elements="(\d+)"', lines[i_zl])
    lines[i_zl] = lines[i_zl][:m.start(1)] + str(int(m.group(1)) + 1) + lines[i_zl][m.end(1):]
    i_zl_end = next(i for i in range(i_zl + 1, len(lines)) if "</zPlaneList>" in lines[i])
    lines[i_zl_end:i_zl_end] = blk.rstrip("\n").split("\n")
    # 插入 nodeList
    i_nl = next(i for i, l in enumerate(lines) if "<nodeList elements=" in l)
    m = re.search(r'elements="(\d+)"', lines[i_nl])
    lines[i_nl] = lines[i_nl][:m.start(1)] + str(int(m.group(1)) + 1) + lines[i_nl][m.end(1):]
    i_nl_end = next(i for i in range(i_nl + 1, len(lines)) if "</nodeList>" in lines[i])
    ind = " " * (len(lines[i_nl_end - 1]) - len(lines[i_nl_end - 1].lstrip()))
    lines.insert(i_nl_end, ind + '<SL__arrayElement uid="%d" />' % mp[prim_uid])
    text = "\n".join(lines)

    # 接线
    counter = [base + len(olds) + 100]
    text = _connect_text(text, args.in1, term_i1, counter)
    text = _connect_text(text, args.in2, term_i2, counter)
    text = _connect_text(text, term_out, args.out1, counter)

    try:
        ET.fromstring(text)
    except ET.ParseError as ex:
        log("失败：编辑后 XML 解析错误 %s" % ex)
        return 2
    bd.write_text(text, encoding="utf-8", newline="\n")

    out = Path(args.out) if args.out else (EDIT / (Path(args.vi).stem + "_addprim.vi"))
    out.parent.mkdir(parents=True, exist_ok=True)
    rc, _ = run_pylabview(["-c", "-m", str(work / "main.xml"), "-i", str(out)],
                          GEN_DIR / "verify" / ("%s_addprim_rebuild.log" % Path(args.vi).stem))
    if not out.exists():
        log("失败：重建失败 rc=%d" % rc)
        return 2
    ok, msg = normalize_vi(out)
    log("重建+加载: %s（%s）" % ("OK" if ok else "FAIL", str(out)))
    if not ok:
        log(msg[-200:])
        return 5
    print("VI=%s" % out)
    return 0


def main():
    ap = argparse.ArgumentParser(description="通用 VI 编辑（dump/wire/unwire/rewire/add-prim/remove-prim/move/set-const）")
    sub = ap.add_subparsers(dest="cmd")
    d = sub.add_parser("dump"); d.add_argument("--vi", required=True)
    w = sub.add_parser("wire")
    w.add_argument("--vi", required=True)
    w.add_argument("--from", dest="from_uid", required=True)
    w.add_argument("--to", dest="to_uid", required=True)
    w.add_argument("--remove-signal", default=None, help="同批删除的信号 uid（可逗号分隔）")
    w.add_argument("--sig-uid", type=int, default=990001)
    w.add_argument("--out", default=None)
    u = sub.add_parser("unwire")
    u.add_argument("--vi", required=True)
    u.add_argument("--signal", required=True)
    u.add_argument("--out", default=None)
    rw = sub.add_parser("rewire")
    rw.add_argument("--vi", required=True)
    rw.add_argument("--from", dest="from_uid", required=True, help="新源端子 uid")
    rw.add_argument("--to", dest="to_uid", required=True, help="要改接的端子 uid（旧线会被摘掉）")
    rw.add_argument("--out", default=None)
    mv = sub.add_parser("move")
    mv.add_argument("--vi", required=True)
    mv.add_argument("--out", required=True)
    ap2 = sub.add_parser("add-prim")
    ap2.add_argument("--vi", required=True)
    ap2.add_argument("--key", required=True, help="原语 key（如 1050_103）或语义名（如 Add / Multiply）")
    ap2.add_argument("--in1", required=True, help="输入1 的端子 uid")
    ap2.add_argument("--in2", required=True, help="输入2 的端子 uid")
    ap2.add_argument("--out1", required=True, help="输出目标 的端子 uid")
    ap2.add_argument("--position", default=None, help="放置坐标 x,y")
    ap2.add_argument("--remove-signal", default=None)
    ap2.add_argument("--out", default=None)
    rp = sub.add_parser("remove-prim")
    rp.add_argument("--vi", required=True)
    rp.add_argument("--node", required=True, type=int, help="要删的 prim 节点 uid（框图里的 prim#<uid>）")
    rp.add_argument("--out", default=None)
    sc = sub.add_parser("set-const")
    sc.add_argument("--vi", required=True)
    sc.add_argument("--dco-uid", required=True, type=int, help="常量 dco 的 uid（见 vi_flow read 的常量列表）")
    sc.add_argument("--value", required=True, help="新值：数字、true/false 或字符串")
    sc.add_argument("--out", default=None)
    args = ap.parse_args()
    if args.cmd == "dump":
        return cmd_dump(args)
    if args.cmd == "wire":
        return cmd_wire(args)
    if args.cmd == "unwire":
        return cmd_unwire(args)
    if args.cmd == "rewire":
        return cmd_rewire(args)
    if args.cmd == "move":
        return cmd_move(args)
    if args.cmd == "add-prim":
        return cmd_addprim(args)
    if args.cmd == "remove-prim":
        return cmd_removeprim(args)
    if args.cmd == "set-const":
        return cmd_setconst(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
