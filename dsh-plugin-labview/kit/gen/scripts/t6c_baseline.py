#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T6c 基线：被�? VI（Point to Distance on Board.vi）常量输�? -> 输出�?

用法:
  python t6c_baseline.py [--vectors "4,2 7,3 6,1"]
输出:
  verify/t6c_baseline.json
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
SCRIPTS = Path(__file__).resolve().parent
GEN_DIR = SCRIPTS.parent
CALLEE = GEN_DIR / "out" / "Point to Distance on Board.vi"
RESULT_JSON = GEN_DIR / "verify" / "t6c_baseline.json"

VBS_TEMPLATE = '''Option Explicit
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
vi.SetControlValue "{in1}", CLng(WScript.Arguments(1))
WScript.Echo "SET1_ERR=" & Err.Number
Err.Clear
vi.SetControlValue "{in2}", CLng(WScript.Arguments(2))
WScript.Echo "SET2_ERR=" & Err.Number
Err.Clear
vi.Run False
If Err.Number <> 0 Then
    WScript.Echo "RUN_ERR=" & Err.Number & " " & Err.Description
    WScript.Echo "VERDICT=RUN_FAIL"
    WScript.Quit 1
End If
WScript.Echo "RUN_OK"
Err.Clear
r = vi.GetControlValue("{o1}")
WScript.Echo "OUT1=" & CStr(r)
Err.Clear
r = vi.GetControlValue("{o2}")
WScript.Echo "OUT2=" & CStr(r)
Err.Clear
Set vi = Nothing
Set app = Nothing
'''


def run_vector(vbs, a, b):
    r = subprocess.run([CSCRIPT, "//Nologo", str(vbs), str(CALLEE), str(a), str(b)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    res = {"in1": a, "in2": b, "run_ok": "RUN_OK" in out}
    for pat, key in ((r"OUT1=([^\r\n]+)", "out_start"), (r"OUT2=([^\r\n]+)", "out_end")):
        m = re.search(pat, out)
        res[key] = m.group(1).strip() if m else None
    res["raw"] = out
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vectors", default="4,2 7,3 6,1")
    ap.add_argument("--in1", default="方块大小")
    ap.add_argument("--in2", default="缩放后的�?")
    ap.add_argument("--out1", default="开始像�?")
    ap.add_argument("--out2", default="结束像素")
    args = ap.parse_args()

    vbs = SCRIPTS / "t6c_base_run.vbs"
    text = VBS_TEMPLATE.format(in1=args.in1, in2=args.in2, o1=args.out1, o2=args.out2)
    vbs.write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    print("VBS=%s" % vbs)

    rows = []
    for v in args.vectors.split():
        parts = (v.split(",") + ["0", "0"])[:2]
        res = run_vector(vbs, int(float(parts[0])), int(float(parts[1])))
        print("  (%s, %s) -> start=%s end=%s run_ok=%s"
              % (parts[0], parts[1], res["out_start"], res["out_end"], res["run_ok"]))
        if not res["run_ok"]:
            print(res["raw"][-700:])
        rows.append(res)

    RESULT_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESULT_JSON.write_text(json.dumps(
        {"vi": str(CALLEE), "vectors": rows}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print("BASELINE=%s" % RESULT_JSON)
    ok = all(r["run_ok"] for r in rows)
    print("VERDICT=%s" % ("OK" if ok else "RUN_FAIL"))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
