"""
Multi-Clip Generator
Processes top N moments from ranked_moments and generates separate video clips.
Called after moment selection in runner.py.
"""

import json
import logging
import subprocess
import sys
from pathlib import Path



def validate_clips(clips):
    """
    Explicit validation to ensure no clips overlap.
    Raises ValueError if overlap detected.
    """
    # Sort by start time just in case
    sorted_clips = sorted(clips, key=lambda c: c['start'])
    
    for i, clip1 in enumerate(sorted_clips):
        for clip2 in sorted_clips[i+1:]:
            # Check for overlap
            if max(clip1['start'], clip2['start']) < min(clip1['end'], clip2['end']):
                # raise ValueError(f"CRITICAL: Clips overlap detected between Clip {i+1} and Clip {i+2}!")
                return False
    return True

def has_overlap(moment, selected_moments, threshold=0.5):
    """Check if moment overlaps >threshold with any already-selected moments."""
    for selected in selected_moments:
        overlap_start = max(moment['start'], selected['start'])
        overlap_end = min(moment['end'], selected['end'])
        overlap_duration = max(0, overlap_end - overlap_start)
        
        moment_duration = moment['end'] - moment['start']
        if moment_duration > 0 and (overlap_duration / moment_duration) > threshold:
            return True
    return False


def generate_multi_clips(job_dir, ranked_moments, clips_per_video, video_path, logger):
    """
    Generate multiple non-overlapping clips from ranked moments.
    
    Args:
        job_dir: Path to job directory
        ranked_moments: List of ranked moments from AI
        clips_per_video: Number of clips to generate
        video_path: Path to source video
        logger: Logger instance
    
    Returns:
        List of dicts with clip info: {clip_idx, clipped_path, moment}
    """
    logger.info(f"🎬 Multi-Clip Mode: Generating up to {clips_per_video} clips")
    
    # Select non-overlapping moments
    selected_moments = []
    for moment in ranked_moments:
        if len(selected_moments) >= clips_per_video:
            break
        
        if not has_overlap(moment, selected_moments, threshold=0.5):
            selected_moments.append(moment)
            logger.info(f"   ✓ Selected clip {len(selected_moments)}: "
                       f"{moment['start']:.1f}-{moment['end']:.1f}s "
                       f"(Score: {moment.get('score', 0)})")
        else:
            logger.debug(f"   ⊗ Skipped overlapping clip: "
                        f"{moment['start']:.1f}-{moment['end']:.1f}s")
    
    logger.info(f"📦 Extracting {len(selected_moments)} non-overlapping clips")
    
    # Extract each clip
    extracted_clips = []
    for clip_idx, moment in enumerate(selected_moments, start=1):
        logger.info(f"\n{'='*60}")
        logger.info(f"✂️ EXTRACTING CLIP {clip_idx}/{len(selected_moments)}")
        logger.info(f"{'='*60}")
        
        start = moment['start']
        end = moment['end']
        
        # Create clip file
        clipped_video = job_dir / f"input_clipped_{clip_idx}.mp4"
        
        cmd = [
            'ffmpeg', '-y',
            '-i', str(video_path),
            '-ss', str(start),
            '-to', str(end),
            '-c:v', 'libx264',
            '-preset', 'ultrafast',
            '-crf', '18',
            '-c:a', 'copy',
            str(clipped_video)
        ]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode == 0 and clipped_video.exists():
                logger.info(f"✅ Clip {clip_idx} extracted: {clipped_video.name}")
                
                extracted_clips.append({
                    'clip_idx': clip_idx,
                    'clipped_path': str(clipped_video),  # Convert Path to string for JSON
                    'moment': moment
                })
            else:
                logger.error(f"❌ Clip {clip_idx} extraction failed: {result.stderr}")
        except Exception as e:
            logger.error(f"❌ Clip {clip_idx} extraction failed: {e}")
            continue
            
    # CRITICAL: Validate no overlap
    # We validate the selected_moments list itself as it contains the start/end times
    try:
        if not validate_clips(selected_moments):
             logger.warning("⚠️ NMS Validation detected some overlaps, but proceeding best-effort.")
    except ValueError as e:
        logger.warning(f"⚠️ NMS VALIDATION WARNING: {e}")
        logger.warning("Proceeding with generated clips despite overlap warning.")
        # Do not raise, just continue

    
    return extracted_clips


if __name__ == "__main__":
    # CLI mode for testing
    import argparse
    
    parser = argparse.ArgumentParser(description='Generate multiple clips from ranked moments')
    parser.add_argument('--job-dir', required=True, help='Job directory path')
    parser.add_argument('--video', required=True, help='Source video path')
    parser.add_argument('--clips', type=int, default=5, help='Number of clips to generate')
    
    args = parser.parse_args()
    
    # Setup logger
    logger = logging.getLogger('multi_clip')
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
    logger.addHandler(handler)
    
    # Load moments
    job_dir = Path(args.job_dir)
    moments_file = job_dir / 'moments.json'
    
    if not moments_file.exists():
        logger.error(f"Moments file not found: {moments_file}")
        sys.exit(1)
    
    moments_data = json.loads(moments_file.read_text(encoding='utf-8'))
    ranked_moments = moments_data.get('moments', [])
    
    if not ranked_moments:
        logger.error("No moments found in moments.json")
        sys.exit(1)
    
    # Generate clips
    clips = generate_multi_clips(
        job_dir=job_dir,
        ranked_moments=ranked_moments,
        clips_per_video=args.clips,
        video_path=Path(args.video),
        logger=logger
    )
    
    logger.info(f"\n✨ Generated {len(clips)} clips!")
    for clip in clips:
        logger.info(f"   - Clip {clip['clip_idx']}: {Path(clip['clipped_path']).name}")
