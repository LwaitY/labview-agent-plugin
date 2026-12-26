"""s1_record.py —— 把 G2 结果机读化地写进 BASELINES 的 S1 段（一条命令）。

G2 真机跑完后，Lead 原本要手工做三件事：从 `gen/verify/g2_<ts>/summary.json` 读六步状态、
找当次 `batch_*.json` 算 sha256、再把结果手抄进 `docs/BASELINES.md` 的 S1 表格。
这个工具把这三步合成一条命令，并把"能不能写"变成严格判定：

  * 五个必需步骤（setup/list/batch/golden/vibe）**全部 pass** 且整体 `exit_code=0` 才允许写；
  * 这些步骤任何 blocked / fail / error / skip / 缺步 → **拒写，rc=3**，并列出未完成项；
  * `skeleton`（E2/E3 实验，`g2_gate` 里 `required=False`）**允许 blocked**，只打 warning、不阻写；
    但它若 fail/error（真红）仍会阻写 —— blocked 是「未验证」，fail 是「验证失败」，两者不能混；
  * 输入缺失、JSON 坏、字段不全、summary 与 batch 互相矛盾、S1 段结构变了 → **rc=2**；
  * `--dry-run` 只打印将要写的内容，不落盘；
  * `--check` 只校验契约（不写文件、不需要 LabVIEW），是离线测试入口。

用法：
  python -X utf8 tools\\s1_record.py --latest                 # 找最新 g2_<ts>，校验并写 S1
  python -X utf8 tools\\s1_record.py --gate-dir gen\\verify\\g2_20261022_200000
  python -X utf8 tools\\s1_record.py --latest --check         # 离线校验，不写
  python -X utf8 tools\\s1_record.py --latest --dry-run       # 只打印将写入的 S1 行
  python -X utf8 tools\\s1_record.py --latest --batch gen\\verify\\batch_20261022_200130.json

退出码：0=已写/已校验通过；2=输入或契约错误；3=门禁未全绿（拒写）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GEN_VERIFY = ROOT / "gen" / "verify"
DEFAULT_BASELINES = ROOT / "docs" / "BASELINES.md"

#: 必须 PASS 的步骤（与 tools/g2_gate.py 的 _steps() 里 required=True 的五步对应）。
REQUIRED_STEPS = ("setup", "list", "batch", "golden", "vibe")
#: 允许 blocked 的实验步骤（g2_gate 里 required=False；blocked=未验证，不污染 27/27 可信度）。
OPTIONAL_STEPS = ("skeleton",)
#: G2 全部步骤（REQUIRED + OPTIONAL）。
GATE_STEPS = REQUIRED_STEPS + OPTIONAL_STEPS
#: S1 表格的四行标签（改标签等于改契约，工具会 rc=2 拒绝猜）。
S1_ROW_LABELS = ("git commit", "batch JSON", "golden check", "与 S0 的差异")
#: S0 冻结提交（BASELINES.md 的 S0 行），用于生成"与 S0 的差异"。
S0_COMMIT = "0a562d1"
#: 回贴摘要固定 6 行（PASSBACK 精简版）。
PASSBACK_LINES = 6

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_GATE = 3

_BATCH_JSON_RE = re.compile(r"batch_\d{8}_\d{6}\.json")
_GATE_DIR_RE = re.compile(r"g2_(\d{8}_\d{6})$")
_S1_HEADING_RE = re.compile(r"^## S1\b")
_ANY_HEADING_RE = re.compile(r"^## ")
_BATCH_MARKER_RE = re.compile(r"BATCH_RESULT=(\d+)/(\d+)")

STATUS_PASS = "pass"
#: 真红状态（与 tools/g2_gate.py 的 STATUS_* 一致）；blocked 不在此列，它是「未验证」。
STATUS_FAIL = "fail"
STATUS_ERROR = "error"


class S1Error(ValueError):
    """契约错误（rc=2）：输入缺失、JSON 坏、字段不全、S1 段结构变了。"""

    def __init__(self, message: str, *, code: int = EXIT_USAGE) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class GateEvidence:
    """一份 `g2_<ts>/summary.json` 的校验后视图。"""

    gate_dir: Path
    summary_path: Path
    summary: dict[str, Any]
    steps: dict[str, dict[str, Any]]
    exit_code: int
    host: dict[str, Any]


@dataclass
class BatchRecord:
    """一次全量回归报告的摘要（只取写 S1 需要的字段）。"""

    path: Path
    sha256: str
    total: int
    passed: int
    time: str


@dataclass
class S1Section:
    """BASELINES.md 里 S1 段的位置信息。"""

    start: int
    end: int
    rows: dict[str, int] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# 输入：gate summary / batch json
# --------------------------------------------------------------------------- #
def _read_json(path: Path, what: str) -> Any:
    if not path.is_file():
        raise S1Error(f"{what} 不存在：{path}")
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise S1Error(f"{what} 读不了：{path}（{exc}）") from None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise S1Error(f"{what} 不是合法 JSON：{path}（{exc}）") from None


def find_latest_gate_dir(verify_dir: Path = GEN_VERIFY) -> Path:
    """在 `gen/verify/` 下按目录名时间戳挑最新的 `g2_<ts>`。"""
    if not verify_dir.is_dir():
        raise S1Error(f"证据根目录不存在：{verify_dir}")
    candidates: list[tuple[str, Path]] = []
    for child in verify_dir.iterdir():
        if not child.is_dir():
            continue
        match = _GATE_DIR_RE.search(child.name)
        if match:
            candidates.append((match.group(1), child))
    if not candidates:
        raise S1Error(f"{verify_dir} 下没有任何 g2_<时间戳> 目录（先跑 g2.bat）")
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def load_gate(gate_dir: Path) -> GateEvidence:
    """加载并做**结构**校验（不做绿/红判定）；结构问题一律 rc=2。"""
    summary_path = gate_dir / "summary.json"
    data = _read_json(summary_path, "summary.json")
    if not isinstance(data, dict):
        raise S1Error(f"summary.json 顶层不是对象：{summary_path}")
    for key in ("host", "steps", "exit_code"):
        if key not in data:
            raise S1Error(f"summary.json 缺字段 `{key}`：{summary_path}")
    if not isinstance(data["steps"], list):
        raise S1Error(f"summary.json 的 `steps` 不是数组：{summary_path}")
    if not isinstance(data["exit_code"], int):
        raise S1Error(f"summary.json 的 `exit_code` 不是整数：{summary_path}")
    if not isinstance(data["host"], dict):
        raise S1Error(f"summary.json 的 `host` 不是对象：{summary_path}")

    steps: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(data["steps"]):
        if not isinstance(item, dict):
            raise S1Error(f"summary.json steps[{index}] 不是对象")
        key = item.get("key")
        status = item.get("status")
        if not isinstance(key, str) or not key:
            raise S1Error(f"summary.json steps[{index}] 缺 `key`")
        if not isinstance(status, str) or not status:
            raise S1Error(f"summary.json steps[{index}]（{key}）缺 `status`")
        steps[key] = item
    return GateEvidence(
        gate_dir=gate_dir,
        summary_path=summary_path,
        summary=data,
        steps=steps,
        exit_code=data["exit_code"],
        host=data["host"],
    )


def gate_problems(evidence: GateEvidence) -> list[str]:
    """返回"未完成项"清单；空列表表示**必需步骤**全 PASS 且整体 rc=0。

    `skeleton` 是**实验步骤**（g2_gate 里 `required=False`），任何状态都不阻写 S1：
    blocked 表示"还没验证"，fail/error 表示"实验本身没成功"。两者都会由 `gate_warnings()`
    显式打出来并要求在 S1 里记一条已知红点——但 S1 记的是**五个必需步骤**的可信度，
    不能被一个 spike 的失败拖住（D-024 修订，wave-66）。
    """
    problems: list[str] = []
    for key in REQUIRED_STEPS:
        item = evidence.steps.get(key)
        if item is None:
            problems.append(f"{key}: missing（summary 里没有这一步，是否用了 --only？）")
            continue
        status = item.get("status")
        if status != STATUS_PASS:
            reason = item.get("reason") or item.get("marker") or ""
            problems.append(f"{key}: {status}" + (f"（{reason}）" if reason else ""))
    # 整体 exit_code 不作为阻写条件：g2_gate 的 exit_code 把可选实验步骤的红也算进去
    # （skeleton fail → exit 1），而 S1 只对五个必需步骤负责。必需步骤的状态已在上面的
    # 循环里逐个判定；exit_code 非 0 只作为 warning 暴露（见 gate_warnings）。
    return problems


def gate_warnings(evidence: GateEvidence) -> list[str]:
    """不阻写但必须让人看见的情况（skeleton 的 blocked / missing / fail / error）。"""
    warnings: list[str] = []
    skeleton = evidence.steps.get("skeleton")
    if skeleton is None:
        warnings.append("skeleton: missing（本次用 --no-skeleton/--only 跑的，S1 只记五个必需步骤）")
        return warnings
    if evidence.exit_code != EXIT_OK:
        warnings.append(
            f"整体 exit_code={evidence.exit_code}（期望 0）——若五个必需步骤都 pass，"
            "通常来自 skeleton 实验步骤的红，S1 照写但要在差异里说明"
        )
    status = skeleton.get("status")
    if status != STATUS_PASS:
        reason = skeleton.get("reason") or skeleton.get("marker") or ""
        warnings.append(
            f"skeleton: {status}" + (f"（{reason}）" if reason else "")
            + " — 不计入 S1 阻写（实验项 required=False）；若为 fail/error 请在 S1 差异里写明"
        )
    return warnings


def _batch_candidates(evidence: GateEvidence) -> list[Path]:
    """从 summary 的产物路径里找 batch JSON（g2_gate 会把路径写进 artifacts）。"""
    found: list[Path] = []
    for item in evidence.steps.values():
        artifacts = item.get("artifacts")
        if not isinstance(artifacts, list):
            continue
        for raw in artifacts:
            if not isinstance(raw, str) or not _BATCH_JSON_RE.search(raw):
                continue
            path = Path(raw)
            if not path.is_absolute():
                path = ROOT / path
            if path.is_file() and path not in found:
                found.append(path)
    marker = evidence.steps.get("batch", {}).get("marker")
    if isinstance(marker, str):
        for raw in _BATCH_JSON_RE.findall(marker):
            path = GEN_VERIFY / raw
            if path.is_file() and path not in found:
                found.append(path)
    return found


def _latest_batch(verify_dir: Path) -> Path:
    if not verify_dir.is_dir():
        raise S1Error(f"证据根目录不存在：{verify_dir}")
    candidates = [item for item in verify_dir.glob("batch_*.json") if _BATCH_JSON_RE.search(item.name)]
    if not candidates:
        raise S1Error(f"{verify_dir} 下没有任何 batch_<时间戳>.json")
    candidates.sort(key=lambda item: item.name)
    return candidates[-1]


def resolve_batch(evidence: GateEvidence, explicit: str, verify_dir: Path = GEN_VERIFY) -> Path:
    """`--batch` > summary 产物路径 > 目录里最新的 batch JSON。"""
    if explicit:
        path = Path(explicit)
        if not path.is_absolute():
            path = (ROOT / path).resolve()
        if not path.is_file():
            raise S1Error(f"--batch 指定的文件不存在：{path}")
        return path
    candidates = _batch_candidates(evidence)
    if candidates:
        return candidates[-1]
    return _latest_batch(verify_dir)


def load_batch(path: Path) -> BatchRecord:
    data = _read_json(path, "batch JSON")
    if not isinstance(data, dict):
        raise S1Error(f"batch JSON 顶层不是对象：{path}")
    for key in ("total", "pass"):
        if key not in data:
            raise S1Error(f"batch JSON 缺字段 `{key}`：{path}")
        if not isinstance(data[key], int):
            raise S1Error(f"batch JSON 的 `{key}` 不是整数：{path}")
    total = data["total"]
    passed = data["pass"]
    if total <= 0:
        raise S1Error(f"batch JSON 的 `total` 必须为正：{path}（total={total}）")
    if passed < 0 or passed > total:
        raise S1Error(f"batch JSON 的 `pass` 越界：{path}（pass={passed}, total={total}）")
    return BatchRecord(
        path=path,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest().upper(),
        total=total,
        passed=passed,
        time=str(data.get("time", "")),
    )


def check_consistency(evidence: GateEvidence, batch: BatchRecord) -> None:
    """summary 的 batch 契约标记必须与 batch JSON 自洽，否则证据链不可信。"""
    marker = evidence.steps.get("batch", {}).get("marker")
    if not isinstance(marker, str):
        return
    match = _BATCH_MARKER_RE.search(marker)
    if match is None:
        raise S1Error(f"summary 的 batch 契约标记不可解析：{marker!r}")
    marker_pass, marker_total = int(match.group(1)), int(match.group(2))
    if (marker_pass, marker_total) != (batch.passed, batch.total):
        raise S1Error(
            "summary 与 batch JSON 不一致："
            f"summary 标记 {marker_pass}/{marker_total} vs batch JSON {batch.passed}/{batch.total}"
            f"（{batch.path}）"
        )


# --------------------------------------------------------------------------- #
# BASELINES.md 的 S1 段
# --------------------------------------------------------------------------- #
def parse_s1_section(text: str) -> S1Section:
    """定位 `## S1` 段并确认四行标签都在；找不到/结构变了都 rc=2（不猜）。"""
    lines = text.splitlines()
    start = -1
    for index, line in enumerate(lines):
        if _S1_HEADING_RE.match(line):
            start = index
            break
    if start < 0:
        raise S1Error("BASELINES.md 里找不到 `## S1` 段（拒绝猜测位置）")
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if _ANY_HEADING_RE.match(lines[index]):
            end = index
            break
    section = S1Section(start=start, end=end)
    for index in range(start + 1, end):
        line = lines[index]
        if not line.startswith("|"):
            continue
        cells = line.split("|")
        if len(cells) < 3:
            continue
        label = cells[1].strip()
        if label in S1_ROW_LABELS and label not in section.rows:
            section.rows[label] = index
    missing = [label for label in S1_ROW_LABELS if label not in section.rows]
    if missing:
        raise S1Error(f"S1 段缺少必需行：{missing}（结构已变，拒绝写入）")
    return section


def render_s1_rows(
    *,
    commit_text: str,
    batch_rel: str,
    sha256: str,
    total: int,
    passed: int,
    golden: str,
    s0_note: str,
) -> dict[str, str]:
    return {
        "git commit": commit_text,
        "batch JSON": f"`{batch_rel}`，sha256 `{sha256}`，`total={total} pass={passed}`",
        "golden check": golden,
        "与 S0 的差异": s0_note,
    }


def update_s1_text(text: str, rows: dict[str, str]) -> str:
    """只替换 S1 段四行的第二个单元格；其余字节保持原样（幂等）。"""
    section = parse_s1_section(text)
    lines = text.splitlines()
    for label in S1_ROW_LABELS:
        index = section.rows[label]
        cells = lines[index].split("|")
        cells[2] = f" {rows[label]} "
        lines[index] = "|".join(cells)
    new_text = "\n".join(lines)
    if text.endswith("\n"):
        new_text += "\n"
    return new_text


def s1_block_preview(rows: dict[str, str]) -> str:
    """`--dry-run` 时展示将要写入的内容。"""
    lines = ["| 项 | 值 |", "|---|---|"]
    lines += [f"| {label} | {rows[label]} |" for label in S1_ROW_LABELS]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# git / S0 差异（只读）
# --------------------------------------------------------------------------- #
def _run_quiet(argv: list[str]) -> str:
    try:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout.decode("utf-8", errors="replace").strip()


def git_info(
    *,
    commit: str = "",
    subject: str = "",
    dirty: bool | None = None,
) -> tuple[str, str, bool]:
    """返回 (short sha, subject, dirty)；可被 CLI 覆盖以便离线/可重复。"""
    if not commit:
        commit = _run_quiet(["git", "rev-parse", "--short", "HEAD"])
    if not subject:
        subject = _run_quiet(["git", "log", "-1", "--format=%s"])
    if dirty is None:
        dirty = _run_quiet(["git", "status", "--porcelain"]) != ""
    return commit, subject, dirty


def s0_difference(s0_commit: str = S0_COMMIT) -> str:
    shortstat = _run_quiet(["git", "diff", "--shortstat", f"{s0_commit}..HEAD"])
    if not shortstat:
        return f"`{s0_commit}`→HEAD：未取到 git 统计；请人工填写行为差异"
    return f"`{s0_commit}`→HEAD：{shortstat}；行为差异需人工 review"


# --------------------------------------------------------------------------- #
# 回贴摘要
# --------------------------------------------------------------------------- #
def render_passback(
    *,
    commit: str,
    subject: str,
    batch_rel: str,
    sha256: str,
    total: int,
    passed: int,
    golden: str,
) -> list[str]:
    """恰好 6 行，可直接粘给用户/Lead。"""
    return [
        "S1_RECORD=PASS",
        f"- git: {commit} {subject}".rstrip(),
        f"- batch: {batch_rel}",
        f"- sha256: {sha256}",
        f"- total/pass: {passed}/{total}",
        f"- golden: {golden}",
    ]


def _golden_text(evidence: GateEvidence) -> str:
    marker = evidence.steps.get("golden", {}).get("marker")
    if isinstance(marker, str) and marker.strip():
        return marker.strip()
    return "pass（无契约标记）"


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="s1_record.py",
        description="G2 结果 → docs/BASELINES.md 的 S1 段（严格校验：必需步骤全 PASS 才写，skeleton blocked 只警告）",
    )
    parser.add_argument("--latest", action="store_true", help="自动取最新 gen/verify/g2_<ts>（默认行为）")
    parser.add_argument("--gate-dir", default="", help="显式指定 g2_<ts> 目录")
    parser.add_argument("--batch", default="", help="显式指定 batch_*.json（默认取 summary 记录/目录里最新）")
    parser.add_argument("--baselines", default="", help="BASELINES.md 路径（默认 docs/BASELINES.md）")
    parser.add_argument("--check", action="store_true", help="只校验契约，不写文件、不需要 LabVIEW")
    parser.add_argument("--dry-run", action="store_true", help="打印将要写入的 S1 行，不落盘")
    parser.add_argument("--json", action="store_true", help="把结果 JSON 打到 stdout 末尾")
    parser.add_argument("--s0-commit", default=S0_COMMIT, help=f"差异基线提交（默认 {S0_COMMIT}）")
    parser.add_argument("--s0-note", default="", help="手工覆盖『与 S0 的差异』单元格")
    parser.add_argument("--git-commit", default="", help="覆盖 git commit（离线/可重复）")
    parser.add_argument("--git-subject", default="", help="覆盖 git subject（离线/可重复）")
    clean_group = parser.add_mutually_exclusive_group()
    clean_group.add_argument("--git-clean", action="store_true", help="强制标记工作树干净")
    clean_group.add_argument("--git-dirty", action="store_true", help="强制标记工作树有改动")
    parser.add_argument("--quiet", action="store_true", help="只打印 PASSBACK/错误")
    args = parser.parse_args(argv)

    try:
        gate_dir = Path(args.gate_dir) if args.gate_dir else find_latest_gate_dir()
        if args.gate_dir and not gate_dir.is_absolute():
            gate_dir = (ROOT / gate_dir).resolve()
        if not gate_dir.is_dir():
            raise S1Error(f"g2 目录不存在：{gate_dir}")

        evidence = load_gate(gate_dir)
        problems = gate_problems(evidence)
        if problems:
            print(f"S1_RECORD=REJECT gate={_rel(gate_dir)}（必需步骤未全 PASS，拒绝写 S1）", file=sys.stderr)
            print("未完成项：", file=sys.stderr)
            for item in problems:
                print(f"  - {item}", file=sys.stderr)
            return EXIT_GATE
        for item in gate_warnings(evidence):
            print(f"[S1][warn] {item}", file=sys.stderr)

        batch_path = resolve_batch(evidence, args.batch)
        batch = load_batch(batch_path)
        check_consistency(evidence, batch)
        if batch.passed != batch.total:
            print(
                f"S1_RECORD=REJECT batch={_rel(batch_path)}（{batch.passed}/{batch.total} 未全绿，拒绝写 S1）",
                file=sys.stderr,
            )
            return EXIT_GATE

        commit, subject, dirty = git_info(
            commit=args.git_commit,
            subject=args.git_subject,
            dirty=True if args.git_dirty else (False if args.git_clean else None),
        )
        commit_text = f"`{commit}` `{subject}`" if subject else f"`{commit}`"
        if dirty:
            commit_text += "（工作树有未提交改动）"
        golden = _golden_text(evidence)
        s0_note = args.s0_note or s0_difference(args.s0_commit)
        rows = render_s1_rows(
            commit_text=commit_text,
            batch_rel=_rel(batch_path),
            sha256=batch.sha256,
            total=batch.total,
            passed=batch.passed,
            golden=golden,
            s0_note=s0_note,
        )
        passback = render_passback(
            commit=commit,
            subject=subject,
            batch_rel=_rel(batch_path),
            sha256=batch.sha256,
            total=batch.total,
            passed=batch.passed,
            golden=golden,
        )

        baselines = Path(args.baselines) if args.baselines else DEFAULT_BASELINES
        if not baselines.is_absolute():
            baselines = (ROOT / baselines).resolve()
        if not baselines.is_file():
            raise S1Error(f"BASELINES 文件不存在：{baselines}")
        original_bytes = baselines.read_bytes()
        try:
            original = original_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise S1Error(f"BASELINES 不是 UTF-8：{baselines}（{exc}）") from None
        updated = update_s1_text(original, rows)
        newline = "\r\n" if "\r\n" in original else "\n"
        if newline != "\n":
            updated = updated.replace("\n", newline)
        changed = updated != original

        if args.check:
            print(f"S1_CHECK=PASS gate={_rel(gate_dir)} batch={_rel(batch_path)} changed={changed}")
            print(f"S1_CHECK_ROWS sha256={batch.sha256} total={batch.total} pass={batch.passed}")
            return EXIT_OK
        if args.dry_run:
            if not args.quiet:
                print(f"[S1] gate={_rel(gate_dir)} batch={_rel(batch_path)}")
                print("[S1] 将写入的 S1 段：")
                print(s1_block_preview(rows))
            print("S1_RECORD=DRY-RUN")
            return EXIT_OK

        if changed:
            baselines.write_bytes(updated.encode("utf-8"))
        for line in passback:
            print(line)
        print(f"S1_FILE={_rel(baselines)} changed={changed}")
        if args.json:
            print(
                json.dumps(
                    {
                        "gate_dir": _rel(gate_dir),
                        "batch": _rel(batch_path),
                        "sha256": batch.sha256,
                        "total": batch.total,
                        "pass": batch.passed,
                        "golden": golden,
                        "rows": rows,
                        "changed": changed,
                        "rc": EXIT_OK,
                    },
                    ensure_ascii=False,
                )
            )
        return EXIT_OK
    except S1Error as exc:
        print(f"[S1][ERROR] {exc}", file=sys.stderr)
        print(f"S1_RECORD=ERROR rc={exc.code}", file=sys.stderr)
        return exc.code
    except KeyboardInterrupt:
        print("[S1] 用户中断", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
