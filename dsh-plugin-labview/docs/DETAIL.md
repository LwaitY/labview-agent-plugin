# LabVIEW 控制台

把 LabVIEW 接到 DeepSeek Harness 的会话里：查状态、用一句自然语言生成真实 VI、打开、运行、读前面板、写控件、精确读/改/验已有 VI、跑回归。

## 它做什么

十一个工具，全部注册在插件自己的 `apply()` 里，禁用插件即全部消失：

- **`lv_doctor`** — 一次体检：仓库找没找到、Python 能不能用、COM 桥在不在、仓库暴露几条生成路由、LabVIEW/ActiveX 连得上不。装完先跑它。
- **`lv_status`** — LabVIEW 进程是否在、COM/ActiveX 是否连得上、版本、内存里 VI 数量。任何 open/run 之前先调它。
- **`lv_generate`** — 把一句需求交给项目自己的 `gen/scripts/vibe.py`，生成真实 `.vi`（写进 `gen/out`）。`offline:true` 只生成文件、不加载不运行，不需要 LabVIEW。
- **`lv_open`** — 把 VI 载入正在运行的 LabVIEW，返回名字与前面板控件数。
- **`lv_run`** — 载入并运行（等它跑完），随后读回全部前面板控件值。
- **`lv_read`** — 读全部前面板控件的标签与值。
- **`lv_set`** — 写一个控件并读回（标签要与面板显示逐字一致）。
- **`lv_flow`** — 精确读/改/验已有 VI 的流水线：`action` 取 `prims`（原语目录：key / 语义名 / 语法 / verified，无需 `vi`，`search` 按语义名过滤）/ `read` / `wire` / `unwire` / `rewire` / `add-prim` / `remove-prim`（按节点 uid 删原语节点及连线）/ `move` / `set-const` / `run` / `apply`，改动作写新 `out` 不覆盖原件，`verify:true` 跑 `LOAD_OK` 门禁；端点描述支持 `输入A` / `prim#219.in1` / 语义名 `Add.in1`、`Add.out`，`add-prim` 的 `key` 收 `1050_103` 或语义名 `Add` / `Multiply`（目录见 `prims`）。
- **`lv_aixml`** — AIXML 合成器（vendored Zuehlke/labview-mcp composer）：`action` 取 `lint` / `generate` / `export` / `roundtrip` / `selftest`；`lint`/`generate`/`export`/`selftest` 离线，`verify:true` 时在 LabVIEW 里跑 `LOAD_OK` 门禁（需要工作区外的 Python，插件自己会找）。
- **`lv_plan`** — 一句中文/英文需求 → `labview-plan/v1` 计划 JSON 预览（离线，无 LLM、无 COM）：`tools/northstar_orchestrate.py` 从 `components/registry.json` 确定性编排，再用 `plan_validate.py` 裁决。`ok:true` 只表示预览已产出；可执行性看 `verdict` / `gates`（`blocked` / `pass`），计划从不自称 PASS；`validation.state` = `PASS`/`FAIL`/`UNAVAILABLE`；可选 `expect_csv`、`validate:false`、`plan_out`。
- **`lv_regress`** — 跑仓库回归套件，返回 total/pass 与失败用例。

## 怎么用

```
lv_status
lv_generate  req="算一下 (7+3)*(7-3)"  offline=true
lv_open      vi="D:\labviewAI\gen\out\xxx.vi"
lv_run       vi="D:\labviewAI\gen\out\xxx.vi"
lv_flow      action="prims"  search="add"
lv_flow      action="read"  vi="gen/out/batch_flow_const.vi"
lv_flow      action="rewire"  vi="..."  at="prim#304.in2"  from="prim#297.out"  out="..."  verify=true
lv_flow      action="add-prim"  vi="..."  key="Add"  in1=1  in2=2  out1=3  position="500,300"  out="..."  verify=true
lv_flow      action="remove-prim"  vi="..."  node=304  out="..."  verify=true
lv_flow      action="run"  vi="..."  set=["输入A=3","输入B=5"]  expect=["结果=64"]
lv_aixml     action="generate"  xml="gen/tmp/example.xml"  out="gen/out/example.vi"  verify=true
lv_aixml     action="export"  vi="gen/out/example.vi"
lv_aixml     action="selftest"
lv_plan      req="读 10 次电压求平均并保存成 CSV"
```

## 边界

- 只调用工作区里的 Python 入口与本机 COM，**不修改 Harness 的任何文件**。
- 不关闭 VI、不退出 LabVIEW：用户自己打开的窗口不会被工具动掉。
- `lv_generate` 的“生成”与“验证”是两件事：`offline:true` 只保证文件生成，不证明 LabVIEW 能加载；要证明必须 `lv_open`/`lv_run`。
- 生成能力由项目决定（当前覆盖表达式、For/While、数组、Case、子 VI、文件读写等）；插件本身不扩展生成能力。
