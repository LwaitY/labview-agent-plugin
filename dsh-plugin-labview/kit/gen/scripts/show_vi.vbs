' show_vi.vbs - 打开 VI 并尝试显示前面板/程序框图窗口
' 用法: cscript show_vi.vbs <vi路径>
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
vi.FPWinOpen = True
WScript.Echo "FPWinOpen => err=" & Err.Number & " " & Err.Description
Err.Clear
vi.BDWinOpen = True
WScript.Echo "BDWinOpen => err=" & Err.Number & " " & Err.Description
Err.Clear
WScript.Echo "SHOW_DONE"
Set vi = Nothing
Set app = Nothing
