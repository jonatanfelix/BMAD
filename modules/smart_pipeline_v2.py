import logging
import json
import re
from pathlib import Path
import time
from typing import Any
from modules.asr_streamer import ASRStreamer
from modules.semantic_chunker import SemanticChunker
from modules.embedding_engine import EmbeddingEngine
from modules.candidate_builder import CandidateBuilder
from modules.candidate_scorer import CandidateScorer
from modules.gemini_reranker import GeminiReranker

logger = logging.getLogger(__name__)

class SmartPipelineV2:
    """
    BMAD v2 Pipeline: Text-First, Context-Aware.
    Orchestrates ASR Streaming -> Semantic Chunking -> (Future) Embedding & Selection.
    """
    
    def __init__(self, config, audio_path: Path, job_dir: Path, niche: str = "auto"):
        self.config = config
        self.audio_path = audio_path
        self.job_dir = job_dir
        
        # Load v2 settings
        self.v2_config = config.get("settings", {}).get("smart_v2", {})
        self.asr_config = self.v2_config.get("asr", {})
        self.chunker_config = self.v2_config.get("semantic_chunking", {})
        niche_in = str(niche or "").strip()
        if not niche_in or niche_in == "auto":
            niche_in = str(config.get("niche") or config.get("settings", {}).get("niche") or "auto").strip()
        self.niche = niche_in or "auto"
        self.niche_meta = {
            "mode": "manual" if self.niche != "auto" else "auto",
            "selected": self.niche,
            "confidence": 1.0 if self.niche != "auto" else 0.0,
            "profile_applied": self.niche,
            "source": "manual" if self.niche != "auto" else "auto_pending",
        }

    def _auto_niche_heuristic(self, text: str) -> dict[str, Any]:
        t = (text or "").lower()
        if not t:
            return {"selected": "podcast", "confidence": 0.45, "source": "heuristic_empty"}

        rules = [
            ("finance", ["bitcoin", "crypto", "saham", "investasi", "uang", "trading", "halving", "asset"]),
            ("gaming", ["game", "rank", "hero", "ml", "pubg", "valorant", "item", "build"]),
            ("comedy", ["ngakak", "lucu", "jokes", "komedi", "standup", "punchline"]),
            ("tutorial", ["cara", "tutorial", "step", "langkah", "how to"]),
            ("educational", ["penjelasan", "kenapa", "fakta", "belajar", "tips", "mindset"]),
            ("motivational", ["semangat", "jangan menyerah", "inspirasi", "motivasi", "bangkit"]),
            ("interview", ["menurut kamu", "gimana pendapat", "podcast", "ngobrol", "host", "guest"]),
            ("storytelling", ["cerita", "waktu itu", "pengalaman", "kejadian", "dulu"]),
            ("podcast", ["podcast", "obrolan", "narasumber", "episode"]),
        ]

        scores = {}
        for niche, kws in rules:
            score = 0
            for kw in kws:
                if kw in t:
                    score += 1
            if score > 0:
                scores[niche] = score

        if not scores:
            return {"selected": "podcast", "confidence": 0.5, "source": "heuristic_default"}

        best = sorted(scores.items(), key=lambda x: x[1], reverse=True)[0]
        total = max(1, sum(scores.values()))
        confidence = min(0.95, max(0.45, float(best[1]) / float(total)))
        return {"selected": best[0], "confidence": confidence, "source": "heuristic"}

    def _auto_niche_llm(self, provider: Any, title: str, transcript_excerpt: str) -> dict[str, Any] | None:
        if not provider or not hasattr(provider, "generate_content"):
            return None
        prompt = f"""
Classify Indonesian short-video niche.
Return ONLY JSON object:
{{"niche":"podcast|comedy|educational|motivational|storytelling|tutorial|interview|finance|gaming","confidence":0.0}}

Title: {title}
Transcript excerpt: {transcript_excerpt[:1200]}
"""
        try:
            raw = provider.generate_content(prompt)
            txt = raw if isinstance(raw, str) else str(raw)
            m = re.search(r"\{.*\}", txt, re.DOTALL)
            if not m:
                return None
            obj = json.loads(m.group(0))
            niche = str(obj.get("niche") or "").strip().lower()
            conf = float(obj.get("confidence") or 0.0)
            if niche not in {"podcast", "comedy", "educational", "motivational", "storytelling", "tutorial", "interview", "finance", "gaming"}:
                return None
            return {"selected": niche, "confidence": max(0.0, min(1.0, conf)), "source": "llm"}
        except Exception:
            return None

    def _normalize_llm_signals(self, raw) -> list[str]:
        # Stable contract: llm_signals is always list[str]
        if raw is None:
            return []

        out = []
        if isinstance(raw, list):
            for x in raw:
                s = str(x).strip()
                if s:
                    out.append(s)
        elif isinstance(raw, dict):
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

        dedup = []
        seen = set()
        for s in out:
            if s in seen:
                continue
            seen.add(s)
            dedup.append(s)
        return dedup

    def _build_candidate_title(self, clip: dict, rank: int) -> str:
        """Build pre-approval candidate title without extra LLM calls.

        Source precedence is explicit and stable:
          1) clip["llm_hook_text"] (from Pass-2 scorer)
          2) clip["hook_text"]
          3) clip["text"]

        This function is intentionally rule-based so pre-approval payload can include
        candidate_title before WAITING_APPROVAL without adding extra LLM latency/cost.
        If upstream fields change, this precedence must be preserved or updated together
        with pending API tests.
        """
        seed = str(
            clip.get("llm_hook_text")
            or clip.get("hook_text")
            or clip.get("text")
            or ""
        ).strip()
        if not seed:
            return f"Highlight {rank}"

        seed = re.sub(r"\s+", " ", seed.replace("\n", " ")).strip()
        words = [w.strip(".,!?;:\"'()[]{}") for w in seed.split()]
        words = [w for w in words if w]

        lead_fillers = {
            "oke", "ok", "nah", "jadi", "eh", "ehm", "hmm", "hai", "halo",
            "guys", "teman", "temen", "teman-teman",
        }
        while words and words[0].lower() in lead_fillers:
            words.pop(0)

        if not words:
            return f"Highlight {rank}"

        joined = " ".join(words).lower()
        finance_tokens = {"bri", "bris", "bnga", "bdmn", "mega", "ihsg", "saham", "bank"}
        finance_hits = sum(1 for w in words if w.lower() in finance_tokens)

        if "market crash" in joined or ("ihsg" in joined and any(x in joined for x in ("turun", "badai", "crash", "anjlok"))):
            return "Saat Market Crash, Jangan Lakukan Kesalahan Ini"
        if any(x in joined for x in ("surplus", "bunga", "bayar bunganya", "rugi")):
            return "Surplus 5% Tapi Rugi? Hindari Kesalahan Ini"
        if finance_hits >= 2 and any(x in joined for x in ("aman", "pilih", "mana", "vs", "battle")):
            return "Kalau Cari Saham Bank, Mana yang Paling Aman?"
        if ("bri" in joined or "mikro" in joined or "micro" in joined) and any(x in joined for x in ("untung", "8-9", "8", "9", "segmen")):
            return "Kalau Pilih Saham Bank, Mana yang Paling Untung?"
        if any(x in joined for x in ("jebakan", "bahaya", "awas", "waspada", "rugi", "salah")):
            title = " ".join(words[:10]).strip(" -|:,")
            return title[0].upper() + title[1:] if title else f"Highlight {rank}"

        title = " ".join(words[:10]).strip(" -|:,")
        if not title:
            return f"Highlight {rank}"

        if len(title) > 72:
            title = title[:72].rsplit(" ", 1)[0].strip() or title[:72].strip()

        if title and title[0].isalpha():
            title = title[0].upper() + title[1:]

        return title
        
    def run(self, progress_callback=None, llm_provider=None):
        logger.info("🚀 Starting Smart Pipeline v2 (Text-First)...")
        start_time = time.time()
        
        # --- Stage 1: ASR Streaming ---
        if progress_callback: progress_callback("Streaming Transcription...", 10)
        
        transcript_jsonl = self.job_dir / "transcript_segments.jsonl"
        
        streamer = ASRStreamer(
            model_size=self.asr_config.get("model", "small"),
            chunk_len=self.asr_config.get("chunk_len_s", 45),
            overlap=self.asr_config.get("overlap", 2)
        )
        
        # Run ASR
        if transcript_jsonl.exists():
            logger.info(f"⏭️ Skipping ASR because {transcript_jsonl.name} exists.")
            segments = []
            with open(transcript_jsonl, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        segments.append(json.loads(line))
        else:
            segments = streamer.transcribe_file(
                audio_path=str(self.audio_path),
                output_jsonl=str(transcript_jsonl),
                resume=self.asr_config.get("resume", True)
            )
            logger.info(f"✅ ASR Complete: {len(segments)} segments")

        # Auto niche classifier (hybrid): heuristic first, LLM only if unsure.
        if self.niche == "auto":
            sample_text = " ".join([str((s or {}).get("text") or "") for s in segments[:40]])
            h = self._auto_niche_heuristic(sample_text)
            final_niche = str(h.get("selected") or "podcast")
            final_conf = float(h.get("confidence") or 0.0)
            source = str(h.get("source") or "heuristic")
            if final_conf < 0.65 and llm_provider is not None:
                llm_pick = self._auto_niche_llm(llm_provider, title="", transcript_excerpt=sample_text)
                if llm_pick and float(llm_pick.get("confidence") or 0.0) >= final_conf:
                    final_niche = str(llm_pick.get("selected") or final_niche)
                    final_conf = float(llm_pick.get("confidence") or final_conf)
                    source = str(llm_pick.get("source") or "llm")

            self.niche = final_niche
            self.niche_meta = {
                "mode": "auto",
                "selected": self.niche,
                "confidence": round(final_conf, 4),
                "profile_applied": self.niche,
                "source": source,
            }
            logger.info(f"🎯 Auto niche selected: {self.niche} (conf={final_conf:.2f}, source={source})")
        else:
            self.niche_meta = {
                "mode": "manual",
                "selected": self.niche,
                "confidence": 1.0,
                "profile_applied": self.niche,
                "source": "manual",
            }
        
        # --- Stage 2: Semantic Chunking ---
        if progress_callback: progress_callback("Semantic Chunking...", 30)
        
        chunks_jsonl = self.job_dir / "chunks.jsonl"
        
        chunker = SemanticChunker(
            min_duration=float(self.chunker_config.get("min_duration", 2.0) or 2.0),
            max_duration=float(self.chunker_config.get("max_duration", 15.0) or 15.0),
            pause_threshold=float(self.chunker_config.get("pause_threshold", 0.45) or 0.45),
        )
        
        chunks = chunker.chunk_transcript(str(transcript_jsonl), str(chunks_jsonl))
        
        
        # --- Stage 3: Embedding & Topic Boundary ---
        if progress_callback: progress_callback("Context Analysis (Embedding)...", 50)
        
        embedder = EmbeddingEngine(device=self.config.get("hardware", {}).get("device", "cpu"))
        chunks_with_topics = embedder.process_chunks(chunks, job_dir=self.job_dir)
        
        # --- Stage 4: Candidate Building (SAP) ---
        if progress_callback: progress_callback("Assemble Candidates (SAP)...", 70)
        
        builder = CandidateBuilder(config=self.config)
        candidates = builder.build_candidates(chunks_with_topics)
        
        candidates_json = self.job_dir / "candidates.json"
        with open(candidates_json, 'w', encoding='utf-8') as f:
            json.dump(candidates, f, indent=2)
            
        logger.info(f"💡 Built {len(candidates)} candidates using SAP logic")
        
        # --- Stage 5: Scoring & Refinement ---
        if progress_callback: progress_callback("Scoring & Reranking...", 85)
        
        # 5.1 Heuristic Scoring
        scorer_cfg = dict(self.v2_config)
        # Merge root-level scoring config (llm_hook_scorer, etc.)
        root_scoring = self.config.get("scoring", {}) if isinstance(self.config, dict) else {}
        if root_scoring:
            scorer_cfg["scoring"] = root_scoring
        scorer_cfg["niche"] = self.niche
        scorer = CandidateScorer(config=scorer_cfg)
        scored_candidates = scorer.score_candidates(candidates, job_dir=self.job_dir)
        
        # 5.2 Gemini Reranking
        final_clips = []
        if llm_provider:
             logger.info("✨ Invoking Gemini Reranker for final selection...")
             reranker = GeminiReranker(provider=llm_provider)
             # We need to pass raw chunks to get allowed cut points
             all_chunks = chunks_with_topics 
             final_clips = reranker.rerank_candidates(scored_candidates, all_chunks, top_n=8)
             
             # Enrich final clips with Text (Gemini returns ID/Start/End, we need Text)
             # Note: logic for mapping back needed if Gemini doesn't return text. 
             # My Reranker returns JSON objects. I should ensure they have text or I merge it back.
             # The Reranker stores `original_id`. I can map back.
             
        else:
             logger.warning("⚠️ No LLM Provider passed. Using top heuristic candidates.")
             final_clips = scored_candidates[:8]
             
        # Save Final output
        moments = []
        # ── Narrative Completeness Validation ──
        total_chunks_raw = chunks_with_topics if isinstance(chunks_with_topics, list) else []
        from modules.narrative_completeness import validate_clip_boundaries
        for i, clip in enumerate(final_clips):
            # If from Reranker, format might be slightly different key names
            start = clip.get('final_start', clip.get('start'))
            end = clip.get('final_end', clip.get('end'))
            text = clip.get('text', "")
            score = clip.get('score', 0)
            reason = clip.get('reason', f"Rank #{clip.get('rank', i+1)}")
            narrative_complete = bool(clip.get('narrative_complete', False))
            llm_hook_text = clip.get('llm_hook_text')
            if not llm_hook_text:
                llm_hook_text = clip.get('hook_text')
            hook_source = "llm_scorer" if llm_hook_text else None
            llm_signals = self._normalize_llm_signals(clip.get("llm_signals", []))
            candidate_title = self._build_candidate_title(clip, rank=(i + 1))

            # Post-validate boundaries against narrative completeness
            boundary_check = validate_clip_boundaries(
                transcript_text=text,
                start_time=float(start),
                end_time=float(end),
                chunks=total_chunks_raw,
            )
            if not boundary_check["is_valid"]:
                logger.warning(
                    f"⚠️ Clip {i+1}: Narrative completeness check FAILED — "
                    f"{boundary_check.get('reason', 'unknown')} "
                    f"(score={boundary_check.get('completeness_score', 0):.2f})"
                )
            if not narrative_complete and boundary_check["is_valid"]:
                logger.info(
                    f"📝 Clip {i+1}: LLM says incomplete, but structure check PASSES — "
                    f"keeping (score={boundary_check.get('completeness_score', 0):.2f})"
                )

            duration_sec = float(end) - float(start)
            if duration_sec < 25:
                logger.warning(f"⚠️ Clip {i+1}: Duration {duration_sec:.1f}s — too short, may feel truncated")

            moments.append({
                "index": i+1,
                "start": float(start),
                "end": float(end),
                "duration_sec": duration_sec,
                "label": f"Viral Highlight {i+1}",
                "score": score,
                "text": text,
                "reason": reason,
                "hook_text": llm_hook_text,
                "hook_source": hook_source,
                "llm_hook_score": clip.get("llm_hook_score"),
                "llm_verdict": clip.get("llm_verdict"),
                "llm_signals": llm_signals,
                "candidate_title": candidate_title,
                "niche": self.niche,
                "niche_confidence": self.niche_meta.get("confidence"),
                "niche_source": self.niche_meta.get("source"),
                "narrative_complete": narrative_complete,
                "completeness_score": boundary_check.get("completeness_score", 0.0),
                "completeness_check": boundary_check.get("reason", ""),
            })
            
        moments_path = self.job_dir / "moments.json"
        moments_path = self.job_dir / "moments.json"
        with open(moments_path, 'w', encoding='utf-8') as f:
            json.dump({
                "method": "smart_v2",
                "moments": moments
            }, f, indent=2)

        return {
            "success": True,
            "method": "smart_v2_phase3",
            "stats": {
                "total_time": time.time() - start_time,
                "segment_count": len(segments),
                "chunk_count": len(chunks),
                "candidate_count": len(candidates),
                "final_count": len(moments)
            },
            "niche_meta": self.niche_meta,
            "chunks_path": str(chunks_jsonl),
            "candidates_path": str(candidates_json),
            "moments_path": str(moments_path)
        }
