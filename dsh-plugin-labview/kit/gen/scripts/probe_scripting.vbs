Option Explicit
Dim app, vi, dg, errs
Dim p
p = WScript.Arguments(0)
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then Err.Clear : Set app = CreateObject("LabVIEW.Application")
Err.Clear
Set vi = app.GetVIReference(p, True)
WScript.Echo "OPEN err=" & Err.Number & " " & Err.Description
Err.Clear
Set dg = vi.Diagram
WScript.Echo "vi.Diagram err=" & Err.Number & " " & Err.Description
If Err.Number = 0 Then
  WScript.Echo "dg.Name=" & dg.Name
  Dim nodes
  Set nodes = dg.Nodes
  WScript.Echo "nodes.count err=" & Err.Number
  If Err.Number = 0 Then WScript.Echo "count=" & nodes.Count
End If
Err.Clear
WScript.Echo "vi.BlockDiagram err=" & Err.Number
Set dg = Nothing
Set vi = Nothing
Set app = Nothing
