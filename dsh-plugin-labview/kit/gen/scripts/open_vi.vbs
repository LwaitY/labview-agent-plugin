' open_vi.vbs - 测试通过 CreateObject 打开 VI 并读取基本信�?
' 用法: cscript open_vi.vbs <vi路径>
Option Explicit
Dim app, vi, viPath
If WScript.Arguments.Count < 1 Then
    WScript.Echo "FAIL: 缺少 VI 路径参数"
    WScript.Quit 2
End If
viPath = WScript.Arguments(0)
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then
    Err.Clear
    Set app = CreateObject("LabVIEW.Application")
End If
Err.Clear
On Error GoTo 0
WScript.Echo "APP_VERSION=" & app.Version
Set vi = app.GetVIReference(viPath)
WScript.Echo "VI_NAME=" & vi.Name
On Error Resume Next
WScript.Echo "VI_VIType=" & vi.VIType
WScript.Echo "FP_CONTROLS=" & vi.FPControls.Count
If Err.Number <> 0 Then
    WScript.Echo "PROP_WARN=" & Err.Description
    Err.Clear
End If
WScript.Echo "OPEN_OK"
Set vi = Nothing
Set app = Nothing
