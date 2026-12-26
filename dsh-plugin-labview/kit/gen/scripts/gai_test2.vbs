' gai_test2.vbs - 打印 create new vi 的控�?/指示器全�?
Option Explicit
Dim app, t, i, c, s
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then
    Err.Clear
    Set app = CreateObject("LabVIEW.Application")
End If
Err.Clear
On Error GoTo 0
Set t = app.GetVIReference("C:\Program Files (x86)\National Instruments\LabVIEW 2023\vi.lib\jgoebel\G-AI\tools\create new vi.vi")
s = "CONTROLS:"
For i = 0 To t.FPControls.Count - 1
    Set c = t.FPControls.Item(i)
    s = s & " [" & c.Name & "]"
Next
WScript.Echo s
s = "INDICATORS:"
For i = 0 To t.FPIndicators.Count - 1
    Set c = t.FPIndicators.Item(i)
    s = s & " [" & c.Name & "]"
Next
WScript.Echo s
On Error Resume Next
t.SetControlValue "Show VI", True
WScript.Echo "set show err=" & Err.Number & " " & Err.Description
Err.Clear
t.Run False
WScript.Echo "run err=" & Err.Number & " " & Err.Description
Err.Clear
s = "VALUES:"
For i = 0 To t.FPIndicators.Count - 1
    Set c = t.FPIndicators.Item(i)
    s = s & " " & c.Name & "=" & CStr(c.Value)
Next
WScript.Echo s
Err.Clear
Set t = Nothing
Set app = Nothing
