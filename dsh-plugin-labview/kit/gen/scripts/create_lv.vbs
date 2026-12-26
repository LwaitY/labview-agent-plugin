' create_lv.vbs - 通过 COM 激�? LabVIEW 自动化服务器（使实例注册�? ROT�?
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
WScript.Echo "CreateObject OK, version=" & app.Version
WScript.Echo "visible=" & app.Visible
Set app = Nothing
WScript.Echo "released referencia (LabVIEW process keeps running)"
