import logging
import re
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict

from modules.selection_feedback.use_cases.evaluate_audience_fit import (
    EvaluateAudienceFitInput,
    EvaluateAudienceFitUseCase,
)

logger = logging.getLogger(__name__)


def normalize_llm_signals(raw) -> list[str]:
    """Normalize LLM signals to a stable JSON shape: list[str]."""
    if raw is None:
        return []

    out = []
    if isinstance(raw, list):
        for x in raw:
            s = str(x).strip()
            if s:
                out.append(s)
    elif isinstance(raw, dict):
        # Accept dict payloads from unpredictable LLM output and keep truthy keys.
        for k, v in raw.items():
            keep = False
            if isinstance(v, (int, float)):
                keep = float(v) > 0.0
            else:
                keep = bool(v)
            if keep:
                s = str(k).strip()
                if s:
                    out.append(s)
    else:
        s = str(raw).strip()
        if s:
            out.append(s)

    # Deduplicate while preserving order
    dedup = []
    seen = set()
    for s in out:
        if s in seen:
            continue
        seen.add(s)
        dedup.append(s)
    return dedup


def sanitize_llm_json(raw: str) -> str:
    if not raw:
        return raw
    clean = raw.strip()
    # Strip ```json ... ``` or ``` ... ```
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", clean, re.DOTALL)
    if match:
        clean = match.group(1).strip()
    else:
        # Fallback: find bare JSON object
        match = re.search(r"\{.*\}", clean, re.DOTALL)
        if match:
            clean = match.group(0).strip()
    # Fix trailing commas before } or ] (Gemini occasionally produces these)
    clean = re.sub(r",\s*([}\]])", r"\1", clean)
    return clean


def extract_hook_text(candidate: dict, max_sec: float = 8.0) -> str | None:
    words = candidate.get("words", [])

    # Condition 1: No word-level timing available
    if not words:
        fallback = (candidate.get("text", "") or "")[:150].strip()
        return fallback if fallback else None

    # Condition 2: Word-level timing available — use relative timestamps
    try:
        start_time = float(candidate.get("start", 0.0) or 0.0)
    except Exception:
        start_time = 0.0
    hook_words = []
    for w in words:
        if not isinstance(w, dict):
            continue
        try:
            relative_start = float(w.get("start", 0.0) or 0.0) - start_time
        except Exception:
            relative_start = 0.0
        if relative_start <= max_sec:
            hook_words.append(str(w.get("word", "") or ""))
        else:
            break

    result = " ".join([x for x in hook_words if x]).strip()
    return result if result else None


def load_niche_smart_v2(niche: str, niches_config: dict) -> dict | None:
    if not niche or niche == "auto":
        return None
    niche_data = niches_config.get(niche, {})
    return niche_data.get("smart_v2", None)


GENERIC_FALLBACK_STRONG = [
    "Gue hampir kehilangan 50 juta gara-gara kesalahan ini...",
    "5 tools AI yang dipakai creator besar tapi jarang dibahas",
    "Ternyata cara ini udah salah dari awal, dan gue baru tau sekarang",
    "Rahasia yang nggak pernah diajarkan di sekolah soal uang...",
    "Ini yang terjadi kalau kamu lakuin ini setiap hari selama 30 hari",
]

GENERIC_FALLBACK_WEAK = [
    "Jadi hari ini gue mau cerita soal pengalaman gue kemarin",
    "Halo guys, sebelumnya jangan lupa like dan subscribe ya",
    "Oke jadi tadi kita lagi ngomongin soal topik yang menarik",
    "Hai semua, welcome back ke channel gue hari ini...",
    "Baik, jadi melanjutkan dari yang tadi...",
]


LLM_SCORE_UNAVAILABLE_RESULT = {
    "hook_score": None,
    "verdict": "LLM_SCORE_UNAVAILABLE",
    "signals": [],
    "reason": "unavailable",
    "confidence": "none",
    "hook_text": None,
}


class _GeminiCliCaller:
    def call(
        self,
        model: str,
        system: str,
        user: str,
        temperature: float = 0.1,
        max_tokens: int = 150,
        timeout: int = 10,
    ) -> str:
        # Temperature/max_tokens are best-effort; Gemini CLI may ignore them.
        try:
            import os
            import subprocess

            cmd0 = "gemini.cmd" if os.name == "nt" else "gemini"
            run_cmd = [cmd0, "--prompt", "-"]
            if model:
                run_cmd.extend(["--model", str(model)])

            prompt = f"SYSTEM:\n{system}\n\nUSER:\n{user}\n"
            try:
                p = subprocess.run(
                    run_cmd,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=float(timeout or 10),
                )
            except FileNotFoundError:
                # Fallback: try without .cmd
                run_cmd[0] = "gemini"
                p = subprocess.run(
                    run_cmd,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=float(timeout or 10),
                )

            if int(getattr(p, "returncode", 1) or 1) != 0:
                raise RuntimeError((p.stderr or p.stdout or "gemini_cli_failed").strip())
            return (p.stdout or "").strip()
        except Exception as e:
            raise e


gemini_cli = _GeminiCliCaller()


def score_hook_with_llm(
    candidate: dict,
    clip_idx: int,
    niche: str,
    niche_smart_v2: dict | None,
    llm_config: dict,
) -> dict:
    try:
        hook_text = extract_hook_text(candidate, max_sec=8.0)
        if not hook_text:
            logger.warning(f"[LLM_SCORER] Clip {clip_idx}: no hook text, skipping LLM")
            return {**LLM_SCORE_UNAVAILABLE_RESULT, "reason": "no_hook_text"}

        # Load few-shot examples
        if niche_smart_v2 and "hook_examples_strong" in niche_smart_v2:
            strong_examples = niche_smart_v2["hook_examples_strong"]
            weak_examples = niche_smart_v2.get("hook_examples_weak", GENERIC_FALLBACK_WEAK)
        else:
            strong_examples = GENERIC_FALLBACK_STRONG
            weak_examples = GENERIC_FALLBACK_WEAK

        strong_fmt = "\n".join(f'- "{e}"' for e in strong_examples)
        weak_fmt = "\n".join(f'- "{e}"' for e in weak_examples)

        system_prompt = f"""You are a YouTube Shorts hook quality classifier \
for Indonesian-language content. Evaluate the first 8 seconds of a video \
transcript and score how effective it is as a hook for retaining viewers.

A hook is effective when it creates an immediate psychological need to keep \
watching. The viewer must feel curiosity, urgency, or fear of missing out \
within the first 3 seconds.

Scoring criteria (each 1-10):
- curiosity_gap: Creates need to know what happens next?
- emotional_pull: Urgency, surprise, fear, excitement present?
- specificity: Numbers, names, or concrete claims present?
- value_clarity: Obvious what the viewer gains by watching?

Niche context: {niche}

STRONG hook examples for this niche (score 8-10):
{strong_fmt}

WEAK hook examples for this niche (score 1-4):
{weak_fmt}

Rules:
- Score TEXT content only, not production quality
- Indonesian slang (gue, lo, nggak, nyesel, parah) is normal, not a penalty
- A hook starting mid-sentence is NOT automatically weak
- Respond ONLY with valid JSON. No markdown. No code blocks. No text outside JSON.

Response format (strict):
{{"hook_score": 7.2, "verdict": "moderate", "signals": ["curiosity_gap"], \
"reason": "max 15 words", "confidence": "high"}}

verdict mapping:
  strong: hook_score >= 7.5
  moderate: hook_score 5.0-7.4
  weak: hook_score 3.0-4.9
  reject: hook_score < 3.0"""

        user_message = f"Niche: {niche}\n\nHook text (first 8 seconds):\n{hook_text}"

        raw = gemini_cli.call(
            model=llm_config.get("model", "gemini-2.5-flash"),
            system=system_prompt,
            user=user_message,
            temperature=0.1,
            max_tokens=150,
            timeout=llm_config.get("timeout_sec", 10),
        )

        clean = sanitize_llm_json(raw)
        result = json.loads(clean)

        # Validate required keys
        if "hook_score" not in result or "verdict" not in result:
            raise ValueError(f"Missing required keys in LLM response: {result}")

        # Clamp score to valid range
        result["hook_score"] = max(1.0, min(10.0, float(result["hook_score"])))
        result["hook_text"] = hook_text
        result["signals"] = normalize_llm_signals(result.get("signals", []))
        return result

    except json.JSONDecodeError as e:
        logger.warning(f"[LLM_SCORER] Clip {clip_idx}: JSON parse failed: {e}")
        return {**LLM_SCORE_UNAVAILABLE_RESULT, "reason": "json_parse_error"}
    except Exception as e:
        logger.warning(f"[LLM_SCORER] Clip {clip_idx}: {type(e).__name__}: {str(e)[:80]}")
        return {**LLM_SCORE_UNAVAILABLE_RESULT, "reason": str(e)[:50]}


def apply_diversity_filter(
    candidates: list[dict],
    top_k: int = 15,
    max_per_segment: int = 3,
) -> list[dict]:
    """
    Ensure Top-K candidates are spread across different video segments.
    Prevents clustering where 15 clips all come from one high-energy section.

    Groups by segment_minute = int(clip_start // 60).
    Limits max_per_segment candidates per group in final selection.
    """
    segment_counts = {}
    selected = []
    overflow = []

    for c in candidates:  # already sorted by heuristic_score descending
        seg = int(c.get("start", 0.0) // 60)
        count = segment_counts.get(seg, 0)
        if count < max_per_segment:
            selected.append(c)
            segment_counts[seg] = count + 1
            if len(selected) >= top_k:
                break
        else:
            overflow.append(c)

    # If selected < top_k, fill remainder from overflow in rank order
    if len(selected) < top_k:
        remaining_slots = top_k - len(selected)
        selected.extend(overflow[:remaining_slots])

    logger.debug(
        f"[DIVERSITY_FILTER] {len(candidates)} candidates -> "
        f"{len(selected)} selected across {len(segment_counts)} segments"
    )
    return selected

class CandidateScorer:
    """
    Scoring engine for BMAD v2.
    Implements 'Quality First' logic with hard floors and soft diversity.
    """
    
    def __init__(self, config=None):
        self.config = config or {}

        # Scoring Weights (configurable)
        scoring = (self.config.get("scoring") or {}) if isinstance(self.config, dict) else {}
        weights = (scoring.get("weights") or {}) if isinstance(scoring, dict) else {}
        self.w_hook = float(weights.get("hook", 0.35) or 0.35)
        self.w_context = float(weights.get("context", 0.45) or 0.45)
        self.w_payoff = float(weights.get("payoff", 0.20) or 0.20)
        self.w_retention = float(weights.get("retention", 0.0) or 0.0)
        self.w_social_tension = float(weights.get("social_tension", 0.20) or 0.20)
        self.w_early_payoff = float(weights.get("early_payoff", 0.20) or 0.20)
        audience_fit_cfg = (scoring.get("audience_fit") or {}) if isinstance(scoring, dict) else {}
        self.audience_fit_enabled = bool(audience_fit_cfg.get("enabled", False))
        self.audience_fit_broad_bonus = float(audience_fit_cfg.get("broad_audience_bonus", 0.12) or 0.12)
        self.audience_fit_low_context_block = float(audience_fit_cfg.get("low_context_block_threshold", 0.8) or 0.8)
        self.audience_fit_inside_joke_block = float(audience_fit_cfg.get("inside_joke_block_threshold", 0.75) or 0.75)
        self.audience_fit_use_case = EvaluateAudienceFitUseCase() if self.audience_fit_enabled else None

        # Diversity Penalty (if topic already selected)
        self.diversity_penalty = float(scoring.get("diversity_penalty", 0.15) or 0.15)
        
        # Payoff Patterns
        self.payoff_patterns = {
            "solution": [r"solusinya", r"caranya", r"kuncinya", r"yang saya lakukan"],
            "conclusion": [r"kesimpulannya", r"intinya", r"pelajarannya", r"jadi"],
            "twist": [r"ternyata", r"padahal", r"tapi sebenarnya", r"salah besar"]
        }

        self.social_tension_patterns = [
            r"\bternyata\b", r"\bnggak\b", r"\bgak\b", r"\btakut\b", r"\bnangis\b",
            r"\bmarah\b", r"\bmalu\b", r"\bditolak\b", r"\bkena\b", r"\bketahuan\b",
            r"\brugi\b", r"\bawas\b", r"\bwaspada\b", r"\bbahaya\b", r"\btonjok\b",
            r"\bngamuk\b", r"\bpamit\b", r"\bpelukan\b", r"\bdiem\b", r"\bsilent\b",
        ]
        self.dialogue_markers = [
            r"\bgua\b", r"\بلو\b", r"\bkamu\b", r"\bdia\b", r"\baku\b", r"\bsiapa\b",
            r"\bkenapa\b", r"\bkok\b", r"\bmasa\b",
        ]
        self.technical_penalty_patterns = [
            r"\bbri\b", r"\bbris\b", r"\bbnga\b", r"\bbdmn\b", r"\bihsg\b", r"\broa\b",
            r"\binvestment\b", r"\bwaterfall\b", r"\brisk management\b", r"\bmodul\b",
            r"\bagreement\b", r"\bdokumen\b", r"\bpowerpoint\b",
        ]
        
    def score_candidates(self, candidates: List[Dict], job_dir=None) -> List[Dict]:
        """
        Apply floors, calculate scores, and sort candidates.
        Logs rejected candidates to rejected.json if job_dir is provided.
        """
        valid_candidates = []
        rejected_candidates = []
        
        # 1. Calculate Individual Scores & Apply Floors
        for c in candidates:
            # Metadata Checks
            c['scores'] = {}
            
            # --- Metric: Info Density ---
            density_score = self._calc_info_density(c['text'], c['duration'])
            c['scores']['density'] = density_score
            
            # [FLOOR] Reject if density is too low (boring/slow/filler)
            if density_score < 0.38: 
                rejected_candidates.append({
                    "text": c['text'],
                    "reason": f"Low Density ({density_score:.2f})",
                    "duration": c['duration']
                })
                continue
            
            # --- Metric: Context Score ---
            # Simplified: High if logic seems complete (no dangling start)
            # Since CandidateBuilder already has gatekeepers, we assume baseline is good.
            # We add bonus if it starts with strong Subject/Noun.
            context_score = self._calc_context_score(c['text'])
            c['scores']['context'] = context_score
            
            # [FLOOR] Reject if context is terrible (e.g. starts with "jadi", "dan")
            if context_score < 0.3:
                rejected_candidates.append({
                    "text": c['text'],
                    "reason": f"Poor Context/Bad Start ({context_score:.2f})",
                    "duration": c['duration']
                })
                continue
            
            # --- Metric: Hook Score ---
            hook_score = self._calc_hook_score(c['text']) 
            c['scores']['hook'] = hook_score

            # --- Metric: Retention Proxy (Text-only) ---
            try:
                from modules.retention_features import compute_retention_score

                r100, r_reasons, r_metrics = compute_retention_score(c.get('text', ''), float(c.get('duration') or 0.0), words_timing=None)
                retention_score = max(0.0, min(1.0, float(r100) / 100.0))
                c['scores']['retention'] = retention_score
                # Store compact hints for debugging/reranker
                c['scores']['retention_score'] = int(r100)
                if r_reasons:
                    c['scores']['retention_reasons'] = r_reasons
            except Exception:
                retention_score = 0.0
                c['scores']['retention'] = retention_score
            
            # --- Metric: Payoff Score ---
            payoff_score = self._calc_payoff_score(c['text'])
            c['scores']['payoff'] = payoff_score

            # --- Metric: Social Tension Score ---
            social_tension_score = self._calc_social_tension_score(c['text'])
            c['scores']['social_tension'] = social_tension_score

            # --- Metric: Early Payoff Score ---
            early_payoff_score = self._calc_early_payoff_score(c['text'])
            c['scores']['early_payoff'] = early_payoff_score

            # --- Metric: Technical Penalty ---
            technical_penalty = self._calc_technical_penalty(c['text'])
            c['scores']['technical_penalty'] = technical_penalty

            # --- Metric: Audience Fit ---
            audience_fit_bonus = 0.0
            if self.audience_fit_enabled and self.audience_fit_use_case is not None:
                niche = "auto"
                try:
                    niche = str(c.get("niche") or self.config.get("niche") or "auto").strip() or "auto"
                except Exception:
                    niche = "auto"

                audience_fit = self.audience_fit_use_case.execute(
                    EvaluateAudienceFitInput(
                        source_title=str(c.get("source_title") or ""),
                        candidate_title=str(c.get("candidate_title") or c.get("title") or ""),
                        transcript_excerpt=str(c.get("text") or ""),
                        niche=niche,
                        hook_text=str(c.get("hook_text") or c.get("llm_hook_text") or ""),
                    )
                )
                c['scores']['audience_fit_broad_audience'] = audience_fit.broad_audience_score
                c['scores']['audience_fit_low_context'] = audience_fit.low_context_risk
                c['scores']['audience_fit_inside_joke'] = audience_fit.inside_joke_risk
                c['scores']['audience_fit_humor'] = audience_fit.humor_score
                c['scores']['audience_fit_reasons'] = audience_fit.reasons

                if audience_fit.blocked(
                    low_context_threshold=self.audience_fit_low_context_block,
                    inside_joke_threshold=self.audience_fit_inside_joke_block,
                ):
                    rejected_candidates.append({
                        "text": c['text'],
                        "reason": (
                            "Audience Fit Block "
                            f"(low_context={audience_fit.low_context_risk:.2f}, "
                            f"inside_joke={audience_fit.inside_joke_risk:.2f})"
                        ),
                        "duration": c['duration'],
                        "audience_fit_reasons": audience_fit.reasons,
                    })
                    continue

                audience_fit_bonus = audience_fit.broad_audience_score * self.audience_fit_broad_bonus
                c['scores']['audience_fit_bonus'] = round(audience_fit_bonus, 3)

            # --- Blended Final Score ---
            # --- Blended Final Score (normalize weights) ---
            total_w = float(
                self.w_hook + self.w_context + self.w_payoff + self.w_retention + self.w_social_tension + self.w_early_payoff
            ) or 1.0
            final_score = ((hook_score * self.w_hook) + \
                          (context_score * self.w_context) + \
                          (payoff_score * self.w_payoff) + \
                          (retention_score * self.w_retention) + \
                          (social_tension_score * self.w_social_tension) + \
                          (early_payoff_score * self.w_early_payoff)) / total_w
            final_score = max(0.0, min(1.0, final_score - technical_penalty + audience_fit_bonus))
                          
            c['score'] = round(final_score, 3)
            valid_candidates.append(c)
            
        # 2. Apply Diversity Penalty & Sort
        # We sort by score desc initially
        valid_candidates.sort(key=lambda x: x['score'], reverse=True)
        
        final_list = []
        selected_topics = {} # topic_id -> count
        
        for c in valid_candidates:
            topic_id = c.get('topic_id', 0)
            
            # Diversity Penalty
            if topic_id in selected_topics:
                count = selected_topics[topic_id]
                penalty = count * self.diversity_penalty
                c['score'] = max(0, c['score'] - penalty)
                c['scores']['diversity_penalty'] = penalty
            else:
                c['scores']['diversity_penalty'] = 0
            
            # Update selections (if score meaningful)
            if c['score'] > 0.4:
                selected_topics[topic_id] = selected_topics.get(topic_id, 0) + 1
            
            final_list.append(c)
            
        # Re-sort after penalties
        final_list.sort(key=lambda x: x['score'], reverse=True)
        
        logger.info(f"🏆 Scored {len(final_list)} candidates (Rejected {len(rejected_candidates)} on floors)")
        
        if job_dir and rejected_candidates:
            import json, os
            try:
                with open(os.path.join(job_dir, "rejected.json"), 'w', encoding='utf-8') as f:
                    json.dump(rejected_candidates, f, indent=2, ensure_ascii=False)
            except Exception as e:
                logger.warning(f"Failed to write rejected.json: {e}")
                
        # Pass 1 output snapshot
        for c in final_list:
            try:
                c["heuristic_score"] = float(c.get("score", 0.0) or 0.0)
            except Exception:
                c["heuristic_score"] = c.get("score", 0.0)
            # Default final_score mirrors heuristic until Pass 2 overwrites it.
            c["final_score"] = c.get("heuristic_score", 0.0)

        # Two-pass LLM hook scoring (optional)
        scoring = (self.config.get("scoring") or {}) if isinstance(self.config, dict) else {}
        llm_cfg = (scoring.get("llm_hook_scorer") or {}) if isinstance(scoring, dict) else {}
        llm_enabled = bool(llm_cfg.get("enabled", False))

        if not llm_enabled:
            logger.debug("[LLM_SCORER] Disabled via config, skipping Pass 2")
            return final_list

        top_k = int(llm_cfg.get("top_k_for_llm", 15) or 15)
        llm_weight = float(llm_cfg.get("llm_weight", 0.6) or 0.6)
        heuristic_weight = float(llm_cfg.get("heuristic_weight", 0.4) or 0.4)

        # Load niche config for weight overrides and few-shot examples
        niche = "auto"
        try:
            niche = str(self.config.get("niche") or "auto").strip() or "auto"
        except Exception:
            niche = "auto"

        niche_smart_v2 = None
        if niche and niche != "auto":
            try:
                from modules.utils import load_niche_config

                niche_cfg = load_niche_config(niche)
                niches_config = {niche: niche_cfg} if isinstance(niche_cfg, dict) else {}
                niche_smart_v2 = load_niche_smart_v2(niche, niches_config)
            except Exception as e:
                logger.debug(f"[NICHE] Failed to load niche config for niche='{niche}': {e}")
                niche_smart_v2 = None

        # Apply niche metadata/overrides (best-effort)
        if niche_smart_v2:
            overrides = niche_smart_v2.get("weight_overrides", {})
            duration_target = niche_smart_v2.get("duration_target_sec")
            logger.debug(f"[NICHE] Applying overrides for niche='{niche}': {overrides}")
            for c in final_list:
                scores = (c.get("scores") or {}) if isinstance(c, dict) else {}
                c["score_pacing"] = float(scores.get("density", 0.0) or 0.0)
                c["score_retention"] = float(scores.get("retention", 0.0) or 0.0)
                c["score_closure"] = float(scores.get("payoff", 0.0) or 0.0)
                c["score_social_tension"] = float(scores.get("social_tension", 0.0) or 0.0)
                c["score_early_payoff"] = float(scores.get("early_payoff", 0.0) or 0.0)
                for weight_key, multiplier in (overrides or {}).items():
                    try:
                        existing = float(c.get(f"score_{weight_key}", 0.0) or 0.0)
                        c[f"score_{weight_key}"] = existing * float(multiplier or 1.0)
                    except Exception:
                        continue
                if duration_target:
                    c["niche_duration_target"] = duration_target
        else:
            logger.debug(f"[NICHE] niche='{niche}' not found in config, using defaults")

        # Diversity filter -> Top-K selection
        top_candidates = apply_diversity_filter(
            candidates=final_list,
            top_k=top_k,
            max_per_segment=3,
        )

        # Mark candidates that won't receive LLM scoring
        top_ids = {id(c) for c in top_candidates}
        for c in final_list:
            if id(c) not in top_ids:
                c["llm_hook_score"] = None
                c["llm_verdict"] = "SKIPPED_LOW_RANK"
                c["llm_signals"] = []
                c["llm_score_available"] = False
                c["llm_hook_text"] = None

        # Pass 2: Parallel LLM scoring for Top-K
        llm_results = {}
        max_workers = int(llm_cfg.get("max_parallel_calls", 5) or 5)
        if max_workers < 1:
            max_workers = 1

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_idx = {
                executor.submit(
                    score_hook_with_llm,
                    candidate,
                    idx,
                    niche,
                    niche_smart_v2,
                    llm_cfg,
                ): idx
                for idx, candidate in enumerate(top_candidates)
            }
            try:
                for future in as_completed(future_to_idx, timeout=30):
                    idx = future_to_idx[future]
                    try:
                        llm_results[idx] = future.result()
                    except Exception as e:
                        logger.warning(f"[LLM_SCORER] Future for clip {idx} failed: {e}")
                        llm_results[idx] = {
                            **LLM_SCORE_UNAVAILABLE_RESULT,
                            "reason": f"future_error: {str(e)[:50]}",
                        }
            except Exception as e:
                logger.warning(f"[LLM_SCORER] Pass 2 timeout/error: {e}")

        for idx in range(len(top_candidates)):
            if idx not in llm_results:
                llm_results[idx] = {**LLM_SCORE_UNAVAILABLE_RESULT, "reason": "timeout"}

        # Combine heuristic + LLM scores
        for idx, c in enumerate(top_candidates):
            llm = llm_results.get(idx, LLM_SCORE_UNAVAILABLE_RESULT)
            llm_score = llm.get("hook_score")

            if llm_score is not None:
                try:
                    c["final_score"] = (
                        float(c.get("heuristic_score", 0.0) or 0.0) * heuristic_weight
                        + float(llm_score) * llm_weight
                    )
                except Exception:
                    c["final_score"] = float(c.get("heuristic_score", 0.0) or 0.0)
                    c["flags"] = c.get("flags", []) + ["LLM_SCORE_UNAVAILABLE"]
            else:
                c["final_score"] = float(c.get("heuristic_score", 0.0) or 0.0)
                c["flags"] = c.get("flags", []) + ["LLM_SCORE_UNAVAILABLE"]

            # Write LLM metadata to candidate dict
            c["llm_hook_score"] = llm_score
            c["llm_verdict"] = llm.get("verdict")
            c["llm_signals"] = normalize_llm_signals(llm.get("signals", []))
            c["llm_reason"] = llm.get("reason")
            c["llm_confidence"] = llm.get("confidence")
            c["llm_score_available"] = llm_score is not None
            c["llm_hook_text"] = llm.get("hook_text")

        # Re-sort by final_score after combining
        final_list.sort(
            key=lambda x: x.get("final_score", x.get("heuristic_score", x.get("score", 0.0))),
            reverse=True,
        )

        # Publish final score to legacy `score` key (0-1 scale)
        for c in final_list:
            try:
                c["score"] = round(float(c.get("final_score", c.get("heuristic_score", 0.0)) or 0.0), 3)
            except Exception:
                continue

        logger.debug(
            f"[LLM_SCORER] Pass 2 complete: {len(top_candidates)} LLM-scored, "
            f"{len(final_list) - len(top_candidates)} skipped"
        )
        return final_list

    def _calc_info_density(self, text, duration):
        """
        Words per second, excluding common stop words approximation.
        """
        words = text.split()
        if duration <= 0: return 0
        
        # Simple unique checking to penalize repetition
        unique_words = set([w.lower() for w in words if len(w) > 3])
        
        # Heuristic: ~2-3 meaningful words per second is good pace
        words_per_sec = len(words) / duration
        unique_ratio = len(unique_words) / len(words) if words else 0
        
        # Normalize to 0-1
        # Example: 2.5 wps * 0.6 uniqueness ≈ 1.5 score -> cap at 1
        score = (words_per_sec * 0.4) + (unique_ratio * 0.6)
        return min(1.0, score)

    def _calc_context_score(self, text):
        """
        Rate how standalone the text feels.
        """
        score = 0.6  # starts slightly optimistic

        text = (text or "").strip()
        if not text:
            return 0

        text_lower = text.lower()
        words = text_lower.split()
        if not words:
            return 0

        # Penalty: starts with conjunction / weak reference
        bad_starts = ["dan", "tapi", "karena", "sehingga", "padahal", "terus", "jadi", "itu", "dia", "nah", "kalau", "kalo"]
        if words[0] in bad_starts:
            score -= 0.35

        # Penalty: early pronouns/demonstratives without setup
        early = " ".join(words[:6])
        if any(w in early.split() for w in ["ini", "itu", "dia", "mereka", "tadi"]):
            score -= 0.15

        # Penalty: incomplete ending
        bad_ends = ("dan", "atau", "tapi", "karena", "jadi", "yang", "kalau", "kalo")
        if words and words[-1] in bad_ends:
            score -= 0.2

        # Bonus: looks like a full thought
        if len(words) > 12:
            score += 0.1
        if re.search(r"[.?!]\s*$", text):
            score += 0.1

        return min(1.0, max(0.0, score))

    def _calc_hook_score(self, text):
        """
        Presence of specific high-engagement keywords or patterns.
        """
        score = 0.4 # Baseline
        
        text_lower = text.lower()
        keywords = ["rahasia", "ternyata", "kesalahan", "tips", "cara", "inilah", "tahukah", "gila"]
        
        if any(k in text_lower for k in keywords):
            score += 0.3
            
        if "?" in text: # Question is a hook
            score += 0.2
            
        return min(1.0, score)

    def _calc_payoff_score(self, text):
        """
        Does it have a resolution pattern?
        """
        score = 0.3 # Baseline
        text_lower = text.lower()
        
        found_pattern = False
        for category, patterns in self.payoff_patterns.items():
            if any(p in text_lower for p in patterns):
                score += 0.25
                found_pattern = True
        
        # Bonus for Stance Shift (implies story arc)
        if "padahal" in text_lower and "ternyata" in text_lower:
            score += 0.2
            
        return min(1.0, score)

    def _calc_social_tension_score(self, text):
        score = 0.25
        text_lower = (text or "").lower()
        hits = sum(1 for p in self.social_tension_patterns if re.search(p, text_lower))
        dialogue_hits = sum(1 for p in self.dialogue_markers if re.search(p, text_lower))
        if hits:
            score += min(0.45, hits * 0.08)
        if dialogue_hits >= 3:
            score += 0.15
        if any(k in text_lower for k in ["kenapa", "kok", "masa", "siapa"]):
            score += 0.1
        return min(1.0, score)

    def _calc_early_payoff_score(self, text):
        score = 0.2
        words = (text or "").split()
        if not words:
            return 0.0
        early = " ".join(words[:25]).lower()
        early_patterns = [
            "ternyata", "kenapa", "masa", "nggak", "takut", "nangis", "rugi", "bahaya",
            "awas", "ditolak", "kena", "marah", "pamit", "tonjok", "salah",
        ]
        early_hits = sum(1 for p in early_patterns if p in early)
        if early_hits:
            score += min(0.6, early_hits * 0.12)
        if "?" in early:
            score += 0.1
        return min(1.0, score)

    def _calc_technical_penalty(self, text):
        text_lower = (text or "").lower()
        hits = sum(1 for p in self.technical_penalty_patterns if re.search(p, text_lower))
        if hits < 2:
            return 0.0
        return min(0.22, 0.08 * hits)

def context_len_check(text):
    return len(text.split()) > 10
