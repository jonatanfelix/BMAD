import logging
from typing import List, Dict
import re

from modules.policy_resolver import resolve_duration_contract

logger = logging.getLogger(__name__)

class CandidateBuilder:
    """
    Assembles Semantic Chunks into Clip Candidates using SAP (Setup-Anchor-Payoff).
    Text-First approach: Focuses on narrative completeness.
    """
    
    def __init__(self, config=None):
        self.config = config or {}
        cfg = self.config if isinstance(self.config, dict) else {}
        settings = (cfg.get("settings") or {}) if isinstance(cfg.get("settings"), dict) else cfg
        smart_v2 = (settings.get("smart_v2") or {}) if isinstance(settings.get("smart_v2"), dict) else cfg
        cb = (smart_v2.get("candidate_builder") or {}) if isinstance(smart_v2.get("candidate_builder"), dict) else (cfg.get("candidate_builder") or {})

        # How much setup/payoff context to include around anchors
        # Wider defaults — LLM reranker will pick exact narrative boundaries,
        # candidate builder just provides generous material
        self.setup_count = int(cb.get("setup_count", 6) or 6)
        self.payoff_count = int(cb.get("payoff_count", 8) or 8)

        # Extra extension when boundaries look dependent/incomplete
        self.max_left_extend = int(cb.get("max_left_extend", 6) or 6)
        self.max_right_extend = int(cb.get("max_right_extend", 10) or 10)

        # Duration gate (single source of truth)
        contract = resolve_duration_contract(cfg)
        self.min_duration = float(contract.get("min_core_sec") or 10.0)
        self.max_duration = float(contract.get("max_core_sec") or 120.0)
        # Hook keywords to identify potential Anchors
        self.hook_keywords = [
            "rahasia", "ternyata", "kesalahan terbesar", "kuncinya", 
            "paling penting", "jangan pernah", "hati-hati", "solusinya", 
            "saya baru sadar", "gimana caranya", "ini dia", "tahukah kamu"
        ]
        
        self.filler_patterns = [
            r"halo\s+guys", r"welcome\s+back", r"jangan\s+lupa\s+subscribe", 
            r"klik\s+tombol\s+lonceng", r"support\s+channel\s+ini",
            r"assalamualaikum", r"selamat\s+pagi"
        ]
        
    def build_candidates(self, chunks: List[Dict]) -> List[Dict]:
        """
        Scan chunks for anchors and build full SAP clips around them.
        """
        candidates = []
        
        # 1. Find Anchors
        anchor_indices = self._find_anchors(chunks)
        logger.info(f"⚓ Found {len(anchor_indices)} potential anchors")
        
        # 2. Assemble SAP
        for idx in anchor_indices:
            candidate = self._assemble_sap(chunks, idx)
            if candidate:
                candidates.append(candidate)
                
        # 3. Deduplicate (Simple overlap removal)
        unique_candidates = self._deduplicate(candidates)
        
        return unique_candidates
        
    def _find_anchors(self, chunks: List[Dict]) -> List[int]:
        """
        Identify chunks that look like 'hooks' or anchors.
        """
        indices = []
        for i, chunk in enumerate(chunks):
            text = chunk['text'].lower()
            
            # Keyword Scan
            if any(k in text for k in self.hook_keywords):
                indices.append(i)
                continue
            
            # Explicit tone cue (e.g., strong emphasis punctuation ? !)
            if "?" in chunk['text'] or "!" in chunk['text']:
                 if len(text.split()) > 5: # Filter out short exclamation
                    indices.append(i)
        
        return indices
    
    def _assemble_sap(self, chunks: List[Dict], anchor_idx: int) -> Dict:
        """
        Setup (2-4 chunks) + Anchor + Payoff (2-4 chunks)
        """
        total_chunks = len(chunks)
        
        # Dynamic Range: Start with configured defaults
        setup_count = max(0, self.setup_count)
        payoff_count = max(0, self.payoff_count)
        
        # Simple Logic: Extend if chunks are very short
        if chunks[anchor_idx]['end'] - chunks[anchor_idx]['start'] < 5.0:
            setup_count = 3
        
        start_idx = max(0, anchor_idx - setup_count)
        end_idx = min(total_chunks - 1, anchor_idx + payoff_count)
        
        # --- Gatekeeper: Dangling Reference (start) ---
        # If start chunk starts with dependency word, iteratively extend left.
        start_idx = self._extend_left_for_context(chunks, start_idx)
        
        # --- Gatekeeper: Lead Filler ---
        # If start chunk is "Halo guys", skip forward
        start_idx = self._check_lead_filler(chunks, start_idx, anchor_idx)

        # --- Gatekeeper: Dangling / Incomplete Ending ---
        end_idx = self._extend_right_for_closure(chunks, end_idx)
        
        if start_idx > end_idx: # Invalidated
            return None
            
        # Assemble Text
        subset = chunks[start_idx : end_idx + 1]
        full_text = " ".join([c['text'] for c in subset])
        start_time = subset[0]['start']
        end_time = subset[-1]['end']
        duration = end_time - start_time
        
        # Duration Gate
        if duration < self.min_duration or duration > self.max_duration:
             return None
             
        return {
            "start": start_time,
            "end": end_time,
            "text": full_text,
            "duration": duration,
            "chunk_ids": [c.get('chunk_id') for c in subset],
            "anchor_chunk_id": chunks[anchor_idx].get('chunk_id'),
            "topic_id": chunks[anchor_idx].get('topic_id')
        }

    def _is_dangling_start(self, text: str) -> bool:
        t = (text or "").lower().strip()
        dangling_starts = [
            "itu ", "dia ", "mereka ", "kita ", "karena ", "sehingga ", "padahal ",
            "yg tadi ", "yang tadi ", "nah ", "trus ", "terus ", "jadi ", "kalau ", "kalo ",
            "kemudian ", "lalu ",
        ]
        return any(t.startswith(d) for d in dangling_starts)

    def _is_incomplete_end(self, text: str) -> bool:
        t = (text or "").lower().strip()
        if not t:
            return True
        # If it ends with comma/colon/dash, it's almost certainly incomplete.
        if t.endswith((",", ":", "-")):
            return True

        # If it ends with connectors, it likely needs 1 more chunk to land the point.
        bad_endings = (
            "dan", "atau", "tapi", "karena", "jadi", "yang", "kalau", "kalo",
            "yaitu", "yakni", "seperti", "misalnya",
        )
        words = t.split()
        if words and words[-1] in bad_endings:
            return True
        # Encourage closure with punctuation (ASR may miss it; this is soft)
        if not t.endswith((".", "!", "?")) and len(words) < 12:
            return True
        return False

    def _extend_left_for_context(self, chunks, start_idx: int) -> int:
        if start_idx <= 0:
            return 0
        extended = 0
        while start_idx > 0 and extended < self.max_left_extend:
            if not self._is_dangling_start(chunks[start_idx].get('text', '')):
                break
            start_idx -= 1
            extended += 1
        return start_idx

    def _extend_right_for_closure(self, chunks, end_idx: int) -> int:
        if end_idx >= len(chunks) - 1:
            return len(chunks) - 1
        extended = 0
        while end_idx < len(chunks) - 1 and extended < self.max_right_extend:
            if not self._is_incomplete_end(chunks[end_idx].get('text', '')):
                break
            end_idx += 1
            extended += 1
        return end_idx

    def _check_lead_filler(self, chunks, start_idx, anchor_idx):
        """
        If Setup is just filler/intro, skip it to start closer to anchor.
        But don't skip PAST the anchor.
        """
        text = chunks[start_idx]['text'].lower()
        
        is_filler = False
        for pattern in self.filler_patterns:
            if re.search(pattern, text):
                is_filler = True
                break
        
        if is_filler:
            # Move forward 1, but safeguard
            new_idx = start_idx + 1
            if new_idx <= anchor_idx:
                return new_idx
        
        return start_idx

    def _deduplicate(self, candidates: List[Dict]) -> List[Dict]:
        """
        Remove candidates that are mostly subsets of others.
        """
        if not candidates: return []
        
        # Sort by duration descending (keep longest valid ones first)
        candidates.sort(key=lambda x: x['duration'], reverse=True)
        
        unique = []
        
        for cand in candidates:
            is_subset = False
            for exist in unique:
                # Check overlap
                overlap_start = max(cand['start'], exist['start'])
                overlap_end = min(cand['end'], exist['end'])
                overlap_dur = max(0, overlap_end - overlap_start)
                
                # If overlap covers > 80% of the candidate, it's a duplicate/subset
                if overlap_dur > 0.8 * cand['duration']:
                    is_subset = True
                    break
            
            if not is_subset:
                unique.append(cand)
                
        return unique
