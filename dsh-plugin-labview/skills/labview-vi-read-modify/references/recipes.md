# 可直接复制的命令（含真实输出）

> 约定：`$EXTPY` = 工作区**外**的解释器，例如
> `C:\Users\<你>\AppData\Local\Programs\Python\Python312\python.exe`（要有 `lxml` 与 `Pillow`）。
> 在终端（父进程在仓库外）里执行；仓库内 shell 里跑「改/验」会拿不到 COM。

## 0. 先确认环境

```powershell
python tools\lv_bridge.py probe --json
# {"VERSION": "25.1f0"}      ← 拿不到就是 LabVIEW 没开 / 解释器受限
```

## 1. 读一个 VI：清单 + 连接器 + 拓扑

```powershell
python tools\vi_flow.py read --vi D:\work\demo.vi --diagram
```

```
读 demo.vi：控件 2 / 指示器 1 / 端子 3 / 子VI 0
控件 uid=72   NumFloat64  输入A  端子=74   NumFloat64
控件 uid=124  NumFloat64  输入B  端子=126  NumFloat64
指示 uid=164  NumFloat64  结果   端子=166  NumFloat64
框图 统计 {"diagrams": 1, "nodes": 3, "signals": 4, "terminals": 9}
  节点 prim#297 terms=3 bounds=(455, 270, 487, 302)
  节点 prim#304 terms=3 bounds=(550, 270, 582, 302)
  节点 sRN#7 terms=3 bounds=(0, 0, 0, 0)
  连线 311: 输入A -> prim#297(1)
  连线 312: 输入B -> prim#297(2), prim#304(2)
  连线 313: prim#297 -> prim#304(1)
  连线 314: prim#304 -> 结果
```

判读：`端子=xxx` 才是接线要用的 uid；`prim#297(1)` 里的 `(1)` 是 `param_index`。
`read --diagram` 的节点行会带原语语义名（查 `gen\scan\prim_lib.json`）：
`prim#297 Add (in1 + in2) terms=3`——人读时能直接认「这是加法」，端点描述也能写 `Add.in1`。

## 2. 拆一根线

```powershell
& $EXTPY -X utf8 tools\vi_flow.py unwire --vi D:\work\demo.vi --signal 314 --out D:\work\demo_s1.vi
```

```
读 demo.vi：控件 2 / 指示器 1 / 端子 3 / 子VI 0
连线：新增 0 / 删除 1 / 保留 3
  - prim#304 <-> sRN#7
```

## 3. 接一根线并过门禁

```powershell
& $EXTPY -X utf8 tools\vi_flow.py wire --vi D:\work\demo_s1.vi --from-uid 298 --to-uid 166 `
    --out D:\work\demo_s2.vi --verify
```

```
连线：新增 1 / 删除 1 / 保留 2
  + prim#297 <-> prim#304(1) <-> sRN#7
  - prim#297 <-> prim#304(1)
门禁：LOAD_OK（rc=0）
```

## 4. 插一个原语

```powershell
& $EXTPY -X utf8 tools\vi_flow.py add-prim --vi D:\work\demo.vi --key 1050_103 `
    --in1 126 --in2 126 --out1 166 --position 520,300 --remove-signal 312 `
    --out D:\work\demo_add.vi --verify
```

`--key` 来自框图里的 `prim_res_id_prim_index`：加 `1050_103`、乘 `1052_105`；也可直接写语义名
`--key Add`（忽略大小写、只认全名；`vi_flow prims --search add` 列 key / 名 / 语法 / verified）。
真机实测 `--key Add` 走同一路径：`add-prim … --key Add --verify` → `连线：新增 3 / 删除 3 / 保留 1`，`门禁：LOAD_OK（rc=0）`。

## 4.5 按拓扑描述换源（rewire）

```powershell
# 先干看解析成什么
& $EXTPY -X utf8 tools\vi_flow.py rewire --vi D:\work\demo.vi --at "prim#304.in2" --from "prim#297.out" --out D:\work\demo_r.vi --dry-run
# 改接计划：prim#304.in2 (uid=309) ← prim#297.out (uid=298)

# 真改 + 门禁（实测：三线电路 (A+B)*B 变 (A+B)^2，A=3,B=5 → 64.0）
& $EXTPY -X utf8 tools\vi_flow.py rewire --vi D:\work\demo.vi --at "prim#304.in2" --from "prim#297.out" --out D:\work\demo_r.vi --verify
```

```
改 rewire：rc=0 ...
连线：新增 2 / 删除 2 / 保留 2
  + prim#297(2) <-> sRN#7
  + prim#297 <-> prim#304(1) <-> prim#304(2)
  - prim#297(2) <-> prim#304(2) <-> sRN#7
  - prim#297 <-> prim#304(1)
门禁：LOAD_OK（rc=0）
```

端点写法：`prim#304.in2` / `prim#304(2)` / `prim#304.p2`、`prim#297` / `prim#297.out`、控件/指示器名、裸 uid、
原语语义名 `Add.in1` / `Add.p2` / `Add.out`（同名多实例会报“不唯一”，换回 `prim#<uid>.inN`）。
找不到或有歧义会报错并列出候选。信号 313 由 `[298,307]` 变 `[298,307,309]`（分支线表），
信号 312 由 `[126,302,309]` 变 `[126,302]`（回 `0208` 普通线表）。

## 4.6 改常量值（set-const）

```powershell
# 先读：常量行给出可用的 dco uid 与当前值
& $EXTPY -X utf8 tools\vi_flow.py read --vi D:\work\demo.vi
#   常量 dco uid=206  NumFloat64 = 3.0  [sRN#7]
#   常量 dco uid=213  NumFloat64 = 5.0  [sRN#7]

# 把 3.0 改成 10.0；回读差分只报「常量变化：1 处 ~ dco uid=206 3.0 → 10.0」
& $EXTPY -X utf8 tools\vi_flow.py set-const --vi D:\work\demo.vi --const-uid 206 --value 10 --out D:\work\demo_c.vi --verify

# 数值验回来：原 3+5=8 → 改后 10+5=15
& $EXTPY -X utf8 tools\vi_flow.py run --vi D:\work\demo_c.vi --expect 结果=15
```

实测夹具：`gen\out\batch_flow_const.vi`（3.0 + 5.0 = 8.0 → 改 206 为 10.0 → 15.0，门禁 `LOAD_OK`）。
类型支持：整型/无符号整型/单双精度浮点/布尔/字符串。
字符串常量（kind=String）的 ConstValue 是「4 字节大端长度 + UTF-8 字节」：`read` 解出文本
（如 `sample_file_write_text.vi` 的 `' Error code: '`），`set-const` 按 UTF-8 重写；
真机夹具 `gen\out\batch_disable.vi` 的 dco uid=138 `'4'` → `'5'`，门禁 `LOAD_OK`。
其他常量类型（簇/引用/TypeDef…）会明确报错，不硬改。

## 4.7 多步一起改（apply + 计划 JSON）

```powershell
@'
{"ops": [{"op": "set-const", "const_uid": 206, "value": 10},
         {"op": "set-const", "const_uid": 213, "value": 20}],
 "run": {"expect": {"结果": 30}}}
'@ | Set-Content -Encoding utf8 D:\work\plan.json

& $EXTPY -X utf8 tools\vi_flow.py apply --vi D:\work\demo.vi --plan D:\work\plan.json `
    --out D:\work\demo_apply.vi --verify
# 按计划改 demo.vi（2 步）→ demo_apply.vi
#   1) set-const  dco uid=206 = 10
#   2) set-const  dco uid=213 = 20
# …常量变化：2 处 / 门禁：LOAD_OK（rc=0） / 数值验证：PASS  结果=30
```

实测夹具：`gen\out\batch_flow_const.vi`（两步 set-const → 30.0）；单步 rewire（`m3a1_e3f.vi` 的
`prim#304.in2` ← `prim#297.out` → 结果 64）。`op` 可用：`wire` / `unwire` / `rewire` / `add-prim` /
`remove-prim`（`{"node": <uid>}`）/ `set-const` / `move`；字段名同命令行参数
（`set-const` 的 `dco_uid` 也可当 `const_uid` 的别名）。

## 4.8 删一个原语节点（remove-prim）

```powershell
& $EXTPY -X utf8 tools\vi_flow.py remove-prim --vi D:\labviewAI\gen\out\m3a1_e3f.vi --node 304 `
    --out D:\labviewAI\gen\tmp\remove_prim_e3f.vi --verify
# 已删 prim 节点 uid=304：端子 [305, 307, 309]；整条删信号 [313, 314]；裁剪信号 [312]；删引用 1 处
# 连线：新增 1 / 删除 3 / 保留 1    节点：-1
# 门禁：LOAD_OK（rc=0）
```

- 删节点会**连带清理它所有端子上的连线**：摘掉该端子后信号只剩 ≤1 端点就整条删掉，≥2 端点就裁剪并重数
  `termList`；节点块所在容器（nodeList/zPlaneList）的 `elements` 同步减数。
- 删完常会让下游节点缺输入——`--verify` 的 `LOAD_OK` 是必要门禁；如果还要跑数值，先补好下游再 `run`。
- 由 `remove-prim` 引起的 uid 重排：下一步的 `read` 重新拿 uid，不要沿用旧值。

## 5. 读回真值（数值才是通过判据）

```powershell
# 一条命令：设值 → 跑 → 读 → 断言（不符 rc=4，过了 rc=0）
& $EXTPY -X utf8 tools\vi_flow.py run --vi D:\work\demo_s2.vi `
    --set 输入A=3 --set 输入B=5 --expect 结果=8

# 只想看值、不做断言时：
python tools\lv_bridge.py panel --vi D:\work\demo_s2.vi --set 输入A=3 --set 输入B=5 `
    --get 结果 --json
```

期望：改前 `(A+B)*B = 40.0`，改后 `A+B = 8.0`。判据是**数值**，不是 `LOAD_OK`。

## 6. 只读结构（不碰 LabVIEW）

```powershell
python tools\vi_ir.py D:\work\demo.vi --diagram --types --json -o D:\work\demo.ir.json
```

## 7. 插件里等价的两条

```
lv_read  {"vi": "D:\\work\\demo.vi"}     → controls(含 type_tree) + connector + diagram 一次给全
panel()                                  → 加 kind="run" 就是「跑一次并读回值」
```

## 8. 常见回退

- 读数全是 `<no-com-read>` → `com_warn` 里写着原因；先 `lv_bridge probe`。
- `门禁：未过（rc=9）` → 打开 `gen\verify\lv_gate_*.json` 的 `results[].ok`。
- 差分显示「删除 1 / 新增 1」但人看是同一根线 → 说明端点顺序变了，属正常（签名已排序）；
  只有当 `signature` 不同才是真的换线。
