# AIXML 速查（文本方言 → 真 .vi）

来源：vendored `lib\labview-mcp`（Zuehlke/labview-mcp，MIT，commit `87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9`）。
完整规格看 `lib\labview-mcp\docs\aixml-reference.md`（1000+ 行）；上游原仓库根还有 AIXML_Full.md（未拷入本仓）；
这里是够写简单数值/布尔/字符串 VI 的最小抄件，例子都经本机 LabVIEW 实测。

## 1. 最小结构（已实测：`gen\tmp\zz_aixml_mul_sum.xml` → `.vi` 4375 B，`a=3,b=5` 得 `40`）

```xml
<VI _name="AIXMLMulSum.vi" description="(a+b)*b using AIXML">
  <Control _name="a" conIdx="0" connection="required" type="double" uid="4300" value="0" outputs="value:a.value"/>
  <Control _name="b" conIdx="5" connection="required" type="double" uid="4301" value="0" outputs="value:b.value"/>
  <Node _name="Add" inputs="x:a.value,y:b.value" outputs="x+y:sum.x+y" uid="4302"/>
  <Node _name="Multiply" inputs="x:sum.x+y,y:b.value" outputs="x*y:prod.x*y" uid="4303"/>
  <Indicator _name="result" conIdx="4" connection="recommended" inputs="value:prod.x*y" type="double" uid="4304" value="0"/>
</VI>
```

规则要点：

- 根元素 `<VI>`，没有 XML 声明/命名空间；**`description` 必写**（非空），`_name` 与目标文件名一致。
- 端口值格式是 `端子名:线网名`，多个端口用逗号隔开；**同名线网就是同一根线**（扇出/合流）。
  上面的 `b.value` 同时进 `Add.y` 和 `Multiply.y`（`vi_flow read --diagram` 会显示 b → Add → Multiply）。
- `value` 对每个 `Control` / `Indicator` 都必写（包括 error cluster 的 `[false,0,]`）；布尔写小写 `true`/`false`。
- `inputs` 对 Indicator 也必写；不接线的端子写空网 `inputs="value:"` / `outputs="x:…"` 的等价空形式。
- `conIdx` 是连接器 pane 的槽位号；`connection` 在 `conIdx` 存在时才有意义。pane 形状由
  `LabVIEW.ini` 的 `[LabVIEW] DefaultConPane`（机器级）或默认 `4815` 决定；本机实测新 VI 是 `4833` 16 槽。
- 节点名字是 LabVIEW 字面标签（如 `Add` / `Multiply` / `Greater?` / `x > y?` 里空格别猜），每个节点的
  端子名查 `aixml-reference.md` 的表；常用算术：
  | 节点 | 输入 | 输出 |
  |---|---|---|
  | `Add` | `x`,`y` | `x+y` |
  | `Multiply` | `x`,`y` | `x*y` |
  | `Subtract` | `x`,`y` | `x-y` |
  | `Divide` | `x`,`y` | `x/y` |
  其它原语、数组、簇、Structure、属性节点见上游参考表。

## 2. 文档级规则 / 坑

- 没有坐标和布局：`x/y/left/top` 这类属性会报错或不被接受；布局由 composer / LabVIEW 自排。
  文档顺序也不保留，别靠换行排位置；但**XML 嵌套=结构归属**（`uid_parent` 要一起写对）。
- 导出会按 LabVIEW 的固定顺序重排，所以「导出 → 改 → 生成」文本 diff 会抖动；改已有 VI 优先用
  `vi_flow` 的精确改（布局不丢），AIXML 适合从零写或接受重排放的情况。
- **不要用上游的 `ApplyAIXMLToVI`**（看起来成功但没干活）；用 `lvai_generate_vi` / 本仓 `tools\aixml.py generate`。
- `generate` / `roundtrip` 写入会覆盖 `--out` 文件、**丢掉原 VI 的布局、装饰、图标**；先备份/另写新路径。
- lint/generate/export 是**纯离线**（vendored composer），`lvai_check_aixml` 通过≠ LabVIEW 能加载；
  可执行性要 `--verify` 跑 `lv_flow` 的 `LOAD_OK` 门禁，数值要 `vi_flow run --set/--expect`。
- `--verify` 走本机 LabVIEW/COM（32 位 cscript）：**必须用工作区外的 Python 起**（`%LOCALAPPDATA%\Programs\Python\Python312\python.exe`）；
  在 `gen\tmp\.venv` 里跑会 `LV_GATE=BLOCKED`（沙箱把子进程也盒住），这是环境边界不是 VI 坏。

## 3. 本仓用法

```powershell
# 离线检查 → 生成 → 门禁 → 数值断言
python -X utf8 tools\aixml.py lint gen\tmp\x.xml --json --new-vi
python -X utf8 tools\aixml.py generate --xml gen\tmp\x.xml --out gen\tmp\x.vi --verify
python -X utf8 tools\vi_flow.py run --vi gen\tmp\x.vi --set a=3 --set b=5 --expect result=40

# 导出（看一个已有 VI 的 AIXML）/ 往返（会重排、丢布局）
python -X utf8 tools\aixml.py export --vi gen\out\foo.vi --out gen\tmp\foo.xml
python -X utf8 tools\aixml.py roundtrip --vi gen\out\foo.vi --out gen\tmp\foo_rt.vi
python -X utf8 tools\aixml.py selftest          # 离线自检 lint→generate→export
```

- 插件（`dsh-plugin-labview` v0.5.0）：`lv_aixml` 工具，`action=lint|generate|export|roundtrip|selftest`；
  `lv_aixml action="generate" xml="…" out="…" verify=true`。它用插件自己的 Python（`LV_PY` / `python`）
  调 `tools\aixml.py`；`export` 返回 `aixml` 文本。
- 上游文档的 `LabVIEWMCP.exe --call …` CLI 用法（未随 vendored 拷入）；本仓路线不依赖
  `LabVIEWMCP.exe`、不依赖 `ApplyAIXMLToVI`，只复用它的 composer/exporter/linter 和规格文档。
