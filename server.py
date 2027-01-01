#!/usr/bin/env python3
"""VideoFetch — Local IDM-style download manager server powered by yt-dlp & FFmpeg."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

APP_NAME = "VideoFetch"
APP_VERSION = "2.1.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("VIDEOFETCH_PORT", "17890"))

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
DATA_DIR = Path.home() / ".videofetch"
CONFIG_PATH = DATA_DIR / "config.json"
HISTORY_PATH = DATA_DIR / "history.json"
PID_PATH = DATA_DIR / "server.pid"

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

EXTRA_PATH = (
    ""
    if IS_WINDOWS
    else "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
)
ALLOWED_COOKIES = {"none", "chrome", "edge", "opera", "safari", "firefox", "brave"}
ALLOWED_CONTAINERS = {"mp4", "mkv", "mp3", "m4a"}
ALLOWED_QUALITIES = {"best", "2160", "1440", "1080", "720", "480", "360", "audio"}
ALLOWED_SUBTITLES = {"none", "tr", "en", "all"}
SAFE_HEADER_KEYS = {"referer", "origin", "user-agent", "accept-language"}

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def build_env() -> dict[str, str]:
    env = os.environ.copy()
    current_path = env.get("PATH", "")
    extra_dirs: list[str] = []
    local_bin = BASE_DIR / "bin"
    if local_bin.is_dir():
        extra_dirs.append(str(local_bin))
    venv_dir = BASE_DIR / ".venv" / ("Scripts" if IS_WINDOWS else "bin")
    if venv_dir.is_dir():
        extra_dirs.append(str(venv_dir))
    if EXTRA_PATH:
        extra_dirs.append(EXTRA_PATH)
    if IS_WINDOWS:
        # Common winget / scoop / choco FFmpeg install paths on Windows
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            winget_links = Path(local_app) / "Microsoft" / "WinGet" / "Links"
            if winget_links.is_dir():
                extra_dirs.append(str(winget_links))
    if extra_dirs:
        sep = os.pathsep
        prefix = sep.join(extra_dirs)
        env["PATH"] = f"{prefix}{sep}{current_path}" if current_path else prefix
    env["PYTHONUNBUFFERED"] = "1"
    return env


def find_binary(name: str) -> str | None:
    exe_names = [f"{name}.exe", name] if IS_WINDOWS else [name]
    search_dirs = [
        BASE_DIR / ".venv" / ("Scripts" if IS_WINDOWS else "bin"),
        BASE_DIR / "bin",
    ]
    for directory in search_dirs:
        for exe in exe_names:
            candidate = directory / exe
            if candidate.is_file() and (IS_WINDOWS or os.access(candidate, os.X_OK)):
                return str(candidate)
    path_env = build_env()["PATH"]
    for exe in exe_names:
        found = shutil.which(exe, path=path_env)
        if found:
            return found
    return None


def subprocess_hidden_kwargs() -> dict[str, Any]:
    if IS_WINDOWS:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flags}
    return {}


def open_in_file_manager(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if IS_WINDOWS:
        os.startfile(str(folder))  # type: ignore[attr-defined]
    elif IS_MAC:
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


def reveal_in_file_manager(filepath: str | None, fallback_dir: Path) -> None:
    if filepath and os.path.exists(filepath):
        if IS_WINDOWS:
            subprocess.Popen(["explorer", "/select,", str(Path(filepath).resolve())])
        elif IS_MAC:
            subprocess.Popen(["open", "-R", filepath])
        else:
            subprocess.Popen(["xdg-open", str(Path(filepath).resolve().parent)])
    else:
        open_in_file_manager(fallback_dir)


def get_binary_version(binary: str | None) -> str | None:
    if not binary:
        return None
    try:
        base_name = Path(binary).stem.lower()
        flag = "-version" if base_name == "ffmpeg" else "--version"
        proc = subprocess.run(
            [binary, flag],
            capture_output=True,
            text=True,
            timeout=5,
            env=build_env(),
            **subprocess_hidden_kwargs(),
        )
        first_line = (proc.stdout or proc.stderr or "").strip().splitlines()
        return first_line[0] if first_line else None
    except Exception:
        return None


def validate_web_url(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        raise ValueError("Geçerli bir video bağlantısı girin.")
    value = raw.strip()
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError("Bağlantı geçersiz karakterler içeriyor.")
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Bağlantı http:// veya https:// ile başlamalıdır.")
    if parts.username or parts.password:
        raise ValueError("Kullanıcı adı veya şifre içeren bağlantılar desteklenmiyor.")
    return value


def sanitize_header_value(value: str) -> str:
    return re.sub(r"[\r\n\x00]+", " ", value).strip()[:2048]


def sanitize_headers(raw_headers: Any) -> dict[str, str]:
    if not isinstance(raw_headers, dict):
        return {}
    cleaned: dict[str, str] = {}
    for key, val in raw_headers.items():
        if not isinstance(key, str) or not isinstance(val, str):
            continue
        k_lower = key.strip().lower()
        if k_lower in SAFE_HEADER_KEYS:
            v = sanitize_header_value(val)
            if v:
                cleaned[k_lower] = v
    return cleaned


def default_settings() -> dict[str, Any]:
    return {
        "output_dir": str(Path.home() / "Downloads" / "VideoFetch"),
        "default_quality": "best",
        "default_container": "mp4",
        "default_cookies": "none",
        "default_subtitles": "none",
        "max_concurrent": 3,
        "concurrent_fragments": 4,
    }


def load_settings() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cfg = default_settings()
    if CONFIG_PATH.is_file():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception:
            pass
    return cfg


def save_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    validated = default_settings()
    out_dir = str(cfg.get("output_dir", validated["output_dir"])).strip()
    if out_dir:
        validated["output_dir"] = str(Path(out_dir).expanduser())
    if cfg.get("default_quality") in ALLOWED_QUALITIES:
        validated["default_quality"] = cfg["default_quality"]
    if cfg.get("default_container") in ALLOWED_CONTAINERS:
        validated["default_container"] = cfg["default_container"]
    if cfg.get("default_cookies") in ALLOWED_COOKIES:
        validated["default_cookies"] = cfg["default_cookies"]
    if cfg.get("default_subtitles") in ALLOWED_SUBTITLES:
        validated["default_subtitles"] = cfg["default_subtitles"]
    try:
        validated["max_concurrent"] = max(1, min(6, int(cfg.get("max_concurrent", 3))))
    except (TypeError, ValueError):
        pass
    try:
        validated["concurrent_fragments"] = max(1, min(16, int(cfg.get("concurrent_fragments", 4))))
    except (TypeError, ValueError):
        pass
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(validated, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_PATH)
    return validated


def safe_float(value: str) -> float | None:
    if not value or value in ("NA", "None", "null"):
        return None
    try:
        return float(value.replace("%", "").strip())
    except ValueError:
        return None


def safe_int(value: str) -> int | None:
    if not value or value in ("NA", "None", "null"):
        return None
    try:
        return int(float(value.strip()))
    except ValueError:
        return None


def sanitize_filename_stem(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip(". ")
    return cleaned[:110]


GENERIC_TITLES = {"master", "playlist", "index", "video", "stream", "play", "hls", "nl", "embed", "player", "chunklist"}


def is_raw_stream_url(url: str) -> bool:
    path = urlsplit(url).path.lower()
    return bool(
        re.search(r"(\.m3u8?|\.mpd|\.php|/(master|playlist|index)\.(txt|m3u8?))$", path)
    )


def is_generic_title(title: str | None) -> bool:
    t = (title or "").strip().lower()
    return not t or len(t) <= 3 or t in GENERIC_TITLES


def verify_downloaded_media(filepath: str | None, is_audio_only: bool) -> tuple[bool, str | None, str | None]:
    """Return (is_valid, fatal_error, non_fatal_warning) using ffprobe."""
    if not filepath or not os.path.isfile(filepath):
        return (True, None, None)
    ffprobe_bin = find_binary("ffprobe")
    if not ffprobe_bin:
        return (True, None, None)
    try:
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v", "error",
                "-show_format",
                "-show_streams",
                "-of", "json",
                filepath,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            env=build_env(),
            **subprocess_hidden_kwargs(),
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return (False, "İndirilen dosya bozuk görünüyor (ffprobe okuyamadı).", None)
        info = json.loads(proc.stdout)
        streams = info.get("streams") or []
        fmt = info.get("format") or {}
        if not streams:
            return (False, "İndirilen dosyada geçerli medya akışı bulunamadı.", None)
        has_video = any(s.get("codec_type") == "video" for s in streams)
        has_audio = any(s.get("codec_type") == "audio" for s in streams)
        duration = float(fmt.get("duration") or 0)
        bitrate_kbps = float(fmt.get("bit_rate") or 0) / 1000.0

        if is_audio_only:
            if not has_audio:
                return (False, "Ses dosyasında ses akışı bulunamadı.", None)
            return (True, None, None)

        if not has_video:
            return (False, "İndirilen dosyada görüntü akışı yok (yalnızca ses inmiş).", None)
        if duration > 180 and 0 < bitrate_kbps < 80:
            return (
                False,
                f"Dosya eksik inmiş görünüyor (bit hızı yalnızca {bitrate_kbps:.0f} kbps — akış süresi dolmuş veya parçalar atlanmış olabilir).",
                None,
            )
        warning = None
        if not has_audio and duration > 60:
            warning = "Uyarı: İndirilen videoda ses kanalı tespit edilemedi."
        return (True, None, warning)
    except Exception:
        return (True, None, None)


def classify_error(raw_lines: list[str]) -> str:
    joined = "\n".join(raw_lines)
    low = joined.lower()
    if "drm" in low or "widevine" in low or "fairplay" in low or "playready" in low:
        return "Bu içerik DRM korumalı olduğu için indirilemez."
    if "sign in to confirm" in low or "login required" in low or "cookies" in low:
        return "Site oturum/doğrulama istiyor. 'Chrome Çerezleri' seçeneğini açıp tekrar deneyin."
    if "403" in low or "forbidden" in low:
        return "Erişim reddedildi (HTTP 403). Sayfadan Chrome eklentisiyle yakalayıp veya çerez açarak deneyin."
    if "404" in low or "not found" in low:
        return "Video kaynağı bulunamadı veya süresi dolmuş (HTTP 404). Sayfayı yenileyip tekrar yakalayın."
    if "unsupported url" in low:
        return "Bu sayfa doğrudan desteklenmiyor. Chrome eklentisiyle sayfadaki yakalanan akışı (HLS/MP4) indirmeyi deneyin."
    if "no video formats found" in low:
        return "Sayfada indirilebilir video formatı bulunamadı."
    if "ffmpeg" in low and "not found" in low:
        return "FFmpeg bulunamadı; ses ve görüntü birleştirilemedi."
    for line in reversed(raw_lines):
        if "ERROR:" in line:
            return line.split("ERROR:", 1)[1].strip()[:260]
    return (raw_lines[-1][:260] if raw_lines else "İndirme sırasında beklenmeyen bir hata oluştu.")


class DownloadManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._settings = load_settings()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._procs: dict[str, subprocess.Popen[str]] = {}
        self._detected: deque[dict[str, Any]] = deque(maxlen=50)
        self._shutdown = False
        self._load_history()
        self._scheduler_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self._scheduler_thread.start()

    def _load_history(self) -> None:
        if not HISTORY_PATH.is_file():
            return
        try:
            items = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            if not isinstance(items, list):
                return
            for item in items:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                if item.get("status") in ("downloading", "queued", "merging"):
                    item["status"] = "paused"
                    item["speed"] = None
                    item["eta"] = None
                self._jobs[item["id"]] = item
                self._order.append(item["id"])
        except Exception:
            pass

    def _save_history(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            items = [self._jobs[jid] for jid in self._order if jid in self._jobs]
            tmp = HISTORY_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(items[:200], ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(HISTORY_PATH)
        except Exception:
            pass

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._settings)

    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            merged = dict(self._settings)
            merged.update(payload)
            self._settings = save_settings(merged)
            self._cv.notify_all()
            return dict(self._settings)

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(self._jobs[jid]) for jid in self._order if jid in self._jobs]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def add_detected_stream(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = validate_web_url(payload.get("url"))
        referer = payload.get("referer")
        if referer:
            try:
                referer = validate_web_url(referer)
            except ValueError:
                referer = None
        origin = payload.get("origin")
        if origin:
            try:
                origin = validate_web_url(origin)
            except ValueError:
                origin = None
        priority = safe_int(str(payload.get("priority") or "")) or 50
        entry = {
            "id": uuid.uuid4().hex[:10],
            "url": url,
            "page_url": str(payload.get("page_url") or "")[:1024],
            "page_title": str(payload.get("page_title") or urlsplit(url).hostname or "Video")[:200],
            "referer": referer,
            "origin": origin,
            "user_agent": sanitize_header_value(str(payload.get("user_agent") or "")),
            "media_type": str(payload.get("media_type") or "STREAM")[:24],
            "priority": priority,
            "content_type": str(payload.get("content_type") or "")[:120],
            "content_length": safe_int(str(payload.get("content_length") or "")),
            "detected_at": time.time(),
        }
        with self._lock:
            items = [d for d in self._detected if d["url"] != url]
            items.insert(0, entry)
            items.sort(key=lambda d: (-(d.get("priority") or 50), -(d.get("detected_at") or 0)))
            self._detected = deque(items[:50], maxlen=50)
        return entry

    def list_detected(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._detected)

    def clear_detected(self) -> None:
        with self._lock:
            self._detected.clear()

    def add_download(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = validate_web_url(payload.get("url"))
        referer = payload.get("referer")
        if referer:
            referer = validate_web_url(referer)
        headers = sanitize_headers(payload.get("headers"))
        if referer:
            headers["referer"] = referer
        if payload.get("origin"):
            headers["origin"] = validate_web_url(payload["origin"])
        if payload.get("user_agent"):
            headers["user-agent"] = sanitize_header_value(str(payload["user_agent"]))

        with self._lock:
            cfg = self._settings
            quality = str(payload.get("quality") or cfg["default_quality"]).strip()
            if quality not in ALLOWED_QUALITIES:
                quality = cfg["default_quality"]
            container = str(payload.get("container") or cfg["default_container"]).strip().lower()
            if container not in ALLOWED_CONTAINERS:
                container = cfg["default_container"]
            if quality == "audio" and container not in ("mp3", "m4a"):
                container = "mp3"
            if container in ("mp3", "m4a"):
                quality = "audio"

            cookies_browser = str(payload.get("cookies_browser") or cfg["default_cookies"]).strip().lower()
            if cookies_browser not in ALLOWED_COOKIES:
                cookies_browser = "none"

            subtitles = str(payload.get("subtitles") or cfg["default_subtitles"]).strip().lower()
            if subtitles not in ALLOWED_SUBTITLES:
                subtitles = "none"

            output_dir = str(payload.get("output_dir") or cfg["output_dir"]).strip()
            output_dir = str(Path(output_dir).expanduser())

            audio_lang = str(payload.get("audio_lang") or "").strip()
            if audio_lang and not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", audio_lang):
                audio_lang = ""

            format_id = str(payload.get("format_id") or "").strip()
            if format_id and not re.fullmatch(r"[A-Za-z0-9_+.-]{1,64}", format_id):
                format_id = ""

            title = str(payload.get("title") or "").strip()[:180]
            if not title:
                title = urlsplit(url).hostname or url

            job_id = uuid.uuid4().hex[:12]
            job = {
                "id": job_id,
                "url": url,
                "title": title,
                "domain": urlsplit(url).hostname or "",
                "referer": headers.get("referer", ""),
                "headers": headers,
                "quality": quality,
                "container": container,
                "format_id": format_id,
                "audio_lang": audio_lang,
                "subtitles": subtitles,
                "cookies_browser": cookies_browser,
                "playlist": bool(payload.get("playlist", False)),
                "output_dir": output_dir,
                "concurrent_fragments": int(cfg.get("concurrent_fragments", 4)),
                "status": "queued",
                "phase": "Sırada",
                "progress": 0.0,
                "downloaded_bytes": 0,
                "total_bytes": None,
                "speed": None,
                "eta": None,
                "filepath": None,
                "filename": None,
                "error": None,
                "warning": None,
                "created_at": time.time(),
                "updated_at": time.time(),
            }
            self._jobs[job_id] = job
            self._order.insert(0, job_id)
            self._save_history()
            self._cv.notify_all()
            return dict(job)

    def _active_count_locked(self) -> int:
        return sum(
            1 for j in self._jobs.values() if j.get("status") in ("downloading", "merging")
        )

    def _scheduler_loop(self) -> None:
        while True:
            job_id: str | None = None
            with self._lock:
                if self._shutdown:
                    return
                max_c = int(self._settings.get("max_concurrent", 3))
                if self._active_count_locked() < max_c:
                    for jid in reversed(self._order):
                        job = self._jobs.get(jid)
                        if job and job["status"] == "queued":
                            job["status"] = "downloading"
                            job["phase"] = "Başlatılıyor..."
                            job["error"] = None
                            job["updated_at"] = time.time()
                            job_id = jid
                            break
                if not job_id:
                    self._cv.wait(timeout=1.0)
                    continue
            if job_id:
                threading.Thread(target=self._run_job, args=(job_id,), daemon=True).start()

    def _build_ytdlp_command(self, job: dict[str, Any], ytdlp_bin: str, ffmpeg_bin: str | None) -> list[str]:
        output_dir = Path(job["output_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)

        out_template = "%(title).140B [%(id)s].%(ext)s"
        if is_raw_stream_url(job["url"]):
            safe_stem = sanitize_filename_stem(job.get("title") or "")
            if safe_stem and not is_generic_title(safe_stem):
                out_template = f"{safe_stem} [{job['id'][:6]}].%(ext)s"
            else:
                out_template = f"%(title).120B [{job['id'][:6]}].%(ext)s"

        cmd = [
            ytdlp_bin,
            "--progress",
            "--newline",
            "--no-color",
            "--continue",
            "--no-overwrites",
            "--retries", "10",
            "--fragment-retries", "10",
            "--file-access-retries", "10",
            "--retry-sleep", "fragment:exp=1:12",
            "--retry-sleep", "http:exp=1:10",
            "--socket-timeout", "25",
            "--concurrent-fragments", str(max(1, min(16, int(job.get("concurrent_fragments", 4))))),
            "--windows-filenames",
            "--no-simulate",
            "--progress-template",
            "download:VF_PROG|%(progress.status)s|%(progress._percent_str)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|%(progress.fragment_index)s|%(progress.fragment_count)s|%(info.title)s",
            "--print", "before_dl:VF_META|%(title)s|%(ext)s",
            "--print", "after_move:VF_FINAL|%(filepath)s",
            "-P", str(output_dir),
            "-o", out_template,
        ]

        if not job.get("playlist"):
            cmd.append("--no-playlist")

        if ffmpeg_bin:
            cmd.extend(["--ffmpeg-location", str(Path(ffmpeg_bin).parent)])

        container = job.get("container", "mp4")
        quality = job.get("quality", "best")
        audio_lang = job.get("audio_lang", "")
        format_id = job.get("format_id", "")

        if quality == "audio" or container in ("mp3", "m4a"):
            audio_fmt = container if container in ("mp3", "m4a") else "mp3"
            if ffmpeg_bin:
                cmd.extend(["-f", "bestaudio/best", "-x", "--audio-format", audio_fmt, "--audio-quality", "0"])
            else:
                cmd.extend(["-f", "bestaudio/best"])
        elif format_id:
            if ffmpeg_bin:
                cmd.extend(["-f", f"{format_id}+bestaudio/{format_id}", "--merge-output-format", container])
            else:
                cmd.extend(["-f", format_id])
        else:
            if ffmpeg_bin:
                height_filter = "" if quality == "best" else f"[height<={quality}]"
                v_mp4 = f"bestvideo{height_filter}[ext=mp4]"
                vs_mp4 = f"bestvideo*{height_filter}[ext=mp4]"
                v_any = f"bestvideo{height_filter}"
                vs_any = f"bestvideo*{height_filter}"
                b_any = f"best{height_filter}"
                candidates: list[str] = []
                if audio_lang:
                    if container == "mp4":
                        candidates.extend([
                            f"{v_mp4}+bestaudio[language^={audio_lang}]",
                            f"{v_mp4}+bestaudio[format_id*={audio_lang}]",
                            f"{vs_mp4}+bestaudio[language^={audio_lang}]",
                            f"{vs_mp4}+bestaudio[format_id*={audio_lang}]",
                        ])
                    candidates.extend([
                        f"{v_any}+bestaudio[language^={audio_lang}]",
                        f"{v_any}+bestaudio[format_id*={audio_lang}]",
                        f"{vs_any}+bestaudio[language^={audio_lang}]",
                        f"{vs_any}+bestaudio[format_id*={audio_lang}]",
                    ])
                if container == "mp4":
                    candidates.extend([
                        f"{v_mp4}+bestaudio[ext=m4a]",
                        f"{v_mp4}+bestaudio",
                        f"{vs_mp4}+bestaudio[ext=m4a]",
                        f"{vs_mp4}+bestaudio",
                    ])
                candidates.extend([
                    f"{v_any}+bestaudio",
                    f"{vs_any}+bestaudio",
                    b_any,
                    "best",
                ])
                seen_c: set[str] = set()
                fmt = "/".join(c for c in candidates if not (c in seen_c or seen_c.add(c)))
                cmd.extend(["-f", fmt, "--merge-output-format", container])
                if container == "mp4":
                    cmd.extend(["--postprocessor-args", "Merger+ffmpeg:-movflags +faststart"])
            else:
                cmd.extend(["-f", "best"])

        subs = job.get("subtitles", "none")
        if subs != "none":
            cmd.extend(["--write-subs", "--write-auto-subs"])
            if subs == "tr":
                cmd.extend(["--sub-langs", "tr,tr-orig,tur"])
            elif subs == "en":
                cmd.extend(["--sub-langs", "en,en-orig,eng"])
            elif subs == "all":
                cmd.extend(["--sub-langs", "all"])
            if ffmpeg_bin:
                cmd.extend(["--convert-subs", "srt"])

        cookies = job.get("cookies_browser", "none")
        if cookies and cookies != "none" and cookies in ALLOWED_COOKIES:
            cmd.extend(["--cookies-from-browser", cookies])

        headers = job.get("headers") or {}
        if headers.get("referer"):
            cmd.extend(["--referer", headers["referer"]])
        if headers.get("user-agent"):
            cmd.extend(["--user-agent", headers["user-agent"]])
        if headers.get("origin"):
            cmd.extend(["--add-header", f"Origin:{headers['origin']}"])
        if headers.get("accept-language"):
            cmd.extend(["--add-header", f"Accept-Language:{headers['accept-language']}"])

        cmd.extend(["--", job["url"]])
        if IS_MAC and shutil.which("caffeinate"):
            return ["caffeinate", "-i", *cmd]
        return cmd

    def _run_job(self, job_id: str) -> None:
        ytdlp_bin = find_binary("yt-dlp")
        ffmpeg_bin = find_binary("ffmpeg")
        if not ytdlp_bin:
            with self._lock:
                job = self._jobs.get(job_id)
                if job:
                    job["status"] = "failed"
                    job["phase"] = "Hata"
                    job["error"] = "yt-dlp bulunamadı. Lütfen 'brew install yt-dlp' ile kurun."
                    job["updated_at"] = time.time()
                    self._save_history()
                    self._cv.notify_all()
            return

        attempt = 0
        while True:
            attempt += 1
            with self._lock:
                if job_id not in self._jobs:
                    return
                job_snapshot = dict(self._jobs[job_id])

            cmd = self._build_ytdlp_command(job_snapshot, ytdlp_bin, ffmpeg_bin)
            log_lines: deque[str] = deque(maxlen=50)
            proc: subprocess.Popen[str] | None = None
            skipped_fragments = 0
            aborted_for_skips = False

            try:
                popen_kwargs: dict[str, Any] = {
                    "stdout": subprocess.PIPE,
                    "stderr": subprocess.STDOUT,
                    "text": True,
                    "encoding": "utf-8",
                    "errors": "replace",
                    "bufsize": 1,
                    "env": build_env(),
                }
                if IS_WINDOWS:
                    popen_kwargs["creationflags"] = (
                        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    )
                else:
                    popen_kwargs["start_new_session"] = True
                proc = subprocess.Popen(cmd, **popen_kwargs)
                with self._lock:
                    self._procs[job_id] = proc

                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    line = raw_line.strip()
                    if not line:
                        continue

                    if line.startswith("VF_PROG|"):
                        parts = line.split("|", 10)
                        if len(parts) >= 11:
                            _, p_status, p_pct, p_dl, p_total, p_est, p_speed, p_eta, p_fidx, p_fcnt, p_title = parts
                            pct = safe_float(p_pct)
                            dl_b = safe_int(p_dl)
                            tot_b = safe_int(p_total) or safe_int(p_est)
                            spd = safe_float(p_speed)
                            eta = safe_int(p_eta)
                            fidx = safe_int(p_fidx)
                            fcnt = safe_int(p_fcnt)
                            with self._lock:
                                job = self._jobs.get(job_id)
                                if job and job["status"] == "downloading":
                                    if pct is not None:
                                        job["progress"] = round(max(0.0, min(100.0, pct)), 1)
                                    elif fidx is not None and fcnt and fcnt > 0:
                                        job["progress"] = round(min(100.0, (fidx / fcnt) * 100.0), 1)
                                    elif dl_b and tot_b and tot_b > 0:
                                        job["progress"] = round(min(100.0, (dl_b / tot_b) * 100.0), 1)
                                    if dl_b is not None:
                                        job["downloaded_bytes"] = dl_b
                                    if tot_b is not None:
                                        job["total_bytes"] = tot_b
                                    job["speed"] = spd
                                    job["eta"] = eta
                                    if fidx is not None and fcnt and fcnt > 0:
                                        job["phase"] = f"İndiriliyor (Parça {fidx}/{fcnt})"
                                    else:
                                        job["phase"] = "İndiriliyor"
                                    if (
                                        p_title
                                        and p_title not in ("NA", "None")
                                        and not is_generic_title(p_title)
                                    ):
                                        job["title"] = p_title[:180]
                                    job["updated_at"] = time.time()
                        continue

                    if line.startswith("VF_META|"):
                        parts = line.split("|", 2)
                        if (
                            len(parts) >= 2
                            and parts[1] not in ("", "NA", "None")
                            and not is_generic_title(parts[1])
                        ):
                            with self._lock:
                                job = self._jobs.get(job_id)
                                if job:
                                    job["title"] = parts[1][:180]
                                    job["updated_at"] = time.time()
                        continue

                    if line.startswith("VF_FINAL|"):
                        final_path = line.split("|", 1)[1].strip()
                        if final_path and final_path not in ("NA", "None"):
                            with self._lock:
                                job = self._jobs.get(job_id)
                                if job:
                                    job["filepath"] = final_path
                                    job["filename"] = os.path.basename(final_path)
                                    job["updated_at"] = time.time()
                        continue

                    log_lines.append(line)

                    low_line = line.lower()
                    if "skipping fragment" in low_line or "fragment not found" in low_line:
                        skipped_fragments += 1
                        if skipped_fragments >= 15:
                            aborted_for_skips = True
                            self._terminate_proc(proc)
                            break

                    if "[Merger]" in line or "[ExtractAudio]" in line or "[VideoRemuxer]" in line:
                        with self._lock:
                            job = self._jobs.get(job_id)
                            if job and job["status"] == "downloading":
                                job["status"] = "merging"
                                job["phase"] = "Birleştiriliyor (FFmpeg)..."
                                job["speed"] = None
                                job["eta"] = None
                                job["updated_at"] = time.time()
                    elif "[download] Destination:" in line:
                        dest = line.split("Destination:", 1)[1].strip()
                        with self._lock:
                            job = self._jobs.get(job_id)
                            if job:
                                job["filepath"] = dest
                                job["filename"] = os.path.basename(dest)
                                job["updated_at"] = time.time()
                    elif "has already been downloaded" in line:
                        m = re.search(r"\[download\]\s+(.+?)\s+has already been downloaded", line)
                        with self._lock:
                            job = self._jobs.get(job_id)
                            if job and m:
                                job["filepath"] = m.group(1).strip()
                                job["filename"] = os.path.basename(job["filepath"])
                                job["progress"] = 100.0

                ret = proc.wait()
                joined_err = "\n".join(log_lines)
                cur_cf = int(job_snapshot.get("concurrent_fragments", 1))
                should_step_down = (
                    ret != 0
                    and not aborted_for_skips
                    and attempt < 3
                    and cur_cf > 1
                    and ("part-Frag" in joined_err or "No such file or directory" in joined_err)
                )
                next_cf = 2 if cur_cf > 2 else 1

                with self._lock:
                    self._procs.pop(job_id, None)
                    job = self._jobs.get(job_id)
                    if not job:
                        self._cv.notify_all()
                        return
                    if job["status"] in ("paused", "cancelled"):
                        job["speed"] = None
                        job["eta"] = None
                        job["updated_at"] = time.time()
                        self._save_history()
                        self._cv.notify_all()
                        return
                    if should_step_down:
                        job["concurrent_fragments"] = next_cf
                        job["status"] = "downloading"
                        job["phase"] = f"Güvenli hızda devam ediliyor ({next_cf} parça)..."
                        job["error"] = None
                        job["updated_at"] = time.time()
                        continue
                    if aborted_for_skips:
                        job["status"] = "failed"
                        job["phase"] = "Başarısız"
                        job["speed"] = None
                        job["eta"] = None
                        job["error"] = (
                            f"{skipped_fragments} HLS parçası indirilemedi (akış süresi dolmuş veya sunucu bağlantıyı kesmiş olabilir). "
                            "Sayfayı yenileyip taze akış yakalayarak tekrar deneyin."
                        )
                        job["updated_at"] = time.time()
                    elif ret == 0:
                        is_audio_only = job.get("quality") == "audio" or job.get("container") in ("mp3", "m4a")
                        ok_media, media_err, media_warn = verify_downloaded_media(job.get("filepath"), is_audio_only)
                        if not ok_media:
                            job["status"] = "failed"
                            job["phase"] = "Eksik / Bozuk"
                            job["speed"] = None
                            job["eta"] = None
                            job["error"] = media_err
                            job["warning"] = None
                        else:
                            job["status"] = "completed"
                            job["phase"] = "Tamamlandı"
                            job["progress"] = 100.0
                            job["speed"] = None
                            job["eta"] = 0
                            job["error"] = None
                            if skipped_fragments > 0 and not media_warn:
                                media_warn = f"Uyarı: İndirme sırasında {skipped_fragments} parça atlandı."
                            job["warning"] = media_warn
                            if job.get("filepath") and os.path.isfile(job["filepath"]):
                                try:
                                    size = os.path.getsize(job["filepath"])
                                    job["downloaded_bytes"] = size
                                    job["total_bytes"] = size
                                except OSError:
                                    pass
                        job["updated_at"] = time.time()
                    else:
                        job["status"] = "failed"
                        job["phase"] = "Başarısız"
                        job["speed"] = None
                        job["eta"] = None
                        job["error"] = classify_error(list(log_lines))
                        job["updated_at"] = time.time()
                    self._save_history()
                    self._cv.notify_all()
                    return
            except Exception as exc:
                with self._lock:
                    self._procs.pop(job_id, None)
                    job = self._jobs.get(job_id)
                    if job and job["status"] not in ("paused", "cancelled"):
                        job["status"] = "failed"
                        job["phase"] = "Hata"
                        job["error"] = str(exc)[:260]
                        job["speed"] = None
                        job["eta"] = None
                        job["updated_at"] = time.time()
                    self._save_history()
                    self._cv.notify_all()
                    return

    def _terminate_proc(self, proc: subprocess.Popen[str]) -> None:
        if IS_WINDOWS:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=5,
                    **subprocess_hidden_kwargs(),
                )
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
            return
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass

    def pause_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            if job["status"] in ("queued", "downloading", "merging"):
                job["status"] = "paused"
                job["phase"] = "Duraklatıldı"
                job["speed"] = None
                job["eta"] = None
                job["updated_at"] = time.time()
                proc = self._procs.get(job_id)
                if proc and proc.poll() is None:
                    self._terminate_proc(proc)
                self._save_history()
                self._cv.notify_all()
            return dict(job)

    def resume_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            if job["status"] in ("paused", "failed", "cancelled"):
                if job.get("error") and "part-Frag" in str(job["error"]):
                    job["concurrent_fragments"] = 1
                job["status"] = "queued"
                job["phase"] = "Sırada"
                job["error"] = None
                job["updated_at"] = time.time()
                self._save_history()
                self._cv.notify_all()
            return dict(job)

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            job["status"] = "cancelled"
            proc = self._procs.get(job_id)
            if proc and proc.poll() is None:
                self._terminate_proc(proc)
            self._jobs.pop(job_id, None)
            if job_id in self._order:
                self._order.remove(job_id)
            self._save_history()
            self._cv.notify_all()
            return True

    def clear_completed(self) -> int:
        with self._lock:
            to_remove = [
                jid for jid, j in self._jobs.items() if j["status"] in ("completed", "cancelled")
            ]
            for jid in to_remove:
                self._jobs.pop(jid, None)
                if jid in self._order:
                    self._order.remove(jid)
            self._save_history()
            return len(to_remove)

    def probe_url(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = validate_web_url(payload.get("url"))
        ytdlp_bin = find_binary("yt-dlp")
        if not ytdlp_bin:
            raise RuntimeError("yt-dlp bulunamadı.")

        cmd = [
            ytdlp_bin,
            "--dump-single-json",
            "--no-warnings",
            "--no-playlist",
            "--socket-timeout", "20",
        ]
        cookies = str(payload.get("cookies_browser") or "none").strip().lower()
        if cookies != "none" and cookies in ALLOWED_COOKIES:
            cmd.extend(["--cookies-from-browser", cookies])

        headers = sanitize_headers(payload.get("headers"))
        if payload.get("referer"):
            headers["referer"] = validate_web_url(payload["referer"])
        if payload.get("user_agent"):
            headers["user-agent"] = sanitize_header_value(str(payload["user_agent"]))

        if headers.get("referer"):
            cmd.extend(["--referer", headers["referer"]])
        if headers.get("user-agent"):
            cmd.extend(["--user-agent", headers["user-agent"]])
        if headers.get("origin"):
            cmd.extend(["--add-header", f"Origin:{headers['origin']}"])

        cmd.extend(["--", url])
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=35,
            env=build_env(),
            **subprocess_hidden_kwargs(),
        )
        if proc.returncode != 0:
            err_lines = (proc.stderr or proc.stdout or "").strip().splitlines()
            raise RuntimeError(classify_error(err_lines))

        info = json.loads(proc.stdout)
        formats_raw = info.get("formats") or []
        heights: set[int] = set()
        audio_langs: dict[str, str] = {}
        selectable_formats: list[dict[str, Any]] = []

        for f in formats_raw:
            if not isinstance(f, dict):
                continue
            h = f.get("height")
            vcodec = f.get("vcodec")
            acodec = f.get("acodec")
            if isinstance(h, int) and h >= 144 and vcodec and vcodec != "none":
                heights.add(h)
            lang = f.get("language")
            if acodec and acodec != "none" and lang:
                audio_langs[str(lang)] = str(f.get("format_note") or lang)
            if (vcodec and vcodec != "none") or (acodec and acodec != "none"):
                selectable_formats.append(
                    {
                        "format_id": str(f.get("format_id") or ""),
                        "ext": str(f.get("ext") or ""),
                        "height": h,
                        "fps": f.get("fps"),
                        "vcodec": vcodec,
                        "acodec": acodec,
                        "filesize": f.get("filesize") or f.get("filesize_approx"),
                        "note": str(f.get("format_note") or ""),
                        "language": lang,
                    }
                )

        sorted_heights = sorted(heights, reverse=True)
        # Keep top distinct video resolutions + best audio formats
        best_by_height: dict[int, dict[str, Any]] = {}
        for sf in selectable_formats:
            h = sf.get("height")
            if not h:
                continue
            prev = best_by_height.get(h)
            if not prev or (sf.get("ext") == "mp4" and prev.get("ext") != "mp4"):
                best_by_height[h] = sf

        subtitles_map = info.get("subtitles") or {}
        return {
            "title": info.get("title") or urlsplit(url).hostname or "Video",
            "uploader": info.get("uploader") or info.get("channel") or "",
            "duration": info.get("duration"),
            "thumbnail": info.get("thumbnail") or "",
            "extractor": info.get("extractor_key") or info.get("extractor") or "",
            "is_playlist": info.get("_type") == "playlist",
            "heights": sorted_heights,
            "audio_langs": [{"code": k, "label": v} for k, v in sorted(audio_langs.items())],
            "subtitles": sorted(list(subtitles_map.keys()))[:20],
            "formats": [best_by_height[h] for h in sorted(best_by_height.keys(), reverse=True)],
        }

    def shutdown(self) -> None:
        with self._lock:
            self._shutdown = True
            for proc in list(self._procs.values()):
                if proc.poll() is None:
                    self._terminate_proc(proc)
            self._save_history()
            self._cv.notify_all()


MANAGER = DownloadManager()


class VideoFetchHandler(BaseHTTPRequestHandler):
    server_version = f"{APP_NAME}/{APP_VERSION}"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep terminal clean unless debugging
        if os.environ.get("VIDEOFETCH_DEBUG"):
            super().log_message(format, *args)

    def _cors_origin(self) -> str | None:
        origin = self.headers.get("Origin", "")
        if (
            origin.startswith("chrome-extension://")
            or origin.startswith("http://127.0.0.1")
            or origin.startswith("http://localhost")
        ):
            return origin
        return None

    def _send_cors_headers(self) -> None:
        origin = self._cors_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > 2 * 1024 * 1024:
            raise ValueError("İstek gövdesi çok büyük.")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON nesnesi bekleniyor.")
        return data

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (WEB_DIR / clean).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Dosya bulunamadı."})
            return
        content = target.read_bytes()
        ctype = MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/api/health":
            ytdlp = find_binary("yt-dlp")
            ffmpeg = find_binary("ffmpeg")
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "app": APP_NAME,
                    "version": APP_VERSION,
                    "platform": sys.platform,
                    "yt_dlp": bool(ytdlp),
                    "yt_dlp_version": get_binary_version(ytdlp),
                    "ffmpeg": bool(ffmpeg),
                    "output_dir": MANAGER.get_settings()["output_dir"],
                    "extension_dir": str(BASE_DIR / "chrome-extension"),
                },
            )
            return
        if path == "/api/downloads":
            self._send_json(HTTPStatus.OK, {"downloads": MANAGER.list_jobs()})
            return
        if path == "/api/settings":
            self._send_json(HTTPStatus.OK, {"settings": MANAGER.get_settings()})
            return
        if path == "/api/detected":
            self._send_json(HTTPStatus.OK, {"streams": MANAGER.list_detected()})
            return
        if path.startswith("/api/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Bilinmeyen API yolu."})
            return
        self._serve_static(path)

    def do_POST(self) -> None:
        path = unquote(urlsplit(self.path).path)
        try:
            payload = self._read_json()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        try:
            if path == "/api/probe":
                result = MANAGER.probe_url(payload)
                self._send_json(HTTPStatus.OK, {"info": result})
                return

            if path == "/api/downloads":
                job = MANAGER.add_download(payload)
                self._send_json(HTTPStatus.CREATED, {"download": job})
                return

            if path == "/api/detected":
                entry = MANAGER.add_detected_stream(payload)
                self._send_json(HTTPStatus.CREATED, {"stream": entry})
                return

            if path == "/api/settings":
                cfg = MANAGER.update_settings(payload)
                self._send_json(HTTPStatus.OK, {"settings": cfg})
                return

            if path == "/api/open-folder":
                out_dir = Path(MANAGER.get_settings()["output_dir"]).expanduser()
                open_in_file_manager(out_dir)
                self._send_json(HTTPStatus.OK, {"ok": True, "path": str(out_dir)})
                return

            if path == "/api/open-extension-folder":
                ext_dir = BASE_DIR / "chrome-extension"
                open_in_file_manager(ext_dir)
                self._send_json(HTTPStatus.OK, {"ok": True, "path": str(ext_dir)})
                return

            if path == "/api/downloads/clear-completed":
                removed = MANAGER.clear_completed()
                self._send_json(HTTPStatus.OK, {"removed": removed})
                return

            m = re.fullmatch(r"/api/downloads/([a-f0-9]+)/([a-z]+)", path)
            if m:
                job_id, action = m.group(1), m.group(2)
                if action == "pause":
                    job = MANAGER.pause_job(job_id)
                elif action == "resume":
                    job = MANAGER.resume_job(job_id)
                elif action == "reveal":
                    job = MANAGER.get_job(job_id)
                    if not job:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "İndirme bulunamadı."})
                        return
                    fallback = Path(job.get("output_dir") or MANAGER.get_settings()["output_dir"]).expanduser()
                    reveal_in_file_manager(job.get("filepath"), fallback)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Geçersiz işlem."})
                    return
                if not job:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "İndirme bulunamadı."})
                    return
                self._send_json(HTTPStatus.OK, {"download": job})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Bilinmeyen API yolu."})
        except (ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            msg = "Analiz zaman aşımına uğradı." if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": msg})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_DELETE(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/api/detected":
            MANAGER.clear_detected()
            self._send_json(HTTPStatus.OK, {"ok": True})
            return
        m = re.fullmatch(r"/api/downloads/([a-f0-9]+)", path)
        if m:
            ok = MANAGER.delete_job(m.group(1))
            if not ok:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "İndirme bulunamadı."})
                return
            self._send_json(HTTPStatus.OK, {"ok": True})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Bilinmeyen API yolu."})


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PID_PATH.write_text(str(os.getpid()), encoding="utf-8")

    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((DEFAULT_HOST, DEFAULT_PORT), VideoFetchHandler)

    def handle_signal(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_signal)

    print(f"VideoFetch {APP_VERSION} çalışıyor: http://{DEFAULT_HOST}:{DEFAULT_PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        MANAGER.shutdown()
        server.server_close()
        try:
            if PID_PATH.is_file() and PID_PATH.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_PATH.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
