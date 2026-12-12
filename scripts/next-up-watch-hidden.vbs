' Hidden launcher for the NextUp watcher (scripts/next-up-watch.py).
' Same idea as watch-hidden.vbs: wscript.exe has no console, and Run with window style 0 starts Python hidden.
' Usage: wscript.exe next-up-watch-hidden.vbs <path to python.exe> [next-up-watch.py arguments...]

Set objShell = CreateObject("WScript.Shell")
strScriptDir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
strCmd = """" & WScript.Arguments(0) & """ """ & strScriptDir & "\next-up-watch.py"""
For i = 1 To WScript.Arguments.Count - 1
    strCmd = strCmd & " " & WScript.Arguments(i)
Next

' Run params: command, windowStyle (0 = hidden), waitOnReturn (False = async)
objShell.Run strCmd, 0, False
