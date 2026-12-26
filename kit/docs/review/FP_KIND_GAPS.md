# FP kind 缺口的实测边界（wave-60）

## 结论

`components/fp_samples.json` 里仍缺两个 kind：`Timestamp` 与 `NumUInt16`。
本轮用 `tools/vi_ir.py` 扫了 vi.lib 找可靠 donor，结果是：

| kind | 扫描范围 | 命中 |
|---|---|---|
| `NumUInt16` | 1194 个名字含 time/port/size/u16 的 VI | 5 条，全在 `vi.lib/addons/analyzer/_vianresshared.llb`（`Sort by:`/`Err Type`/`Result Type`），语义与本项目要的"端口号/超时 ms"无关，但**类型可用** |
| `Timestamp` | 同一批 1194 个 + `Waveform`/`Measure`/`Instr`/`Utility` 下 244 个名字含 wave/trig/analog/tim/date/clock 的 VI | **0 条** |

`Timestamp` 在 vi.lib 里不作为常规前面板控件出现（它是测量/波形数据里的数据类型，不是控件类型），
所以"靠 vi.lib 免 GUI 拿 Timestamp 控件"这条路**走不通**，不是工具问题。

## 两条可选路径（尚未选，需拍板）

1. **GUI 建一张 2 分钟的采样 VI**：`gen/templates/sample_timestamp.vi`，前面板放一个 Timestamp 控件 → 跑
   `tools/fp_samples.py add` 登记。改动最小，`util.elapsed_ms` 的契约不变。
2. **改 `util.elapsed_ms` 的契约**：输出从 `Timestamp` 改为 `NumFloat64`（毫秒数）。这样它与"已可离线构造的
   numeric 家族"一致，不需要任何 GUI 采样；代价是组件语义从"时间戳"变成"毫秒差"，调用方拿不到绝对时间。

  注意 D-016 曾明确"`util.elapsed_ms` 的 Timestamp 不降级为 I32 整数"——这里若改成 `NumFloat64` 毫秒，
  属于**改契约**而不是降级取整，但仍需在 D-016 上追加说明，不能悄悄改。

## NumUInt16 的可用性

analyzer 那 5 个控件类型可用（`Sort by:` / `Err Type` / `Result Type`），可以作为 `net.tcp_send_recv`
端口控件的**类型来源**：`fp_samples.py add` 支持对 vi.lib 原 VI 直接登记（D-033），不需要复制入库。
但它们的**语义名**（`Sort by:`）不适合直接当端口控件用——`fp_newkind_chain` 支持指定 `--label`，
可以把名字改成 `port`，因此这条路技术上可行，待一次链路验证。

## 补记（同日）：U16 样本已登记，但构造链**失败**

- 已登记：`tools/fp_samples.py add --vi "...\addons\analyzer\_vianresshared.llb\VIAnRes Export ASCII or HTML.vi"
  --kind NumUInt16 --direction input --control-name "Sort by:" --source extract` → `total=85`、`problems=0`。
- 构造验证：`fp_newkind_chain --kind NumUInt16 --label port --target gen/templates/skeleton_io.vi --donor <该 VI>`
  → **`FP_NEWKIND=FAIL`**，`CONSTRUCT_FAILED: REBUILD_FAILED rc=1 … ParseError: mismatched tag: line 203, column 8`。
- 判断：analyzer 那个 VI 的前面板块结构与 `fp_assemble` 的 patch 路径不兼容（它带本仓未处理的子块结构，
  打补丁后整份 XML 不合法）。→ **U16 不能直接沿用 numeric 家族的 patch 假设**，需要先比对该 VI 与
  `sub_add_template` 的 FP 块差异（下一步，未做）。
- 结论修正：D-047 里"U16 技术上可解决，待一次链路验证"应读作"待一次链路验证，**已验证失败**"。
  `fp_samples` 有登记 ≠ 可造（D-018 口径照旧），`build` 仍为 False。
