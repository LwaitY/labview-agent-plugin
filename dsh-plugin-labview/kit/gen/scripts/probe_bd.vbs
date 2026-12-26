Option Explicit
Dim app, vi, bd, o
Dim p : p = WScript.Arguments(0)
On Error Resume Next
Set app = GetObject("", "LabVIEW.Application")
If Err.Number <> 0 Then Err.Clear : Set app = CreateObject("LabVIEW.Application")
Err.Clear
Set vi = app.GetVIReference(p, True)
WScript.Echo "OPEN err=" & Err.Number
Err.Clear
Set bd = vi.BlockDiagram
WScript.Echo "bd err=" & Err.Number & " type=" & TypeName(bd)
Dim names, i, v
names = Array("Name","Nodes","Objects","Wires","GetImageData","GetImage","ImageData","ZoomFactor","WindowState","WindowBounds","ExportImage","Print","SelectedObjects")
For i = 0 To UBound(names)
  Err.Clear
  v = Empty
  v = CallByName(bd, names(i), VbGet)
  WScript.Echo "bd." & names(i) & " err=" & Err.Number & " val=" & CStr(v)
Next
Err.Clear
v = CallByName(vi, "Print", VbMethod)
WScript.Echo "vi.Print err=" & Err.Number
Err.Clear
v = CallByName(vi, "GetPanelImage", VbMethod)
WScript.Echo "vi.GetPanelImage err=" & Err.Number & " type=" & TypeName(v)
Err.Clear
v = CallByName(vi, "PrintToHTML", VbMethod, "C:\temp\doc.html")
WScript.Echo "vi.PrintToHTML err=" & Err.Number
Set bd = Nothing : Set vi = Nothing : Set app = Nothing
