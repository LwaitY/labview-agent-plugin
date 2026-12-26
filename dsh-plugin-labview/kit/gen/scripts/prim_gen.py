#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用原语生成器（T1-③）：netlist -> 骨架 VI -> 重建 -> 可选运行

能力：
  - 从 catalog（scan/catalog_*.json）取任意原语样例块
  - 复制骨架 extract/skeleton -> extract/<name>/，克隆原语、自动 uid/TypeID 重映射
  - 端子类型覆盖：Boolean 保持；其余数值类型统一映射为 NumFloat64
  - 自动支持分支（同源多目的 -> 单条 signal 多端点 termList）
  - 重建（pylabview -c）并可运行读取结果

netlist JSON:
{
  "name": "probe_sub",
  "prims": [ {"id": "p0", "key": "1051_104", "position": [400, 430]} ],
  "wires": [ ["IN_A", "p0.in1"], ["IN_B", "p0.in2"], ["p0.out1", "RESULT"] ]
}
端点命名：
  IN_A / IN_B / RESULT    骨架前面板端子（输入A/输入B/结果）
  <id>.in<N>              第 N 个输入（按 parmIndex 升序）
  <id>.out<N>             第 N 个输出（按 termList 顺序）

用法:
  python prim_gen.py build --netlist x.json
  python prim_gen.py probe --key 1051_104 --topo binary --name probe_sub --vectors 6,4 7,3
  python prim_gen.py selftest
"""
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import INDENT_OF, find_block  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402

from lvibe_config import cscript as _lv_cscript  # noqa: E402
from lvibe_config import cscript_argv as _lv_cscript_argv  # noqa: E402
CSCRIPT = str(_lv_cscript())
SCRIPTS = Path(__file__).resolve().parent
VERIFY_VBS = SCRIPTS / "verify_expr.vbs"
SAVE_VBS = SCRIPTS / "save_vi.vbs"
SCAN = GEN_DIR / "scan"
SKL_DIR = GEN_DIR / "extract" / "skeleton"

FP_TERMS = {"IN_A": 62, "IN_B": 89, "RESULT": 203}
FLATTYPE = {"NumFloat64": 3, "Boolean": 6}
NEW_SLOT_START = 7
UID_TAG = re.compile(r'uid="(\d+)"')
TID_RE = re.compile(r"TypeID\((\d+)\)")


def log(msg):
    print("[prim_gen] %s" % msg)


def load_samples():
    """合并全部 catalog 的样例：{key: [sample,...]}"""
    samples = {}
    for p in sorted(SCAN.glob("catalog_*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        for k, e in d["primitives"].items():
            samples.setdefault(k, [])
            for s in e.get("samples", []):
                samples[k].append(s)
    return samples


def sample_score(s):
    sc = 0
    for t in s.get("terms", []):
        ty = t.get("type") or ""
        if ty == "NumFloat64":
            sc += 3
        elif ty == "Boolean":
            sc += 2
        elif ty in ("Refnum", "TypeDef", "Path", "String", "Array", "Cluster"):
            sc -= 2
    return sc


def pick_sample(samples, key):
    cands = samples.get(key) or []
    if not cands:
        raise KeyError("catalog 中无此原语键: %s" % key)
    return max(cands, key=sample_score)


def replace_prim_bounds(block, new_bounds):
    """替换块内 prim 顶层 <bounds>（最后一个），保留端子内的 label bounds"""
    pat = re.compile(r"<bounds>\(([^)]*)\)</bounds>")
    ms = list(pat.finditer(block))
    if not ms:
        return block
    m = ms[-1]
    return block[:m.start(1)] + new_bounds.strip("()") + block[m.end(1):]


def reindent(text, old_ind, new_ind):
    out = []
    for ln in text.split("\n"):
        if ln.strip() == "":
            out.append(ln)
        else:
            out.append(" " * new_ind + ln[old_ind:])
    return "\n".join(out)


class Allocator:
    def __init__(self, start):
        self.next = start

    def __call__(self):
        v = self.next
        self.next += 1
        return v


def plan_prim(spec, samples, uid_alloc, slot_alloc):
    """解析一个原语样例 -> 计划（块文本变换、端子映射）"""
    key = spec["key"]
    s = pick_sample(samples, key)
    block = s["block"]
    info = {int(t["uid"]): t for t in s.get("terms", []) if t.get("uid") is not None}
    root = ET.fromstring(block)

    old_uids = []
    for m in UID_TAG.finditer(block):
        v = int(m.group(1))
        if v not in old_uids:
            old_uids.append(v)
    uid_map = {u: uid_alloc() for u in old_uids}

    # TypeID -> 新槽（类型覆盖：Boolean 保持，其余数值 -> NumFloat64）
    tid_map = {}
    slots = []
    tl = root.find("termList")
    if tl is None:
        raise ValueError("%s 样例块无 termList" % key)
    for term in tl:
        if term.get("class") != "term":
            continue
        dco = term.find("dco")
        if dco is None:
            continue
        td = dco.findtext("typeDesc") or ""
        m = TID_RE.match(td)
        if not m:
            continue
        tid = int(m.group(1))
        if tid in tid_map:
            continue
        tname = (info.get(int(term.get("uid"))) or {}).get("type") or "NumFloat64"
        target = "Boolean" if "Boolean" in tname else "NumFloat64"
        slot = slot_alloc(target)
        tid_map[tid] = slot[0]
        slots.append(slot)

    # 端子角色
    terms = []
    for term in tl:
        uid = int(term.get("uid"))
        dco = term.find("dco")
        role = "out" if (dco is not None and (dco.findtext("objFlags") or "") == "1") else "in"
        parm = dco.findtext("parmIndex") if dco is not None else None
        terms.append({"old_uid": uid, "new_uid": uid_map[uid], "role": role,
                      "parmIndex": int(parm) if parm else None})
    inputs = sorted([t for t in terms if t["role"] == "in"],
                    key=lambda t: (t["parmIndex"] if t["parmIndex"] is not None else 99))
    outputs = [t for t in terms if t["role"] == "out"]

    # 文本变换
    x, y = spec.get("position", [400, 430])
    new_bounds = "(%d, %d, %d, %d)" % (x, y, x + 32, y + 32)
    b = block
    b = replace_prim_bounds(b, new_bounds)
    b = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % uid_map[int(m.group(1))], b)
    b = TID_RE.sub(lambda m: "TypeID(%d)" % tid_map[int(m.group(1))], b)
    old_ind = INDENT_OF(block.split("\n")[0])
    b = reindent(b, old_ind, 6)
    return {
        "id": spec["id"], "key": key, "sample_file": s["file"],
        "block": b, "old_prim_uid": int(root.get("uid")),
        "new_prim_uid": uid_map[int(root.get("uid"))],
        "inputs": [t["new_uid"] for t in inputs],
        "outputs": [t["new_uid"] for t in outputs],
        "input_types": [(info.get(t["old_uid"]) or {}).get("type") for t in inputs],
        "output_types": [(info.get(t["old_uid"]) or {}).get("type") for t in outputs],
        "slots": slots,
    }


def plan_const(spec, uid_alloc, slot_alloc):
    """计划一个数值常量（克隆 add 样本的 bDConstDCO 子树并设值）
    spec: {"id": "c1", "const": 3.0, "position": [x, y]}"""
    src_bdh = GEN_DIR / "extract" / "add" / "add_BDHb.xml"
    lines = src_bdh.read_text(encoding="utf-8").split("\n")
    from clip_add_prim import find_block as fb
    loc = fb(lines, 228)
    if not loc:
        raise KeyError("未找到常量样本（add_BDHb.xml uid=228）")
    block = "\n".join(lines[loc[0]:loc[1] + 1])

    old_uids = []
    for m in UID_TAG.finditer(block):
        v = int(m.group(1))
        if v not in old_uids:
            old_uids.append(v)
    uid_map = {u: uid_alloc() for u in old_uids}
    tid_map = {}
    slots = []
    for m in TID_RE.finditer(block):
        tid = int(m.group(1))
        if tid in tid_map:
            continue
        slot = slot_alloc("NumFloat64")
        tid_map[tid] = slot[0]
        slots.append(slot)

    b = block
    # 平移 ddo 顶层 bounds（块内第一个 <bounds>）
    bm = re.search(r"<bounds>\(([^)]*)\)</bounds>", b)
    if bm:
        nums = [int(x) for x in bm.group(1).split(",")]
        w, h = nums[2] - nums[0], nums[3] - nums[1]
        x, y = spec.get("position", [400, 430])
        b = b[:bm.start(1)] + "%d, %d, %d, %d" % (x, y, x + w, y + h) + b[bm.end(1):]
    b = re.sub(r'uid="(\d+)"', lambda m: 'uid="%d"' % uid_map[int(m.group(1))], b)
    b = TID_RE.sub(lambda m: "TypeID(%d)" % tid_map[int(m.group(1))], b)
    hex8 = struct.pack(">d", float(spec["const"])).hex().upper()
    if not re.search(r"<ConstValue>[^<]*</ConstValue>", b):
        raise ValueError("常量块无 ConstValue")
    b = re.sub(r"<ConstValue>[^<]*</ConstValue>",
               "<ConstValue>%s00</ConstValue>" % hex8, b, count=1)
    b = reindent(b, INDENT_OF(b.split("\n")[0]), 10)
    return {
        "kind": "const", "id": spec["id"], "key": "const:%.10g" % float(spec["const"]),
        "block": b, "new_prim_uid": uid_map[228],
        "inputs": [], "outputs": [uid_map[228]],
        "input_types": [], "output_types": ["NumFloat64"], "slots": slots,
    }


def make_signal_lines(sig_uid, term_uids, wiretable="0208"):
    lines = ['      <SL__arrayElement class="signal" uid="%d">' % sig_uid,
             '        <termList elements="%d">' % len(term_uids)]
    for u in term_uids:
        lines.append('          <SL__arrayElement uid="%d" />' % u)
    lines += ['          </termList>',
              '        <state>1</state>',
              '        <compressedWireTable>%s</compressedWireTable>' % wiretable,
              '        <lastSignalKind>266</lastSignalKind>',
              '        </SL__arrayElement>']
    return lines


def _run_cscript(args, timeout=240, tag="run"):
    """跑一次 cscript，返回 (rc, 合并输出)。

    两个坑叠在一起，所以这么写：
    1. 父进程在仓库内时 32 位 COM 拿不到 LabVIEW（沙箱盒住）→ `cscript_argv` 会套一层
       仓库外的解释器；
    2. 套壳后**不能**用管道收输出（沙箱里管道会被掐），只能重定向到文件再读。
    """
    argv = _lv_cscript_argv(args)
    log_path = GEN_DIR / "verify" / ("cscript_%s.log" % tag)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "wb") as fh:
        proc = subprocess.run(argv, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout)
    return proc.returncode, log_path.read_bytes().decode("utf-8", "replace")


def normalize_vi(vi_path, timeout=240):
    """用 LabVIEW 打开并保存 VI：触发 wireTable 重算，显示路径自然化（T2 规范化解法）"""
    _, out = _run_cscript([str(SAVE_VBS), str(vi_path)], timeout=timeout,
                          tag="save_" + Path(vi_path).stem)
    return "SAVED" in out, out


def write_manifest(path, name, plans, signals, sig_uids, netlist, fp_map=None):
    """输出 对象→端子名/uid 目录（manifest）"""
    objects = []
    for pl in plans:
        inputs = {"in%d" % (i + 1): u for i, u in enumerate(pl["inputs"])}
        outputs = {"out%d" % (i + 1): u for i, u in enumerate(pl["outputs"])}
        objects.append({
            "id": pl["id"], "key": pl["key"], "primUid": pl["new_prim_uid"],
            "inputs": inputs, "outputs": outputs,
            "inputTypes": pl.get("input_types"), "outputTypes": pl.get("output_types"),
        })
    sigs = [{"uid": su, "terms": list(uids)} for su, uids in zip(sig_uids, signals)]
    manifest = {
        "name": name,
        "fp": dict(fp_map) if fp_map else {"IN_A": 62, "IN_B": 89, "RESULT": 203},
        "objects": objects,
        "signals": sigs,
        "wires": netlist.get("wires", []),
    }
    Path(path).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


def build(name, netlist, rebuild=True, normalize=False, manifest_path=None,
          skeleton=None, fp_terms=None, out_root=None):
    """核心：生成 extract/<name>/ 并重建 out/<name>.vi
    返回 (ok, vi_path_or_None, out_dir)
    skeleton: 自定义骨架提取目录（默认 extract/skeleton）
    fp_terms: 自定义前面板端点映射 {名称: uid}（默认 IN_A/IN_B/RESULT=62/89/203）
    out_root: 产物根目录（默认 GEN_DIR；M3-a1 实验用 gen/tmp 以免污染 gen/extract）"""
    skl_dir = Path(skeleton) if skeleton else SKL_DIR
    fp_map = dict(FP_TERMS)
    fp_map.update(fp_terms or {})
    if not (skl_dir / "skl.xml").exists():
        log("失败：骨架提取不存在: %s" % skl_dir)
        return False, None, None
    out_root = Path(out_root) if out_root else GEN_DIR
    out_dir = out_root / "extract" / name
    out_vi = out_root / "out" / (name + ".vi")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    # 自定义 out_root（如 E2 的 gen/tmp/m3a1）时 `out/` 还不存在：
    # readRSRC -i 不会自己建父目录，缺了就报 FileNotFoundError 导致重建失败。
    out_vi.parent.mkdir(parents=True, exist_ok=True)
    for p in skl_dir.iterdir():
        if p.is_file() and not p.name.endswith(".bak"):
            shutil.copy2(p, out_dir / p.name)

    main_text0 = (out_dir / "skl.xml").read_text(encoding="utf-8")
    muid_m = re.search(r'(<MUID>\s*<!--[^>]*-->\s*<Section Index="0" Value=")(\d+)(")', main_text0)
    if not muid_m:
        log("失败：骨架主 XML 无 MUID")
        return False, None, out_dir
    muid = int(muid_m.group(2))
    uid_alloc = Allocator(muid + 1)

    samples = load_samples()
    new_slots = []
    _sl0 = re.search(r'<TypeDescSlice IndexShift="3" Count="(\d+)" />', main_text0)
    slot_start = (int(_sl0.group(1)) + 1) if _sl0 else NEW_SLOT_START

    def slot_alloc(tname):
        slot = (slot_start + len(new_slots), tname)
        new_slots.append(slot)
        return slot

    plans = []
    try:
        for spec in netlist["prims"]:
            if "const" in spec:
                plans.append(plan_const(spec, uid_alloc, slot_alloc))
            else:
                plans.append(plan_prim(spec, samples, uid_alloc, slot_alloc))
    except Exception as ex:  # noqa: BLE001
        log("失败：原语计划错误 %s" % ex)
        return False, None, out_dir
    prim_plans = [p for p in plans if p.get("kind") != "const"]
    const_plans = [p for p in plans if p.get("kind") == "const"]

    # 端点解析
    resolved = dict(fp_map)
    for pl in plans:
        for n, u in enumerate(pl["inputs"], 1):
            resolved["%s.in%d" % (pl["id"], n)] = u
        for n, u in enumerate(pl["outputs"], 1):
            resolved["%s.out%d" % (pl["id"], n)] = u

    groups = {}
    for w in netlist.get("wires", []):
        src, dst = w[0], w[1]
        if src not in resolved or dst not in resolved:
            log("失败：未解析端点 %s -> %s" % (src, dst))
            return False, None, out_dir
        groups.setdefault(src, []).append(dst)

    dst_seen = set()

    def ep_kind(ep):
        if ep in fp_map:
            return "fp_out" if ep == "RESULT" else "fp_in"
        m = re.match(r".+\.(in|out)\d+$", ep)
        if not m:
            return "?"
        return "prim_in" if m.group(1) == "in" else "prim_out"

    for src, dsts in groups.items():
        if ep_kind(src) not in ("fp_in", "prim_out"):
            log("失败：%s 不能作为信号源" % src)
            return False, None, out_dir
        for d in dsts:
            if d in dst_seen:
                log("失败：端子重复接线 %s" % d)
                return False, None, out_dir
            if ep_kind(d) not in ("prim_in", "fp_out"):
                log("失败：%s 不能作为信号终点" % d)
                return False, None, out_dir
            dst_seen.add(d)

    signals = []
    for src, dsts in groups.items():
        signals.append([resolved[src]] + [resolved[d] for d in dsts])
    sig_uids = [uid_alloc() for _ in signals]
    new_muid = uid_alloc.next - 1

    # ---- BDHb 编辑 ----
    bdh = out_dir / "skl_BDHb.xml"
    lines = bdh.read_text(encoding="utf-8").split("\n")

    i_zl = next((i for i, l in enumerate(lines) if "<zPlaneList elements=" in l), None)
    i_nl = next((i for i, l in enumerate(lines) if "<nodeList elements=" in l), None)
    i_sl = next((i for i, l in enumerate(lines) if "<signalList elements=" in l), None)
    if i_zl is None or i_nl is None or i_sl is None:
        log("失败：骨架 BDHb 结构异常")
        return False, None, out_dir
    base_zl = int(re.search(r'<zPlaneList elements="(\d+)"', lines[i_zl]).group(1))
    base_nl = int(re.search(r'<nodeList elements="(\d+)"', lines[i_nl]).group(1))

    def bump(ix, delta):
        m = re.search(r'elements="(\d+)"', lines[ix])
        lines[ix] = lines[ix][:m.start(1)] + str(int(m.group(1)) + delta) + lines[ix][m.end(1):]

    # zPlaneList：原语块 + 常量的引用行（常量定义在 sRN termList）
    bump(i_zl, len(plans))
    i_zl_end = next(i for i in range(i_zl + 1, len(lines)) if "</zPlaneList>" in lines[i])
    ins = []
    for pl in prim_plans:
        ins.extend(pl["block"].split("\n"))
    for pl in const_plans:
        ins.append('      <SL__arrayElement uid="%d" />' % pl["new_prim_uid"])
    lines[i_zl_end:i_zl_end] = ins

    # 常量定义插入 sRN 7 的 termList
    if const_plans:
        loc = find_block(lines, 7)
        if not loc:
            log("失败：骨架 sRN(7) 未找到")
            return False, None, out_dir
        tl_close = None
        for i2 in range(loc[1] - 1, loc[0], -1):
            if lines[i2].strip() == "</termList>":
                tl_close = i2
                break
        for i2 in range(loc[0], loc[1] + 1):
            if "<termList elements=" in lines[i2]:
                m = re.search(r'elements="(\d+)"', lines[i2])
                lines[i2] = lines[i2][:m.start(1)] + str(int(m.group(1)) + len(const_plans)) + lines[i2][m.end(1):]
                break
        cins = []
        for pl in const_plans:
            cins.extend(pl["block"].split("\n"))
        lines[tl_close:tl_close] = cins

    # nodeList（重新定位；仅原语）
    i_nl = next(i for i, l in enumerate(lines) if "<nodeList elements=" in l)
    bump(i_nl, len(prim_plans))
    i_nl_end = next(i for i in range(i_nl + 1, len(lines)) if "</nodeList>" in lines[i])
    ind = " " * (INDENT_OF(lines[i_nl]) + 2)
    refs = [ind + '<SL__arrayElement uid="%d" />' % pl["new_prim_uid"] for pl in prim_plans]
    lines[i_nl_end:i_nl_end] = refs

    # signalList（重新定位）
    i_sl = next(i for i, l in enumerate(lines) if "<signalList elements=" in l)
    sl_lines = ['    <signalList elements="%d">' % len(signals)]
    for su, uids in zip(sig_uids, signals):
        # 多端点（分支）信号先用黄金分支路径值占位；二端点用 0208 占位（已验证可用）
        wt = "0208" if len(uids) == 2 else "07000800000500032B363D468640"
        sl_lines += make_signal_lines(su, uids, wt)
    sl_lines.append("      </signalList>")
    lines[i_sl:i_sl + 1] = sl_lines

    new_text = "\n".join(lines)
    try:
        root2 = ET.fromstring(new_text)
    except ET.ParseError as ex:
        log("失败：BDHb XML 解析错误: %s" % ex)
        return False, None, out_dir
    zl2 = root2.find("./root/zPlaneList")
    nl2 = root2.find("./root/nodeList")
    sl2 = root2.find("./root/signalList")
    if len(zl2) != base_zl + len(plans) or len(nl2) != base_nl + len(prim_plans) or len(sl2) != len(signals):
        log("失败：结构校验不符 zl=%d nl=%d sl=%d" % (len(zl2), len(nl2), len(sl2)))
        return False, None, out_dir
    bdh.write_text(new_text, encoding="utf-8", newline="\n")

    # ---- 主 XML ----
    main_text = main_text0
    main_text = main_text[:muid_m.start(2)] + str(new_muid) + main_text[muid_m.end(2):]

    slice_m = re.search(r'<TypeDescSlice IndexShift="3" Count="(\d+)" />', main_text)
    if not slice_m:
        log("失败：找不到 TypeDescSlice")
        return False, None, out_dir
    old_cnt = int(slice_m.group(1))
    comments = "".join('      <!-- Heap TypeID %2d = Consolidated TypeID %2d: %s -->\n'
                       % (s, s + 2, t) for s, t in new_slots)
    main_text = (main_text[:slice_m.start()] + comments +
                 '<TypeDescSlice IndexShift="3" Count="%d" />' % (old_cnt + len(new_slots)) +
                 main_text[slice_m.end():])

    if any(t == "Boolean" for _, t in new_slots) and '"Boolean"' not in main_text:
        tl_i = main_text.index("      <TopLevel>")
        main_text = (main_text[:tl_i] +
                     '      <!-- FlatTypeID 6: Type Descriptor with Boolean data -->\n'
                     '      <TypeDesc Type="Boolean" Format="inline" />\n' +
                     main_text[tl_i:])

    tl_end = main_text.index("        </TopLevel>")
    rows = "".join('        <TypeDesc Index="%d" FlatTypeID="%d" />\n'
                   % (s + 2, FLATTYPE[t]) for s, t in new_slots)
    main_text = main_text[:tl_end] + rows + main_text[tl_end:]

    main_text = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
                       lambda m: m.group(1) + name + ".vi" + m.group(2), main_text)
    (out_dir / "skl.xml").write_text(main_text, encoding="utf-8", newline="\n")

    if not rebuild:
        return True, None, out_dir

    rc, _ = run_pylabview(["-c", "-m", str(out_dir / "skl.xml"), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        if ok_n:
            log("已规范化 wireTable（LabVIEW 保存重算）")
        else:
            log("警告：规范化保存失败：%s" % out_n[-200:])
    if manifest_path:
        write_manifest(manifest_path, name, plans, signals, sig_uids, netlist, fp_map)
    log("生成成功: %s（原语 %d，signal %d，新类型槽 %d）" % (
        out_vi, len(plans), len(signals), len(new_slots)))
    return True, out_vi, out_dir


def run_read(vi, a, b=0.0):
    """COM 运行并读取结果"""
    _, out = _run_cscript([str(VERIFY_VBS), str(vi), repr(float(a)), repr(float(b)), "0"],
                          timeout=240, tag="run_" + Path(vi).stem)
    res = None
    m = re.search(r"RESULT=([^\r\n]+)", out)
    if m:
        s = m.group(1).strip()
        s_low = s.lower()
        if s_low in ("nan", "-1.#ind", "1.#ind", "-1.#nan"):
            res = float("nan")
        elif s_low in ("inf", "1.#inf", "+1.#inf", "infinity"):
            res = float("inf")
        elif s_low in ("-inf", "-1.#inf", "-infinity"):
            res = float("-inf")
        else:
            try:
                res = float(s)
            except ValueError:
                res = s
    return {"run_ok": ("RUN_OK" in out), "result": res,
            "err": ("RUN_ERR" in out or "no" in out and "RUN_OK" not in out), "raw": out}


def probe_topo_netlist(name, key, topo, position=(400, 430)):
    """按拓扑生成 netlist"""
    prims = [{"id": "p0", "key": key, "position": list(position)}]
    if topo == "binary":
        wires = [["IN_A", "p0.in1"], ["IN_B", "p0.in2"], ["p0.out1", "RESULT"]]
    elif topo == "binary_o2":
        wires = [["IN_A", "p0.in1"], ["IN_B", "p0.in2"], ["p0.out2", "RESULT"]]
    elif topo == "unary":
        wires = [["IN_A", "p0.in1"], ["p0.out1", "RESULT"]]
    elif topo == "random":
        wires = [["p0.out1", "RESULT"]]
    else:
        raise ValueError("未知拓扑 %s" % topo)
    return {"name": name, "prims": prims, "wires": wires}


def cmd_build(args):
    netlist = json.loads(Path(args.netlist).read_text(encoding="utf-8-sig"))
    ok, vi, _ = build(netlist["name"], netlist, rebuild=not args.no_rebuild,
                      normalize=args.normalize)
    if ok and vi:
        print("VI=%s" % vi)
    return 0 if ok else 2


def cmd_probe(args):
    netlist = probe_topo_netlist(args.name, args.key, args.topo)
    ok, vi, _ = build(args.name, netlist)
    if not ok:
        return 2
    print("VI=%s" % vi)
    for v in args.vectors:
        a, b = (v.split(",") + ["0"])[:2]
        r = run_read(vi, float(a), float(b))
        print("  (%s, %s) -> %s  run_ok=%s" % (a, b, r["result"], r["run_ok"]))
    return 0


def cmd_selftest(args):
    name = "probe_selftest_branch"
    netlist = {
        "name": name,
        "prims": [{"id": "a1", "key": "1050_103", "position": [320, 300]},
                  {"id": "a2", "key": "1050_103", "position": [320, 420]}],
        "wires": [["IN_A", "a1.in1"], ["IN_A", "a2.in1"],
                  ["IN_B", "a1.in2"], ["IN_B", "a2.in2"],
                  ["a1.out1", "RESULT"]],
    }
    ok, vi, _ = build(name, netlist)
    if not ok:
        return 2
    print("VI=%s" % vi)
    for a, b, exp in ((5.0, 3.0, 8.0), (7.0, 2.0, 9.0)):
        r = run_read(vi, a, b)
        verdict = "PASS" if (r["result"] is not None and abs(float(r["result"]) - exp) < 1e-9) else "FAIL"
        print("  %s+%s=%s (期望 %s) run_ok=%s -> %s" % (a, b, r["result"], exp, r["run_ok"], verdict))
        if verdict == "FAIL":
            print(r["raw"][-800:])
    return 0


def main():
    ap = argparse.ArgumentParser(description="通用原语生成器")
    sub = ap.add_subparsers(dest="cmd")

    p1 = sub.add_parser("build", help="按 netlist 生成")
    p1.add_argument("--netlist", required=True)
    p1.add_argument("--no-rebuild", action="store_true")
    p1.add_argument("--normalize", action="store_true",
                    help="生成后调用 LabVIEW 保存以规范化 wireTable（显示自然）")

    p2 = sub.add_parser("probe", help="按拓扑快速生成并运行")
    p2.add_argument("--key", required=True)
    p2.add_argument("--topo", default="binary",
                    choices=["binary", "binary_o2", "unary", "random"])
    p2.add_argument("--name", required=True)
    p2.add_argument("--vectors", nargs="*", default=[])

    sub.add_parser("selftest", help="分支信号最小自检（两个加法器扇出）")

    args = ap.parse_args()
    if args.cmd == "build":
        return cmd_build(args)
    if args.cmd == "probe":
        return cmd_probe(args)
    if args.cmd == "selftest":
        return cmd_selftest(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
