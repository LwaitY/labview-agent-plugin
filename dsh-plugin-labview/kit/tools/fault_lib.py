"""故障库：把本项目踩过的错误码/崩溃/假红整理成可检索条目（离线，零 COM）。

用法：
    python -X utf8 tools/fault_lib.py                 # 列出全部条目（中文表格）
    python -X utf8 tools/fault_lib.py 6503            # 按码查
    python -X utf8 tools/fault_lib.py fpsane          # 按关键词查（症状/原因/对策都搜）
    python -X utf8 tools/fault_lib.py --json          # 机器可读
    python -X utf8 tools/fault_lib.py --selftest      # 自检

原则：每条都必须写清“怎么确认”和“出处”，不许只写一句“重启试试”。
"""

from __future__ import annotations

import json
import sys

FAULTS: list[dict[str, str]] = [
    {
        "code": "0x1A7102DF",
        "title": "fpsane.cpp 严重内部错误 → LabVIEW 直接退出",
        "symptom": "打开我们生成的 .vi 时弹“严重内部错误 0x1A7102DF: fpsane.cpp, 行 569”，点确定后 LabVIEW 退出",
        "cause": "前面板堆结构损坏：文件级拼 fPDCO / fPTerm / 类型表，缺字段或计数不一致；fpsane = 前面板健全性检查",
        "fix": "不要文件级造前面板；改用 GUI 另存现成 vi.lib VI 当组件模板（D-054）；产物只留 gen/tmp",
        "how": "真机打开即复现；离线工具（vi_ir / fp_assemble）读回全绿也不能证明可打开",
        "source": "docs/DECISIONS.md D-054；gen/tmp/comp/fwt/file_write_text_fp.vi",
    },
    {
        "code": "error 8",
        "title": "创建临时 LVSB 资源文件失败（模态弹窗，会把 COM 调用挂住）",
        "symptom": "LabVIEW 弹「错误 / error 8 creating temporary LVSB resource file」；"
                   "点掉之前，正在跑的 load/save/run 一直不返回，看起来像脚本超时或死锁",
        "cause": "LabVIEW 保存/规范化时要写临时 LVSB 资源文件；① 同一时刻有两个操作在保存"
                 "（并发跑 gate / flow_gen / exp 脚本）；② 上一次实例是被杀或崩溃退出的，"
                 "保存路径残留状态；③ 临时目录不可写或塞满",
        "fix": "所有 COM 操作串行（tools/lv_bridge.py 用 gen/tmp/lv.com.lock 抢锁）；"
               "进 LabVIEW 前先点掉残留弹窗（tools/lv_dialogs.py --close，已接进 _run_vbs）；"
               "真机脚本不要并发跑，别用强杀结束 LabVIEW",
        "how": "python tools/lv_dialogs.py（有弹窗会列出标题与正文）；"
               "tasklist /FI \"IMAGENAME eq LabVIEW.exe\"；日志里出现该错误时先看有没有两个真机任务在跑",
        "source": "2026-12-13 现场（用户截图）；tools/lv_dialogs.py、tools/lv_bridge.py",
    },
    {
        "code": "6503",
        "title": "子 VI 调用节点坏（调用不到被调 VI）",
        "symptom": "加载后框图调用节点显示问号/断线，运行报 6503；错误列表提示“VI 不存在或找不到”",
        "cause": "① VIVI/IUVI 里的路径或名字与实际被调 VI 不符；② VIPM 命名空间前缀（jg_mcp_ 等）导致名字对不上；③ 连接器与调用点端子数/类型不符",
        "fix": "调用现成 vi.lib VI 时用相对 <vilib> 链接；名字取被调 VI 真实名；连接器按采样复制（D-016）；必要时 GUI 拖拽替换节点",
        "how": "tools/vi_ir.py 读 call_sites 与 path_kind；真机跑 batch 看 RUN 阶段",
        "source": "docs/REPORT.md（T6c/T26）；docs/skills/labview-vi-heap/references/connector-conpane.md",
    },
    {
        "code": "5574",
        "title": "raw 段被改坏（加载失败/结构损坏）",
        "symptom": "重建后的 VI 打不开或提示结构错误；离线读回也可能正常",
        "cause": "lIvi / lIbd 等 raw 段被等长填充或改短；raw 段长度与内容必须原样保留",
        "fix": "不要改 raw 段；需要改链接就改结构化字段，raw 段只整体拷贝",
        "how": "对比重建前后 raw 段字节；tools/rsrc_roundtrip.py 可查往返是否丢块",
        "source": "docs/REPORT.md（阶段1 实验）；docs/skills/labview-vi-heap",
    },
    {
        "code": "5005",
        "title": "控件名无效 / 新增控件名字不生效",
        "symptom": "新增控件存在但名字为空或仍是旧名；或 LabVIEW 报 5005",
        "cause": "控件名只存在 FlatTypeID 的 Label 里；新增控件要同时写 fPDCO 与 ddo 两个 heap 记录并指向同一个新 FlatTypeID（Count += 2），只加一个则名字失效",
        "fix": "按 D-036/D-043 的类型账本一次写全；控件名走类型条目的 Label（wave-58 实测）",
        "how": "tools/vi_ir.py 读 controls[].name 与 types[].label",
        "source": "docs/DECISIONS.md D-036；docs/BASELINES.md S0.59",
    },
    {
        "code": "1390",
        "title": "1390 是正常保护码，不是故障",
        "symptom": "COM 调用返回 1390（或 VB 侧 6890）",
        "cause": "LabVIEW 对脚本调用的正常保护；VB 错误号 = 5500 + LabVIEW 码",
        "fix": "不要当失败处理；按 VB 错误号换算（6503 → 1003 等）",
        "how": "看 VB Err.Number 与 Err.Description 的组合",
        "source": "docs/REPORT.md（阶段0 坑清单）",
    },
    {
        "code": "COM-HANG",
        "title": "COM 假死约 1 分钟",
        "symptom": "cscript / COM 调用卡住约 60 秒后恢复或超时",
        "cause": "喂了坏 VI 给 LabVIEW（加载/保存/运行阶段）",
        "fix": "等它恢复；先做静态校验（tools/compileall_check.py、vi_ir）再碰 COM；一次只喂一个 VI",
        "how": "观察 cscript 进程与 LabVIEW 响应；日志里通常紧跟在某个 VI 之后",
        "source": "docs/QUICKSTART_zh.md 环境纪律",
    },
    {
        "code": "BLOCKED_LV",
        "title": "宿主不在场 → rc=78（不是失败）",
        "symptom": "batch_run / vibe / g2_gate 返回 rc=78，日志写 BLOCKED_LV",
        "cause": "LabVIEW 未开或 ActiveX 未启用；离线不该假装通过",
        "fix": "开 LabVIEW 2025 32 位 + 工具→选项→VI 服务器→启用 ActiveX；离线场景改用 --offline / offline_gate",
        "how": "tools/preflight.py 可先查",
        "source": "docs/DECISIONS.md D-001/D-024",
    },
    {
        "code": "DRIFT",
        "title": "donor_index --check 报 DRIFT",
        "symptom": "门禁 donor_index 步红：索引与 gen/extract 不一致",
        "cause": "试跑/实验产物写进 gen/extract（如 m3a1_*、vibe_*），或真机跑改写已入库的提取目录",
        "fix": "重生成 gen/scan/refs/donor_index.json；离线试跑产物落 gen/tmp；真机跑后 git checkout -- gen/extract",
        "how": "python -X utf8 tools/donor_index.py --check",
        "source": "docs/BASELINES.md S0.65",
    },
    {
        "code": "REBUILD_FAILED",
        "title": "重建时 FileNotFoundError: …\\out\\xxx.vi",
        "symptom": "readRSRC -i 报找不到输出目录下的 VI",
        "cause": "生成器只 mkdir 了提取目录，没建 out/ 父目录（自定义 out_root 时必现）",
        "fix": "out_vi.parent.mkdir(parents=True, exist_ok=True)（gen/scripts/prim_gen.py）",
        "how": "看 REBUILD_FAILED 后的路径层级",
        "source": "docs/DECISIONS.md D-050",
    },
    {
        "code": "SELF_CLAIMED",
        "title": "计划自称 PASS / 自称 blocked",
        "symptom": "plan_validate 报 SELF_CLAIMED_PASS 或 SELF_CLAIMED_BLOCK（rc=4）",
        "cause": "生成端自己写了 verdict，想绕过本地裁决；或用“阻塞”掩盖没做",
        "fix": "计划里不写结论，只写节点/接线/参数；verdict 由 tools/plan_validate.py 裁决（D-015）",
        "how": "python -X utf8 tools/plan_validate.py <plan.json> --strict",
        "source": "docs/DECISIONS.md D-015",
    },
]


def lookup(term: str) -> list[dict[str, str]]:
    """按码精确命中优先；否则按关键词模糊搜（码/标题/症状/原因/对策/怎么确认）。"""
    term = (term or "").strip()
    if not term:
        return []
    low = term.lower()
    exact = [f for f in FAULTS if f["code"].lower() == low]
    if exact:
        return exact
    return [
        f
        for f in FAULTS
        if low in " ".join(f.values()).lower()
    ]


def render(rows: list[dict[str, str]]) -> str:
    if not rows:
        return "没有匹配条目。可用 --json 看全部，或换个关键词（如 6503 / fpsane / DRIFT）。"
    out = []
    for f in rows:
        out.append(f"### {f['code']}｜{f['title']}")
        out.append(f"- 症状：{f['symptom']}")
        out.append(f"- 原因：{f['cause']}")
        out.append(f"- 对策：{f['fix']}")
        out.append(f"- 怎么确认：{f['how']}")
        out.append(f"- 出处：{f['source']}")
        out.append("")
    return "\n".join(out)


def _selftest() -> int:
    checks = []
    codes = [f["code"] for f in FAULTS]
    checks.append(("码不重复", len(codes) == len(set(codes))))
    checks.append(("每条五要素齐全", all(all(f.get(k) for k in ("code", "title", "symptom", "cause", "fix", "how", "source")) for f in FAULTS)))
    checks.append(("6503 能精确命中", [f["code"] for f in lookup("6503")] == ["6503"]))
    checks.append(("fpsane 能模糊命中 0x1A7102DF", any(f["code"] == "0x1A7102DF" for f in lookup("fpsane"))))
    checks.append(("查不到返回空", lookup("绝不存在的东西zzz") == []))
    checks.append(("空查询返回空", lookup("") == []))
    checks.append(("render 空集有提示", "没有匹配条目" in render([])))
    bad = [name for name, ok in checks if not ok]
    verdict = 'PASS' if not bad else 'FAIL'
    print(f"FAULT_LIB_SELFTEST={verdict} {len(checks) - len(bad)}/{len(checks)}")
    for name in bad:
        print(f"[FAIL] {name}")
    return 0 if not bad else 1


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return _selftest()
    if "--json" in argv:
        print(json.dumps(FAULTS, ensure_ascii=False, indent=2))
        return 0
    terms = [a for a in argv[1:] if not a.startswith("-")]
    rows = lookup(terms[0]) if terms else FAULTS
    print(render(rows))
    return 0 if rows else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
