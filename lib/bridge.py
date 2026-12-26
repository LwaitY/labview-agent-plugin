#!/usr/bin/env python
"""LabVIEW COM bridge used by the dsh-plugin-labview Host plugin.

Every command prints exactly one JSON object on stdout and never raises to the
caller: a COM failure becomes {"ok": false, "error": {...}} with exit code 1, so
the Node side can report the real reason instead of a stack trace.

Commands
    status                 is LabVIEW running, its version, how many VIs are in memory
    open   --vi PATH       load a VI, report its name and front-panel control count
    run    --vi PATH       load and run a VI (waits for completion), then read the panel
    read   --vi PATH       read every front-panel control value of a VI
    set    --vi PATH --name LABEL --value JSON   set one control, then read it back

The calls mirror gen/scripts/*.vbs, which are known to work on this machine:
GetObject("", "LabVIEW.Application") -> GetVIReference -> Run / GetControlValue /
SetControlValue. Nothing here closes a VI or quits LabVIEW: the user's own
session must survive a tool call.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

PROGID = "LabVIEW.Application"


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.stdout.write("\n")
    sys.stdout.flush()


def fail(message: str, **extra) -> dict:
    payload = {"ok": False, "error": {"message": message}}
    payload["error"].update(extra)
    return payload


def jsonable(value):
    """COM hands back VARIANTs: tuples for arrays, Decimals, bytes for strings."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    try:
        return str(value)
    except Exception:
        return None


def process_running() -> bool:
    try:
        done = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq LabVIEW.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return "LabVIEW.exe" in (done.stdout or "")
    except Exception:
        return False


def connect(allow_launch: bool):
    """Attach to the running LabVIEW; only start one when explicitly allowed."""
    import win32com.client as com  # imported late so `status` works without pywin32

    try:
        return com.GetActiveObject(PROGID), "attached"
    except Exception:
        if not allow_launch:
            raise
        app = com.Dispatch(PROGID)
        # Dispatch 对已注册的本地服务器会返回"正在运行的实例"，所以进程在就别报 launched
        return app, "attached" if process_running() else "launched"


def offline_panel(vi_path: str, timeout: int = 240) -> dict:
    """精确读一个 VI：控件清单/端子/类型走离线 heap 解析，活值走 32 位 cscript 桥。

    为什么不能只靠 COM：LabVIEW Automation 的 `VirtualInstrument` **没有 FPControls 集合**
    （实测 438「对象不支持此属性或方法」），枚举控件的路根本不存在；
    而 64 位 pywin32 连不上 32 位 LabVIEW（-2147221021），所以值也要走 32 位 cscript。
    """
    import os
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    script = repo / "tools" / "lv_bridge.py"
    if not script.is_file():
        return {"ok": False, "error": f"找不到 {script}"}
    # 默认用当前解释器（须在工作区之外，见 core/lib/lvcore.py 的说明）；也可用 LV_PY 显式指定
    py = os.environ.get("LV_PY") or sys.executable
    if not Path(py).is_file():
        return {"ok": False, "error": f"找不到工作区外解释器：{py}（可用环境变量 LV_PY 指定）"}
    cmd = [py, "-X", "utf8", str(script), "panel", "--vi", str(Path(vi_path).resolve()),
           "--json", "--diagram"]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)
    out = (done.stdout or "").strip()
    if done.returncode != 0:
        detail = (done.stderr or out or "32 位桥失败").strip()
        return {"ok": False, "error": detail[-800:]}
    start = out.find("{")
    try:
        return json.loads(out[start:]) if start >= 0 else {"ok": False, "error": out[:300]}
    except Exception as exc:
        return {"ok": False, "error": f"无法解析桥输出 {out[:300]!r}: {exc}"}


def control_values(vi) -> list:
    rows = []
    try:
        count = int(vi.FPControls.Count)
    except Exception:
        count = 0
    for index in range(1, count + 1):
        label = None
        try:
            label = str(vi.FPControls.Item(index).Label.Text)
        except Exception:
            continue
        value = None
        try:
            value = jsonable(vi.GetControlValue(label))
        except Exception as exc:  # clusters/refnums may refuse a plain read
            value = {"unreadable": str(exc)}
        rows.append({"label": label, "value": value})
    return rows


def open_vi(vi_path: str, allow_launch: bool):
    app, how = connect(allow_launch)
    vi = app.GetVIReference(vi_path)
    info = {"name": None, "fp_controls": None}
    try:
        info["name"] = str(vi.Name)
    except Exception:
        pass
    try:
        info["fp_controls"] = int(vi.FPControls.Count)
    except Exception:
        pass
    return app, vi, info, how


def probe32(timeout: int = 90) -> dict:
    """32 位 cscript 的真判据：64 位 pywin32 连不上 32 位 LabVIEW 时会假阴性。"""
    import os
    from pathlib import Path

    repo = Path(__file__).resolve().parents[2]
    script = repo / "tools" / "lv_bridge.py"
    py = os.environ.get("LV_PY") or sys.executable
    if not script.is_file() or not Path(py).is_file():
        return {"ok": False, "error": f"缺 {script} 或解释器 {py}"}
    done = subprocess.run([py, "-X", "utf8", str(script), "probe", "--json"],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)
    out = (done.stdout or "").strip()
    start = out.find("{")
    if done.returncode != 0 or start < 0:
        return {"ok": False, "error": (done.stderr or out or "probe 失败").strip()[-500:]}
    try:
        payload = json.loads(out[start:])
    except Exception as exc:
        return {"ok": False, "error": f"无法解析 {out[:200]!r}: {exc}"}
    payload["ok"] = True
    return payload


def cmd_status(_args) -> dict:
    running = process_running()
    if not running:
        return {"ok": True, "running": False, "note": "LabVIEW 未运行；open/run 会尝试启动它"}
    b32 = probe32()
    try:
        app, how = connect(allow_launch=False)
    except Exception as exc:
        return {
            "ok": True,
            "running": True,
            "attached": bool(b32.get("ok")),
            "com64": {"attached": False, "error": str(exc)},
            "bridge32": b32,
            "note": ("64 位 pywin32 连不上 32 位 LabVIEW（-2147221021 属位宽限制，不是故障）；"
                     "读写实际走 32 位 cscript 桥，见 bridge32"),
        }
    payload = {"ok": True, "running": True, "attached": True, "how": how, "bridge32": b32}
    try:
        payload["version"] = str(app.Version)
    except Exception:
        pass
    try:
        payload["vis_in_memory"] = int(app.AllVIs.Count)
    except Exception:
        pass
    return payload


def cmd_open(args) -> dict:
    _app, _vi, info, how = open_vi(args.vi, args.launch)
    precise = offline_panel(args.vi)
    return {"ok": True, "how": how, **info,
            "controls": precise.get("controls") if precise.get("ok") else None,
            "connector": precise.get("connector") if precise.get("ok") else None}


def cmd_run(args) -> dict:
    app, vi, info, how = open_vi(args.vi, args.launch)
    try:
        vi.Run(True)
        waited = True
    except Exception:
        vi.Run(False)
        waited = False
    # 跑完立刻用 32 位桥读活值：COM 侧读不到控件清单（没有 FPControls），但 rs 值要实时
    precise = offline_panel(args.vi)
    controls = precise.get("controls") if precise.get("ok") else control_values(vi)
    return {"ok": True, "how": how, "waited": waited, **info, "controls": controls}


def cmd_read(args) -> dict:
    """精确读：先走离线 IR + 32 位活值；不成再退回老的 COM 枚举（基本读不到）。"""
    precise = offline_panel(args.vi)
    if precise.get("ok"):
        return {"ok": True, "how": "bridge32+vi_ir", "path": str(args.vi),
                "name": precise.get("name"), "controls": precise.get("controls") or [],
                "connector": precise.get("connector"),
                "subvi_refs": precise.get("subvi_refs"),
                "diagram": precise.get("diagram"),
                "degradations": precise.get("degradations"),
                "com_warn": precise.get("com_warn")}
    _app, vi, info, how = open_vi(args.vi, args.launch)
    return {"ok": True, "how": how, "precise_error": precise.get("error"),
            **info, "controls": control_values(vi)}


def cmd_set(args) -> dict:
    try:
        value = json.loads(args.value)
    except Exception:
        value = args.value
    _app, vi, info, how = open_vi(args.vi, args.launch)
    vi.SetControlValue(args.name, value)
    back = None
    try:
        back = jsonable(vi.GetControlValue(args.name))
    except Exception as exc:
        back = {"unreadable": str(exc)}
    return {"ok": True, "how": how, **info, "label": args.name, "written": value, "readback": back}


COMMANDS = {
    "status": cmd_status,
    "open": cmd_open,
    "run": cmd_run,
    "read": cmd_read,
    "set": cmd_set,
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="LabVIEW COM bridge for dsh-plugin-labview")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--vi", help="VI 的绝对路径")
    parser.add_argument("--name", help="控件标签（与前面板上显示的名字逐字一致）")
    parser.add_argument("--value", help="要写入的值（JSON；纯字符串可省略引号）")
    parser.add_argument(
        "--no-launch",
        dest="launch",
        action="store_false",
        help="LabVIEW 没开时不要自动启动",
    )
    parser.set_defaults(launch=True)
    args = parser.parse_args(argv)

    if args.command in ("open", "run", "read", "set") and not args.vi:
        emit(fail("缺少 --vi（VI 绝对路径）"))
        return 2
    if args.command == "set" and (not args.name or args.value is None):
        emit(fail("set 需要 --name 与 --value"))
        return 2

    try:
        emit(COMMANDS[args.command](args))
        return 0
    except Exception as exc:
        emit(fail(str(exc), type=type(exc).__name__))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
