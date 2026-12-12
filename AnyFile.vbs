Option Explicit
Dim shell, fso, baseDir, pythonExe, scriptPath, args, i, item, commandArgs
Dim venvPython, bundledPython
Set fso = CreateObject("Scripting.FileSystemObject")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
venvPython = baseDir & "\.venv\Scripts\pythonw.exe"
bundledPython = baseDir & "\python\pythonw.exe"
scriptPath = baseDir & "\desktop.py"

If fso.FileExists(venvPython) Then
    pythonExe = venvPython
ElseIf fso.FileExists(bundledPython) Then
    pythonExe = bundledPython
Else
    MsgBox "AnyFile runtime not found." & vbCrLf & vbCrLf & _
           "Run setup.bat first, then start AnyFile again.", 16, "AnyFile"
    WScript.Quit 1
End If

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
