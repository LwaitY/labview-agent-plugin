#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lvibe 配置：包根、LabVIEW / pylabview / cscript 路径。

优先级：环境变量 > <包根>/config.json > 自动探测。
- LABVIEW_DIR   LabVIEW 安装目录（含 vi.lib）
- PYLABVIEW_DIR pylabview 目录（含 pylabview/readRSRC.py）
- CSCRIPT       cscript.exe 路径
"""
import json
import os
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
GEN_DIR = SCRIPTS_DIR.parent
PKG_ROOT = GEN_DIR.parent
CONFIG_PATH = PKG_ROOT / "config.json"

DEFAULT_LABVIEW = Path(r"C:\Program Files (x86)\National Instruments\LabVIEW 2025")
DEFAULT_CSCRIPT = Path(r"C:\Windows\SysWOW64\cscript.exe")


def load():
    cfg = {}
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            cfg = {}
    return cfg


CFG = load()


def _resolve(v):
    p = Path(v)
    if not p.is_absolute():
        p = PKG_ROOT / p
    return p


def pylabview_dir():
    env = os.environ.get("PYLABVIEW_DIR")
    if env:
        return _resolve(env)
    if CFG.get("pylabview_dir"):
        p = _resolve(CFG["pylabview_dir"])
        if p.exists():
            return p
    for cand in (PKG_ROOT / "lib" / "pylabview", PKG_ROOT / "pylabview"):
        if cand.exists():
            return cand
    return PKG_ROOT / "lib" / "pylabview"


def labview_dir():
    env = os.environ.get("LABVIEW_DIR")
    if env:
        return _resolve(env)
    if CFG.get("labview_dir"):
        return _resolve(CFG["labview_dir"])
    return DEFAULT_LABVIEW


def cscript():
    env = os.environ.get("CSCRIPT")
    if env:
        return _resolve(env)
    if CFG.get("cscript"):
        return _resolve(CFG["cscript"])
    return DEFAULT_CSCRIPT


def external_python():
    """仓库外的 python.exe；用来「隔着沙箱」去跑 cscript。

    32 位 cscript 的 `CreateObject("LabVIEW.Application")` 在 DSH 沙箱里只有仓库外的
    父进程能成功 —— 父进程在仓库内时 `app` 会是 Empty（save_vi.vbs 报「缺少对象」）。
    返回 None 表示当前解释器本身在仓库外，直接跑 cscript 就行。
    """
    import sys

    exe = Path(sys.executable).resolve()
    try:
        inside = exe.is_relative_to(PKG_ROOT)
    except AttributeError:  # pragma: no cover - py<3.9
        inside = str(exe).lower().startswith(str(PKG_ROOT).lower())
    if not inside:
        return None
    for key in ("LV_GATE_PYTHON", "LV_BRIDGE_PYTHON"):
        env = os.environ.get(key)
        if env and Path(env).exists():
            return Path(env)
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    for cand in sorted((base / "Programs" / "Python").glob("Python3*/python.exe"), reverse=True):
        if cand.exists():
            return cand
    return None


def cscript_argv(args, cscript_path=None):
    """拼出一次 cscript 调用的 argv：必要时套一层仓库外的解释器。"""
    argv = [str(cscript_path or cscript()), "//Nologo"] + [str(a) for a in args]
    py = external_python()
    if py:
        wrap = "import subprocess,sys;sys.exit(subprocess.run(sys.argv[1:]).returncode)"
        argv = [str(py), "-c", wrap] + argv
    return argv
