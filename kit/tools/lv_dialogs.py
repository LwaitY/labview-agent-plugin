"""LabVIEW 模态弹窗巡检 / 自动关闭（不碰 COM，纯 Win32 窗口枚举）。

为什么需要：LabVIEW 弹出模态对话框（例如 `error 8 creating temporary LVSB resource file`）
时，**正在执行的 COM 调用会被挂住**，直到有人点掉那个「确定」。
表现不是错误码，而是调用方一直等 —— 之前 900 s 假超时里至少有一部分是这么来的。

用法::

    python tools/lv_dialogs.py            # 只列：有哪些 LabVIEW 弹窗、标题、正文
    python tools/lv_dialogs.py --close    # 列完顺手点掉（发 WM_CLOSE / IDOK）
    python tools/lv_dialogs.py --json     # 机器可读，给 lv_gate / 桥接脚本调用

退出码：0 = 正常（有没有弹窗都算正常），2 = 用法错误。
"""
import argparse
import ctypes
import json
import sys
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
IDOK = 1
IDCANCEL = 2

# LabVIEW 的弹窗基本都是标准对话框类；主窗口类是 "LVDChild" / "LVWindow"
DIALOG_CLASSES = {"#32770", "LVDialog", "#32769"}
TITLE_HINTS = ("错误", "警告", "提示", "Error", "Warning", "License", "Licens")


def _proc_name(pid):
    try:
        import subprocess
        out = subprocess.run(
            ["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=10).stdout or ""
        if '"' in out:
            return out.split('","')[0].strip('"')
    except Exception:  # noqa: BLE001 - 纯诊断，取不到就当空
        pass
    return ""


def _text(hwnd):
    n = user32.GetWindowTextLengthW(hwnd) or 0
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _class(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _children_text(hwnd, limit=6):
    """取弹窗正文：静态文本控件的文字，拼起来就是那句错误。"""
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(child, _lp):
        if len(out) < limit:
            cls = _class(child)
            txt = _text(child)
            if txt and cls in ("Static", "Button", "Edit"):
                out.append(txt)
        return True

    user32.EnumChildWindows(hwnd, cb, 0)
    return out


def _buttons(hwnd):
    ids = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(child, _lp):
        if _class(child) == "Button":
            cid = user32.GetDlgCtrlID(child)
            ids.append((cid, _text(child)))
        return True

    user32.EnumChildWindows(hwnd, cb, 0)
    return ids


def collect():
    items = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = _proc_name(pid.value)
        if "LabVIEW" not in proc:
            return True
        cls = _class(hwnd)
        title = _text(hwnd)
        is_dlg = cls in DIALOG_CLASSES or any(h in title for h in TITLE_HINTS)
        if not is_dlg:
            return True
        items.append({
            "hwnd": int(hwnd), "pid": pid.value, "proc": proc,
            "class": cls, "title": title,
            "body": [t for t in _children_text(hwnd) if t != title],
            "buttons": _buttons(hwnd),
        })
        return True

    user32.EnumWindows(cb, 0)
    return items


def close(items):
    closed = []
    for it in items:
        hwnd = it["hwnd"]
        # 优先点「确定」按钮，比 WM_CLOSE 更贴近人手动点掉的行为
        ok_btn = [cid for cid, _t in it["buttons"] if cid == IDOK]
        if ok_btn:
            user32.PostMessageW(hwnd, WM_COMMAND, IDOK, 0)
        else:
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        closed.append(it["title"])
    return closed


def main():
    ap = argparse.ArgumentParser(description="LabVIEW 模态弹窗巡检/关闭")
    ap.add_argument("--close", action="store_true", help="列出后把弹窗点掉")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    a = ap.parse_args()

    items = collect()
    closed = close(items) if (a.close and items) else []

    if a.json:
        print(json.dumps({"dialogs": items, "closed": closed}, ensure_ascii=False))
        return 0

    if not items:
        print("LV_DIALOGS=none（没有 LabVIEW 弹窗）")
        return 0
    print("LV_DIALOGS=%d" % len(items))
    for it in items:
        print("- pid=%d class=%s title=%r" % (it["pid"], it["class"], it["title"]))
        for b in it["body"]:
            print("    正文: %s" % b)
        print("    按钮: %s" % (it["buttons"] or "（无）"))
    if closed:
        print("已点掉: %d 个" % len(closed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
