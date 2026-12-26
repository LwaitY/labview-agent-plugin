"""组件 VI 的 GUI 工单生成器（M4-a 走 GUI 模板路线，见 D-054 / D-032）。

对 registry 里每个组件产出一页"照着做"的工单：
- 有 donor（现成 vi.lib VI）：打开 donor → 另存为 registry 的 `vi_path`（`components/vi/<category>/<category>_<verb>.vi`）→ 回来跑登记命令；
- 无 donor：给出"最小自建"提示（端子表 + 类型）；
- 每页附验收命令与"登记后才可能放行 build_gate"的说明。

**不伪造任何验证**：工单只描述人工动作与命令；组件是否可用仍由 gate / build_gate 判。

用法：
  python -X utf8 tools/component_workorder.py                # 生成 docs/COMPONENT_GUI_ORDER_zh.md
  python -X utf8 tools/component_workorder.py --check        # 只校验文档是否最新（不一致 rc=1）
  python -X utf8 tools/component_workorder.py --only file.write_text --stdout
  python -X utf8 tools/component_workorder.py --selftest
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
REGISTRY = REPO / "components" / "registry.json"
DONOR_MAP = REPO / "components" / "donor_map.json"
DOC = REPO / "docs" / "COMPONENT_GUI_ORDER_zh.md"

EXIT_OK, EXIT_DRIFT, EXIT_USAGE = 0, 1, 2


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def donor_entries(donor_map: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return donor_map.get("mapping") or {}


def components(registry: dict[str, Any]) -> list[dict[str, Any]]:
    return list(registry.get("components") or [])


def target_path(comp: dict[str, Any]) -> str:
    """目标路径取自 registry 的 vi_path（D-059；不再点换斜杠推）。"""
    return str(comp["vi_path"]).replace("\\", "/")


def page(comp: dict[str, Any], donor: dict[str, Any] | None) -> list[str]:
    cid = comp["id"]
    target = target_path(comp)
    terms = comp.get("terminals") or []
    lines = [f"### {cid}", ""]
    lines.append(f"- 目标文件：`{target}`")
    lines.append(f"- 端子数：{len(terms)}；连接器：`{comp.get('connector', '?')}`")
    if donor and donor.get("donor"):
        rel = str(donor["donor"]).replace("/", "\\")
        if not rel.lower().startswith("vi.lib"):
            rel = "vi.lib\\" + rel
        lines.append(f"- donor（现成 vi.lib VI）：`{rel}`")
        lines.append("")
        lines.append("步骤：")
        lines.append(f"1. 在 LabVIEW 里打开 `<LabVIEW 根>\\{rel}`")
        lines.append(f"2. 另存为 `{target}`（**保留前面板与连接器**，不要改控件名）")
        lines.append(f"3. 回来跑：`python -X utf8 tools/comp_register.py --id {cid}`")
    else:
        lines.append("- donor：**无**（需要自建或改走别路，见 D-054）")
        lines.append("")
        lines.append("步骤（自建最小 VI）：")
        lines.append("1. 新建 VI，按下面端子表摆控件/指示器（名字**必须逐字一致**）")
        lines.append(f"2. 另存为 `{target}`")
        lines.append(f"3. 回来跑：`python -X utf8 tools/comp_register.py --id {cid}`")
    lines.append("")
    lines.append("| # | 端子名（逐字一致） | 方向 | 类型 |")
    lines.append("|---|---|---|---|")
    for i, t in enumerate(terms, 1):
        direction = "输入" if t.get("dir") == "in" else "输出"
        lines.append(f"| {i} | `{t['name']}` | {direction} | {t.get('type')} |")
    lines.append("")
    return lines


def render(registry: dict[str, Any], donor_map: dict[str, Any]) -> str:
    donors = donor_entries(donor_map)
    comps = components(registry)
    with_donor = [c for c in comps if (donors.get(c["id"]) or {}).get("donor")]
    lines = [
        "# 组件 VI 的 GUI 工单（照着做，一条组件一个文件）",
        "",
        "> 来源：`components/registry.json`（组件定义）+ `components/donor_map.json`（现成 vi.lib VI 映射）。",
        "> 背景：文件级自动造前面板在真机上崩溃（fpsane 0x1A7102DF，见 D-054），因此前面板改走 GUI。",
        f"> 共 {len(comps)} 个组件：**{len(with_donor)} 个有 donor（照抄即可）**、{len(comps) - len(with_donor)} 个无 donor。",
        "",
        "## 通用规则",
        "",
        "1. **控件名逐字一致**：登记器按名字+方向+类型比对签名，改一个字就对不上。",
        "2. **保留连接器**：从 donor 另存时不要重设连接器（R12：连接器不能文件级新建）。",
        "3. 产物只放 `components/vi/`，不要动 `gen/` 与 `vi.lib`。",
        "4. 登记不等于可用：`build_gate()` 还要 `golden` 与 `verified`（D-010 / D-018 不放宽）。",
        "",
    ]
    if with_donor:
        lines.append("## 一、有 donor：照抄现成 vi.lib VI（推荐先做这批）")
        lines.append("")
        for comp in with_donor:
            lines += page(comp, donors.get(comp["id"]))
    rest = [c for c in comps if not (donors.get(c["id"]) or {}).get("donor")]
    if rest:
        lines.append("## 二、无 donor：需要自建（或先跳过）")
        lines.append("")
        for comp in rest:
            lines += page(comp, None)
    lines.append("## 三、做完之后")
    lines.append("")
    lines.append("```powershell")
    lines.append("python -X utf8 tools/comp_register.py --all          # 扫描 components/vi/ 登记全部")
    lines.append("python -X utf8 tools/samples.py validate            # 看连接器证据")
    lines.append("python -X utf8 gen\\scripts\\components.py list        # 看门禁状态")
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def check(registry: dict[str, Any], donor_map: dict[str, Any], doc: Path = DOC) -> tuple[bool, str]:
    if not doc.is_file():
        return False, "文档不存在：%s" % doc
    want = render(registry, donor_map)
    have = doc.read_text(encoding="utf-8")
    return (have == want), "文档与 registry/donor_map 不一致，请重跑生成"


def _selftest() -> int:
    checks = 0

    def ok(cond: bool, what: str) -> None:
        nonlocal checks
        if not cond:
            raise AssertionError("selftest failed: " + what)
        checks += 1

    reg = load(REGISTRY)
    dm = load(DONOR_MAP)
    text = render(reg, dm)
    ok("# 组件 VI 的 GUI 工单" in text, "标题")
    ok("## 通用规则" in text, "通用规则")
    comps = components(reg)
    ok(all(f"### {c['id']}" in text for c in comps), "每个组件都有页")
    ok("components/vi/" in text, "目标路径")
    ok("comp_register.py" in text, "登记命令")
    d = donor_entries(dm)
    with_donor = [c for c in comps if (d.get(c["id"]) or {}).get("donor")]
    ok(len(with_donor) > 0, "至少一个 donor")
    ok(target_path({"id": "file.write_text", "vi_path": "components/vi/file/file_write_text.vi"}) == "components/vi/file/file_write_text.vi", "路径规则")
    ok("## 二、无 donor" in text, "无 donor 分节")
    ok(text.count("| 端子名（逐字一致）") >= len(comps), "每页有端子表")
    print(f"COMPONENT_WORKORDER_SELFTEST=PASS {checks}/{checks}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="组件 VI 的 GUI 工单生成器")
    ap.add_argument("--check", action="store_true", help="只校验文档是否最新")
    ap.add_argument("--only", help="只渲染某个组件 id")
    ap.add_argument("--stdout", action="store_true", help="打印到标准输出，不写文件")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    reg = load(REGISTRY)
    dm = load(DONOR_MAP)

    if args.only:
        comp = next((c for c in components(reg) if c["id"] == args.only), None)
        if comp is None:
            print("未知组件：%s" % args.only, file=sys.stderr)
            return EXIT_USAGE
        print("\n".join(page(comp, donor_entries(dm).get(comp["id"]))))
        return EXIT_OK

    if args.check:
        same, why = check(reg, dm)
        print("COMPONENT_WORKORDER=%s" % ("OK" if same else "DRIFT"))
        if not same:
            print(why, file=sys.stderr)
            return EXIT_DRIFT
        return EXIT_OK

    text = render(reg, dm)
    if args.stdout:
        print(text)
        return EXIT_OK
    DOC.write_text(text, encoding="utf-8", newline="\n")
    print("COMPONENT_WORKORDER=WROTE %s (%d 行)" % (DOC.relative_to(REPO).as_posix(), len(text.splitlines())))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
