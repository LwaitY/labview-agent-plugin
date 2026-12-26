#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""env_report — 环境自检（只读，不碰 COM、不启动 LabVIEW）

检查项：Python 版本/位数/可执行文件、三方包版本、仓库 git 状态、config.json、
lvibe_config 解析结果与环境变量覆盖、LabVIEW 安装（版本信息，不连 COM）、
COM 注册视图（64/32 位）、cscript 位数、控制台编码与 GBK 崩溃字符、
requirements 声明 vs 实际安装。产出 gen/verify/env_<时间戳>.json。

用法:
  python -X utf8 tools\\env_report.py
  python -X utf8 tools\\env_report.py --json gen\\verify\\env_demo.json
退出码: 0=无 FAIL（可有 WARN）；1=有 FAIL
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "gen" / "scripts"
CHECKS = []


def add(name, status, detail):
    CHECKS.append({"name": name, "status": status, "detail": detail})
    return status


def _console():
    try:
        sys.path.insert(0, str(SCRIPTS))
        import console_out

        console_out.configure()
    except Exception:  # noqa: BLE001
        pass


def _pkg_version(dist):
    try:
        from importlib.metadata import version

        return version(dist)
    except Exception:  # noqa: BLE001
        return None


def _console_cp():
    try:
        import ctypes

        return int(ctypes.windll.kernel32.GetConsoleOutputCP())
    except Exception:  # noqa: BLE001
        return None


def _pe_machine(exe: Path):
    """读 PE 头 Machine 字段：0x14c=x86(32 位)，0x8664=x64(64 位)"""
    try:
        with open(exe, "rb") as fh:
            head = fh.read(0x40)
            if head[:2] != b"MZ":
                return "not-pe"
            off = struct.unpack_from("<I", head, 0x3C)[0]
            fh.seek(off)
            sig = fh.read(6)
            if sig[:4] != b"PE\0\0":
                return "not-pe"
            m = struct.unpack_from("<H", sig, 4)[0]
            return {0x14C: "x86", 0x8664: "x64", 0xAA64: "arm64"}.get(m, hex(m))
    except Exception as exc:  # noqa: BLE001
        return "err:%r" % (exc,)


def _file_version(exe: Path):
    try:
        import win32api

        info = win32api.GetFileVersionInfo(str(exe), "\\")
        ms, ls = info["FileVersionMS"], info["FileVersionLS"]
        return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:  # noqa: BLE001
        return None


def check_python():
    v = sys.version_info
    bits = 64 if sys.maxsize > 2 ** 32 else 32
    status = "OK" if v >= (3, 10) else "FAIL"
    add("python", status, "%d.%d.%d %d-bit at %s (utf8_mode=%s)"
        % (v[0], v[1], v[2], bits, sys.executable, getattr(sys.flags, "utf8_mode", "?")))


def check_packages():
    want = {
        "pywin32": _pkg_version("pywin32"),
        "Pillow": _pkg_version("Pillow"),
        "lxml": _pkg_version("lxml"),
    }
    hard = {"pywin32": want["pywin32"], "Pillow": want["Pillow"]}
    status = "OK" if all(hard.values()) else "FAIL"
    add("packages", status, "pywin32=%s Pillow=%s lxml=%s" % (want["pywin32"], want["Pillow"], want["lxml"]))

    if not want["lxml"]:
        add("packages.lxml", "WARN", "lxml 未安装，但 pylabview 回提取用到")
    elif not _pkg_version("pytest"):
        pass
    tools = {k: _pkg_version(k) for k in ("pytest", "ruff", "mypy")}
    miss = [k for k, val in tools.items() if not val]
    add("packages.dev-tools", "WARN" if miss else "OK",
        "pytest/ruff/mypy: %s" % ("、".join("%s=%s" % (k, v) for k, v in tools.items())))


def check_requirements():
    req = ROOT / "requirements.txt"
    if not req.exists():
        add("requirements", "WARN", "requirements.txt 不存在")
        return
    lines = [ln.strip() for ln in req.read_text(encoding="utf-8", errors="replace").splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    names = []
    for ln in lines:
        nm = ln.split(";")[0].replace(">", " ").replace("=", " ").split()[0].strip()
        names.append(nm.lower())
    notes = []
    if "lxml" not in names:
        notes.append("lxml 被代码使用但未声明")
    if any("==" not in ln for ln in lines):
        notes.append("未精确锁版本(无 ==，无法复现构建)")
    add("requirements", "WARN" if notes else "OK", "声明 %s；%s" % (lines, "；".join(notes) or "无问题"))


def check_repo():
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT),
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        br = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(ROOT),
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT),
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        n = len([x for x in (dirty.stdout or "").splitlines() if x.strip()])
        add("git", "OK", "HEAD=%s branch=%s dirty=%d" % (head.stdout.strip() or "?",
                                                         br.stdout.strip() or "?", n))
    except Exception as exc:  # noqa: BLE001
        add("git", "WARN", "无法读取 git 状态: %r" % (exc,))


def check_config():
    cfg_path = ROOT / "config.json"
    if not cfg_path.exists():
        add("config.json", "FAIL", "缺少 config.json")
        return None
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        add("config.json", "FAIL", "解析失败: %r" % (exc,))
        return None
    keys = sorted(cfg)
    add("config.json", "OK", "keys=%s values=%s" % (keys, json.dumps(cfg, ensure_ascii=False)))
    return cfg


def check_lvibe():
    try:
        sys.path.insert(0, str(SCRIPTS))
        import lvibe_config as lc
    except Exception as exc:  # noqa: BLE001
        add("lvibe_config", "FAIL", "import 失败: %r" % (exc,))
        return
    rows = {}
    for fn, env in (("labview_dir", "LABVIEW_DIR"), ("cscript", "CSCRIPT"),
                    ("pylabview_dir", "PYLABVIEW_DIR")):
        try:
            val = getattr(lc, fn)()
        except Exception as exc:  # noqa: BLE001
            val = "ERR:%r" % (exc,)
        exists = isinstance(val, Path) and val.exists()
        rows[fn] = {"value": str(val), "exists": exists,
                    "env_override": bool(os.environ.get(env))}
    bad = [k for k, v in rows.items() if not v["exists"]]
    add("lvibe_config", "FAIL" if bad else "OK",
        "; ".join("%s=%s(exists=%s%s)" % (k, v["value"], v["exists"],
                                          ",env" if v["env_override"] else "")
                  for k, v in rows.items()))


def check_labview():
    lv_root = Path(r"C:\Program Files (x86)\National Instruments\LabVIEW 2025")
    exe = lv_root / "LabVIEW.exe"
    if not exe.exists():
        add("labview.install", "FAIL", "缺少 %s" % exe)
        return
    ver = _file_version(exe)
    add("labview.install", "OK", "%s size=%d FileVersion=%s vi.lib=%s pe=%s"
        % (exe, exe.stat().st_size, ver, (lv_root / "vi.lib").exists(), _pe_machine(exe)))

    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq LabVIEW.exe", "/NH"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=15).stdout or ""
    except Exception as exc:  # noqa: BLE001
        out = ""
        add("labview.process", "WARN", "tasklist 失败: %r" % (exc,))
        return
    running = "LabVIEW.exe" in out
    add("labview.process", "OK" if running else "WARN",
        "运行中" if running else "未运行（COM 用例与批量回归此时跑不了）")


def check_com_reg():
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"LabVIEW.Application\CLSID") as k:
            clsid = winreg.QueryValueEx(k, "")[0]
    except Exception as exc:  # noqa: BLE001
        add("com.reg", "FAIL", "HKCR\\LabVIEW.Application\\CLSID 读取失败: %r" % (exc,))
        return
    views = {}
    for label, flag in (("64bit", winreg.KEY_WOW64_64KEY), ("32bit", winreg.KEY_WOW64_32KEY)):
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,
                                r"CLSID\%s\LocalServer32" % clsid, 0, winreg.KEY_READ | flag) as k:
                views[label] = winreg.QueryValueEx(k, "")[0]
        except Exception:  # noqa: BLE001
            views[label] = None
    ok32 = bool(views["32bit"])
    add("com.reg", "WARN" if (ok32 and not views["64bit"]) else ("OK" if views["32bit"] else "FAIL"),
        "CLSID=%s LocalServer32 64bit=%s 32bit=%s%s"
        % (clsid, views["64bit"], views["32bit"],
           "  ← 仅 32 位注册：64 位 Python 无法冷启动 COM，须 LabVIEW 已运行或走 SysWOW64 cscript" if ok32 and not views["64bit"] else ""))


def check_cscript():
    pairs = [(r"C:\Windows\System32\cscript.exe", "System32"),
             (r"C:\Windows\SysWOW64\cscript.exe", "SysWOW64")]
    rows = []
    for p, label in pairs:
        pth = Path(p)
        rows.append("%s exists=%s pe=%s" % (label, pth.exists(),
                                            _pe_machine(pth) if pth.exists() else "-"))
    ok = all(Path(p).exists() for p, _ in pairs)
    add("cscript", "OK" if ok else "FAIL", "; ".join(rows))


def check_console():
    cp = _console_cp()
    enc = getattr(sys.stdout, "encoding", None)
    risky = []
    try:
        for p in sorted(SCRIPTS.glob("*.py")):
            text = p.read_text(encoding="utf-8", errors="replace")
            for ch in sorted(set(text)):
                try:
                    ch.encode("cp936")
                except UnicodeEncodeError:
                    risky.append("%s:%r" % (p.name, ch))
                    break
    except Exception:  # noqa: BLE001
        pass
    add("console", "WARN" if (cp != 65001 and risky) else "OK",
        "chcp=%s stdout_enc=%s cp936 不可编码字符出现在: %s"
        % (cp, enc, "、".join(risky) if risky else "无"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    _console()
    t0 = time.time()

    check_python()
    check_packages()
    check_requirements()
    check_repo()
    check_config()
    check_lvibe()
    check_labview()
    check_com_reg()
    check_cscript()
    check_console()

    fails = [c for c in CHECKS if c["status"] == "FAIL"]
    warns = [c for c in CHECKS if c["status"] == "WARN"]
    for c in CHECKS:
        print("[%s] %-22s %s" % (c["status"], c["name"], c["detail"]))
    print("ENV_REPORT=%s fails=%d warns=%d (%.2fs)"
          % ("FAIL" if fails else "PASS", len(fails), len(warns), time.time() - t0))

    ts = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.json) if args.json else (ROOT / "gen" / "verify" / ("env_%s.json" % ts))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "host": {"computer": socket.gethostname(), "user": getpass.getuser(),
                 "platform": platform.platform(), "python": sys.version},
        "checks": CHECKS,
        "verdict": "FAIL" if fails else "PASS",
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("report: %s" % out)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
