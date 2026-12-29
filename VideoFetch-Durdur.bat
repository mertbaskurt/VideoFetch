@echo off
chcp 65001 >nul
setlocal

set "PID_FILE=%USERPROFILE%\.videofetch\server.pid"
if exist "%PID_FILE%" (
  set /p VF_PID=<"%PID_FILE%"
  if not "%VF_PID%"=="" (
    taskkill /F /T /PID %VF_PID% >nul 2>&1
    if not errorlevel 1 (
      echo [VideoFetch] Sunucu durduruldu (PID %VF_PID%).
      timeout /t 2 /nobreak >nul
      exit /b 0
    )
  )
)

powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*VideoFetch*server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
echo [VideoFetch] Durdurma islemi tamamlandi.
timeout /t 2 /nobreak >nul
exit /b 0
