import json
import logging
from pathlib import Path
import math
import re

logger = logging.getLogger(__name__)

# Indonesian stopword list for density scoring (presentation-layer signal only).
# Purpose: "kata bermakna" should not be inflated by common function words.
ID_STOPWORDS = {
    "yang", "di", "ke", "dari", "dan", "atau", "juga", "untuk", "dengan", "pada",
    "ini", "itu", "karena", "jadi", "kalau", "kalo", "bahwa", "adalah", "sebagai", "dalam",
    "oleh", "sudah", "udah", "telah", "akan", "bisa", "dapat", "harus", "agar", "supaya",
    "lebih", "kurang", "sangat", "cukup", "masih", "lagi", "saja", "aja", "nih", "nya",
    "si", "para", "mereka", "kami", "kita", "aku", "saya", "gue", "gua", "lo", "lu",
    "kamu", "anda", "dia", "ia", "beliau", "itu", "ini", "sebuah", "suatu", "para",
    "the", "a", "an", "of", "to", "in", "on", "for", "is", "are", "was", "were",
}

# Filler words/phrases often indicate weak hook phrasing.
ID_FILLERS = {
    "eh", "ehm", "emm", "anu", "apa", "gitu", "kayak", "kaya", "kayaknya", "ibaratnya",
    "sebenernya", "sebenarnya", "pokoknya", "intinya", "misalnya", "nggak", "gak", "ga",
    "deh", "dong", "lah", "tuh", "kan", "sih", "oke", "ok", "jadi", "nah", "hmm",
}

HOOK_CUE_WORDS = {
    "rahasia", "ternyata", "kenapa", "gimana", "gimana", "fakta", "kesalahan", "cara", "tips",
    "bongkar", "bukti", "jangan", "hati", "risiko", "peluang", "trik", "glitch", "exploit",
}

_TOKEN_RE = re.compile(r"[^a-z0-9]+", flags=re.IGNORECASE)

# BGR Palettes
PALETTES = {
    "rainbow": [
        "&H0000FF", # Red
        "&H0080FF", # Orange
        "&H00FFFF", # Yellow
        "&H00FF00", # Green
        "&HFFFF00", # Cyan
        "&HFF0000", # Blue
        "&HFF00FF"  # Magenta
    ],
    "pastel": [
        "&HC1B6FF", "&HE6E6B3", "&HD1FFC2", "&HD9FAFF"
    ],
    "neon": [
        "&H00FF33", "&HFF00FF", "&HFF3300"
    ]
}

class SubtitleGenerator:
    def __init__(self, config):
        """
        Initialize with full config object.
        Expects config['settings']['subtitle_generation'] or falls back to defaults.
        """
        # Handle both flat config or nested settings
        self.sub_config = config.get('settings', {}).get('subtitle_generation', {})
        if not self.sub_config:
             self.sub_config = config.get('subtitle_generation', {}) # Fallback
             
        self.enabled = self.sub_config.get('enabled', True)
        self.words_per_phrase = self.sub_config.get('words_per_phrase', 4)
        self.min_phrase_len = self.sub_config.get('min_phrase_duration', 0.3)
        self.max_phrase_len = self.sub_config.get('max_phrase_duration', 2.0)
        
        # Rendering settings
        self.render_opts = self.sub_config.get('rendering', {})
        self.style = self.render_opts.get('style', 'simple')
        
        # Colorful settings
        self.palette_name = self.render_opts.get('colorful', {}).get('palette', 'rainbow')
        self.palette = PALETTES.get(self.palette_name, PALETTES['rainbow'])
        
        # Karaoke settings
        self.highlight_color = self.render_opts.get('karaoke', {}).get('highlight_color', '&H00FFFF00')

    def generate(self, transcript_path, output_path, hook_text_hint=None, return_meta=False):
        """Main generation entry point."""
        if not self.enabled:
            logger.info("🚫 Subtitle generation disabled.")
            if return_meta:
                return {
                    "success": False,
                    "output_path": str(output_path),
                    "hook_overlay_meta": None,
                    "hook_overlay_text": None,
                    "reason": "subtitle_generation_disabled",
                }
            return False

        path = Path(transcript_path)
        if not path.exists():
            logger.error(f"❌ Transcript missing: {path}")
            if return_meta:
                return {
                    "success": False,
                    "output_path": str(output_path),
                    "hook_overlay_meta": None,
                    "hook_overlay_text": None,
                    "reason": "transcript_missing",
                }
            return False

        try:
            # 1. Load & Parse
            words = self._load_transcript(path)
            if not words:
                logger.warning("⚠️ No words found in transcript.")
                if return_meta:
                    return {
                        "success": False,
                        "output_path": str(output_path),
                        "hook_overlay_meta": None,
                        "hook_overlay_text": None,
                        "reason": "no_words",
                    }
                return False
                
            # 2. Group Words
            phrases = self._group_words_into_phrases(words)
            
            # 2.1 Enforce Non-Overlapping
            phrases = self._enforce_non_overlapping_phrases(phrases)
            
            # 3. Generate ASS (optional hook overlay)
            hook_text = None
            hook_meta = None
            try:
                hook_cfg = (self.render_opts.get('hook_overlay') or {})
                if hook_cfg.get('enabled', False):
                    hook_text, hook_meta = self._build_hook_overlay(words, hook_cfg, hook_text_hint=hook_text_hint)
            except Exception:
                hook_text = None
                hook_meta = None

            if hook_meta and hook_meta.get("hook_text"):
                logger.debug(
                    "[SUB_HOOK] source=%s phrase=(%.2f-%.2f) display=(%.2f-%.2f) score=%.3f text='%s'",
                    str(hook_meta.get("source") or "unknown"),
                    float(hook_meta.get("hook_phrase_start", 0.0) or 0.0),
                    float(hook_meta.get("hook_phrase_end", 0.0) or 0.0),
                    float(hook_meta.get("overlay_display_start", 0.0) or 0.0),
                    float(hook_meta.get("overlay_display_end", 0.0) or 0.0),
                    float(hook_meta.get("hook_density_score", 0.0) or 0.0),
                    str(hook_meta.get("hook_text") or ""),
                )

            ass_content = self._generate_ass_content(phrases, hook_text=hook_text, hook_meta=hook_meta)
            
            # 4. Write File
            Path(output_path).write_text(ass_content, encoding='utf-8')
            logger.info(f"📝 Generated Subtitles ({self.style}): {output_path} ({len(phrases)} phrases)")
            if return_meta:
                return {
                    "success": True,
                    "output_path": str(output_path),
                    "hook_overlay_meta": hook_meta,
                    "hook_overlay_text": hook_text,
                    "phrases_count": len(phrases),
                }
            return True
            
        except Exception as e:
            logger.error(f"❌ ASS Generation failed: {e}")
            # Fallback to SRT
            srt_path = str(output_path).replace('.ass', '.srt')
            self._generate_srt_fallback(phrases if 'phrases' in locals() else [], srt_path)
            if return_meta:
                return {
                    "success": False,
                    "output_path": str(output_path),
                    "hook_overlay_meta": None,
                    "hook_overlay_text": None,
                    "reason": str(e),
                }
            return False

    def _load_transcript(self, path):
        """Flatten transcript into single list of words with offset correction."""
        data = json.loads(path.read_text(encoding='utf-8'))
        all_words = []
        
        # Global offset to fix perceptual latency (Whisper is often ~100-200ms late)
        # Fast speech requires subtitles to appear slightly BEFORE audio.
        # User reported "Still Late" -> Aggressive -0.4s offset.
        GLOBAL_OFFSET = -0.4 
        
        for segment in data.get('segments', []):
            # Adaptive Fast Speech Compensation
            # Calculate density: chars per second
            seg_start = segment.get('start', 0)
            seg_end = segment.get('end', 0)
            text_len = len(segment.get('text', ''))
            duration = seg_end - seg_start
            
            density_offset = 0.0
            if duration > 0:
                cps = text_len / duration
                if cps > 20: # Fast speech (ngomong ceper)
                    density_offset = -0.15 # Extra lead time for fast speech
            
            for w in segment.get('words', []):
                # Apply Global + Adaptive Offset
                start = max(0.0, float(w['start']) + GLOBAL_OFFSET + density_offset)
                end = max(0.0, float(w['end']) + GLOBAL_OFFSET + density_offset)
                
                # Ensure validation
                if end <= start: end = start + 0.1
                
                all_words.append({
                    'word': w['word'].strip(),
                    'start': start,
                    'end': end
                })
        return all_words

    def _group_words_into_phrases(self, words):
        """Group consecutive words into phrases based on length/duration."""
        phrases = []
        current_phrase = []
        
        for word in words:
            current_phrase.append(word)
            
            # Check conditions to break phrase
            
            # 1. Punctuation break
            if word['word'].endswith(('.', '?', '!', ',')):
                phrases.append(self._finalize_phrase(current_phrase))
                current_phrase = []
                continue
                
            # 2. Max words reached
            if len(current_phrase) >= self.words_per_phrase:
                phrases.append(self._finalize_phrase(current_phrase))
                current_phrase = []
                continue
               
        # Flush remainder
        if current_phrase:
            phrases.append(self._finalize_phrase(current_phrase))
            
        return phrases

    def _finalize_phrase(self, words):
        """Calculate start/end of phrase from component words."""
        if not words: return None
        return {
            'text': " ".join(w['word'] for w in words),
            'start': words[0]['start'],
            'end': words[-1]['end'],
            'words': words # Keep detailed words for karaoke
        }

    def _enforce_non_overlapping_phrases(self, phrases):
        """
        Ensure phrases do not overlap and gaps are closed.
        Strategy: 
        1. MAGNET (Snap-Back): If gap is small, pull Start BACK to Previous End.
        2. TRIM (Start-Priority): If Overlap, Trim Previous End.
        """
        if not phrases: return []
        
        cleaned = []
        
        # 1. First Pass: Internal Sanitization (Ensure Words are Monotonic)
        for p in phrases:
            if 'words' in p and p['words']:
                current_cursor = p['start']
                for w in p['words']:
                    if w['start'] < current_cursor:
                        w['start'] = current_cursor
                    if w['end'] <= w['start']:
                        w['end'] = w['start'] + 0.05
                    current_cursor = w['end']
                
                p['end'] = max(p['end'], current_cursor)
            cleaned.append(p)
            
        # 2. Second Pass: Inter-Phrase Alignments
        MAGNET_THRESHOLD = 0.5 # Seconds. If gap is smaller than this, close it.
        
        for i in range(1, len(cleaned)):
            prev = cleaned[i-1]
            curr = cleaned[i]
            
            gap = curr['start'] - prev['end']
            
            # Case A: Overlap (Trim Previous - Start Priority)
            if gap < 0:
                overlap_dur = abs(gap)
                prev['end'] = curr['start']
                
                # Sanity Guardian
                min_duration = 0.2
                if prev['end'] - prev['start'] < min_duration:
                    prev['end'] = prev['start'] + min_duration
                    curr['start'] = prev['end'] # Push current if prev crushed
            
            # Case B: Small Gap (Magnet / Snap-Back)
            # This helps catch the "attack" of the first word if Whisper was slightly late 
            # but still physically separate.
            elif 0 < gap < MAGNET_THRESHOLD:
                # Pull current BACK to meet previous
                # logger.debug(f"Magnet: Snapping '{curr['text']}' start back {gap:.2f}s")
                original_start = curr['start']
                curr['start'] = prev['end']
                
                # We must also shift the FIRST word of the current phrase back?
                # Ideally, we stretch the first word or shift all words?
                # Better to shift ALL words back by the snap amount to maintain relative cadence
                shift_back = original_start - curr['start']
                
                if 'words' in curr:
                    for w in curr['words']:
                        w['start'] -= shift_back
                        w['end'] -= shift_back
            
            # 3. Final Squeeze Check for Previous (if modified)
            if 'words' in prev:
                for w in prev['words']:
                    if w['start'] >= prev['end']:
                         w['start'] = max(prev['start'], prev['end'] - 0.1)
                         w['end'] = prev['end']
                    elif w['end'] > prev['end']:
                         w['end'] = prev['end']
                             
        return cleaned

    def _format_time(self, seconds):       
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        cs = int((seconds * 100) % 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    def _ass_escape_text(self, text: str) -> str:
        # ASS control characters: { } and backslash
        t = (text or "").replace("\\", "")
        t = t.replace("{", "(").replace("}", ")")
        t = " ".join(t.split())
        return t

    def _normalize_token(self, token: str) -> str:
        t = (token or "").strip().lower()
        t = _TOKEN_RE.sub("", t)
        return t

    def _is_meaningful_token(self, token: str) -> bool:
        # Treat numbers and alphanumeric claims as meaningful signal.
        if any(ch.isdigit() for ch in token):
            return True
        if len(token) <= 1:
            return False
        return token not in ID_STOPWORDS

    def _score_phrase_density(self, tokens, duration_sec: float, filler_penalty: float = 0.3):
        if not tokens or duration_sec <= 0:
            return 0.0, {
                "meaningful_per_sec": 0.0,
                "filler_ratio": 0.0,
                "stopword_ratio": 1.0,
            }

        norm = [self._normalize_token(t) for t in tokens]
        norm = [t for t in norm if t]
        if not norm:
            return 0.0, {
                "meaningful_per_sec": 0.0,
                "filler_ratio": 0.0,
                "stopword_ratio": 1.0,
            }

        total = float(len(norm))
        meaningful = float(sum(1 for t in norm if self._is_meaningful_token(t)))
        filler = float(sum(1 for t in norm if t in ID_FILLERS))
        stopword = float(sum(1 for t in norm if t in ID_STOPWORDS))

        meaningful_per_sec = meaningful / max(0.001, float(duration_sec))
        filler_ratio = filler / total
        stopword_ratio = stopword / total

        # Base density from meaningful words/second (presentation-focused heuristic).
        base = min(1.0, meaningful_per_sec / 2.2)

        # Penalize filler-heavy and stopword-heavy phrases.
        filler_factor = max(0.0, 1.0 - min(1.0, float(filler_penalty) * filler_ratio))
        stopword_factor = max(0.0, 1.0 - min(0.8, stopword_ratio))

        cue_bonus = 0.0
        if any(t in HOOK_CUE_WORDS for t in norm):
            cue_bonus += 0.08
        if any(any(ch.isdigit() for ch in t) for t in norm):
            cue_bonus += 0.05

        score = max(0.0, min(1.0, (base * filler_factor * (0.6 + 0.4 * stopword_factor)) + cue_bonus))
        return score, {
            "meaningful_per_sec": meaningful_per_sec,
            "filler_ratio": filler_ratio,
            "stopword_ratio": stopword_ratio,
        }

    def _select_density_hook_phrase(self, words, density_cfg):
        """Select hook phrase from transcript words using density windows.

        Gap decisions implemented:
        1) "Kata bermakna" uses explicit Indonesian stopword set (ID_STOPWORDS).
        2) Sliding window step uses configurable `window_step_sec`.
        3) Returns phrase timing separately from overlay timing.
        4) Overlay is additive (top-center Layer 10), not replacing regular subtitles.
        """
        if not words:
            return None

        try:
            search_start = float(density_cfg.get("search_window_start_sec", 1.0) or 1.0)
            search_end = float(density_cfg.get("search_window_end_sec", 8.0) or 8.0)
            display_start = float(density_cfg.get("display_start_sec", 0.5) or 0.5)
            display_end = float(density_cfg.get("display_end_sec", 3.0) or 3.0)
            min_words = int(density_cfg.get("min_phrase_words", 5) or 5)
            max_words = int(density_cfg.get("max_phrase_words", 10) or 10)
            threshold = float(density_cfg.get("density_threshold", 0.6) or 0.6)
            filler_penalty = float(density_cfg.get("filler_penalty", 0.3) or 0.3)
            step_sec = float(density_cfg.get("window_step_sec", 0.2) or 0.2)
        except Exception:
            return None

        if search_end <= search_start:
            search_end = search_start + 7.0
        if display_end <= display_start:
            display_end = display_start + 2.5
        if min_words < 1:
            min_words = 1
        if max_words < min_words:
            max_words = min_words
        if step_sec <= 0:
            step_sec = 0.2

        # Ensure chronological order for deterministic scoring.
        sorted_words = sorted(words, key=lambda x: (float(x.get("start", 0.0) or 0.0), float(x.get("end", 0.0) or 0.0)))

        best = None
        next_allowed_start = search_start
        n = len(sorted_words)

        for i in range(n):
            wi = sorted_words[i]
            try:
                w_start = float(wi.get("start", 0.0) or 0.0)
            except Exception:
                continue

            if w_start < search_start or w_start > search_end:
                continue
            if w_start + 1e-9 < next_allowed_start:
                continue

            for ln in range(min_words, max_words + 1):
                j = i + ln - 1
                if j >= n:
                    break

                ws = sorted_words[i:j + 1]
                try:
                    p_start = float(ws[0].get("start", 0.0) or 0.0)
                    p_end = float(ws[-1].get("end", 0.0) or 0.0)
                except Exception:
                    continue

                if p_end <= p_start:
                    continue
                if p_end > search_end:
                    break

                tokens = [str(w.get("word", "") or "") for w in ws]
                phrase = " ".join(tokens).strip()
                if not phrase:
                    continue

                base_score, metrics = self._score_phrase_density(tokens, p_end - p_start, filler_penalty=filler_penalty)

                # Mild preference for earlier hook placement in the search window.
                early_pref = 0.08 * max(0.0, 1.0 - ((p_start - search_start) / max(0.001, (search_end - search_start))))
                total_score = max(0.0, min(1.0, base_score + early_pref))

                cand = {
                    "hook_text": self._ass_escape_text(phrase),
                    "hook_density_score": total_score,
                    "hook_phrase_start": p_start,
                    "hook_phrase_end": p_end,
                    "overlay_display_start": display_start,
                    "overlay_display_end": display_end,
                    "metrics": metrics,
                }

                if (best is None) or (cand["hook_density_score"] > best["hook_density_score"]):
                    best = cand
                elif best is not None and abs(cand["hook_density_score"] - best["hook_density_score"]) < 1e-9:
                    # Stable tie-break: earlier phrase start wins.
                    if cand["hook_phrase_start"] < best["hook_phrase_start"]:
                        best = cand

            next_allowed_start = w_start + step_sec

        if not best:
            return None
        if float(best.get("hook_density_score", 0.0) or 0.0) < threshold:
            return None
        best["source"] = "density"
        return best

    def _find_phrase_time_bounds(self, words, phrase_text, search_start: float, search_end: float):
        phrase_tokens = [self._normalize_token(t) for t in str(phrase_text or "").split()]
        phrase_tokens = [t for t in phrase_tokens if t]
        if not phrase_tokens:
            return None

        sorted_words = sorted(words, key=lambda x: (float(x.get("start", 0.0) or 0.0), float(x.get("end", 0.0) or 0.0)))
        cand_words = []
        for w in sorted_words:
            try:
                ws = float(w.get("start", 0.0) or 0.0)
                we = float(w.get("end", ws) or ws)
            except Exception:
                continue
            if ws < search_start or ws > search_end:
                continue
            cand_words.append({
                "start": ws,
                "end": we,
                "norm": self._normalize_token(str(w.get("word", "") or "")),
            })

        if not cand_words:
            return None

        # Fuzzy subsequence match in search range with normalized tokens.
        # Returns best available alignment score for debug/tuning.
        best = None
        total_hint = float(len(phrase_tokens))

        for i in range(len(cand_words)):
            j = i
            matched_indices = []
            for ht in phrase_tokens:
                found = False
                while j < len(cand_words):
                    tok = cand_words[j]["norm"]
                    if tok == ht:
                        matched_indices.append(j)
                        j += 1
                        found = True
                        break
                    j += 1
                if not found:
                    break

            if not matched_indices:
                continue

            m = float(len(matched_indices))
            span = float((matched_indices[-1] - matched_indices[0] + 1) if matched_indices else 1)
            coverage = m / max(1.0, total_hint)
            compactness = m / max(1.0, span)

            if int(m) == len(phrase_tokens):
                # Full token coverage found. Distinguish exact contiguous vs fuzzy subsequence.
                contiguous = (matched_indices[-1] - matched_indices[0] + 1) == len(phrase_tokens)
                alignment_score = 1.0 if contiguous else max(0.0, min(1.0, 0.85 + 0.15 * compactness))
            else:
                # Partial match score retained for observability; caller decides threshold.
                alignment_score = max(0.0, min(1.0, 0.7 * coverage + 0.3 * compactness))

            cand = {
                "start": cand_words[matched_indices[0]]["start"],
                "end": cand_words[matched_indices[-1]]["end"],
                "matched_tokens": int(m),
                "total_tokens": int(total_hint),
                "alignment_score": float(alignment_score),
            }

            if best is None:
                best = cand
                continue

            if cand["alignment_score"] > best["alignment_score"]:
                best = cand
            elif abs(cand["alignment_score"] - best["alignment_score"]) < 1e-9:
                if cand["start"] < best["start"]:
                    best = cand

        return best

    def _build_llm_hint_meta(self, words, hint_text: str, density_cfg: dict):
        clean_hint = self._ass_escape_text(hint_text or "")
        if not clean_hint:
            return None

        try:
            search_start = float(density_cfg.get("search_window_start_sec", 1.0) or 1.0)
            search_end = float(density_cfg.get("search_window_end_sec", 8.0) or 8.0)
            display_start = float(density_cfg.get("display_start_sec", 0.5) or 0.5)
            display_end = float(density_cfg.get("display_end_sec", 3.0) or 3.0)
            min_hint_words = int(density_cfg.get("llm_min_words", 3) or 3)
            filler_penalty = float(density_cfg.get("filler_penalty", 0.3) or 0.3)
            min_alignment = float(density_cfg.get("llm_alignment_min_score", 0.75) or 0.75)
        except Exception:
            return None

        if display_end <= display_start:
            display_end = display_start + 2.5
        if search_end <= search_start:
            search_end = search_start + 7.0

        token_count = len([t for t in str(clean_hint).split() if t.strip()])
        if token_count < min_hint_words:
            return None

        alignment = self._find_phrase_time_bounds(words, clean_hint, search_start=search_start, search_end=search_end)
        if not alignment:
            return None
        alignment_score = float(alignment.get("alignment_score", 0.0) or 0.0)
        if alignment_score < min_alignment:
            return None

        phrase_start = float(alignment.get("start", 0.0) or 0.0)
        phrase_end = float(alignment.get("end", phrase_start) or phrase_start)
        tokens = [t for t in str(clean_hint).split() if t]
        score, metrics = self._score_phrase_density(tokens, max(0.001, phrase_end - phrase_start), filler_penalty=filler_penalty)

        return {
            "hook_text": clean_hint,
            "hook_density_score": score,
            "hook_phrase_start": phrase_start,
            "hook_phrase_end": phrase_end,
            "overlay_display_start": display_start,
            "overlay_display_end": display_end,
            "source": "llm_hint",
            "hint_alignment_score": alignment_score,
            "hint_alignment_tokens_matched": int(alignment.get("matched_tokens", 0) or 0),
            "hint_alignment_tokens_total": int(alignment.get("total_tokens", 0) or 0),
            "metrics": metrics,
        }

    def _build_hook_overlay(self, words, hook_cfg, hook_text_hint=None):
        density_cfg = dict((hook_cfg.get("subtitle_density_hook") or {}))
        density_enabled = bool(density_cfg.get("enabled", True))
        prefer_llm_hint = bool(density_cfg.get("prefer_llm_hook_text", True))

        # Reconciliation strategy (Option B): prioritize upstream LLM hook text when
        # available and alignable to transcript timing; fallback to density re-selection.
        if density_enabled and prefer_llm_hint and hook_text_hint:
            llm_meta = self._build_llm_hint_meta(words, str(hook_text_hint), density_cfg)
            if llm_meta and llm_meta.get("hook_text"):
                return llm_meta.get("hook_text"), llm_meta

        if density_enabled:
            selected = self._select_density_hook_phrase(words, density_cfg)
            if selected and selected.get("hook_text"):
                selected["hint_alignment_score"] = float(0.0)
                return selected.get("hook_text"), selected
            return None, None

        # If density system disabled, still allow LLM hint as direct overlay input.
        if hook_text_hint:
            clean_hint = self._ass_escape_text(str(hook_text_hint))
            if clean_hint:
                dur = float(hook_cfg.get('duration_sec', 2.8) or 2.8)
                dur = max(1.5, min(4.0, dur))
                meta = {
                    "hook_text": clean_hint,
                    "hook_density_score": 0.0,
                    "hook_phrase_start": 0.0,
                    "hook_phrase_end": dur,
                    "overlay_display_start": 0.0,
                    "overlay_display_end": dur,
                    "source": "llm_hint",
                    "hint_alignment_score": float(0.0),
                }
                return clean_hint, meta

        # Backward-compatible fallback: fixed first-N words.
        max_words = int(hook_cfg.get('max_words', 10) or 10)
        raw = " ".join([w.get('word', '') for w in words[:max_words]]).strip()
        if not raw:
            return None, None

        dur = float(hook_cfg.get('duration_sec', 2.8) or 2.8)
        dur = max(1.5, min(4.0, dur))
        meta = {
            "hook_text": self._ass_escape_text(raw),
            "hook_density_score": 0.0,
            "hook_phrase_start": 0.0,
            "hook_phrase_end": dur,
            "overlay_display_start": 0.0,
            "overlay_display_end": dur,
            "source": "legacy_first_words",
            "hint_alignment_score": float(0.0),
        }
        return meta["hook_text"], meta

    def _generate_ass_content(self, phrases, hook_text=None, hook_meta=None):
        """Build ASS file string."""
        header = f"""[Script Info]
Title: BMAD Auto-Generated
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{self.render_opts.get('font', 'Arial')},{self.render_opts.get('font_size', 48)},{self.render_opts.get('primary_color', '&H00FFFFFF')},{self.render_opts.get('outline_color', '&H000000FF')},&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,{self.render_opts.get('outline_width', 3)},0,2,10,10,450,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        events = []

        # Optional: hook overlay at 0-3s (top-center)
        if hook_text:
            try:
                hook_cfg = (self.render_opts.get('hook_overlay') or {})
                dur = float(hook_cfg.get('duration_sec', 2.8) or 2.8)
                dur = max(1.5, min(4.0, dur))

                display_start = 0.0
                display_end = dur
                if hook_meta:
                    try:
                        display_start = float(hook_meta.get("overlay_display_start", 0.0) or 0.0)
                        display_end = float(hook_meta.get("overlay_display_end", display_start + dur) or (display_start + dur))
                    except Exception:
                        display_start = 0.0
                        display_end = dur
                if display_end <= display_start:
                    display_end = display_start + max(0.2, dur)

                start_fmt = self._format_time(display_start)
                end_fmt = self._format_time(display_end)

                base_size = float(self.render_opts.get('font_size', 48) or 48)
                scale = float(hook_cfg.get('font_scale', 1.15) or 1.15)
                fs = int(round(base_size * scale))
                # High-contrast stroke for readability
                stroke = int(hook_cfg.get('stroke', 8) or 8)
                text_color = hook_cfg.get('text_color', '&H00FFFFFF')
                stroke_color = hook_cfg.get('stroke_color', '&H00000000')

                tags = f"{{\\an8\\fs{fs}\\b1\\bord{stroke}\\1c{text_color}\\3c{stroke_color}\\shad0}}"
                events.append(f"Dialogue: 10,{start_fmt},{end_fmt},Default,,0,0,0,,{tags}{hook_text}{{\\r}}")
            except Exception:
                pass
        for i, p in enumerate(phrases):
            start_fmt = self._format_time(p['start'])
            end_fmt = self._format_time(p['end'])
            
            # Content Generation based on Style
            text_content = ""
            
            if self.style == "simple":
                text_content = p['text']
                
            elif self.style == "colorful":
                # Cycle colors per word
                parts = []
                for j, w in enumerate(p['words']):
                    color = self.palette[(i + j) % len(self.palette)]
                    parts.append(f"{{\\c{color}}}{w['word']}")
                text_content = " ".join(parts)
                
            elif self.style == "karaoke":
                # Karaoke Tags {\k20}
                parts = []
                last_end = p['start']
                for w in p['words']:
                    w_dur = int(max(0.01, (w['end'] - w['start'])) * 100)
                    gap_dur = int(max(0.0, (w['start'] - last_end)) * 100)

                    if gap_dur > 0:
                        parts.append(f"{{\\k{gap_dur}}} ")
                    parts.append(f"{{\\k{w_dur}}}{w['word']} ")
                    last_end = w['end']

                text_content = "".join(parts).strip()
                    
            elif self.style == "highlight":
                # Pop Style / Box Style:
                # We want to animate the "Box" (Thick Border) moving from word to word.
                # Standard \k cannot animate \bord.
                # We must split the Phrase into multiple Events (Time Slices).
                # Event 1 (Word 1 Duration): [Word1-Active] [Word2-Inactive] ...
                # Event 2 (Word 2 Duration): [Word1-Inactive] [Word2-Active] ...
                
                # Active Style: Yellow Text + Thick Border (5.0)
                # Inactive Style: White Text + Thin Border (0.0 or 2.0)
                
                active_color = self.render_opts.get('primary_color', '&H00FFFF')
                inactive_color = self.render_opts.get('secondary_color', '&HFFFFFF')
                active_bord = self.render_opts.get('outline_width', 5.0)
                inactive_bord = 0 # Clean look for inactive
                
                # We iterate through words to create ONE event per word interval
                # But we display the WHOLE phrase text every time.
                
                phrase_start = p['start']
                
                # Box Highlight v2.2 Strategy (Simulated Box via Thick Border)
                # User Requirement: "Green/Yellow Background Box" for active, "Yellow Font" for inactive.
                # Implementation:
                # Active: Text=Black, Border=Yellow (Thick) -> Looks like Highlighting.
                # Inactive: Text=Yellow, Border=Black (Normal).
                
                # Active Colors
                active_text_color = "&H000000" # Black
                active_box_color = "&H00FFFF"  # Yellow (Highlighter)
                active_border_size = 15        # Very Thick
                
                # Inactive Colors
                inactive_text_color = "&H00FFFF" # Yellow (Preserve Font Color)
                inactive_box_color = "&H000000"  # Black Border
                inactive_border_size = 2         # Normal
                
                phrase_start = p['start']
                
                for idx, active_word in enumerate(p['words']):
                    # Calculate timing
                    w_start = active_word['start']
                    if idx < len(p['words']) - 1:
                        evt_end = p['words'][idx+1]['start']
                    else:
                        evt_end = max(active_word['end'], p['end'])

                    start_fmt = self._format_time(w_start)
                    end_fmt = self._format_time(evt_end)
                    
                    # Build Text
                    text_parts = []
                    for w_idx, w in enumerate(p['words']):
                        space = " " if w_idx < len(p['words']) -1 else ""
                        
                        if w_idx == idx:
                            # ACTIVE WORD: Yellow Box (Border), Black Text
                            tags = f"{{\\1c{active_text_color}\\3c{active_box_color}\\bord{active_border_size}\\shad0}}"
                            # \shad0 ensures no shadow interferes with the "Box" look
                            text_parts.append(f"{tags}{w['word']}{{\\r}}{space}") 
                        else:
                            # INACTIVE WORD: Yellow Text, Black Border
                            tags = f"{{\\1c{inactive_text_color}\\3c{inactive_box_color}\\bord{inactive_border_size}\\shad1}}" 
                            text_parts.append(f"{tags}{w['word']}{space}")
                            
                    full_text = "".join(text_parts)
                    events.append(f"Dialogue: 0,{start_fmt},{end_fmt},Default,,0,0,0,,{full_text}")
                
                continue

            elif self.style == "box_highlight":
                # Box Style: Active word has Thick Border (Fake Box)
                # We cannot rely on standard \k for this since it only changes text color.
                # We must use explicit tags for each word state.
                # This breaks the "one line karaoke" paradigm? 
                # No, we can put tags inline: {\tag}Word{\tag}Next
                # BUT standard Karaoke players sweep time. 
                # To change border *exactly* when word starts, we need timing.
                # \k waits. 
                # Sequence: {\tags}Word{\kEtc} ? 
                # No, \k is consistent. 
                # The only way to animate styling *per word* in a single line is complex.
                # OR we use distinct events (Splitting the line).
                # Splitting is safer for "Box" effect.
                # BUT user wants "Simple Karaoke" usually.
                
                # Let's try the "Thick Border Mask" trick compatible with \k?
                # \k only animates \1c (Primary) and \2c (Secondary).
                # It does NOT animate \3c (Border).
                
                # Alternative: Use "Highlight" style logic but SWAP meanings.
                # Primary = Box Color? No, \1c is Text.
                
                # If we want to change Border Color, we need distinct events OR complex transforms \t.
                # {\t(start,end,\3c&H...)}
                # This is hard to generate perfectly.
                
                # SIMPLEST FIX for "Background": Use \4c (Shadow) as Box? 
                # `BorderStyle=3` is Opaque Box. `\4c` is box color.
                # But `BorderStyle=3` applies to whole line.
                
                # BACKTRACK to USER REQUEST: "kyk difoto" (Image 1: Blue Box). 
                # AND "via space".
                # To achieve reliable "Moving Box", we likely need line splitting or advanced \t tags.
                # Let's try a Hybrid: 
                # White Text. 
                # Active Word: Scale Up + Yellow Text (The previous implementation was close to Image 2).
                # User complaint: "yg di fill bukan text tp background".
                # This implies they want the box.
                
                # I will try to implement "Box" using \t transforms if possible, 
                # OR just revert to "High Contrast Text" if box is too hard.
                # But I must fix the SPACING.
                
                # Let's try to stick to "Highlight" style but fix the SPACING first.
                # And maybe tweak colors.
                
                pass # Replaced below logic
                
                parts = []
                last_end = p['start']
                for w in p['words']:
                     w_dur = int((w['end'] - w['start']) * 100)
                     gap_dur = int((w['start'] - last_end) * 100)
                     
                     if gap_dur > 0:
                         parts.append(f"{{\\k{gap_dur}}} ")
                     
                     # Highlight logic with SPACE
                     parts.append(f"{{\\k{w_dur}}}{w['word']} ") 
                     last_end = w['end']
                text_content = "".join(parts)
                
            else:
                 text_content = p['text']

            events.append(f"Dialogue: 0,{start_fmt},{end_fmt},Default,,0,0,0,,{text_content}")
            
        return header + "\n".join(events)

    def _generate_srt_fallback(self, phrases, output_path):
        """Generate SRT if ASS fails."""
        try:
            content = []
            for i, p in enumerate(phrases):
                start = self._format_time(p['start']).replace('.', ',')[:-1] + "0" # Fix format to HH:MM:SS,mmm
                end = self._format_time(p['end']).replace('.', ',')[:-1] + "0"
                content.append(f"{i+1}\n{start} --> {end}\n{p['text']}\n")
            
            Path(output_path).write_text("\n".join(content), encoding='utf-8')
            logger.warning(f"⚠️ Generated SRT fallback: {output_path}")
        except Exception as e:
            logger.error(f"❌ SRT Fallback failed: {e}")
