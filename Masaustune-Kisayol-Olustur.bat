@echo off
chcp 65001 >nul
setlocal

set "BASE=%~dp0"
if "%BASE:~-1%"=="\" set "BASE=%BASE:~0,-1%"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$desktop = [Environment]::GetFolderPath('Desktop'); " ^
  "$startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'; " ^
  "$target = Join-Path '%BASE%' 'VideoFetch-Sessiz-Baslat.vbs'; " ^
  "$icon = Join-Path '%BASE%' 'assets\VideoFetch.ico'; " ^
  "foreach ($dir in @($desktop, $startMenu)) { " ^
  "  $lnk = $ws.CreateShortcut((Join-Path $dir 'VideoFetch.lnk')); " ^
  "  $lnk.TargetPath = 'wscript.exe'; " ^
  "  $lnk.Arguments = '\"' + $target + '\"'; " ^
  "  $lnk.WorkingDirectory = '%BASE%'; " ^
  "  if (Test-Path $icon) { $lnk.IconLocation = $icon }; " ^
  "  $lnk.Description = 'VideoFetch IDM Tarzi Video Indirme Yoneticisi'; " ^
  "  $lnk.Save(); " ^
  "}"

echo.
echo [VideoFetch] Masaustu ve Baslat Menusu kisayollari olusturuldu!
echo Gorev cubuguna sabitlemek icin Masaustundeki VideoFetch simgesine sag tiklayip
echo "Gorev cubuguna sabitle" (Pin to taskbar) secenegini kullanabilirsiniz.
echo.
pause
