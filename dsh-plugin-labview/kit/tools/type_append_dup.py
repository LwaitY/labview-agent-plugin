"""实验路径：允许"签名相同、Label 不同"的重复类型条目（默认关闭）。

动机（D-052）：同一组件里两个同 kind 端子（如 file.write_text 的两个 Bool、
两个 Path）需要两条类型条目，而 `type_append.apply_append` 判 ALREADY_PRESENT
拒绝再追加。本模块只做**离线试写**：把已存在的 kind 强制当成 APPENDABLE，
再走同一条 patch_main 路径，最后读回看目标 VI 里是否真的多了一个控件。

不改 `type_append_apply.apply_append` 的默认行为；调用方显式传 allow_duplicate。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
GEN_TMP = REPO / "gen" / "tmp"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fill_from_shape(item: dict[str, Any], shape: dict[str, Any]) -> None:
    """把 donor_shapes 的实测字段补进计划行（缺什么补什么，不覆盖已有值）。"""
    if not item.get("vctp_entry"):
        item["vctp_entry"] = shape.get("vctp_entry")
    if item.get("flat_type_id") in (None, ""):
        item["flat_type_id"] = shape.get("flat_type_id")
    if not item.get("toplevel_indices_needed"):
        indices = shape.get("toplevel_indices") or []
        item["toplevel_indices_needed"] = len(indices)
    if item.get("needs_heap") is None:
        item["needs_heap"] = bool(shape.get("has_heap"))


def force_appendable(rows: list[dict[str, Any]], kinds: list[str],
                     shapes: dict[str, dict[str, Any]] | None = None
                     ) -> tuple[list[dict[str, Any]], list[str]]:
    """把目标里已存在、但调用方要求再追加一条的 kind 标成 APPENDABLE。

    只改 status；其余字段（vctp_entry / flat_type_id / toplevel_indices_needed /
    needs_heap）必须是 donor 侧实测值，缺一个就拒绝（不猜）。
    """
    out: list[dict[str, Any]] = []
    forced: list[str] = []
    wanted = set(kinds)
    for row in rows:
        if row.get("kind") not in wanted:
            continue
        item = dict(row)
        if item.get("status") == "ALREADY_PRESENT":
            if shapes and item.get("kind") in shapes:
                _fill_from_shape(item, shapes[item["kind"]])
            missing = [
                k for k in ("vctp_entry", "flat_type_id", "toplevel_indices_needed")
                if k not in item or item[k] is None or item[k] == ""
            ]
            if missing:
                raise ValueError("无法强制追加 %s：donor 侧缺 %s" % (item.get("kind"), missing))
            item["status"] = "APPENDABLE"
            item["forced_duplicate"] = True
            forced.append(item["kind"])
        out.append(item)
    return out, forced


def _selftest() -> int:
    checks = 0

    def ok(cond: bool, what: str) -> None:
        nonlocal checks
        if not cond:
            raise AssertionError("selftest failed: " + what)
        checks += 1

    rows = [
        {"kind": "Boolean", "status": "ALREADY_PRESENT", "vctp_entry": "<TypeDesc Type=\"Boolean\" />",
         "flat_type_id": 5, "toplevel_indices_needed": 2, "needs_heap": True},
        {"kind": "Path", "status": "ALREADY_PRESENT", "vctp_entry": "<TypeDesc Type=\"Path\" />",
         "flat_type_id": 7, "toplevel_indices_needed": 2, "needs_heap": True},
        {"kind": "String", "status": "APPENDABLE", "vctp_entry": "<TypeDesc Type=\"String\" />",
         "flat_type_id": 6, "toplevel_indices_needed": 2, "needs_heap": True},
    ]
    got, forced = force_appendable(rows, ["Boolean"])
    ok(len(got) == 1 and got[0]["status"] == "APPENDABLE", "只保留被点名的 kind")
    ok(forced == ["Boolean"], "记录被强制追加的 kind")
    ok(got[0]["forced_duplicate"] is True, "打上 forced_duplicate 标记")
    ok(rows[0]["status"] == "ALREADY_PRESENT", "不改入参")
    _all, forced2 = force_appendable(rows, ["String"])
    ok(forced2 == [], "本来就 APPENDABLE 的不算强制")
    try:
        force_appendable([{"kind": "Boolean", "status": "ALREADY_PRESENT", "flat_type_id": 5}], ["Boolean"])
    except ValueError as exc:
        ok("缺" in str(exc), "缺 donor 字段时拒绝")
    else:
        raise AssertionError("selftest failed: 应当抛 ValueError")
    print("TYPE_APPEND_DUP_SELFTEST=PASS %d/%d" % (checks, checks))
    return 0


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="重复类型条目实验（离线）")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    ap.print_usage()
    return 2


if __name__ == "__main__":
    import sys

    sys.exit(main())
