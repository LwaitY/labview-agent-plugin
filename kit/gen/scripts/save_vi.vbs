' save_vi.vbs <vi path>
' �? VI Server 加载 VI 并保存（触发 LabVIEW 重算 wireTable�?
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
vi.SaveInstrument
If Err.Number <> 0 Then
    WScript.Echo "SAVE_ERR=" & Err.Number & " " & Err.Description
    Err.Clear
    vi.Save
    If Err.Number <> 0 Then
        WScript.Echo "SAVE2_ERR=" & Err.Number & " " & Err.Description
        Err.Clear
        WScript.Quit 1
    End If
End If
WScript.Echo "SAVED"
Set vi = Nothing
Set app = Nothing
