Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
batPath = baseDir & "\VideoFetch-Baslat.bat"
ytdlpPath = baseDir & "\.venv\Scripts\yt-dlp.exe"

If fso.FileExists(ytdlpPath) Then
  sh.Run """" & batPath & """", 0, False
Else
  sh.Run """" & batPath & """", 1, False
End If
