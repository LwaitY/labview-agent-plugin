# `vi_ir` 输出字段表（实测）

> 字段来自真实运行（LabVIEW 2025 / `m3a1_e3f.vi` 等）。**没列出来的字段就是没观察到**——不要凭印象补字段名。
> 全部对象都可以先 `--json` 落盘，再用 `jq`/Python 取；人读文本只是摘要。

## 1. `analyze(vi)` → IR

| 字段 | 类型 | 含义 / 注意 |
|---|---|---|
| `vi` | str | VI 名（不含路径） |
| `sha256` | str | 源文件指纹，用于判断「读的是不是同一份」 |
| `controls` | list | 前面板控件（含簇内部？否——只有顶层对象） |
| `indicators` | list | 指示器 |
| `connector` | dict | 连接器：`conPane_uid / con_id / pattern / cons_total / slot_count / terminal_count / terminals[]` |
| `subvi_refs` | list | 子VI 引用（`LIvi/VIVI`）；无子VI 时为 `[]` |
| `degradations` | list | 降级记录，见 §4 |

`controls[]` / `indicators[]` 每项：

| 字段 | 说明 |
|---|---|
| `label` | 解码后的名字（UTF-8 兜底） |
| `kind` | `control` / `indicator` |
| `class` | 如 `NumFloat64`、`Cluster`、`String`、`Path`、`Refnum` |
| `type_desc` | 人读类型串 |
| `uid` | **控件 uid**（DCO uid），不是端子 uid |
| `on_connector` | 是否挂在连接器上 |
| `terminal_index` | 连接器上的槽位号（0 起） |
| `index` | 前面板内的序号（从 1 起，含隐藏对象） |
| `terminal_uid` | **端子 uid**（fPTerm 的 uid）——**接线只用这个**（`vi_flow.read` 会补） |
| `type_tree` | 类型树根节点，结构见 §3 |

`connector.terminals[]` 每项：`index / child / name / name_raw / type / direction / flags / type_id / flat_type_id / dco_uid / conNum / direction_crosscheck / on_connector / type_tree / type_desc`。
`direction_crosscheck: false` 表示 flags 推出来的方向与连接器声明冲突，值得当异常看。

## 2. `diagram(vi)` → 拓扑文档

| 字段 | 说明 |
|---|---|
| `vi_name` / `vi` | 名字与绝对路径 |
| `status` | `OK` / 其他（配合 `degradations` 看） |
| `diagrams` | 图列表；顶层是 `depth=0, owner_uid=null`，结构内部各自一份（`depth>0`） |
| `links` | 跨图统一的连线视图（推荐用它做差分/人读） |
| `subvi_calls` | 子VI 调用点 |
| `constants` | 常量列表（见下）；`vi_flow read` 也带这个表 |
| `counts` | `{diagrams, nodes, signals, terminals, constants}` |
| `degradations` | 同上 |

`constants[]`：`dco_uid / term_uid / owner（如 sRN#7）/ diagram_owner / type（`TypeID(n)`）/ kind（`NumFloat64` …）/ value（按类型解出的值：数值/布尔/String 文本）/ raw（ConstValue 原 hex，大端；String 为 4 字节长度 + UTF-8 字节）`。
`type` → kind 需要 `main.xml` 的 VCTP 类型表；没有 `main.xml` 时 `kind`/`value` 为 `null`，不影响其余字段。

`diagrams[]`：

| 字段 | 说明 |
|---|---|
| `owner_uid` | 所属结构节点 uid（顶层为 `null`） |
| `depth` | 嵌套深度（0 = 顶层框图） |
| `nodes[]` | 节点：`uid / class / label / bounds / terminals[]`；原语另有 `prim_res_id / prim_index`，查到 `gen\scan\prim_lib.json` 时还有 `prim_name` / `prim_syntax`（unverified 目录项另带 `prim_verified: false`） |
| `signals[]` | 线：`uid / terms[]（端子 uid 列表）/ wire（十六进制线表，只作参考）` |

`nodes[].terminals[]`：`uid / class（term 或 fPTerm）/ dco_class（parm / overridableParm / null / bDConstDCO）/ dco_uid / type（`TypeID(n)` 原样，未解析）/ param_index（入口从 1 起，出口为 null）/ control_name / control_type（fPTerm 才有）`。常量端子（`bDConstDCO`）另有 `const_raw / const_kind / const_value`。

`links[]`：

| 字段 | 说明 |
|---|---|
| `signal` | signal uid |
| `diagram_owner` | 该线所在的子图（顶层 `null`） |
| `ends[]` | 端点列表，2 个 = 一段线，3+ = 分支 |

`ends[]`：`uid / role（fPTerm 或 term）/ owner（`prim#297`、`sRN#7` 这种稳定标识）/ owner_label / type / name（fPTerm 才有控件名）/ param_index / dco_class`。

## 3. `type_tree(main, flat_type_id)` 节点

| 字段 | 说明 |
|---|---|
| `flat_type_id` | `0x00` 十六进制串 |
| `flat_type_id_int` | 整数形式 |
| `type` | `NumFloat64`、`Cluster`、`Array`、`Refnum`、`String`、`Boolean`、`Path` … |
| `label` | 类型名/标签（能解出时） |
| `pattern` | 引用/数组的模式信息（能拿到时，否则 `null`） |
| `children` | 子节点；数组是 1 个元素节点，簇是 n 个成员节点 |

人读串用 `tree_brief(node)`：`Cluster{NumFloat64,String,Boolean,Path}`、`Array[?]{NumFloat64}`、`Refnum{NumFloat64}`。

## 4. `degradations[]`

`{code, detail}`。已观察到的码：

| code | 含义 | 影响 |
|---|---|---|
| `vits_raw` | VITS 段违反 LV8+ 约束，pylabview 回退 raw | **不影响**端子、连接器、类型树、连线 |
| 其他 | 一律带 `detail`，先读 detail | 若 `status != OK`，先解决降级再谈改 |

## 5. 边界

- `diagram()` 只读，不会写文件；`--keep` 只是保留 `%%TEMP%%` 解包目录。
- 只对 `.vi`（含 `.ctl`）有效；`.llb` 里的对象要先解出来。
- 大 VI（>1 MB 或上千节点）会慢：先 `--json -o` 落盘，再离线筛。
