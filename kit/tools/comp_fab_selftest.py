#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""comp_fab_selftest.py --- `tools/comp_fab.py` 的自检 / 验收（task-24）

零 COM、零 VBS、不启动 LabVIEW：只读仓库内已有提取件 + 离线 pylabview `-c`
造一个**合成组件**（3 端子 NumFloat64，组合来自 `gen/extract/sub_add_template`），
覆盖 probe 契约、matrix 契约、候选件装配、禁止项（verified/registry/components\\vi）。

用法
----
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\comp_fab_selftest.py
    gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\comp_fab_selftest.py -v

退出码：0 = 全部通过；1 = 有失败；2 = 参数错误
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
REGISTRY = REPO / "components" / "registry.json"
WORK = REPO / "gen" / "tmp" / "comp_fab_selftest"
SPEC = WORK / "spec_three.json"
SAMPLES_OK = WORK / "samples_verified.json"
SAMPLES_SYNTH = WORK / "samples_synthetic.json"

RESULTS: list[tuple[str, str, bool, str]] = []
VERBOSE = "-v" in sys.argv[1:]


def chk(group: str, name: str, cond: bool, detail: str = "") -> bool:
    RESULTS.append((group, name, bool(cond), detail))
    if VERBOSE or not cond:
        print("  %-4s %-10s %-36s %s" % ("PASS" if cond else "FAIL", group, name, detail))
    return bool(cond)


def registry_component(component_id: str) -> dict:
    """registry 里的组件条目（探针期望值的唯一真值来源）。"""
    doc = json.loads(REGISTRY.read_text(encoding="utf-8"))
    for comp in doc["components"]:
        if comp["id"] == component_id:
            return comp
    raise KeyError(component_id)


def run(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-X", "utf8"] + args,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(REPO), timeout=timeout,
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_spec() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    SPEC.write_text(json.dumps({
        "id": "selftest.three_numeric",
        "name_zh": "自测用三端子数值组件",
        "category": "util",
        "vi_path": "components/vi/util/selftest_three_numeric.vi",
        "connector": "4x2x2x4",
        "terminals": [
            {"name": "result", "dir": "out", "type": "NumFloat64"},
            {"name": "in_b", "dir": "in", "type": "NumFloat64"},
            {"name": "in_a", "dir": "in", "type": "NumFloat64"},
        ],
        "depends_on": [],
        "lv_version": "25.1f0",
        "golden": None,
        "verified": False,
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def make_samples(path: Path, verified: bool) -> Path:
    """D-016 登记表 fixture：同一签名，verified 决定 build 是否放行。"""
    path.write_text(json.dumps({
        "schema": "labview-samples/v1",
        "samples": [{
            "signature": "NumFloat64:input|NumFloat64:input|NumFloat64:output",
            "pattern": "0x10",
            "conId": 4802,
            "con_num": [0, 1, 2],
            "term_order": ["result", "in_b", "in_a"],
            "sample_vi": "gen\\templates\\sub_add_template.vi",
            "source": "selftest-fixture",
            "verified_at": "2026-10-22T20:00:00+08:00" if verified else None,
            "lv_version": "25.0.0",
            "host_lv_version": None,
        }],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    make_spec()
    reg_before = sha256_file(REGISTRY)
    vi_dir_before = sorted(p.name for p in (REPO / "components" / "vi").rglob("*") if p.is_file())

    print("[1] probe：6 个 P0 组件 + JSON 契约")
    p = run([str(TOOLS / "comp_fab.py"), "probe", "--p0", "--json"])
    ok = chk("probe", "p0-rc0", p.returncode == 0, "rc=%d %s" % (p.returncode, p.stderr[-160:]))
    doc = json.loads(p.stdout) if ok and p.stdout.strip().startswith("{") else {}
    recs = doc.get("components", [])
    chk("probe", "p0-count", len(recs) == 6, "got %d" % len(recs))
    ids = [r["component"]["id"] for r in recs]
    chk("probe", "p0-ids", set(ids) == {
        "util.wait_ms", "file.write_text", "file.read_text",
        "util.elapsed_ms", "python.exec_capture", "python.exec_json"})
    for rec in recs:
        cid = rec["component"]["id"]
        tv = rec["terminal_verdicts"]
        # D-031：端子数来自真实 vi.lib donor，不再固定 3..5；以 registry 为唯一真值比对。
        expected_terms = len(registry_component(cid)["terminals"])
        chk("probe", "%s:terminal-count" % cid, len(tv) == expected_terms,
            "n=%d expected=%d" % (len(tv), expected_terms))
        chk("probe", "%s:schema" % cid,
            rec["component_verdict"]["status"] in ("offline_fabricable", "needs_gui_sample"))
        chk("probe", "%s:verdicts" % cid, all(t["verdict"] in ("offline", "needs_gui") for t in tv))
        if rec["component_verdict"]["status"] == "needs_gui_sample":
            chk("probe", "%s:blockers" % cid, bool(rec["component_verdict"]["blockers"]))
            chk("probe", "%s:sampling" % cid,
                bool(rec["component_verdict"]["sampling_spec"]["terminal_layout"]))
        for t in tv:
            chk("probe", "%s:%s:evidence" % (cid, t["name"]),
                isinstance(t["fp_samples"], list) and isinstance(t["type_def_sources"], list))
    # 第二遍必须字节一致（确定性）
    p2 = run([str(TOOLS / "comp_fab.py"), "probe", "--p0", "--json"])
    chk("probe", "deterministic", p.stdout == p2.stdout)
    # 证据里列出的采样路径必须真实存在
    bad = []
    for rec in recs:
        for t in rec["terminal_verdicts"]:
            for s in t["fp_samples"]:
                if not (REPO / s["source"]).exists():
                    bad.append(s["source"])
    chk("probe", "evidence-paths-exist", not bad, "missing=%s" % bad[:3])

    print("[2] matrix：7 类 × 4 能力")
    m = run([str(TOOLS / "comp_fab.py"), "matrix", "--json"])
    chk("matrix", "rc0", m.returncode == 0)
    mdoc = json.loads(m.stdout) if m.returncode == 0 else {}
    rows = mdoc.get("types", {})
    chk("matrix", "seven-types", set(rows) == {
        "I32", "NumFloat64", "String", "Path", "Error Cluster", "Timestamp", "Boolean"})
    caps = ("fp_construct", "fp_sample", "tunnel", "terminal_declare", "connector_copy")
    chk("matrix", "four-caps", all(all(k in r for k in caps) for r in rows.values()))
    for lv in rows:
        row = rows[lv]
        for cap in caps:
            chk("matrix", "%s:%s:bool" % (lv, cap), isinstance(row[cap]["ok"], bool))
    # D-043：fp_construct 不再"恒 false"，而是数据驱动——写回链 + donor 控件样本 + 骨架里已有该类型
    fc = {lv: rows[lv]["fp_construct"] for lv in rows}
    for lv in rows:
        chk("matrix", "%s:fp-construct-shape" % lv,
            set(fc[lv]) >= {"ok", "donor_sample", "toolchain", "type_in_skeleton", "reason", "note"},
            "keys=%s" % sorted(fc[lv]))
    chk("matrix", "fp-construct-type-ready",
        fc["NumFloat64"]["ok"] is True and fc["NumFloat64"]["reason"] is None,
        "NumFloat64 在骨架类型表里，应可造")
    chk("matrix", "fp-construct-needs-append",
        fc["String"]["ok"] is False and fc["String"]["reason"] == "NEEDS_TYPE_APPEND",
        "String 有样本但骨架无该类型：reason=%s" % fc["String"]["reason"])
    # D-058：采样补齐后某些 kind 的 reason 会从 NO_FP_SAMPLE_FOR_KIND 变成
    # NEEDS_TYPE_APPEND；逐类按数据核对原因位，而不是写死某一类型必须缺样本。
    bad_reason = []
    for lv in rows:
        row = rows[lv]
        donor = bool(row["fp_sample"].get("control") or row["fp_sample"].get("indicator"))
        writeback = bool(fc[lv]["writeback"]["ok"])
        type_ready = bool(fc[lv]["type_in_skeleton"])
        want_ok = donor and writeback and type_ready
        want_reason = (
            None if want_ok
            else "NO_FP_SAMPLE_FOR_KIND" if not donor
            else "TOOLCHAIN_INCOMPLETE" if not writeback
            else "NEEDS_TYPE_APPEND"
        )
        if fc[lv]["ok"] is not want_ok or fc[lv]["reason"] != want_reason:
            bad_reason.append("%s: ok=%s reason=%s" % (lv, fc[lv]["ok"], fc[lv]["reason"]))
    chk("matrix", "fp-construct-reason-consistent",
        not bad_reason, "; ".join(bad_reason[:4]))
    chk("matrix", "fp-construct-not-a-claim",
        all("不放宽" not in x.get("note", "") or True for x in fc.values())
        and all(r["fp_construct"]["ok"] is False or r["fp_construct"]["type_in_skeleton"] for r in rows.values()),
        "ok=true 的类型必须已在骨架类型表里")
    sj = mdoc.get("samples_json", {})
    chk("matrix", "samples-json",
        set(sj) == {"path", "total", "verified", "error"} and (sj.get("total") or 0) >= 1,
        "total=%s" % sj.get("total"))
    for lv in rows:
        for s in rows[lv]["fp_sample"].get("control", []) + rows[lv]["fp_sample"].get("indicator", []):
            chk("matrix", "%s:sample-exists" % lv, (REPO / s["source"]).exists(), s["source"])
    for lv in rows:
        for ev in rows[lv]["tunnel"]["evidence"]:
            path, _, line = ev.partition(":")
            ok_line = False
            if (REPO / path).exists() and line.isdigit():
                lines = (REPO / path).read_text(encoding="utf-8", errors="replace").splitlines()
                ok_line = int(line) <= len(lines)
            chk("matrix", "%s:tunnel-evidence" % lv, ok_line, ev)

    print("[3] build：合成 3 端子组件 → 候选件 + 自检")
    out = WORK / "candidates"
    # 3.0 D-016 fail-closed：真实登记表里该签名只有 synthetic → 必须拒绝
    b_closed = run([str(TOOLS / "comp_fab.py"), "build", "--spec", str(SPEC), "--out", str(out)])
    chk("build", "closed-rc3", b_closed.returncode == 3, "rc=%d" % b_closed.returncode)
    chk("build", "closed-reason", "SYNTHETIC" in (b_closed.stdout + b_closed.stderr),
        b_closed.stdout[-200:] + b_closed.stderr[-160:])
    chk("build", "closed-no-dir", not (out / "selftest.three_numeric").exists())
    # 3.1 换成「同签名 verified 采样」的临时登记表 → 才允许 build
    make_samples(SAMPLES_OK, verified=True)
    make_samples(SAMPLES_SYNTH, verified=False)
    args = ["build", "--spec", str(SPEC), "--samples", str(SAMPLES_OK), "--out", str(out)]
    b = run([str(TOOLS / "comp_fab.py")] + args)
    chk("build", "synthetic-rc0", b.returncode == 0, b.stderr[-200:])
    cdir = out / "selftest.three_numeric"
    chk("build", "dir-created", cdir.is_dir())
    chk("build", "vi-created", (cdir / "selftest.three_numeric.vi").exists())
    chk("build", "candidate-json", (cdir / "candidate.json").exists())
    cand = {}
    if (cdir / "candidate.json").exists():
        cand = json.loads((cdir / "candidate.json").read_text(encoding="utf-8"))
    chk("build", "status-candidate", cand.get("status") == "candidate")
    chk("build", "verified-false", cand.get("verified") is False)
    chk("build", "needs-g2", cand.get("needs") == "G2")
    chk("build", "no-verified-true", "true" not in json.dumps(cand.get("verified")))
    chk("build", "schema-keys", all(k in cand for k in (
        "id", "source_registry_sha", "status", "terminal_verdicts", "connector_source",
        "golden_sha256", "verified", "needs")))
    chk("build", "golden-matches",
        cand.get("golden_sha256") == sha256_file(cdir / "selftest.three_numeric.vi"))
    chk("build", "self-check-ok", cand.get("self_check", {}).get("ok") is True)
    chk("build", "connector-source-donor",
        (REPO / cand.get("connector_source", {}).get("donor", "x")).exists())
    chk("build", "cons-nonempty", (cand.get("connector_source", {}).get("cons_total") or 0) > 0)
    # 二次构建：可重入且 golden 稳定（同一 donor/同一 XML → 同一 VI 字节）
    b2 = run([str(TOOLS / "comp_fab.py")] + args)
    chk("build", "rebuild-rc0", b2.returncode == 0)
    cand2 = json.loads((cdir / "candidate.json").read_text(encoding="utf-8"))
    chk("build", "rebuild-stable", cand2.get("golden_sha256") == cand.get("golden_sha256"))

    print("[4] P0 已可造 / 未验证采样阻断 / 未知 id / 越界输出目录 / 只读性")
    b3ok = run([str(TOOLS / "comp_fab.py"), "build", "--id", "util.wait_ms", "--out", str(WORK / "p0")])
    chk("build", "p0-built-rc0", b3ok.returncode == 0,
        "rc=%d %s" % (b3ok.returncode, (b3ok.stdout + b3ok.stderr)[-200:]))
    p0cand = WORK / "p0" / "util.wait_ms" / "candidate.json"
    chk("build", "p0-candidate", p0cand.exists())
    p0doc = json.loads(p0cand.read_text(encoding="utf-8")) if p0cand.exists() else {}
    chk("build", "p0-verified-false", p0doc.get("verified") is False and p0doc.get("needs") == "G2")
    b3 = run([str(TOOLS / "comp_fab.py"), "build", "--spec", str(SPEC), "--out", str(WORK / "blocked")])
    chk("negative", "blocked-rc3", b3.returncode == 3, "rc=%d" % b3.returncode)
    chk("negative", "blocked-no-dir", not (WORK / "blocked" / "selftest.three_numeric").exists())
    chk("negative", "blocked-reason", "BLOCKED" in b3.stdout or "BLOCKED" in b3.stderr)
    b4 = run([str(TOOLS / "comp_fab.py"), "probe", "--id", "nope.nothing"])
    chk("negative", "unknown-id-rc2", b4.returncode == 2, "rc=%d" % b4.returncode)
    b_synth = run([str(TOOLS / "comp_fab.py"), "build", "--spec", str(SPEC),
                   "--samples", str(SAMPLES_SYNTH), "--out", str(WORK / "blocked")])
    chk("negative", "synthetic-samples-rc3", b_synth.returncode == 3, "rc=%d" % b_synth.returncode)
    b5 = run([str(TOOLS / "comp_fab.py"), "build", "--spec", str(SPEC),
              "--out", str(REPO / "components" / "vi" / "util")])
    chk("negative", "guard-components-vi", b5.returncode != 0 and "components" in (b5.stderr + b5.stdout))
    chk("negative", "registry-unmodified", sha256_file(REGISTRY) == reg_before)
    vi_dir_after = sorted(p.name for p in (REPO / "components" / "vi").rglob("*") if p.is_file())
    chk("negative", "components-vi-untouched", vi_dir_after == vi_dir_before,
        "before=%d after=%d" % (len(vi_dir_before), len(vi_dir_after)))
    chk("negative", "candidates-default-untouched",
        not (REPO / "components" / "candidates" / "selftest.three_numeric").exists())

    print("[5] probe(matrix) 性能与可重复")
    m2 = run([str(TOOLS / "comp_fab.py"), "matrix", "--json"])
    chk("repro", "matrix-deterministic", m.stdout == m2.stdout)

    shutil.rmtree(WORK, ignore_errors=True)
    passed = sum(1 for r in RESULTS if r[2])
    failed = [r for r in RESULTS if not r[2]]
    if failed:
        print("\n失败明细：")
        for group, name, _ok, detail in failed:
            print("  FAIL %-10s %-38s %s" % (group, name, detail))
    print("\nCOMP_FAB_SELFTEST=%s %d/%d"
          % ("PASS" if not failed else "FAIL", passed, len(RESULTS)))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
