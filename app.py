"""
YTDownloader Pro v5.0
Cross-platform video/audio downloader web app built on Flask + yt-dlp.

Runs on Windows / Linux / macOS / VPS / Docker / shared hosting (cPanel via passenger_wsgi.py).
"""

import os
import re
import sys
import json
import time
import uuid
import shutil
import platform
import threading
import subprocess
from pathlib import Path
from datetime import datetime

from flask import Flask, request, jsonify, send_from_directory, render_template, abort
from flask_cors import CORS

# --------------------------------------------------------------------------
# yt-dlp auto-detect: try importing the module first, fall back to the
# command-line executable if the import fails (e.g. only installed as a
# standalone binary on the system PATH).
# --------------------------------------------------------------------------
YTDLP_MODE = None
try:
    import yt_dlp  # noqa: F401
    YTDLP_MODE = "module"
except ImportError:
    YTDLP_EXE = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if YTDLP_EXE:
        YTDLP_MODE = "executable"
    else:
        YTDLP_MODE = None  # will error clearly at request time

# ffmpeg is required to merge separate video-only + audio-only streams into
# one file (needed for any resolution YouTube/others only serve as DASH), to
# convert subtitles to .srt, and to extract/convert audio-only formats.
FFMPEG_PATH = shutil.which("ffmpeg")
FFMPEG_AVAILABLE = bool(FFMPEG_PATH)

# --------------------------------------------------------------------------
# Paths (cross-platform via pathlib)
# --------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
TEMP_DIR = BASE_DIR / "temp"
CONFIG_PATH = BASE_DIR / "config.json"
HISTORY_PATH = BASE_DIR / "download_history.json"
STATIC_DIR = BASE_DIR / "static"

DOWNLOADS_DIR.mkdir(exist_ok=True)
TEMP_DIR.mkdir(exist_ok=True)

# --------------------------------------------------------------------------
# Flask app
# --------------------------------------------------------------------------
app = Flask(__name__, static_folder="static", template_folder="templates")
CORS(app)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024 * 1024  # 16 GB

# In-memory job tracking for analysis + download progress (thread-safe dict)
JOBS = {}
JOBS_LOCK = threading.Lock()

DEFAULT_CONFIG = {
    "theme": "dark",
    "auto_open_folder": False,
    "auto_open_browser": False,
    "auto_numbering": True,
    "auto_folder": True,
}


# ==========================================================================
# Config / History helpers
# ==========================================================================
def load_json(path: Path, default):
    if not path.exists():
        save_json(path, default)
        return json.loads(json.dumps(default))
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return json.loads(json.dumps(default))


def save_json(path: Path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_config():
    cfg = load_json(CONFIG_PATH, DEFAULT_CONFIG)
    merged = {**DEFAULT_CONFIG, **cfg}
    return merged


def get_history():
    return load_json(HISTORY_PATH, [])


def add_history_entry(entry: dict):
    history = get_history()
    history.insert(0, entry)
    history = history[:200]  # cap history size
    save_json(HISTORY_PATH, history)


# ==========================================================================
# Filesystem helpers
# ==========================================================================
INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(name: str) -> str:
    name = INVALID_CHARS.sub("_", name).strip()
    name = re.sub(r"\s+", " ", name)
    return name[:180] if name else "download"


def unique_path(directory: Path, filename: str, auto_numbering: bool) -> Path:
    """Return a non-colliding path in `directory`, adding 001_ prefix if needed."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    if not target.exists():
        return target
    if not auto_numbering:
        stem, suffix = target.stem, target.suffix
        n = 2
        while (directory / f"{stem} ({n}){suffix}").exists():
            n += 1
        return directory / f"{stem} ({n}){suffix}"

    stem, suffix = target.stem, target.suffix
    n = 1
    while True:
        candidate = directory / f"{n:03d}_{stem}{suffix}"
        if not candidate.exists():
            return candidate
        n += 1


def open_folder(path: Path):
    """Open a folder in the OS file browser. No-op / best-effort on servers."""
    try:
        system = platform.system()
        if system == "Windows":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception:
        return False


# ==========================================================================
# yt-dlp wrappers
# ==========================================================================
def ytdlp_extract_info(url: str, noplaylist: bool = True) -> dict:
    """Analyze a URL and return raw yt-dlp info dict.

    Works for YouTube and any of the 1000+ other sites yt-dlp supports
    (TikTok, Instagram, Facebook, Twitter/X, Vimeo, Twitch, SoundCloud, etc.)
    -- there is nothing site-specific here, it's all delegated to yt-dlp.
    """
    if YTDLP_MODE == "module":
        import yt_dlp
        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": noplaylist,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return info
    elif YTDLP_MODE == "executable":
        cmd = [YTDLP_EXE, "-J", "--no-playlist" if noplaylist else "--yes-playlist", url]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "yt-dlp failed to analyze URL")
        return json.loads(result.stdout)
    else:
        raise RuntimeError(
            "yt-dlp is not installed. Run: pip install yt-dlp"
        )


def ytdlp_probe_playlist(url: str) -> dict:
    """
    Cheap first pass: ask yt-dlp for a *flat* listing (no per-video format
    fetching) so we can tell instantly whether `url` is a single video or a
    playlist, without paying the cost of resolving formats for every entry.
    """
    if YTDLP_MODE == "module":
        import yt_dlp
        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": "in_playlist",
            "noplaylist": False,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return info
    elif YTDLP_MODE == "executable":
        cmd = [YTDLP_EXE, "-J", "--flat-playlist", "--yes-playlist", url]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "yt-dlp failed to analyze URL")
        return json.loads(result.stdout)
    else:
        raise RuntimeError("yt-dlp is not installed. Run: pip install yt-dlp")


def format_size(num_bytes):
    if not num_bytes:
        return None
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.1f}{unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f}TB"


def build_format_catalog(info: dict) -> dict:
    """
    Split raw yt-dlp formats into the 3 modes required by the frontend:
      - combined: video+audio, grouped by extension, all resolutions
      - video_only: all resolutions, no audio
      - audio_only: all bitrates / codecs, no video
    """
    formats = info.get("formats") or []

    combined = {}     # ext -> list of format dicts
    video_only = []
    audio_only = []

    for f in formats:
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        has_video = vcodec and vcodec != "none"
        has_audio = acodec and acodec != "none"
        ext = f.get("ext", "unknown")

        entry = {
            "format_id": f.get("format_id"),
            "ext": ext,
            "resolution": f.get("resolution") or (
                f"{f.get('width')}x{f.get('height')}" if f.get("width") else None
            ),
            "height": f.get("height"),
            "fps": f.get("fps"),
            "vcodec": vcodec,
            "acodec": acodec,
            "abr": f.get("abr"),
            "tbr": f.get("tbr"),
            "filesize": f.get("filesize") or f.get("filesize_approx"),
            "filesize_str": format_size(f.get("filesize") or f.get("filesize_approx")),
            "note": f.get("format_note"),
        }

        if has_video and has_audio:
            combined.setdefault(ext, []).append(entry)
        elif has_video and not has_audio:
            video_only.append(entry)
        elif has_audio and not has_video:
            audio_only.append(entry)

    # ----------------------------------------------------------------
    # Many sites (YouTube included) only ever serve ONE low-res "progressive"
    # combined stream (often 360p) -- every higher resolution exists only as
    # a video-only DASH stream. So on their own, `combined` above would show
    # just that one option. To give the user every resolution as a single
    # downloadable file, synthesize a merge (video-only + best matching
    # audio) for each video-only stream. yt-dlp + ffmpeg do the actual
    # muxing at download time via a "videoid+audioid" format selector.
    # ----------------------------------------------------------------
    if FFMPEG_AVAILABLE:
        existing_keys = {
            (ext, e["height"]) for ext, lst in combined.items() for e in lst
        }
        for v in video_only:
            key = (v["ext"], v["height"])
            if key in existing_keys:
                continue  # a native progressive stream already covers this resolution
            existing_keys.add(key)
            merged_entry = {
                "format_id": f"{v['format_id']}+bestaudio/best",
                "ext": v["ext"],
                "resolution": v["resolution"],
                "height": v["height"],
                "fps": v["fps"],
                "vcodec": v["vcodec"],
                "acodec": "merged",
                "abr": None,
                "tbr": v["tbr"],
                "filesize": v["filesize"],
                "filesize_str": v["filesize_str"],
                "note": "Video+Audio (digabung otomatis)",
                "merged": True,
            }
            combined.setdefault(v["ext"], []).append(merged_entry)

    # Sort: combined + video_only by height descending -> ascending (low to high per spec)
    for ext in combined:
        combined[ext].sort(key=lambda x: (x["height"] or 0))
    video_only.sort(key=lambda x: (x["height"] or 0))
    audio_only.sort(key=lambda x: (x["abr"] or x["tbr"] or 0))

    return {
        "combined": combined,
        "video_only": video_only,
        "audio_only": audio_only,
    }


# ==========================================================================
# Routes - pages
# ==========================================================================
@app.route("/")
def index():
    return render_template("index.html", config=get_config())


# ==========================================================================
# Routes - API: health
# ==========================================================================
@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "ytdlp_mode": YTDLP_MODE,
        "ffmpeg_available": FFMPEG_AVAILABLE,
        "time": datetime.utcnow().isoformat() + "Z",
    })


# ==========================================================================
# Routes - API: analyze
# ==========================================================================
@app.route("/api/analyze", methods=["POST"])
def analyze():
    data = request.get_json(force=True, silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "URL wajib diisi"}), 400

    # First, a cheap flat probe to see if this URL is a playlist (a YouTube
    # playlist/channel/mix link, etc.) before paying the cost of resolving
    # full formats for every single entry.
    try:
        flat = ytdlp_probe_playlist(url)
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    if flat.get("_type") == "playlist" and flat.get("entries"):
        entries = []
        for e in flat["entries"]:
            if not e:
                continue
            entry_url = e.get("url") or e.get("webpage_url") or e.get("id")
            entries.append({
                "id": e.get("id"),
                "title": e.get("title") or entry_url,
                "url": entry_url,
                "thumbnail": e.get("thumbnail") or e.get("thumbnails", [{}])[-1].get("url") if e.get("thumbnails") else None,
                "duration": e.get("duration"),
            })
        return jsonify({
            "id": str(uuid.uuid4()),
            "is_playlist": True,
            "url": url,
            "playlist_title": flat.get("title") or "Playlist",
            "count": len(entries),
            "entries": entries,
            "ffmpeg_available": FFMPEG_AVAILABLE,
        })

    # Not a playlist -> normal single-item analysis with full format list.
    try:
        info = ytdlp_extract_info(url, noplaylist=True)
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    catalog = build_format_catalog(info)
    subs = info.get("subtitles") or {}
    auto_subs = info.get("automatic_captions") or {}

    response = {
        "id": str(uuid.uuid4()),
        "is_playlist": False,
        "url": url,
        "title": info.get("title"),
        "channel": info.get("uploader") or info.get("channel"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "formats": catalog,
        "has_subtitles": bool(subs or auto_subs),
        "ffmpeg_available": FFMPEG_AVAILABLE,
    }
    return jsonify(response)


# ==========================================================================
# Routes - API: download (starts background thread, returns job id)
# ==========================================================================
@app.route("/api/download", methods=["POST"])
def start_download():
    data = request.get_json(force=True, silent=True) or {}
    url = (data.get("url") or "").strip()
    format_id = data.get("format_id")
    mode = data.get("mode", "combined")  # combined | video_only | audio_only
    custom_filename = data.get("filename")
    channel_name = data.get("channel") or "Unknown"
    title = data.get("title") or "download"
    subtitles = bool(data.get("subtitles"))
    audio_format = data.get("audio_format")  # e.g. mp3/m4a/opus/wav, audio_only mode only

    if not url or not format_id:
        return jsonify({"error": "url dan format_id wajib diisi"}), 400

    cfg = get_config()
    job_id = str(uuid.uuid4())

    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "starting",
            "percent": 0.0,
            "speed": None,
            "eta": None,
            "filename": None,
            "error": None,
            "process": None,
            "cancel_requested": False,
        }

    thread = threading.Thread(
        target=run_download_job,
        args=(job_id, url, format_id, mode, custom_filename, channel_name, title, cfg, subtitles, audio_format),
        daemon=True,
    )
    thread.start()

    return jsonify({"job_id": job_id})


PROGRESS_RE = re.compile(
    r"\[download\]\s+(?P<percent>[\d.]+)%.*?"
    r"(?:at\s+(?P<speed>[\d.]+\S*iB/s))?.*?"
    r"(?:ETA\s+(?P<eta>[\d:]+))?"
)


def build_ytdlp_cmd():
    if YTDLP_MODE == "module":
        return [sys.executable, "-m", "yt_dlp"]
    return [YTDLP_EXE]


def run_download_job(job_id, url, format_id, mode, custom_filename, channel_name, title, cfg,
                      subtitles=False, audio_format=None):
    def set_job(**kwargs):
        with JOBS_LOCK:
            JOBS[job_id].update(kwargs)

    def is_cancelled():
        with JOBS_LOCK:
            return JOBS[job_id].get("cancel_requested", False)

    set_job(status="downloading")

    job_temp_dir = TEMP_DIR / job_id
    job_temp_dir.mkdir(parents=True, exist_ok=True)

    fmt_selector = format_id
    out_template = str(job_temp_dir / "%(title)s.%(ext)s")

    cmd = build_ytdlp_cmd() + [
        "-f", fmt_selector,
        "-o", out_template,
        "--no-playlist",
        "--newline",
        "--no-mtime",
    ]

    if subtitles and FFMPEG_AVAILABLE:
        cmd += ["--write-subs", "--write-auto-subs", "--sub-langs", "all", "--convert-subs", "srt"]

    if mode == "audio_only" and audio_format and FFMPEG_AVAILABLE:
        cmd += ["-x", "--audio-format", audio_format]

    cmd += [url]

    try:
        process = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
        )
        set_job(process=process.pid)
        with JOBS_LOCK:
            JOBS[job_id]["_process_obj"] = process

        for line in process.stdout:
            if is_cancelled():
                process.terminate()
                break
            m = PROGRESS_RE.search(line)
            if m:
                percent = m.group("percent")
                speed = m.group("speed")
                eta = m.group("eta")
                set_job(
                    percent=float(percent) if percent else JOBS[job_id]["percent"],
                    speed=speed,
                    eta=eta,
                )
        process.wait()

        if is_cancelled():
            shutil.rmtree(job_temp_dir, ignore_errors=True)
            set_job(status="cancelled")
            return

        if process.returncode != 0:
            set_job(status="error", error="yt-dlp mengembalikan kode error saat download")
            return

        # Verify a file landed in temp dir (pick the largest — skips stray
        # .srt/.vtt subtitle files that may sit alongside the media file)
        produced = list(job_temp_dir.glob("*"))
        produced = [p for p in produced if p.is_file()]
        if not produced:
            set_job(status="error", error="File tidak ditemukan setelah download selesai")
            return

        media_exts = {".srt", ".vtt", ".json", ".description"}
        media_files = [p for p in produced if p.suffix.lower() not in media_exts] or produced
        src_file = max(media_files, key=lambda p: p.stat().st_size)
        sidecar_files = [p for p in produced if p != src_file]

        # Determine final filename
        ext = src_file.suffix
        base_name = sanitize_filename(custom_filename) if custom_filename else sanitize_filename(title)
        final_name = f"{base_name}{ext}"

        # Determine destination directory (auto-folder per channel)
        dest_dir = DOWNLOADS_DIR
        if cfg.get("auto_folder"):
            dest_dir = DOWNLOADS_DIR / sanitize_filename(channel_name)

        dest_path = unique_path(dest_dir, final_name, cfg.get("auto_numbering", True))
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_file), str(dest_path))

        # Move subtitle/sidecar files alongside it, matching the same stem
        for sc in sidecar_files:
            try:
                shutil.move(str(sc), str(dest_dir / f"{dest_path.stem}{sc.suffix}"))
            except OSError:
                pass

        shutil.rmtree(job_temp_dir, ignore_errors=True)

        size = dest_path.stat().st_size

        add_history_entry({
            "title": title,
            "url": url,
            "filename": dest_path.name,
            "relative_path": str(dest_path.relative_to(DOWNLOADS_DIR)),
            "date": datetime.now().isoformat(timespec="seconds"),
            "size": format_size(size),
        })

        set_job(
            status="done",
            percent=100.0,
            filename=dest_path.name,
            relative_path=str(dest_path.relative_to(DOWNLOADS_DIR)),
        )

        if cfg.get("auto_open_folder"):
            open_folder(dest_dir)

    except FileNotFoundError:
        set_job(status="error", error="yt-dlp tidak ditemukan di sistem")
    except Exception as e:
        set_job(status="error", error=str(e))


@app.route("/api/progress/<job_id>")
def progress(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Job tidak ditemukan"}), 404
    # Don't leak internal process handles / pid to the client
    safe = {k: v for k, v in job.items() if not k.startswith("_") and k != "process"}
    return jsonify(safe)


@app.route("/api/cancel/<job_id>", methods=["POST"])
def cancel_job(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"error": "Job tidak ditemukan"}), 404
        job["cancel_requested"] = True
        proc = job.get("_process_obj")
    if proc is not None:
        try:
            proc.terminate()
        except Exception:
            pass
    return jsonify({"success": True})


# ==========================================================================
# Routes - API: playlist download (batch job, one file per entry)
# ==========================================================================
QUALITY_SELECTORS = {
    # video quality presets -> yt-dlp format selector. bestvideo+bestaudio
    # falls back to a plain "best" muxed stream on sites/streams where
    # ffmpeg-based merging isn't available or applicable.
    "best":  "bv*+ba/b",
    "2160":  "bv*[height<=2160]+ba/b[height<=2160]",
    "1440":  "bv*[height<=1440]+ba/b[height<=1440]",
    "1080":  "bv*[height<=1080]+ba/b[height<=1080]",
    "720":   "bv*[height<=720]+ba/b[height<=720]",
    "480":   "bv*[height<=480]+ba/b[height<=480]",
    "360":   "bv*[height<=360]+ba/b[height<=360]",
    "audio": "ba/b",
}


@app.route("/api/download-playlist", methods=["POST"])
def start_playlist_download():
    data = request.get_json(force=True, silent=True) or {}
    entries = data.get("entries") or []
    quality = data.get("quality", "best")
    audio_only = bool(data.get("audio_only"))
    audio_format = data.get("audio_format") or "mp3"
    playlist_title = data.get("playlist_title") or "Playlist"

    entries = [e for e in entries if e.get("url")]
    if not entries:
        return jsonify({"error": "Tidak ada item playlist yang dipilih"}), 400

    cfg = get_config()
    job_id = str(uuid.uuid4())

    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "starting",
            "kind": "playlist",
            "total": len(entries),
            "done_count": 0,
            "current_index": 0,
            "current_title": None,
            "percent": 0.0,
            "speed": None,
            "eta": None,
            "items": [{"title": e.get("title"), "status": "queued"} for e in entries],
            "error": None,
            "cancel_requested": False,
            "_process_obj": None,
        }

    thread = threading.Thread(
        target=run_playlist_download_job,
        args=(job_id, entries, quality, audio_only, audio_format, playlist_title, cfg),
        daemon=True,
    )
    thread.start()

    return jsonify({"job_id": job_id})


def run_playlist_download_job(job_id, entries, quality, audio_only, audio_format, playlist_title, cfg):
    def set_job(**kwargs):
        with JOBS_LOCK:
            JOBS[job_id].update(kwargs)

    def set_item(idx, **kwargs):
        with JOBS_LOCK:
            JOBS[job_id]["items"][idx].update(kwargs)

    def is_cancelled():
        with JOBS_LOCK:
            return JOBS[job_id].get("cancel_requested", False)

    dest_dir = DOWNLOADS_DIR / sanitize_filename(playlist_title)
    dest_dir.mkdir(parents=True, exist_ok=True)

    fmt_selector = QUALITY_SELECTORS.get("audio" if audio_only else quality, QUALITY_SELECTORS["best"])

    set_job(status="downloading")

    for idx, entry in enumerate(entries):
        if is_cancelled():
            set_job(status="cancelled")
            return

        set_job(current_index=idx + 1, current_title=entry.get("title"), percent=0.0, speed=None, eta=None)
        set_item(idx, status="downloading")

        job_temp_dir = TEMP_DIR / f"{job_id}_{idx}"
        job_temp_dir.mkdir(parents=True, exist_ok=True)
        out_template = str(job_temp_dir / "%(title)s.%(ext)s")

        cmd = build_ytdlp_cmd() + [
            "-f", fmt_selector,
            "-o", out_template,
            "--no-playlist",
            "--newline",
            "--no-mtime",
        ]
        if audio_only and FFMPEG_AVAILABLE:
            cmd += ["-x", "--audio-format", audio_format]
        cmd += [entry["url"]]

        try:
            process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
            )
            with JOBS_LOCK:
                JOBS[job_id]["_process_obj"] = process

            for line in process.stdout:
                if is_cancelled():
                    process.terminate()
                    break
                m = PROGRESS_RE.search(line)
                if m and m.group("percent"):
                    set_job(percent=float(m.group("percent")), speed=m.group("speed"), eta=m.group("eta"))
            process.wait()

            if is_cancelled():
                shutil.rmtree(job_temp_dir, ignore_errors=True)
                set_item(idx, status="cancelled")
                set_job(status="cancelled")
                return

            if process.returncode != 0:
                set_item(idx, status="error")
                shutil.rmtree(job_temp_dir, ignore_errors=True)
                continue

            produced = [p for p in job_temp_dir.glob("*") if p.is_file()]
            if not produced:
                set_item(idx, status="error")
                continue
            src_file = max(produced, key=lambda p: p.stat().st_size)

            base_name = sanitize_filename(entry.get("title") or f"item_{idx+1}")
            final_name = f"{base_name}{src_file.suffix}"
            dest_path = unique_path(dest_dir, final_name, cfg.get("auto_numbering", True))
            shutil.move(str(src_file), str(dest_path))
            shutil.rmtree(job_temp_dir, ignore_errors=True)

            size = dest_path.stat().st_size
            add_history_entry({
                "title": entry.get("title"),
                "url": entry.get("url"),
                "filename": dest_path.name,
                "relative_path": str(dest_path.relative_to(DOWNLOADS_DIR)),
                "date": datetime.now().isoformat(timespec="seconds"),
                "size": format_size(size),
            })

            set_item(idx, status="done", filename=dest_path.name)
            with JOBS_LOCK:
                JOBS[job_id]["done_count"] += 1

        except Exception as e:
            set_item(idx, status="error", error=str(e))

    set_job(status="done", percent=100.0, relative_path=sanitize_filename(playlist_title))
    if cfg.get("auto_open_folder"):
        open_folder(dest_dir)


# ==========================================================================
# Routes - API: file serving
# ==========================================================================
@app.route("/api/download-file/<path:filename>")
def download_file(filename):
    """Serve a file from downloads/ (including subfolders) as attachment."""
    safe_target = (DOWNLOADS_DIR / filename).resolve()
    if DOWNLOADS_DIR.resolve() not in safe_target.parents and safe_target != DOWNLOADS_DIR.resolve():
        abort(403)
    if not safe_target.exists():
        abort(404)
    return send_from_directory(safe_target.parent, safe_target.name, as_attachment=True)


@app.route("/api/open-folder", methods=["POST"])
def api_open_folder():
    data = request.get_json(force=True, silent=True) or {}
    rel = data.get("relative_path", "")
    target_dir = (DOWNLOADS_DIR / rel).resolve().parent if rel else DOWNLOADS_DIR
    ok = open_folder(target_dir)
    return jsonify({"success": ok})


# ==========================================================================
# Routes - API: config
# ==========================================================================
@app.route("/api/config", methods=["GET", "POST"])
def api_config():
    if request.method == "GET":
        return jsonify(get_config())
    data = request.get_json(force=True, silent=True) or {}
    cfg = get_config()
    cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
    save_json(CONFIG_PATH, cfg)
    return jsonify(cfg)


# ==========================================================================
# Routes - API: history
# ==========================================================================
@app.route("/api/history", methods=["GET", "DELETE"])
def api_history():
    if request.method == "DELETE":
        save_json(HISTORY_PATH, [])
        return jsonify([])
    return jsonify(get_history())


@app.route("/api/history/<int:idx>", methods=["DELETE"])
def api_history_delete_one(idx):
    history = get_history()
    if 0 <= idx < len(history):
        history.pop(idx)
        save_json(HISTORY_PATH, history)
    return jsonify(history)


# ==========================================================================
# Entrypoint
# ==========================================================================
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    host = os.environ.get("HOST", "0.0.0.0")
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    print(f"YTDownloader Pro v5.0 starting on http://{host}:{port}  (yt-dlp mode: {YTDLP_MODE})")
    app.run(host=host, port=port, debug=debug, threaded=True)
