import os
import json
import logging
import google.generativeai as genai
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

class GeminiAnalyzer:
    def __init__(self):
        # Load env from project root (BMAD/.. -> autoclip.up)
        # __file__ = BMAD/modules/gemini_analyzer.py
        # parent = modules
        # parent.parent = BMAD
        # parent.parent.parent = autoclip.up
        self.root_dir = Path(__file__).parent.parent.parent
        env_path = self.root_dir / ".env"
        
        if not env_path.exists():
             # Fallback to current dir or BMAD/
             env_path = Path(__file__).parent.parent / ".env"

        load_dotenv(env_path)
        
        self.api_key = os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            logger.error("❌ GEMINI_API_KEY not found in .env")
            self.enabled = False
        else:
            genai.configure(api_key=self.api_key)
            # Use stable alias for 1.5 Flash
            self.model = genai.GenerativeModel('gemini-flash-latest')
            self.enabled = True
            logger.info("🤖 Gemini Analyzer Initialized")

    def analyze_transcript(self, transcript_path):
        """
        Reads transcript JSON, asks Gemini for 3 viral clips.
        Returns: List of dicts {start, end, reasoning, mood}
        """
        if not self.enabled:
            return []

        path = Path(transcript_path)
        if not path.exists():
            return []
            
        try:
            # 1. Read Transcript text
            data = json.loads(path.read_text(encoding='utf-8'))
            full_text = data.get('text', '')
            
            # Fallback: Reconstruct text from segments if missing
            if not full_text and 'segments' in data:
                 full_text = " ".join([s.get('text', '').strip() for s in data['segments']])
            
            # If text is too short, skip
            
            # If text is too short, skip
            if len(full_text) < 500:
                logger.warning("⚠️ Transcript too short for AI analysis.")
                return []
                
            # 2. Construct Prompt
            prompt = f"""
            You are a Viral Content Editor. Analyze the following transcript from a video.
            Identify the TOP 3 most engaging, viral-worthy segments.
            
            Constraints:
            - Duration: 30 to 90 seconds per clip.
            - Context: Must make sense as a standalone short.
            - Content: Funny, insightful, or emotional moments.
            
            TRANSCRIPT:
            {full_text[:30000]}  # Limit token usage just in case
            
            Output strictly valid JSON list:
            [
                {{
                    "start_text": "First 5 words of start",
                    "end_text": "Last 5 words of end",
                    "reasoning": "Why this is viral",
                    "estimated_start_time": 0.0,
                    "estimated_end_time": 0.0
                }}
            ]
            If timestamps in transcript are available, use them. If only text provided above, estimate based on flow (I will align logically).
            Wait, I should provide segments with timestamps to be precise.
            Let me reformat input.
            """
            
            # REVISION: Feed 'segments' (compact) to get precise timestamps
            compact_segments = []
            for s in data.get('segments', []):
                start = float(s.get('start', 0))
                # Handle 'duration', 'dur', or existing 'end'
                duration = float(s.get('duration', s.get('dur', 0)))
                end = float(s.get('end', start + duration))
                
                compact_segments.append(f"[{start:.1f}-{end:.1f}] {s.get('text', '')}")
            
            context_str = "\n".join(compact_segments[:5000]) # Increased limit to ~5000 lines (approx 5-6 hours) for Gemini Flash
            
            final_prompt = f"""
            Analyze the following video transcript segments (Format: [Start-End] Text).
            Pick the 1 best viral short clip candidate (Limit 1 high quality clip for now).
            Target duration: 30-60 seconds.
            
            TRANSCRIPT:
            {context_str}
            
            Return JSON:
            {{
                "clips": [
                    {{
                        "start": 12.5,
                        "end": 45.0,
                        "title": "Viral Hook Title",
                        "virality_score": 95
                    }}
                ]
            }}
            """
            
            logger.info("Sending transcript to Gemini...")
            response = self.model.generate_content(final_prompt, generation_config={"response_mime_type": "application/json"})
            
            result = json.loads(response.text)
            clips = result.get('clips', [])
            logger.info(f"🤖 Gemini found {len(clips)} clips: {[c['title'] for c in clips]}")
            return clips

        except Exception as e:
            logger.error(f"❌ Gemini Analysis Failed: {e}")
            return []

if __name__ == "__main__":
    # Test
    logging.basicConfig(level=logging.INFO)
    an = GeminiAnalyzer()
    print("Analyzer ready.")
