from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict


def _cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return ((((config or {}).get("settings") or {}).get("clip_intro") or {}) if isinstance(config, dict) else {})


def _escape_drawtext(text: str) -> str:
    s = str(text or "")
    s = s.replace("\\", "\\\\")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    s = s.replace("%", "\\%")
    s = s.replace("\n", " ")
    return s


def _escape_drawtext_path(path_value: str) -> str:
    s = str(path_value or "").strip().replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _ffprobe_json(path: Path) -> Dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(path),
    ]
    p = _run(cmd)
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {p.stderr[-300:]}")
    return json.loads(p.stdout or "{}")


def _duration(path: Path) -> float:
    meta = _ffprobe_json(path)
    fmt = meta.get("format") if isinstance(meta, dict) else {}
    try:
        return max(0.0, float((fmt or {}).get("duration") or 0.0))
    except Exception:
        return 0.0


def _video_info(path: Path) -> tuple[int, int, float]:
    meta = _ffprobe_json(path)
    streams = meta.get("streams") if isinstance(meta, dict) else []
    v = None
    for st in streams or []:
        if isinstance(st, dict) and st.get("codec_type") == "video":
            v = st
            break
    if not isinstance(v, dict):
        return 1080, 1920, 30.0

    width = int(v.get("width") or 1080)
    height = int(v.get("height") or 1920)
    fps_raw = str(v.get("r_frame_rate") or "30/1")
    fps = 30.0
    try:
        if "/" in fps_raw:
            a, b = fps_raw.split("/", 1)
            fps = float(a) / max(float(b), 1.0)
        else:
            fps = float(fps_raw)
    except Exception:
        fps = 30.0
    if fps <= 0:
        fps = 30.0
    return width, height, fps


async def _edge_tts_save(text: str, voice: str, rate: str, volume: str, out_file: Path) -> None:
    import edge_tts

    communicator = edge_tts.Communicate(text=text, voice=voice, rate=rate, volume=volume)
    await communicator.save(str(out_file))


def _split_lines(text: str, words_per_line: int = 3) -> list[str]:
    words = [w for w in str(text or "").split(" ") if w]
    if not words:
        return []
    out: list[str] = []
    for i in range(0, len(words), max(1, int(words_per_line))):
        out.append(" ".join(words[i : i + max(1, int(words_per_line))]))
    return out


def _build_tts(
    text: str,
    clip_cfg: Dict[str, Any],
    work_dir: Path,
    logger,
) -> tuple[Path, bool]:
    tts_cfg = (clip_cfg.get("tts") or {}) if isinstance(clip_cfg, dict) else {}
    voice = str(tts_cfg.get("voice") or "id-ID-GadisNeural")
    rate = str(tts_cfg.get("rate") or "+0%")
    volume = str(tts_cfg.get("volume") or "+0%")
    retries = max(1, int(tts_cfg.get("retries") or 3))

    cache_dir_raw = str(tts_cfg.get("cache_dir") or "runtime/tts_cache")
    cache_dir = Path(cache_dir_raw)
    if not cache_dir.is_absolute():
        work = Path(work_dir)
        base_root = work.parents[2] if len(work.parents) >= 3 else work.parent
        cache_dir = (base_root / cache_dir).resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)

    key = hashlib.sha256(f"{text}|{voice}|{rate}|{volume}".encode("utf-8")).hexdigest()
    out_file = cache_dir / f"{key}.mp3"
    if out_file.exists() and out_file.stat().st_size > 512:
        return out_file, True

    last_err = ""
    for attempt in range(retries):
        try:
            asyncio.run(_edge_tts_save(text, voice, rate, volume, out_file))
            if out_file.exists() and out_file.stat().st_size > 512:
                return out_file, False
        except Exception as e:
            last_err = str(e)
            if logger:
                logger.warning(f"edge-tts attempt {attempt + 1}/{retries} failed: {e}")
    raise RuntimeError(f"edge-tts synthesis failed: {last_err or 'unknown'}")


def build_required_intro(
    input_video: Path,
    output_video: Path,
    hook_text: str,
    config: Dict[str, Any],
    logger=None,
) -> Dict[str, Any]:
    clip_cfg = _cfg(config)
    text_cfg = (clip_cfg.get("text") or {}) if isinstance(clip_cfg, dict) else {}
    freeze_padding_sec = float(clip_cfg.get("freeze_padding_sec") or 0.35)
    min_duration = float(clip_cfg.get("min_duration_sec") or 1.5)
    max_duration = float(clip_cfg.get("max_duration_sec") or 4.5)

    if not hook_text or not str(hook_text).strip():
        raise RuntimeError("HOOK_REQUIRED_EMPTY")

    input_video = Path(input_video)
    output_video = Path(output_video)
    output_video.parent.mkdir(parents=True, exist_ok=True)

    tts_file, cache_hit = _build_tts(str(hook_text).strip(), clip_cfg, input_video.parent, logger)
    tts_duration = _duration(tts_file)
    if tts_duration <= 0:
        raise RuntimeError("TTS_DURATION_INVALID")

    intro_duration = max(min_duration, min(max_duration, tts_duration + freeze_padding_sec))
    width, height, fps = _video_info(input_video)

    intro_seg = input_video.parent / f"intro_segment_{output_video.stem}.mp4"
    freeze_frame = input_video.parent / f"intro_frame_{output_video.stem}.png"
    intro_text = str(hook_text).upper().strip()
    max_words = int(text_cfg.get("max_words") or 12)
    intro_text = " ".join([w for w in intro_text.split(" ") if w][:max_words])

    lines = _split_lines(intro_text, words_per_line=int(text_cfg.get("words_per_line") or 3))
    if not lines:
        raise RuntimeError("HOOK_REQUIRED_EMPTY_AFTER_NORMALIZE")

    font_size = int(text_cfg.get("font_size") or 58)
    line_height = int(text_cfg.get("line_height") or 86)
    total_text_h = len(lines) * line_height
    start_y = (height // 2) - (total_text_h // 2)
    color = str(text_cfg.get("font_color") or "black")
    box_color = str(text_cfg.get("box_color") or "white@0.96")
    box_border = int(text_cfg.get("box_border") or 20)
    border_color = str(text_cfg.get("border_color") or "black")
    border_width = int(text_cfg.get("border_width") or 3)

    fontfile_raw = str(text_cfg.get("fontfile") or "").strip()
    if not fontfile_raw:
        for candidate in (
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("C:/Windows/Fonts/arialbd.ttf"),
            Path("C:/Windows/Fonts/ariblk.ttf"),
            Path("/mnt/c/Windows/Fonts/arial.ttf"),
            Path("/mnt/c/Windows/Fonts/arialbd.ttf"),
            Path("/mnt/c/Windows/Fonts/ariblk.ttf"),
        ):
            if candidate.exists():
                fontfile_raw = str(candidate)
                break
    fontfile_expr = ""
    if fontfile_raw:
        fontfile_expr = f"fontfile='{_escape_drawtext_path(fontfile_raw)}':"

    draw_filters: list[str] = []
    for i, line in enumerate(lines):
        esc = _escape_drawtext(line)
        y = start_y + (i * line_height)
        draw_filters.append(
            "drawtext="
            f"{fontfile_expr}"
            f"text='{esc}':"
            f"fontsize={font_size}:"
            f"fontcolor={color}:"
            "x=(w-text_w)/2:"
            f"y={y}:"
            "box=1:"
            f"boxcolor={box_color}:"
            f"boxborderw={box_border}:"
            f"borderw={border_width}:"
            f"bordercolor={border_color}"
        )
    draw_chain = ",".join(draw_filters)

    cmd_frame = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_video),
        "-frames:v",
        "1",
        str(freeze_frame),
    ]
    p0 = _run(cmd_frame)
    if p0.returncode != 0 or not freeze_frame.exists():
        raise RuntimeError(f"INTRO_FREEZE_FRAME_FAILED: {p0.stderr[-500:]}")

    cmd_intro = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-framerate",
        str(fps),
        "-i",
        str(freeze_frame),
        "-i",
        str(tts_file),
        "-vf",
        draw_chain,
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-r",
        str(fps),
        "-s",
        f"{width}x{height}",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-t",
        str(intro_duration),
        str(intro_seg),
    ]
    p1 = _run(cmd_intro)
    if p1.returncode != 0:
        raise RuntimeError(f"INTRO_SEGMENT_FAILED: {p1.stderr[-500:]}")

    cmd_concat = [
        "ffmpeg",
        "-y",
        "-i",
        str(intro_seg),
        "-i",
        str(input_video),
        "-filter_complex",
        "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[outv][outa]",
        "-map",
        "[outv]",
        "-map",
        "[outa]",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        str(output_video),
    ]
    p2 = _run(cmd_concat)
    if p2.returncode != 0:
        raise RuntimeError(f"INTRO_CONCAT_FAILED: {p2.stderr[-500:]}")

    for temp in (intro_seg, freeze_frame):
        try:
            if temp.exists():
                temp.unlink()
        except Exception:
            pass

    if not output_video.exists() or output_video.stat().st_size <= 0:
        raise RuntimeError("INTRO_OUTPUT_MISSING")

    tts_cfg = (clip_cfg.get("tts") or {}) if isinstance(clip_cfg, dict) else {}
    return {
        "output_path": str(output_video),
        "tts_voice": str(tts_cfg.get("voice") or "id-ID-GadisNeural"),
        "intro_duration_sec": float(intro_duration),
        "hook_text_used": str(hook_text),
        "cache_hit": bool(cache_hit),
        "tts_audio_path": str(tts_file),
    }
