"""只 lint「入库的」Python 文件。

为什么不用 `ruff check .`：仓库里长期躺着别处会话留下的一次性探针脚本
（`gen/scripts/probe_velpos*.py` 之类，从未 `git add`），它们会把门禁染红，
而它们既不是我们的源码、也不随包发布。门禁该守的是"仓库里有的东西"。

用法：
    python -X utf8 tools/lint_tracked.py            # 跑 ruff，输出原样透传
    python -X utf8 tools/lint_tracked.py --list     # 只列文件
    python -X utf8 tools/lint_tracked.py --selftest # 自检
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def tracked_python(repo: Path = REPO) -> list[str]:
    """git 索引里的 .py（含已暂存），按仓库相对路径返回。"""
    done = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=str(repo),
        capture_output=True,
        timeout=120,
    )
    if done.returncode != 0:
        raise RuntimeError(
            "git ls-files 失败（不是 git 仓库？）：" + done.stderr.decode("utf-8", "replace")[:300]
        )
    names = [n for n in done.stdout.decode("utf-8", "replace").split("\0") if n]
    keep = []
    for name in names:
        if not (repo / name).is_file():
            continue  # 已删除但还没提交
        keep.append(name)
    return sorted(keep)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="只对入库的 .py 跑 ruff")
    ap.add_argument("--list", action="store_true", help="只打印文件清单")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    files = tracked_python()

    if args.selftest:
        ok = 0
        total = 0
        total += 1
        ok += 1 if files and all(f.endswith(".py") for f in files) else 0
        total += 1
        # 未入库的探针脚本不应出现在清单里（除非它其实已被 git 跟踪）
        untracked_probe = "gen/scripts/probe_velpos53.py"
        p = REPO / untracked_probe
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", untracked_probe],
            cwd=str(REPO),
            capture_output=True,
        ).returncode == 0
        if p.is_file() and not tracked:
            ok += 1 if untracked_probe not in files else 0
        else:  # 文件不存在或已被跟踪 → 这条检查不适用，计为通过
            ok += 1
        total += 1
        ok += 1 if any(f.startswith("tools/") for f in files) else 0
        print(f"LINT_TRACKED_SELFTEST={'PASS' if ok == total else 'FAIL'} {ok}/{total}")
        return 0 if ok == total else 1

    if args.list:
        for name in files:
            print(name)
        print(f"LINT_TRACKED_FILES={len(files)}")
        return 0

    if not files:
        print("All checks passed")
        return 0

    done = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--force-exclude", *files],
        cwd=str(REPO),
    )
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
