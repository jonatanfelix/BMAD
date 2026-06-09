import json

with open('D:/BMAD/clips_scored.json') as f:
    clips = json.load(f)

# Print full ranked list
header = f"{'RANK':>4} | {'job_id':<25} | {'clip':>4} | {'viral':>6} | {'ret':>4} | {'hook':>5} | {'trans':>5} | {'heur':>5} | {'dur':>5} | {'verdict':<7} | {'flags':<25} | hook_text_preview"
print(header)
print('-' * len(header))

for c in clips:
    rank = c['rank']
    job_id = c['job_id']
    clip_no = c['clip_no']
    viral = c['viral_score']
    ret = c['retention_score'] or 0
    hook = c['hook_score'] or 0
    trans = c['transcript_score'] if c['transcript_score'] is not None else 'N/A'
    heur = round(c['heuristic_score'] or 0, 1)
    dur = round(c['duration'] or 0, 1)
    verdict = c['hook_verdict'] or 'N/A'
    flags = ','.join(c['flags'])
    hook_preview = (c['hook_text'] or '')[:80]
    
    trans_str = str(trans) if trans != 'N/A' else 'N/A'
    
    print(f"{rank:>4} | {job_id:<25} | {clip_no:>4} | {viral:>6.2f} | {ret:>4} | {hook:>5} | {trans_str:>5} | {heur:>5} | {dur:>5} | {verdict:<7} | {flags:<25} | {hook_preview}")
