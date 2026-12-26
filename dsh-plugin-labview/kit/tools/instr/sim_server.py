"""TCP 行协议假仪器：SCPI 应答脚本、错误注入、单命令自测（纯标准库）。

用途（D-002 / D-003）：用户 A 轴有真机，但**没有真机在场时**也要能开发与回归
LabVIEW 侧的 ``visa.*`` 组件与 M3 的数据通路。本模块在 ``127.0.0.1`` 上起一个
行协议（``\\n`` 结尾）SCPI 服务器，行为由 JSON / YAML-lite 应答脚本描述。

设计要点：
- 只绑定回环地址（默认 ``127.0.0.1:5025``，``port=0`` 时自动挑空闲端口）；
- 查询（以 ``?`` 结尾）才回一行；命令（非查询）不回包，符合多数 DMM 的 SCPI 行为；
- 应答模式：``fixed`` / ``increment`` / ``random`` / ``sequence`` / ``counter`` / ``error``；
- 错误注入（一次性）：``timeout``（睡 ``sleep_s`` 后断开）、``bad``（回 ``payload`` 垃圾行）、
  ``disconnect``（直接断开）；``after`` 是"第几条命令后触发"（0=第一条就触发）；
- ``--selftest`` 一条命令完成：自起服务器 → 自连 → 发 10 次查询 → 校验读数与统计 → 关服务。

命令行::

    python -X utf8 tools/instr/sim_server.py --selftest
    python -X utf8 tools/instr/sim_server.py --serve --config sim.json
"""

from __future__ import annotations

import argparse
import json
import random
import re
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:  # 包内导入（pytest / tools/instr_cli.py）
    from . import scpi
except ImportError:  # 直接以脚本运行：python tools/instr/sim_server.py
    import scpi  # type: ignore[no-redef]

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5025

FAILURE_MODES = ("none", "timeout", "bad", "disconnect")
REPLY_MODES = ("fixed", "increment", "random", "sequence", "counter", "error")

CONFIG_KEYS = ("default", "failure", "host", "identity", "port", "responses", "seed")


class SimError(RuntimeError):
    """假仪器的运行/配置错误。"""


class SimConfigError(SimError):
    """应答脚本内容不合法。"""


@dataclass
class FailurePlan:
    """一次性错误注入计划。"""

    mode: str = "none"
    after: int = 0
    sleep_s: float = 0.5
    payload: str = "OVERFLOW"


@dataclass
class SimConfig:
    """假仪器行为配置（可由 JSON / YAML-lite 文本构造）。"""

    identity: str = "SIM,DMM,1.0"
    default: str = "0"
    seed: int = 1234
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    responses: dict[str, dict[str, Any]] = field(default_factory=dict)
    failure: FailurePlan = field(default_factory=FailurePlan)


def _split_top(text: str) -> list[str]:
    """按顶层逗号切分（忽略 ``{}``/``[]`` 内部与引号内的逗号）。"""
    parts: list[str] = []
    buffer: list[str] = []
    depth = 0
    quote = ""
    for char in text:
        if quote:
            buffer.append(char)
            if char == quote:
                quote = ""
            continue
        if char in "\"'":
            quote = char
            buffer.append(char)
            continue
        if char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(buffer))
            buffer = []
            continue
        buffer.append(char)
    parts.append("".join(buffer))
    return [part.strip() for part in parts if part.strip()]


def coerce_scalar(text: str) -> Any:
    """把配置里的标量文本转成 Python 值（引号/布尔/None/整数/浮点/列表）。"""
    raw = text.strip()
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        return [] if not inner else [coerce_scalar(part) for part in _split_top(inner)]
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    low = raw.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("null", "none", "~", ""):
        return None
    try:
        return int(raw, 0)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def _parse_flow_map(text: str) -> dict[str, Any]:
    """解析 ``{mode: increment, start: 1.0}`` 这类内联映射。"""
    inner = text.strip()
    if not (inner.startswith("{") and inner.endswith("}")):
        raise SimConfigError(f"内联映射必须用 {{...}} 包裹：{text!r}")
    body = inner[1:-1].strip()
    if not body:
        return {}
    out: dict[str, Any] = {}
    for item in _split_top(body):
        key, sep, value = item.partition(":")
        if not sep:
            raise SimConfigError(f"内联映射项缺少冒号：{item!r}")
        out[key.strip().strip("\"'")] = coerce_scalar(value)
    return out


_LINE_KEY = re.compile(r"^(\s*)(\S.*?):(?:\s+(.*))?$")


def _parse_yaml_lite(text: str) -> dict[str, Any]:
    """解析 YAML 的一个受控子集：一层嵌套 + 内联映射/列表 + 行首注释。"""
    root: dict[str, Any] = {}
    current: dict[str, Any] | None = None
    for line_no, raw_line in enumerate(text.splitlines(), 1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        match = _LINE_KEY.match(raw_line)
        if not match:
            raise SimConfigError(f"YAML-lite 第 {line_no} 行无法解析：{raw_line!r}")
        indent, key, value = match.group(1), match.group(2).strip(), match.group(3)
        key = key.strip("\"'")
        if "\t" in indent:
            raise SimConfigError(f"YAML-lite 第 {line_no} 行使用制表符缩进：{raw_line!r}")
        if not indent:
            if value is None or not value.strip():
                current = root.setdefault(key, {})
                if not isinstance(current, dict):
                    raise SimConfigError(f"第 {line_no} 行：键 {key!r} 重复定义为标量")
            else:
                root[key] = coerce_scalar(value)
                current = None
            continue
        if len(indent) > 2:
            raise SimConfigError(f"YAML-lite 只支持一层缩进（第 {line_no} 行）")
        if current is None:
            raise SimConfigError(f"第 {line_no} 行缩进缺少父键")
        body = (value or "").strip()
        if body.startswith("{"):
            current[key] = _parse_flow_map(body)
        elif not body:
            current[key] = {}
        else:
            current[key] = coerce_scalar(body)
    return root


def _parse_json_loose(text: str) -> dict[str, Any]:
    """解析 JSON，容忍行首 ``#``/``//`` 注释与尾随逗号。"""
    kept = [
        line
        for line in text.splitlines()
        if not line.lstrip().startswith("#") and not line.lstrip().startswith("//")
    ]
    body = re.sub(r",(\s*[}\]])", r"\1", "\n".join(kept))
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise SimConfigError(f"JSON 解析失败：{exc}") from None
    return data


def load_config_text(text: str) -> SimConfig:
    """从 JSON 或 YAML-lite 文本构造 :class:`SimConfig`。"""
    stripped = text.lstrip()
    if not stripped:
        raise SimConfigError("配置文本为空")
    data = _parse_json_loose(stripped) if stripped.startswith("{") else _parse_yaml_lite(text)
    return config_from_mapping(data)


def load_config(path: str | Path) -> SimConfig:
    """读取配置文件（UTF-8，容忍 BOM），自动识别 JSON / YAML-lite。"""
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SimConfigError(f"读取配置失败 {file_path}：{exc}") from None
    return load_config_text(text)


def config_from_mapping(data: Any) -> SimConfig:
    """校验并转换配置映射。未知键/未知模式一律报错（早失败胜过静默错）。"""
    if not isinstance(data, dict):
        raise SimConfigError(f"配置根必须是映射，得到 {type(data).__name__}")
    unknown = sorted(set(data) - set(CONFIG_KEYS))
    if unknown:
        raise SimConfigError(
            f"未知配置键：{', '.join(unknown)}（允许：{', '.join(CONFIG_KEYS)}）"
        )
    config = SimConfig()
    if "identity" in data:
        identity = str(data["identity"])
        if not identity:
            raise SimConfigError("identity 不能为空")
        config.identity = identity
    if "default" in data:
        default = data["default"]
        config.default = "" if default is None else str(default)
    if "seed" in data:
        try:
            config.seed = int(data["seed"])
        except (TypeError, ValueError):
            raise SimConfigError(f"seed 需要整数，得到 {data['seed']!r}") from None
    if "host" in data:
        config.host = str(data["host"])
    if "port" in data:
        try:
            config.port = int(data["port"])
        except (TypeError, ValueError):
            raise SimConfigError(f"port 需要整数，得到 {data['port']!r}") from None
        if not 0 <= config.port <= 65535:
            raise SimConfigError(f"port 超出 0..65535：{config.port}")
    if "failure" in data:
        config.failure = _failure_from_mapping(data["failure"])
    if "responses" in data:
        config.responses = _responses_from_mapping(data["responses"])
    return config


def _failure_from_mapping(data: Any) -> FailurePlan:
    if not isinstance(data, dict):
        raise SimConfigError(f"failure 需要映射，得到 {type(data).__name__}")
    allowed = {"mode", "after", "sleep_s", "payload"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise SimConfigError(f"failure 未知键：{', '.join(unknown)}")
    mode = str(data.get("mode", "none")).lower()
    if mode not in FAILURE_MODES:
        raise SimConfigError(f"failure.mode 只支持 {', '.join(FAILURE_MODES)}：{mode!r}")
    plan = FailurePlan(mode=mode)
    if "after" in data:
        try:
            plan.after = int(data["after"])
        except (TypeError, ValueError):
            raise SimConfigError(f"failure.after 需要整数：{data['after']!r}") from None
        if plan.after < 0:
            raise SimConfigError(f"failure.after 不能为负：{plan.after}")
    if "sleep_s" in data:
        try:
            plan.sleep_s = float(data["sleep_s"])
        except (TypeError, ValueError):
            raise SimConfigError(f"failure.sleep_s 需要数值：{data['sleep_s']!r}") from None
        if plan.sleep_s < 0:
            raise SimConfigError(f"failure.sleep_s 不能为负：{plan.sleep_s}")
    if "payload" in data:
        plan.payload = str(data["payload"])
    return plan


def _responses_from_mapping(data: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(data, dict):
        raise SimConfigError(f"responses 需要映射，得到 {type(data).__name__}")
    out: dict[str, dict[str, Any]] = {}
    for command, spec in data.items():
        if not isinstance(spec, dict):
            raise SimConfigError(f"responses[{command!r}] 需要映射，得到 {type(spec).__name__}")
        out[str(command).strip().upper()] = _response_spec(command, spec)
    return out


def _response_spec(command: str, spec: dict[str, Any]) -> dict[str, Any]:
    mode = str(spec.get("mode", "fixed")).lower()
    if mode not in REPLY_MODES:
        raise SimConfigError(
            f"responses[{command!r}].mode 只支持 {', '.join(REPLY_MODES)}：{mode!r}"
        )
    clean: dict[str, Any] = {"mode": mode}

    def number(name: str, default: float) -> float:
        if name not in spec:
            return default
        try:
            return float(spec[name])
        except (TypeError, ValueError):
            raise SimConfigError(
                f"responses[{command!r}].{name} 需要数值：{spec[name]!r}"
            ) from None

    if mode == "fixed":
        if "value" not in spec:
            raise SimConfigError(f"responses[{command!r}] fixed 模式缺少 value")
        clean["value"] = spec["value"]
    elif mode == "increment":
        clean["start"] = number("start", 0.0)
        clean["step"] = number("step", 1.0)
        if spec.get("wrap") is not None:
            try:
                wrap = int(spec["wrap"])
            except (TypeError, ValueError):
                raise SimConfigError(
                    f"responses[{command!r}].wrap 需要整数：{spec['wrap']!r}"
                ) from None
            if wrap <= 0:
                raise SimConfigError(f"responses[{command!r}].wrap 必须为正：{wrap}")
            clean["wrap"] = wrap
    elif mode == "random":
        clean["low"] = number("low", 0.0)
        clean["high"] = number("high", 1.0)
        if clean["low"] > clean["high"]:
            raise SimConfigError(f"responses[{command!r}] random 的 low>high")
    elif mode == "sequence":
        values = spec.get("values")
        if not isinstance(values, list) or not values:
            raise SimConfigError(f"responses[{command!r}] sequence 需要非空 values 列表")
        clean["values"] = values
    elif mode == "error":
        clean["reply"] = str(spec.get("reply", "-113,Undefined header"))
    return clean


class SimServer:
    """行协议假仪器服务器（线程版，``start()/stop()`` 可反复开关）。"""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        config: SimConfig | None = None,
        *,
        verbose: bool = False,
    ) -> None:
        self.config = config or SimConfig()
        self.verbose = verbose
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((host, port))
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self.host, self.port = self._sock.getsockname()[:2]
        self.stats: dict[str, int] = {
            "connections": 0,
            "queries": 0,
            "commands": 0,
            "errors": 0,
            "bytes_rx": 0,
            "bytes_tx": 0,
        }
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._accept_thread: threading.Thread | None = None
        self._counters: dict[str, int] = {}
        self._rng = random.Random(self.config.seed)
        self._served = 0
        self._failure_done = False

    # ---- 生命周期 ---------------------------------------------------------
    def start(self) -> SimServer:
        """后台线程里 accept，返回自身（便于 ``with`` 使用）。"""
        if self._accept_thread is not None:
            return self
        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="sim-accept", daemon=True
        )
        self._accept_thread.start()
        return self

    def serve_forever(self) -> None:
        """前台 accept（Ctrl+C 退出，``stop()`` 亦可）。"""
        self._accept_loop()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)
            self._accept_thread = None
        for thread in list(self._threads):
            thread.join(timeout=1.0)
        self._threads.clear()

    def __enter__(self) -> SimServer:
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()

    def snapshot(self) -> dict[str, Any]:
        """当前统计快照（加锁拷贝）。"""
        with self._lock:
            return {"host": self.host, "port": self.port, **dict(self.stats)}

    # ---- 内部 -------------------------------------------------------------
    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _addr = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            thread = threading.Thread(target=self._handle, args=(conn,), daemon=True)
            with self._lock:
                self._threads.append(thread)
            thread.start()

    def _handle(self, conn: socket.socket) -> None:
        with self._lock:
            self.stats["connections"] += 1
        conn.settimeout(1.0)
        buffer = b""
        try:
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(4096)
                except TimeoutError:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                with self._lock:
                    self.stats["bytes_rx"] += len(chunk)
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not self._service(conn, line):
                        return
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _inject_mode(self) -> str:
        """返回本条命令要注入的失败模式（一次性）。"""
        with self._lock:
            if self._failure_done or self.config.failure.mode == "none":
                return "none"
            self._served += 1
            if self._served <= self.config.failure.after:
                return "none"
            self._failure_done = True
            return self.config.failure.mode

    def _service(self, conn: socket.socket, line: bytes) -> bool:
        text = line.decode("utf-8", errors="replace").strip()
        if not text:
            return True
        mode = self._inject_mode()
        if mode == "timeout":
            time.sleep(self.config.failure.sleep_s)
            return False
        if mode == "disconnect":
            return False
        if mode == "bad":
            with self._lock:
                self.stats["errors"] += 1
            return self._send(conn, self.config.failure.payload)
        command = text.upper()
        if command.endswith("?"):
            with self._lock:
                self.stats["queries"] += 1
            return self._send(conn, self._reply_for(command))
        with self._lock:
            self.stats["commands"] += 1
        if self.verbose:
            print(f"[sim] command {command}", file=sys.stderr)
        return True

    def _send(self, conn: socket.socket, payload: str) -> bool:
        data = payload.encode("utf-8", errors="replace") + b"\n"
        try:
            conn.sendall(data)
        except OSError:
            return False
        with self._lock:
            self.stats["bytes_tx"] += len(data)
        if self.verbose:
            print(f"[sim] -> {payload}", file=sys.stderr)
        return True

    def _reply_for(self, command: str) -> str:
        if command in self.config.responses:
            return self._scripted_reply(command)
        if command.lstrip(":") == "SYST:ERR?":
            return "0,No error"
        if command == "*IDN?":
            return self.config.identity
        return self.config.default

    def _scripted_reply(self, command: str) -> str:
        spec = self.config.responses[command]
        with self._lock:
            counter = self._counters.get(command, 0)
            self._counters[command] = counter + 1
        mode = spec["mode"]
        if mode == "fixed":
            return str(spec["value"])
        if mode == "counter":
            return str(counter)
        if mode == "error":
            with self._lock:
                self.stats["errors"] += 1
            return str(spec.get("reply", "-113,Undefined header"))
        if mode == "increment":
            value = spec["start"] + spec["step"] * counter
            wrap = spec.get("wrap")
            if wrap:
                value %= wrap
            return f"{value:g}"
        if mode == "random":
            with self._lock:
                return f"{self._rng.uniform(spec['low'], spec['high']):g}"
        if mode == "sequence":
            values = spec["values"]
            return str(values[counter % len(values)])
        raise SimError(f"未知应答模式 {mode!r}")


class LineClient:
    """与假仪器对话的最小行协议客户端（测试与 ``instr_cli query`` 共用）。"""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        timeout: float = 2.0,
    ) -> None:
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._buffer = b""
        self.host, self.port = host, port

    def send(self, command: str) -> None:
        text = command.strip()
        if not text:
            raise SimError("命令为空")
        try:
            self._sock.sendall(text.encode("utf-8") + b"\n")
        except OSError as exc:
            raise SimError(f"发送失败：{exc}") from None

    def recv_line(self) -> str:
        while b"\n" not in self._buffer:
            try:
                chunk = self._sock.recv(4096)
            except TimeoutError:
                raise
            except OSError as exc:
                raise SimError(f"接收失败：{exc}") from None
            if not chunk:
                raise SimError("连接被对端关闭")
            self._buffer += chunk
        line, self._buffer = self._buffer.split(b"\n", 1)
        return line.decode("utf-8", errors="replace").rstrip("\r")

    def query(self, command: str) -> str:
        self.send(command)
        return self.recv_line()

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass

    def __enter__(self) -> LineClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _selftest_checks() -> tuple[list[tuple[str, bool, str]], dict[str, Any]]:
    """执行自测，返回 (检查项列表, 统计信息)。"""
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        checks.append((name, bool(cond), detail))

    config = SimConfig(
        identity="SIM,DMM,1.0",
        responses={":MEAS:VOLT:DC?": {"mode": "increment", "start": 1.0, "step": 0.5}},
    )
    with SimServer(port=0, config=config) as server, LineClient(
        server.host, server.port, timeout=2.0
    ) as client:
        check("server bound", server.port > 0, f"{server.host}:{server.port}")
        identity = client.query("*IDN?")
        check("identity", identity == "SIM,DMM,1.0", identity)
        values = [float(client.query(":MEAS:VOLT:DC?")) for _ in range(10)]
        expected = [1.0 + 0.5 * index for index in range(10)]
        check("10 readings", values == expected, str(values))
        stats = scpi.summary(values)
        check("summary n=10", stats["n"] == 10, str(stats))
        check("mean=3.25", stats["mean"] is not None and abs(stats["mean"] - 3.25) < 1e-9, str(stats["mean"]))
        check("std>0", stats["std"] is not None and stats["std"] > 0, str(stats["std"]))
        check("min/max", stats["min"] == 1.0 and stats["max"] == 5.5, f"{stats['min']}/{stats['max']}")
        snapshot = server.snapshot()
        check("queries counted", snapshot["queries"] == 11, str(snapshot))
        check("bytes_tx>0", snapshot["bytes_tx"] > 0, str(snapshot["bytes_tx"]))

    bad_config = SimConfig(failure=FailurePlan(mode="bad", after=0))
    with SimServer(port=0, config=bad_config) as server, LineClient(
        server.host, server.port, timeout=2.0
    ) as client:
        reply = client.query(":MEAS:VOLT:DC?")
        check("bad injection", reply == "OVERFLOW", reply)
        second = client.query("*IDN?")
        check("bad is one-shot", second == "SIM,DMM,1.0", second)

    disconnect_config = SimConfig(failure=FailurePlan(mode="disconnect", after=0))
    with SimServer(port=0, config=disconnect_config) as server, LineClient(
        server.host, server.port, timeout=2.0
    ) as client:
        raised = False
        try:
            client.query("*IDN?")
        except SimError:
            raised = True
        check("disconnect injection", raised, "SimError raised")

    timeout_config = SimConfig(failure=FailurePlan(mode="timeout", after=0, sleep_s=0.5))
    with SimServer(port=0, config=timeout_config) as server, LineClient(
        server.host, server.port, timeout=0.1
    ) as client:
        started = time.monotonic()
        timed_out = False
        try:
            client.query("*IDN?")
        except TimeoutError:
            timed_out = True
        elapsed = time.monotonic() - started
        check("timeout injection", timed_out, f"{elapsed:.2f}s")

    yaml_config = load_config_text(
        "\n".join(
            [
                "identity: SIM,YAML,1.0",
                "responses:",
                "  :MEAS:VOLT:DC?: {mode: sequence, values: [2, 4]}",
            ]
        )
    )
    check(
        "yaml-lite config",
        yaml_config.identity == "SIM,YAML,1.0"
        and yaml_config.responses[":MEAS:VOLT:DC?"]["mode"] == "sequence",
        str(yaml_config),
    )
    return checks, {"checks": len(checks)}


def selftest() -> int:
    """自测入口：起服务 → 自连 → 10 次查询 → 校验统计/错误注入 → 打印结论。"""
    started = time.monotonic()
    checks, extra = _selftest_checks()
    failed = [(name, detail) for name, ok, detail in checks if not ok]
    for name, ok, detail in checks:
        mark = "PASS" if ok else "FAIL"
        suffix = f" ({detail})" if detail else ""
        print(f"  [{mark}] {name}{suffix}")
    total = len(checks)
    passed = total - len(failed)
    elapsed = time.monotonic() - started
    verdict = "PASS" if not failed else "FAIL"
    print(f"SIM_SERVER_SELFTEST={verdict} {passed}/{total} ({elapsed:.2f}s) keys={extra}")
    return 0 if not failed else 1


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sim_server.py",
        description="A 轴 TCP 行协议假仪器（127.0.0.1，默认端口 5025）",
    )
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--config", help="应答脚本（JSON 或 YAML-lite）")
    parser.add_argument("--selftest", action="store_true", help="起服务→自连→10 次查询→关服务")
    parser.add_argument("--serve", action="store_true", help="前台长期服务（默认）")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    config = load_config(args.config) if args.config else SimConfig()
    if args.config:
        config.host, config.port = args.host, args.port
    with SimServer(host=config.host, port=config.port, config=config, verbose=args.verbose) as server:
        print(
            f"SIM_SERVER_READY host={server.host} port={server.port} "
            f"identity={config.identity}",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("SIM_SERVER_STOPPED (Ctrl+C)", flush=True)
        finally:
            print(f"SIM_SERVER_STATS {json.dumps(server.snapshot(), ensure_ascii=False)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
