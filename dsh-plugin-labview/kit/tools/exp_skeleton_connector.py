#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""exp_skeleton_connector.py —— M3-a1 实验：骨架模板库 → 带连接器的 VI。

背景（docs/REVIEW 的 R12 结论 + DECISIONS.md D-006）：
  生成的 VI 连接器为空是**骨架自带**的（CONP 12 x Void、conPane.cons 空），
  文件级补连接器已被 R12/T25 判为高风险；M3 改为"骨架模板库"——
  用 LabVIEW GUI 做好的**带端子骨架 VI**当模板，再用 prim_gen 往里面填 BD。

三段实验（每段独立可跑、失败不影响下一段）：
  E1 纯离线：用"带 3 端子的骨架提取目录 + prim_gen 的 XML 组装"（rebuild=False，
             不调 cscript、不写 .vi）产出候选 XML 到 gen/tmp/m3a1/e1/，
             再用 tools/probe_conp_write.py 的解析逻辑自检
             「端子数 / Function Pattern / conId 与原 GUI 模板一致」。
  E2 需 LabVIEW（--with-lv）：真正落盘 .vi 到 gen/tmp/m3a1/out/，
             用 save_vi.vbs 规范化（build(normalize=True)），再用 tools/vi_ir.py
             读回断言 terminal_count>=3 且 conPane.cons 非空；最后用 pylabview
             回提取 + judge_extract 确认 VI 未损坏。
  E3 需 LabVIEW（--with-lv）：把 E2 产物当子 VI 调用（call_gen 生成 caller），
             跑一次断言 RUN_OK、结果为 8.0、输出里没有 6503/5574。

E1 的骨架从哪来：
  G2 时由用户用 LabVIEW 打开骨架 VI、接好 3 个端子后保存，再提取成目录
  （即 gen/extract/<name>/ 带 skl.xml）。本机没有 GUI，E1 用等价做法**现场构造**：
  复制 gen/extract/skeleton 的 XML，把 GUI 模板 gen/extract/sub_add_template 的
  (Pattern=0x10, conId=4802) 与端子顺序移植上去；构造结果先过 probe 的 verify()，
  再交给 prim_gen。这条构造路径本身也是 R12 的 spike（备用方案）。

用法:
  python -X utf8 tools\\exp_skeleton_connector.py              # E1 + E2/E3 blocked
  python -X utf8 tools\\exp_skeleton_connector.py --json       # 机器可读
  python -X utf8 tools\\exp_skeleton_connector.py --strict     # 有 blocked 时 rc=78
  python -X utf8 tools\\exp_skeleton_connector.py --with-lv    # G2 真机跑 E2/E3

exit code: 0=无红（blocked 不算红）；1=E1 或真机段失败；2=用法错误；78=--strict 且有 blocked。

⚠ 2026-12-13 真机结论：E1 的「文件级连接器移植」分支已作废。
  12 槽 Void 骨架补主 XML → 5502（E2/E4a/E4b/E5）；只补 FPHb → 5542（E10）；
  两侧各自独立地把一致性破坏掉，不是改某个下标能救的。
  正路是 gen/scripts/template_skeleton.py：拿 GUI 真做的模板 VI 当骨架，
  只换 fp_terms（模板端子 74/126/166，不是空骨架的 62/89/203），
  实测 LOAD_OK 且 3+5=8.0、串联两原语 (3+5)*5=40.0。
  证据：gen/verify/m3a1_connector_diagnosis_20261213.md、
       gen/verify/m3a1_template_skeleton_20261213.md；契约测试 tests/L0/test_template_skeleton.py。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
GEN = ROOT / "gen"
SCRIPTS = GEN / "scripts"
M3 = GEN / "tmp" / "m3a1"
SKELETON = GEN / "extract" / "skeleton"
TEMPLATE = GEN / "extract" / "sub_add_template"

sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(SCRIPTS))
import prim_gen  # noqa: E402
import probe_conp_write as probe  # noqa: E402

# 与 GUI 模板一致的比较字段（R12 已确认：3 端子 = Pattern 0x10 / conId 4802）
COMPARE_KEYS = ("conId", "pattern", "conp_children", "cpc2_children", "cons_elements")


def _fmt(summary):
    return "conId=%s pattern=%s CONP子项=%s CPC2子项=%s cons=%s 端子=%s 方向=%s" % (
        summary["conId"], summary["pattern"], summary["conp_children"],
        summary["cpc2_children"], summary["cons_elements"],
        summary["terminal_uids"], summary["terminal_dirs"])


def _connector_summary(extract_dir):
    """用 probe_conp_write 的解析逻辑读一个提取目录的连接器关键字段。"""
    _mp, root, _fp, fphb = probe.load(str(extract_dir))
    facts = probe.connector_facts(root, fphb)
    tds = facts["vctp_tds"]

    def _td(flat):
        return tds[flat] if flat is not None and 0 <= flat < len(tds) else None

    conp_td, cpc2_td = _td(facts["conp_flat"]), _td(facts["cpc2_flat"])
    ctrls = sorted(facts["fpdcos"],
                   key=lambda f: f["conNum"] if f["conNum"] not in (None, -1) else 0)
    cons = facts["cons"]
    return {
        "conId": facts["conId"],
        "cons_items": facts["nconn_cons"],
        "cons_elements": int(cons.get("elements")) if cons is not None and cons.get("elements") else None,
        "pattern": conp_td.get("Pattern") if conp_td is not None else None,
        "conp_children": len(conp_td.findall("./TypeDesc")) if conp_td is not None else None,
        "cpc2_children": len(cpc2_td.findall("./TypeDesc")) if cpc2_td is not None else None,
        "terminal_uids": [f["uid"] for f in ctrls],
        "terminal_dirs": ["output" if (f["objFlags"] & 1) else "input" for f in ctrls],
    }


def _bd_counts(extract_dir):
    root = ET.parse(Path(extract_dir) / "skl_BDHb.xml").getroot()
    out = {}
    for tag in ("zPlaneList", "nodeList", "signalList"):
        e = root.find("./root/" + tag)
        out[tag] = int(e.get("elements")) if e is not None and e.get("elements") else None
    return out


def _adder_netlist(name):
    return {"name": name,
            "prims": [{"id": "p0", "key": "1050_103", "position": [400, 430]}],
            "wires": [["IN_A", "p0.in1"], ["IN_B", "p0.in2"], ["p0.out1", "RESULT"]]}


def _parse_with_comments(path):
    """保留 <!--...--> 注释的解析（pylabview 回写/文本手术都可能依赖注释，默认 ET 会丢）。"""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    return ET.parse(str(path), parser=parser).getroot()


def _patch_main_text(main_path, plan):
    """在**文本层**改 VCTP 里 CONP/CPC2 指向的两个 Function TypeDesc。

    不能用 ET 重新序列化主 XML：prim_gen.build 的 BDHb/主 XML 手术依赖原始缩进与
    `<TypeDescSlice ... />` 的字节形态（曾因 ET 缩进变化报 "子串未找到"）。
    """
    text = main_path.read_text(encoding="utf-8")
    lines = text.split("\n")
    for blk in ("conp_flat", "cpc2_flat"):
        fl = plan[blk]
        if fl is None:
            raise ValueError("%s flat id 缺失" % blk)
        # 每次重新定位（上一段替换会改变后续行号）
        i_v = next((i for i, ln in enumerate(lines) if ln.strip() == "<VCTP>"), None)
        if i_v is None:
            raise ValueError("主 XML 里没有 <VCTP>")
        starts = [i for i in range(i_v, len(lines))
                  if lines[i].startswith("      <TypeDesc ")]
        if fl >= len(starts):
            raise ValueError("%s flat id 越界: %s" % (blk, fl))
        start = starts[fl]
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "</TypeDesc>")
        indent = len(lines[start]) - len(lines[start].lstrip())
        kid_indent = " " * (indent + 2)
        open_line = re.sub(r'Pattern="0x[0-9A-Fa-f]+"',
                           'Pattern="%s"' % plan["pattern"], lines[start])
        kids = [kid_indent + '<TypeDesc TypeID="%d" Flags="%s" />' % (t["flat"], t["flags"])
                for t in plan["terminals"]]
        lines[start:end + 1] = [open_line, *kids, lines[end]]
    main_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def _prepare_connector_skeleton(dest, evidence):
    """构造"带 3 端子的骨架提取目录"：skeleton 的 XML + GUI 模板的连接器字段。"""
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SKELETON, dest)
    evidence.append("骨架源: %s（%d 个文件）" % (SKELETON.relative_to(ROOT), len(list(dest.iterdir()))))
    main_path = Path(dest) / "skl.xml"
    # 用 ET 只读解析出 plan（写回时主 XML 走文本手术，FPHb 走 ET）
    _mp, root, fp_path, fphb = probe.load(str(dest))
    facts = probe.connector_facts(root, fphb)
    plan = probe.build_plan(facts)
    if plan["errors"]:
        return None, "probe 无法规划: %s" % plan["errors"]
    plan = dict(plan, conp_flat=facts["conp_flat"], cpc2_flat=facts["cpc2_flat"])
    try:
        _patch_main_text(main_path, plan)
    except ValueError as ex:
        return None, "主 XML 文本补丁失败: %s" % ex
    # FPHb：ET 补丁（conPane/cons/conNum），pylabview 只按结构解析、不依赖缩进
    fphb = _parse_with_comments(fp_path)
    probe.apply_patch(probe.connector_facts(root, fphb), plan)
    ET.indent(fphb)
    ET.ElementTree(fphb).write(fp_path, encoding="utf-8", xml_declaration=False)

    # 独立复核：重新读盘，确认落盘结果与 plan 一致
    _mp2, root2, _fp2, fphb2 = probe.load(str(dest))
    facts2 = probe.connector_facts(root2, fphb2)
    errs = probe.verify(facts2, plan)
    if errs:
        return None, "落盘后校验失败: %s" % errs
    evidence.append("构造: %d 端子 pattern=%s conId=%s 端子(按 conNum)=%s" % (
        len(plan["terminals"]), plan["pattern"], plan["conId"],
        [t["uid"] for t in plan["terminals"]]))
    return plan, None


def run_e1():
    """E1 纯离线：骨架 + prim_gen XML 组装 → 候选 XML，自检连接器未丢。"""
    res = {"ok": False, "rc": 1, "blocked": None, "evidence": [], "xml_dir": None}
    ev = res["evidence"]
    e1 = M3 / "e1"
    e1.mkdir(parents=True, exist_ok=True)
    skel = e1 / "skel_conn"
    plan, err = _prepare_connector_skeleton(skel, ev)
    if err:
        ev.append("E1 失败: " + err)
        return res
    if plan is None:
        ev.append("E1 失败: 构造骨架无端子")
        return res

    template = _connector_summary(TEMPLATE)
    grafted = _connector_summary(skel)
    ev.append("GUI 模板基线: " + _fmt(template))
    ev.append("构造后骨架: " + _fmt(grafted))
    diff = [k for k in COMPARE_KEYS if template[k] != grafted[k]]
    if diff:
        ev.append("E1 失败: 构造骨架与 GUI 模板不一致字段 %s" % diff)
        return res

    netlist = _adder_netlist("m3a1_add")
    ok, _vi, out_dir = prim_gen.build(netlist["name"], netlist, rebuild=False,
                                      skeleton=str(skel), out_root=str(e1))
    if not ok or out_dir is None:
        ev.append("E1 失败: prim_gen.build 组装失败（rebuild=False，未写 .vi）")
        return res
    res["xml_dir"] = str(out_dir)
    ev.append("组装产物 XML: %s" % out_dir)

    produced = _connector_summary(out_dir)
    ev.append("组装后连接器: " + _fmt(produced))
    diff2 = [k for k in COMPARE_KEYS if template[k] != produced[k]]
    if diff2:
        ev.append("E1 失败: 组装后连接器字段被改变 %s" % diff2)
        return res
    if produced["terminal_dirs"] != template["terminal_dirs"]:
        ev.append("E1 失败: 端子方向序列不一致 %s vs %s"
                  % (produced["terminal_dirs"], template["terminal_dirs"]))
        return res

    counts = _bd_counts(out_dir)
    ev.append("BDHb: %s（骨架基线 zPlaneList=3 nodeList=1 signalList=0）" % counts)
    if counts.get("nodeList") != 2 or counts.get("signalList") != 3:
        ev.append("E1 失败: 原语/信号未正确写入 BDHb %s" % counts)
        return res

    res["ok"] = True
    res["rc"] = 0
    return res


def _lv_probe_load(vi_path):
    """让真 LabVIEW 加载产物；返回 {"ok":bool,"code":..,"msg":..}。

    这是 E2 唯一不可自证的判据：vi_ir / pylabview / judge_extract 都是我们自己的
    解析器，它们读通只说明「文件符合我们理解的格式」。M3-a1 第一版就是在这里
    假绿的（E2 PASS、E3 一调用就 6503/5574，真机 GetVIReference 报 5502）。
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location("lv_bridge", str(TOOLS / "lv_bridge.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        mod.load(vi_path)
        return {"ok": True}
    except mod.LvError as exc:
        return {"ok": False, "code": exc.code, "msg": exc.message, "stage": exc.stage}


def run_e2(with_lv):
    """E2 需 LabVIEW：落盘 .vi + vi_ir 断言 + **真机加载门禁** + pylabview 回提取。"""
    res = {"ok": False, "rc": None, "blocked": None, "evidence": [], "vi_path": None}
    ev = res["evidence"]
    if not with_lv:
        res["blocked"] = "no_labview"
        ev.append("未加 --with-lv：E2 需 LabVIEW，未执行（不判定 PASS，不假绿）")
        return res
    from diff_regress import guard_labview, judge_extract, run_pylabview

    ok_lv, _host, lines = guard_labview()
    ev.extend(lines)
    if not ok_lv:
        res["blocked"] = "no_labview"
        return res

    skel = M3 / "e1" / "skel_conn"
    if not (skel / "skl.xml").exists():
        ev.append("E2 前置失败: 先跑 E1 构造带连接器骨架（缺 %s）" % (skel / "skl.xml"))
        return res
    netlist = _adder_netlist("m3a1_add")
    ok, vi, _out = prim_gen.build(netlist["name"], netlist, rebuild=True, normalize=True,
                                  skeleton=str(skel), out_root=str(M3))
    if not ok or not vi:
        ev.append("E2 失败: prim_gen.build(rebuild=True) 未产出 VI")
        return res
    vi = Path(vi)
    ev.append("VI=%s（%d 字节）" % (vi, vi.stat().st_size if vi.exists() else -1))

    # ---- 真机加载门禁（唯一不可自证的判据）----
    try:
        lv = _lv_probe_load(vi)
    except Exception as exc:  # 桥不可用：盒内解释器 / cscript 缺失
        ev.append("E2 真机加载: 桥不可用，不判定 PASS: %s" % exc)
        res["blocked"] = "no_bridge"
        return res
    if not lv["ok"]:
        ev.append("E2 失败: LabVIEW 打不开产物 code=%s msg=%s"
                  % (lv.get("code"), (lv.get("msg") or "").splitlines()[0][:120]))
        ev.append("  说明: 文件级连接器移植产出的 VI 结构不自洽，"
                  "vi_ir/pylabview 判 PASS 属于自证假绿")
        return res
    ev.append("真机加载: LOAD_OK")

    r = subprocess.run([sys.executable, "-X", "utf8", str(TOOLS / "vi_ir.py"), str(vi), "--json"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=240)
    try:
        ir = json.loads(r.stdout)
    except json.JSONDecodeError:
        ev.append("E2 失败: vi_ir 输出不是 JSON rc=%d stderr=%s"
                  % (r.returncode, (r.stderr or "")[-300:]))
        return res
    conn = ir.get("connector") or {}
    terms = conn.get("terminals") or []
    ev.append("vi_ir: terminal_count=%s con_id=%s pattern=%s cons_total=%s 端子方向=%s" % (
        conn.get("terminal_count"), conn.get("con_id"), conn.get("pattern"),
        conn.get("cons_total"), [t.get("direction") for t in terms]))
    if (conn.get("terminal_count") or 0) < 3 or not terms:
        ev.append("E2 失败: 连接器端子不足（需 terminal_count>=3 且 conPane.cons 非空）")
        return res

    redir = M3 / "e2_extract"
    if redir.exists():
        shutil.rmtree(redir)
    redir.mkdir(parents=True)
    run_pylabview(["-i", str(vi), "-x", "-m", str(redir / "main.xml")],
                  M3 / "e2_extract.log")
    judge = judge_extract(redir, kind="generic")
    ev.append("回提取判定: ok=%s missing=%s messages=%s"
              % (judge.get("ok"), judge.get("missing"), judge.get("messages")))
    if not judge.get("ok"):
        ev.append("E2 失败: pylabview 回提取不完整（VI 可能已损坏）")
        return res

    res["vi_path"] = str(vi)
    res["ok"] = True
    res["rc"] = 0
    return res


def run_e3(with_lv, e2_vi):
    """E3 需 LabVIEW：把 E2 产物当子 VI 调用，跑一次 3+5=8。"""
    res = {"ok": False, "rc": None, "blocked": None, "evidence": []}
    ev = res["evidence"]
    if not with_lv:
        res["blocked"] = "no_labview"
        ev.append("未加 --with-lv：E3 需 LabVIEW，未执行（不判定 PASS，不假绿）")
        return res
    if not e2_vi:
        res["blocked"] = "no_e2_artifact"
        ev.append("E3 跳过: 没有 E2 产物（E2 未成功），无法验证可被调用")
        return res
    import call_gen

    ok, caller, _x = call_gen.build(name="m3a1_caller", callee=str(e2_vi), normalize=True)
    if not ok or not caller:
        ev.append("E3 失败: call_gen 生成 caller 失败（callee=%s）" % e2_vi)
        return res
    ev.append("caller=%s（callee=%s）" % (caller, e2_vi))
    r = call_gen.run_vec(caller, 3.0, 5.0, 8.0)
    bad = ("6503" in r["out"]) or ("5574" in r["out"])
    ev.append("run: run_ok=%s result=%s expect=8.0 输出含6503/5574=%s"
              % (r["run_ok"], r["result"], bad))
    if bad:
        ev.append("E3 失败: 输出含 6503/5574（连接器/类型不匹配）")
        return res
    if not (r["run_ok"] and r["result"] == 8.0):
        ev.append("E3 失败: 调用器未跑出 8.0")
        return res
    res["ok"] = True
    res["rc"] = 0
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="M3-a1: 骨架模板库 → 带连接器 VI（E1 离线 / E2·E3 需 LabVIEW）")
    ap.add_argument("--with-lv", action="store_true", help="执行 E2/E3（需 LabVIEW 正在运行）")
    ap.add_argument("--json", action="store_true", help='机器可读输出 {"E1":..,"E2":..,"E3":..}')
    ap.add_argument("--strict", action="store_true", help="任一段 blocked 时 rc=78（默认 0）")
    args = ap.parse_args(argv)

    e1 = run_e1()
    e2 = run_e2(args.with_lv)
    e3 = run_e3(args.with_lv, e2.get("vi_path"))
    out = {"E1": e1, "E2": e2, "E3": e3}

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for name in ("E1", "E2", "E3"):
            seg = out[name]
            if seg.get("ok"):
                state = "PASS"
            elif seg.get("blocked"):
                state = "BLOCKED(%s)" % seg["blocked"]
            else:
                state = "FAIL"
            print("%s: %s" % (name, state))
            for line in seg.get("evidence") or []:
                print("  " + line)

    blocked = [k for k in ("E2", "E3") if out[k].get("blocked")]
    failed = [k for k in ("E1", "E2", "E3") if not out[k].get("ok") and not out[k].get("blocked")]
    if failed:
        print("EXP_SKELETON_CONNECTOR=FAIL %s" % ",".join(failed))
        return 1
    if blocked:
        print("EXP_SKELETON_CONNECTOR=BLOCKED_LV %s（需 LabVIEW；--strict 时 rc=78）"
              % ",".join(blocked))
        return 78 if args.strict else 0
    print("EXP_SKELETON_CONNECTOR=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
