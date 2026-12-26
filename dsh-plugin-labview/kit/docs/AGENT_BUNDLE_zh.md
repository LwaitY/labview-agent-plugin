# 交给别的 agent 的自装包（agent-bundle-labview）

**用户要的形态**：把一整个文件夹扔给某个 agent，它自己读、自己装、自己验收，不需要我在旁边解释。
所以这个包里既有"人读的说明书"，也有"机器读的步骤表"，还有**能直接跑的安装器**和**自检器**。

产物：`dist/agent-bundle-labview-v1.0.0/` 与同名 `.zip`（31 个文件 / 266 KB）。

## 包里有什么

| 文件 | 作用 |
|---|---|
| `START_HERE.md` | 收件 agent 的第一份说明书：三步命令、四条验收、失败怎么办、回滚 |
| `AGENT_TASK.json` | 机器可读步骤表（`id / cmd / expect` + `acceptance` + `rollback`），给不会再读长文的小模型用 |
| `install_all.ps1` | Windows 一键（**首选**：shell 能写 `~/.dsh/skills`，python 子进程在受限环境下写不进） |
| `install_all.py` | 跨平台安装器（只依赖标准库 + 包内的技能安装实现（构建时从 `tools/pack_skills.py` 复制）） |
| `install_all.sh` | bash 一键（Linux/macOS；skills 由 shell 落盘，插件交给 `install_all.py --plugin-only`） |
| `verify_all.py` | 自检：6 个 skill 的哈希 + frontmatter + 插件文件 + 可选 LabVIEW 探活 |
| `lib/`（pack_skills.py） | 安装/校验实现，构建时从 `tools/pack_skills.py` 原样复制（一份真相） |
| `skills/` | 6 个 skill 原文（含新的 `labview-vi-read-modify`） |
| `PACK.json` | 技能清单与逐文件 sha256 |
| `plugin/` | `dsh-plugin-labview-core-0.1.0.zip` 与 `.tgz`（真机插件） |
| `MANIFEST.json` | 全包逐文件 sha256（不含自身，避免自指） |

## 三条安装路径（都实测过）

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File install_all.ps1
python verify_all.py --strict
```

```bash
# Linux / macOS
bash install_all.sh
python3 verify_all.py --strict
```

```powershell
# 只装 skill，或只想看会发生什么
python install_all.py --dry-run
python install_all.py --no-plugin
```

装到哪里：

- skill → `%USERPROFILE%\.dsh\skills`（或 `$HOME/.dsh/skills`；`--skills-root` / `DSH_SKILLS_DIR` 可改）
- 插件 → 首个 `~/.dsh/profiles/*/package.json` 所在 profile 的 `node_modules/dsh-plugin-labview-core`，
  并在 `package.json` 里写 `"dsh-plugin-labview-core": "file:<绝对路径>"`（先备份 `package.json.bak-<时间戳>`）

## 实测证据（2026-12-14，把 zip 解到仓库之外的临时目录当"别人的机器"）

| 路径 | 命令 | 结果 |
|---|---|---|
| Python | `install_all.py --dry-run` | `INSTALL=OK（dry-run）`，且**不创建目录** |
| Python | `install_all.py` | 6 行 `installed` + 插件 `unpacked` + profile `wired`，rc=0 |
| Python | `verify_all.py --strict` | `VERIFY_ALL=OK`（招牌值 `PROBE_OK ok=True VERSION=25.1f0`） |
| PS 5.1 | `install_all.ps1` | 同上，rc=0；**二次运行不再备份** `package.json`（幂等） |
| bash | `install_all.sh` | 同上，rc=0；`python3` 是应用商店别名时自动退回 `python`/`py -3` |

`verify_all.py` 在空目录上会红（`VERIFY_ALL=PROBLEMS`、`缺目录 ...`，rc=1），证明它不是"总是绿"。

## 三个踩过的坑（已修，别再改回去）

1. **`.ps1` 必须带 BOM**：Windows PowerShell 5.1 会把无 BOM 的 UTF-8 当 ANSI 读，中文注释一乱就报
   `The string is missing the terminator`。构建器里 `_write()` 对 `.ps1` 用 `utf-8-sig`。
2. **不能假设 `python3` 能跑**：Windows 上 `python3` 常是 `WindowsApps` 的应用执行别名（返回 49），
   `install_all.sh` 会依次试 `python3 / python / py -3` 并做版本与可用性探测。
3. **中文输出会花**：`install_all.py` / `verify_all.py` 开头把 stdout/stderr 重设为 UTF-8，
   否则在 bash 管道里是 `INSTALL=����`。

## 插件产物落在哪（2026-12-15 改）

装了真机插件以后，它自己生成的文件**不再撒到工作区根目录**，统一落在
`<工作区>/.labview/`（临时 `job.vbs`、结果文件在 `.labview/tmp/` 下、跑完即删；
运行锁是 `.labview/labview-core.lock`，正常执行完即删）。
可用环境变量 `LVCORE_HOME` 或插件配置 `home` 改到别处；仓库版 `tools/lv_bridge.py` 同样遵循。
`.gitignore` 已加 `.labview/`，仓库版可以直接忽略掉。

## 与之前几个包的关系

| 包 | 内容 | 谁用 |
|---|---|---|
| `agent-bundle-labview-v1.0.0.zip` | skill + 插件 + 安装器 + 说明书 | **交给别的 agent**（本次产物） |
| `labview-skill-pack-v1.0.2.zip` | 只有 skill | 只要技能、不要插件 |
| `dsh-plugin-labview-core-0.1.0.zip` | 只有真机插件 | 只要 `lvc_*` 工具 |
| `dsh-plugin-labview-0.2.1.zip` | 仓库版插件（依赖 labviewAI 仓库） | 本机开发 |

## 怎么重建

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\pack_agent_bundle.py
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\pack_agent_bundle.py --version 1.0.1 --no-zip
```

合同测试：`tests\L0\test_pack_agent_bundle.py`（8 条）钉住"文件齐全 / 步骤表与说明书一致 /
`.ps1` 带 BOM / MANIFEST 哈希对得上 / dry-run 不写文件 / 空目录必须红"。
