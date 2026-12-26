' gai_test1.vbs - G-AI 工具链冒烟：create new vi -> add object "Property Node"
Option Explicit
Dim app, t, vid, r
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then
    Err.Clear
    Set app = CreateObject("LabVIEW.Application")
End If
Err.Clear
On Error GoTo 0
Set t = app.GetVIReference("C:\Program Files (x86)\National Instruments\LabVIEW 2023\vi.lib\jgoebel\G-AI\tools\create new vi.vi")
t.SetControlValue "Show VI", False
t.Run False
WScript.Echo "create err=" & Err.Number & " " & Err.Description
Err.Clear
vid = t.GetControlValue("vi id")
WScript.Echo "VI_ID=[" & vid & "]"
Set t = Nothing

Set t = app.GetVIReference("C:\Program Files (x86)\National Instruments\LabVIEW 2023\vi.lib\jgoebel\G-AI\tools\add object to vi.vi")
t.SetControlValue "vi id", vid
t.SetControlValue "object_name", "Property Node"
t.SetControlValue "position_x", 100
t.SetControlValue "position_y", 100
t.Run False
WScript.Echo "add err=" & Err.Number & " " & Err.Description
Err.Clear
On Error Resume Next
r = t.GetControlValue("Available Elements")
WScript.Echo "AvailableElements=" & CStr(r)
WScript.Echo "getout err=" & Err.Number & " " & Err.Description
Err.Clear
r = t.GetControlValue("error out")
WScript.Echo "errorout=" & CStr(r)
Err.Clear
Set t = Nothing
Set app = Nothing
