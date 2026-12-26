#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gbk_console_test — 在 chcp=936 控制台下做 A/B 对比，证明 console_out 修好了崩溃

A: 裸 print 中文+²¬→  → 期望 UnicodeEncodeError（复现 P0 崩溃）
B: import console_out 后同样 print → 期望 exit 0、无 UnicodeEncodeError
C: python gen\\scripts\\batch_run.py list → 期望 exit 0、27 行（仅当入口已接入）
D: configure() 幂等性（连续两次调用）
E: console_out 被 import 时不打印任何东西（无副作用）

用法:
  python -X utf8 tools\\gbk_console_test.py
退出码: 0=全部符合预期；1=有不符合
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
CASES = []


def _clean_env():
    env = dict(os.environ)
    for k in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONLEGACYWINDOWSSTDIO"):
        env.pop(k, None)
    return env


def run_cp936(script_text, name, extra_args=None, cwd=None):
    """在 chcp 936 的 cmd 里跑一个临时脚本，返回 (rc, stdout, stderr)

    注意：临时脚本直接写 TEMP 根目录（本机沙箱不允许在 TEMP 下新建子目录）。
    """
    td = Path(tempfile.gettempdir())
    sp = td / ("gbk_case_%s_%d.py" % (name, os.getpid()))
    sp.write_text(script_text, encoding="utf-8")
    cmd = "chcp 936 >nul & \"%s\" \"%s\"" % (PY, sp)
    if extra_args:
        cmd += " " + " ".join(extra_args)
    p = subprocess.run(cmd, shell=True, capture_output=True, cwd=str(cwd or ROOT),
                       env=_clean_env())
    try:
        sp.unlink()
    except OSError:
        pass
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace").replace("\ufffd", "?")
    return p.returncode, out, err


def record(name, expect, detail, ok):
    CASES.append({"case": name, "expect": expect, "detail": detail, "ok": bool(ok)})
    print("[%s] %-10s %s" % ("PASS" if ok else "FAIL", name, detail))


def _case_hook_missing():
    """把真实入口文件里的 console_out 钩子源码抠出来，在"console_out 不可见"的
    sys.path 下执行：钩子必须静默降级、不得把入口带崩。"""
    src = (ROOT / "gen" / "scripts" / "batch_run.py").read_text(encoding="utf-8")
    start = src.index("try:  # console_out")
    end = src.index('VERIFY = GEN_DIR / "verify"', start)
    snippet = src[start:end]
    saved = list(sys.path)
    fake_file = str(ROOT / "gen" / "scripts" / "_absent_dir_for_hook_test" / "batch_run.py")
    try:
        sys.path[:] = [p for p in sys.path
                       if os.path.normcase(str(ROOT / "gen" / "scripts")) not in os.path.normcase(p)]
        if any("gen" in os.path.normcase(p) and "scripts" in os.path.normcase(p) for p in sys.path):
            return True, "SKIP（无法把 gen\\scripts 从 sys.path 移除）"
        ns = {"sys": sys, "__file__": fake_file, "__name__": "console_hook_probe"}
        exec(compile(snippet, "<console_out-hook>", "exec"), ns)  # noqa: S102
        return True, "钩子 %d 行；console_out 不可见时未抛异常" % len(snippet.strip().splitlines())
    except Exception as exc:  # noqa: BLE001
        return False, "钩子抛异常: %r" % (exc,)
    finally:
        sys.path[:] = saved


RISKY = "中文 ² ¬ → ≤ ① · 露点"


def main():
    t0 = time.time()

    # A: 裸 print（复现崩溃）
    rc, out, err = run_cp936("print(%r)\n" % RISKY, "A_baseline")
    crash = ("UnicodeEncodeError" in err or "UnicodeEncodeError" in out) or rc != 0
    record("A_baseline", "崩溃（UnicodeEncodeError/非 0 退出）",
           "rc=%d 含UnicodeEncodeError=%s 尾部=%r" % (rc, "UnicodeEncodeError" in err,
                                                   err.strip().splitlines()[-1][:90] if err.strip() else ""),
           crash)

    # B: 接入 console_out
    fixed_src = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "import console_out\n"
        "rep = console_out.configure()\n"
        "print(%r)\n"
        "print('ENCODING=' + str(sys.stdout.encoding) + ' ERRORS=' + str(sys.stdout.errors))\n"
        "print('REPORT_OK=' + str(rep.get('configured')))\n"
    ) % (str(ROOT / "gen" / "scripts"), RISKY)
    rc, out, err = run_cp936(fixed_src, "B_fixed")
    ok = rc == 0 and "UnicodeEncodeError" not in err and "\ufffd" not in out
    record("B_fixed", "exit 0 且无 UnicodeEncodeError", "rc=%d out=%r err=%r"
           % (rc, out.strip()[-120:], err.strip()[-120:]), ok)

    # C: batch_run list（仅在入口已接入 console_out 时测）
    br = ROOT / "gen" / "scripts" / "batch_run.py"
    src = br.read_text(encoding="utf-8", errors="replace")
    if "console_out" in src:
        rc, out, err = run_cp936("import sys; print('warmup')\n", "C_probe")
        p = subprocess.run("chcp 936 >nul & \"%s\" \"%s\" list" % (PY, br), shell=True,
                           capture_output=True, cwd=str(ROOT), env=_clean_env())
        out = p.stdout.decode("utf-8", "replace")
        err = p.stderr.decode("utf-8", "replace")
        lines = [ln for ln in out.splitlines() if ln.strip()]
        ok = p.returncode == 0 and "UnicodeEncodeError" not in err and len(lines) >= 27
        record("C_batch_list", "exit 0 且 >=27 行用例", "rc=%d lines=%d 首行=%r"
               % (p.returncode, len(lines), lines[0][:60] if lines else ""), ok)
    else:
        record("C_batch_list", "SKIP（入口未接入 console_out）", "batch_run.py 内无 console_out 引用", True)

    # D: 幂等性
    rc, out, err = run_cp936(
        "import sys; sys.path.insert(0, %r)\n"
        "import console_out\n"
        "a = console_out.configure(); b = console_out.configure()\n"
        "print('IDEMPOTENT=' + str(a == b))\n" % (str(ROOT / "gen" / "scripts"),), "D_idem")
    ok = rc == 0 and "IDEMPOTENT=True" in out
    record("D_idempotent", "两次 configure() 返回相同", out.strip()[-80:], ok)

    # E: import 无副作用（不产生任何 stdout）
    rc, out, err = run_cp936(
        "import sys; sys.path.insert(0, %r)\n"
        "import console_out\n" % (str(ROOT / "gen" / "scripts"),), "E_silent")
    ok = rc == 0 and not out.strip() and not err.strip()
    record("E_silent_import", "import 不打印", "rc=%d out=%r" % (rc, out.strip()[:80]), ok)

    # F: 钩子在 console_out 缺失时静默降级（不得因缺失而让入口崩）
    ok, detail = _case_hook_missing()
    record("F_hook_missing", "console_out 缺失时入口仍可继续", detail, ok)

    n_ok = sum(1 for c in CASES if c["ok"])
    print("GBK_CONSOLE_TEST=%s %d/%d (%.2fs)"
          % ("PASS" if n_ok == len(CASES) else "FAIL", n_ok, len(CASES), time.time() - t0))
    print(json.dumps({"cases": CASES}, ensure_ascii=False, indent=1))
    return 0 if n_ok == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
