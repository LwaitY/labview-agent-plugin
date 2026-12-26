#!/usr/bin/env python3
"""docs_lint — 文档索引一致性巡检（纯离线，不联网、不碰 COM/VBS）。

问题分类（每个问题都必须被归类，并指向"以哪份为准"）：
  LINK_MISSING      文档内相对 Markdown 链接目标不存在
  REF_MISSING       反引号里引用的仓库路径不存在（可能是历史报告引用的已消失产物）
  NUMBER_DRIFT      关键数字与"唯一事实源"不一致（pytest 全量数 / compile 文件数 /
                    registry 组件数 / DECISIONS 最大编号 / skills 个数 / golden 快照数）
  HISTORICAL_CLAIM  把历史记录当当前证据（典型：裸写 "27/27"）
  DEPRECATED_REF    活跃文档仍引用已被取代的文档
  LINE_NO_BASELINE  引用了 path:line 但没标"行号属于哪个 commit"（冻结基线 0a562d1）
  KNOWN_ISSUE       任务已登记的三类历史问题（引用不存在的 batch_20261021_210533.json 等）

口径：不追求零问题，追求"每个问题都有归类 + 事实源 + 建议"。
退出码：0 = 无 HIGH/MEDIUM；1 = 存在 HIGH 或 MEDIUM；2 = 用法错误。

用法（只用仓内 venv 的 Python 3.12）：
  gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\docs_lint.py
  gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\docs_lint.py --json
  gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\docs_lint.py --scope active --kind NUMBER_DRIFT
  gen\\tmp\\.venv\\Scripts\\python.exe -X utf8 tools\\docs_lint.py --fix-quiet   # 静默模式，永不写文件
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

HIGH = "HIGH"
MEDIUM = "MEDIUM"
INFO = "INFO"
NL = chr(10)

# ---------------------------------------------------------------- 事实源登记
# 这些文件是"唯一事实源"，本工具只读；对它们的同类问题一律降级为提示。
AUTHORITY = {
    "docs/BASELINES.md": "当前门禁数字（最新 S 段）",
    "docs/DECISIONS.md": "决策 D-001 起（append-only）",
    "docs/MASTER_PLAN_v2_zh.md": "路线与完成度（§0.0）",
    "docs/NORTHSTAR_ACCEPTANCE_zh.md": "验收判据（A 级不可缺）",
    "docs/SESSION_PLAN_zh.md": "一次开机顺序",
    "docs/G2_DAY_CHECKLIST_zh.md": "当天操作勾选单",
    "docs/COMPONENTS_SPEC.md": "组件库契约",
    "components/registry.json": "组件事实表",
}

# 已被取代的文档 -> (取代者, 理由)
DEPRECATED = {
    "docs/MASTER_PLAN_zh.md": ("docs/MASTER_PLAN_v2_zh.md", "v1 总计划书；完成度与路线以 v2 §0.0 为准"),
    "docs/ROADMAP_zh.md": ("docs/BASELINES.md", "阶段结论保留；当前数字以 BASELINES 最新 S 段为准"),
    "docs/HANDOFF_SUBVI_NEXT.md": ("docs/INDEX.md", "历史交接，已归档"),
    "docs/HANDOFF_FILE_PROCESSING.md": ("docs/INDEX.md", "历史交接，已归档"),
    "docs/HANDOFF_NEST_FOR_CASE.md": ("docs/INDEX.md", "历史交接，已归档"),
    "docs/HANDOFF_NEST_PARAM_SUBVI.md": ("docs/INDEX.md", "历史交接，已归档"),
    "docs/review/SKILLS_result.md": ("docs/review/SKILLS_v3_result.md", "v1 交付报告，已被 v2/v3 取代"),
    "docs/review/SKILLS_v2_result.md": ("docs/review/SKILLS_v3_result.md", "v2 交付报告，已被 v3 取代"),
    "docs/review/M0_result.md": ("docs/BASELINES.md", "S0.5 已并入基线记录"),
    "docs/review/M1_result.md": ("docs/BASELINES.md", "S0.5 已并入基线记录"),
    "docs/review/M2_result.md": ("docs/BASELINES.md", "S0.5 已并入基线记录"),
}

# 已登记的历史缺口：路径 -> (事实源, 说明)
KNOWN_MISSING = {
    "gen/verify/batch_20261021_210533.json": (
        "docs/BASELINES.md:14",
        "历史报告引用的基线 JSON 在包内不存在；真实回归证据是 "
        "gen/verify/batch_20261021_225353.json（total=27 pass=27）",
    ),
    "tests/schemas/manifest.schema.json": (
        "docs/review/D_tooling.md:286",
        "D_tooling 的建议稿路径，从未落地（M2 未做 manifest schema）",
    ),
    "tests/L1/test_manifests.py": (
        "docs/review/D_tooling.md:287",
        "D_tooling 的建议稿路径，从未落地（M2 未做 manifest 测试）",
    ),
}

# 27/27 是历史记录：只有这些文档允许把它当"门禁期望值"写
TWENTY_SEVEN_ALLOWED = {
    "docs/BASELINES.md",
    "docs/G2_RUNBOOK_zh.md",
    "docs/G2_DAY_CHECKLIST_zh.md",
    "docs/NORTHSTAR_ACCEPTANCE_zh.md",
    "docs/SESSION_PLAN_zh.md",
}
HISTORICAL_MARKERS = (
    "历史",
    "旧",
    "曾",
    "待",
    "期望",
    "目标",
    "将",
    "未",
    "计划",
    "基线",
    "阻断",
    "唯一",
    "BATCH_RESULT",
    "应落",
    "生成后",
    "快照落",
)

PATH_ROOTS = ("gen/", "tools/", "tests/", "docs/", "components/", "lib/", ".github/")
# 计划中 / 派生产物：文档里作为"要创建的目标"出现，此刻不存在属预期（归类为 REF_PLANNED）。
PLANNED_DIRS = (
    "gen/out/",
    "gen/tmp/",
    "gen/edit/",
    "gen/extract/",
    "components/candidates/",
    "components/vi/",
    "gen/verify/batch_",
)
PLANNED_NAME_RE = re.compile(r"(?:^|/)(?:sample_|donor_|wire_|fp_control_zoo|fzoo)")
PLACEHOLDER_CHARS = ("<", ">", "*", "?", "|", "…", "%", "×", " ", "{", "}")

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
TICK_RE = re.compile(r"`([^`\n]+)`")
PYTEST_COUNT_RE = re.compile(r"(\d+)\s+passed")
COMPILE_FILES_RE = re.compile(r"files=(\d+)")
REGISTRY_COUNT_RES = (
    re.compile(r"registry[^\n]{0,40}?(\d+)\s*条"),
    re.compile(r"registry[^\n]{0,40}?现有\s*(\d+)\s*个"),
    re.compile(r"registry[^\n]{0,40}?已有\s*(\d+)"),
    re.compile(r"registry\.json`?\s*[（(](\d+)"),
    re.compile(r"components=(\d+)"),
)
REGISTRY_ZERO_RE = re.compile(r"0/(\d+)\s*(?:个组件|组件|条)")
DECISIONS_CLAIM_RES = (
    re.compile(r"已到\s*\**D-0(\d+)"),
    re.compile(r"D-001\s*[….]{1,3}\s*\**D-0(\d+)"),
)
SKILLS_COUNT_RE = re.compile(r"(\d+)\s*个\s*skill")
LINE_CITE_RE = re.compile(r":\d+(?:-\d+)?\b")
BASELINE_S_RE = re.compile(r"^## (S\d+(?:\.\d+)?)｜(.*)$")
DECISIONS_HEAD_RE = re.compile(r"^## D-(\d{3})", re.M)
BROKEN_VBS_RE = re.compile(r"broken=(\d+)")
GOLDEN_RE = re.compile(r"GOLDEN_RESULT=(\d+)/(\d+)")
BATCH_RE = re.compile(r"batch_([0-9_]{10,20})\.json")


@dataclass
class Finding:
    kind: str
    severity: str
    doc: str
    line: int
    message: str
    authority: str
    suggestion: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Facts:
    baseline_id: str = "?"
    baseline_line: int = 0
    pytest_passed: int = -1
    compile_files: int = -1
    broken_vbs: int = -1
    golden_expected: int = -1
    decisions_max: int = -1
    registry_count: int = -1
    skills_count: int = -1
    golden_files: int = -1
    baseline_batch: str = ""
    baseline_batch_exists: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Report:
    root: str
    facts: Facts
    docs_scanned: int = 0
    findings: list[Finding] = field(default_factory=list)

    def counts(self) -> dict:
        out: dict = {}
        for f in self.findings:
            key = f"{f.kind}/{f.severity}"
            out[key] = out.get(key, 0) + 1
        return out

    def blocking(self) -> list[Finding]:
        return [f for f in self.findings if f.severity in (HIGH, MEDIUM)]

    def exit_code(self) -> int:
        return 1 if self.blocking() else 0


# ------------------------------------------------------------------ 基础工具
def rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def iter_docs(root: Path) -> list[Path]:
    docs = root / "docs"
    if not docs.is_dir():
        return []
    return sorted(p for p in docs.rglob("*.md") if p.is_file())


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def categorize(doc: str) -> str:
    if doc in AUTHORITY:
        return "authority"
    if doc.startswith("docs/skills/"):
        return "active"
    if doc.startswith("docs/review/"):
        return "archive"
    if doc in {"docs/REPORT.md", "docs/MASTER_PLAN_zh.md", "docs/ROADMAP_zh.md"}:
        return "archive"
    if doc.startswith("docs/HANDOFF_"):
        return "archive"
    return "active"


def severity_for(doc: str, high_when_active: bool = False) -> str:
    cat = categorize(doc)
    if cat in ("authority", "archive"):
        return INFO
    return HIGH if high_when_active else MEDIUM


def hits_root(tok: str) -> bool:
    return any(tok.startswith(r) for r in PATH_ROOTS)


def normalize_ref(token: str) -> str:
    tok = token.strip().strip("`").strip()
    tok = tok.split(" ")[0].strip(",;:()[]{}<>\"'")
    tok = tok.replace("\\", "/")
    if hits_root(tok):
        tok = LINE_CITE_RE.sub("", tok)
    return tok.lstrip("./")


def is_placeholder(tok: str) -> bool:
    return any(c in tok for c in PLACEHOLDER_CHARS)


def is_planned(tok: str) -> bool:
    return tok.startswith(PLANNED_DIRS) or bool(PLANNED_NAME_RE.search(tok))


EVIDENCE_REF = re.compile(r"g2_\d{8}_\d{6}|batch_\d{8}_\d{6}")


def has_historical_marker(line: str) -> bool:
    return any(m in line for m in HISTORICAL_MARKERS)


def parse_facts(root: Path) -> Facts:
    facts = Facts()
    baseline = root / "docs" / "BASELINES.md"
    if baseline.is_file():
        lines = read_text(baseline).splitlines()
        sections: list[tuple[str, int]] = []
        for i, line in enumerate(lines, 1):
            m = BASELINE_S_RE.match(line)
            if m and "待填" not in m.group(2):
                sections.append((m.group(1), i))
        if sections:
            sid, sline = sections[-1]
            bucket: list[str] = []
            for i in range(sline, len(lines)):
                if i > sline and lines[i].startswith("## "):
                    break
                bucket.append(lines[i])
            block = NL.join(bucket)
            facts.baseline_id = sid
            facts.baseline_line = sline
            m = PYTEST_COUNT_RE.search(block)
            facts.pytest_passed = int(m.group(1)) if m else -1
            m = COMPILE_FILES_RE.search(block)
            facts.compile_files = int(m.group(1)) if m else -1
            m = BROKEN_VBS_RE.search(block)
            facts.broken_vbs = int(m.group(1)) if m else -1
            m = GOLDEN_RE.search(block)
            facts.golden_expected = int(m.group(2)) if m else -1
            m = BATCH_RE.search(block)
            if m:
                facts.baseline_batch = f"gen/verify/batch_{m.group(1)}.json"
                facts.baseline_batch_exists = (root / facts.baseline_batch).is_file()
    decisions = root / "docs" / "DECISIONS.md"
    if decisions.is_file():
        nums = [int(m.group(1)) for m in DECISIONS_HEAD_RE.finditer(read_text(decisions))]
        facts.decisions_max = max(nums) if nums else -1
    registry = root / "components" / "registry.json"
    if registry.is_file():
        try:
            facts.registry_count = len(json.loads(read_text(registry)).get("components", []))
        except (json.JSONDecodeError, OSError):
            facts.registry_count = -1
    skills = root / "docs" / "skills"
    if skills.is_dir():
        facts.skills_count = sum(1 for p in skills.iterdir() if p.is_dir())
    golden_dir = root / "gen" / "verify" / "golden"
    if golden_dir.is_dir():
        facts.golden_files = sum(1 for p in golden_dir.glob("*.sha256"))
    return facts


# ------------------------------------------------------------------- 各项检查
def check_links(doc: str, text: str, root: Path) -> list[Finding]:
    out: list[Finding] = []
    base = (root / doc).parent
    for i, line in enumerate(text.splitlines(), 1):
        for m in LINK_RE.finditer(line):
            target = m.group(1).split("#")[0].strip()
            if not target or target.startswith(("http", "mailto", "#")) or "`" in target:
                continue
            if is_placeholder(target):
                continue
            cand = (base / target.replace("\\", "/")).resolve()
            if cand.exists():
                continue
            out.append(
                Finding(
                    kind="LINK_MISSING",
                    severity=severity_for(doc),
                    doc=doc,
                    line=i,
                    message=f"链接目标不存在: {target}",
                    authority="docs/INDEX.md §1（文档地图）",
                    suggestion="改指向现状文档；历史引用请在行内标注已归档",
                )
            )
    return out


def check_refs(doc: str, text: str, root: Path) -> list[Finding]:
    out: list[Finding] = []
    for i, line in enumerate(text.splitlines(), 1):
        for m in TICK_RE.finditer(line):
            tok = normalize_ref(m.group(1))
            if not tok or not hits_root(tok) or is_placeholder(tok):
                continue
            if (root / tok).exists():
                continue
            if tok in KNOWN_MISSING:
                authority, why = KNOWN_MISSING[tok]
                out.append(
                    Finding(
                        kind="KNOWN_ISSUE",
                        severity=INFO,
                        doc=doc,
                        line=i,
                        message=f"引用了已登记的不存在产物 {tok}（{why}）",
                        authority=authority,
                        suggestion="历史报告不必改；活跃文档应改引真实证据文件",
                    )
                )
                continue
            if is_planned(tok):
                out.append(
                    Finding(
                        kind="REF_PLANNED",
                        severity=INFO,
                        doc=doc,
                        line=i,
                        message=f"引用了计划中/派生产物（此刻不存在属预期）: {tok}",
                        authority="docs/GUI_COLLECTION_ORDER_zh.md（采集目标清单）",
                        suggestion="采集完成后再改回 REF 校验；活跃文档应写成本条目标而非既成事实",
                    )
                )
                continue
            out.append(
                Finding(
                    kind="REF_MISSING",
                    severity=severity_for(doc),
                    doc=doc,
                    line=i,
                    message=f"反引号引用的仓库路径不存在: {tok}",
                    authority="docs/INDEX.md §2（唯一事实源表）",
                    suggestion="核对笔误/已删；确属历史产物请登记进 KNOWN_MISSING",
                )
            )
    return out


def check_numbers(doc: str, text: str, facts: Facts) -> list[Finding]:
    out: list[Finding] = []
    # 事实源自身是 append-only 历史记录（BASELINES 各 S 段并存），对它的旧段数字
    # 做漂移检查只会制造自指噪声，因此跳过；历史性由 §0 的分类机制负责说明。
    if doc == "docs/BASELINES.md":
        return out
    cat = categorize(doc)
    for i, line in enumerate(text.splitlines(), 1):
        low = line.lower()
        if "pytest" in low or "全仓" in line:
            m = PYTEST_COUNT_RE.search(line)
            if m and facts.pytest_passed > 0 and int(m.group(1)) != facts.pytest_passed:
                out.append(
                    Finding(
                        kind="NUMBER_DRIFT",
                        severity=severity_for(doc),
                        doc=doc,
                        line=i,
                        message=f"pytest 全量数 {m.group(1)} != 事实源 {facts.pytest_passed}",
                        authority=f"docs/BASELINES.md:{facts.baseline_line}（{facts.baseline_id}）",
                        suggestion="改为引用 BASELINES 最新 S 段；历史数字请标注当时",
                    )
                )
        if "compileall" in low or "files=" in low:
            m = COMPILE_FILES_RE.search(line)
            if m and facts.compile_files > 0 and int(m.group(1)) != facts.compile_files:
                out.append(
                    Finding(
                        kind="NUMBER_DRIFT",
                        severity=severity_for(doc),
                        doc=doc,
                        line=i,
                        message=f"compile 文件数 {m.group(1)} != 事实源 {facts.compile_files}",
                        authority=f"docs/BASELINES.md:{facts.baseline_line}（{facts.baseline_id}）",
                        suggestion="以 BASELINES 最新 S 段为准",
                    )
                )
        if "registry" in low and facts.registry_count >= 0:
            values = [int(m.group(1)) for rx in REGISTRY_COUNT_RES for m in rx.finditer(line)]
            zero = REGISTRY_ZERO_RE.search(line)
            if zero:
                values.append(int(zero.group(1)))
            for val in sorted(set(values)):
                if val == facts.registry_count or val in (0, 1):
                    continue
                out.append(
                    Finding(
                        kind="NUMBER_DRIFT",
                        severity=severity_for(doc),
                        doc=doc,
                        line=i,
                        message=f"registry 组件数 {val} != 事实源 {facts.registry_count}",
                        authority="components/registry.json（D-017：事实字段入库）",
                        suggestion="改为引用 registry.json 实时条数；历史数字请标注当时",
                    )
                )
        for rx in DECISIONS_CLAIM_RES:
            m = rx.search(line)
            if m and facts.decisions_max > 0 and int(m.group(1)) != facts.decisions_max:
                out.append(
                    Finding(
                        kind="NUMBER_DRIFT",
                        severity=severity_for(doc),
                        doc=doc,
                        line=i,
                        message=f"DECISIONS 上限 D-0{m.group(1)} != 事实源 D-{facts.decisions_max:03d}",
                        authority="docs/DECISIONS.md（append-only，取最后一节）",
                        suggestion="写成 D-001 起、不写死上限",
                    )
                )
        m = SKILLS_COUNT_RE.search(line)
        if m and facts.skills_count > 0 and int(m.group(1)) != facts.skills_count:
            out.append(
                Finding(
                    kind="NUMBER_DRIFT",
                    severity=severity_for(doc),
                    doc=doc,
                    line=i,
                    message=f"skills 个数 {m.group(1)} != 事实源 {facts.skills_count}",
                    authority="docs/skills/（每个子目录一个 skill）",
                    suggestion="以 docs/skills/ 目录数为准",
                )
            )
        if "27/27" in line and cat != "authority" and doc not in TWENTY_SEVEN_ALLOWED:
            # 同一行已引用真机证据（g2_/batch_ 产物）时，不是"裸写历史数字"
            if not has_historical_marker(line) and not EVIDENCE_REF.search(line):
                out.append(
                    Finding(
                        kind="HISTORICAL_CLAIM",
                        severity=INFO if cat == "archive" else MEDIUM,
                        doc=doc,
                        line=i,
                        message="裸写 27/27：未标时间/证据来源（历史数字不能当当前证据）",
                        authority="docs/BASELINES.md 的最新 S 段",
                        suggestion="补 gen/verify 证据引用或时间标记，或改为指向 BASELINES 的 S 段",
                    )
                )
    return out


def check_deprecated(doc: str, text: str) -> list[Finding]:
    out: list[Finding] = []
    if categorize(doc) == "archive":
        return out
    for i, line in enumerate(text.splitlines(), 1):
        for dep, (replacement, why) in DEPRECATED.items():
            if dep == doc:
                continue
            if dep not in line:
                continue
            # 索引 / 归档台账本身就是登记废弃的地方：这里出现旧名是"职责"，记 INFO。
            registering = doc == "docs/INDEX.md" or has_historical_marker(line)
            out.append(
                Finding(
                    kind="DEPRECATED_REF",
                    severity=INFO if registering else MEDIUM,
                    doc=doc,
                    line=i,
                    message=(
                        f"登记类引用：{dep}（{why}）"
                        if registering
                        else f"引用了已被取代的文档 {dep}（{why}）"
                    ),
                    authority=replacement,
                    suggestion="索引/归档表里的旧名保留即可" if registering else f"改引 {replacement}",
                )
            )
    return out


def check_line_baseline(doc: str, text: str) -> list[Finding]:
    if not doc.startswith("docs/skills/") or "0a562d1" in text:
        return []
    for i, line in enumerate(text.splitlines(), 1):
        if LINE_CITE_RE.search(line) and (".py:" in line or ".md:" in line or ".json:" in line):
            return [
                Finding(
                    kind="LINE_NO_BASELINE",
                    severity=INFO,
                    doc=doc,
                    line=i,
                    message="引用了 path:line 但未标注行号所属 commit",
                    authority="docs/BASELINES.md:10（冻结基线 0a562d1）",
                    suggestion="加一句：行号以冻结基线 0a562d1 为准，核对用 git show 0a562d1:<file>",
                )
            ]
    return []


def check_facts_self(root: Path, facts: Facts) -> list[Finding]:
    out: list[Finding] = []
    authority = f"docs/BASELINES.md:{facts.baseline_line}（{facts.baseline_id}）"
    if facts.baseline_batch and not facts.baseline_batch_exists:
        out.append(
            Finding(
                kind="KNOWN_ISSUE",
                severity=HIGH,
                doc="docs/BASELINES.md",
                line=facts.baseline_line,
                message=f"基线声明的回归证据不存在: {facts.baseline_batch}",
                authority=authority,
                suggestion="补回证据文件或改引真实存在的那一份",
            )
        )
    if facts.golden_expected > 0 and facts.golden_files > 0:
        if facts.golden_files != facts.golden_expected:
            out.append(
                Finding(
                    kind="NUMBER_DRIFT",
                    severity=MEDIUM,
                    doc="docs/BASELINES.md",
                    line=facts.baseline_line,
                    message=(
                        f"golden 快照声明 {facts.golden_expected} 份，"
                        f"gen/verify/golden/*.sha256 实际 {facts.golden_files} 份"
                    ),
                    authority="gen/verify/golden/",
                    suggestion="以 golden.py check 的真实输出为准并回填基线",
                )
            )
    registry = root / "components" / "registry.json"
    if registry.is_file() and facts.decisions_max >= 17:
        try:
            schema = json.loads(read_text(registry)).get("schema_version")
        except (json.JSONDecodeError, OSError):
            schema = None
        if schema is not None and schema != 2:
            out.append(
                Finding(
                    kind="KNOWN_ISSUE",
                    severity=INFO,
                    doc="components/registry.json",
                    line=1,
                    message=f"registry schema_version={schema}，但 D-017 已决定升 v2（分两步落地）",
                    authority="docs/DECISIONS.md（D-017）",
                    suggestion="schema 升级落地前，勿在活跃文档里写 schema v2",
                )
            )
    return out


# --------------------------------------------------------------------- 主流程
GENERATED_MARK = "自动生成，勿手改"


def lint(root: Path = REPO, scope: str = "all", kinds: set[str] | None = None) -> Report:
    facts = parse_facts(root)
    report = Report(root=str(root), facts=facts)
    report.findings.extend(check_facts_self(root, facts))
    for path in iter_docs(root):
        doc = rel(path, root)
        cat = categorize(doc)
        if scope == "active" and cat != "active":
            continue
        if scope == "authority" and cat != "authority":
            continue
        text = read_text(path)
        report.docs_scanned += 1
        report.findings.extend(check_links(doc, text, root))
        report.findings.extend(check_refs(doc, text, root))
        # 生成物（页首写“自动生成，勿手改”）里的数字只是“生成当时”的快照，
        # 不当作会漂移的事实陈述；链接/路径检查照常做。
        generated = GENERATED_MARK in text
        if not generated:
            report.findings.extend(check_numbers(doc, text, facts))
            report.findings.extend(check_deprecated(doc, text))
        report.findings.extend(check_line_baseline(doc, text))
    if kinds:
        report.findings = [f for f in report.findings if f.kind in kinds]
    report.findings.sort(key=lambda f: (f.severity != HIGH, f.severity != MEDIUM, f.doc, f.line))
    return report


def render_text(report: Report, quiet: bool = False, limit: int = 200) -> str:
    facts = report.facts
    lines: list[str] = []
    if not quiet:
        lines.append(f"DOCS_LINT root={report.root}")
        lines.append(
            f"FACTS baseline={facts.baseline_id} pytest={facts.pytest_passed} "
            f"compile_files={facts.compile_files} golden={facts.golden_expected} "
            f"decisions=D-{facts.decisions_max:03d} registry={facts.registry_count} "
            f"skills={facts.skills_count}"
        )
    blocking = report.blocking()
    for f in report.findings[:limit]:
        lines.append(f"{f.severity:<6} {f.kind:<17} {f.doc}:{f.line}  {f.message}")
        if not quiet:
            lines.append(f"        -> authority: {f.authority}")
    counts = report.counts()
    if not quiet:
        lines.append(f"STATS docs={report.docs_scanned} findings={len(report.findings)}")
        for key in sorted(counts):
            lines.append(f"  {key:<28} {counts[key]}")
    lines.append(
        f"DOCS_LINT_RESULT={'PROBLEMS' if blocking else 'OK'} "
        f"blocking={len(blocking)} total={len(report.findings)} "
        f"rc={report.exit_code()}"
    )
    return NL.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="文档索引一致性巡检（纯离线）")
    parser.add_argument("--root", default=str(REPO), help="仓库根（默认本仓库）")
    parser.add_argument(
        "--scope",
        choices=("all", "active", "authority"),
        default="all",
        help="全查（默认）/ 只查活跃文档 / 只查事实源",
    )
    parser.add_argument(
        "--kind",
        action="append",
        default=None,
        help="只看某类问题（可重复）：LINK_MISSING/REF_MISSING/NUMBER_DRIFT/...",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument(
        "--fix-quiet",
        action="store_true",
        help="静默模式：只打问题行，不写任何文件（本工具永不自动改文档）",
    )
    parser.add_argument("--limit", type=int, default=200, help="文本输出最多列多少条")
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not (root / "docs").is_dir():
        parser.error(f"不是仓库根（缺 docs/）: {root}")
    report = lint(root=root, scope=args.scope, kinds=set(args.kind) if args.kind else None)
    if args.json:
        payload = {
            "schema_version": 1,
            "tool": "docs_lint",
            "root": report.root,
            "scope": args.scope,
            "facts": report.facts.as_dict(),
            "docs_scanned": report.docs_scanned,
            "counts": report.counts(),
            "blocking": len(report.blocking()),
            "total": len(report.findings),
            "exit_code": report.exit_code(),
            "findings": [f.as_dict() for f in report.findings],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_text(report, quiet=args.fix_quiet, limit=args.limit))
    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
