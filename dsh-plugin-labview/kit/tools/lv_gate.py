#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lv_gate.py —— 真机加载门禁：产物必须先被 LabVIEW 打开，才算「生成成功」。

为什么需要它
------------
`tools/vi_ir.py`、`pylabview`、`judge_extract` 都是**我们自己的解析器**。
它们能读通一个 .vi，只证明「文件符合我们理解的格式」，不证明 LabVIEW 认它。
M3-a1 就是这么假绿的：E2 用 vi_ir + pylabview 判 PASS，E3 一调用就 6503/5574，
真机 `GetVIReference` 直接 `5502 (Hex 0x2)` —— 文件根本打不开。

本门禁只问一个问题：**LabVIEW 能不能加载它**。答案是唯一判据。

用法
----
  python tools/lv_gate.py --vi gen\\out\\batch_prim_add.vi
  python tools/lv_gate.py --dir gen\\out --glob "batch_*.vi"
  python tools/lv_gate.py --dir gen\\tmp\\m3a1\\out --json

退出码：0 全部 LOAD_OK；1 有 LOAD_FAIL；90 桥不可用（解释器在工作区内/无 LabVIEW）。
**必须用工作区外的解释器**（见 tools/lv_bridge.py 顶部说明）。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from lv_bridge import LvBridgeError, LvError  # noqa: E402
from lv_bridge import load as lv_load  # noqa: E402


def _collect(a) -> list[Path]:
    files: list[Path] = []
    for item in a.vi or []:
        files.append(Path(item))
    if a.dir:
        base = Path(a.dir)
        if not base.is_absolute():
            base = REPO / base
        files.extend(sorted(base.glob(a.glob)))
    seen, out = set(), []
    for f in files:
        key = str(f.resolve()).lower()
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out[: a.limit] if a.limit else out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="LabVIEW 真机加载门禁")
    ap.add_argument("--vi", action="append", help="单个 VI 路径（可重复）")
    ap.add_argument("--dir", help="目录")
    ap.add_argument("--glob", default="*.vi", help="配合 --dir 的通配（默认 *.vi）")
    ap.add_argument("--limit", type=int, help="最多检查多少个")
    ap.add_argument("--json", action="store_true", help="写证据到 gen/verify/")
    a = ap.parse_args(argv)

    files = _collect(a)
    if not files:
        print("NO_FILES 没有匹配到 .vi", file=sys.stderr)
        return 2

    results, bad = [], 0
    for f in files:
        entry = {"vi": str(f)}
        try:
            info = lv_load(f)
            entry.update(ok=True, name=info.get("name"))
            print(f"LOAD_OK   {f}")
        except LvError as exc:
            bad += 1
            entry.update(ok=False, code=exc.code, msg=exc.message, stage=exc.stage)
            print(f"LOAD_FAIL code={exc.code} {f}  ({exc.message.splitlines()[0][:90]})")
        except (LvBridgeError, FileNotFoundError) as exc:
            print(f"BRIDGE_ERROR {exc}", file=sys.stderr)
            return 90
        results.append(entry)

    if a.json:
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        ev = REPO / "gen" / "verify" / f"lv_gate_{stamp}.json"
        ev.parent.mkdir(parents=True, exist_ok=True)
        ev.write_text(json.dumps({"total": len(results), "fail": bad,
                                  "results": results}, ensure_ascii=False, indent=2),
                      encoding="utf-8")
        print(f"证据: {ev}")

    print(f"LV_GATE={'PASS' if bad == 0 else 'FAIL'} total={len(results)} fail={bad}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
