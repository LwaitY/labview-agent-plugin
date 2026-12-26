#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复/落盘嵌套模板（nested_for_case_template）

基于用户在 LabVIEW 里搭的 For+Case 模板：
  1) 交换 Less 两个输入（当前是 2 < i，改为 i < 2）
  2) 补顶层信号：右移位寄存器 -> 结果
  3) 重建 + 规范化 + 提取核对
输出到 gen/templates/nested_for_case_template.vi

用法:
  python nest_fix.py --src <用户模板.vi> [--tpl <输出.vi>]
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from prim_gen import log, normalize_vi  # noqa: E402
from nest_check import extract  # noqa: E402

TAG = "nested_for_case_template"


def max_uid(text):
    return max(int(x) for x in re.findall(r'uid="(\d+)"', text))


def swap_less(text):
    """把 sig 389 的 in1 从 341 改到 344；sig 378 的 in2 从 344 改到 341。"""
    done = []
    for sid, old, new in (("389", "341", "344"), ("378", "344", "341")):
        m = re.search(r'<SL__arrayElement class="signal" uid="%s">.*?</SL__arrayElement>'
                      % sid, text, re.S)
        if not m:
            raise RuntimeError("找不到 signal uid=%s" % sid)
        blk = m.group(0)
        if ('<SL__arrayElement uid="%s" />' % old) not in blk:
            raise RuntimeError("signal %s 中未找到端点 %s" % (sid, old))
        blk2 = blk.replace('<SL__arrayElement uid="%s" />' % old,
                           '<SL__arrayElement uid="%s" />' % new, 1)
        text = text[:m.start()] + blk2 + text[m.end():]
        done.append("sig%s: %s->%s" % (sid, old, new))
    return text, done


def add_result_signal(text, src_uid, dst_uid):
    starts = [m for m in re.finditer(r'<signalList elements="(\d+)">', text)]
    if not starts:
        raise RuntimeError("找不到 signalList")
    top = starts[-1]   # 顶层 signalList 在文件末尾
    n = int(top.group(1))
    close = text.index("</signalList>", top.end())
    uid = max_uid(text) + 1
    block = (
        '      <SL__arrayElement class="signal" uid="%d">\n'
        '        <termList elements="2">\n'
        '          <SL__arrayElement uid="%s" />\n'
        '          <SL__arrayElement uid="%s" />\n'
        '          </termList>\n'
        '        <state>1</state>\n'
        '        <compressedWireTable>0208</compressedWireTable>\n'
        '        <lastSignalKind>266</lastSignalKind>\n'
        '        </SL__arrayElement>\n' % (uid, src_uid, dst_uid))
    text = text[:top.start(1)] + str(n + 1) + text[top.end(1):]
    close = text.index("</signalList>", top.start())
    text = text[:close] + block + text[close:]
    return text, "顶层信号 +1：%s -> %s（uid=%d）" % (src_uid, dst_uid, uid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--tpl", default=str(GEN_DIR / "templates" / (TAG + ".vi")))
    args = ap.parse_args()

    src = Path(args.src).resolve()
    tpl = Path(args.tpl).resolve()
    tpl.parent.mkdir(parents=True, exist_ok=True)

    work, main_xml = extract(src, TAG)
    bd = work / (TAG + "_BDHb.xml")
    text = bd.read_text(encoding="utf-8")
    msgs = []
    text, msg2 = add_result_signal(text, "489", "105")
    msgs.append(msg2)

    bd.write_text(text, encoding="utf-8", newline="\n")
    for m in msgs:
        log(m)

    rc, _ = run_pylabview(["-c", "-m", str(main_xml), "-i", str(tpl)],
                          GEN_DIR / "verify" / ("%s_fix_rebuild.log" % TAG))
    if not tpl.exists():
        log("失败：重建失败 rc=%d" % rc)
        return 2
    ok, out = normalize_vi(tpl)
    log("规范化: %s（%s）" % ("OK" if ok else out[-160:], tpl))
    return 0 if ok else 5


if __name__ == "__main__":
    raise SystemExit(main())
