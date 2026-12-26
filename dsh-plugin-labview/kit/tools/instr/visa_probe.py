"""VISA / 32 位运行时只读探测：回答"要不要装 NI-VISA、装什么"（不加载 DLL、不启 COM）。

只在文件系统与 Python 环境层面取证：
- ``C:\\Windows\\SysWOW64\\visa32.dll`` / ``System32\\visa32.dll`` 是否存在、PE 位数、文件版本；
- IVI Foundation VISA 的 32/64 位 Bin 目录、``Program Files (x86)\\National Instruments\\Shared\\VISA``
  下的运行时目录名；
- 当前 Python 是否 32 位、``py`` 启动器列出哪些解释器、是否有 ``-32`` 变体；
- ``pyvisa`` / ``pyvisa-py`` 是否可导入（只查 ``importlib.util.find_spec``，不 import 包）。

结论映射（写进 JSON 的 ``verdict`` / ``recommendation``）：
- LabVIEW 2025 是 **32 位** 进程，只有 32 位 VISA 运行时才能被它的 ``visa.*`` 节点加载；
- 当前 64 位 Python **无法**加载 32 位 ``visa32.dll``（位数不匹配），所以 Python 直连 VISA
  这条路必须 32 位 Python —— 按 D-003 不装，A 轴主路径仍是 LabVIEW 侧 ``visa.*`` + 真机；
- 无真机时用 ``tools/instr/sim_server.py``（TCP-SCPI）代替仪器，见 ``docs/review/A_AXIS_result.md``。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import shutil
import struct
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

WOW64_VISA = Path(r"C:\Windows\SysWOW64\visa32.dll")
SYS32_VISA = Path(r"C:\Windows\System32\visa32.dll")
IVI_BIN_32 = Path(r"C:\Program Files (x86)\IVI Foundation\VISA\WinNT\Bin")
IVI_BIN_64 = Path(r"C:\Program Files\IVI Foundation\VISA\Win64\Bin")
NI_VISA_SHARED = (
    Path(r"C:\Program Files (x86)\National Instruments\Shared\VISA"),
    Path(r"C:\Program Files\National Instruments\Shared\VISA"),
)
LABVIEW_32_EXE = Path(r"C:\Program Files (x86)\National Instruments\LabVIEW 2025\LabVIEW.exe")
PE_MACHINES = {
    0x014C: "x86",
    0x8664: "x64",
    0xAA64: "arm64",
}


def _pe_machine(path: Path) -> str | None:
    """读 PE 头里的 Machine 字段（只读文件，不加载模块）。"""
    try:
        with path.open("rb") as handle:
            head = handle.read(0x40)
            if len(head) < 0x40 or head[:2] != b"MZ":
                return None
            offset = struct.unpack_from("<I", head, 0x3C)[0]
            handle.seek(offset)
            signature = handle.read(6)
    except OSError:
        return None
    if len(signature) < 6 or signature[:4] != b"PE\0\0":
        return None
    machine = struct.unpack_from("<H", signature, 4)[0]
    return PE_MACHINES.get(machine, f"0x{machine:04X}")


def _file_version(path: Path) -> dict[str, Any]:
    """文件存在性 + 大小 + PE 位数 + 文件版本（pywin32 缺失时只给前三个）。"""
    info: dict[str, Any] = {"path": str(path), "exists": path.is_file()}
    if info["exists"]:
        try:
            info["size"] = path.stat().st_size
        except OSError:
            info["size"] = None
        info["pe_machine"] = _pe_machine(path)
    try:
        import win32api
    except ImportError:
        info["file_version"] = None
        info["file_version_error"] = "pywin32 不可用"
        return info
    if not info["exists"]:
        info["file_version"] = None
        return info
    try:
        pair = win32api.GetFileVersionInfo(str(path), "\\")
        ms_value, ls_value = pair["FileVersionMS"], pair["FileVersionLS"]
        info["file_version"] = (
            f"{ms_value >> 16}.{ms_value & 0xFFFF}.{ls_value >> 16}.{ls_value & 0xFFFF}"
        )
    except Exception as exc:  # pywin32 的异常类型随版本变化，统一降级
        info["file_version"] = None
        info["file_version_error"] = f"{type(exc).__name__}: {exc}"
    return info


def _module_state(name: str) -> dict[str, Any]:
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError) as exc:
        return {"importable": False, "origin": None, "error": f"{type(exc).__name__}: {exc}"}
    origin = None
    if spec is not None and spec.origin:
        origin = spec.origin[:300]
    return {"importable": spec is not None, "origin": origin, "error": None}


def _py_launcher() -> dict[str, Any]:
    """``py -0p``：列出解释器路径并判断有没有 32 位变体。"""
    launcher = shutil.which("py")
    if not launcher:
        return {
            "available": False,
            "interpreters": [],
            "has_32bit": None,
            "error": "PATH 中找不到 py 启动器",
        }
    try:
        result = subprocess.run(
            [launcher, "-0p"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "available": True,
            "interpreters": [],
            "has_32bit": None,
            "error": f"{type(exc).__name__}: {exc}",
        }
    lines = [line.rstrip() for line in (result.stdout or "").splitlines() if line.strip()]
    return {
        "available": True,
        "interpreters": lines,
        "has_32bit": any("-32" in line for line in lines),
        "returncode": result.returncode,
        "error": None if result.returncode == 0 else (result.stderr or "").strip()[:300],
    }


def _ni_visa_runtime_dirs() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for root in NI_VISA_SHARED:
        if not root.is_dir():
            found.append({"path": str(root), "exists": False, "versions": []})
            continue
        try:
            versions = sorted(
                child.name
                for child in root.iterdir()
                if child.is_dir() and any(ch.isdigit() for ch in child.name)
            )
        except OSError:
            versions = []
        found.append({"path": str(root), "exists": True, "versions": versions})
    return found


def probe() -> dict[str, Any]:
    """采集一次完整快照（只读；调用两次结果可能只有 probe_time 不同）。"""
    bits = struct.calcsize("P") * 8
    data: dict[str, Any] = {
        "probe_time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "host": platform.node(),
        "os": platform.platform(),
        "python": {
            "executable": sys.executable,
            "version": platform.python_version(),
            "bits": bits,
            "is_32bit": bits == 32,
            "prefix": sys.prefix,
        },
        "visa32_syswow64": _file_version(WOW64_VISA),
        "visa32_system32": _file_version(SYS32_VISA),
        "ivi_visa_bin32_exists": IVI_BIN_32.is_dir(),
        "ivi_visa_bin32_visa32": _file_version(IVI_BIN_32 / "visa32.dll"),
        "ivi_visa_bin64_exists": IVI_BIN_64.is_dir(),
        "ni_visa_shared": _ni_visa_runtime_dirs(),
        "pyvisa": _module_state("pyvisa"),
        "pyvisa_py": _module_state("pyvisa_py"),
        "labview_32bit": _file_version(LABVIEW_32_EXE),
        "py_launcher": _py_launcher(),
    }
    data["verdict"], data["recommendation"] = _verdict(data)
    return data


def _verdict(data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    have32 = bool(data["visa32_syswow64"].get("exists"))
    have64 = bool(data["visa32_system32"].get("exists"))
    python_32 = bool(data["python"].get("is_32bit"))
    launcher = data.get("py_launcher") or {}
    needs: list[str] = []
    notes: list[str] = []
    if not have32:
        needs.append("32 位 VISA 运行时（SysWOW64\\visa32.dll 缺失）")
    if not data["labview_32bit"].get("exists"):
        needs.append("LabVIEW 2025 32 位安装（路径不存在）")
    if not have32:
        notes.append(
            "LabVIEW 2025 是 32 位进程：没有 32 位 VISA 运行时，visa.* 节点会报"
            "'VISA 库未找到/无法定位 VISA'。"
        )
    if python_32 and have32:
        notes.append("当前 Python 是 32 位且 32 位 VISA 在位，理论上可直接加载 visa32.dll。")
    elif have32 and not python_32:
        notes.append(
            "当前 Python 是 64 位，不能加载 32 位 visa32.dll；Python 直连 VISA 需 32 位 Python"
            "（按 D-003 不装）。"
        )
    if launcher.get("has_32bit") is False:
        notes.append("py 启动器没有 32 位解释器变体。")
    verdict = {
        "labview32_can_use_visa": have32,
        "python_can_load_visa_directly": python_32 and have32,
        "visa64_present": have64,
        "visa64_only_installed": have64 and not have32,
        "needs_install": needs,
        "ready_for_g2_visa_test": have32,
        "notes": notes,
    }
    recommendation: list[str] = []
    if not have32:
        if have64:
            recommendation.append(
                f"当前只装了 64 位 VISA（System32\\visa32.dll "
                f"{data['visa32_system32'].get('file_version') or '?'}，PE="
                f"{data['visa32_system32'].get('pe_machine') or '?'}），32 位运行时缺失。"
            )
        recommendation.append(
            "装 NI-VISA 运行时（32 位组件必装）：选 2024 Q3 或更新的版本（与 LabVIEW 2025 匹配），"
            "安装时保留 VISA Runtime 组件即可，不需要 MAX/InstrumentStudio。"
        )
        recommendation.append(
            "装完重启，再跑一次 `python -X utf8 tools/instr/visa_probe.py --json` 确认 "
            "SysWOW64\\visa32.dll 出现（expected pe_machine=x86、file_version 有值）。"
        )
        recommendation.append(
            "随后请用户在 GUI 里跑 G2 的 visa.open/visa.query 到真机；离线阶段用 "
            "`tools/instr/sim_server.py` 的 TCP 假仪器替身。"
        )
    else:
        recommendation.append("32 位 VISA 运行时已在位：可直接进入 G2 真机验收（请用户 GUI 操作）。")
    if not python_32:
        recommendation.append(
            "不要为此装 32 位 Python：Python 侧走 System Exec（D-003）或用 TCP-SCPI 模拟器，"
            "VISA 只留在 LabVIEW 侧。"
        )
    if not data["pyvisa"]["importable"]:
        recommendation.append("未安装 pyvisa（本任务不需要；A 轴不走 Python-VISA）。")
    return verdict, recommendation


def render_text(data: dict[str, Any]) -> str:
    """把 probe JSON 渲染成给人看的几行摘要。"""
    python = data["python"]
    visa32 = data["visa32_syswow64"]
    verdict = data["verdict"]
    lines = [
        f"PROBE_TIME       {data['probe_time']}",
        f"PYTHON           {python['version']} ({python['bits']}-bit) {python['executable']}",
        f"VISA32_SYSWOW64  exists={visa32.get('exists')} "
        f"size={visa32.get('size')} pe={visa32.get('pe_machine')} "
        f"version={visa32.get('file_version')}",
        f"VISA32_SYSTEM32  exists={data['visa32_system32'].get('exists')} "
        f"pe={data['visa32_system32'].get('pe_machine')}",
        f"IVI_VISA32_32BIT exists={data['ivi_visa_bin32_visa32'].get('exists')} "
        f"pe={data['ivi_visa_bin32_visa32'].get('pe_machine')}",
        f"NI_VISA_SHARED   {[item['versions'] for item in data['ni_visa_shared']]}",
        f"PYVISA           importable={data['pyvisa']['importable']}",
        f"PY_LAUNCHER      has_32bit={data['py_launcher'].get('has_32bit')}",
        f"VERDICT          labview32_can_use_visa={verdict['labview32_can_use_visa']} "
        f"python_can_load_visa_directly={verdict['python_can_load_visa_directly']} "
        f"ready_for_g2={verdict['ready_for_g2_visa_test']}",
        "RECOMMENDATION",
        *[f"  - {item}" for item in data["recommendation"]],
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="visa_probe.py", description="VISA / 32 位运行时只读探测（不加载 DLL、不启 COM）"
    )
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    parser.add_argument("--out", help="把 JSON 写到文件（UTF-8，无 BOM）")
    args = parser.parse_args(argv)
    data = probe()
    if args.out:
        Path(args.out).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(render_text(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
