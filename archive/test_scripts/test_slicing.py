import json
from pathlib import Path

def test_slicing():
    # Mock clip data (Clip 1 from moments.json)
    clip_start = 30.0
    clip_end = 60.0
    
    # Load full transcript
    full_trans_path = Path(r"c:\Users\jonatan\Downloads\autoclip.up\BMAD\BMAD\runtime\jobs\job_1769870918\transcript_full.json")
    if not full_trans_path.exists():
        print("❌ transcript_full.json not found")
        return

    full_data = json.loads(full_trans_path.read_text(encoding='utf-8'))
    segments_source = full_data.get('segments', [])
    print(f"Loaded {len(segments_source)} segments from full transcript.")

    clip_segments = []
    
    for i, seg in enumerate(segments_source):
        seg_start = seg.get('start', 0)
        seg_end = seg.get('end', seg_start + seg.get('duration', 0))
        
        # Logic from runner.py
        if seg_end > clip_start and seg_start < clip_end:
            print(f"Match Segment {i}: {seg_start} - {seg_end}")
            new_seg = seg.copy()
            new_seg['start'] = max(0, seg_start - clip_start)
            new_seg['end'] = min(clip_end - clip_start, seg_end - clip_start)
            
            # Word adjustment logic
            if 'words' in new_seg:
                new_words = []
                for w in new_seg['words']:
                    w_start = float(w.get('start', 0))
                    w_end = float(w.get('end', 0))
                    
                    if w_end > clip_start and w_start < clip_end:
                        new_w = w.copy()
                        new_w['start'] = max(0, w_start - clip_start)
                        new_w['end'] = min(clip_end - clip_start, w_end - clip_start)
                        new_words.append(new_w)
                new_seg['words'] = new_words
            
            if new_seg['end'] - new_seg['start'] > 0.1:
                clip_segments.append(new_seg)

    print(f"Result: {len(clip_segments)} segments in clip.")
    if len(clip_segments) > 0:
        print("Sample Segment 0:", json.dumps(clip_segments[0], indent=2))
        if 'words' in clip_segments[0]:
            print(f"Words in Seg 0: {len(clip_segments[0]['words'])}")
            if len(clip_segments[0]['words']) > 0:
                print("Sample Word 0:", clip_segments[0]['words'][0])
    
    # Save output for inspection
    output_path = Path("test_transcript_sliced.json")
    output_path.write_text(json.dumps({"segments": clip_segments}, indent=2), encoding='utf-8')
    print(f"Saved to {output_path}")

if __name__ == "__main__":
    test_slicing()
