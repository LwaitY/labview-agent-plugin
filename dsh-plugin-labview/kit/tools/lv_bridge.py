#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lv_bridge.py —— LabVIEW 自动化桥（32 位 cscript / VBScript）。

为什么不用 pywin32
------------------
本机 LabVIEW.Application 的注册是「裂开」的：
  * ProgID LabVIEW.Application 只登记在 64 位视图（HKLM\\SOFTWARE\\Classes）
  * CLSID {9A872070-0A06-11D1-90B7-00A024CE2744} 本体只在 32 位视图（WOW6432Node）
结果：64 位 Dispatch → "服务器运行失败(-2146959355)"，
      GetActiveObject → "操作无法使用(-2147221021)"（bridge.py:73 的死路）。
而 32 位 cscript + CreateObject 能挂上正在运行的 IDE（不另起实例，符合 D-001）。
已补齐 HKCU\\Software\\Classes\\CLSID\\{9A872070-...} 的 LocalServer32 作为兜底。

铁律：调用方解释器必须在工作区之外
----------------------------------
D:\\labviewAI 下任何 python.exe（含 gen\\tmp\\.venv）派生的子进程都会被沙箱盒住：
cscript 报 429、tasklist 只返回 7 行。已验证「系统 python -> venv python -> cscript」
依然是 429，说明盒子跟着进程镜像路径走，与父进程无关。
所以跑本模块请用工作区之外的官方系统 Python（如 C:/Python312/python.exe；也可用环境变量 LV_PY 指定）。
probe() 会先自检，盒内会给出明确报错而不是让你去猜。

设计要点
--------
* VBS 一律以 UTF-16LE + BOM 落盘（cscript 按 ANSI 读源文件，中文标签必须这么写）。
* 结果不靠 stdout：cscript 控制台是 ANSI 代码页，中文描述会乱码。
  改由 VBS 用 ADODB.Stream 写 UTF-16 结果文件，Python 按 utf-16 读回。
* 只做 LabVIEW 自动化接口真正有的四件事：load / save / set / get / run。
  ConnectorPane、FPControls 在 LV 2025 上是 438（不支持此属性或方法），别试。

命令行
------
  python tools/lv_bridge.py probe
  python tools/lv_bridge.py load  --vi PATH
  python tools/lv_bridge.py save  --vi PATH
  python tools/lv_bridge.py run   --vi PATH --set 输入A=3 --set 输入B=5 --get 结果
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

PROGID = "LabVIEW.Application"
_REPO = Path(__file__).resolve().parent.parent
CSCRIPT = Path(os.environ.get("WINDIR", r"C:\Windows")) / "SysWOW64" / "cscript.exe"
SYS_PY = sys.executable  # 当前解释器（须在工作区外；可用 LV_PY 覆盖后重启）


def _home() -> Path:
    """产物统一落点：LVCORE_HOME → <当前工作区>/.labview。

    不走 tempfile.gettempdir()：受限环境里 %TEMP% 不可写时它会静默退回当前目录，
    job.vbs 就撒进工作区根目录了。
    """
    env = os.environ.get("LVCORE_HOME")
    base = Path(env).expanduser() if env else Path.cwd() / ".labview"
    base = base.resolve()
    (base / "tmp").mkdir(parents=True, exist_ok=True)
    return base


# ---------------------------------------------------------------- 异常

class LvBridgeError(RuntimeError):
    """桥本身出问题（找不到 cscript / 被沙箱盒住 / 没有 LabVIEW）。"""


class LvError(RuntimeError):
    """LabVIEW 返回的错误（带原始错误码，例如 5502 / 6503 / 5574）。"""

    def __init__(self, code, message: str, stage: str = ""):
        self.code = code
        self.message = message
        self.stage = stage
        super().__init__(message)

    def __str__(self) -> str:  # pragma: no cover - 显示用
        return f"[{self.stage}] LabVIEW error {self.code}: {self.message}"


# ---------------------------------------------------------------- 盒内自检

def _boxed() -> bool:
    """判断当前解释器是否落在工作区里（会被沙箱盒住）。"""
    try:
        return Path(sys.executable).resolve().is_relative_to(_REPO)
    except (AttributeError, OSError):  # py<3.9 或路径异常
        return str(Path(sys.executable).resolve()).lower().startswith(str(_REPO).lower())


def _require_unboxed(stage: str) -> None:
    if _boxed():
        raise LvBridgeError(
            f"解释器在工作区内，COM 不通：{sys.executable}\n"
            f"  改用工作区外的解释器，例如：\n"
            f'  & "{SYS_PY}" -X utf8 {Path(__file__).relative_to(_REPO)} {stage} ...'
        )


# ---------------------------------------------------------------- VBS 执行

_HEAD_TPL = """Option Explicit
Dim outPath, viPath, rc, stage, oStm
outPath = WScript.Arguments(0)
If WScript.Arguments.Count > 1 Then viPath = WScript.Arguments(1)
Set oStm = CreateObject("ADODB.Stream")
oStm.Type = 2
oStm.Charset = "unicode"
oStm.Open
Sub Emit(k, v)
  oStm.WriteText k & "=" & v & vbCrLf
End Sub
' 关键：结果流在内存里，必须显式落盘——早退分支如果直接 WScript.Quit，
' 结果文件就永远不会被写出来（这就是坏 VI 一开始"悄无声息"的原因）。
Sub Finish()
  On Error Resume Next
  oStm.SaveToFile outPath, 2
  oStm.Close
End Sub
Dim app, vi, r
On Error Resume Next
Set app = CreateObject("__PROGID__")
__BODY__
Finish
WScript.Echo "BRIDGE_DONE"
"""

_HEAD = _HEAD_TPL.replace("__PROGID__", PROGID)


def _run_vbs_inner(body: str, args: list[str], timeout: int = 180) -> dict:
    if not CSCRIPT.exists():
        raise LvBridgeError(f"找不到 32 位 cscript：{CSCRIPT}")
    td = _home() / "tmp" / ("job-" + uuid.uuid4().hex[:10])
    td.mkdir(parents=True, exist_ok=True)
    try:
        vbs = td / "job.vbs"
        res = td / "result.txt"
        # 每个早退分支前都要先落盘，否则结果文件丢失
        body = body.replace("WScript.Quit 0", "Finish : WScript.Quit 0")
        vbs.write_text(_HEAD.replace("__BODY__", body), encoding="utf-16")
        cmd = [str(CSCRIPT), "//nologo", str(vbs), str(res)] + [str(a) for a in args]
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
        if not res.exists():
            raise LvBridgeError(
                f"cscript 未产出结果文件（rc={proc.returncode}）\n"
                f"  stdout={proc.stdout.strip()[:300]!r}\n"
                f"  stderr={proc.stderr.strip()[:300]!r}\n"
                f"  若是 429 / ActiveX 部件不能创建对象，多为解释器在工作区内被盒住，"
                f"或 LabVIEW 未运行。"
            )
        text = res.read_text(encoding="utf-16")
    finally:
        shutil.rmtree(td, ignore_errors=True)
    out: dict = {}
    for line in text.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


def _check(res: dict, stage: str) -> dict:
    """把 VBS 的结果字典翻成 ok/raise（按 <stage>_ERR / 任意 *_ERR / ERR 的顺序）。"""
    keys = [f"{stage}_ERR"] + [k for k in res if k.endswith("_ERR") and k != f"{stage}_ERR"]
    keys.append("ERR")
    for key in keys:
        err = res.get(key)
        if not err:
            continue
        code, _, msg = err.partition("|")
        try:
            code_n = int(code)
        except ValueError:
            code_n = -1
        raise LvError(code_n, msg or err, key[:-4])
    return res


# ---------------------------------------------------------------- 公开 API

def probe(timeout: int = 60) -> dict:
    """自检通道：能否 CreateObject 并拿到 Version。"""
    _require_unboxed("probe")
    res = _run_vbs(
        'If Err.Number <> 0 Then Emit "ERR", Err.Number & "|" & Err.Description : WScript.Quit 0\n'
        'If app Is Nothing Then Emit "ERR", "-1|CreateObject 返回 Nothing" : WScript.Quit 0\n'
        'Emit "VERSION", app.Version\n',
        [],
        timeout=timeout,
    )
    return _check(res, "create")


def load(vi_path) -> dict:
    """让 LabVIEW 真正加载 VI。加载不了就是加载不了——这是不可绕过的判据。"""
    vi_path = str(Path(vi_path).resolve())
    if not Path(vi_path).exists():
        raise FileNotFoundError(vi_path)
    _require_unboxed("load")
    res = _run_vbs(
        'If Err.Number <> 0 Then Emit "ERR", Err.Number & "|" & Err.Description : WScript.Quit 0\n'
        'Err.Clear\n'
        'Set vi = app.GetVIReference(viPath)\n'
        'If Err.Number <> 0 Then Emit "load_ERR", Err.Number & "|" & Err.Description : WScript.Quit 0\n'
        'Emit "NAME", vi.Name\n'
        'Emit "PATH", vi.Path\n',
        [vi_path],
    )
    res = _check(res, "load")
    return {"ok": True, "name": res.get("NAME"), "path": res.get("PATH"), "vi_path": vi_path}


def save(vi_path) -> dict:
    """加载并保存（触发 LabVIEW 重算/规范化 heap）。"""
    vi_path = str(Path(vi_path).resolve())
    _require_unboxed("save")
    res = _run_vbs(
        'If Err.Number <> 0 Then Emit "ERR", Err.Number & "|" & Err.Description : WScript.Quit 0\n'
        'Err.Clear\n'
        'Set vi = app.GetVIReference(viPath)\n'
        'If Err.Number <> 0 Then Emit "load_ERR", Err.Number & "|" & Err.Description : WScript.Quit 0\n'
        'Err.Clear\n'
        'vi.SaveInstrument\n'
        'If Err.Number <> 0 Then\n'
        '  Emit "SAVE1_ERR", Err.Number & "|" & Err.Description\n'
        '  Err.Clear\n'
        '  vi.Save\n'
        '  If Err.Number <> 0 Then Emit "save_ERR", Err.Number & "|" & Err.Description\n'
        'End If\n'
        'If Not oStm Is Nothing Then Emit "SAVED", "1"\n',
        [vi_path],
    )
    _check(res, "save")
    return {"ok": True, "vi_path": vi_path, "saved": bool(res.get("SAVED"))}


def _panel_values(vi_path, labels, timeout: int = 180):
    """按标签读活值。LabVIEW 不在场就退化成「只有离线结构、没有值」。"""
    if not labels:
        return {}, None
    body = "\n".join([
        'Dim k, val',
        'If Err.Number <> 0 Then Emit "ERR", Err.Number & "|" & Err.Description : WScript.Quit 0',
        'Err.Clear',
        'Set vi = app.GetVIReference(viPath)',
        'If Err.Number <> 0 Then Emit "load_ERR", Err.Number & "|" & Err.Description : '
        'WScript.Quit 0',
        'For k = 2 To WScript.Arguments.Count - 1',
        '  Err.Clear',
        '  val = ""',
        '  val = vi.GetControlValue(WScript.Arguments(k))',
        '  If Err.Number <> 0 Then val = "<unreadable>"',
        '  Err.Clear',
        '  Emit "C" & CStr(k - 1), val',
        'Next',
    ])
    try:
        res = _check(_run_vbs(body, [vi_path] + labels, timeout=timeout), "panel")
    except (LvBridgeError, LvError) as exc:
        return {}, str(exc)
    values = {}
    for key, val in res.items():
        if key.startswith("C") and key[1:].isdigit():
            values[int(key[1:]) - 1] = val
    return values, None


def panel(vi_path, timeout: int = 180, with_diagram: bool = False) -> dict:
    """精确读前面板：标签 + 类型 + uid + 端子号 + 当前值（不运行 VI）。

    分工必须这么切：LabVIEW 的 Automation 里 `VirtualInstrument` **没有 FPControls 集合**
    （实测 438「对象不支持此属性或方法」），COM 枚举不了控件；
    控件清单只能从 heap 读（`tools/vi_ir.py`），拿到标签后再 `GetControlValue` 取活值。
    连接器细节（pattern / slots / 端子方向 / 子VI 依赖）也在离线 IR 里，见 `vi_ir.py`。
    """
    vi_path = str(Path(vi_path).resolve())
    if not Path(vi_path).exists():
        raise FileNotFoundError(vi_path)
    _require_unboxed("panel")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import vi_ir  # 同目录的离线 IR 读器（纯 python，不需要 LabVIEW）

    ir = vi_ir.analyze(vi_path)
    items = []
    for kind, key in (("control", "controls"), ("indicator", "indicators")):
        for c in ir.get(key) or []:
            items.append({
                "label": c.get("name") or "",
                "kind": kind,
                "class": c.get("type") or "",
                "type_desc": c.get("type_desc"),
                "type_tree": c.get("type_tree"),
                "uid": c.get("uid"),
                "on_connector": bool(c.get("on_connector")),
                "terminal_index": c.get("terminal_index"),
            })
    labels = [it["label"] for it in items if it["label"]]
    values, warn = _panel_values(vi_path, labels, timeout=timeout)
    rows = []
    for idx, it in enumerate(items):
        it["index"] = idx + 1
        # _panel_values 的键是从 0 开始的序号（VBS 里 Emit 的 C 序号减了 1），别拿 1-based 的 index 去取
        it["value"] = values.get(idx, "<no-com-read>")
        rows.append(it)
    return {"ok": True, "vi_path": vi_path, "name": ir.get("vi_name"),
            "count": len(rows), "controls": rows, "com_warn": warn,
            "connector": ir.get("connector"), "subvi_refs": ir.get("subvi_refs"),
            "diagram": vi_ir.diagram(vi_path) if with_diagram else None,
            "degradations": ir.get("degradations")}


def _vbs_literal(value) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(float(value)) if isinstance(value, float) else str(value)
    if isinstance(value, (list, tuple)):
        inner = ", ".join(_vbs_literal(v) for v in value)
        return f"Array({inner})"
    text = str(value).replace('"', '""')
    return f'"{text}"'


def run(vi_path, inputs: dict | None = None, outputs: list | None = None,
        timeout: int = 300) -> dict:
    """设输入 → 跑 → 读输出。返回值形状 {"ok":True,"values":{...}}。"""
    vi_path = str(Path(vi_path).resolve())
    _require_unboxed("run")
    inputs = inputs or {}
    outputs = list(outputs or [])
    body = [
        'If Err.Number <> 0 Then Emit "ERR", Err.Number & "|" & Err.Description : WScript.Quit 0',
        'Err.Clear',
        'Set vi = app.GetVIReference(viPath)',
        'If Err.Number <> 0 Then Emit "load_ERR", Err.Number & "|" & Err.Description : WScript.Quit 0',
    ]
    for name, value in inputs.items():
        esc = name.replace('"', '""')
        body.append(f'Err.Clear\nvi.SetControlValue "{esc}", {_vbs_literal(value)}')
        body.append(f'If Err.Number <> 0 Then Emit "set_ERR", Err.Number & "|" & '
                    f'Err.Description & " [输入 {esc}]"')
    body.append('Err.Clear\nvi.Run False')
    body.append('If Err.Number <> 0 Then Emit "run_ERR", Err.Number & "|" & Err.Description')
    for name in outputs:
        esc = name.replace('"', '""')
        body.append(f'Err.Clear\nr = vi.GetControlValue("{esc}")')
        body.append(f'If Err.Number <> 0 Then Emit "get_ERR", Err.Number & "|" & '
                    f'Err.Description & " [输出 {esc}]"')
        body.append(f'If Err.Number = 0 Then Emit "OUT:{esc}", r')
    res = _run_vbs("\n".join(body), [vi_path], timeout=timeout)
    _check(res, "run")
    values = {k[4:]: v for k, v in res.items() if k.startswith("OUT:")}
    return {"ok": True, "vi_path": vi_path, "values": values, "raw": res}


# ------------------------------------------------ 并发锁 / 模态弹窗防护
# 现场（2026-12-13）：并行跑两个真机操作时 LabVIEW 弹
#   「error 8 creating temporary LVSB resource file」，
# 而且模态弹窗会把正在执行的 COM 调用挂住 —— 表现为脚本超时或"死锁"。
# 对策：① 进程间锁把 COM 操作串行化；② 每次进 LabVIEW 前把残留弹窗点掉。
_LOCK = Path(__file__).resolve().parents[1] / "gen" / "tmp" / "lv.com.lock"
LOCK_TIMEOUT_S = 180
LOCK_STALE_S = 900


def _acquire_lock(timeout_s: float = LOCK_TIMEOUT_S) -> None:
    _LOCK.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + timeout_s
    while True:
        try:
            fd = os.open(str(_LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, ("%d %s\n" % (os.getpid(),
                                           time.strftime("%H:%M:%S"))).encode("utf-8"))
            finally:
                os.close(fd)
            return
        except FileExistsError:
            try:
                if time.time() - _LOCK.stat().st_mtime > LOCK_STALE_S:
                    _LOCK.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                raise LvBridgeError(
                    "等 LabVIEW 运行锁超时（%s）；另一个真机操作还卡着，"
                    "先看 python tools/lv_dialogs.py" % _LOCK) from None
            time.sleep(0.2)


def _release_lock() -> None:
    try:
        _LOCK.unlink(missing_ok=True)
    except OSError:
        pass


def _clear_dialogs() -> None:
    """模态弹窗会让 COM 调用永远等下去 → 进 LabVIEW 之前先点掉。"""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import lv_dialogs

        items = lv_dialogs.collect()
        if items:
            lv_dialogs.close(items)
    except Exception:  # noqa: BLE001 - 清弹窗是尽力而为，不能因此中断构建
        pass


def _run_vbs(body: str, args: list[str], timeout: int = 180) -> dict:
    """COM 入口：先清弹窗、再抢锁，然后执行。"""
    _clear_dialogs()
    _acquire_lock()
    try:
        return _run_vbs_inner(body, args, timeout)
    finally:
        _release_lock()


# ---------------------------------------------------------------- CLI

def _main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="LabVIEW 自动化桥（32 位 cscript）")
    ap.add_argument("action", choices=["probe", "load", "save", "panel", "run"])
    ap.add_argument("--vi")
    ap.add_argument("--set", action="append", default=[], metavar="名称=JSON")
    ap.add_argument("--get", action="append", default=[], metavar="名称")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--diagram", action="store_true", help="panel 时附带框图拓扑")
    a = ap.parse_args(argv)

    try:
        if a.action == "probe":
            out = probe()
            rc = 0
        elif a.action == "load":
            out = load(a.vi)
            rc = 0
        elif a.action == "save":
            out = save(a.vi)
            rc = 0
        elif a.action == "panel":
            out = panel(a.vi, with_diagram=a.diagram)
            rc = 0
            if a.json:
                print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
                return rc
            print(f"PANEL_OK {out['name']}（{out['count']} 个控件）")
            for row in out["controls"]:
                print(f"  [{row['index']}] {row['label']} = {row['value']}"
                      + (f"  ({row['class']})" if row["class"] else ""))
            if a.diagram and out.get("diagram"):
                import vi_ir as _vi_ir  # 同目录，脚本模式下已在 sys.path
                print()
                print(_vi_ir.render_diagram_summary(out["diagram"]))
            return rc
        else:
            inputs = {}
            for item in a.set:
                k, _, v = item.partition("=")
                try:
                    inputs[k] = json.loads(v)
                except json.JSONDecodeError:
                    inputs[k] = v
            out = run(a.vi, inputs, a.get)
            rc = 0
            if a.json:
                print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
                return rc
            for k, v in out["values"].items():
                print(f"{k}={v}")
            return rc
    except LvBridgeError as exc:
        print(f"BRIDGE_ERROR {exc}", file=sys.stderr)
        return 90
    except LvError as exc:
        code = exc.code
        print(f"{a.action.upper()}_FAIL code={code} stage={exc.stage} msg={exc}")
        return 1

    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"{a.action.upper()}_OK " + " ".join(f"{k}={v}" for k, v in out.items()
                                                  if k not in ("raw", "vi_path")))
    return rc


if __name__ == "__main__":
    sys.exit(_main())
