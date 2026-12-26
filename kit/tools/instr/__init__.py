"""A 轴离线工具包：SCPI 命令层、TCP 假仪器、VISA 运行时只读探测。

本包**只用标准库**，不做任何 I/O 副作用：
- ``scpi``：命令构造/响应解析/块分帧/统计（纯函数）；
- ``sim_server``：127.0.0.1 上的行协议假仪器（含 --selftest 与错误注入）；
- ``visa_probe``：只读探测 32 位 VISA 运行时与 Python 位数（不加载 DLL、不启 COM）。

命令行入口在 ``tools/instr_cli.py``；测试在 ``tests/L0/test_scpi.py`` 与
``tests/L0/test_sim_server.py``。设计背景见 ``docs/review/A_AXIS_result.md``。
"""

from __future__ import annotations

__all__ = ["scpi", "sim_server", "visa_probe"]
