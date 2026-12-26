' verify_expr2.vbs <vi> <inA�?> <inB�?> <指示器名> <a> <b> <expect>
' 参数化名称版运行验证（支持自定义/中文控件名，名称经命令行参数传入�?
Option Explicit
Dim app, vi, viPath, inA, inB, outName, a, b, expected, r
viPath = WScript.Arguments(0)
inA = WScript.Arguments(1)
inB = WScript.Arguments(2)
outName = WScript.Arguments(3)
a = CDbl(WScript.Arguments(4))
b = CDbl(WScript.Arguments(5))
expected = CDbl(WScript.Arguments(6))

On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then
    Err.Clear
    Set app = CreateObject("LabVIEW.Application")
End If
Err.Clear
On Error GoTo 0
Set vi = app.GetVIReference(viPath)
WScript.Echo "VI_NAME=" & vi.Name

On Error Resume Next
vi.SetControlValue inA, a
WScript.Echo "set " & inA & "=" & a & " err=" & Err.Number
Err.Clear
vi.SetControlValue inB, b
WScript.Echo "set " & inB & "=" & b & " err=" & Err.Number
Err.Clear

vi.Run False
If Err.Number <> 0 Then
    WScript.Echo "RUN_ERR=" & Err.Number & " " & Err.Description
    WScript.Echo "VERDICT=RUN_FAIL"
    WScript.Quit 1
End If
WScript.Echo "RUN_OK"
Err.Clear

r = vi.GetControlValue(outName)
WScript.Echo "RESULT=" & CStr(r)
Err.Clear

If IsNumeric(r) And Abs(CDbl(r) - expected) < 0.0001 Then
    WScript.Echo "VERDICT=PASS expected=" & expected
Else
    WScript.Echo "VERDICT=FAIL expected=" & expected
End If
Set vi = Nothing
Set app = Nothing
