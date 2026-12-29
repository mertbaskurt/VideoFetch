<div align="center">

# ⬇️ VideoFetch

**Free, open-source IDM-style video & stream download manager for macOS and Windows — with an automatic Chrome video-catcher extension.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows-informational)](#quick-start)
[![Browser](https://img.shields.io/badge/Extension-Chrome%20%7C%20Edge%20%7C%20Brave%20%7C%20Opera-brightgreen)](#install-the-browser-extension-1-minute)
[![Engine](https://img.shields.io/badge/Engine-yt--dlp%20%2B%20FFmpeg-orange)](https://github.com/yt-dlp/yt-dlp)
[![Release](https://img.shields.io/github/v/release/mertbaskurt/VideoFetch?color=22c55e)](https://github.com/mertbaskurt/VideoFetch/releases/latest)

<h3>
  <a href="https://github.com/mertbaskurt/VideoFetch/releases/latest/download/VideoFetch-Windows.zip">⬇️ Download for Windows</a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://github.com/mertbaskurt/VideoFetch/releases/latest/download/VideoFetch-macOS.zip">⬇️ Download for macOS</a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="#-türkçe-kullanım-kılavuzu">🇹🇷 Türkçe Rehber</a>
</h3>

<br />

![VideoFetch Demo](assets/demo.gif)

</div>

---

## ✨ Features

- **IDM-Style Browser Stream Sniffer (Manifest V3):** Automatically detects `.m3u8` (HLS Master & variants), `.mpd` (DASH), `.mp4`, `.webm`, and audio streams on any webpage — complete with `Referer`, `Origin`, and `User-Agent` headers.
- **One-Click Floating Download Pill:** Adds an optional, unobtrusive **"⬇ VideoFetch İndir"** button onto HTML5 video players (toggleable anytime from the popup).
- **1000+ Sites via `yt-dlp` + `FFmpeg`:** Native support for YouTube, Vimeo, X/Twitter, Instagram, TikTok, Reddit, Twitch VODs, Dailymotion, and direct streams — with resolution picker (`4K`, `1440p`, `1080p`, `720p`, `480p`), container selector (`MP4`, `MKV`, `MP3`, `M4A`), audio track language, and subtitles.
- **QuickTime & Universal MP4 Merging:** Automatically pairs video + audio tracks (including dual-track HLS manifests) and applies `-movflags +faststart` for instant playback on macOS QuickTime and Windows Media Player.
- **True Queue Control:** Concurrent multi-fragment downloads with automatic sequential-resume recovery, live speed/ETA/fragment progress, **Pause / Resume**, and one-click **Show in Finder / Explorer**.
- **Browser Cookie Support:** Optional cookie pass-through (`Chrome`, `Edge`, `Brave`, `Opera`, `Safari`, `Firefox`) for login-gated or rate-limited public pages.
- **Zero Bloat & Local-Only:** Pure Python 3 standard library backend bound strictly to `127.0.0.1:17890` — no telemetry, no accounts, no ads.

---

## 🚀 Quick Start

### Windows (10 / 11)
1. Download and extract **[VideoFetch-Windows.zip](https://github.com/mertbaskurt/VideoFetch/releases/latest/download/VideoFetch-Windows.zip)** to a permanent folder (e.g., `C:\VideoFetch`).
2. Double-click **`VideoFetch-Baslat.bat`** (automatically installs Python / `yt-dlp` / `FFmpeg` via WinGet & pip if missing, starts the silent background server, and opens `http://127.0.0.1:17890`).
3. *(Optional)* Double-click **`Masaustune-Kisayol-Olustur.bat`** to create Desktop & Start Menu shortcuts (right-click → **Pin to taskbar** for 1-click access with no terminal window).

### macOS
1. Download and extract **[VideoFetch-macOS.zip](https://github.com/mertbaskurt/VideoFetch/releases/latest/download/VideoFetch-macOS.zip)** to a permanent folder.
2. Double-click **`VideoFetch-Baslat.command`** (or run **`Kurulum-Mac-Uygulama.command`** once to generate a native **`VideoFetch.app`** launcher on your Desktop & `~/Applications` that you can pin to the Dock).
3. Make sure Python 3 and FFmpeg are installed (`brew install yt-dlp ffmpeg` recommended).

### Run from Source
```bash
git clone https://github.com/mertbaskurt/VideoFetch.git
cd VideoFetch
python3 server.py
# Open http://127.0.0.1:17890 in your browser
```

---

## 🧩 Install the Browser Extension (1 Minute)

Works identically on **Google Chrome**, **Microsoft Edge**, **Brave**, and **Opera**:

1. Open `chrome://extensions` (or `edge://extensions`).
2. Enable **Developer mode** (top-right toggle).
3. Click **Load unpacked** (top-left).
4. Select the **`chrome-extension`** folder inside your VideoFetch directory.

> Once installed, the extension stays permanently loaded across restarts. Whenever you want to download videos, simply click the VideoFetch launcher icon on your Dock/Taskbar.

---

## 📸 Dashboard Preview

![VideoFetch Dashboard](assets/dashboard-preview.png)

---

## ⚖️ Responsible Use & Limitations

- VideoFetch is a general-purpose download manager built on top of open-source [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) and [`FFmpeg`](https://ffmpeg.org/).
- **DRM-protected content is not supported** (Netflix, Disney+, Amazon Prime Video, etc.) and VideoFetch does not bypass or circumvent DRM.
- Please use VideoFetch only for media you own, have permission to download, or that is publicly available under permissive terms.

---

## 🇹🇷 Türkçe Kullanım Kılavuzu

**VideoFetch**, macOS ve Windows için geliştirilmiş, açık kaynaklı ve tamamen ücretsiz **IDM tarzı video & akış indirme yöneticisidir**.

### Kurulum
- **Windows:** [VideoFetch-Windows.zip](https://github.com/mertbaskurt/VideoFetch/releases/latest/download/VideoFetch-Windows.zip) dosyasını kalıcı bir klasöre çıkarın → **`VideoFetch-Baslat.bat`** dosyasına çift tıklayın → Masaüstü/Görev Çubuğu ikonu için **`Masaustune-Kisayol-Olustur.bat`** çalıştırın.
- **macOS:** [VideoFetch-macOS.zip](https://github.com/mertbaskurt/VideoFetch/releases/latest/download/VideoFetch-macOS.zip) dosyasını çıkarın → **`VideoFetch-Baslat.command`** ile başlatın veya Dock/Masaüstü ikonu için **`Kurulum-Mac-Uygulama.command`** dosyasını çalıştırın.
- **Chrome Eklentisi:** `chrome://extensions` → **Geliştirici modu** açık → **Paketi açılmış öğe yükle** → **`chrome-extension`** klasörünü seçin.

### Nasıl Kullanılır?
1. **YouTube, X, Instagram, Vimeo, Twitch vb.:** Eklenti simgesine tıklayıp **"Bu Sayfanın Videosunu İndir (yt-dlp)"** butonuna basın veya linki panele yapıştırıp **Analiz Et** ile kalite/format/altyazı seçin.
2. **Gömülü oynatıcı içeren web siteleri:** Sayfada videoyu 1–2 saniye oynatın (Play). Eklenti `.m3u8` (HLS MASTER), `.mpd` (DASH) ve `.mp4` akışlarını `Referer` / `Origin` başlıklarıyla otomatik yakalar — tek tıkla indirin.
3. **İndirilenler klasörü:** Varsayılan olarak `Downloads/VideoFetch` (`İndirilenler\VideoFetch`) klasörüne kaydedilir ve Ayarlar'dan değiştirilebilir.

---

## 📄 License

Distributed under the **MIT License**. See [LICENSE](LICENSE) for details.
