#!/bin/zsh
set -eu
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
PROJECT_DIR="${0:A:h}"

printf '\n⬇️  VideoFetch.app macOS Kurulumu...\n'

python3 - "$PROJECT_DIR" <<'PY'
import math, os, shutil, struct, sys, zlib
from pathlib import Path

project = Path(sys.argv[1]).resolve()
app_dir = project / "VideoFetch.app"
if app_dir.exists():
    shutil.rmtree(app_dir)
contents = app_dir / "Contents"
macos_dir = contents / "MacOS"
res_dir = contents / "Resources"
macos_dir.mkdir(parents=True, exist_ok=True)
res_dir.mkdir(parents=True, exist_ok=True)

def make_png(size: int) -> bytes:
    rows = []
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0
    pad = size * 0.08
    inner = size - 2 * pad
    radius = inner * 0.24
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            dx = max(0.0, abs(x - cx) - (inner / 2.0 - radius))
            dy = max(0.0, abs(y - cy) - (inner / 2.0 - radius))
            dist = math.hypot(dx, dy)
            if dist > radius + 0.6:
                row.extend((0, 0, 0, 0))
                continue
            alpha = 255 if dist <= radius - 0.6 else int(255 * max(0.0, (radius + 0.6 - dist) / 1.2))
            t = (x + y) / (2.0 * max(1, size - 1))
            r = int(45 + (99 - 45) * t)
            g = int(125 + (102 - 125) * t)
            b = int(246 + (241 - 246) * t)
            nx = (x - cx) / (inner / 2.0)
            ny = (y - cy) / (inner / 2.0)
            if (abs(nx) <= 0.13 and -0.48 <= ny <= 0.16) or ((0.0 <= ny <= 0.40) and abs(nx) <= (0.40 - ny) * 1.15) or (abs(nx) <= 0.46 and 0.46 <= ny <= 0.58):
                r, g, b = 255, 255, 255
            row.extend((r, g, b, alpha))
        rows.append(bytes(row))
    raw = b"".join(rows)
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack("!IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")

chunks = []
for tag, sz in [(b"icp4", 16), (b"icp5", 32), (b"ic07", 128), (b"ic08", 256), (b"ic09", 512)]:
    data = make_png(sz)
    chunks.append(tag + struct.pack(">I", len(data) + 8) + data)
body = b"".join(chunks)
(res_dir / "AppIcon.icns").write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)

(contents / "Info.plist").write_text("""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>VideoFetch</string>
  <key>CFBundleDisplayName</key><string>VideoFetch</string>
  <key>CFBundleIdentifier</key><string>local.videofetch.launcher</string>
  <key>CFBundleVersion</key><string>2.0.0</string>
  <key>CFBundleShortVersionString</key><string>2.0.0</string>
  <key>CFBundleExecutable</key><string>VideoFetch</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
""", encoding="utf-8")

launcher = f"""#!/bin/zsh
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
PROJECT_DIR="{project}"
PORT="${{VIDEOFETCH_PORT:-17890}}"
URL="http://127.0.0.1:${{PORT}}"
LOG_DIR="$HOME/.videofetch"
mkdir -p "$LOG_DIR"

if ! curl -fsS "${{URL}}/api/health" >/dev/null 2>&1; then
  cd "$PROJECT_DIR" || exit 1
  if ! command -v yt-dlp >/dev/null 2>&1 && [[ ! -x .venv/bin/yt-dlp ]]; then
    python3 -m venv .venv
    .venv/bin/python -m pip install --disable-pip-version-check -U yt-dlp >/dev/null 2>&1
  fi
  nohup python3 "$PROJECT_DIR/server.py" > "${{LOG_DIR}}/server.log" 2>&1 </dev/null &
  disown || true
  for _ in {{1..24}}; do
    if curl -fsS "${{URL}}/api/health" >/dev/null 2>&1; then
      break
    fi
    sleep 0.2
  done
fi

if [[ -d "/Applications/Google Chrome.app" ]]; then
  open -a "Google Chrome" "$URL"
else
  open "$URL"
fi
"""
exec_path = macos_dir / "VideoFetch"
exec_path.write_text(launcher, encoding="utf-8")
os.chmod(exec_path, 0o755)
PY

mkdir -p "$HOME/Applications"
rm -rf "$HOME/Applications/VideoFetch.app" "$HOME/Desktop/VideoFetch.app"
cp -R "$PROJECT_DIR/VideoFetch.app" "$HOME/Applications/VideoFetch.app"
cp -R "$PROJECT_DIR/VideoFetch.app" "$HOME/Desktop/VideoFetch.app"
printf '\n✅ VideoFetch.app Masaüstü ve ~/Applications klasörüne kuruldu!\n'
printf 'Dock'\''a sabitlemek için VideoFetch.app simgesini Dock'\''a sürükleyebilirsiniz.\n\n'
read -r -k 1 "?Kapatmak için bir tuşa basın..."
