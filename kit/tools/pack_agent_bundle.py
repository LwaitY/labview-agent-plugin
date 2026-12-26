#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「技能 + 真机插件 + 安装器」打成一个自解释文件夹，交给任意 agent 自己装。

产物（`dist/agent-bundle-labview-v<ver>/` + `.zip`）：

    START_HERE.md        收件 agent 的第一份说明书（3 条命令 + 验收 + 回滚）
    AGENT_TASK.json      机器可读的步骤表（id / cmd / expect）
    MANIFEST.json        版本、组件清单、每个文件的 sha256
    install_all.py       跨平台安装器（只依赖标准库 + 同目录 lib/pack_skills.py）
    install_all.ps1      Windows 一键（推荐：pwsh 能写 ~/.dsh/skills，python 子进程不一定能）
    install_all.sh       bash 一键（Linux/macOS）
    verify_all.py        装完自检（哈希 + frontmatter + 插件文件 + 可选 LabVIEW 探活）
    lib/pack_skills.py   技能包的安装/校验实现（从 tools/ 原样复制，构建期取一份真相）
    skills/              6 个 skill 的原文
    PACK.json            技能清单与哈希（由 pack_skills.build_pack 生成）
    plugin/              真机插件（zip + tgz）

用法：
    python tools/pack_agent_bundle.py                     # 构建到 dist/
    python tools/pack_agent_bundle.py --version 1.0.1 --no-zip
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import pack_skills  # noqa: E402

BUNDLE_NAME = "agent-bundle-labview"
DEFAULT_VERSION = "1.0.0"
DEFAULT_SKILLS = REPO / "docs" / "skills"
DEFAULT_OUT = REPO / "dist"
DEFAULT_PLUGIN_ZIP = REPO / "dist" / "dsh-plugin-labview-core-0.1.0.zip"
DEFAULT_PLUGIN_TGZ = REPO / "dist" / "dsh-plugin-labview-core-0.1.0.tgz"

START_HERE = """# 给你的任务：装一个 LabVIEW 技能包（self-install）

你收到的是一个**自解释**文件夹：里面有 6 个 skill、1 个真机插件、以及安装器。
你的目标是在**本机**把它们装好并自检通过，不需要联网、不需要问我任何问题。

## 三步

```powershell
# 1) 看一眼有什么（不写任何文件）
python install_all.py --dry-run

# 2) 真装（Windows 首选 PowerShell 版，见下面的说明）
powershell -ExecutionPolicy Bypass -File install_all.ps1

# 3) 自检
python verify_all.py --strict
```

Linux / macOS：

```bash
python3 install_all.py --dry-run
bash install_all.sh
python3 verify_all.py --strict
```

## 为什么 Windows 上优先用 .ps1

Python 子进程在部分受限环境下**写不进** `%USERPROFILE%\\.dsh\\skills`（会抛
`PermissionError: [Errno 13]`），但 shell 自己能写。所以：

1. 先跑 `install_all.ps1`（它负责真正落盘）；
2. 只有 .ps1 不可用时，才退回 `python install_all.py`；后者会明确告诉你哪些项需要手工复制。

## 验收标准（四条全绿才算完）

| # | 命令 | 期望 |
|---|---|---|
| 1 | `python verify_all.py --strict` | `VERIFY_ALL=OK` 且退出码 0 |
| 2 | 列出 `%USERPROFILE%\\.dsh\\skills`（或 `--skills-root` 指定的目录） | 6 个目录：`labview-vi-heap` `labview-verify` `labview-template-extract` `labview-nl-orchestrate` `labview-interop` `labview-vi-read-modify` |
| 3 | 每个目录里有 `SKILL.md`，首行是 `---`、含 `name:` 与 `description:` | 有 |
| 4 | 若装了插件：`python plugin/<unit>/lib/lvcore.py probe`（LabVIEW 在场时） | `PROBE_OK ok=True VERSION=...` |

## 失败怎么办

- **写不进 skills 目录** → 用 `install_all.ps1`；或手工把 `skills\\*` 复制到目标目录（`START_HERE.md`
  末尾的 `MANUAL_COPY` 一行命令就是干这个的）。
- **`node` 不在 PATH** → 只影响插件自检，不影响 skill；记一笔继续。
- **LabVIEW 没装** → 插件装不上没关系，`lvcore.py probe` 会报 `PROBE_ERR`；skill 仍然可用。
- **装完新工具没出现** → 插件是会话级工具表：**重启 DSH 并开新会话**。

## 装完你要回答我什么

一段话即可：装到哪个 `skills` 目录、6 个 skill 是否 hash 一致、插件是否装上、
`verify_all.py --strict` 的退出码、以及（如果 LabVIEW 在）`PROBE_OK` 的版本号。

## 回滚

`install_all.*` 覆盖前会把旧目录改名为 `<name>.bak-<时间戳>`；插件会备份 `package.json` 为
`package.json.bak-<时间戳>`。要还原就把 `.bak-*` 改回原名。

---

## MANUAL_COPY

PowerShell（目标默认 `$env:USERPROFILE\\.dsh\\skills`）：

```powershell
$dst = "$env:USERPROFILE\\.dsh\\skills"; New-Item -ItemType Directory -Force -Path $dst | Out-Null
Copy-Item -Recurse -Force .\\skills\\* $dst
```

bash：

```bash
dst="$HOME/.dsh/skills"; mkdir -p "$dst"; cp -R ./skills/* "$dst"/
```
"""

INSTALL_ALL_PY = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键安装：skills -> <skills-root>，插件 -> <profile>/node_modules + package.json。

只用标准库。所有动作都可以 --dry-run 预演。退出码：0 成功 / 1 失败 / 2 部分需要手工。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))

try:  # 控制台编码：Windows 默认 cp936，中文经 bash/重定向会花
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

try:
    import pack_skills
except Exception as exc:  # noqa: BLE001
    print("INSTALL_ERR 找不到 lib/pack_skills.py：%s" % exc)
    raise SystemExit(1)

PLUGIN_DIR_NAME = "dsh-plugin-labview-core"


def default_skills_root() -> Path:
    env = os.environ.get("DSH_SKILLS_DIR") or os.environ.get("LVCORE_SKILLS_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".dsh" / "skills"


def find_profiles() -> list[Path]:
    base = Path.home() / ".dsh" / "profiles"
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if (p / "package.json").is_file())


def install_skills(root: Path, force: bool, dry_run: bool) -> dict:
    return pack_skills.install(HERE, root, force=force, dry_run=dry_run, backup=True)


def unpack_plugin(target: Path, dry_run: bool) -> dict:
    zip_path = HERE / "plugin" / ("%s-0.1.0.zip" % PLUGIN_DIR_NAME)
    if not zip_path.is_file():
        return {"ok": False, "reason": "缺 plugin/%s" % zip_path.name}
    if dry_run:
        return {"ok": True, "dry_run": True, "zip": str(zip_path), "target": str(target)}
    if target.exists():
        bak = target.with_name(target.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        target.rename(bak)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(target.parent)
    inner = target.parent / PLUGIN_DIR_NAME
    if inner != target and inner.is_dir():
        inner.rename(target)
    return {"ok": target.is_dir(), "target": str(target)}


def wire_profile(profile: Path, plugin_target: Path, dry_run: bool) -> dict:
    pkg = profile / "package.json"
    if not pkg.is_file():
        return {"ok": False, "reason": "缺 %s" % pkg}
    spec = "file:%s" % plugin_target.as_posix()
    text = pkg.read_text(encoding="utf-8-sig")
    data = json.loads(text)
    deps = data.setdefault("dependencies", {})
    if deps.get(PLUGIN_DIR_NAME) == spec:
        return {"ok": True, "unchanged": True, "profile": str(profile)}
    if dry_run:
        return {"ok": True, "dry_run": True, "would_set": spec, "profile": str(profile)}
    bak = pkg.with_name("package.json.bak-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(pkg, bak)
    deps[PLUGIN_DIR_NAME] = spec
    pkg.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "set": spec, "backup": str(bak), "profile": str(profile)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="装 LabVIEW skill 包 + 真机插件")
    ap.add_argument("--skills-root", default=None, help="默认 ~/.dsh/skills")
    ap.add_argument("--profile", default=None, help="默认自动找 ~/.dsh/profiles/*/package.json")
    ap.add_argument("--no-plugin", action="store_true", help="只装 skill")
    ap.add_argument("--plugin-only", action="store_true", help="只装插件（skill 已由 shell 装好）")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的 skill（旧的备份为 .bak-*）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.skills_root).expanduser() if args.skills_root else default_skills_root()
    report: dict = {"ok": True, "skills_root": str(root), "dry_run": args.dry_run}

    if args.plugin_only:
        report["skills"] = {"skipped": "plugin-only"}
    else:
        try:
            report["skills"] = install_skills(root, args.force, args.dry_run)
        except Exception as exc:  # noqa: BLE001
            report["ok"] = False
            report["skills"] = {"error": str(exc)}
            print("SKILLS_ERR %s" % exc)
            print("HINT 换成 shell 版：powershell -ExecutionPolicy Bypass -File install_all.ps1")
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=1))
            return 2

    if not args.no_plugin:
        profiles = [Path(args.profile).expanduser()] if args.profile else find_profiles()
        if not profiles:
            report["plugin"] = {"ok": False, "reason": "没找到 ~/.dsh/profiles/*/package.json"}
        else:
            target = profiles[0] / "node_modules" / PLUGIN_DIR_NAME
            report["plugin"] = unpack_plugin(target, args.dry_run)
            report["profile"] = wire_profile(profiles[0], target, args.dry_run)

    bad = [k for k in ("skills", "plugin") if isinstance(report.get(k), dict)
           and report[k].get("ok") is False]
    report["ok"] = not bad and report["ok"]

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for row in report.get("skills", {}).get("results", []):
            print("  skill %-26s %s" % (row["name"], row["status"]))
        if "plugin" in report:
            print("  plugin: %s" % json.dumps(report["plugin"], ensure_ascii=False))
        print("INSTALL=%s%s" % ("OK" if report["ok"] else "NEEDS-ATTENTION",
                                "（dry-run）" if args.dry_run else ""))
        print("NEXT 重启 DSH 并开新会话；然后 python verify_all.py --strict")
    if bad:
        print("HINT Windows 上若 skills 写不进去，改用 install_all.ps1")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

VERIFY_ALL = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""装完自检：skill 哈希 + frontmatter + 插件文件（可选 LabVIEW 探活）。

退出码 0 = 全绿；1 = 有问题；--strict 时任何 WARN 也算失败。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))

import pack_skills  # noqa: E402

try:  # 控制台编码：Windows 默认 cp936，中文经 bash/重定向会花
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PLUGIN_DIR_NAME = "dsh-plugin-labview-core"


def default_skills_root() -> Path:
    env = os.environ.get("DSH_SKILLS_DIR") or os.environ.get("LVCORE_SKILLS_DIR")
    return Path(env).expanduser() if env else Path.home() / ".dsh" / "skills"


def check_installed_skills(root: Path) -> dict:
    manifest = json.loads((HERE / "PACK.json").read_text(encoding="utf-8"))
    problems, warns, names = [], [], []
    for entry in manifest["skills"]:
        name = entry["name"]
        base = root / name
        names.append(name)
        if not base.is_dir():
            problems.append("缺目录 %s" % base)
            continue
        for f in entry["files"]:
            p = base / f["path"]
            if not p.is_file():
                problems.append("缺文件 %s" % p)
            elif pack_skills._sha256(p) != f["sha256"]:
                problems.append("哈希不符 %s" % p)
        skill_md = base / "SKILL.md"
        if not skill_md.is_file():
            problems.append("缺 SKILL.md：%s" % base)
        else:
            meta, _ = pack_skills.parse_frontmatter(
                pack_skills._read_text(skill_md), str(skill_md))
            if meta.get("name") != name:
                problems.append("frontmatter name 不符：%s（%r）" % (skill_md, meta.get("name")))
            if not meta.get("description"):
                problems.append("frontmatter 缺 description：%s" % skill_md)
    return {"root": str(root), "skills": names, "problems": problems, "warns": warns}


def check_plugin(profile: Path | None) -> dict:
    if profile is None:
        return {"ok": False, "reason": "no-profile", "warns": ["没找到 profile，跳过插件检查"]}
    target = profile / "node_modules" / PLUGIN_DIR_NAME
    checks = {
        "index.js": target / "index.js",
        "package.json": target / "package.json",
        "lib/lvcore.py": target / "lib" / "lvcore.py",
        "cordis.patch.yml": target / "cordis.patch.yml",
    }
    missing = [k for k, p in checks.items() if not p.is_file()]
    wired = False
    pkg = profile / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8-sig"))
            wired = PLUGIN_DIR_NAME in (data.get("dependencies") or {})
        except Exception:  # noqa: BLE001
            wired = False
    return {"ok": not missing and wired, "target": str(target),
            "missing": missing, "wired": wired,
            "warns": [] if wired else ["profile 的 package.json 里还没有这个依赖"]}


def probe_labview(profile: Path | None) -> dict:
    if profile is None:
        return {"ok": False, "skipped": "no-profile"}
    lvcore = profile / "node_modules" / PLUGIN_DIR_NAME / "lib" / "lvcore.py"
    if not lvcore.is_file():
        return {"ok": False, "skipped": "plugin-missing"}
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", str(lvcore), "probe"],
                           capture_output=True, text=True, timeout=90)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    out = (r.stdout or "").strip()
    return {"ok": r.returncode == 0 and "PROBE_OK" in out, "out": out[:200],
            "rc": r.returncode}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="校验安装结果")
    ap.add_argument("--skills-root", default=None)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--no-labview", action="store_true")
    ap.add_argument("--no-plugin", action="store_true", help="只校验 skill（没装插件时用）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.skills_root).expanduser() if args.skills_root else default_skills_root()
    if args.profile:
        profile = Path(args.profile).expanduser()
    else:
        base = Path.home() / ".dsh" / "profiles"
        cands = sorted(p for p in base.iterdir() if (p / "package.json").is_file()) if base.is_dir() else []
        profile = cands[0] if cands else None

    skills = check_installed_skills(root)
    if args.no_plugin:
        plugin = {"ok": True, "skipped": "no-plugin", "warns": []}
    else:
        plugin = check_plugin(profile)
    lv = {"ok": None, "skipped": "disabled"} if (args.no_labview or args.no_plugin) \
        else probe_labview(profile)

    report = {"ok": not skills["problems"] and plugin["ok"],
              "skills": skills, "plugin": plugin, "labview": lv}
    if args.strict:
        report["ok"] = report["ok"] and not skills["warns"] and not plugin["warns"]

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("skills-root: %s（%d 个）" % (skills["root"], len(skills["skills"])))
        for p in skills["problems"]:
            print("  PROBLEM %s" % p)
        for w in skills["warns"]:
            print("  WARN    %s" % w)
        print("plugin: %s" % json.dumps({k: v for k, v in plugin.items() if k != "warns"},
                                        ensure_ascii=False))
        for w in plugin["warns"]:
            print("  WARN    %s" % w)
        print("labview: %s" % json.dumps(lv, ensure_ascii=False)[:200])
        print("VERIFY_ALL=%s" % ("OK" if report["ok"] else "PROBLEMS"))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

INSTALL_PS1 = r'''# 一键安装（Windows）：skills -> $env:USERPROFILE\.dsh\skills，插件 -> 首个 profile
# 用法：powershell -ExecutionPolicy Bypass -File install_all.ps1 [-DryRun] [-Force] [-NoPlugin]
param(
    [switch]$DryRun,
    [switch]$Force,
    [switch]$NoPlugin,
    [string]$SkillsRoot,
    [string]$Profile
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Ok = $true

if (-not $SkillsRoot) {
    if ($env:DSH_SKILLS_DIR) { $SkillsRoot = $env:DSH_SKILLS_DIR }
    elseif ($env:LVCORE_SKILLS_DIR) { $SkillsRoot = $env:LVCORE_SKILLS_DIR }
    else { $SkillsRoot = Join-Path $env:USERPROFILE '.dsh\skills' }
}
Write-Host "skills-root: $SkillsRoot"

$manifest = Get-Content (Join-Path $here 'PACK.json') -Raw -Encoding utf8 | ConvertFrom-Json
if (-not $DryRun) { New-Item -ItemType Directory -Force -Path $SkillsRoot | Out-Null }

foreach ($s in $manifest.skills) {
    $src = Join-Path $here ('skills\' + $s.name)
    $dst = Join-Path $SkillsRoot $s.name
    if (-not (Test-Path $src)) { Write-Host "  MISSING-SRC $($s.name)"; $Ok = $false; continue }
    if ($DryRun) { Write-Host "  would-install $($s.name) -> $dst"; continue }
    if (Test-Path $dst) {
        if (-not $Force) { Write-Host "  exists $($s.name)（加 -Force 覆盖）"; continue }
        $bak = $dst + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
        Move-Item -Path $dst -Destination $bak
        Write-Host "  backed-up $($s.name) -> $(Split-Path -Leaf $bak)"
    }
    Copy-Item -Recurse -Force -Path $src -Destination $dst
    Write-Host "  installed $($s.name)"
}

if ($NoPlugin) { Write-Host "INSTALL=$(if($Ok){'OK'}else{'NEEDS-ATTENTION'}) (no-plugin)"; exit 0 }

if (-not $Profile) {
    $files = @()
    if (Test-Path (Join-Path $env:USERPROFILE '.dsh\profiles')) {
        $files = Get-ChildItem (Join-Path $env:USERPROFILE '.dsh\profiles') -Directory |
                 Where-Object { Test-Path (Join-Path $_.FullName 'package.json') }
    }
    if ($files.Count -eq 0) { Write-Host "  WARN 没找到 profile，跳过插件"; Write-Host "INSTALL=PARTIAL"; exit 0 }
    $Profile = $files[0].FullName
}
$zip = Join-Path $here 'plugin\dsh-plugin-labview-core-0.1.0.zip'
if (-not (Test-Path $zip)) { Write-Host "  MISSING $zip"; Write-Host "INSTALL=PARTIAL"; exit 0 }

$target = Join-Path $Profile 'node_modules\dsh-plugin-labview-core'
if ($DryRun) {
    Write-Host "  would-unpack plugin -> $target"
} else {
    if (Test-Path $target) {
        Move-Item -Path $target -Destination ($target + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    }
    Expand-Archive -Path $zip -DestinationPath (Join-Path $Profile 'node_modules') -Force
    $inner = Join-Path $Profile 'node_modules\dsh-plugin-labview-core'
    if (-not (Test-Path (Join-Path $inner 'index.js'))) { Write-Host "  BAD unpack"; $Ok = $false }
    else { Write-Host "  unpacked plugin -> $target" }
}

if (-not $DryRun) {
    $pkgPath = Join-Path $Profile 'package.json'
    $raw = [System.IO.File]::ReadAllText($pkgPath)
    $data = $raw | ConvertFrom-Json
    $spec = 'file:' + ($target -replace '\\','/')
    $current = $null
    if ($data.dependencies) { $current = $data.dependencies.'dsh-plugin-labview-core' }
    if ($current -eq $spec) {
        Write-Host "  profile 已接好（$spec），不动 package.json"
    } else {
        $bak = $pkgPath + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
        Copy-Item -Path $pkgPath -Destination $bak -Force
        if (-not $data.dependencies) { $data | Add-Member -NotePropertyName dependencies -NotePropertyValue ([pscustomobject]@{}) }
        $data.dependencies | Add-Member -NotePropertyName 'dsh-plugin-labview-core' -NotePropertyValue $spec -Force
        [System.IO.File]::WriteAllText($pkgPath, ($data | ConvertTo-Json -Depth 20), (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "  wired profile: $spec（备份 $(Split-Path -Leaf $bak)）"
    }
}

Write-Host "INSTALL=$(if($Ok){'OK'}else{'NEEDS-ATTENTION'})"
Write-Host "NEXT 重启 DSH 并开新会话；然后 python verify_all.py --strict"
if ($Ok) { exit 0 } else { exit 2 }
'''

INSTALL_SH = r'''#!/usr/bin/env bash
# 一键安装（Linux/macOS）：skills 由 shell 落盘，插件交给同目录 install_all.py
# 用法：bash install_all.sh [--dry-run] [--force] [--no-plugin] [--skills-root DIR] [--profile DIR]
set -u
here="$(cd "$(dirname "$0")" && pwd)"
root="${DSH_SKILLS_DIR:-${LVCORE_SKILLS_DIR:-$HOME/.dsh/skills}}"
dry=0; force=0; no_plugin=0; profile=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) dry=1 ;;
    --force) force=1 ;;
    --no-plugin) no_plugin=1 ;;
    --skills-root) shift; root="${1:-$root}" ;;
    --profile) shift; profile="${1:-}" ;;
    *) echo "unknown arg: $1" ;;
  esac
  shift
done

pick_py() {
  for c in python3 python py; do
    command -v "$c" >/dev/null 2>&1 || continue
    if [ "$c" = py ]; then
      if py -3 -c 'import sys;sys.exit(0 if sys.version_info>=(3,8) else 1)' >/dev/null 2>&1; then
        echo "py -3"; return 0
      fi
    else
      if "$c" -c 'import sys;sys.exit(0 if sys.version_info>=(3,8) else 1)' >/dev/null 2>&1; then
        echo "$c"; return 0
      fi
    fi
  done
  return 1
}
py="$(pick_py)" || { echo "INSTALL=NEEDS-ATTENTION 找不到可用的 python3（>=3.8）"; exit 2; }

echo "skills-root: $root   python: $py"
[ "$dry" = 1 ] || mkdir -p "$root" || { echo "INSTALL=NEEDS-ATTENTION 建不了 $root"; exit 2; }

$py - "$here" "$root" "$dry" "$force" <<'PY'
import json, shutil, sys
from datetime import datetime
from pathlib import Path

here, root, dry, force = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] == "1", sys.argv[4] == "1"
man = json.loads((here / "PACK.json").read_text(encoding="utf-8"))
for s in man["skills"]:
    src, dst = here / "skills" / s["name"], root / s["name"]
    if not src.is_dir():
        print("  MISSING-SRC", s["name"]); continue
    if dry:
        print("  would-install", s["name"]); continue
    if dst.exists():
        if not force:
            print("  exists", s["name"]); continue
        dst.rename(dst.with_name(dst.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S")))
    shutil.copytree(src, dst)
    print("  installed", s["name"])
PY

if [ "$no_plugin" = 1 ]; then echo "INSTALL=OK (no-plugin)"; exit 0; fi
if [ -n "$profile" ]; then
  out="$($py "$here/install_all.py" --plugin-only --skills-root "$root" --profile "$profile" 2>&1)"
else
  out="$($py "$here/install_all.py" --plugin-only --skills-root "$root" 2>&1)"
fi
rc=$?
printf '%s\n' "$out" | sed '/^NEXT /d'
if [ $rc -eq 0 ]; then
  echo "INSTALL=OK"
  echo "NEXT 重启 DSH 并开新会话；然后 python3 verify_all.py --strict"
else
  echo "INSTALL=NEEDS-ATTENTION（插件没装好；skill 已装，可用 --no-plugin 只装 skill）"
fi
exit $rc
'''

AGENT_TASK = {
    "schema": 1,
    "goal": "在本机安装 LabVIEW 技能包（6 个 skill）与真机插件，并自检通过",
    "steps": [
        {"id": "s1", "title": "预演", "cmd": "python install_all.py --dry-run",
         "expect": "INSTALL=OK（dry-run），且不产生任何新文件"},
        {"id": "s2", "title": "安装（Windows 首选）",
         "cmd": "powershell -ExecutionPolicy Bypass -File install_all.ps1",
         "expect": "INSTALL=OK；6 行 installed 或 exists；plugin 行 unpacked/wired"},
        {"id": "s3", "title": "安装（跨平台退路）", "cmd": "python install_all.py",
         "expect": "INSTALL=OK；若 skills 写不进去会给出 HINT 与退出码 2"},
        {"id": "s4", "title": "自检",
         "cmd": "python verify_all.py --strict",
         "expect": "VERIFY_ALL=OK，退出码 0"},
        {"id": "s5", "title": "重启并确认工具",
         "cmd": "重启 DSH 客户端，开新会话，问：现在有哪些 lvc_ 与 labview-* 工具",
         "expect": "7 个 lvc_* 工具 + 6 个 skill 可见"},
    ],
    "acceptance": [
        "6 个 skill 目录存在且 hash 与 PACK.json 一致",
        "每个 SKILL.md 的 frontmatter 有 name/description，且 name 等于目录名",
        "（可选）profile 的 package.json 里有 dsh-plugin-labview-core",
        "（可选，LabVIEW 在场）lvcore.py probe 输出 PROBE_OK",
    ],
    "rollback": "把 <name>.bak-<时间戳> 改回原名；package.json.bak-* 同理",
    "notes": [
        "不需要联网；不依赖 labviewAI 仓库",
        "python 子进程可能写不进 ~/.dsh/skills（受限环境），此时用 shell 版安装器",
        "插件是会话级工具表：必须重启 DSH 并开新会话才可见",
    ],
}


def _sha256(path: Path) -> str:
    return pack_skills._sha256(path)


def _write(path: Path, text: str) -> None:
    """写文本。.ps1 必须带 BOM：Windows PowerShell 5.1 按 ANSI 读无 BOM 的 UTF-8，中文会成乱码并报语法错。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    enc = "utf-8-sig" if path.suffix.lower() == ".ps1" else "utf-8"
    path.write_text(text, encoding=enc, newline="\n")


def build(out_root: Path = DEFAULT_OUT, version: str = DEFAULT_VERSION,
          skills_src: Path = DEFAULT_SKILLS,
          plugin_zip: Path = DEFAULT_PLUGIN_ZIP,
          plugin_tgz: Path | None = DEFAULT_PLUGIN_TGZ,
          make_zip: bool = True) -> dict:
    out_root = Path(out_root)
    skills_src = Path(skills_src)
    pack_skills.validate_src(skills_src)
    if not Path(plugin_zip).is_file():
        raise SystemExit("缺插件包：%s" % plugin_zip)

    dest = out_root / ("%s-v%s" % (BUNDLE_NAME, version))
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    # 1) skills + PACK.json（复用 pack_skills 的哈希口径）
    with tempfile.TemporaryDirectory(prefix="bundle_skills_") as td:
        built = pack_skills.build_pack(src=skills_src, out_root=Path(td),
                                       version=version, make_zip=False)
        pack_dir = Path(built["pack_dir"])
        shutil.copytree(pack_dir / "skills", dest / "skills")
        shutil.copy2(pack_dir / "PACK.json", dest / "PACK.json")
        manifest = json.loads((pack_dir / "PACK.json").read_text(encoding="utf-8"))

    # 2) 安装器 + 说明书
    _write(dest / "lib" / "pack_skills.py", (TOOLS / "pack_skills.py").read_text(encoding="utf-8"))
    _write(dest / "install_all.py", INSTALL_ALL_PY)
    _write(dest / "install_all.ps1", INSTALL_PS1)
    _write(dest / "install_all.sh", INSTALL_SH)
    _write(dest / "verify_all.py", VERIFY_ALL)
    _write(dest / "START_HERE.md", START_HERE)
    _write(dest / "AGENT_TASK.json",
           json.dumps(AGENT_TASK, ensure_ascii=False, indent=1) + "\n")

    # 3) 插件
    (dest / "plugin").mkdir()
    shutil.copy2(plugin_zip, dest / "plugin" / Path(plugin_zip).name)
    if plugin_tgz and Path(plugin_tgz).is_file():
        shutil.copy2(plugin_tgz, dest / "plugin" / Path(plugin_tgz).name)

    # 4) MANIFEST.json（每个文件一个 sha256）
    files = {}
    for p in sorted(dest.rglob("*")):
        if p.is_file():
            files[p.relative_to(dest).as_posix()] = {
                "bytes": p.stat().st_size, "sha256": _sha256(p)}
    man = {
        "name": BUNDLE_NAME,
        "version": version,
        "built_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "skills": [e["name"] for e in manifest["skills"]],
        "skill_files": manifest["totals"]["files"],
        "plugin": Path(plugin_zip).name,
        "entrypoints": ["START_HERE.md", "install_all.ps1", "install_all.py", "verify_all.py"],
        "files": files,
        "note": "files 不含 MANIFEST.json 自身（避免哈希自指）；其余文件一一对应",
        "totals": {"files": len(files), "bytes": sum(v["bytes"] for v in files.values())},
    }
    _write(dest / "MANIFEST.json", json.dumps(man, ensure_ascii=False, indent=1) + "\n")

    zip_path = None
    if make_zip:
        zip_path = out_root / ("%s-v%s.zip" % (BUNDLE_NAME, version))
        if zip_path.exists():
            zip_path.unlink()
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(dest.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(dest.parent).as_posix())

    return {"bundle": str(dest), "zip": str(zip_path) if zip_path else None,
            "skills": man["skills"], "files": man["totals"]["files"],
            "bytes": man["totals"]["bytes"],
            "sha256": _sha256(Path(zip_path)) if zip_path else None}


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="打 agent 自装包")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--version", default=DEFAULT_VERSION)
    ap.add_argument("--skills-src", default=str(DEFAULT_SKILLS))
    ap.add_argument("--plugin-zip", default=str(DEFAULT_PLUGIN_ZIP))
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    info = build(out_root=Path(args.out), version=args.version,
                 skills_src=Path(args.skills_src),
                 plugin_zip=Path(args.plugin_zip), make_zip=not args.no_zip)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=1))
    else:
        print("AGENT_BUNDLE=OK %s" % info["bundle"])
        print("  skills: %s" % ", ".join(info["skills"]))
        print("  files=%d bytes=%d" % (info["files"], info["bytes"]))
        if info["zip"]:
            print("  zip: %s" % info["zip"])
            print("  sha256: %s" % info["sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
