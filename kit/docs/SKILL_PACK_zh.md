# 技能包：把已落实的 skill 打包给任意 agent 用

> 一句话：`docs/skills/` 是唯一真源，`tools/pack_skills.py` 打成一个自描述目录 + zip，
> 任何 agent（DSH / Claude Code / 别的）只要会读 `SKILL.md` 就能用。

## 1. 包里有什么

| skill | 管什么 | 文件 |
|---|---|---|
| `labview-vi-read-modify` | **主线**：离线 IR → 框图拓扑 → 端子/连接器 → 类型树 → 改图 → 差分验证 | 4 |
| `labview-vi-heap` | VI 二进制/XML 堆：RSRC/BDHb/FPHb、类型表、wireTable | 4 |
| `labview-verify` | 验证分级 L0–L4、batch_run、失败排查、COM 健康检查 | 3 |
| `labview-template-extract` | 从 donor VI 提结构做模板、登记复用 | 4 |
| `labview-nl-orchestrate` | 自然语言 → 受 schema 约束的计划 JSON + 本地裁决（已降级） | 2 |
| `labview-interop` | VISA/SCPI/串口/GPIB/Python Node/CLFN 位宽 | 4 |

6 skill / 21 文件 / 154 KB。每个 skill 都是 `SKILL.md` + `references/*.md`，
frontmatter 只有 `name` + `description`（`name` 必须等于目录名）。

## 2. 命令

```powershell
# 打包（--check-only 只校验不写盘）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\pack_skills.py --version 1.0.2

# 把文档里写死的本机仓库路径改成 <repo>/（默认只报数，--apply 才落盘）
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\pack_skills.py --fix-paths
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\pack_skills.py --fix-paths --apply

# 装进 DSH 用户级 skill 目录（必须用 ps1，别用 --install，见 §4）
powershell -NoProfile -ExecutionPolicy Bypass -File dist\labview-skill-pack-v1.0.2\install.ps1 -Target dsh -Force

# 校验包自身（结构 + sha256）
gen\tmp\.venv\Scripts\python.exe -X utf8 dist\labview-skill-pack-v1.0.2\verify.py --pack dist\labview-skill-pack-v1.0.2
```

POSIX 侧用 `./install.sh ~/.dsh/skills`。默认**不覆盖**；`-Force` 覆盖时旧版移到
`<name>.bak-<时间戳>`，`-NoBackup` 才直接删。

## 3. 跨 agent 怎么用

| 场景 | 做法 |
|---|---|
| DSH（本机） | 装到 `%USERPROFILE%\.dsh\skills`，**换一个会话**即可在 skill 目录里看到 |
| Claude Code | 装到 `~/.claude/skills`（`install.ps1 -Target claude`），`/skills` 可见 |
| 别的 agent（任意目录） | 包里 `AGENTS.fragment.md` 粘贴进 AGENTS.md，告诉它“技能在 <路径>/skills/，先读 SKILL.md 再动手” |
| 离线交付 | 直接发 `dist\labview-skill-pack-v1.0.2.zip` |

`PACK.json` 里带 `path_convention.repo_root`：包里的路径都写成 `<repo>/tools/vi_ir.py` 这种，
agent 知道拼到哪。绝对路径统计也在里面（`path_scan`），哪条 skill 里还有 `D:\labviewAI` 一眼可见。

## 4. 两个必知的环境坑

1. **受限沙箱只限制子进程的写权限**：`pwsh` 自己往 `%USERPROFILE%\.dsh\skills` 建目录/写文件都成
   （ACL 有 `(F)`），但仓库里那个 venv python 写同名路径直接 `PermissionError: [Errno 13]`，
   `rename` 报 `WinError 5`。所以 `pack_skills.py --install` 在用户目录**用不了**，走 `install.ps1`。
   （与 `labview-vi-read-modify` 里“COM 只能在受限沙箱外拿”是同一条机制。）
2. **`install.ps1` 是 UTF-8 with BOM**：Windows PowerShell 5.1 没 BOM 会按 ANSI 读，
   中文乱码直接爆语法错（`Unexpected token '~'`）。`.md` / `.py` 仍然是无 BOM UTF-8。

## 5. 门禁

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 -m pytest tests\L0\test_pack_skills.py -q   # 18 个用例全绿
ruff check tools\pack_skills.py tests\L0\test_pack_skills.py                          # All checks passed!
```

`test_pack_skills.py` 除了 frontmatter 各种坏味道（CRLF / BOM / name 不符 / 引用缺失），
还钉住了「打包 → verify 往返」「篡改一个字节要被抓到」「install 的 新增/已存在/覆盖/新版本 四种状态」。

## 6. 路径可移植性（v1.0.2 已做）

全部 skill 文档里的本机仓库绝对路径已经换成 `<repo>` 约定形式：`D:\labviewAI\tools\vi_ir.py`
→ `<repo>\tools\vi_ir.py`，`cd /d D:\labviewAI && ...` → `cd /d <repo> && ...`。
换机器时把 `<repo>` 整体替换成新路径即可，不用逐条改文档。

```powershell
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\pack_skills.py --fix-paths          # 只报数
gen\tmp\.venv\Scripts\python.exe -X utf8 tools\pack_skills.py --fix-paths --apply  # 落盘
```

v1.0.2 实测：13 个文件 / 99 处 → 再补 1 处裸根（`cd /d <repo>`）→ 复跑 0 处（幂等）。
装到 `%USERPROFILE%\.dsh\skills` 后复查：**残留 `D:\labviewAI` = 0**，哈希与包一致。

剩下的绝对路径只有系统路径（`C:\Program Files\...` 之类，8 + 1 + 3 处）和
`other` 桶（2 + 1 + 1 处，多为用户名或下载目录示例），换机器时按提示替换即可。

## 7. 已知遗留

- `other` 桶里的 `C:\Users\<user>\...` 示例没改（那是别人的机器也能对上的通用写法）。
- ~~旧备份 `*.bak-<ts>`~~ 已清理；再装新版要留备份就自己去备份，或加 `-NoBackup` 明确不留。
