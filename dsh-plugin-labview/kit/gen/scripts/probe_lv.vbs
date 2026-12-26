' probe_lv.vbs - 测试独立进程 CreateObject 的行为（是否复用已有实例�?
Option Explicit
Dim app
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then
    Err.Clear
    Set app = CreateObject("LabVIEW.Application")
End If
Err.Clear
On Error GoTo 0
WScript.Echo "OK version=" & app.Version
WScript.Echo "AllVIs.Count=" & app.AllVIs.Count
Set app = Nothing
