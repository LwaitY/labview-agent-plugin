#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 UTF-16 编码的验证 VBS（内嵌中文控件名，避开命令行编码问题）

用法:
  python gen_verify_vbs.py --out t5_run.vbs --inA 温度 --inB 湿度 --out-name 露点
  python gen_verify_vbs.py --selftest        # 渲染 温度/湿度/露点 并与仓库既有 VBS 逐行比对

运行:
  cscript //Nologo t5_run.vbs <vi路径> <a> <b> <期望>
"""
import argparse
from pathlib import Path

TEMPLATE = '''Option Explicit
Dim app, vi, r
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then
    Err.Clear
    Set app = CreateObject("LabVIEW.Application")
End If
Err.Clear
On Error GoTo 0
Set vi = app.GetVIReference(WScript.Arguments(0))
WScript.Echo "VI_NAME=" & vi.Name
On Error Resume Next
vi.SetControlValue "{inA}", CDbl(WScript.Arguments(1))
WScript.Echo "set {inA} err=" & Err.Number & " " & Err.Description
Err.Clear
vi.SetControlValue "{inB}", CDbl(WScript.Arguments(2))
WScript.Echo "set {inB} err=" & Err.Number & " " & Err.Description
Err.Clear
vi.Run False
If Err.Number <> 0 Then
    WScript.Echo "RUN_ERR=" & Err.Number & " " & Err.Description
    WScript.Echo "VERDICT=RUN_FAIL"
    WScript.Quit 1
End If
WScript.Echo "RUN_OK"
Err.Clear
r = vi.GetControlValue("{out}")
WScript.Echo "RESULT=" & CStr(r)
Err.Clear
If IsNumeric(r) And Abs(CDbl(r) - CDbl(WScript.Arguments(3))) < 0.0001 Then
    WScript.Echo "VERDICT=PASS expected=" & WScript.Arguments(3)
Else
    WScript.Echo "VERDICT=FAIL expected=" & WScript.Arguments(3)
End If
Set vi = Nothing
Set app = Nothing
'''


def render(in_a, in_b, out_name):
    """按控件名渲染 VBS 文本（不写文件）"""
    return TEMPLATE.format(inA=in_a, inB=in_b, out=out_name)


def write_vbs(path, in_a, in_b, out_name):
    """写 UTF-16LE + BOM（cscript 读 UTF-16 需 BOM）"""
    p = Path(path)
    text = render(in_a, in_b, out_name)
    p.write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    return p


def _norm_lines(text):
    """归一化换行后逐行比较（兼容既有 VBS 的 CRLF/LF 混用）"""
    return [ln.rstrip("\r") for ln in text.split("\n")]


def selftest():
    """量化验证：渲染 温度/湿度/露点 与仓库既有 t5_run3.vbs 逐行比对"""
    ref = Path(__file__).resolve().parent / "t5_run3.vbs"
    if not ref.exists():
        print("SELFTEST=SKIP 缺少参照文件 %s" % ref)
        return 0
    ref_text = ref.read_bytes()[2:].decode("utf-16-le")
    got = render("温度", "湿度", "露点")
    a, b = _norm_lines(ref_text), _norm_lines(got)
    if a == b:
        print("SELFTEST=MATCH lines=%d/%d" % (len(b), len(a)))
        return 0
    diff = [(i + 1, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y]
    print("SELFTEST=DIFF lines=%d/%d diff=%d" % (len(b), len(a), len(diff)))
    for ln, x, y in diff[:10]:
        print("  line %d  ref=%r  got=%r" % (ln, x, y))
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="输出 .vbs 路径")
    ap.add_argument("--inA", help="输入控件 A 的中文名")
    ap.add_argument("--inB", help="输入控件 B 的中文名")
    ap.add_argument("--out-name", dest="outName", help="输出控件的中文名")
    ap.add_argument("--selftest", action="store_true", help="与既有 VBS 逐行比对")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    missing = [k for k in ("out", "inA", "inB", "outName") if not getattr(args, k)]
    if missing:
        ap.error("缺少参数: %s" % ", ".join("--" + m for m in missing))
    # 写前自检：渲染结果必须可编码为 UTF-16（防止再次混入坏字节）
    text = render(args.inA, args.inB, args.outName)
    text.encode("utf-16-le")
    p = write_vbs(args.out, args.inA, args.inB, args.outName)
    print("written: %s" % p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())