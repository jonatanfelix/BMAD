import subprocess
import logging
import re
import statistics
from pathlib import Path

logger = logging.getLogger(__name__)

class AudioProbe:
    """
    Analyzes audio channels to determine if the source has valid L/R spatial separation.
    Uses FFmpeg 'astats' filter.
    """
    def __init__(self, config):
        self.config = config.get("audio_spatial_probe", {})
        self.enabled = self.config.get("enabled", True)
        self.probe_duration = self.config.get("probe_seconds", 30)
        self.probe_offset = self.config.get("probe_offset_sec", 30)
        self.min_rms_diff = self.config.get("min_rms_db_diff", 3.0)
        self.min_dominance = self.config.get("min_dominance_ratio", 0.65)

    def analyze(self, video_path):
        """
        Returns:
        {
            'audio_spatial': bool,
            'dominant_side': 'left' | 'right' | 'none',
            'rms_diff_db': float,
            'confidence': float
        }
        """
        video_path = str(video_path)
        
        if not self.enabled:
            return {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}

        # 1. Check Channel Count via ffprobe
        try:
            cmd_channels = [
                'ffprobe', '-v', 'error', 
                '-select_streams', 'a:0', 
                '-show_entries', 'stream=channels', 
                '-of', 'default=noprint_wrappers=1:nokey=1',
                video_path
            ]
            result = subprocess.run(cmd_channels, capture_output=True, text=True)
            channels = int(result.stdout.strip()) if result.stdout.strip().isdigit() else 0
            
            if channels < 2:
                logger.info(f"🔉 Probe: Mono audio detected (channels={channels}).")
                return {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 1.0}
                
        except Exception as e:
            logger.warning(f"⚠️ Probe: ffprobe failed ({e}). Assuming mono.")
            return {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}

        # 2. Analyze RMS via astats
        # We skip the intro (ss) and take t seconds
        cmd_astats = [
            'ffmpeg', '-hide_banner', '-y',
            '-ss', str(self.probe_offset),
            '-i', video_path,
            '-t', str(self.probe_duration),
            '-vn',
            '-af', 'astats=metadata=1:reset=1',
            '-f', 'null', '-'
        ]
        
        logger.info(f"🔍 Probing audio spatiality (offset={self.probe_offset}s, duration={self.probe_duration}s)...")
        try:
            result = subprocess.run(cmd_astats, capture_output=True, text=True)
            # astats logs to stderr usually
            output = result.stderr if result.stderr else result.stdout
        except Exception as e:
            logger.error(f"❌ Probe: ffmpeg astats failed: {e}")
            return {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}

        # Parse RMS
        # Pattern: [Parsed_astats...] Channel: 1 RMS level dB: -25.234
        # Note: astats outputs per frame/window.
        
        rms_left = []
        rms_right = []
        
        # Regex to capture Channel X and RMS level
        # Output format varies by ffmpeg version, but typically:
        # [Parsed_astats_0 @ ...] Channel: 1 RMS level dB: -25.5
        pattern = r"Channel:\s*(\d+).*?RMS level dB:\s*([-\d\.]+)"
        
        for line in output.split('\n'):
            match = re.search(pattern, line)
            if match:
                ch = int(match.group(1))
                val = float(match.group(2))
                # Skip -inf (silence)
                if val == -float('inf'): continue
                
                if ch == 1: # 1-based in some outputs/0-based in others? 
                    # Usually Channel: 1 is the first channel (Left) in standard astats logs OR 
                    # standard is 1=Left, 2=Right? 
                    # FFmpeg astats typically uses 1-based indexing in logs for "Channel: X".
                    # Let's verify standard: Channel: 1 is usually Left.
                    rms_left.append(val)
                elif ch == 2:
                    rms_right.append(val)

        if not rms_left or not rms_right:
            logger.warning("⚠️ Probe: No valid RMS data extracted (possibly mono audio).")
            return {'audio_spatial': False, 'dominant_side': 'none', 'confidence': 0.0}

        # Align lengths
        min_len = min(len(rms_left), len(rms_right))
        rms_left = rms_left[:min_len]
        rms_right = rms_right[:min_len]
        
        # Calculate Logic
        median_l = statistics.median(rms_left)
        median_r = statistics.median(rms_right)
        
        # RMS Diff (Global)
        rms_diff = abs(median_l - median_r)
        
        # Dominance Check (per window) - How often is one side significantly louder?
        # Threshold: 1dB difference per window
        dom_l_count = sum(1 for l, r in zip(rms_left, rms_right) if l > r + 1.0)
        dom_r_count = sum(1 for l, r in zip(rms_left, rms_right) if r > l + 1.0)
        
        if min_len > 0:
            dom_ratio = max(dom_l_count, dom_r_count) / min_len
        else:
            dom_ratio = 0.0
            
        is_spatial = (rms_diff >= self.min_rms_diff) and (dom_ratio >= self.min_dominance)
        
        dominant_side = 'none'
        if is_spatial:
            if median_l > median_r: dominant_side = 'left'
            else: dominant_side = 'right'
            
        logger.info(f"📊 Probe Result: L={median_l:.1f}dB, R={median_r:.1f}dB, Diff={rms_diff:.1f}dB, DomRatio={dom_ratio:.2f}")
        
        return {
            'audio_spatial': is_spatial,
            'dominant_side': dominant_side,
            'rms_diff_db': rms_diff,
            'confidence': dom_ratio if is_spatial else 0.0
        }
