#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vilib_audit.py --- 判定一个 vi.lib（或任意）`.vi` 能否被"文件级"调用/生成

回答的是**决策问题**，不是解析问题：拿到一个 vi.lib VI，先判它能不能走
"不打开 LabVIEW、只用 pylabview 写 XML 造 caller"这条路线；不能走的话，
下一步该走哪条（subvi_gen 模板法 / components 手工组件库 / 放弃）。

四类判定（与 docs/review/VILIB_AUDIT_result.md 的机制表对应）：

  bitness    宿主位宽。`.vi` 文件本身在 pylabview 视角**没有位宽字段**
             （`lib/pylabview` 中 bitness/64bit 零命中），位宽只存在于宿主
             `LabVIEW.exe` / `lvrt.dll` 的 PE 头；64 位宿主 → BLOCKED。
  connector  连接器端子表。端子 = `FPHb.conPane.cons -> ConnectionDCO ->
             fPDCO.conNum`（R12_CONNECTOR.md §1；connector-conpane.md §3）。
             `conId=4815 / cons 0/12 / 端子 0` = 空连接器 → 不能当子 VI 调用。
  depends_on LIvi/polyIUse 的路径引用（`subvi_refs`）：`<vilib>` 相对
             `%LV_ROOT%\\vi.lib\\`，相对/绝对路径按 VI 所在目录解析；
             解析不到 → MISSING_DEP。
  types      类型闭包（`vi_ir --types` 的 VCTP 定义）与未解析 TypeID；
             `type_unresolved` 等降级码 → UNRESOLVED_TYPE。

用法
----
    python -X utf8 tools/vilib_audit.py <vi 路径>
    python -X utf8 tools/vilib_audit.py <vi> --json
    python -X utf8 tools/vilib_audit.py <vi> --depth 2 --labview-dir "C:\\...\\LabVIEW 2025"
    python -X utf8 tools/vilib_audit.py --scan "C:\\...\\vi.lib\\Python" --limit 20

    --depth 0 只判位宽/连接器（不解依赖）；1（默认）解析直接依赖是否存在；
             2 及以上会递归 analyze 依赖 VI 求闭包（每层约 0.3-0.6s/个）。
    --no-types 跳过类型闭包（更快，但 types.status=SKIPPED）。

退出码
------
    0 审计完成且无 BLOCKED_*（CALLABLE_FILE_LEVEL / NEEDS_HEURISTIC）
    1 内部异常（vi_ir 抛非预期异常等）
    2 用法或输入错误（路径不存在、参数非法）
    3 UNSUPPORTED（.llb 目录 / 非 .vi 容器）
    4 存在 BLOCKED_*（单文件即该 verdict；--scan 为任一 BLOCKED）

设计约束
--------
* 零 COM、零 VBS、不启动 LabVIEW：只 `import vi_ir`（只读 pylabview 解包）。
* 只读输入：不改 `.vi`、不写 LabVIEW 安装目录；vi_ir 自己的临时目录用完即删。
* 控制台只打印 ASCII 标签（GBK 控制台安全）；中文/Unicode 名只出现在
  JSON（stdout 用 ensure_ascii=True 转义，`-o` 文件用 utf-8 原样）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import vi_ir  # noqa: E402  (同目录；只读解包，无 COM 副作用)

SCHEMA_VERSION = 1
DEFAULT_LV = r"C:\Program Files (x86)\National Instruments\LabVIEW 2025"
DEFAULT_SCAN_LIMIT = 50
MAX_DEPTH = 3
MAX_CLOSURE_NODES = 24

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_USAGE = 2
EXIT_UNSUPPORTED = 3
EXIT_BLOCKED = 4

# PE Machine -> (架构名, 位宽)
PE_MACHINE: dict[int, tuple[str, int]] = {
    0x014C: ("i386", 32),
    0x8664: ("AMD64", 64),
    0xAA64: ("ARM64", 64),
    0x01C0: ("ARM", 32),
    0x01C4: ("ARMNT", 32),
    0x0200: ("IA64", 64),
}

NUMERIC_TYPES = {
    "NumFloat32",
    "NumFloat64",
    "NumFloatExt",
    "NumInt8",
    "NumInt16",
    "NumInt32",
    "NumInt64",
    "NumUInt8",
    "NumUInt16",
    "NumUInt32",
    "NumUInt64",
    "NumComplex64",
    "NumComplex128",
    "NumComplexExt",
    "NumFixedPoint",
}

# 端子类型无法静态解析 -> 直接阻断（不是"启发式可绕"）
UNRESOLVED_TYPE_CODES = {
    "type_unresolved",
    "fp_object_type_unresolved",
    "connector_unresolved",
    "ref_type_unresolved",
}
# 结构上有降级、但可用模板法/GUI 复核绕开
HEURISTIC_CODES = {
    "complex_conp_no_conpane",
    "dco_missing",
    "direction_disagree",
    "label_decode_failed",
    "slot_realigned",
}
# 已知无害（仅供报告展示）
IGNORED_CODES = {"vits_raw", "cons_total_ne_items", "no_conpane"}

ROUTE_BY_VERDICT = {
    "CALLABLE_FILE_LEVEL": "file_level",
    "NEEDS_HEURISTIC": "subvi_gen_template",
    "BLOCKED_CONNECTOR": "manual_component",
    "BLOCKED_CONNECTOR_UNRESOLVED": "manual_component",
    "BLOCKED_MISSING_DEP": "manual_component",
    "BLOCKED_UNRESOLVED_TYPE": "abandon",
    "BLOCKED_BITNESS": "abandon",
    "UNSUPPORTED": "abandon",
    "ERROR": "abandon",
}

# 复杂 CONP 形式（CPC2/CPD2 变体）pylabview 解不出端子表 —— 与"空连接器"不是一回事
COMPLEX_CONP_CODES = {"connector_unresolved", "complex_conp_no_conpane"}


# --------------------------------------------------------------- 小工具
def _norm(p: str | Path) -> Path:
    return Path(p).expanduser()


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except (ValueError, OSError):
        return False
    return True


def lv_install_from_env() -> Path | None:
    """LABVIEW_DIR / LV_LIB_ROOT / LV_ROOT 指向安装根或 vi.lib 时返回安装根。"""
    for name in ("LV_LIB_ROOT", "LABVIEW_DIR", "LV_ROOT"):
        raw = os.environ.get(name, "").strip()
        if not raw:
            continue
        path = _norm(raw)
        if path.name.lower() == "vi.lib":
            path = path.parent
        if path.is_dir():
            return path
    return None


def _exe_in(directory: Path) -> Path | None:
    for name in ("LabVIEW.exe", "lvrt.dll"):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def find_lv_exe(target: Path) -> Path | None:
    """找宿主可执行文件：环境变量 > 从 VI 路径向上最多 8 层。"""
    from_env = lv_install_from_env()
    if from_env is not None:
        exe = _exe_in(from_env)
        if exe is not None:
            return exe
    start = target.parent if target.is_file() else target
    parents = [start, *start.parents]
    for parent in parents[:8]:
        exe = _exe_in(parent)
        if exe is not None:
            return exe
    # 兜底：本机默认 32 位 LabVIEW 2025 安装（VI 不在安装目录时也能判宿主体位宽）
    default_root = _norm(DEFAULT_LV)
    if default_root.is_dir():
        exe = _exe_in(default_root)
        if exe is not None:
            return exe
    return None


def pe_bits(exe: Path) -> dict:
    """读 PE 头判位宽。返回 {exe, machine, bits, level, detail}。"""
    out: dict = {
        "exe": str(exe),
        "machine": None,
        "bits": None,
        "level": "WARN",
        "detail": "",
    }
    try:
        with exe.open("rb") as fh:
            if fh.read(2) != b"MZ":
                out["detail"] = "PE 头缺失 MZ 签名"
                return out
            fh.seek(0x3C)
            raw = fh.read(4)
            if len(raw) != 4:
                out["detail"] = "PE 头截断（DOS 头 0x3C 处）"
                return out
            offset = int.from_bytes(raw, "little")
            if offset <= 0 or offset > 0x1000:
                out["detail"] = "PE 头偏移异常：0x%X" % offset
                return out
            fh.seek(offset)
            sig = fh.read(6)
    except OSError as exc:
        out["detail"] = "读取失败：%s" % exc
        return out
    if sig[:4] != b"PE\0\0":
        out["detail"] = "缺 PE\\0\\0 签名（0x%X 处=%r）" % (offset, sig[:4])
        return out
    machine = int.from_bytes(sig[4:6], "little")
    arch, bits = PE_MACHINE.get(machine, (None, None))
    out["machine"] = "0x%04X" % machine
    out["bits"] = bits
    if bits == 32:
        out["level"] = "OK"
        out["detail"] = "%s / 32 位宿主" % arch
    elif bits == 64:
        out["level"] = "BLOCKED"
        out["detail"] = "%s / 64 位宿主，与 32 位 COM+生成管线不匹配" % arch
    else:
        out["detail"] = "未知 machine=0x%04X" % machine
    return out


def bitness_block(exe: Path | None) -> dict:
    """位宽判定。VI 文件自身无位宽字段，只能取自宿主 PE。"""
    if exe is None:
        return {
            "host_exe": None,
            "machine": None,
            "host_bits": None,
            "vi_bits": None,
            "level": "WARN",
            "detail": "未找到 LabVIEW.exe/lvrt.dll（可用 --labview-dir 或 LABVIEW_DIR 指定）",
        }
    info = pe_bits(exe)
    return {
        "host_exe": str(exe),
        "machine": info["machine"],
        "host_bits": info["bits"],
        "vi_bits": None,
        "level": info["level"],
        "detail": info["detail"],
    }


# --------------------------------------------------------------- 依赖解析
def resolve_ref(ref: dict, vi_path: Path, lv_exe: Path | None) -> dict:
    """把一条 subvi_ref 的路径解析成绝对路径。返回 {resolved, reason}。"""
    parts = [str(p) for p in (ref.get("path") or [])]
    kind = ref.get("path_kind")
    candidate: Path | None = None
    reason = ""
    if kind == "vilib":
        rest = [p for p in parts[1:] if p]
        if lv_exe is not None:
            candidate = lv_exe.parent / "vi.lib" / Path(*rest)
        else:
            reason = "no_lv_install"
    elif kind == "relative":
        rest = [p for p in parts if p]
        candidate = vi_path.parent.joinpath(*rest) if rest else None
        if candidate is None:
            reason = "empty_path"
    elif kind == "absolute":
        rest = [p for p in parts if p]
        candidate = Path(*rest) if rest else None
        if candidate is None:
            reason = "empty_path"
    else:
        reason = "path_kind_unknown"

    if candidate is None:
        return {"resolved": None, "reason": reason or "unresolved"}
    if candidate.is_file():
        return {"resolved": str(candidate), "reason": ""}
    return {"resolved": None, "reason": "not_found: %s" % candidate}


def _ref_record(ref: dict, vi_path: Path, lv_exe: Path | None) -> dict:
    info = resolve_ref(ref, vi_path, lv_exe)
    resolved = info["resolved"]
    in_vilib = False
    if resolved is not None and lv_exe is not None:
        in_vilib = _is_under(Path(resolved), lv_exe.parent / "vi.lib")
    return {
        "name": ref.get("name"),
        "kind": ref.get("kind"),
        "path_kind": ref.get("path_kind"),
        "path": ref.get("path"),
        "kinds": ref.get("kinds"),
        "resolved": resolved,
        "in_vilib": in_vilib,
        "missing": resolved is None,
        "reason": info["reason"],
    }


def depends_block(ir: dict, vi_path: Path, lv_exe: Path | None, depth: int) -> dict:
    refs = ir.get("subvi_refs") or []
    direct = [_ref_record(r, vi_path, lv_exe) for r in refs]
    missing = [r for r in direct if r["missing"]]
    closure = {
        "depth_requested": depth,
        "depth_reached": 1 if depth >= 1 else 0,
        "nodes_analyzed": 0,
        "missing_in_closure": [],
        "errors": [],
    }
    if depth > 1:
        seen = {str(vi_path.resolve())}
        frontier = [Path(r["resolved"]) for r in direct if r["resolved"]]
        reached = 1
        while frontier and reached < depth:
            next_frontier: list[Path] = []
            for dep in frontier:
                key = str(dep.resolve())
                if key in seen:
                    continue
                seen.add(key)
                if closure["nodes_analyzed"] >= MAX_CLOSURE_NODES:
                    closure["errors"].append("closure node cap reached (%d)" % MAX_CLOSURE_NODES)
                    break
                try:
                    sub_ir = vi_ir.analyze(dep, with_types=False)
                except Exception as exc:  # noqa: BLE001 - 单点失败不阻断整体审计
                    closure["errors"].append("%s: %s" % (dep.name, exc))
                    continue
                closure["nodes_analyzed"] += 1
                for record in sub_ir.get("subvi_refs") or []:
                    sub = _ref_record(record, dep, lv_exe)
                    if sub["missing"]:
                        sub["via"] = str(dep)
                        closure["missing_in_closure"].append(sub)
                    elif sub["resolved"] is not None:
                        next_frontier.append(Path(sub["resolved"]))
            frontier = next_frontier
            reached += 1
        closure["depth_reached"] = reached

    total = len(direct)
    status = "OK"
    if missing:
        status = "MISSING_DEP"
    elif closure["missing_in_closure"]:
        status = "MISSING_DEP_IN_CLOSURE"
    return {
        "direct": direct,
        "direct_count": total,
        "resolved_count": total - len(missing),
        "missing": missing,
        "closure": closure,
        "status": status,
    }


# --------------------------------------------------------------- 类型
def types_block(ir: dict, degradation_codes: list[str], with_types: bool) -> dict:
    if not with_types:
        return {
            "count": None,
            "closure_depth": None,
            "roots": None,
            "connector_flat_type_id": None,
            "unresolved_codes": [],
            "codes": [],
            "status": "SKIPPED",
        }
    info = ir.get("types") or {}
    count = info.get("count")
    # pylabview 的 VCTP 定义数不一定等于 count 字段，取两者较大者更稳
    defs = info.get("types") or []
    if count is None:
        count = len(defs)
    unresolved = sorted(set(degradation_codes) & (UNRESOLVED_TYPE_CODES | {"dco_missing"}))
    status = "OK"
    if unresolved:
        status = "UNRESOLVED_TYPE"
    elif not count:
        status = "UNRESOLVED_TYPE"
        unresolved = ["empty_type_table"]
    return {
        "count": count,
        "closure_depth": len(info.get("import_order") or []),
        "roots": len(info.get("roots") or []),
        "connector_flat_type_id": info.get("connector_flat_type_id"),
        "unresolved_codes": unresolved,
        "codes": [c for c in degradation_codes if c in UNRESOLVED_TYPE_CODES],
        "status": status,
    }


# --------------------------------------------------------------- 裁决
def _route(verdict: str, reasons: list[str], terms: list[dict]) -> dict:
    primary = ROUTE_BY_VERDICT.get(verdict, "abandon")
    steps: list[str] = []
    if verdict == "CALLABLE_FILE_LEVEL":
        steps = [
            "立 L1 基线：python -X utf8 tools\\vi_ir.py <vi> --json（记录 conp/端子/类型）",
            "用 gen\\scripts\\subvi_gen.py 或 call_gen.py 生成 caller（先确认端子数/类型在能力内）",
            "L1 闭包：lib\\pylabview\\pylabview\\readRSRC.py -i <caller.vi> -x -m <dir>\\main.xml，"
            "再 uid_graph.py <main.xml>，断言 dangling=0 duplicates=0",
            "L3/L4：LabVIEW 2025 在场时用 gen\\scripts\\verify_multi.vbs <caller.vi> 跑真机读数",
        ]
    elif verdict == "NEEDS_HEURISTIC":
        steps = [
            "走 subvi_gen 模板法：GUI 造同端子数的模板 .vi（连接器由 GUI 赋，见 D-006）",
            "核对降级码含义：docs\\skills\\labview-vi-heap\\references\\connector-conpane.md §3/§5",
            "不要文件级补连接器：tools\\probe_conp_write.py 只是 G2 spike（docs\\review\\R12_CONNECTOR.md §3）",
            "模板做不出时降级为 components 手工组件库（docs\\COMPONENT_AUTHORING_SOP.md）",
        ]
    elif verdict == "BLOCKED_CONNECTOR":
        steps = [
            "空连接器 = 不能当子 VI 调用（conId=4815 / cons 0/12 / 端子 0）",
            "若只是要「跑一次」：走 components 手工组件库 + docs\\COMPONENT_AUTHORING_SOP.md",
            "若目标 VI 有 GUI 版本可复制：先 GUI 设连接器再当模板（D-006 骨架模板库）",
            "通用计算需求可改走 System Exec 调 Python（D-003），不必造 VI",
        ]
    elif verdict == "BLOCKED_CONNECTOR_UNRESOLVED":
        steps = [
            "复杂 CONP（CPC2/CPD2 变体）pylabview 不解析：lib\\pylabview\\pylabview\\LVblock.py:1454",
            "≠ 空连接器：先在 GUI 打开看端子数，再决定是否当模板复制（D-006）",
            "需要文件级调用时改用 components 手工组件库（docs\\COMPONENT_AUTHORING_SOP.md）",
            "通用计算需求可改走 System Exec 调 Python（D-003）",
        ]
    elif verdict == "BLOCKED_MISSING_DEP":
        steps = [
            "缺依赖：把依赖 VI/库放到 caller 同目录或安装对应包（lvlant 类库需 VIPM/niPkg）",
            "vi.lib 内的依赖应在同一安装内 → 检查是否读错了另一个 LabVIEW 版本的 vi.lib",
            "无法补齐则放弃该 VI，改用 components 手工组件库",
        ]
    elif verdict == "BLOCKED_UNRESOLVED_TYPE":
        steps = [
            "先跑 python -X utf8 tools\\vi_ir.py <vi> --types --json 看 VCTP 定义",
            "类型闭包做不出来 → 该 VI 不能文件级调用，放弃或改手工组件库",
        ]
    elif verdict == "BLOCKED_BITNESS":
        steps = [
            "宿主是 64 位：本管线需要 32 位 LabVIEW 2025（COM ProgID 25.1f0 是 32 位实例）",
            "用 --labview-dir 指向 32 位安装根重跑；否则放弃该 VI",
        ]
    else:
        steps = ["UNSUPPORTED 输入：传目录内的单个 .vi/.ctl 文件再试"]
    return {"primary": primary, "reason": "；".join(reasons), "next_steps": steps}


def decide(
    bitness: dict,
    conn: dict,
    deps: dict,
    types: dict,
    codes: list[str],
) -> tuple[str, list[str]]:
    """按固定优先级裁决；返回 (verdict, reasons)。优先级写进报告，便于回归。"""
    reasons: list[str] = []
    if bitness.get("level") == "BLOCKED":
        reasons.append("宿主位宽被阻断：%s" % bitness.get("detail"))
        return "BLOCKED_BITNESS", reasons
    complex_codes = [c for c in codes if c in COMPLEX_CONP_CODES]
    if not conn.get("usable") and complex_codes:
        reasons.append("复杂连接器形式未解析：%s（不是空连接器）" % ",".join(complex_codes))
        return "BLOCKED_CONNECTOR_UNRESOLVED", reasons
    if not conn.get("usable"):
        reasons.append(
            "空连接器：端子 0 / 槽位 %s / pattern %s / conId %s"
            % (conn.get("slot_count"), conn.get("pattern"), conn.get("con_id"))
        )
        return "BLOCKED_CONNECTOR", reasons
    if deps.get("status") == "MISSING_DEP":
        reasons.append(
            "依赖缺失 %d 条：%s"
            % (len(deps["missing"]), ", ".join(str(m.get("name")) for m in deps["missing"][:3]))
        )
        return "BLOCKED_MISSING_DEP", reasons
    if deps.get("status") == "MISSING_DEP_IN_CLOSURE":
        closure = deps.get("closure") or {}
        reasons.append("闭包内依赖缺失 %d 条" % len(closure.get("missing_in_closure") or []))
        return "BLOCKED_MISSING_DEP", reasons
    if types.get("status") == "UNRESOLVED_TYPE":
        reasons.append("类型未解析：%s" % ",".join(types.get("unresolved_codes") or []))
        return "BLOCKED_UNRESOLVED_TYPE", reasons
    heuristic = [c for c in codes if c in HEURISTIC_CODES]
    if heuristic:
        reasons.append("结构降级需启发式：%s" % ",".join(heuristic))
        return "NEEDS_HEURISTIC", reasons
    reasons.append(
        "连接器/依赖/类型/位宽四项均通过：端子 %d，直接依赖 %d"
        % (conn.get("terminal_count"), deps.get("direct_count"))
    )
    return "CALLABLE_FILE_LEVEL", reasons


def generator_fit(conn: dict) -> dict:
    """当前生成器（call_gen/subvi_gen）能吃什么样的 callee。"""
    terms = conn.get("terminals") or []
    types = sorted({t.get("type") for t in terms if t.get("type")})
    inputs = [t for t in terms if t.get("direction") == "input"]
    outputs = [t for t in terms if t.get("direction") == "output"]
    numeric_only = bool(types) and all(t in NUMERIC_TYPES for t in types)
    direct = bool(terms) and len(terms) == 3 and numeric_only and len(inputs) == 2 and len(outputs) == 1
    if direct:
        why = "3 端子 + 2 入 1 出 + 全数值：call_gen.py / subvi_gen.py 现成可用"
    elif not terms:
        why = "无端子：生成器无法接线"
    elif not numeric_only:
        why = "端子含非数值类型（%s）：需扩模板/路径参数化" % ",".join(types)
    else:
        why = "%d 端子（生成器目前只覆盖 3 端子模板）：需先造同端子数模板" % len(terms)
    return {
        "call_gen_direct": direct,
        "reason": why,
        "terminal_count": len(terms),
        "types": types,
        "inputs": len(inputs),
        "outputs": len(outputs),
    }


# --------------------------------------------------------------- 单目标审计
def audit(
    target: str | Path,
    lv_dir: str | Path | None = None,
    depth: int = 1,
    with_types: bool = True,
    keep: bool = False,
) -> dict:
    """审计一个 .vi；返回 JSON 契约（不做退出码处理，调用方决定）。"""
    started = time.time()
    path = _norm(target)
    result: dict = {
        "schema_version": SCHEMA_VERSION,
        "tool": "vilib_audit",
        "input": str(path),
        "status": "OK",
        "verdict": "ERROR",
        "route": None,
        "bitness": None,
        "connector": None,
        "depends_on": None,
        "types": None,
        "degradations": [],
        "generator_fit": None,
        "warnings": [],
        "vi": None,
        "vi_name": None,
        "lv_version": None,
        "elapsed_ms": 0,
    }
    if not path.exists():
        raise FileNotFoundError("输入不存在：%s" % path)

    try:
        ir = vi_ir.analyze(path, keep=keep, outdir=None, with_types=with_types)
    except vi_ir.Unsupported as exc:
        result["status"] = "UNSUPPORTED"
        result["verdict"] = "UNSUPPORTED"
        result["route"] = _route("UNSUPPORTED", [str(exc)], [])
        result["warnings"].append(str(exc))
        result["elapsed_ms"] = int((time.time() - started) * 1000)
        return result

    lv_root = _norm(lv_dir) if lv_dir is not None else None
    lv_exe = _exe_in(lv_root) if lv_root is not None else None
    if lv_exe is None:
        lv_exe = find_lv_exe(path)
    bitness = bitness_block(lv_exe)

    codes = [d.get("code") for d in (ir.get("degradations") or []) if d.get("code")]
    conn_raw = ir.get("connector") or {}
    terms = conn_raw.get("terminals") or []
    conn = {
        "pattern": conn_raw.get("pattern"),
        "con_id": conn_raw.get("con_id"),
        "conp_index": conn_raw.get("conp_index"),
        "connector_flat_type_id": conn_raw.get("connector_flat_type_id"),
        "slot_count": conn_raw.get("slot_count"),
        "cons_total": conn_raw.get("cons_total"),
        "terminal_count": conn_raw.get("terminal_count", len(terms)),
        "empty_slots": max(0, (conn_raw.get("slot_count") or 0) - len(terms)),
        "usable": bool(terms),
        "terminals": [
            {
                "index": t.get("index"),
                "name": t.get("name"),
                "direction": t.get("direction"),
                "type": t.get("type"),
                "flags": t.get("flags"),
            }
            for t in terms
        ],
    }
    deps = depends_block(ir, path, lv_exe, depth)
    types = types_block(ir, codes, with_types)
    verdict, reasons = decide(bitness, conn, deps, types, codes)
    result.update(
        {
            "verdict": verdict,
            "route": _route(verdict, reasons, terms),
            "bitness": bitness,
            "connector": conn,
            "depends_on": deps,
            "types": types,
            "degradations": codes,
            "generator_fit": generator_fit(conn),
            "vi": str(path),
            "vi_name": ir.get("vi_name"),
            "lv_version": ir.get("lv_version"),
            "in_vilib": bool(lv_exe is not None and _is_under(path, lv_exe.parent / "vi.lib")),
        }
    )
    if bitness.get("level") == "WARN":
        result["warnings"].append("位宽 WARN：%s" % bitness.get("detail"))
    if ir.get("source_changed_after_extract"):
        result["warnings"].append("解包期间源文件发生变化（source_changed_after_extract）")
    result["elapsed_ms"] = int((time.time() - started) * 1000)
    return result


# --------------------------------------------------------------- 批量扫描
def scan(
    directory: str | Path,
    limit: int = DEFAULT_SCAN_LIMIT,
    lv_dir: str | Path | None = None,
    depth: int = 1,
    with_types: bool = True,
) -> dict:
    root = _norm(directory)
    if not root.is_dir():
        raise NotADirectoryError("不是目录：%s" % root)
    files = sorted(p for p in root.rglob("*.vi") if p.is_file())
    picked = files[:limit]
    rows: list[dict] = []
    for vi in picked:
        try:
            item = audit(vi, lv_dir=lv_dir, depth=depth, with_types=with_types)
        except Exception as exc:  # noqa: BLE001 - 单文件失败不中断批量
            item = {
                "input": str(vi),
                "verdict": "ERROR",
                "status": "ERROR",
                "warnings": [str(exc)],
                "elapsed_ms": 0,
            }
        rows.append(item)
    counts: dict[str, int] = {}
    for item in rows:
        counts[item["verdict"]] = counts.get(item["verdict"], 0) + 1
    blocked = sum(v for k, v in counts.items() if k.startswith("BLOCKED_"))
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "vilib_audit",
        "mode": "scan",
        "root": str(root),
        "total_found": len(files),
        "total_audited": len(rows),
        "limit": limit,
        "counts": counts,
        "blocked": blocked,
        "results": rows,
    }


# --------------------------------------------------------------- 输出
def _fmt_terminal(term: dict) -> str:
    return "TERM %s %s %s %s" % (
        term.get("index"),
        term.get("direction"),
        term.get("type"),
        term.get("name"),
    )


def print_single(result: dict) -> None:
    print("VILIB_AUDIT=%s" % result["verdict"])
    print("VILIB_AUDIT_STATUS=%s" % result["status"])
    print("VI=%s" % result["input"])
    if result.get("status") == "UNSUPPORTED":
        for warning in result.get("warnings") or []:
            print("NOTE=%s" % warning)
        print("ELAPSED_MS=%s" % result.get("elapsed_ms"))
        return
    print("VI_NAME=%s" % result.get("vi_name"))
    print("IN_VILIB=%s" % ("yes" if result.get("in_vilib") else "no"))
    bit = result.get("bitness") or {}
    print(
        "BITNESS=%s level=%s machine=%s host=%s"
        % (bit.get("host_bits"), bit.get("level"), bit.get("machine"), bit.get("host_exe"))
    )
    conn = result.get("connector") or {}
    print(
        "CONNECTOR=terms %s slots %s empty %s pattern %s con_id %s usable %s"
        % (
            conn.get("terminal_count"),
            conn.get("slot_count"),
            conn.get("empty_slots"),
            conn.get("pattern"),
            conn.get("con_id"),
            "yes" if conn.get("usable") else "no",
        )
    )
    for term in conn.get("terminals") or []:
        print(_fmt_terminal(term))
    deps = result.get("depends_on") or {}
    print(
        "DEPS=direct %s resolved %s missing %s status %s"
        % (
            deps.get("direct_count"),
            deps.get("resolved_count"),
            len(deps.get("missing") or []),
            deps.get("status"),
        )
    )
    for item in deps.get("missing") or []:
        print("DEP_MISSING=%s kind=%s reason=%s" % (item.get("name"), item.get("path_kind"), item.get("reason")))
    closure = deps.get("closure") or {}
    print(
        "DEPS_CLOSURE=depth %s/%s nodes %s missing %s"
        % (
            closure.get("depth_reached"),
            closure.get("depth_requested"),
            closure.get("nodes_analyzed"),
            len(closure.get("missing_in_closure") or []),
        )
    )
    types = result.get("types") or {}
    print(
        "TYPES=count %s closure %s roots %s unresolved %s status %s"
        % (
            types.get("count"),
            types.get("closure_depth"),
            types.get("roots"),
            len(types.get("unresolved_codes") or []),
            types.get("status"),
        )
    )
    codes = [c for c in (result.get("degradations") or []) if c not in IGNORED_CODES]
    print("DEGRADATIONS=%s" % (",".join(codes) if codes else "-"))
    fit = result.get("generator_fit") or {}
    print("GENERATOR_FIT=%s reason=%s" % ("direct" if fit.get("call_gen_direct") else "needs_work", fit.get("reason")))
    route = result.get("route") or {}
    print("ROUTE=%s" % route.get("primary"))
    print("ROUTE_REASON=%s" % route.get("reason"))
    for idx, step in enumerate(route.get("next_steps") or [], 1):
        print("NEXT_%d=%s" % (idx, step))
    for warning in result.get("warnings") or []:
        print("WARNING=%s" % warning)
    print("ELAPSED_MS=%s" % result.get("elapsed_ms"))


def print_scan(summary: dict) -> None:
    print("SCAN_ROOT=%s" % summary["root"])
    print("SCAN_TOTAL_FOUND=%d" % summary["total_found"])
    print("SCAN_AUDITED=%d (limit %d)" % (summary["total_audited"], summary["limit"]))
    for name in sorted(summary["counts"]):
        print("SCAN_%-24s=%d" % (name, summary["counts"][name]))
    for item in summary["results"]:
        conn = item.get("connector") or {}
        bit = item.get("bitness") or {}
        print(
            "ROW %-24s terms=%-3s slots=%-3s bits=%-3s ms=%-6s %s"
            % (
                item.get("verdict"),
                conn.get("terminal_count", "-"),
                conn.get("slot_count", "-"),
                bit.get("host_bits", "-"),
                item.get("elapsed_ms"),
                Path(item.get("input", "")).name,
            )
        )
    print("SCAN_BLOCKED=%d" % summary["blocked"])


def exit_code_for(result: dict) -> int:
    if result.get("status") == "UNSUPPORTED":
        return EXIT_UNSUPPORTED
    verdict = result.get("verdict") or ""
    if verdict.startswith("BLOCKED_") or verdict in ("ERROR", "UNSUPPORTED"):
        return EXIT_BLOCKED
    return EXIT_OK


def exit_code_for_scan(summary: dict) -> int:
    if summary.get("blocked"):
        return EXIT_BLOCKED
    verdicts = set(summary.get("counts") or {})
    if verdicts & {"ERROR", "UNSUPPORTED"}:
        return EXIT_BLOCKED
    return EXIT_OK


# --------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vilib_audit.py",
        description="判定 vi.lib VI 能否文件级调用（零 COM，只读）",
    )
    parser.add_argument("vi", nargs="?", help="单个 .vi/.ctl 路径；与 --scan 二选一")
    parser.add_argument("--scan", metavar="DIR", default=None, help="递归扫描目录下的 .vi")
    parser.add_argument("--limit", type=int, default=DEFAULT_SCAN_LIMIT, help="扫描上限（默认 50）")
    parser.add_argument("--depth", type=int, default=1, help="依赖闭包深度 0-3（默认 1）")
    parser.add_argument("--no-types", action="store_true", help="跳过类型闭包（types.status=SKIPPED）")
    parser.add_argument("--labview-dir", default=None, help="LabVIEW 安装根（默认自动探测/环境变量）")
    parser.add_argument("--json", action="store_true", help="输出 JSON（stdout，ASCII 转义）")
    parser.add_argument("-o", "--out", default=None, help="JSON 写到文件（utf-8，非 ASCII 原样）")
    parser.add_argument("--keep", action="store_true", help="保留解包临时目录（调试用）")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.scan and args.vi:
        parser.error("--scan 与单个 VI 参数不能同时使用")
    if not args.scan and not args.vi:
        parser.error("需要 <vi 路径> 或 --scan <dir>")
    if not 0 <= args.depth <= MAX_DEPTH:
        parser.error("--depth 取值范围 0..%d" % MAX_DEPTH)
    if args.limit <= 0:
        parser.error("--limit 必须为正整数")

    lv_dir = _norm(args.labview_dir) if args.labview_dir else None
    if lv_dir is not None and not lv_dir.is_dir():
        print("ERROR: --labview-dir 不是目录：%s" % lv_dir, file=sys.stderr)
        return EXIT_USAGE
    with_types = not args.no_types

    try:
        if args.scan:
            summary = scan(
                args.scan,
                limit=args.limit,
                lv_dir=lv_dir,
                depth=args.depth,
                with_types=with_types,
            )
            payload: dict = summary
            printer = print_scan
            code = exit_code_for_scan(summary)
        else:
            single = audit(
                args.vi,
                lv_dir=lv_dir,
                depth=args.depth,
                with_types=with_types,
                keep=args.keep,
            )
            payload = single
            printer = print_single
            code = exit_code_for(single)
    except (FileNotFoundError, NotADirectoryError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    except IsADirectoryError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    except vi_ir.Unsupported as exc:
        print("UNSUPPORTED: %s" % exc, file=sys.stderr)
        return EXIT_UNSUPPORTED
    except Exception as exc:  # noqa: BLE001 - CLI 顶层兜底，避免半截 traceback
        print("INTERNAL_ERROR: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return EXIT_INTERNAL

    if args.out:
        out_path = _norm(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.json:
        print(json.dumps(payload, ensure_ascii=True, indent=2))
    else:
        printer(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
