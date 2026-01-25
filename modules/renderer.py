import subprocess
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

def render(input_path, output_path, subs_path, framing_mode, logger=None):
    """
    Render final video with FFmpeg.
    Supports v1.1 Modes: FIT_BLUR, CROP_LEFT, CROP_RIGHT, CROP_CENTER.
    Legacy Support: PODCAST_DUAL (mapped to splitstack logic).
    """
    if logger is None:
        logger = logging.getLogger(__name__)
        
    input_path = Path(input_path)
    output_path = Path(output_path)
    
    if output_path.exists():
        logger.info(f"⏭️ Skipping render (Exists): {output_path}")
        return True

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
        return render(input_path, output_path, subs_path, "FIT_BLUR", logger)

    # --- Subtitle Insertion ---
    has_subs = subs_path and Path(subs_path).exists()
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
        "-c:v", "h264_nvenc",
        "-preset", "p5",
        "-rc", "vbr",
        "-cq", "21",
        "-movflags", "+faststart",
        str(output_path)
    ])
    
    logger.info(f"🎬 Rendering: {framing_mode}")
    
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        logger.info(f"✅ Render success: {output_path}")
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"❌ Render failed: {e.stderr}")
        if has_subs: 
            logger.warning("Retrying without subtitles...")
            return render(input_path, output_path, None, framing_mode, logger)
        raise
