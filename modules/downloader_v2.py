import yt_dlp
from pytubefix import YouTube
from pytubefix.cli import on_progress
import json
import logging
from pathlib import Path
from .utils import StateManager
import time
import os
import random

try:
    import yaml
except Exception:
    yaml = None

# Get logger for this module
module_logger = logging.getLogger(__name__)

print("DEBUG: DOWNLOADER IMPORTED (v2)")

import re

def strip_ansi(text):
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)


def _probe_video_height(path: Path) -> int:
    """Best-effort ffprobe height. Returns 0 if unknown."""
    try:
        import subprocess
        import json as _json

        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            str(path),
        ]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if p.returncode == 0:
            info = _json.loads(p.stdout)
            for s in info.get("streams") or []:
                if s.get("codec_type") == "video":
                    return int(s.get("height") or 0)

        # Fallback: ffmpeg -i output parsing (works even when ffprobe is missing)
        cmd2 = [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(path),
        ]
        p2 = subprocess.run(cmd2, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        txt = (p2.stderr or "") + "\n" + (p2.stdout or "")
        m = re.search(r"[,\s](\d{2,5})x(\d{2,5})[,\s]", txt)
        if m:
            try:
                return int(m.group(2))
            except Exception:
                return 0
    except Exception:
        return 0
    return 0


def _height_from_ytdlp_info(info: dict) -> int:
    """Extract best-effort height from a yt-dlp info dict."""
    try:
        if not isinstance(info, dict):
            return 0
        # Direct field on many extractors
        h = info.get("height")
        if h:
            return int(h)

        # If yt-dlp merged formats, requested_formats may exist
        req = info.get("requested_formats")
        if isinstance(req, list) and req:
            heights = []
            for f in req:
                if isinstance(f, dict) and f.get("height"):
                    heights.append(int(f.get("height")))
            if heights:
                return max(heights)
    except Exception:
        return 0
    return 0


def _is_blocking_ytdlp_error(text: str) -> bool:
    clean = strip_ansi(str(text or "")).lower()
    blocking_patterns = (
        "http error 403",
        "forbidden",
        "empty",
        "n challenge solving failed",
        "remote component challenge solver script",
        "requested format is not available",
        "sign in to confirm your age",
        "video is unavailable",
        "sign in to confirm you're not a bot",
        "this request was detected as a bot",
        "use --cookies-from-browser or --cookies",
        "po_token",
    )
    return any(p in clean for p in blocking_patterns)


def _is_auth_bot_error(text: str) -> bool:
    clean = strip_ansi(str(text or "")).lower()
    patterns = (
        "sign in to confirm you're not a bot",
        "this request was detected as a bot",
        "use --cookies-from-browser or --cookies",
        "po_token",
        "cookies",
        "captcha",
        "confirm you're not a bot",
    )
    return any(p in clean for p in patterns)


def _load_downloader_cfg() -> dict:
    cfg_path = Path(__file__).resolve().parents[1] / "config" / "app_config.yaml"
    if not cfg_path.exists() or yaml is None:
        return {}
    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        return (((raw.get("settings") or {}).get("youtube_downloader") or {})) if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _resolve_cookiefile(cfg: dict) -> str:
    candidates = [
        cfg.get("cookiefile"),
        os.getenv("BMAD_YTDLP_COOKIEFILE"),
        Path(__file__).resolve().parents[1] / "cookies.txt",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if not path.is_absolute():
            path = (Path(__file__).resolve().parents[1] / path).resolve()
        return str(path)
    return str((Path(__file__).resolve().parents[1] / "cookies.txt").resolve())


def _build_extractor_args(cfg: dict) -> dict:
    extractor_args: dict[str, dict[str, list[str]]] = {"youtube": {}}
    clients = cfg.get("player_clients") or ["default", "mweb"]
    if isinstance(clients, str):
        clients = [c.strip() for c in clients.split(",") if c.strip()]
    clients = [str(c).strip() for c in clients if str(c).strip()]
    if clients:
        extractor_args["youtube"]["player-client"] = clients

    po_token = str(cfg.get("po_token") or os.getenv("BMAD_YTDLP_PO_TOKEN") or "").strip()
    po_client = str(cfg.get("po_token_client") or os.getenv("BMAD_YTDLP_PO_TOKEN_CLIENT") or "mweb.gvs").strip()
    if po_token:
        extractor_args["youtube"]["po_token"] = [f"{po_client}+{po_token}"]

    if not extractor_args["youtube"]:
        return {}
    return extractor_args

def download_video(url, output_dir, max_retries=3, job_logger=None, provider="auto", min_height: int = 720):
    """
    Download video + metadata JSON. Idempotent with retry logic.
    Uses yt-dlp first, falls back to pytubefix on 403 Forbidden.
    """
    # Use provided job_logger, or fall back to module logger
    logger = job_logger if job_logger else module_logger

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Fix Bug #78: No Disk Space Checks
    import shutil
    total, used, free = shutil.disk_usage(output_dir)
    if free < 500 * 1024 * 1024: # 500MB
        raise OSError(f"Insufficient disk space. Required 500MB, available {free/1024/1024:.1f}MB")
    
    video_path = output_dir / "input.mp4"
    info_path = output_dir / "info.json"
    downloader_cfg = _load_downloader_cfg()
    
    # Idempotency: Check if files already exist (but enforce min source resolution)
    if video_path.exists() and info_path.exists():
        try:
            h = _probe_video_height(video_path)
        except Exception:
            h = 0
        if h and h >= int(min_height or 0):
            logger.info(f"⏭️ Skipping download (Files exist, height={h}): {video_path}")
            try:
                return json.loads(info_path.read_text(encoding='utf-8'))
            except Exception:
                logger.warning("Existing info.json invalid, re-downloading...")
        else:
            logger.warning(f"⚠️ Existing source too low-res (height={h}). Re-downloading for >= {min_height}p")
            # Cleanup existing low-res artifacts
            for p in output_dir.glob("input*"):
                try:
                    if p.is_file():
                        p.unlink()
                except Exception:
                    pass
            try:
                info_path.unlink()
            except Exception:
                pass
    
    
    # Progress hook to log download percentage
    def progress_hook(d):
        # 1. Check for cancellation
        try:
             # output_dir is passed to download_video
             from .utils import check_cancel
             check_cancel(output_dir)
        except Exception as e:
             # Stop download immediately
             raise e

        if d['status'] == 'downloading':
            # Log every ~10% or so (check _percent_str)
            p = strip_ansi(str(d.get('_percent_str', '0%'))).replace('%','').strip()
            try:
                val = float(p)
                # Log only on integer boundaries divisible by 10 to reduce noise
                if int(val) % 10 == 0 and int(val) > 0:
                     logger.info(f"⬇️ Downloading: {strip_ansi(str(d.get('_percent_str', '0%'))).strip()} of {d.get('_total_bytes_str', 'Unknown')}")
            except Exception as e:
                 logger.debug(f"Progress hook error: {e}")

    # Redirect yt-dlp logs to our standard logger
    class MyLogger:
        def debug(self, msg): pass
        def info(self, msg): pass
        def warning(self, msg): logger.warning(msg)
        def error(self, msg): logger.error(msg)
    
    # Prefer HD sources to avoid blurry upscales in 1080x1920 renders.
    # Enforce minimum height to avoid accidental 144p/360p downloads.
    try:
        min_height = int(min_height)
    except Exception:
        min_height = 720
    if min_height < 144:
        min_height = 144
    if min_height > 1080:
        min_height = 1080

    ydl_opts = {
        'format': (
            f'bestvideo[ext=mp4][height>={min_height}][height<=1080]+bestaudio[ext=m4a]'
            f'/best[ext=mp4][height>={min_height}][height<=1080]'
            f'/bestvideo[height>={min_height}][height<=1080]+bestaudio'
            f'/best[height>={min_height}][height<=1080]'
        ),
        'outtmpl': str(video_path).replace(".mp4", ""),
        'merge_output_format': 'mp4',
        'writeinfojson': True,
        'quiet': True,
        'no_warnings': True,
        'logger': MyLogger(),
        'progress_hooks': [progress_hook],
        # Fix Bug #40: Hardcoded Windows Paths (Portable cookies path)
        'cookiefile': _resolve_cookiefile(downloader_cfg),
        # Fix Bug P3: Deprecated JS Runtime warning
        'js_runtimes': {'node': {}},
        'remote_components': ['ejs:github'],
        'color': {'stdout': 'never', 'stderr': 'never'},
    }
    extractor_args = _build_extractor_args(downloader_cfg)
    if extractor_args:
        ydl_opts['extractor_args'] = extractor_args
    
    last_error = None
    fallback_needed = False
    
    # --- PRIMARY METHOD SELECTION ---
    use_ytdlp = True
    use_fallback = False
    
    if provider == "pytubefix":
        logger.info("🔧 Provider set to PYTUBEFIX. Skipping yt-dlp.")
        use_ytdlp = False
        use_fallback = True
    elif provider == "yt-dlp":
        logger.info("🔧 Provider set to YT-DLP only.")
    
    # --- PRIMARY METHOD: yt-dlp ---
    if use_ytdlp:
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"⬇️ Downloading (Attempt {attempt}/{max_retries}) with yt-dlp: {url}")
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                
                generated_info = Path(str(video_path).replace(".mp4", ".info.json"))
                if generated_info.exists():
                    generated_info.replace(info_path)
                
                if not video_path.exists():
                    raise FileNotFoundError(f"Video file missing after download: {video_path}")

                # Enforce min height after download
                h_probe = _probe_video_height(video_path)
                h_meta = _height_from_ytdlp_info(info)
                h = h_probe or h_meta
                if h and h < min_height:
                    raise RuntimeError(f"Downloaded source too low-res: {h}p < {min_height}p")
                if not info_path.exists():
                     # Fix Bug #86: JSON Encoding
                     info_path.write_text(json.dumps({'title': 'Unknown', 'id': 'unknown'}, ensure_ascii=False, indent=2), encoding='utf-8')
                
                logger.info(f"✅ Download success with yt-dlp: {video_path}")
                return json.loads(info_path.read_text(encoding='utf-8'))
            
            except Exception as e:
                last_error = e
                # Strip ANSI codes for clean string matching
                clean_err = strip_ansi(str(e))
                logger.warning(f"⚠️ yt-dlp failed (Attempt {attempt}): {clean_err}")
                
                # Trigger fallback immediately on blocking/challenge errors.
                if _is_blocking_ytdlp_error(clean_err):
                    logger.warning("🚫 Encountered blocking error with yt-dlp. Switching to fallback...")
                    fallback_needed = True
                    break
                    
                # Cleanup partial files before retry (Fix Bug #93: Incomplete Cleanup)
                try:
                    cleanup_patterns = ["*input*", "info.json", "*.part", "*.ytdl"]
                    for pattern in cleanup_patterns:
                        for p in output_dir.glob(pattern):
                            if p.name not in ["job.log", "state.json"]: 
                                try:
                                    if p.is_file(): p.unlink()
                                except Exception as e:
                                    logger.warning(f"Failed to unlink {p}: {e}")
                except Exception as e:
                    logger.warning(f"Cleanup error: {e}")

                if attempt < max_retries:
                    min_sleep = max(2, int(downloader_cfg.get("retry_sleep_min_sec") or 5))
                    max_sleep = max(min_sleep, int(downloader_cfg.get("retry_sleep_max_sec") or 10))
                    time.sleep(random.uniform(min_sleep, max_sleep))
                    continue

    # --- FALLBACK METHOD: pytubefix ---
    # Trigger if fallback flag set OR (retries exhausted AND provider is not strictly yt-dlp)
    if fallback_needed or (provider == "pytubefix") or (provider == "auto" and last_error):
        logger.info("Initiating FALLBACK download with pytubefix...")
        try:
            def pytube_progress(stream, chunk, bytes_remaining):
                try:
                    total_size = stream.filesize
                    bytes_downloaded = total_size - bytes_remaining
                    percentage = (bytes_downloaded / total_size) * 100
                    if int(percentage) % 10 == 0:
                        logger.info(f"⬇️ Downloading (pytubefix): {percentage:.1f}%")
                except Exception as e:
                     logger.debug(f"Pytube progress error: {e}")

            try:
                yt = YouTube(url, "WEB", on_progress_callback=pytube_progress)
            except TypeError:
                yt = YouTube(url, on_progress_callback=pytube_progress)
            
            stream = yt.streams.filter(progressive=True, file_extension='mp4').order_by('resolution').desc().first()
            if not stream:
                stream = yt.streams.filter(file_extension='mp4').order_by('resolution').desc().first()

            if stream:
                logger.info(f"Found fallback stream: {stream.resolution} - {stream.title}")
                stream.download(output_path=str(output_dir), filename="input.mp4")

                h = _probe_video_height(video_path)
                if h and h < min_height:
                    raise RuntimeError(f"Fallback source too low-res: {h}p < {min_height}p")
                
                fallback_info = {
                    'id': yt.video_id,
                    'title': yt.title,
                    'duration': yt.length,
                    'upload_date': yt.publish_date.strftime('%Y%m%d') if yt.publish_date else '20000101',
                    'description': yt.description,
                    'webpage_url': url
                }
                # Fix Bug #86: JSON Encoding
                info_path.write_text(json.dumps(fallback_info, ensure_ascii=False, indent=2), encoding='utf-8')

                if video_path.exists() and video_path.stat().st_size > 0:
                    logger.info(f"✅ Fallback download success: {video_path}")
                    return fallback_info
            else:
                logger.error("pytubefix could not find a suitable MP4 stream")

        except Exception as e:
            logger.error(f"❌ Fallback (pytubefix) also failed: {str(e)}")
            # Raise the last yt-dlp error if fallback also fails
            if last_error:
                raise last_error
            else:
                raise e

    if last_error:
        raise last_error
    
    raise Exception("Download failed with all methods")
