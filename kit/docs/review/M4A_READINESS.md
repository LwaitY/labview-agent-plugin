# M4-a 就绪矩阵：组件 VI 前面板能离线造到什么程度

> 2026-11-04｜依据：`tools/fp_newkind_chain.py` 实测 + `components/registry.json` 19 组件端子表
> 结论只到**文件级**（能生成、能读回）；能不能被 LabVIEW 加载/运行仍需真机（D-036）。

## 1. 链路实测：哪些控件类型能离线造

命令：`python -X utf8 tools\fp_newkind_chain.py --kind <K> --label <名> --out gen\tmp\m4a\<K>`

| vi_ir kind | 结果 | 说明 |
|---|---|---|
| `Boolean` | ✅ `FP_NEWKIND=OK` | donor `System Exec.vi` 的 `run minimized? (F)` |
| `String` | ✅ OK | donor `System Exec.vi` 的 `standard output` |
| `Path` | ✅ OK | donor `System Exec.vi` 的 `working directory` |
| `NumUInt32` | ✅ OK | donor `Easy VISA Read.vi` 的 `bytes to read (1024)` |
| `NumFloat64` | ✅（骨架原生） | 不需要追加类型 |
| `Cluster` | ⚠️ 列出但未验证 | error 簇要连 3 个子类型一起追加（`type_append` 记 4 个 TopLevel 索引），风险高于标量 |
| `NumInt32` | ✅ OK | donor 必须是**有 I32 控件**的 VI：`Utility/file.llb/Read Characters From File.vi`（`start of read offset (chars.:0)`、`number of characters (all:-1)`）。`System Exec.vi` 不行——它的 I32 是指示器/端子 |

## 2. 组件 × 端子类型（registry 词表）

registry 用的是短名（`Bool`/`I32`/`DBL`/`Dbl Array`/`Error Cluster`/`VISA Refnum`/`U16`/`U32`/`Timestamp`），
与 vi_ir 的 kind 有映射（`tools/samples.py::TYPE_MAP`）：`Bool↔Boolean`、`I32↔NumInt32`、`U32↔NumUInt32`、
`U16↔NumUInt16`、`DBL↔NumFloat64`、`Dbl Array↔Array<NumFloat64>`、`Error Cluster↔ErrorCluster`、`VISA Refnum↔Refnum`。

| 组件 | 端子数 | 缺（不能离线造） | 判定 |
|---|---|---|---|
| `python.exec_capture` / `exec_json` | 11 | `Bool` ✅可造 / `I32` ❌ / `U32` ✅ / `Error Cluster` ⚠️ | **卡在 I32 + error 簇** |
| `file.write_text` | 5 | `Bool` ✅ / `String` ✅ / `Path` ✅ | **前面板可造**（连接器需采样） |
| `file.read_text` | 8 | `Bool` ✅ / `String` ✅ / `Path` ✅ / `I32` ❌ | 卡在 I32 |
| `util.wait_ms` | 3 | `I32` ❌ / `Error Cluster` ⚠️ | 卡在 I32 |
| `util.elapsed_ms` | 4 | `Timestamp` ❌（vi.lib 无可靠 donor）/ `I32` ❌ / `Error Cluster` ⚠️ | 最难 |
| `visa.open/write/read/query/close` | 3–9 | `VISA Refnum` ❌（Refnum 控件无 donor 样本） | 卡在 Refnum |
| `file.write_csv/read_csv` | 10/14 | `Dbl Array` ❌（数组控件未验证） | 卡在数组 |
| `net.tcp_send_recv` | 6 | `U16` ❌ / `Error Cluster` ⚠️ | 卡在 U16 |
| `parse.float_list` / `stats.mean` / `visa.measure` | 4–6 | `Dbl Array` ❌ | 卡在数组 |
| `assert.compare` / `string.compare` | 6 | `Bool` ✅ / `DBL` ✅ / `String` ✅ / `Error Cluster` ⚠️ | **只差 error 簇** |

**一句话**：I32 打通后，19 个组件里凡是「标量 + 字符串 + 路径 + 布尔」的组合（`file.write_text`、`file.read_text`、`util.wait_ms`、`assert.compare`、`string.compare`）前面板都可离线造；剩余全部卡在**三类控件：error 簇、数组控件、Refnum/U16/Timestamp**。

## 3. 下一步的性价比排序

| 优先 | 动作 | 为什么值得先做 |
|---|---|---|
| 1 | ~~找 I32 控件 donor~~ **已完成**：`Read Characters From File.vi` → `FP_NEWKIND=OK`，已进 `_DONOR_CANDIDATES` | 解锁 `wait_ms`/`read_text`/`exec_*` 的 I32 端子 |
| 2 | **验证 error 簇**（`Cluster` + 3 子类型） | 几乎每个组件都有 error in/out，是公共前置 |
| 3 | 数组控件（`Dbl Array`） | 解锁 csv/mean/measure 四个 |
| 4 | Refnum / U16 / Timestamp | 各自只服务 1 个组件，最后做 |

## 4. 与真机的关系

`fp_newkind_chain` 产物只在 `gen/tmp/`（NI 内容不入库，D-033）。它证明的是"XML 能拼对且读回一致"；
**连接器仍需从同签名采样复制**（R12/D-032），**保存后 LIvi 是否仍为 `<vilib>` 相对链接**也待 G2。
所以 M4-a 的完成判据不变：组件 VI 能被 `build_gate()` 放行（采样 verified + golden）且真机 `batch` 全绿。

## 5. 本轮修掉的两个工具缺陷（wave-65）

1. **同一 `--out` 不能重跑**：上一轮的提取产物残留 → `FP_NEWKIND=ERROR 找不到唯一的 FPHb XML：…/donor（候选 2 个）`。
   修法：`run()` 每轮先清自己的 `donor/typed/asm` 三个子目录（`shutil.rmtree(..., ignore_errors=True)`）。
2. **NumInt32 没有 donor 候选**：`_DONOR_CANDIDATES` 里没有含 I32 **控件**的 VI，于是 `--kind NumInt32`
   直接 `NO_DONOR_CONTROL`。已补 `Utility/file.llb/Read Characters From File.vi`。
   注意 `System Exec.vi` 不能顶替：它的 I32 是**指示器**，链路要的是**控件**（wave-58 的同类教训）。
