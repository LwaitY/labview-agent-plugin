#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文件处理生成器（模板法）：数据记录（写）/ 读取（引用文件）

模板（用户手工，参考 `找波长.vi` 用的是 file.llb 的 Write/Read Delimited Spreadsheet）：
  templates\file_write_template.vi -> extract\file_write_template\
    控件：数据(2D数组) / 文件路径(Path) / 追加(Bool) / 转置(Bool) -> Write Delimited Spreadsheet
  templates\file_read_template.vi  -> extract\file_read_template\
    控件：文件路径(Path) -> Read Delimited Spreadsheet -> 数据(2D数组)

生成：拷贝模板 -> 改内部名 -> (StdNum 规范化) -> 重建 -> 规范化。
验收：
  写：运行后 Python 读该文件，内容逐值比对；
  读：Python 预写已知文件 -> 运行 -> 读回 `数据` 比对。

用法:
  python file_gen.py build --mode write [--name file_write]
  python file_gen.py build --mode read  [--name file_read]
  python file_gen.py test  --mode write --vi <vi> --path <文件路径> --data "1,2,3;4,5,6" ...
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clip_add_prim import find_block  # noqa: E402
from diff_regress import GEN_DIR, run_pylabview  # noqa: E402
from fixtext import encode_lv  # noqa: E402
from prim_gen import log, make_signal_lines, normalize_vi  # noqa: E402

from lvibe_config import cscript as _lv_cscript  # noqa: E402
CSCRIPT = str(_lv_cscript())
VBS = {
    "write": Path(__file__).resolve().parent / "verify_file_write.vbs",
    "read": Path(__file__).resolve().parent / "verify_file_read.vbs",
}
SRC = {
    "write": GEN_DIR / "extract" / "file_write_template" / "file_write_template.xml",
    "read": GEN_DIR / "extract" / "file_read_template" / "file_read_template.xml",
}


RENAME = {
    # 用户模板的实际控件名 -> 生成物约定名（只改生成物，不改模板）
    "read": [("路径", "文件路径")],
}


def _rename_controls(out_dir, pairs):
    if not pairs:
        return
    fphbs = list(out_dir.glob("*FPHb.xml"))
    for fp in fphbs:
        t = fp.read_text(encoding="utf-8")
        for old, new in pairs:
            t = t.replace('<text>"%s"</text>' % encode_lv(old),
                          '<text>"%s"</text>' % encode_lv(new))
        fp.write_text(t, encoding="utf-8", newline="\n")
    for mp in out_dir.glob("*.xml"):
        if mp.name.endswith("FPHb.xml"):
            continue
        t = mp.read_text(encoding="utf-8")
        for old, new in pairs:
            t = t.replace('Label="%s"' % encode_lv(old),
                          'Label="%s"' % encode_lv(new))
        mp.write_text(t, encoding="utf-8", newline="\n")
    log("控件改名: %s" % ", ".join("%s->%s" % (a, b) for a, b in pairs))


def _repair_read(out_dir):
    """移除 read 模板里错误的“数据串”转换链（prim 834 + 信号 890/722），
    恢复 polyIUse 输出 -> 数据。仅当这些 uid 存在时生效。"""
    bds = list(out_dir.glob("*BDHb.xml"))
    if not bds:
        return
    bd = bds[0]
    lines = bd.read_text(encoding="utf-8").split("\n")
    if not any('uid="834"' in l for l in lines):
        return
    loc = find_block(lines, 834)
    if loc:
        del lines[loc[0]:loc[1] + 1]
    lines = [l for l in lines if not re.search(r'<SL__arrayElement uid="834" />', l)]
    for sid in (890, 722):
        loc = find_block(lines, sid)
        if loc:
            del lines[loc[0]:loc[1] + 1]
    text = "\n".join(lines)
    maxu = max(int(x) for x in re.findall(r'uid="(\d+)"', text))
    sig = "\n".join(make_signal_lines(maxu + 1, [367, 607]))
    i = text.rindex("</signalList>")
    text = text[:i] + sig + "\n" + text[i:]
    for tag, d in (("zPlaneList", -1), ("nodeList", -1), ("signalList", -1)):
        m = re.search(r'<%s elements="(\d+)"' % tag, text)
        if m:
            v = int(m.group(1)) + d
            text = text[:m.start(1)] + str(v) + text[m.end(1):]
    bd.write_text(text, encoding="utf-8", newline="\n")
    log("read 修复: 移除错误的数据串转换链，恢复 polyIUse -> 数据")


def build(mode="write", name=None, normalize=True):
    if mode not in SRC:
        log("失败：mode 必须是 write/read")
        return False, None, None
    src_main = SRC[mode]
    if not src_main.exists():
        log("失败：模板未提取 %s（请先提取 templates/file_%s_template.vi）" % (src_main, mode))
        return False, None, None
    name = name or ("file_" + mode)
    src_dir = src_main.parent
    out_dir = GEN_DIR / "extract" / name
    out_vi = GEN_DIR / "out" / (name + ".vi")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(src_dir, out_dir)

    _rename_controls(out_dir, RENAME.get(mode))
    if mode == "read":
        _repair_read(out_dir)

    main_f = out_dir / src_main.name
    t = main_f.read_text(encoding="utf-8")
    t = re.sub(r'(<Section Index="0" Name=")[^"]+(")',
               lambda m: m.group(1) + name + ".vi" + m.group(2), t)
    main_f.write_text(t, encoding="utf-8", newline="\n")

    for fphb in out_dir.glob("*FPHb.xml"):
        ft = fphb.read_text(encoding="utf-8")
        ft = ft.replace("<StdNumMin>-inf (0xFFF0000000000000)</StdNumMin>",
                        "<StdNumMin>-2147483648</StdNumMin>")
        ft = ft.replace("<StdNumMax>inf (0x7FF0000000000000)</StdNumMax>",
                        "<StdNumMax>2147483647</StdNumMax>")
        ft = ft.replace("<StdNumInc>0 (0x0000000000000000)</StdNumInc>", "<StdNumInc>0</StdNumInc>")
        fphb.write_text(ft, encoding="utf-8", newline="\n")

    rc, _ = run_pylabview(["-c", "-m", str(main_f), "-i", str(out_vi)],
                          GEN_DIR / "verify" / ("%s_rebuild.log" % name))
    if not out_vi.exists():
        log("失败：重建失败 rc=%d" % rc)
        return False, None, out_dir
    if normalize:
        ok_n, out_n = normalize_vi(out_vi)
        log("规范化: %s" % ("OK" if ok_n else out_n[-200:]))
    log("生成成功: %s（模板法 file_%s）" % (out_vi, mode))
    return True, out_vi, out_dir


def _parse_grid(s):
    """ "1,2,3;4,5,6" -> [[1.0,2.0,3.0],[4.0,5.0,6.0]] """
    out = []
    for row in s.split(";"):
        row = row.strip()
        if not row:
            continue
        out.append([float(x) for x in row.split(",") if x.strip() != ""])
    return out


def _read_tsv(path):
    """读 TAB 分隔文件 -> 2D float 网格（忽略空尾行）"""
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f.read().splitlines():
            if line == "":
                continue
            rows.append([float(x) for x in line.split("\t") if x.strip() != ""])
    return rows


def run_write(vi, fpath, data_str, append=0, transpose=0):
    fpath = str(Path(fpath).resolve())
    Path(fpath).parent.mkdir(parents=True, exist_ok=True)
    if Path(fpath).exists() and not append:
        Path(fpath).unlink()
    r = subprocess.run([CSCRIPT, "//Nologo", str(VBS["write"]), str(Path(vi).resolve()),
                        fpath, data_str, str(int(append)), str(int(transpose))],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    run_ok = "RUN_OK" in out
    errs = dict(re.findall(r"set_(\w+)_err=(\d+)", out))
    set_ok = all(errs.get(k) == "0" for k in ("data", "path", "append"))
    grid = _parse_grid(data_str)
    if transpose:
        grid = [list(x) for x in zip(*grid)]
    got = None
    ok = False
    if run_ok and set_ok and Path(fpath).exists():
        got = _read_tsv(fpath)
        ok = got == grid
    return {"run_ok": run_ok, "set_ok": set_ok, "expect": grid, "got": got,
            "ok": ok, "out": out.strip()}


def _py_read(vi, fpath):
    """Python COM 运行并读 2D 数组（VBS 无法索引 2D SafeArray）"""
    import pythoncom
    from win32com.client import dynamic
    app = dynamic.Dispatch("LabVIEW.Application")
    v = app.GetVIReference(str(Path(vi).resolve()))
    for name in ("文件路径", "路径"):
        try:
            v.SetControlValue(name, str(Path(fpath).resolve()))
            break
        except Exception:  # noqa: BLE001
            continue
    d = v._oleobj_.GetIDsOfNames("Run")
    if isinstance(d, tuple):
        d = d[0]
    v._oleobj_.Invoke(d, 0, pythoncom.DISPATCH_METHOD, True, False)
    r = v.GetControlValue("数据")
    return [[float(x) for x in row] for row in r]


def run_read(vi, fpath, expect_str, prewrite=True):
    fpath = str(Path(fpath).resolve())
    Path(fpath).parent.mkdir(parents=True, exist_ok=True)
    grid = _parse_grid(expect_str)
    if prewrite:
        with open(fpath, "w", encoding="utf-8", newline="\n") as f:
            for row in grid:
                f.write("\t".join(("%g" % v) for v in row) + "\n")
    got = None
    run_ok = False
    out = ""
    try:
        got = _py_read(vi, fpath)
        run_ok = True
    except Exception as ex:  # noqa: BLE001
        out = str(ex)
    ok = run_ok and isinstance(got, list) and (got == grid or
                                               got == [list(x) for x in zip(*grid)])
    return {"run_ok": run_ok, "expect": grid, "got": got, "ok": ok,
            "out": out.strip()}


def main():
    ap = argparse.ArgumentParser(description="文件处理生成器（模板法）")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build")
    p.add_argument("--mode", default="write", choices=["write", "read"])
    p.add_argument("--name", default=None)
    p.add_argument("--no-normalize", action="store_true")
    q = sub.add_parser("test")
    q.add_argument("--mode", required=True, choices=["write", "read"])
    q.add_argument("--vi", required=True)
    q.add_argument("--path", required=True)
    q.add_argument("--data", default="1,2,3;4,5,6")
    q.add_argument("--append", type=int, default=0)
    q.add_argument("--transpose", type=int, default=0)
    args = ap.parse_args()
    if args.cmd == "build":
        ok, vi, _ = build(args.mode, args.name, normalize=not args.no_normalize)
        if not ok:
            return 2
        print("VI=%s" % vi)
        return 0
    if args.cmd == "test":
        if args.mode == "write":
            r = run_write(args.vi, args.path, args.data, args.append, args.transpose)
        else:
            r = run_read(args.vi, args.path, args.data)
        print("run_ok=%s got=%s expect=%s -> %s"
              % (r["run_ok"], r["got"], r["expect"], "PASS" if r["ok"] else "FAIL"))
        return 0 if r["ok"] else 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
