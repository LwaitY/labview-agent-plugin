"""把 dsh-plugin-labview 打成可分发的 zip。

设计原则（和仓库其他工具一致）：
- 只读源目录，产物只写到 --out-dir（默认 dist/）；
- 打包前做静态体检（package.json 必填字段、files 条目都存在、node --check、py_compile），
  体检不过就不出包——"能打包"不等于"能装"；
- 包里附带 INSTALL_zh.md，写清楚装法、依赖、以及**哪些能力现在就能用 / 哪些还要人**；
- 排除 __pycache__/*.pyc/node_modules/.git，避免把本机垃圾带出去。

用法：
    python -X utf8 tools/pack_plugin.py                 # 打包并打印摘要
    python -X utf8 tools/pack_plugin.py --json          # 机器可读
    python -X utf8 tools/pack_plugin.py --selftest      # 自检（不产包）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_PLUGIN = REPO / "dsh-plugin-labview"
DEFAULT_OUT = REPO / "dist"

EXCLUDE_DIRS = {"__pycache__", "node_modules", ".git", ".pytest_cache", ".ruff_cache"}
EXCLUDE_SUFFIX = {".pyc", ".pyo"}

INSTALL_DOC = """# dsh-plugin-labview 安装与使用

## 这是什么

DeepSeek Harness（DSH）的一个 bundle 插件：让 DSH 会话直接驱动本机的 LabVIEW——
查宿主状态、跑/读/写 VI、精确读一个已有 VI 的结构（控件、连接器、框图连线、类型树）、跑仓库回归。

它是**一层薄适配器**：真正干活的是 labviewAI 仓库里的 `tools/lv_bridge.py`（32 位 cscript 桥）、
`tools/vi_ir.py`（离线 IR 解析）和 `gen/scripts/` 下的生成/回归脚本。所以**仓库是硬依赖**。

## 依赖（缺一不可）

| 依赖 | 说明 |
|---|---|
| Windows + LabVIEW 2025（32 位） | 要**开着**（插件只挂载已有实例，不自己启动、不关你的 VI） |
| labviewAI 仓库 | 必须能读到 `<repo>\\gen\\scripts\\vibe.py`；用插件配置 `repoRoot` 或环境变量 `LV_REPO_ROOT` 指过去 |
| 一个 64 位 Python 3.10+ | 只当“壳”去起 cscript；`LV_PY` 可指定绝对路径。装 `pywin32` 可让 `lv_status` 多一条 64 位探测 |
| 32 位 `cscript`（系统自带） | 真正的 COM 通道。若报 `429 不能创建对象`，需给 ProgID/CLSID 补注册（见仓库 `docs/HANDOFF_*.md` §12） |

## 装法

1. 解压本包到任意目录，得到 `dsh-plugin-labview/`。
2. 在 profile 的 `package.json` 里加一行依赖（profile 目录见 DSH 设置页）：
   ```json
   "dsh-plugin-labview": "link:<解压后的绝对路径>/dsh-plugin-labview"
   ```
3. 让 DSH 重新加载插件（禁用再启用，或重启 DSH）。
4. **开一个新会话**——工具表在会话创建时固定，旧会话看不到新工具。

换机器不改文件的做法：设 `LV_REPO_ROOT=<新仓库路径>`、`LV_PY=<python 绝对路径>`，
它们的优先级高于 `cordis.patch.yml` 里的 `repoRoot` / `python`。

## 十一个工具

| 工具 | 作用 | 备注 |
|---|---|---|
| `lv_status` | 宿主是否在跑、COM 是否连得上、版本 | 同时报 32 位桥的版本 |
| `lv_doctor` | 一次说清哪儿坏了：仓库、python、桥、路由数、LabVIEW | 换机器先跑它 |
| `lv_generate` | 一句中文需求 → 生成 VI | `offline: true` 只生成不验证 |
| `lv_open` | 在 LabVIEW 里打开某个 VI | |
| `lv_run` | 运行 VI 并回报前面板值 | |
| `lv_read` | **精确读**：控件/指示器清单 + 活值 + 连接器 + 框图拓扑 + 类型树 | 离线 IR + 32 位桥组合，不再依赖不存在的 `FPControls` |
| `lv_set` | 写前面板控件值 | |
| `lv_flow` | **读 / 改 / 验一条流水线**：`action` = `prims` / `read` / `wire` / `unwire` / `rewire` / `add-prim` / `remove-prim` / `move` / `set-const` / `run` / `apply` | 改动作写新 `out` 不覆盖原件；`verify:true` 拿 `LOAD_OK`；`set`/`expect` 做数值断言 |
| `lv_aixml` | AIXML 合成器：`lint` / `generate` / `export` / `roundtrip` / `selftest` | `lint`/`export`/`selftest` 离线；`verify:true` 需要 LabVIEW |
| `lv_plan` | 一句需求 → `labview-plan/v1` 计划 JSON 预览（`northstar_orchestrate.py` + `plan_validate.py`） | 离线、无 LLM；可执行性看 `verdict`/`gates` |
| `lv_regress` | 跑仓库回归套件 | 需要 LabVIEW 开着 |

## 现在能用的 / 还要人的

**能用**：状态与自检；精确读（含框图连线、簇/数组/引用类型树）；打开/运行/读写控件；改已有 VI（接线/改常量/批量计划/数值验证）；AIXML 合成与回读；一句需求计划预览；仓库回归。

## 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| `attached: false`，`-2147221021 操作无法使用` | 64 位 python 连 32 位 LabVIEW（位宽限制） | 正常现象：插件已改走 32 位桥；仍失败就看下一条 |
| `429 不能创建对象`（cscript） | ProgID/CLSID 注册撕裂 | 按 HANDOFF §12 补 HKCU 的 `CLSID\\\\{9A872070-...}\\\\LocalServer32` |
| 工具列表里没有 `lv_*` | 还是旧会话 | 开新会话 |
| `lv_generate` 报找不到 python | `python` / `LV_PY` 不对 | 改成绝对路径 |
| LabVIEW 弹 `error 8 creating temporary LVSB resource file` | 并发调 COM 或实例被强杀 | 别并发；删 `%TEMP%\\*.lvsb` 后重启 LabVIEW |
| 仓库读不到 / 路由 0 | `repoRoot` 指错 | 跑 `lv_doctor`，它会把实际用的仓库路径打出来 |
"""


class PackError(RuntimeError):
    pass


INSTALL_DOC_CORE = """# dsh-plugin-labview-core 安装与使用

## 这是什么

DeepSeek Harness（DSH）的一个**可迁移**插件：只做「上机就能验」的 LabVIEW 动作——
查状态、打开、运行、读写前面板、批量加载门禁、看弹窗。

驱动（`lib/lvcore.py` + `lib/lv_dialogs.py`）**打包在包内**：
拷到任何一台装了 LabVIEW 2025 的 Windows 上就能跑，**不需要任何外部仓库**，
不需要 `pywin32`，不需要离线解析器。

## 依赖

| 依赖 | 说明 |
|---|---|
| Windows + LabVIEW 2025（32 位） | 必须**已经开着**；插件只挂已有实例，不自己启动、不关你的 VI |
| 32 位 `cscript`（`C:\\Windows\\SysWOW64\\cscript.exe`） | 系统自带；真正的 COM 通道 |
| 一个 64 位 Python 3.10+ | 只当壳；`LV_PY` 可指绝对路径 |

## 装法

1. 解压本包到任意目录，得到 `dsh-plugin-labview-core/`。
2. profile 的 `package.json` 加一行：
   ```json
   "dsh-plugin-labview-core": "link:<解压后的绝对路径>/dsh-plugin-labview-core"
   ```
3. 重启 DSH，**再开新会话**（工具表在会话创建时固定）。

## 七个工具

| 工具 | 作用 |
|---|---|
| `lvc_status` | 实例在不在、桥版本（先跑这个） |
| `lvc_open` | 加载 VI，回名字；坏文件回原始错误码（5502 / 6559…） |
| `lvc_run` | 设输入 → 运行 → 读输出 |
| `lvc_read` | 按标签读活值；给 `LV_VI_IR_DIR` 时还能列控件/连接器/框图 |
| `lvc_set` | 写一个控件并回读确认 |
| `lvc_gate` | 单个 VI 或整个目录的加载门禁：`LOAD_OK` / `LOAD_FAIL code=N` |
| `lvc_dialogs` | 列出当前弹窗（`error 8 creating temporary LVSB resource file` 就在这里） |

## 产物放哪

插件生成的文件全部收在**当前工作区**的 `.labview\\` 目录里，不会散到工作区根目录：

- `.labview\\tmp\\job-*\\job.vbs` / `result.txt`：单次运行的临时文件，跑完即删
- `.labview\\labview-core.lock`：并发锁（正常执行完即删）

要换目录：设环境变量 `LVCORE_HOME`，或在插件配置里写 `"home": "..."`。

## 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| `429 不能创建对象` | ProgID/CLSID 注册撕裂 | 补 `HKCU\\Software\\Classes\\CLSID\\{9A872070-0A06-11D1-90B7-00A024CE2744}\\LocalServer32` → `"...\\LabVIEW 2025\\LabVIEW.exe" /Automation` |
| `LOAD_FAIL code=6559` | 文件不是合法 VI | 换文件 |
| `lvc_read` 说「核心包不含离线 IR」 | 没传标签 | 传 `labels`，或设 `LV_VI_IR_DIR` |
| LabVIEW 弹 `error 8 … LVSB` | 并发调 COM | 别并发；包内已用 `<工作区>\\.labview\\labview-core.lock` 串行化 |
"""


def install_doc_for(name: str) -> str:
    """-core 包用另一份安装说明（那份不要求外部仓库）。"""
    return INSTALL_DOC_CORE if name.endswith("-core") else INSTALL_DOC


def _read_manifest(plugin: Path) -> dict:
    p = plugin / "package.json"
    if not p.is_file():
        raise PackError(f"缺少 package.json：{p}")
    doc = json.loads(p.read_text(encoding="utf-8-sig"))
    for key in ("name", "version"):
        if not doc.get(key):
            raise PackError(f"package.json 缺 {key}")
    if not doc.get("dsh", {}).get("bundle", {}).get("patch"):
        raise PackError("package.json 缺 dsh.bundle.patch（不是 bundle 插件就装不上）")
    return doc


def collect_files(plugin: Path, doc: dict) -> list[Path]:
    """按 package.json 的 files 字段收集，缺条目直接报错。"""
    roots = doc.get("files") or ["."]
    out: list[Path] = []
    missing: list[str] = []
    for entry in roots:
        target = plugin / entry
        if any(ch in entry for ch in "*?"):
            hits = sorted(plugin.glob(entry))
            if not hits:
                missing.append(entry)
            out.extend(h for h in hits if h.is_file())
            continue
        if not target.exists():
            missing.append(entry)
            continue
        if target.is_file():
            out.append(target)
            continue
        for f in target.rglob("*"):
            if f.is_file():
                out.append(f)
    if missing:
        raise PackError("package.json 的 files 指向不存在的路径：" + ", ".join(missing))
    keep: list[Path] = []
    for f in out:
        rel = f.relative_to(plugin)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if f.suffix.lower() in EXCLUDE_SUFFIX:
            continue
        keep.append(f)
    if not keep:
        raise PackError("没有可打包的文件")
    # package.json 必须进包（npm pack 会自动带，裸 zip 不会）——少了它 bundle 装不上
    manifest = plugin / "package.json"
    if manifest not in keep:
        keep.append(manifest)
    return sorted(set(keep), key=lambda p: str(p.relative_to(plugin)).lower())


def _node_check(index_js: Path) -> str:
    node = shutil.which("node")
    if not node:
        return "skipped:no_node"
    r = subprocess.run(
        [node, "--check", str(index_js)], capture_output=True, text=True, timeout=120
    )
    if r.returncode != 0:
        raise PackError("node --check 失败：" + (r.stderr or r.stdout).strip()[:400])
    return "ok"


def _py_compile(files: list[Path]) -> int:
    import py_compile

    n = 0
    with tempfile.TemporaryDirectory(prefix="pack_plugin_") as td:
        for f in files:
            if f.suffix.lower() != ".py":
                continue
            py_compile.compile(
                str(f), cfile=str(Path(td) / (f.stem + ".pyc")), doraise=True
            )
            n += 1
    return n


def build(plugin: Path, out_dir: Path, version_override: str | None) -> dict:
    doc = _read_manifest(plugin)
    version = version_override or doc["version"]
    files = collect_files(plugin, doc)
    checks = {
        "node_check": _node_check(plugin / "index.js")
        if (plugin / "index.js").is_file()
        else "skipped:no_index",
        "py_compiled": _py_compile(files),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{doc['name']}-{version}.zip"
    if zip_path.exists():
        zip_path.unlink()
    top = doc["name"]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for f in files:
            arc = f"{top}/{f.relative_to(plugin).as_posix()}"
            z.write(f, arc)
        z.writestr(f"{top}/INSTALL_zh.md", install_doc_for(doc["name"]), zipfile.ZIP_DEFLATED)
    data = zip_path.read_bytes()
    return {
        "name": doc["name"],
        "version": version,
        "zip": str(zip_path),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest().upper(),
        "files": len(files) + 1,
        "checks": checks,
    }


def _selftest() -> int:
    """自检：用临时小插件验证“缺 files 条目会拒绝”与“能正常出包”。"""
    ok = 0
    total = 0
    with tempfile.TemporaryDirectory(prefix="pack_selftest_") as td:
        root = Path(td)
        good = root / "good"
        (good / "lib").mkdir(parents=True)
        (good / "index.js").write_text("export default {};\n", encoding="utf-8")
        (good / "lib" / "x.py").write_text("VALUE = 1\n", encoding="utf-8")
        (good / "package.json").write_text(
            json.dumps(
                {
                    "name": "t-demo",
                    "version": "9.9.9",
                    "files": ["index.js", "lib", "package.json"],
                    "dsh": {"bundle": {"patch": "./cordis.patch.yml"}},
                }
            ),
            encoding="utf-8",
        )
        (good / "cordis.patch.yml").write_text("[]\n", encoding="utf-8")

        total += 1
        try:
            res = build(good, root / "dist", None)
            ok += 1 if res["bytes"] > 0 and res["files"] == 4 else 0
        except PackError:  # pragma: no cover
            pass

        total += 1
        bad = root / "bad"
        bad.mkdir()
        (bad / "package.json").write_text(
            json.dumps(
                {
                    "name": "t-bad",
                    "version": "0.0.1",
                    "files": ["nope.js"],
                    "dsh": {"bundle": {"patch": "./p.yml"}},
                }
            ),
            encoding="utf-8",
        )
        try:
            build(bad, root / "dist", None)
        except PackError:
            ok += 1

        total += 1
        total_ok = 0
        zp = root / "dist" / "t-demo-9.9.9.zip"
        if zp.is_file():
            with zipfile.ZipFile(zp) as z:
                names = z.namelist()
            if "t-demo/INSTALL_zh.md" in names and "t-demo/lib/x.py" in names:
                total_ok = 1
        ok += total_ok

    print(f"PACK_PLUGIN_SELFTEST={'PASS' if ok == total else 'FAIL'} {ok}/{total}")
    return 0 if ok == total else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="打包 dsh-plugin-labview 为可分发 zip")
    ap.add_argument("--plugin-dir", default=str(DEFAULT_PLUGIN))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--version", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    try:
        res = build(Path(args.plugin_dir).resolve(), Path(args.out_dir).resolve(), args.version)
    except PackError as e:
        print(f"PACK_PLUGIN=FAIL {e}")
        return 1

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    print(
        f"PACK_PLUGIN=OK {res['name']} v{res['version']} files={res['files']} "
        f"bytes={res['bytes']} sha256={res['sha256']}"
    )
    print(f"  zip: {res['zip']}")
    print(f"  checks: node={res['checks']['node_check']} py={res['checks']['py_compiled']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
