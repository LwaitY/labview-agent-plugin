' run_vi.vbs - 尝试运行 VI 并报告编�?/运行错误（broken 检测）
' 用法: cscript run_vi.vbs <vi路径>
Option Explicit
Dim app, vi, viPath
viPath = WScript.Arguments(0)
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
vi.Run False
If Err.Number <> 0 Then
    WScript.Echo "RUN_ERR=" & Err.Number & " | " & Err.Description
    Err.Clear
    WScript.Echo "VERDICT=BROKEN_OR_RUN_FAIL"
Else
    WScript.Echo "RUN_OK"
    WScript.Echo "VERDICT=RUNNABLE"
End If
Set vi = Nothing
Set app = Nothing
