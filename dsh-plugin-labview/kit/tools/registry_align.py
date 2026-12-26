# -*- coding: utf-8 -*-
"""把 registry 的组件签名对齐到现成 vi.lib VI（D-031 第 2 条）。

问题：19 个组件的端子形状是**我们自己发明的**——真机日要照着它在 GUI 里手画采样 VI
（42 分钟）和组件 VI（80 分钟）。而 `vi.lib` 里现成的 VI（System Exec / Easy VISA /
Delimited Spreadsheet ...）已经有真实连接器，直接复制它们当组件/采样件就能省掉手画。

本工具做的事：
  1. 读 `components/donor_map.json`（组件 → donor VI 的映射，含方向/必填覆盖）；
  2. 用 `tools/vi_ir.py` 读 donor 的真实连接器（pattern / conId / 端子表）；
  3. 把 registry 里对应组件的 `terminals` 重写成 donor 的真实形状，并写入 `implementation`
     （kind/donor_vi/pattern/con_id/terminal_count）作为"这个组件是哪个现成 VI"的证据。

`--check` 用于防漂移：donor 文件被升级/替换后，registry 会与 donor 不一致 → rc=1。

用法：
    python -X utf8 tools\\registry_align.py --check          # 只看差多少（不写盘）
    python -X utf8 tools\\registry_align.py --json           # 机器可读报告
    python -X utf8 tools\\registry_align.py --apply         # 写回 registry.json
    python -X utf8 tools\\registry_align.py --selftest      # 纯离线自检

设计约束（与 D-014/D-016 一致）：
- **不猜 (Pattern, conId)**：全部来自 vi_ir 读 donor 的真实连接器；
- **不改 `verified` / `golden`**：对齐只改形状，放行仍要人跑 G2（D-010/D-020）；
- **不删组件**：`no_donor` 的组件原样保留，只记录原因（`verdict=NO_DONOR`）。
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import samples  # noqa: E402  (TYPE_MAP / KIND_TO_TYPE)
import vi_ir  # noqa: E402

DEFAULT_MAP = REPO / "components" / "donor_map.json"
DEFAULT_REGISTRY = REPO / "components" / "registry.json"
DEFAULT_LV_ROOT = Path(r"C:\Program Files (x86)\National Instruments\LabVIEW 2025")

SCHEMA = "registry-align/1"
EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2

KIND_TO_REGISTRY_TYPE = dict(samples.KIND_TO_TYPE)  # 规范 kind -> registry 用的旧名
# vi_ir 给的是 "input"/"output"，registry 用 "in"/"out"
DIR_INPUT = {"input": "in", "in": "in"}
DIR_OUTPUT = {"output": "out", "out": "out"}


class AlignError(Exception):
    """donor 文件缺失 / 连接器不可解析等。"""


def clean_name(raw: str) -> str:
    """donor 端子名里的 HTML 实体与多余空格归一到人能读的样子。"""
    return " ".join(html.unescape(raw).split())


def load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AlignError(f"文件不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise AlignError(f"不是合法 JSON：{path}（{exc}）") from exc


def resolve_donor(lv_root: Path, donor_rel: str) -> Path:
    return lv_root / donor_rel.replace("/", "\\")


def donor_terminals(vi_path: Path, map_entry: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """读 donor 连接器 → (连接器摘要, registry 形状的端子表)。"""
    if not vi_path.is_file():
        raise AlignError(f"donor 不存在：{vi_path}")
    ir = vi_ir.analyze(vi_path)
    conn = ir["connector"]
    dir_over = {clean_name(k): v for k, v in (map_entry.get("dir_overrides") or {}).items()}
    req_over = {clean_name(k): v for k, v in (map_entry.get("required_overrides") or {}).items()}

    terminals: list[dict[str, Any]] = []
    seen: set[str] = set()
    for term in conn["terminals"]:
        name = clean_name(str(term["name"]))
        if name in seen:  # donor 自己重名（罕见）→ 加后缀区分
            name = f"{name}#{len(seen)}"
        seen.add(name)
        direction = term["direction"]
        if direction in DIR_INPUT:
            direction = DIR_INPUT[direction]
        elif direction in DIR_OUTPUT:
            direction = DIR_OUTPUT[direction]
        if direction not in ("in", "out"):
            direction = dir_over.get(name)
        if direction not in ("in", "out"):
            raise AlignError(
                f"{vi_path.name}: 端子 {name!r} 方向无法确定（vi_ir 给 {term['direction']!r}），"
                "请在 donor_map.json 的 dir_overrides 里显式指定"
            )
        canon = samples.TYPE_MAP.get(str(term["type"]), str(term["type"]))
        reg_type = KIND_TO_REGISTRY_TYPE.get(canon, canon)
        # vi_ir 只给 `Cluster`，registry 口径把「名字以 error 开头的簇」写作 `Error Cluster`
        # （workorder.py 的 FAMILY_BY_REGISTRY 也按这个名字对齐）；其它簇保持 `Cluster` 不猜。
        if reg_type == "Cluster" and name.lower().startswith("error"):
            reg_type = "Error Cluster"
        if name in req_over:
            required = bool(req_over[name])
        else:
            # 启发式：输入且名字里没带默认值提示（括号/问号）→ 必填；错误簇一律可选
            required = direction == "in" and "(" not in name and "?" not in name and reg_type != "Error Cluster"
        item: dict[str, Any] = {"name": name, "dir": direction, "type": reg_type}
        if direction == "in":
            item["required"] = required
        terminals.append(item)

    summary = {
        "kind": "vilib_copy",
        "donor_vi": str(vi_path),
        "pattern": str(conn["pattern"]),
        "con_id": int(conn["con_id"]),
        "terminal_count": int(conn["terminal_count"]),
    }
    if dir_over:
        summary["dir_overrides"] = dir_over
    return summary, terminals


def describe_change(entry: dict[str, Any], new_terms: list[dict[str, Any]]) -> list[str]:
    """人读的差异行（旧 → 新）。"""
    old = [(t["name"], t["dir"], t["type"]) for t in entry.get("terminals") or []]
    new = [(t["name"], t["dir"], t["type"]) for t in new_terms]
    changes: list[str] = []
    if old == new:
        return changes
    changes.append(f"端子数 {len(old)} → {len(new)}")
    for name, direction, kind in new:
        if (name, direction, kind) not in old:
            changes.append(f"+ {name} ({direction} {kind})")
    for name, direction, kind in old:
        if (name, direction, kind) not in new:
            changes.append(f"- {name} ({direction} {kind})")
    return changes


def build(
    map_path: Path = DEFAULT_MAP,
    registry_path: Path = DEFAULT_REGISTRY,
    lv_root: Path = DEFAULT_LV_ROOT,
) -> dict[str, Any]:
    """计算对齐计划（不写盘）。"""
    donor_map = load_json(map_path)
    registry = load_json(registry_path)
    mapping = donor_map.get("mapping") or {}
    by_id = {c.get("id"): c for c in registry.get("components") or []}
    items: list[dict[str, Any]] = []
    for cid, centry in by_id.items():
        entry = mapping.get(cid)
        if not entry:
            items.append({"id": cid, "verdict": "NOT_IN_MAP", "changes": []})
            continue
        status = entry.get("status")
        if status != "donor":
            items.append(
                {
                    "id": cid,
                    "verdict": "NO_DONOR",
                    "reason": entry.get("reason") or "",
                    "changes": [],
                }
            )
            continue
        vi_path = resolve_donor(lv_root, str(entry["donor"]))
        try:
            impl, terms = donor_terminals(vi_path, entry)
        except AlignError as exc:
            items.append({"id": cid, "verdict": "ERROR", "reason": str(exc), "changes": []})
            continue
        changes = describe_change(centry, terms)
        items.append(
            {
                "id": cid,
                "verdict": "ALIGNED" if not changes else "DRIFT",
                "donor": str(entry["donor"]),
                "implementation": impl,
                "terminals": terms,
                "changes": changes,
                "note": entry.get("note") or "",
            }
        )
    counts: dict[str, int] = {}
    for item in items:
        counts[item["verdict"]] = counts.get(item["verdict"], 0) + 1
    return {
        "schema": SCHEMA,
        "map_path": str(map_path),
        "registry_path": str(registry_path),
        "counts": counts,
        "items": items,
    }


def render(report: dict[str, Any]) -> str:
    lines = [f"# registry 对齐报告（{report['schema']}）", ""]
    counts = report["counts"]
    lines.append(
        "汇总：" + "，".join(f"{k}={counts[k]}" for k in sorted(counts)) if counts else "汇总：空"
    )
    lines.append("")
    for item in report["items"]:
        if item["verdict"] == "NO_DONOR":
            lines.append(f"- `{item['id']}` → NO_DONOR（{item['reason']}）")
        elif item["verdict"] in ("ALIGNED",):
            impl = item["implementation"]
            lines.append(
                f"- `{item['id']}` → ALIGNED（donor={item['donor']}，pattern={impl['pattern']}，"
                f"conId={impl['con_id']}，端子 {impl['terminal_count']}）"
            )
        elif item["verdict"] == "DRIFT":
            impl = item["implementation"]
            lines.append(
                f"- `{item['id']}` → **DRIFT**（应改成 donor {item['donor']} 的 "
                f"pattern={impl['pattern']}/conId={impl['con_id']}，{impl['terminal_count']} 端子）"
            )
            for ch in item["changes"]:
                lines.append(f"    - {ch}")
        elif item["verdict"] == "ERROR":
            lines.append(f"- `{item['id']}` → **ERROR**（{item['reason']}）")
        else:
            lines.append(f"- `{item['id']}` → {item['verdict']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- text patching

def _find_block(text: str, cid: str) -> int:
    needle = f'"id": "{cid}"'
    pos = text.find(needle)
    if pos < 0:
        raise AlignError(f"registry 里找不到组件 {cid!r}")
    return pos


def _find_array(text: str, start: int, key: str = '"terminals"') -> tuple[int, int]:
    """从 start 起找 `"<key>": [ ... ]`，返回 (左括号, 右括号) 的下标。"""
    key_pos = text.find(key, start)
    if key_pos < 0:
        raise AlignError(f"在 {start} 之后找不到 {key}")
    left = text.find("[", key_pos)
    if left < 0:
        raise AlignError("terminals 数组缺左括号")
    depth = 0
    i = left
    while i < len(text):
        ch = text[i]
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return left, i
        elif ch == '"':
            i += 1
            while i < len(text):
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    break
                i += 1
        i += 1
    raise AlignError("terminals 数组缺右括号")


def _format_terminals(terms: list[dict[str, Any]], item_indent: str, line_indent: str) -> str:
    parts = [item_indent + json.dumps(term, ensure_ascii=False, separators=(", ", ": ")) for term in terms]
    return "[\n" + ",\n".join(parts) + "\n" + line_indent + "]"


def apply_report(report: dict[str, Any], registry_path: Path) -> dict[str, Any]:
    """把 DRIFT 条目写回 registry（文本级单块替换，尽量小 diff）。

    ALIGNED 条目无需改动：已 verified 的组件不能因为一次 `--apply` 就被重写
    （否则 verified 的 golden/证据会被推翻）。若已 verified 的组件真的漂移了，
    拒绝自动改写，交给人工 review。
    """
    text = registry_path.read_text(encoding="utf-8")
    original = {c.get("id"): c for c in (json.loads(text).get("components") or [])}
    touched: list[str] = []
    for item in report["items"]:
        if item["verdict"] != "DRIFT":
            continue
        cid = item["id"]
        old = original.get(cid) or {}
        if old.get("verified"):
            raise AlignError(f"{cid}: 已 verified 的组件与 donor 发生漂移（拒绝自动改写，需人工 review）")
        block = _find_block(text, cid)
        left, right = _find_array(text, block)
        line_start = text.rfind("\n", 0, left) + 1
        prefix = text[line_start:left]
        line_indent = prefix[: len(prefix) - len(prefix.lstrip())]
        item_indent = line_indent + "  "
        new_array = _format_terminals(item["terminals"], item_indent, line_indent)
        text = text[:left] + new_array + text[right + 1 :]
        impl_line = line_indent + '"implementation": ' + json.dumps(
            item["implementation"], ensure_ascii=False, separators=(", ", ": ")
        ) + ","
        block = _find_block(text, cid)
        left2, right2 = _find_array(text, block)
        # 幂等：已有 implementation 行就整行替换；否则插在 terminals 数组之后。
        # （不做这一步的话，第二次 apply 会再插一行，JSON 里出现重复键 → 文件虽然能解析，但是脏的。）
        existing = re.search(r'^[ \t]*"implementation":.*$', text[block:], re.MULTILINE)
        if existing:
            text = text[: block + existing.start()] + impl_line + text[block + existing.end() :]
        else:
            insert_at = text.find("\n", right2) + 1
            text = text[:insert_at] + impl_line + "\n" + text[insert_at:]
        touched.append(cid)
    if not touched:
        return {"touched": [], "changed": False}
    parsed = json.loads(text)  # 语法自检
    by_id = {c.get("id"): c for c in parsed["components"]}
    for item in report["items"]:
        if item["verdict"] == "DRIFT":
            entry = by_id[item["id"]]
            old = original.get(item["id"]) or {}
            if entry["terminals"] != item["terminals"]:
                raise AlignError(f"{item['id']}: 写回后端子与预期不一致（拒绝落盘）")
            if not entry.get("implementation"):
                raise AlignError(f"{item['id']}: implementation 未写入（拒绝落盘）")
            if entry.get("verified") != old.get("verified") or entry.get("golden") != old.get("golden"):
                raise AlignError(f"{item['id']}: 对齐不应改 verified/golden（拒绝落盘）")
    registry_path.write_text(text, encoding="utf-8")
    return {"touched": touched, "changed": True, "lines": len(text.splitlines())}


# ------------------------------------------------------------------- selftest

def _selftest() -> int:
    checks = 0
    ok = True

    def check(cond: bool, label: str) -> None:
        nonlocal checks, ok
        checks += 1
        if not cond:
            ok = False
            print(f"[FAIL] {label}")

    check(clean_name('write buffer (&quot;*IDN?&quot;)') == 'write buffer ("*IDN?")', "clean_name 解 HTML 实体")
    check(clean_name("  a   b  ") == "a b", "clean_name 归一空格")
    check(KIND_TO_REGISTRY_TYPE.get("NumUInt32") == "U32", "kind→registry 类型映射")
    check(KIND_TO_REGISTRY_TYPE.get("ErrorCluster") == "Error Cluster", "错误簇映射")
    check(KIND_TO_REGISTRY_TYPE.get("Array<NumFloat64>") == "Dbl Array", "数组映射")

    # 合成 registry + 合成 donor_map，验证 plan/apply 不改 verified、只改目标块
    import shutil
    import uuid

    scratch = REPO / "gen" / "tmp" / f"registry_align_selftest_{uuid.uuid4().hex[:8]}"
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        tmp_path = scratch
        # 用仓库里真实存在的模板 VI 当 donor（sub_add_template 3 端子 0x10/4802）
        donor = REPO / "gen" / "templates" / "sub_add_template.vi"
        check(donor.is_file(), "真实 donor 存在：gen/templates/sub_add_template.vi")
        reg = {
            "schema_version": 1,
            "generated_at": "test",
            "components": [
                {
                    "id": "tpl.add",
                    "name_zh": "测试加法",
                    "vi_path": "components/vi/tpl/tpl_add.vi",
                    "connector": "4x2x2x4",
                    "terminals": [{"name": "old", "dir": "in", "type": "I32", "required": True}],
                    "depends_on": [],
                    "golden": None,
                    "verified": False,
                },
                {
                    "id": "keep.me",
                    "name_zh": "不动的组件",
                    "vi_path": "components/vi/keep/keep_me.vi",
                    "connector": "4x2x2x4",
                    "terminals": [{"name": "x", "dir": "in", "type": "I32", "required": True}],
                    "depends_on": [],
                    "golden": "gen/verify/golden/components/keep_me.json",
                    "verified": True,
                },
            ],
        }
        reg_path = tmp_path / "registry.json"
        reg_path.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
        map_doc = {
            "schema_version": "donor-map/1",
            "mapping": {
                "tpl.add": {"status": "donor", "donor": str(donor)},
                "keep.me": {"status": "no_donor", "reason": "测试"},
            },
        }
        map_path = tmp_path / "donor_map.json"
        map_path.write_text(json.dumps(map_doc, ensure_ascii=False), encoding="utf-8")
        report = build(map_path, reg_path, lv_root=tmp_path)
        check(report["counts"].get("DRIFT") == 1, "合成用例判 DRIFT")
        check(report["counts"].get("NO_DONOR") == 1, "no_donor 条目判 NO_DONOR")
        result = apply_report(report, reg_path)
        check(result["changed"] is True, "apply 写盘")
        after = json.loads(reg_path.read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in after["components"]}
        check(by_id["tpl.add"]["terminals"] == [t for t in report["items"][0]["terminals"]], "端子已替换")
        check(by_id["tpl.add"]["implementation"]["con_id"] == 4802, "implementation.con_id 来自 vi_ir")
        check(by_id["tpl.add"]["verified"] is False, "verified 未被改动")
        check(by_id["keep.me"]["verified"] is True, "其它组件原样")
        check(by_id["keep.me"]["golden"] is not None, "其它组件 golden 原样")
        # 再跑一次应无 DRIFT（幂等）
        report2 = build(map_path, reg_path, lv_root=tmp_path)
        check(report2["counts"].get("DRIFT") is None, "二次 build 无 DRIFT（幂等）")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    # 方向无法确定时必须报错而不是猜（把 vi_ir 换成桩，避免依赖某个 donor 的解析细节）
    bad_dir = REPO / "gen" / "tmp" / f"registry_align_bad_{uuid.uuid4().hex[:8]}"
    bad_dir.mkdir(parents=True, exist_ok=True)
    bad_map = bad_dir / "bad.json"
    bad_map.write_text(
        json.dumps(
            {
                "schema_version": "donor-map/1",
                "mapping": {
                    "x.y": {
                        "status": "donor",
                        "donor": "vi.lib/Instr/_easyvisa.llb/Easy VISA Open.vi",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    reg_path2 = bad_dir / "registry.json"
    reg_path2.write_text(
        json.dumps({"schema_version": 1, "components": [{"id": "x.y", "terminals": []}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    stub = {
        "connector": {
            "pattern": "0x0",
            "con_id": 1,
            "terminal_count": 1,
            "terminals": [{"name": "mystery", "direction": None, "type": "Refnum", "index": 0, "conNum": 0}],
        }
    }
    original = vi_ir.analyze
    vi_ir.analyze = lambda _path: stub  # noqa: ARG005
    try:
        rep = build(bad_map, reg_path2, lv_root=DEFAULT_LV_ROOT)
    finally:
        vi_ir.analyze = original
    item = rep["items"][0]
    check(item["verdict"] == "ERROR" and "方向无法确定" in item.get("reason", ""), "缺方向覆盖时报 ERROR")
    shutil.rmtree(bad_dir, ignore_errors=True)

    print(f"REGISTRY_ALIGN_SELFTEST={'PASS' if ok else 'FAIL'} {checks}/{checks}")
    return 0 if ok else 1


# ------------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="registry_align.py",
        description="把 registry 的组件签名对齐到现成 vi.lib VI（D-031）",
    )
    parser.add_argument("--map", default=str(DEFAULT_MAP), help="donor_map.json 路径")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="registry.json 路径")
    parser.add_argument("--lv-root", default=str(DEFAULT_LV_ROOT), help="LabVIEW 安装根目录")
    parser.add_argument("--apply", action="store_true", help="写回 registry.json")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    parser.add_argument("--selftest", action="store_true", help="纯离线自检")
    args = parser.parse_args(argv)

    if args.selftest:
        return _selftest()

    try:
        report = build(Path(args.map), Path(args.registry), Path(args.lv_root))
    except AlignError as exc:
        print(f"[align][ERROR] {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.apply:
        try:
            applied = apply_report(report, Path(args.registry))
        except AlignError as exc:
            print(f"[align][ERROR] {exc}", file=sys.stderr)
            return EXIT_ISSUES
        report["applied"] = applied

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render(report))

    counts = report["counts"]
    verdict = "DRIFT" if counts.get("DRIFT") or counts.get("ERROR") else "ALIGNED"
    print(
        f"REGISTRY_ALIGN={verdict} aligned={counts.get('ALIGNED', 0)} drift={counts.get('DRIFT', 0)} "
        f"no_donor={counts.get('NO_DONOR', 0)} error={counts.get('ERROR', 0)}",
        file=sys.stderr if args.json else sys.stdout,
    )
    return EXIT_ISSUES if verdict == "DRIFT" else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
