#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ROT 诊断探针：枚举运行对象表并尝试连接 LabVIEW.Application

用法: python rot_probe.py
"""
import sys

import pythoncom


def enum_rot():
    rot = pythoncom.GetRunningObjectTable()
    try:
        enum = rot.EnumRunning()
    except Exception as e:
        print("EnumRunning 不可用: %r" % (e,))
        return 0
    names = []
    while True:
        try:
            chunk = enum.Next(1)
        except Exception as e:
            print("Next 异常: %r" % (e,))
            break
        if not chunk:
            break
        for mon in chunk:
            try:
                ctx = pythoncom.CreateBindCtx(0)
                name = mon.GetDisplayName(ctx, None)
            except Exception:
                try:
                    name = repr(mon)
                except Exception:
                    name = "???"
            names.append(name)
    print("ROT 条目数: %d" % len(names))
    for n in names:
        print("  %s" % n)
    return len(names)


def try_get_active():
    import win32com.client
    try:
        app = win32com.client.GetActiveObject("LabVIEW.Application")
        print("GetActiveObject: OK  ver=%s" % app.Version)
    except Exception as e:
        print("GetActiveObject: FAIL  %r" % (e,))


if __name__ == "__main__":
    print("Python 位数: %d" % (64 if sys.maxsize > 2 ** 32 else 32))
    enum_rot()
    try_get_active()
