# Code Review Agent

You are reviewing code changes for production readiness.

**Your task:**
1. Review what was implemented (below)
2. Compare against requirements/plan
3. Check code quality, architecture, testing
4. Categorize issues by severity
5. Assess production readiness

## What Was Implemented

Added lightweight REST endpoints for OpenClaw autopilot polling and improved pending-clip payload so the agent can judge topic context (pre/post context) without pulling huge `/api/status` payloads.

Changes to review:
- `ui/app.py`
  - `GET /api/status_compact` (small stable shape, supports `pending_limit`, `queue_limit`)
  - `GET /api/history_compact` (returns just recent `urls` for dedupe)
  - `GET /api/v1/jobs/<job_id>/clips/pending` now returns `pre_context` + `post_context` when `clip_text_pack.json` exists
- Tests (TDD-style)
  - `tests/test_rest_compact_endpoints.py`
  - `tests/test_pending_clips_context_pack.py`

## Requirements/Plan

- Reduce token usage / payload size for frequent polling by OpenClaw; avoid relying on `/api/status?compact=1` query behavior.
- Provide clip context fields (`pre_context`, `post_context`) to improve "konteks topik" evaluation for Indonesian lay audience.
- Keep responses deterministic and small.

## Git Range to Review

**Base:** a1b7da2c76bad6b5f91d845b851fc2e25ced5826
**Head:** 5a805aa55c160375d3e4108eab4f2122a6fcc7c2

Note: the code under review is currently UNCOMMITTED working-tree changes (not represented by the SHA range). Please review based on the code excerpts below.

## Code Excerpts

### `GET /api/status_compact` (`ui/app.py`)

```py
@app.route('/api/status_compact')
def get_status_compact():
    try:
        pending_limit = int(request.args.get('pending_limit') or 0)
    except Exception:
        pending_limit = 0
    try:
        queue_limit = int(request.args.get('queue_limit') or 0)
    except Exception:
        queue_limit = 0

    if pending_limit < 0:
        pending_limit = 0
    if queue_limit < 0:
        queue_limit = 0
    if pending_limit > 500:
        pending_limit = 500
    if queue_limit > 500:
        queue_limit = 500

    queue_data = []
    try:
        if QUEUE_FILE.exists():
            for line in QUEUE_FILE.read_text(encoding='utf-8').splitlines():
                s = line.strip()
                if not s or s.startswith('#'):
                    continue
                url = s.split('#', 1)[0].strip()
                if url:
                    queue_data.append({'url': url})
    except Exception:
        queue_data = []

    if queue_limit and queue_limit > 0:
        queue_data = queue_data[-queue_limit:]

    pending = []
    try:
        if JOBS_DIR.exists():
            for job_dir in JOBS_DIR.iterdir():
                if not job_dir.is_dir():
                    continue
                state_file = job_dir / 'state.json'
                if not state_file.exists():
                    continue
                try:
                    state = json.loads(state_file.read_text(encoding='utf-8'))
                except Exception:
                    continue
                if state.get('stages', {}).get('APPROVAL', {}).get('status') == 'WAITING':
                    pending.append({'job_id': job_dir.name, 'status': 'WAITING_APPROVAL'})
    except Exception:
        pending = []

    if pending_limit and pending_limit > 0:
        pending = pending[:pending_limit]

    return jsonify({
        'pending': pending,
        'queue': queue_data,
        'running_count': int(len(active_jobs)),
    })
```

### `GET /api/history_compact` (`ui/app.py`)

```py
@app.route('/api/history_compact')
def get_history_compact():
    try:
        limit = int(request.args.get('limit') or 200)
    except Exception:
        limit = 200
    if limit < 1:
        limit = 1
    if limit > 1000:
        limit = 1000

    urls = []
    for h in load_history(limit=limit):
        if isinstance(h, dict) and h.get('url'):
            urls.append(h.get('url'))

    return jsonify({'urls': urls})
```

### Pending clips include context (`ui/app.py`)

```py
pack_by_no = {}
try:
    pack_path = job_dir / "clip_text_pack.json"
    if pack_path.exists():
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
        for c in (pack.get("clips") or []):
            try:
                no = int(c.get("clip_no"))
            except Exception:
                continue
            pack_by_no[no] = c
except Exception:
    pack_by_no = {}

...

out_clip = {
    "clip_idx": idx,
    "path": str(Path(path_val).name) if path_val else None,
    "transcript": transcript or "No transcript found",
    "pre_context": None,
    "post_context": None,
}

...
if idx_int is not None and idx_int in pack_by_no:
    c = pack_by_no[idx_int]
    out_clip["pre_context"] = (c.get("pre_context") or "").strip() or None
    out_clip["post_context"] = (c.get("post_context") or "").strip() or None
```

### Tests

`tests/test_rest_compact_endpoints.py` asserts:
- `GET /api/status_compact` shapes + respects limits
- `GET /api/history_compact` returns only URLs

`tests/test_pending_clips_context_pack.py` asserts:
- `GET /api/v1/jobs/<job_id>/clips/pending` includes `pre_context` + `post_context` when `clip_text_pack.json` exists

## Review Checklist

**Code Quality:**
- Proper error handling?
- Edge cases for missing/invalid files handled?

**Architecture:**
- Endpoints stable, minimal payloads?
- Does not accidentally shadow existing routes?

**Testing:**
- Tests cover the important behavior and shapes?

**Security/Prod:**
- Any security concerns with exposing local job data or file reads?

## Output Format

### Strengths

### Issues

#### Critical (Must Fix)

#### Important (Should Fix)

#### Minor (Nice to Have)

### Recommendations

### Assessment

**Ready to merge?** [Yes/No/With fixes]

**Reasoning:** ...
