' hold_lv.vbs - 持有 LabVIEW COM 引用（使 ROT 中保持可连接），循环驻留
Option Explicit
Dim app, fso, f
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then
    Err.Clear
    Set app = CreateObject("LabVIEW.Application")
End If
If Err.Number <> 0 Then
    WScript.Echo "FAIL: " & Err.Description
    WScript.Quit 1
End If
WScript.Echo "holding LabVIEW, version=" & app.Version
Set fso = CreateObject("Scripting.FileSystemObject")
Set f = fso.CreateTextFile(fso.GetAbsolutePathName(fso.BuildPath(fso.GetParentFolderName(WScript.ScriptFullName), "..\verify\lv_hold.ready")), True)
f.WriteLine "version=" & app.Version
f.WriteLine "time=" & Now
f.Close
Do
    WScript.Sleep 2000
Loop
