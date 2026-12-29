#!/bin/zsh
set -eu
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
cd -- "${0:A:h}"

PORT="${VIDEOFETCH_PORT:-17890}"
URL="http://127.0.0.1:${PORT}"
LOG_DIR="$HOME/.videofetch"
mkdir -p "$LOG_DIR"

printf '\n⬇️  VideoFetch Başlatılıyor...\n'

if ! command -v python3 >/dev/null 2>&1; then
  printf 'Hata: Python 3 bulunamadı.\n'
  read -r -k 1 "?Kapatmak için bir tuşa basın..."
  exit 1
fi

if ! command -v yt-dlp >/dev/null 2>&1 && [[ ! -x .venv/bin/yt-dlp ]]; then
  printf 'yt-dlp kuruluyor...\n'
  python3 -m venv .venv
  .venv/bin/python -m pip install --disable-pip-version-check -U yt-dlp
fi

if curl -fsS "${URL}/api/health" >/dev/null 2>&1; then
  printf 'VideoFetch zaten çalışıyor: %s\n' "$URL"
else
  nohup python3 server.py > "${LOG_DIR}/server.log" 2>&1 </dev/null &
  disown || true
  for _ in {1..20}; do
    if curl -fsS "${URL}/api/health" >/dev/null 2>&1; then
      break
    fi
    sleep 0.25
  done
  printf 'VideoFetch başlatıldı: %s\n' "$URL"
fi

if [[ -d "/Applications/Google Chrome.app" ]]; then
  open -a "Google Chrome" "$URL"
else
  open "$URL"
fi
