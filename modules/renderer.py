import subprocess
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

def render(input_path, output_path, subs_path, framing_mode, logger=None, encoder="libx264", skip_subs=False):
    """
    Render final video with FFmpeg.
    Supports v1.1 Modes: FIT_BLUR, CROP_LEFT, CROP_RIGHT, CROP_CENTER.
    Legacy Support: PODCAST_DUAL (mapped to splitstack logic).
    skip_subs: If True, do not burn subtitles even if file exists.
    """
    if logger is None:
        logger = logging.getLogger(__name__)
        
    input_path = Path(input_path)
    output_path = Path(output_path)
    
    # --- Robust Output Check ---
    if output_path.exists():
        if output_path.stat().st_size > 0:
            logger.info(f"⏭️ Skipping render (Exists & Valid): {output_path}")
            return True
        else:
            logger.warning(f"🗑️ Found 0-byte corrupt output. Deleting: {output_path}")
            output_path.unlink()

    # --- Filter Logic Construction ---
    vf = ""
    filter_complex = ""
    is_complex = False
    
    # 1. FIT_BLUR (Default Safe)
    if framing_mode == "FIT_BLUR":
        is_complex = True
        filter_complex = (
            "[0:v]split=2[main][bg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=20[bg];"
            "[main]scale=1080:1920:force_original_aspect_ratio=decrease[main];"
            "[bg][main]overlay=(W-w)/2:(H-h)/2"
        )
        
    # 2. CROP_LEFT (Host focus)
    elif framing_mode == "CROP_LEFT":
        vf = "crop=in_h*9/16:in_h:0:0,scale=1080:1920"
        
    # 3. CROP_RIGHT (Guest focus)
    elif framing_mode == "CROP_RIGHT":
        vf = "crop=in_h*9/16:in_h:(in_w-in_h*9/16):0,scale=1080:1920"
        
    # 4. CROP_CENTER 
    elif framing_mode == "CROP_CENTER" or framing_mode == "SINGLE_CENTER":
        vf = "crop=in_h*9/16:in_h:(in_w-in_h*9/16)/2:0,scale=1080:1920"

    # 5. PODCAST_DUAL (Legacy Split)
    elif framing_mode == "PODCAST_DUAL":
        is_complex = True
        filter_complex = (
            "[0:v]crop=iw/2:ih:0:0,scale=1080:960[left];"
            "[0:v]crop=iw/2:ih:iw/2:0,scale=1080:960[right];"
            "[left][right]vstack=inputs=2"
        )
        
    else:
        logger.warning(f"Unknown mode '{framing_mode}', falling back to FIT_BLUR")
        return render(input_path, output_path, subs_path, "FIT_BLUR", logger, encoder)

    # --- Subtitle Insertion ---
    has_subs_file = subs_path and Path(subs_path).exists()
    has_subs = has_subs_file and not skip_subs
    
    if has_subs_file and skip_subs:
        logger.info(f"🚫 Subtitle burning SKIPPED (Manual Override Active). Path: {subs_path}")
    
    if has_subs:
        subs_path_str = str(Path(subs_path).resolve()).replace("\\", "/").replace(":", "\\:")
        ass_filter = f",ass='{subs_path_str}'"
        
        if is_complex:
            filter_complex += ass_filter + "[v]"
        else:
            vf += ass_filter
    else:
        if is_complex:
            filter_complex += "[v]"

    # --- Command Building ---
    cmd = ["ffmpeg", "-y", "-i", str(input_path)]
    
    if is_complex:
        cmd.extend(["-filter_complex", filter_complex, "-map", "[v]", "-map", "0:a"])
    else:
        cmd.extend(["-vf", vf, "-c:a", "copy"]) # Use copy for audio if simple vf

    # --- Encoder Settings ---
    cmd.extend([
        "-c:v", encoder,
    ])

    # Preset/Tune based on encoder
    if "nvenc" in encoder:
        cmd.extend([
            "-preset", "p5",
            "-rc", "vbr",
            "-cq", "21",
        ])
    else:
        # CPU config (libx264)
        cmd.extend([
            "-preset", "faster",
            "-crf", "23",
            "-pix_fmt", "yuv420p" # Ensure compatibility
        ])

    cmd.extend([
        "-movflags", "+faststart",
        str(output_path)
    ])
    
    logger.info(f"🎬 Rendering: {framing_mode} (Encoder: {encoder})")
    
    from .ffmpeg_utils import run_ffmpeg_with_progress, get_video_duration
    
    try:
        # Get duration for progress calculation
        duration = get_video_duration(str(input_path))
        logger.info(f"   Video Duration: {duration}s")
        
        
        # We need to pass job_dir to check_cancel.
        # But renderer args don't have job_dir directly, only input_path.
        # input_path.parent is usually the job_dir.
        job_dir = input_path.parent
        from .utils import check_cancel
        
        # Check before starting
        check_cancel(job_dir)

        run_ffmpeg_with_progress(
            cmd,
            expected_duration=duration,
            progress_callback=lambda p: logger.info(f"   Rendering: {p:.0f}%"),
            logger_instance=logger,
            job_dir=job_dir # Pass job_dir to utils
        )
        
        logger.info("   Rendering: 100%")
        logger.info(f"✅ Render success: {output_path}")
        return True

    except subprocess.CalledProcessError as e:
        logger.error(f"❌ Render failed with {encoder}: {e.output}")
        
        # Cleanup corrupt output if it exists
        if output_path.exists():
            try:
                output_path.unlink()
            except Exception as e:
                logger.warning(f"Failed to delete corrupt output: {e}")

        # === 1. Fallback: NVENC -> CPU ===
        if "nvenc" in encoder:
            logger.warning("⚠️ NVENC failed (likely OOM). Switching to CPU (libx264)...")
            return render(input_path, output_path, subs_path, framing_mode, logger, encoder="libx264")
            
        # === 2. Fallback: Subtitles ===
        if has_subs: 
            logger.warning("⚠️ Render failed with subs. Retrying without subtitles...")
            return render(input_path, output_path, None, framing_mode, logger, encoder=encoder)
            
        raise
