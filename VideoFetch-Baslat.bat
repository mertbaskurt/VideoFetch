@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

cd /d "%~dp0"
set "PORT=17890"
if not "%VIDEOFETCH_PORT%"=="" set "PORT=%VIDEOFETCH_PORT%"
set "URL=http://127.0.0.1:%PORT%"
set "LOG_DIR=%USERPROFILE%\.videofetch"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo.
echo [VideoFetch] Baslatiliyor...

REM --- 1. Find Python 3 ---
set "PY_CMD="
where py >nul 2>&1 && (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1 && set "PY_CMD=py -3"
)
if "%PY_CMD%"=="" (
  where python >nul 2>&1 && (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1 && set "PY_CMD=python"
  )
)

if "%PY_CMD%"=="" (
  echo [VideoFetch] Python 3 bulunamadi. WinGet ile kurulmaya calisiliyor...
  where winget >nul 2>&1
  if !errorlevel! equ 0 (
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    echo.
    echo Python kurulduysa bu pencereyi kapatip VideoFetch-Baslat.bat dosyasina tekrar cift tiklayin.
    pause
    exit /b 1
  ) else (
    echo [HATA] Python 3 kurulu degil.
    echo Lutfen https://www.python.org/downloads/windows/ adresinden Python 3 kurun
    echo ve kurulumda "Add python.exe to PATH" kutusunu isaretleyin.
    pause
    exit /b 1
  )
)

REM --- 2. Setup .venv & yt-dlp on first run ---
if not exist ".venv\Scripts\python.exe" (
  echo [VideoFetch] Ilk kurulum: sanal ortam olusturuluyor...
  %PY_CMD% -m venv .venv
  if errorlevel 1 (
    echo [HATA] Sanal ortam olusturulamadi.
    pause
    exit /b 1
  )
)

if not exist ".venv\Scripts\yt-dlp.exe" (
  echo [VideoFetch] Ilk kurulum: yt-dlp indirme motoru kuruluyor...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -U yt-dlp
  if errorlevel 1 (
    echo [HATA] yt-dlp kurulamadi. Internet baglantinizi kontrol edin.
    pause
    exit /b 1
  )
)

REM --- 3. Check FFmpeg (install via winget if missing) ---
set "PATH=%~dp0bin;%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo [VideoFetch] FFmpeg bulunamadi. WinGet ile otomatik kuruluyor...
  where winget >nul 2>&1
  if !errorlevel! equ 0 (
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
  ) else (
    echo [UYARI] FFmpeg otomatik kurulamadi. Manuel kurmak icin: winget install Gyan.FFmpeg
  )
)

REM --- 4. Start server silently if not already running ---
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%URL%/api/health' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
if errorlevel 1 (
  echo [VideoFetch] Arka plan sunucusu baslatiliyor...
  set "PYW_EXE=%~dp0.venv\Scripts\pythonw.exe"
  if not exist "!PYW_EXE!" set "PYW_EXE=%~dp0.venv\Scripts\python.exe"
  powershell -NoProfile -Command "Start-Process -FilePath '!PYW_EXE!' -ArgumentList '\"%~dp0server.py\"' -WorkingDirectory '%~dp0' -WindowStyle Hidden"

  for /L %%i in (1,1,24) do (
    powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%URL%/api/health' -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
    if !errorlevel! equ 0 goto :OPEN_BROWSER
    powershell -NoProfile -Command "Start-Sleep -Milliseconds 250" >nul 2>&1
  )
)

:OPEN_BROWSER
echo [VideoFetch] Hazir: %URL%
set "CHROME_EXE="
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "CHROME_EXE=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if "%CHROME_EXE%"=="" if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "CHROME_EXE=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if "%CHROME_EXE%"=="" if exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" set "CHROME_EXE=%LocalAppData%\Google\Chrome\Application\chrome.exe"

if not "%CHROME_EXE%"=="" (
  start "" "%CHROME_EXE%" "%URL%"
) else (
  start "" "%URL%"
)
exit /b 0
