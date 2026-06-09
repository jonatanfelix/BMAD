"""
BMAD MCP Tools — Evaluation Engine
Cold Viewer Test: generate text packs and evaluate clarity via Gemini.
"""
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List

from bmad_mcp.config import JOBS_DIR

logger = logging.getLogger(__name__)


def _read_json(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_jsonl(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    items = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return items


def bmad_generate_text_pack(job_id: str) -> Dict[str, Any]:
    """
    Synthesize clip_text_pack.json from existing BMAD artifacts.
    Maps moments → candidates via timestamp overlap, then extracts pre/post context
    from transcript_segments.jsonl.
    
    No BMAD Core modifications needed.
    """
    jd = JOBS_DIR / job_id
    if not jd.exists():
        return {"error": f"Job {job_id} not found"}

    # Load artifacts
    moments_data = _read_json(jd / "moments.json")
    candidates = _read_json(jd / "candidates.json")
    segments = _read_jsonl(jd / "transcript_segments.jsonl")

    if not moments_data:
        return {"error": "moments.json not found"}

    moments = moments_data.get("moments", [])
    if not moments:
        return {"error": "No moments found"}

    # Build segment timeline for context extraction
    # segments are [{start, end, text}, ...]
    sorted_segments = sorted(segments, key=lambda s: s.get("start", 0))

    clips = []
    for i, moment in enumerate(moments):
        m_start = moment.get("start", 0)
        m_end = moment.get("end", 0)
        
        # Match to candidate via timestamp (±0.5s tolerance)
        matched_candidate = None
        topic_id = None
        candidate_id = None
        if candidates:
            for c in candidates:
                c_start = c.get("start", -999)
                if abs(c_start - m_start) < 0.5:
                    matched_candidate = c
                    topic_id = c.get("topic_id")
                    candidate_id = c.get("id")
                    break

        # Extract pre_context (1-2 segments before clip start)
        pre_segs = [s for s in sorted_segments if s.get("end", 0) <= m_start + 0.5]
        pre_context = " ".join(s.get("text", "") for s in pre_segs[-2:]) if pre_segs else ""

        # Extract post_context (1-2 segments after clip end)
        post_segs = [s for s in sorted_segments if s.get("start", 0) >= m_end - 0.5]
        post_context = " ".join(s.get("text", "") for s in post_segs[:2]) if post_segs else ""

        # Transcript: use moment text (already from candidate) or reconstruct
        transcript = moment.get("text", "")
        if not transcript and matched_candidate:
            transcript = matched_candidate.get("text", "")

        clips.append({
            "clip_no": i + 1,
            "start": m_start,
            "end": m_end,
            "candidate_id": candidate_id,
            "topic_id": topic_id,
            "pre_context": pre_context.strip(),
            "transcript": transcript.strip(),
            "post_context": post_context.strip(),
        })

    text_pack = {
        "job_id": job_id,
        "language": "id",
        "clips": clips,
    }

    # Save to job dir
    output_path = jd / "clip_text_pack.json"
    output_path.write_text(json.dumps(text_pack, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info(f"✅ Generated clip_text_pack.json for {job_id} ({len(clips)} clips)")

    return text_pack


def bmad_evaluate_clarity(
    job_id: str,
    threshold_keep: float = 0.75,
    threshold_borderline: float = 0.60,
    # New: Indonesia-audience fit gates (0.0-1.0)
    threshold_indo_fit_keep: float = 0.70,
    threshold_logic_keep: float = 0.70,
) -> Dict[str, Any]:
    """Run Cold Viewer Test via Gemini CLI.

    Evaluates two things per clip:
    - Cold-viewer self-contained clarity
    - Indonesia-awam context fit: does it make sense, is it coherent, and is it relatable for an average Indonesian viewer?

    Reads clip_text_pack.json, sends to LLM, writes clarity_report.json.
    """
    jd = JOBS_DIR / job_id
    text_pack = _read_json(jd / "clip_text_pack.json")

    if not text_pack:
        # Try to generate it first
        text_pack = bmad_generate_text_pack(job_id)
        if "error" in text_pack:
            return text_pack

    clips = text_pack.get("clips", [])
    if not clips:
        return {"error": "No clips in text pack"}

    # Build evaluation prompt
    prompt = _build_clarity_prompt(clips)

    llm_used = False
    llm_error: Optional[str] = None

    # Try Gemini CLI
    evaluated_clips = None
    try:
        # Budget check
        from bmad_mcp.db import is_gemini_budget_available, increment_gemini_calls
        if not is_gemini_budget_available():
            logger.warning("⚠️ Gemini daily budget exhausted. Using heuristic fallback.")
            raise RuntimeError("Gemini budget exceeded")

        import sys
        sys.path.insert(0, str(JOBS_DIR.parent.parent))
        from modules.gemini_cli_provider import GeminiCliProvider
        import yaml

        config_path = JOBS_DIR.parent.parent / "config" / "app_config.yaml"
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))

        provider = GeminiCliProvider(config)
        raw_response = provider.generate_content(prompt)
        llm_used = True

        # Track budget usage
        token_estimate = len(prompt) // 4 + len(str(raw_response)) // 4
        increment_gemini_calls(tokens=token_estimate)

        # Save raw response for debugging
        debug_dir = jd / "debug"
        debug_dir.mkdir(exist_ok=True)
        (debug_dir / "gemini_clarity_raw.txt").write_text(
            str(raw_response), encoding="utf-8"
        )

        # Parse JSON from response
        evaluated_clips = _parse_clarity_response(raw_response, clips)

    except Exception as e:
        llm_error = str(e)
        logger.warning(f"⚠️ Gemini clarity eval failed: {e}. Using heuristic fallback.")

    # Fallback: heuristic evaluation based on text length & context
    if not evaluated_clips:
        evaluated_clips = _heuristic_clarity(clips)

    # Normalize + apply decision policy
    for ec in evaluated_clips:
        score = float(ec.get("self_contained", 0) or 0)

        # New (optional) fields; if missing, treat as unknown.
        indo_fit = ec.get("indo_fit")
        logic = ec.get("logic_coherence")
        try:
            indo_fit = float(indo_fit) if indo_fit is not None else None
        except Exception:
            indo_fit = None
        try:
            logic = float(logic) if logic is not None else None
        except Exception:
            logic = None

        # Base clarity decision
        clarity_ok = score >= threshold_keep and not ec.get("dangling_reference")
        clarity_borderline = score >= threshold_borderline

        # Indonesia-audience gates
        indo_ok = (indo_fit is not None and indo_fit >= threshold_indo_fit_keep)
        logic_ok = (logic is not None and logic >= threshold_logic_keep)

        if clarity_ok and indo_ok and logic_ok:
            ec["decision"] = "KEEP"
        elif clarity_borderline:
            ec["decision"] = "BORDERLINE"
        else:
            ec["decision"] = "DROP"

    # Overall decision
    keep_count = sum(1 for c in evaluated_clips if c["decision"] == "KEEP")
    borderline_count = sum(1 for c in evaluated_clips if c["decision"] == "BORDERLINE")

    if keep_count >= 1:
        overall_decision = "UPLOAD"
    elif borderline_count >= 2:
        overall_decision = "RERUN"
    else:
        overall_decision = "SKIP"

    avg_score = sum(c.get("self_contained", 0) for c in evaluated_clips) / max(len(evaluated_clips), 1)

    indo_fit_vals = []
    logic_vals = []
    for c in evaluated_clips:
        try:
            if c.get("indo_fit") is not None:
                indo_fit_vals.append(float(c.get("indo_fit")))
        except Exception:
            pass
        try:
            if c.get("logic_coherence") is not None:
                logic_vals.append(float(c.get("logic_coherence")))
        except Exception:
            pass
    indo_fit_avg = sum(indo_fit_vals) / max(len(indo_fit_vals), 1) if indo_fit_vals else None
    logic_avg = sum(logic_vals) / max(len(logic_vals), 1) if logic_vals else None

    report = {
        "job_id": job_id,
        "llm": {
            "used": llm_used,
            "error": llm_error,
        },
        "policy": {
            "threshold_keep": threshold_keep,
            "threshold_borderline": threshold_borderline,
            "threshold_indo_fit_keep": threshold_indo_fit_keep,
            "threshold_logic_keep": threshold_logic_keep,
        },
        "overall": {
            "decision": overall_decision,
            "score": round(avg_score, 3),
            "indo_fit_avg": round(indo_fit_avg, 3) if indo_fit_avg is not None else None,
            "logic_avg": round(logic_avg, 3) if logic_avg is not None else None,
            "keep_count": keep_count,
            "borderline_count": borderline_count,
        },
        "clips": evaluated_clips,
    }

    # Save report
    (jd / "clarity_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    logger.info(f"✅ Clarity report for {job_id}: {overall_decision} (score={avg_score:.2f})")

    return report


def _build_clarity_prompt(clips: List[Dict]) -> str:
    """Build strict JSON-only clarity + Indonesia-fit evaluation prompt."""
    clips_text = ""
    for c in clips:
        clips_text += f"""
--- Clip {c['clip_no']} (start={c['start']:.1f}s, end={c['end']:.1f}s) ---
CONTEXT BEFORE: "{c.get('pre_context', '')}"
CLIP TRANSCRIPT: "{c.get('transcript', '')}"
CONTEXT AFTER: "{c.get('post_context', '')}"
"""

    return f"""You are evaluating short video clips for a "Cold Viewer Test" AND Indonesia-audience fit.

Target audience:
- General Indonesian viewer (awam), not a niche expert.
- They may not know insider references, jargon, or the long-form context.

Notes:
- The transcript may contain ASR errors (typos, missing punctuation). Judge the meaning as best as possible.
- If the transcript feels like random fragments, unfinished thoughts, or requires heavy assumed context, score logic_coherence/indo_fit low.

A cold viewer is someone who has NEVER seen the original long video.
For each clip, evaluate: would this clip make sense on its own as a YouTube Short, and is the spoken context coherent + relatable for Indonesian awam?

CLIPS:
{clips_text}

    For EACH clip, evaluate:
    1) self_contained (0.0-1.0): Can a cold viewer understand the clip without seeing the full video?
    2) confusing_points: List any confusing references or unexplained terms
    3) dangling_reference (true/false): Does the clip reference something never explained?
    4) needs_more_setup (true/false): Would adding 1-2 more sentences of setup help?
    5) suggested_title: A short catchy title that makes the context clear
    6) logic_coherence (0.0-1.0): Is the clip internally coherent and makes sense?
       - 0.9-1.0: clear point, consistent reasoning, easy to follow
       - 0.6-0.8: mostly coherent but some jumps/unclear parts
       - 0.0-0.5: feels like fragments, contradictions, or missing key info
    7) indo_relatability (0.0-1.0): Is this understandable/relatable for an average Indonesian viewer (awam)?
       Penalize: heavy insider context, strong foreign/local references without explanation, too much jargon, unexplained acronyms.
       Do NOT require the topic to be Indonesia-specific; it just must be easy to follow for Indonesian awam.
    8) indo_fit (0.0-1.0): Overall Indonesia-awam fit (combine self_contained + logic_coherence + indo_relatability).
    9) indo_notes: 1-4 short strings: why it is (or isn't) relatable.

    OUTPUT FORMAT (strict JSON array, nothing else):
    [
      {{
        "clip_no": 1,
        "self_contained": 0.82,
        "confusing_points": [],
        "dangling_reference": false,
        "needs_more_setup": false,
        "suggested_title": "...",
        "logic_coherence": 0.85,
        "indo_relatability": 0.78,
        "indo_fit": 0.80,
        "indo_notes": ["..."]
      }}
    ]

IMPORTANT: Output ONLY the JSON array. No markdown, no explanation."""


def _parse_clarity_response(raw: str, clips: List[Dict]) -> Optional[List[Dict]]:
    """Parse Gemini response into per-clip evaluations."""
    import re
    
    text = str(raw)
    
    def _clamp01(v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        try:
            f = float(v)
        except Exception:
            return None
        if f < 0.0:
            return 0.0
        if f > 1.0:
            return 1.0
        return f

    def _normalize_list(result: Any) -> Optional[List[Dict]]:
        if not isinstance(result, list):
            return None

        # Build a map by clip_no
        by_no: Dict[int, Dict[str, Any]] = {}
        for item in result:
            if not isinstance(item, dict):
                continue
            try:
                no = int(item.get("clip_no"))
            except Exception:
                continue
            by_no[no] = item

        normalized: List[Dict[str, Any]] = []
        for c in clips:
            no = int(c.get("clip_no"))
            src = by_no.get(no, {})

            confusing = src.get("confusing_points")
            if not isinstance(confusing, list):
                confusing = []

            indo_notes = src.get("indo_notes")
            if not isinstance(indo_notes, list):
                indo_notes = []

            entry = {
                "clip_no": no,
                "self_contained": _clamp01(src.get("self_contained")) or 0.0,
                "confusing_points": confusing,
                "dangling_reference": bool(src.get("dangling_reference")) if "dangling_reference" in src else True,
                "needs_more_setup": bool(src.get("needs_more_setup")) if "needs_more_setup" in src else True,
                "suggested_title": str(src.get("suggested_title") or ""),
                "logic_coherence": _clamp01(src.get("logic_coherence")),
                "indo_relatability": _clamp01(src.get("indo_relatability")),
                "indo_fit": _clamp01(src.get("indo_fit")),
                "indo_notes": [str(x) for x in indo_notes if str(x).strip()][:6],
            }

            if not src:
                entry["_parse_error"] = "missing_clip_entry"
            normalized.append(entry)

        return normalized

    # Try direct JSON parse
    try:
        parsed = json.loads(text)
        normalized = _normalize_list(parsed)
        if normalized is not None:
            return normalized
    except json.JSONDecodeError:
        pass

    # Regex fallback: find JSON array
    match = re.search(r'\[.*\]', text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group())
            normalized = _normalize_list(parsed)
            if normalized is not None:
                return normalized
        except json.JSONDecodeError:
            pass

    return None


def _heuristic_clarity(clips: List[Dict]) -> List[Dict]:
    """Fallback heuristic evaluation when Gemini is unavailable."""
    evaluated = []
    for c in clips:
        transcript = c.get("transcript", "")
        pre = c.get("pre_context", "")
        
        # Simple heuristic: longer transcripts with pre-context are more self-contained
        word_count = len(transcript.split())
        has_context = len(pre.split()) > 5
        
        # Score based on word richness
        if word_count > 40 and has_context:
            score = 0.80
        elif word_count > 25:
            score = 0.70
        elif word_count > 15:
            score = 0.55
        else:
            score = 0.40

        evaluated.append({
            "clip_no": c["clip_no"],
            "self_contained": score,
            "confusing_points": [],
            "dangling_reference": word_count < 10,
            "needs_more_setup": not has_context,
            "suggested_title": f"Highlight #{c['clip_no']}",
            # Conservative: cannot reliably judge Indonesia-awam fit without LLM.
            "logic_coherence": None,
            "indo_relatability": None,
            "indo_fit": None,
            "indo_notes": ["LLM unavailable; indo fit not evaluated"],
            "_method": "heuristic_fallback",
        })

    return evaluated
