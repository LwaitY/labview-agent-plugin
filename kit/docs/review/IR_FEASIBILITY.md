# IR 可提取性预研（M3-a 前置，Lead 实测 2026-10-22）

> 结论先行：**静态提取"任意 vi.lib VI 的端子（位置/类型/名称）"是可行的**，pylabview 已能解析出 conPane 与 DCO 引用；
> 尚未验证的是「把这份 callee 类型递归导入 caller 的 VCTP 并让 LabVIEW 加载通过」（真正的 M3-a 风险点）。

## 1. 实测命令（可复现，只写 %TEMP%）

```powershell
$env:PYTHONPATH="D:\labviewAI\lib\pylabview"
$env:PYTHONPYCACHEPREFIX="$env:TEMP\pyc_lead"
$vi="C:\Program Files (x86)\National Instruments\LabVIEW 2025\vi.lib\Utility\Add or Remove File Extension.vi"
python -X utf8 D:\labviewAI\lib\pylabview\pylabview\readRSRC.py -i $vi -m "$env:TEMP\conp_probe\out.xml" -x -v
```
（注意：`readRSRC.py` 无 `-o`；输出位置由 `-m` 指定；必须在 PYTHONPATH 里加 `lib\pylabview`，否则 `ModuleNotFoundError: pylabview`。）

## 2. 提取结果

| 产物 | 内容 | 结论 |
|---|---|---|
| `out.xml` | RSRC 骨架：`<CONP>` 段只有 `<TypeDesc TypeID="1"/>`（指向类型表，不含端子明细） | CONP 是"连接器类型的引用"，不是端子表 |
| `out_FPHb.xml` | 前面板堆：**`<conPane class="conPane">` 内含 `<cons elements="N">`**，每项 `<ConpaneConnection index="k"><ConnectionDCO uid="u"/>` | **端子位置 = index（1..28），端子对象 = ConnectionDCO uid** |
| `out_FPHb.xml` | 每个 DCO 有 `<typeDesc>TypeID(n)</typeDesc>`；控件名在 DCO 的 `FlatTypeID`/label 文本里 | 类型与名称都可取 |
| `out_FPHb.xml` | 控件对象还有 `ddoList`、`partsList`（含 `<text>"Pane"</text>` 等） | 名称解析需按 B 文档 M2 的 `FlatTypeID.Label` 规则 |

样例（`vi.lib\Utility\Add or Remove File Extension.vi`，4 个 conpane 连接）：
```xml
<conPane class="conPane" uid="238">
  <conId>4815</conId>
  <cons elements="12">
    <SL__arrayElement class="ConpaneConnection" index="1"><ConnectionDCO uid="222"/></SL__arrayElement>
    <SL__arrayElement class="ConpaneConnection" index="3"><ConnectionDCO uid="207"/></SL__arrayElement>
    <SL__arrayElement class="ConpaneConnection" index="9"><ConnectionDCO uid="168"/></SL__arrayElement>
    <SL__arrayElement class="ConpaneConnection" index="11"><ConnectionDCO uid="189"/></SL__arrayElement>
  </cons>
</conPane>
```
`elements="12"` vs 4 项：说明 `cons` 是"槽位数组"，**只有带 `ConpaneConnection` 的槽位是有端子的**（空槽位未序列化），这点要在 IR 提取器里按 index 读取、不要按数组下标。

## 3. 对 M3-a 的推论（三条）

1. **callee 端子信息可静态读出**（无需 LabVIEW）：`conPane.cons` + `ConnectionDCO` + `typeDesc` + label。提取器可产出 `Terminal{index, name, type}` 列表。
2. **需要 LabVIEW 介入的只剩"写入/规范化"**：把 callee 的 VCTP 类型树 + LIvi/LIds 链接记录递归搬进 caller，再 `save_vi.vbs` 规范化——与现有 `subvi_gen.py`（已验证 3 端子模板法）同一路径，只是端子数与类型来源从"模板"换成"静态提取"。
3. **polyIUse 的 6503 与本文无关**：那是多态 VI 的 oMId 绑定问题；普通 vi.lib VI 走 iUse 单实例路径。

## 4. 下一步（交给 task-9 执行者）

1. 写 `tools\vi_ir.py`（只读）：输入任意 `.vi`，输出 JSON：
   `{"vi": path, "connector": {"conPane_uid":..., "terminals": [{"index":1,"name":"path","type":"Path"}]}, "subvis": [...], "controls": [...], "indicators": [...]}`；
   要求：对 `vi.lib\Utility\AngleManip\Degrees to Radians (Scalar DBL).vi`（2 端子）、`Add or Remove File Extension.vi`（4 端子）两个样例作断言。
2. 用 `tools\vi_ir.py` 把 `gen\templates\sub_add.vi`（已知 3 端子）提取一遍，与现有 `subvi_gen.py` 里的模板元数据**交叉验证**（同一份真相）。
3. 拿 callee=**2 端子**的 vi.lib VI 手动跑一次 `subvi_gen` 路径（改模板端子数），L1/L2 验证——这一步必须 LabVIEW 在场，列入 gate G2 之后。

## 5. 已排除的坑

- `readRSRC.py --print-map` 不支持 `CONP`（只支持 RSRC/DFDS/LIbd/LIds/LIfp/LIvi/VCTP/VICD/VITS），所以走 `-x` 提取读 XML；
- `pylabview.LVblock.CONP` 类注释写明：**复杂形式 CONP（CPC2/CPD2 变体）暂未解析**（`lib\pylabview\pylabview\LVblock.py:1454` 等 TODO）→ 若遇到解析失败，回退到"按 conPane+DCO 直接读 + 参考模板"。
- 本 VI 的 `VITS` 段解析失败已回退 raw（`VITS.bin` 136B），不影响端子提取。
