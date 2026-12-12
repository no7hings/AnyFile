Option Explicit
Dim shell, fso, baseDir, pythonExe, scriptPath, args, i, item, commandArgs
Set fso = CreateObject("Scripting.FileSystemObject")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonExe = baseDir & "\python\pythonw.exe"
scriptPath = baseDir & "\desktop.py"

commandArgs = """" & scriptPath & """"
For i = 0 To WScript.Arguments.Count - 1
    item = WScript.Arguments(i)
    item = Replace(item, """", """""")
    commandArgs = commandArgs & " """ & item & """"
Next

On Error Resume Next
Set shell = CreateObject("Shell.Application")
shell.ShellExecute pythonExe, commandArgs, baseDir, "open", 1
If Err.Number <> 0 Then
    MsgBox "AnyFile failed to start:" & vbCrLf & Err.Description, 16, "AnyFile"
End If
