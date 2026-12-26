"""把 `docs/skills/**` 打成一个可跨 agent 安装的 skill 包。

产物（默认 `dist/labview-skill-pack-<ver>/`）：

    PACK.json              清单：版本、每个 skill 的文件与 sha256
    skills/<name>/...      原样拷贝的 skill（SKILL.md + references/）
    install.ps1            安装到 DSH / Claude / 自定义目录（-DryRun 可预演）
    install.sh             POSIX 等价物
    verify.py              校验完整性（结构 + 哈希），可离线跑
    README.md              给人和给 agent 的安装说明
    AGENTS.fragment.md     给不支持 skill 的 agent 的「贴进 AGENTS.md」片段
    labview-skill-pack-<ver>.zip   同目录下的压缩包

只做本地文件操作，不联网、不写用户家目录（安装是显式动作）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = PKG_ROOT / "docs" / "skills"
DEFAULT_OUT = PKG_ROOT / "dist"
PACK_NAME = "labview-skill-pack"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
REF_RE = re.compile(r"[Rr]eferences[\\/]([^\s`\"'()\[\]，。；]+\.md)")
ABS_PATH_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:\\[^\s`\"']+")

INSTALL_TARGETS = {
    "dsh": "%USERPROFILE%\\.dsh\\skills",
    "claude": "%USERPROFILE%\\.claude\\skills",
}


class PackError(Exception):
    """打包/校验失败（消息面向人，CLI 里原样打印）。"""


@dataclass
class Skill:
    name: str
    description: str
    root: Path
    files: list[Path] = field(default_factory=list)


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise PackError("%s 带 UTF-8 BOM（DSH 与多数 agent 都会把首行搞坏）" % path.name)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PackError("%s 不是 UTF-8：%s" % (path.name, exc)) from None
    # Windows 上写的 skill 多半是 CRLF，frontmatter/正则都按 LF 处理
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_frontmatter(text: str, where: str) -> tuple[dict[str, str], str]:
    """极简 YAML frontmatter：只认 `key: value` 与单引号包起来的长值。"""
    if not text.startswith("---\n"):
        raise PackError("%s 缺 frontmatter（必须首行就是 ---）" % where)
    end = text.find("\n---\n", 4)
    if end < 0:
        raise PackError("%s 的 frontmatter 没闭合" % where)
    block = text[4:end]
    body = text[end + 5:]
    meta: dict[str, str] = {}
    key = None
    for line in block.splitlines():
        if not line.strip():
            continue
        if line[0] in " \t" and key:                    # 续行
            meta[key] += " " + line.strip()
            continue
        if ":" not in line:
            raise PackError("%s 的 frontmatter 行看不懂：%r" % (where, line))
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        meta[key] = val
    return meta, body


def load_skill(root: Path) -> Skill:
    skill_md = root / "SKILL.md"
    if not skill_md.is_file():
        raise PackError("%s 缺 SKILL.md" % root.name)
    meta, body = parse_frontmatter(_read_text(skill_md), str(skill_md))
    name = meta.get("name", "")
    desc = meta.get("description", "")
    if not name or not desc:
        raise PackError("%s 的 frontmatter 必须同时有 name 与 description" % root.name)
    if name != root.name:
        raise PackError("%s 的 name=%r 与目录名不一致（加载器按目录找，按 name 登记）"
                        % (root.name, name))
    if not NAME_RE.match(name):
        raise PackError("%s 的 name 只能用 a-z 0-9 与连字符" % root.name)
    if len(desc) > 1200:
        raise PackError("%s 的 description 太长（%d 字符；清单里每个 skill 都常驻上下文）"
                        % (name, len(desc)))
    # 引用的 references 必须真的存在，否则 agent 照着读会扑空
    for ref in sorted(set(REF_RE.findall(body))):
        if not (root / "references" / ref).is_file():
            raise PackError("%s 正文引用了 references/%s，但文件不存在" % (name, ref))
    files = sorted(p for p in root.rglob("*") if p.is_file())
    return Skill(name=name, description=desc, root=root, files=files)


def validate_src(src: Path) -> list[Skill]:
    if not src.is_dir():
        raise PackError("源目录不存在：%s" % src)
    skills = [load_skill(d) for d in sorted(src.iterdir()) if d.is_dir()]
    if not skills:
        raise PackError("%s 里没有 skill 目录" % src)
    seen: dict[str, Path] = {}
    for s in skills:
        if s.name in seen:
            raise PackError("skill 重名：%s（%s 与 %s）" % (s.name, seen[s.name], s.root))
        seen[s.name] = s.root
    return skills


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _scan_abs_paths(skill: Skill) -> dict[str, list[str]]:
    """把绝对路径分三桶：repo 内（换机器会失效）、系统路径（可接受）、其它。"""
    buckets: dict[str, list[str]] = {"repo": [], "system": [], "other": []}
    repo = str(PKG_ROOT).lower()
    for f in skill.files:
        if f.suffix.lower() not in {".md", ".ps1", ".py", ".sh"}:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        rel = f.relative_to(skill.root).as_posix()
        for hit in sorted(set(ABS_PATH_RE.findall(text))):
            low = hit.lower()
            bucket = ("repo" if low.startswith(repo)
                      else "system" if low.startswith(("c:\\windows", "c:\\program"))
                      else "other")
            buckets[bucket].append("%s: %s" % (rel, hit))
    return buckets


def _repo_path_patterns() -> list[tuple[re.Pattern[str], str]]:
    """`<本机仓库根>` 的匹配规则 → 统一替换成 `<repo>`。

    先换「根 + 分隔符」（保留原分隔符），再换裸根（`cd /d D:\\repo` 这种，后面跟空格/引号）。
    """
    root = str(PKG_ROOT)
    pairs: list[tuple[re.Pattern[str], str]] = []
    for raw, sep in ((root.replace("/", "\\"), "\\"), (root.replace("\\", "/"), "/")):
        pairs.append((re.compile(re.escape(raw) + re.escape(sep), re.IGNORECASE),
                      "<repo>" + sep))
    for raw in {root.replace("/", "\\"), root.replace("\\", "/")}:
        pairs.append((re.compile(re.escape(raw) + r"(?![\\/A-Za-z0-9_.\-])", re.IGNORECASE),
                      "<repo>"))
    return pairs


def fix_paths(src: Path = DEFAULT_SRC, dry_run: bool = True) -> dict:
    """把 skill 文档里写死的本机仓库绝对路径改成 `<repo>/...` 约定形式。

    `dry_run=True` 只统计不动文件。返回 {"files": {相对路径: 替换次数}, "total": n}
    """
    skills = validate_src(src)
    pats = _repo_path_patterns()
    files: dict[str, int] = {}
    total = 0
    for s in skills:
        for f in s.files:
            if f.suffix.lower() not in {".md", ".ps1", ".py", ".sh"}:
                continue
            text = f.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
            new = text
            for pat, repl in pats:
                new, n = pat.subn(lambda m, r=repl: r, new)  # 用函数替换，避免 <repo>\ 里的反斜杠被当转义
                total += n
            if new == text:
                continue
            files["%s/%s" % (s.name, f.relative_to(s.root).as_posix())] = sum(
                len(pat.findall(text)) for pat, _ in pats)
            if not dry_run:
                f.write_text(new, encoding="utf-8", newline="")
    return {"dry_run": dry_run, "files": files, "total": total}


def build_pack(src: Path = DEFAULT_SRC, out_root: Path = DEFAULT_OUT,
               version: str | None = None, make_zip: bool = True) -> dict:
    skills = validate_src(src)
    version = version or datetime.now().strftime("%Y.%m.%d")
    if not re.match(r"^[0-9][0-9A-Za-z.\-]*$", version):
        raise PackError("版本号只能用数字/字母/点/连字符：%r" % version)
    pack_dir = out_root / ("%s-v%s" % (PACK_NAME, version))
    if pack_dir.exists():
        shutil.rmtree(pack_dir)
    (pack_dir / "skills").mkdir(parents=True)

    entries = []
    for s in skills:
        dest = pack_dir / "skills" / s.name
        shutil.copytree(s.root, dest)
        entries.append({
            "name": s.name,
            "description": s.description,
            "files": [
                {"path": p.relative_to(s.root).as_posix(),
                 "bytes": p.stat().st_size,
                 "sha256": _sha256(p)}
                for p in s.files
            ],
        })

    manifest = {
        "name": PACK_NAME,
        "version": version,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),  # noqa: UP017
        "source": str(src),
        "layout": "skills/<name>/SKILL.md（与 DSH、Claude Code、Codex skills 目录同构）",
        "skills": entries,
        "totals": {
            "skills": len(entries),
            "files": sum(len(e["files"]) for e in entries),
            "bytes": sum(f["bytes"] for e in entries for f in e["files"]),
        },
        "install": {
            "dsh": "%USERPROFILE%\\.dsh\\skills",
            "claude": "%USERPROFILE%\\.claude\\skills",
            "other": "任何以 skills/<name>/SKILL.md 为约定的 agent 目录",
        },
        "path_convention": {
            "repo_root": str(PKG_ROOT),
            "note": "技能正文里的 %s 指仓库根；换机器/换目录时整体替换成你的仓库路径"
                    % PKG_ROOT,
        },
        "verify": "python verify.py --pack .",
    }
    (pack_dir / "PACK.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # .ps1 必须是 UTF-8 **with BOM**：Windows PowerShell 5.1 没有 BOM 会按 ANSI 读，中文直接乱码报语法错
    (pack_dir / "install.ps1").write_text(_INSTALL_PS1, encoding="utf-8-sig")
    (pack_dir / "install.sh").write_text(_INSTALL_SH, encoding="utf-8")
    (pack_dir / "verify.py").write_text(_VERIFY_PY, encoding="utf-8")
    (pack_dir / "README.md").write_text(_readme(manifest), encoding="utf-8")
    (pack_dir / "AGENTS.fragment.md").write_text(_agents_fragment(manifest), encoding="utf-8")

    warnings = []
    for s in skills:
        b = _scan_abs_paths(s)
        counts = {k: len(v) for k, v in b.items() if v}
        if counts:
            warnings.append({"skill": s.name, "counts": counts,
                             "repo_samples": b["repo"][:3]})

    zpath = None
    if make_zip:
        zpath = out_root / (pack_dir.name + ".zip")
        if zpath.exists():
            zpath.unlink()
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(pack_dir.rglob("*")):
                if p.is_file():
                    z.write(p, (Path(pack_dir.name) / p.relative_to(pack_dir)).as_posix())
    return {"pack_dir": str(pack_dir), "zip": str(zpath) if zpath else None,
            "manifest": manifest, "warnings": warnings}


def install(pack_dir: Path, target: Path, force: bool = False,
            dry_run: bool = False, backup: bool = True) -> dict:
    """把包里的 skills 装到 target（= `.../skills` 目录）。返回每项结果。

    已存在时：默认跳过；`force` 时先把旧的移到 `<name>.bak-<时间戳>`（`backup=False` 才直接删）。
    """
    pack_dir = Path(pack_dir)
    manifest_path = pack_dir / "PACK.json"
    if not manifest_path.is_file():
        raise PackError("%s 不是 skill 包（缺 PACK.json）" % pack_dir)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    target = Path(target)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    results = []
    for entry in manifest["skills"]:
        name = entry["name"]
        src = pack_dir / "skills" / name
        dest = target / name
        if not src.is_dir():
            results.append({"name": name, "status": "missing-src"})
            continue
        if dest.exists() and not force:
            results.append({"name": name, "status": "exists（加 --force 覆盖）"})
            continue
        if dry_run:
            results.append({"name": name, "status": "would-install", "dest": str(dest)})
            continue
        target.mkdir(parents=True, exist_ok=True)
        backed = None
        if dest.exists():
            if backup:
                bak = dest.with_name("%s.bak-%s" % (name, stamp))
                n = 1
                while bak.exists():
                    bak = dest.with_name("%s.bak-%s-%d" % (name, stamp, n))
                    n += 1
                dest.rename(bak)
                backed = str(bak)
            else:
                shutil.rmtree(dest)
        shutil.copytree(src, dest)
        meta, _ = parse_frontmatter(_read_text(dest / "SKILL.md"), str(dest / "SKILL.md"))
        ok = meta.get("name") == name
        status = "installed" if ok else "installed-but-name-bad"
        if backed:
            status = "backed-up + " + status
        results.append({"name": name, "status": status, "dest": str(dest),
                        "backup": backed})
    return {"target": str(target), "results": results}


def verify(pack_dir: Path) -> dict:
    """校验：结构齐全 + 每个文件哈希与 PACK.json 一致。"""
    pack_dir = Path(pack_dir)
    problems: list[str] = []
    manifest_path = pack_dir / "PACK.json"
    if not manifest_path.is_file():
        return {"ok": False, "problems": ["缺 PACK.json"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest["skills"]:
        base = pack_dir / "skills" / entry["name"]
        if not base.is_dir():
            problems.append("缺目录 skills/%s" % entry["name"])
            continue
        for f in entry["files"]:
            p = base / f["path"]
            if not p.is_file():
                problems.append("缺文件 skills/%s/%s" % (entry["name"], f["path"]))
            elif _sha256(p) != f["sha256"]:
                problems.append("哈希不符 skills/%s/%s" % (entry["name"], f["path"]))
    return {"ok": not problems, "problems": problems,
            "skills": len(manifest["skills"]),
            "files": manifest["totals"]["files"]}


def _readme(manifest: dict) -> str:
    rows = "\n".join("| `%s` | %s |" % (e["name"], e["description"].split("；")[0][:80])
                     for e in manifest["skills"])
    return """# {name} v{version}

一个可跨 agent 安装的 LabVIEW skill 包：`skills/<name>/SKILL.md` + `references/`，纯 Markdown，
不含可执行安装器，不联网。

| skill | 一句话 |
|---|---|
{rows}

## 装到哪

| 目标 | 目录 | 命令 |
|---|---|---|
| DeepSeek Harness（任意 profile） | `%USERPROFILE%\\.dsh\\skills` | `pwsh -File install.ps1 -Target dsh` |
| Claude Code | `%USERPROFILE%\\.claude\\skills` | `pwsh -File install.ps1 -Target claude` |
| 别的 agent | 它自己的 skills 目录 | `pwsh -File install.ps1 -Target custom -Path <dir>` |
| 只想看看 | —— | `pwsh -File install.ps1 -Target dsh -DryRun` |

POSIX：`./install.sh ~/.dsh/skills`。已存在时默认**不覆盖**；要覆盖加 `-Force`，
旧版会被移到 `<name>.bak-<时间戳>`（`-NoBackup` 才直接删）。

> `install.ps1` 是 UTF-8 **with BOM**（Windows PowerShell 5.1 必需）；`.md`/`.py` 都是无 BOM 的 UTF-8。
> 若你的 python 处在受限沙箱里（往家目录写会 `WinError 5`），用 `install.ps1` 或 `install.sh` 装，别用 `--install`。

## 路径约定（换机器必读）

技能正文里的绝对路径（如 `D:\\labviewAI\\...`）是**作者机器**的仓库路径。装到别的机器或别的目录时，
把 `{repo_root}` 整体替换成你的仓库根即可；`C:\\Windows\\...` 这类系统路径不用改。

## 装完自检

```powershell
python verify.py --pack .       # 结构 + 哈希，离线
```

DSH 里换个会话，`skill` 工具的目录里应该出现上面的 name；Claude Code 里 `/skills` 能看到。
不支持 skill 的 agent：把 `AGENTS.fragment.md` 贴进它的 `AGENTS.md`。

## 版本与再打包

包由 `tools\\pack_skills.py` 从 `docs\\skills\\**` 生成；改 skill 就重跑：

```powershell
python tools\\pack_skills.py --version 1.1.0
```
""" .format(name=manifest["name"], version=manifest["version"], rows=rows,
           repo_root=manifest["path_convention"]["repo_root"])


def _agents_fragment(manifest: dict) -> str:
    lines = [
        "## LabVIEW 相关技能（读完再动手）",
        "",
        "本仓库有一组已验证的 LabVIEW 技能，放在 `skills/<name>/SKILL.md`：",
        "",
    ]
    for e in manifest["skills"]:
        first = e["description"].split("；")[0]
        lines.append("- `skills/%s/SKILL.md` — %s" % (e["name"], first))
    lines += [
        "",
        "规则：",
        "1. 命中某个技能的触发词，**先读那个 SKILL.md**，再按里面的 `references/` 取细节；不要凭记忆答。",
        "2. 技能里标了「红线」的，一律不要越过（都是踩过的坑）。",
        "3. 需要数值结论时，用技能里给的工具跑一遍，别推断。",
        "",
    ]
    return "\n".join(lines)


_INSTALL_PS1 = r"""<#
.SYNOPSIS
  把 skill 包安装到某个 agent 的 skills 目录。
.EXAMPLE
  pwsh -File install.ps1 -Target dsh
.EXAMPLE
  pwsh -File install.ps1 -Target custom -Path D:\agent\skills -Force
#>
param(
  [ValidateSet('dsh','claude','custom')][string]$Target = 'dsh',
  [string]$Path,
  [switch]$Force,
  [switch]$NoBackup,
  [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$manifest = Get-Content (Join-Path $here 'PACK.json') -Raw -Encoding utf8 | ConvertFrom-Json

switch ($Target) {
  'dsh'    { $dest = Join-Path $env:USERPROFILE '.dsh\skills' }
  'claude' { $dest = Join-Path $env:USERPROFILE '.claude\skills' }
  default  {
    if (-not $Path) { throw '-Target custom 需要 -Path <skills 目录>' }
    $dest = $Path
  }
}

Write-Host ("包 {0} v{1} → {2}" -f $manifest.name, $manifest.version, $dest)
if (-not $DryRun) { New-Item -ItemType Directory -Force -Path $dest | Out-Null }

$fail = 0
foreach ($s in $manifest.skills) {
  $src = Join-Path $here ('skills\' + $s.name)
  $to  = Join-Path $dest $s.name
  if (-not (Test-Path $src)) { Write-Host ("  ! {0} 包内缺失" -f $s.name); $fail++; continue }
  if ((Test-Path $to) -and -not $Force) { Write-Host ("  = {0} 已存在（-Force 覆盖）" -f $s.name); continue }
  if ($DryRun) { Write-Host ("  ~ 将安装 {0} -> {1}" -f $s.name, $to); continue }
  if (Test-Path $to) {
    if ($NoBackup) { Remove-Item $to -Recurse -Force }
    else {
      $bak = "$to.bak-" + (Get-Date -Format 'yyyyMMdd-HHmmss')
      Move-Item $to $bak
      Write-Host ("  ~ 旧版备份到 {0}" -f $bak)
    }
  }
  Copy-Item $src $to -Recurse
  $head = Get-Content (Join-Path $to 'SKILL.md') -TotalCount 3 -Encoding utf8
  if ($head -notcontains ('name: ' + $s.name)) {
    Write-Host ("  ! {0} 装完 frontmatter name 不符" -f $s.name); $fail++
  } else {
    Write-Host ("  + {0}" -f $s.name)
  }
}
if ($fail -gt 0) { Write-Host ("有 {0} 项失败" -f $fail); exit 1 }
Write-Host '完成。DSH 里换个会话即可看到这些 skill；Claude Code 里 /skills 可见。'
"""

_INSTALL_SH = """#!/usr/bin/env sh
# 用法: ./install.sh [目标 skills 目录] [--force]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
dest=${1:-$HOME/.dsh/skills}
force=${2:-}
mkdir -p "$dest"
for d in "$here"/skills/*/; do
  name=$(basename "$d")
  if [ -e "$dest/$name" ] && [ "$force" != "--force" ]; then
    echo "  = $name 已存在（加 --force 覆盖）"; continue
  fi
  rm -rf "$dest/$name"
  cp -R "$d" "$dest/$name"
  echo "  + $name"
done
echo "完成：$dest"
"""

_VERIFY_PY = '''"""校验 skill 包：结构齐全 + 每个文件哈希与 PACK.json 一致（离线）。"""
import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(pack: Path) -> dict:
    manifest_path = pack / "PACK.json"
    if not manifest_path.is_file():
        return {"ok": False, "problems": ["缺 PACK.json"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = []
    for entry in manifest["skills"]:
        base = pack / "skills" / entry["name"]
        if not base.is_dir():
            problems.append("缺目录 skills/%s" % entry["name"])
            continue
        for f in entry["files"]:
            p = base / f["path"]
            if not p.is_file():
                problems.append("缺文件 skills/%s/%s" % (entry["name"], f["path"]))
            elif sha256(p) != f["sha256"]:
                problems.append("哈希不符 skills/%s/%s" % (entry["name"], f["path"]))
    return {"ok": not problems, "problems": problems,
            "skills": len(manifest["skills"]), "files": manifest["totals"]["files"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="校验 skill 包完整性")
    ap.add_argument("--pack", default=".", help="包目录（含 PACK.json）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = verify(Path(a.pack).resolve())
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    elif res["ok"]:
        print("OK  %d 个 skill / %d 个文件，哈希全部一致" % (res["skills"], res["files"]))
    else:
        print("FAIL")
        for p in res["problems"]:
            print("  - " + p)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="把 docs/skills 打成跨 agent 的 skill 包")
    ap.add_argument("--src", default=str(DEFAULT_SRC))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--version", default=None)
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--check-only", action="store_true", help="只校验源，不产出")
    ap.add_argument("--install", metavar="TARGET_DIR", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-backup", action="store_true", help="覆盖旧 skill 时不保留 .bak")
    ap.add_argument("--fix-paths", action="store_true",
                    help="把文档里写死的本机仓库绝对路径改成 <repo>/（默认试运行）")
    ap.add_argument("--apply", action="store_true", help="配合 --fix-paths：真的写回文件")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.fix_paths:
            res = fix_paths(Path(a.src), dry_run=not a.apply)
            if a.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                head = "将改写" if res["dry_run"] else "已改写"
                print("%s %d 个文件 / %d 处" % (head, len(res["files"]), res["total"]))
                for k, v in res["files"].items():
                    print("  %-46s %d 处" % (k, v))
                if res["dry_run"] and res["total"]:
                    print("  确认无误后加 --apply 落盘")
            return 0
        if a.check_only:
            skills = validate_src(Path(a.src))
            info = {"ok": True, "skills": [s.name for s in skills],
                    "files": sum(len(s.files) for s in skills)}
            print(json.dumps(info, ensure_ascii=False) if a.json
                  else "OK  %d 个 skill：%s" % (len(skills), ", ".join(s.name for s in skills)))
            return 0
        res = build_pack(Path(a.src), Path(a.out), a.version, make_zip=not a.no_zip)
        if a.install:
            inst = install(Path(res["pack_dir"]), Path(a.install),
                           force=a.force, backup=not a.no_backup)
            res["install"] = inst
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            m = res["manifest"]
            print("包：%s" % res["pack_dir"])
            print("  skill %d / 文件 %d / %.1f KB"
                  % (m["totals"]["skills"], m["totals"]["files"], m["totals"]["bytes"] / 1024))
            for e in m["skills"]:
                print("  + %-28s %2d 文件" % (e["name"], len(e["files"])))
            if res["zip"]:
                print("  zip：%s" % res["zip"])
            print("  路径约定：正文里的 %s 指仓库根（换机器整体替换）"
                  % m["path_convention"]["repo_root"])
            for w in res["warnings"]:
                parts = " / ".join("%s %d 处" % (k, v) for k, v in w["counts"].items())
                print("  ! %-24s %s" % (w["skill"], parts))
                for s in w["repo_samples"]:
                    print("      e.g. " + s)
            if a.install:
                for r in res["install"]["results"]:
                    print("  -> %-28s %s" % (r["name"], r["status"]))
        return 0
    except PackError as exc:
        print("FAIL  %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
