# 组件库规范 v0（M3 keystone 设计稿）

> 目的：把"VISA / Python / 文件 / 统计"这些**难点节点**固化成可复用的"能力单元 VI"，让生成层只做接线与结构。
> 状态：设计稿（Lead）。M3 落地时按本文件实现；实现前任何偏离先改本文件。
> 依据：`docs\MASTER_PLAN_v2_zh.md` §1/§3/§4；`docs\review\B_history_and_mechanisms.md` 子VI 链接机制（M12/M13）。

---

## 1. 为什么需要组件库（一句话）

LabVIEW 里真正难的节点（VISA、Python Node、CLFN、DAQmx）各有独立的 heap 语义，逐类逆向 1–2 周且随版本漂移；
而这些节点都是**接口**——做一次、用一万次。**AI 生成的是胶水代码（接线/结构/参数/错误处理），不是节点本身。**

---

## 2. 目录与文件

```
D:\labviewAI\
  components\                     # 组件库（新增，M3）
    registry.json                 # 唯一索引（生成器只读它，防幻觉）
    README.md                     # 人读版：怎么加组件、怎么回归
    vi\                           # 组件 VI（.vi）
      visa\  python\  file\  util\
    golden\                       # 每个组件的 BDHb/FPHb sha256
    tests\                        # 每个组件的最小 test bench VI（可选，M4）
  gen\verify\expectations\        # 用例期望值（M1 已建）
  gen\verify\golden\              # 回归 golden（M1 已建）
```

**约束**：`components\` 与 `gen\scripts\` 平级；组件 VI 是**源资产**，入 git（体积小）；租户产物仍进 `gen\out\`（不入库）。

---

## 3. registry.json schema

```json
{
  "schema_version": 1,
  "generated_at": "2026-10-22T00:00:00+08:00",
  "components": [
    {
      "id": "visa.open",
      "name_zh": "VISA 打开会话",
      "category": "visa",
      "vi_path": "components/vi/visa/visa_open.vi",
      "connector": "4x2x2x4",              // 连接器端子配置（含 error in/out）
      "terminals": [
        {"name": "resource",  "dir": "in",  "type": "String",  "required": true},
        {"name": "baud",      "dir": "in",  "type": "I32",     "required": false, "default": 9600},
        {"name": "session",   "dir": "out", "type": "VISA Refnum"},
        {"name": "error in",  "dir": "in",  "type": "Error Cluster", "required": false},
        {"name": "error out", "dir": "out", "type": "Error Cluster"}
      ],
      "depends_on": ["ni-visa>=2024"],     // 运行时依赖（驱动/包）
      "lv_version": ">=2020",
      "golden": "components/golden/visa.open.sha256",
      "examples": ["TCPIP::127.0.0.1::5025::SOCKET"],
      "risks": ["32 位宿主需 32 位 VISA 运行时"],
      "verified": {"level": "L2", "at": "2026-10-22", "evidence": "docs/review/M3_result.md#visa.open"}
    }
  ]
}
```

**生成器契约**：生成时必须校验
1. 组件 `id` 在 registry 中（否则拒绝生成，报 `UNKNOWN_COMPONENT`）；
2. 所有 `required` 端子都接线（否则 `UNWIRED_TERMINAL`）；
3. 端子类型匹配（否则 `TYPE_MISMATCH`，带期望/实际类型）；
4. `depends_on` 的运行时依赖满足（否则 `MISSING_RUNTIME`，给出安装提示）。

---

## 4. 组件清单 v0（30 个，按优先级）

### 4.1 P0（M3 必须，6 个）
| id | 说明 | 依赖 | 备注 |
|---|---|---|---|
| `util.wait_ms` | 等待 ms | 无 | 最简组件，用来先打通"组件调用"全链路 |
| `file.write_text` | 写文本（含创建目录） | 无 | 替代现有 file_gen 的硬编码 |
| `file.read_text` | 读文本 | 无 | |
| `util.elapsed_ms` | 计算耗时 | 无 | 演示 error cluster 串联 |
| `python.exec_capture` | System Exec 执行命令并捕获 stdout | 无 | **B 轴 MVP 的关键** |
| `python.exec_json` | 执行并 JSON 解析回 LabVIEW 数据 | 同上 | 示例：`python -c "import json;print(json.dumps(...))"` |

### 4.2 P1（M4 互操作，8 个）
| id | 说明 |
|---|---|
| `visa.open` / `visa.write` / `visa.read` / `visa.close` | SCPI 四件套（serial/USB-TMC/GPIB/TCPIP-SOCKET） |
| `visa.query` | write+read 组合（省两次接线） |
| `visa.set_timeout` | 超时设置（否则读操作挂死） |
| `file.write_csv` / `file.read_csv` | 参数化分隔符/行列/表头 |
| `net.tcp_send_recv` | 不依赖 VISA 的兜底通道 |

### 4.3 P2（后续，按需加，上限 ~60 个）
DAQmx（`daqmx.create_task/start/read/stop`）、`file.read_binary`、`file.append`、`string.format`、`string.parse_number`、`array.stats`（mean/std/min/max）、`struct.cluster_ops`、`timing.timed_loop`、`error.clear`、`error.to_string`。

---

## 5. 组件 VI 的制作规范（谁来做、怎么验）

1. **制作**：GUI 手工搭（最稳）或从模板生成后手工修正；每个组件 **单一职责**、`error in/out` 首尾贯穿、无对话框、无用户交互。
2. **命名**：`<category>_<verb>`（`visa_open.vi`），FP 上放一个说明字符串控件（组件用途 + 示例）。
3. **校验门禁（每个组件必须过）**：
   - `L1`：`.vi` 能被 pylabview 回提取，`main.xml` + 关键块齐套；
   - `L2`：LabVIEW 加载无 broken（`LabVIEWCLI -Operation MassCompile` 或 COM 加载）；
   - `L3`：用一个 test bench VI 跑真实输入并断言输出（写进 `components\tests\`）；
   - `golden`：BDHb/FPHb sha256 入 `components\golden\`。
4. **登记**：`registry.json` 一条 + `README.md` 一行；`verified` 字段必须填（未验证 = L0，禁止被生成器使用）。

---

## 6. 生成器如何消费组件（接口草案）

```python
# gen\scripts\components.py（M3 新增；"已落地"= 在本仓库可跑、有回归用例）
def load_registry() -> dict                      # 已落地
def get(component_id: str) -> Component          # 已落地（find_component）
def validate(plan: dict) -> list[Issue]          # 已落地（validate_component：UNKNOWN_COMPONENT/UNWIRED_TERMINAL/TYPE_MISMATCH/MISSING_RUNTIME）
def gate(component_id) -> dict                   # 已落地（D-010 双门禁：verified is True 且 golden 存在）
def place(ir_node) -> BuildStep                  # 门禁已落地；实例化仍需 G2（未过门禁 rc=7 / 过门禁但无 LV rc=6）
def emit(component_id) -> str                    # 同上
```

- `gate` 是**离线可判定**的门禁：`verified is True`（不接受 `"true"`/`1`）、`golden` 非空且文件存在、组件 VI 文件存在 → 任一不满足即 `GateBlocked`（CLI `gate <id>` 体检，rc=4；`place` rc=7）。证据见 `tests\L0\test_components.py` 的 4 个 D-010 用例。

- 生成阶段 1（接线）：读取 IR，逐个 `place`，返回占位节点（uid 待分配）；
- 生成阶段 2（连线）：按 IR 的 wires 表连线（复用现有 `wire` 逻辑 + 黄金线表规范化）；
- 生成阶段 3（验证）：L1 回提取 → golden → L2 加载 → L3 运行。

**IR 草案**（供 planner 用，M6 才需要完整版）：
```json
{"goal": "...", "nodes": [{"id": "n1", "component": "visa.open", "args": {"resource": "TCPIP::127.0.0.1::5025::SOCKET"}}],
 "wires": [["n1.session", "n2.session"]], "structure": {"type": "for", "count": 10}, "tests": {...}}
```

---

## 7. M3 任务分解（依赖顺序，交给子代理）

| 子任务 | 内容 | 依赖 | 验收 |
|---|---|---|---|
| M3-a | **CONP 递归导入 + 任意端子子VI 调用**（技术风险最高，时间盒 2 天） | 无 | 生成一个调 `vi.lib` VI 的 VI，L1+L2 通过 |
| M3-b | 组件库骨架 + registry + `components.py` 校验器 | M3-a（若失败则用"手工组件库"兜底路径继续） | 校验器 4 类错误可复现 |
| M3-c | 文件能力参数化（分隔符/行列/追加/CSV/二进制） | 无 | ≥3 个新回归用例 |
| M3-d | 调用链 + error cluster 串联 + 多 VI 嵌套 | M3-a | ≥2 个用例 |
| M4-a | `python.exec_capture/exec_json` 两条组件 + S2 spike | M3-b | 端到端 PASS + 错误路径用例 |
| M4-b | VISA SCPI 四件套 + S1 spike（虚拟仪器） | M3-b + NI-VISA | 10 次读数 → 统计 → CSV 全链路 PASS |

**兜底**：M3-a 若 2 天不通 → 走"手工组件库"（GUI 搭 6 个 P0 组件，1–2 天）+ 生成层只做接线；M4 不受影响。

---

## 8. 风险

| 风险 | 缓解 |
|---|---|
| 组件粒度失控（每需求一个组件） | 能力级粒度 + 上限 60 + registry 评审 |
| 32 位宿主限制 VISA/Python 可用版本 | 组件 `depends_on` 显式声明；install 提示由 `env_report.py --check` 给 |
| 组件 VI 本身 broken 却登记成功 | `verified` 字段 + L2 门禁 + golden |
| 生成器绕过 registry 直接调 vi.lib | 生成器只允许两种节点：**已登记组件** 或 **已支持的原语**；其余报 `UNKNOWN_COMPONENT` |

## 9. M4-a 的落地形态：**包装型组件 VI**（不复制 NI 代码）

前面几轮已确认两条硬约束：
1. 连接器（`conPane` / `ConnectionDCO`）**不能在文件级新建**，只能在有同 `(Pattern, conId)` 的模板上复制（R12）；
2. NI `vi.lib` 的 VI **不允许入库分发**（D-033），所以"把 donor 复制成组件 VI"这条路不通。

因此 M4-a 采用的是**包装型组件 VI**：

| 层 | 内容 | 证据/工具 |
|---|---|---|
| 外形 | 从 `gen\templates\sub_add_template.vi`（或采样到的同构模板）出发，控件与端子按 registry 生成 | `fp_newkind_chain`（四 kind 全通）、`fp_assemble` |
| 连接器 | **从同签名的采样 VI 复制** `(Pattern, conId)` 与 `cons` 槽位；签名已在 `components/samples.json` 有 11 条真实证据 | `tools/samples.py`、`fp_assemble.index_shift` 等 |
| 行为 | 单一 **调用节点** 指向 vi.lib 原 VI（运行期链接，不是复制），端子与包外 VI 一一对应 | `gen/scripts/call_plan.py` + `subvi_gen`（N 端子已支持 ≥4） |
| 验证 | L1：回提取结构与签名一致；L3（真机）：`build_gate()` + `save_vi` 后读回、再 `RunVI` 比对 | `tools/comp_fab.py`、`gate` |

这样既绕开连接器新建、也不复制 NI 代码：仓库里只有我们自己写的包装 VI（几 KB），运行时链接到用户本机的 vi.lib。

**尚未验证的前置**：包装 VI 的调用节点在保存后是否保留 vi.lib 链接（`<vilib>` 路径）。这条只能在 G2 真机上看（`save_vi` 后重新提取，检查 `LIvi` 仍是 `<vilib>` 而不是绝对路径）。
