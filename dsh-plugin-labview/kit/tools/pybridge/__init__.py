"""pybridge：LabVIEW ↔ Python 的离线契约层（D-003，System Exec 调 Python）。

公开 API::

    from pybridge import contract, cmdline, runner

    runner.run_python("ops.py", {"a": 1, "b": 2})        # → 契约响应 dict
    cmdline.build_command("ops.py", '{"v":1,...}')        # → System Exec 命令行
    contract.encode_request({"v": 1, "op": "add", "args": {"a": 1, "b": 2}})

命令行入口：`python -X utf8 tools/pybridge_cli.py {run,emit-cmd,selftest}`。
"""

from __future__ import annotations

from . import cmdline, contract, runner

__all__ = ["cmdline", "contract", "runner"]
__version__ = "1.0.0"
