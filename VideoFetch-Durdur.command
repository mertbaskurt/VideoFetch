#!/bin/zsh
set -eu
PID_FILE="$HOME/.videofetch/server.pid"

if [[ -f "$PID_FILE" ]]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$PID" ]] && kill -0 "$PID" 2>/dev/null; then
    kill "$PID" 2>/dev/null || true
    printf 'VideoFetch durduruldu (PID %s).\n' "$PID"
    sleep 1
    exit 0
  fi
fi

pkill -f "VideoFetch/server.py" 2>/dev/null && printf 'VideoFetch durduruldu.\n' || printf 'Çalışan VideoFetch sunucusu bulunamadı.\n'
sleep 1
