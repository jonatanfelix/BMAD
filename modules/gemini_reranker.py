import logging
import json
import time
import os
import re
from typing import List, Dict

logger = logging.getLogger(__name__)

class GeminiReranker:
    """
    Final Editorial Judge.
    Uses Gemini LLM to rank top candidates and refine boundaries using allowed cut points.
    """
    
    def __init__(self, provider):
        self.provider = provider # Valid instance of GeminiProvider
        
    def rerank_candidates(self, candidates: List[Dict], all_chunks: List[Dict], top_n: int = 8, job_dir=None) -> List[Dict]:
        """
        Selects best N clips from candidate list.
        """
        if not candidates: return []
        
        # Take Top 20 from previous scorer
        candidates_pool = candidates[:20]
        
        # Build stable map for sanity
        candidates_map = {}
        for i, c in enumerate(candidates_pool):
            cid = f"cand_{i:03d}"
            c['id'] = cid
            candidates_map[cid] = c
            
        # Prepare Allowed Cut Points (Anti-Hallucination)
        allowed_cuts = []
        for c in all_chunks:
            allowed_cuts.append(round(c['start'], 2))
            allowed_cuts.append(round(c['end'], 2))
        allowed_cuts = sorted(list(set(allowed_cuts)))
        
        # Build Prompt
        prompt = self._build_prompt(candidates_pool, allowed_cuts, top_n)
        
        # Call LLM
        logger.info(f"🤖 sending {len(candidates_pool)} candidates to Gemini Reranker...")
        
        max_retries = 1
        for attempt in range(max_retries + 1):
            try:
                # We assume provider.generate_text returns string response
                response_text = self.provider.generate_content(prompt)
                
                # Save raw response for debugging
                if job_dir:
                    try:
                        with open(os.path.join(job_dir, "gemini_raw.txt"), "w", encoding="utf-8") as f:
                            f.write(response_text)
                    except Exception as e:
                        logger.warning(f"Could not write gemini_raw.txt: {e}")
                
                final_clips = self._parse_response(response_text, allowed_cuts, top_n)
                
                if final_clips:
                    # Enrich with original candidate data (text, score) using original_id
                    for clip in final_clips:
                        oid = str(clip.get('original_id', ''))
                        if oid in candidates_map:
                            source = candidates_map[oid]
                            clip['text'] = source.get('text', '')
                            clip['score'] = source.get('score', 0)
                            clip['scores'] = source.get('scores', {})
                            clip['llm_hook_text'] = source.get('llm_hook_text')
                            clip['llm_hook_score'] = source.get('llm_hook_score')
                            clip['llm_verdict'] = source.get('llm_verdict')
                            clip['llm_signals'] = source.get('llm_signals', [])
                        else:
                            logger.warning(f"⚠️ original_id {oid} not found in map, cannot enrich clip")
                            
                    logger.info(f"✅ Gemini selected {len(final_clips)} final clips")
                    return final_clips
                else:
                    logger.warning(f"⚠️ Gemini returned 0 valid clips on attempt {attempt+1}.")
                    
            except Exception as e:
                 logger.error(f"❌ Gemini Reranker Try {attempt+1} Failed: {e}")
        
        logger.error(f"❌ Gemini Reranker completely failed after {max_retries} retries. Fallback to heuristic.")
        # Fallback: Just return top N from heuristic scorer
        return candidates[:top_n]
        
    def _build_prompt(self, candidates, allowed_cuts, top_n):
        c_list = ""
        for c in candidates:
            c_list += f"""
ID: {c['id']}
Text: "{c['text']}"
Original Start: {c.get('start', 0):.2f}
Original End: {c.get('end', 0):.2f}
Scores: {json.dumps(c.get('scores', {}))}
---
"""
        
        # Compress allowed cuts for prompt context (it can be long, but Gemini 2.5 Flash handles 1M tokens)
        # Just showing a subset or note? No, send all. "Allowed Cut Points: [0.0, 5.2, ...]"
        # If chunks are many (1 hour video = ~300 chunks = ~600 points), it's fine.
        cuts_str = str(allowed_cuts)
        
        return f"""
ROLE: You are an Expert Video Editor for Viral Shorts (TikTok/Reels/YouTube Shorts).

Your PRIMARY job is to create clips that feel SELF-CONTAINED and COMPLETE — a viewer who
only sees this 45-85 second clip should understand the full point without watching the
original long video.

TASK: Select exactly {top_n} best clips from the candidates provided.

CRITERIA (in priority order):

1. 🔑 NARRATIVE COMPLETENESS (MANDATORY):
   - Each clip MUST feel like a complete, self-contained thought/story
   - Start MUST be at a natural beginning (new topic introduced, fresh idea)
   - End MUST land on a concluded point (not mid-sentence, not trailing off)
   - The last sentence MUST feel final — no "dan...", "jadi...", "karena..." hanging
   - Imagine: someone scrolls TikTok, watches ONLY this clip — do they get the full point?

2. 🎯 HIGH VIRAL POTENTIAL:
   - Strong hook in first 3-5 seconds
   - Valuable/entertaining content throughout
   - Clear payoff or takeaway at the end

3. 📏 DURATION TARGET:
   - Ideal: 45-85 seconds total
   - Minimum: 30 seconds (but ONLY if the narrative is truly complete)
   - Maximum: 90 seconds (trim if exceeding — find the natural ending point before 90s)
   - Prefer longer, complete clips over shorter, truncated ones

4. 🎨 DIVERSITY:
   - Different topics/angles across selected clips
   - Avoid picking two clips that cover the same subject

CONSTRAINT: You may adjust Start/End times, but MUST choose timestamps from the ALLOWED CUT POINTS list. Do NOT invent timestamps.

Candidates:
{c_list}

Allowed Cut Points (Valid Timestamps):
{cuts_str}

OUTPUT FORMAT (JSON Array):
[
  {{
    "original_id": "<string_id_from_input>",
    "final_start": <float from allowed list>,
    "final_end": <float from allowed list>,
    "rank": <1-{top_n}>,
    "narrative_complete": <true|false>,
    "reason": "<why this clip works as standalone (max 15 words)>"
  }}
]

Respond ONLY with raw JSON. No markdown, no code blocks, no text outside JSON.
"""

    def _parse_response(self, text, allowed_cuts, top_n):
        try:
            # Clean markdown code blocks
            clean_text = text.replace("```json", "").replace("```", "").strip()
            
            # Robust JSON extraction via regex (find array)
            match = re.search(r'\[.*\]', clean_text, re.DOTALL)
            if match:
                clean_text = match.group(0)
            
            # DEBUG: Print raw LLM response
            logger.info(f"raw_gemini_json_output: {clean_text}")
            
            data = json.loads(clean_text)
            
            valid_clips = []
            for item in data:
                # Validator 1: ID Validity
                # (Logic requires mapping back to original candidates list if needed, 
                # but here we just need start/end/text)
                
                # Validator 2: Timestamp Constraints
                s = float(item.get('final_start', 0.0))
                e = float(item.get('final_end', 0.0))
                
                # Check existance in allowed list (with small tolerance for float equality)
                s_valid = any(abs(s - ac) < 0.1 for ac in allowed_cuts)
                e_valid = any(abs(e - ac) < 0.1 for ac in allowed_cuts)
                
                if s < e and s_valid and e_valid:
                    valid_clips.append(item)
                else:
                    logger.warning(f"⚠️ Reject hallucinated timestamp: {s}-{e}")
             
            return valid_clips
            
        except json.JSONDecodeError as e:
            logger.error(f"JSON Decode Error parsing Gemini response: {e}\nRaw output was: {text}")
            return None
        except Exception as e:
            logger.error(f"Error parsing Gemini response: {e}")
            return None
