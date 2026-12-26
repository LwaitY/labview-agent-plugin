"""AIXML → VI 离线生成入口（vendored Zuehlke/labview-mcp 的 AIXML composer）。

用法：
  python tools\\aixml.py lint plan.xml [--json] [--min-severity warning] [--new-vi]
  python tools\\aixml.py generate --xml plan.xml [--out out.vi] [--lv-version 25] [--verify]
  python tools\\aixml.py export --vi out.vi [--out out.xml]
  python tools\\aixml.py roundtrip --vi in.vi --out out.vi [--lv-version 25] [--verify]
  python tools\\aixml.py selftest

`generate` 完全离线：用 lib/labview-mcp/scripts/aixml-pylabview 的自研 composer
（pylabview 写堆、布线、连接器）把 AIXML 组成 `.vi`，不启动 LabVIEW。
`--verify` 再用仓内 `vi_flow.verify` 走外部解释器 + `lv_gate` 真机加载（LOAD_OK）；
该步须用**工作区外的 python** 直接执行（仓内 venv 被沙箱连同子进程一起盒住，--verify
会明确报 LV_GATE=BLOCKED 并给出重跑命令）。
数值验证用 `python tools\\vi_flow.py run --vi out.vi --set 输入=3 --expect 结果=8`。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "lib" / "labview-mcp"
AIXML_DIR = VENDOR / "scripts" / "aixml-pylabview"
COMPOSER = AIXML_DIR / "aixml2vi.py"
EXPORTER = AIXML_DIR / "vi2aixml.py"
LINTER = VENDOR / "scripts" / "aixml_lint.py"


def _ensure_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _resolve(path: str | Path) -> Path:
    return Path(path).resolve()


# ---------------------------------------------------------------- 命令构造（纯函数）
def compose_cmd(
    xml: str | Path,
    out: str | Path,
    *,
    lv_version: int | None = 25,
    default_pane: int | None = None,
    keep: str | Path | None = None,
    validate: bool = False,
    search: list[str] | None = None,
    python: str | None = None,
) -> list[str]:
    """组装 composer 命令行；xml/out 一律绝对化，`--lv-version` 默认 25（本机基线）。"""
    cmd = [python or sys.executable, "-X", "utf8", str(COMPOSER), str(_resolve(xml)),
           str(_resolve(out))]
    if lv_version is not None:
        cmd += ["--lv-version", str(lv_version)]
    if default_pane is not None:
        cmd += ["--default-pane", str(default_pane)]
    if keep is not None:
        cmd += ["--keep", str(_resolve(keep))]
    if validate:
        cmd.append("--validate")
    for d in search or []:
        cmd += ["--search", str(_resolve(d))]
    return cmd


def export_cmd(vi: str | Path, out: str | Path | None = None,
               python: str | None = None) -> list[str]:
    cmd = [python or sys.executable, "-X", "utf8", str(EXPORTER), str(_resolve(vi))]
    if out is not None:
        cmd.append(str(_resolve(out)))
    return cmd


def lint_cmd(xml: str | Path, *, json_mode: bool = False,
             min_severity: str | None = None, new_vi: bool = False,
             python: str | None = None) -> list[str]:
    cmd = [python or sys.executable, "-X", "utf8", str(LINTER), str(_resolve(xml))]
    if json_mode:
        cmd.append("--json")
    if min_severity:
        cmd += ["--min-severity", str(min_severity)]
    if new_vi:
        cmd.append("--new-vi")
    return cmd


# ---------------------------------------------------------------- 执行
def _run(argv: list[str], timeout: int = 900) -> dict:
    env = dict(os.environ)
    # shim 的 pylabview.cmd 会优先用这个解释器（保证和调用方同一套依赖）
    env.setdefault("PYLABVIEW_PYTHON", sys.executable)
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, env=env)
    return {"rc": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def generate(xml: str | Path, out: str | Path, **kw) -> dict:
    out_path = _resolve(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    res = _run(compose_cmd(xml, out_path, **kw))
    res["ok"] = res["rc"] == 0 and out_path.exists()
    res["out"] = str(out_path)
    res["size"] = out_path.stat().st_size if out_path.exists() else 0
    return res


def export(vi: str | Path, out: str | Path | None = None) -> dict:
    res = _run(export_cmd(vi, out))
    res["ok"] = res["rc"] == 0 and (out is None or Path(out).exists())
    if out is None and res["ok"]:
        res["xml"] = res["stdout"]
    return res


def lint(xml: str | Path, *, json_mode: bool = True, min_severity: str | None = None,
         new_vi: bool = False) -> dict:
    res = _run(lint_cmd(xml, json_mode=json_mode, min_severity=min_severity,
                        new_vi=new_vi))
    body = None
    if json_mode:
        try:
            body = json.loads(res["stdout"])
        except (TypeError, ValueError):
            body = None
    res["ok"] = res["rc"] == 0 and (body is None or bool(body.get("ok")))
    res["report"] = body
    return res


def _interpreter_in_repo() -> bool:
    """当前解释器是否在仓库里（仓内解释器被沙箱连同子进程一起盒住，COM 不能用）。"""
    try:
        return Path(sys.executable).resolve().is_relative_to(ROOT)
    except AttributeError:  # pragma: no cover - py<3.9
        return str(Path(sys.executable).resolve()).lower().startswith(str(ROOT).lower())


def _outside_python() -> str:
    """给「改用工作区外解释器重跑」提示用的 python 路径（与 vi_flow.gate_python 一致）。"""
    try:
        import vi_flow
        return vi_flow.gate_python()
    except Exception:
        pass
    for key in ("LV_GATE_PYTHON", "LV_BRIDGE_PYTHON"):
        val = os.environ.get(key)
        if val and Path(val).exists():
            return val
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    cands = sorted((base / "Programs" / "Python").glob("Python3*/python.exe"), reverse=True)
    for cand in cands:
        if cand.exists():
            return str(cand)
    return "<工作区外的 python.exe>"


def verify_vi(vi: str | Path) -> dict:
    """真机 LOAD 门禁。

    仓库内解释器（venv）下 COM 桥会因沙箱连子进程一起被盒住而失败，这不是 VI 的错；
    这种情况返回 `blocked: True` + 重跑命令提示，不装成 FAIL。
    """
    if _interpreter_in_repo():
        hint = ("当前解释器在仓库内（%s），LabVIEW COM 会被沙箱连同子进程一起盒住，无法真机验证；"
                "请直接用工作区外的 python 重跑同一条命令（保留 --verify）：\n"
                "  & \"%s\" -X utf8 %s ..." % (sys.executable, _outside_python(), Path(__file__).resolve()))
        return {"rc": 2, "passed": False, "blocked": True, "hint": hint,
                "detail": None, "stdout": "", "stderr": hint}
    import vi_flow
    return vi_flow.verify(str(_resolve(vi)))


def _verify(vi: str | Path) -> dict:
    return verify_vi(vi)


# ---------------------------------------------------------------- CLI
def _cmd_lint(a) -> int:
    res = _run(lint_cmd(a.xml, json_mode=a.json, min_severity=a.min_severity,
                        new_vi=a.new_vi))
    if res["stdout"]:
        sys.stdout.write(res["stdout"])
    if res["stderr"]:
        sys.stderr.write(res["stderr"])
    return res["rc"]


def _cmd_generate(a) -> int:
    xml = _resolve(a.xml)
    out = _resolve(a.out) if a.out else xml.with_suffix(".vi")
    res = generate(
        xml, out, lv_version=a.lv_version, default_pane=a.default_pane,
        keep=a.keep, validate=a.validate, search=a.search,
    )
    verify_res = None
    if res["ok"] and a.verify:
        verify_res = verify_vi(out)
    if a.json:
        body = dict(res, verify=verify_res)
        print(json.dumps(body, ensure_ascii=False, indent=2))
    elif res["stdout"]:
        sys.stdout.write(res["stdout"])
        if res["stderr"]:
            sys.stderr.write(res["stderr"])
    else:
        sys.stderr.write(res["stderr"])
    if not res["ok"]:
        return res["rc"] or 1
    if verify_res is not None and not verify_res.get("passed"):
        if verify_res.get("blocked"):
            if not a.json:
                sys.stderr.write(str(verify_res.get("hint") or "") + "\n")
                print("LV_GATE=BLOCKED")
            return 2
        if not a.json:
            print("LV_GATE=FAIL")
        return 1
    if verify_res is not None and not a.json:
        print("LV_GATE=PASS")
    return 0


def _cmd_export(a) -> int:
    res = export(a.vi, a.out)
    if a.out:
        if res["stderr"]:
            sys.stderr.write(res["stderr"])
        if res["ok"]:
            print("wrote %s" % _resolve(a.out))
        return 0 if res["ok"] else (res["rc"] or 1)
    if res["ok"]:
        sys.stdout.write(res.get("xml") or res["stdout"])
        if res["stderr"]:
            sys.stderr.write(res["stderr"])
        return 0
    if res["stdout"]:
        sys.stdout.write(res["stdout"])
    if res["stderr"]:
        sys.stderr.write(res["stderr"])
    return res["rc"] or 1


def _cmd_roundtrip(a) -> int:
    out = _resolve(a.out)
    tmp_xml = out.with_suffix(out.suffix + ".aixml")
    exp = export(a.vi, tmp_xml)
    if not exp["ok"]:
        sys.stderr.write(exp["stderr"] or "export failed\n")
        return exp["rc"] or 1
    lr = lint(tmp_xml, json_mode=True, min_severity="warning")
    if not lr["ok"]:
        sys.stderr.write(lr["stdout"] or lr["stderr"] or "lint failed\n")
        return lr["rc"] or 1
    gen = generate(tmp_xml, out, lv_version=a.lv_version,
                   default_pane=a.default_pane, validate=a.validate)
    verify_res = None
    if gen["ok"] and a.verify:
        verify_res = verify_vi(out)
    if a.json:
        print(json.dumps({"export": {"ok": True, "xml": str(tmp_xml)},
                          "lint": lr.get("report"), "generate": gen,
                          "verify": verify_res}, ensure_ascii=False, indent=2))
    else:
        if gen["stdout"]:
            sys.stdout.write(gen["stdout"])
        if gen["stderr"]:
            sys.stderr.write(gen["stderr"])
        if verify_res is not None and verify_res.get("blocked"):
            sys.stderr.write(str(verify_res.get("hint") or "") + "\n")
            print("LV_GATE=BLOCKED")
        elif verify_res is not None:
            print("LV_GATE=%s" % ("PASS" if verify_res.get("passed") else "FAIL"))
    if not gen["ok"]:
        return gen["rc"] or 1
    if verify_res is not None and not verify_res.get("passed"):
        return 2 if verify_res.get("blocked") else 1
    return 0


_SELFTEST_XML = """<VI _name="AIXMLSelftest.vi" description="aixml selftest">
  <Control _name="a" conIdx="0" connection="required" type="double" uid="4200" value="0" outputs="value:a.value"/>
  <Control _name="b" conIdx="5" connection="required" type="double" uid="4201" value="0" outputs="value:b.value"/>
  <Node _name="Add" inputs="x:a.value,y:b.value" outputs="x+y:sum.x+y" uid="4202"/>
  <Indicator _name="sum" conIdx="4" connection="recommended" inputs="value:sum.x+y" type="double" uid="4203" value="0"/>
</VI>
"""


def selftest() -> int:
    """离线自检：vendored composer 存在；最小 AIXML lint→generate→export 走通。"""
    import tempfile

    missing = [str(p.relative_to(ROOT)) for p in (COMPOSER, EXPORTER, LINTER) if not p.exists()]
    if missing:
        print("AIXML_SELFTEST=FAIL 缺少 vendored 资产: %s" % ", ".join(missing))
        return 1
    tmp_root = ROOT / "gen" / "tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=str(tmp_root), prefix="aixml_st_") as td:
            work = Path(td)
            xml = work / "selftest.xml"
            xml.write_text(_SELFTEST_XML, encoding="utf-8")
            lr = lint(xml, json_mode=True)
            if not lr["ok"]:
                print("AIXML_SELFTEST=FAIL lint rc=%s %s" % (lr.get("rc"), (lr.get("stderr") or "")[:300]))
                return 1
            out = work / "selftest.vi"
            gr = generate(xml, out, lv_version=25)
            if not gr["ok"] or not out.exists() or out.stat().st_size <= 0:
                print("AIXML_SELFTEST=FAIL generate rc=%s %s" % (gr.get("rc"), (gr.get("stderr") or "")[:300]))
                return 1
            er = export(out)
            if not er["ok"] or "<VI" not in (er.get("stdout") or ""):
                print("AIXML_SELFTEST=FAIL export rc=%s %s" % (er.get("rc"), (er.get("stderr") or "")[:300]))
                return 1
    except Exception as exc:  # pragma: no cover - 外部环境损坏时给一行结论
        print("AIXML_SELFTEST=FAIL %r" % (exc,))
        return 1
    print("AIXML_SELFTEST=PASS")
    return 0


def _cmd_selftest(_a) -> int:
    return selftest()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AIXML → VI（离线 composer）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lint = sub.add_parser("lint", help="离线静态检查 AIXML")
    p_lint.add_argument("xml")
    p_lint.add_argument("--json", action="store_true")
    p_lint.add_argument("--min-severity", choices=["error", "warning", "info"])
    p_lint.add_argument("--new-vi", action="store_true")
    p_lint.set_defaults(func=_cmd_lint)

    p_gen = sub.add_parser("generate", help="AIXML → .vi（离线）")
    p_gen.add_argument("--xml", required=True)
    p_gen.add_argument("--out")
    p_gen.add_argument("--lv-version", type=int, default=25)
    p_gen.add_argument("--default-pane", type=int)
    p_gen.add_argument("--keep")
    p_gen.add_argument("--validate", action="store_true")
    p_gen.add_argument("--search", action="append")
    p_gen.add_argument("--verify", action="store_true", help="生成后在 LabVIEW 里加载门禁")
    p_gen.add_argument("--json", action="store_true")
    p_gen.set_defaults(func=_cmd_generate)

    p_exp = sub.add_parser("export", help=".vi → AIXML（离线）")
    p_exp.add_argument("--vi", required=True)
    p_exp.add_argument("--out")
    p_exp.set_defaults(func=_cmd_export)

    p_rt = sub.add_parser("roundtrip", help="VI → AIXML → VI 往返")
    p_rt.add_argument("--vi", required=True)
    p_rt.add_argument("--out", required=True)
    p_rt.add_argument("--lv-version", type=int, default=25)
    p_rt.add_argument("--default-pane", type=int)
    p_rt.add_argument("--validate", action="store_true")
    p_rt.add_argument("--verify", action="store_true")
    p_rt.add_argument("--json", action="store_true")
    p_rt.set_defaults(func=_cmd_roundtrip)

    p_st = sub.add_parser("selftest", help="离线自检（vendored composer + lint/generate/export）")
    p_st.set_defaults(func=_cmd_selftest)

    return parser


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdout()
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
