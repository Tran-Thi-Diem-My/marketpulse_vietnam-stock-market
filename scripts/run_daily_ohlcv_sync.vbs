' GUI-subsystem launcher prevents an interactive console closing from cancelling this task.
Option Explicit
Dim syncShell, syncFs, syncScript, syncCommand, syncCode
Set syncShell = CreateObject("WScript.Shell")
Set syncFs = CreateObject("Scripting.FileSystemObject")
syncScript = syncFs.BuildPath(syncFs.GetParentFolderName(WScript.ScriptFullName), "run_daily_ohlcv_sync.ps1")
syncCommand = "powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & syncScript & """"
syncCode = syncShell.Run(syncCommand, 0, True)
WScript.Quit syncCode
