"""North Star 离线验收 Kit：参考实现（ref）+ CSV 对照器（compare）。

只依赖标准库与 ``tools/instr/sim_server.py``（只读 import，不改它）：

- ``ref``：起假仪器读 N 次 → 独立算 mean/std（样本标准差 n-1）→ 参考 JSON；
- ``compare``：VI 侧导出的 ``reading,value`` CSV vs 参考 JSON，按 tol 逐项对照；
- ``northstar_cli.py``（仓库 ``tools/`` 下）：``ref`` / ``compare`` / ``selftest`` 聚合入口。
"""

from __future__ import annotations

__all__ = ["compare", "ref"]
