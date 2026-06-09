
import re
from pathlib import Path

file_path = Path(r"d:\BMAD\modules\llm_provider.py")
content = file_path.read_text(encoding="utf-8")

# 1. Update LLMProvider base class
base_class_pattern = r"(def get_semantic_segments.*?:.*?\s+pass)"
new_base_method = """def get_semantic_segments(self, transcript_text: str, config: Dict) -> List[Dict]:
        \"\"\"Analyze full transcript to find semantic segments.\"\"\"
        pass

    def analyze_video(self, video_path: str, prompt: str) -> str:
        \"\"\"
        Analyze video directly (optional).
        Returns raw text response (likely JSON).
        \"\"\"
        raise NotImplementedError("This provider does not support video analysis.")"""

# Use regex to replace the abstract method in LLMProvider
# We look for the get_semantic_segments definition inside LLMProvider
# But duplicate definitions might exist if I messed up.
# Let's target the one inside "class LLMProvider(ABC):"
# It's abstract, so it ends with 'pass'

content = re.sub(
    r"(@abstractmethod\s+def get_semantic_segments[\s\S]*?pass)", 
    new_base_method, 
    content, 
    count=1
)

# 2. Key: Find the Start of GeminiProvider and Start of LocalProvider
# We want to replace EVERYTHING from GeminiProvider start until LocalProvider start
start_marker = "class GeminiProvider(LLMProvider):"
end_marker = "class LocalProvider(LLMProvider):"

start_idx = content.find(start_marker)
end_idx = content.find(end_marker)

if start_idx == -1 or end_idx == -1:
    print("❌ Could not find markers for replacement")
    exit(1)

new_gemini_class = """class GeminiProvider(LLMProvider):
    \"\"\"Gemini LLM provider using gemini-flash-latest.\"\"\"

    def __init__(self):
        \"\"\"Initialize Gemini provider.\"\"\"
        import os
        self.api_key = os.getenv('GEMINI_API_KEY')
        if not self.api_key:
            raise Exception("GEMINI_API_KEY not set in .env")
        
        try:
            import google.generativeai as genai
            genai.configure(api_key=self.api_key)
            self.model = genai.GenerativeModel('gemini-1.5-flash')
        except ImportError:
            raise Exception("google-generativeai package not installed. Run: pip install google-generativeai")
        
        self.cost_per_call = 0.0  # Flash is essentially free

    def get_ranked_moments(self, candidates: List[Dict], config: Dict) -> List[Dict]:
        \"\"\"Rank candidates using Gemini API.\"\"\"
        import time
        if not candidates:
            return []
        
        if len(candidates) > 15:
            candidates = candidates[:15]
        
        try:
            candidates_text = "\\n".join(
                f"ID: {c['id']}, Timestamp: {c.get('timestamp', c.get('start', 0))}s, "
                f"Transcript: {c.get('transcript', c.get('text', ''))[:100]}..."
                for c in candidates
            )
            
            prompt = f\"\"\"Rate the following video moments for viral potential (1-100 score).

{candidates_text}

Return JSON object with format:
{{\"ranked\": [{{\"id\": <id>, \"score\": <1-100>, \"reason\": \"<brief reason>\"}}, ...]}}
\"\"\"
            response = self.model.generate_content(prompt)
            return self._parse_json_response(response, candidates)
            
        except Exception as e:
            print(f"Gemini Ranking Error: {e}")
            return candidates

    def analyze_video(self, video_path: str, prompt: str) -> str:
        \"\"\"
        Uploads video to Gemini and analyzes it.
        Returns the raw response text (JSON expected).
        \"\"\"
        import google.generativeai as genai
        import time
        import logging
        logger = logging.getLogger(__name__)
        
        logger.info(f"📤 Uploading video to Gemini: {video_path}")
        try:
            video_file = genai.upload_file(path=video_path)
            logger.info(f"   File uploaded: {video_file.name}")
            
            # Wait for processing
            logger.info("   Waiting for video processing...")
            max_retries = 90 # 3 minutes max wait for ready state
            for _ in range(max_retries):
                video_file = genai.get_file(video_file.name)
                if video_file.state.name == "ACTIVE":
                    break
                if video_file.state.name == "FAILED":
                    raise ValueError(f"Video processing failed: {video_file.state.name}")
                time.sleep(2)
            else:
                raise TimeoutError("Video processing timed out")

            logger.info(f"✅ Video processed. Analyzing with Gemini...")
            
            # Create prompt with video
            # handling request_options for longer timeout (20 mins)
            response = self.model.generate_content([video_file, prompt], request_options={"timeout": 1200})
            
            return response.text
            
        except Exception as e:
            logger.error(f"Gemini Video Analysis Failed: {e}")
            raise e

    def get_semantic_segments(self, transcript_text: str, config: Dict) -> List[Dict]:
        \"\"\"Semantic segmentation using Gemini.\"\"\"
        import time
        try:
            prompt = self._build_semantic_prompt(transcript_text, config)
            response = self.model.generate_content(prompt)
            data = self._parse_semantic_response(response.text)
            return data
        except Exception as e:
            logging.getLogger(__name__).error(f"Gemini semantic analysis failed: {str(e)}")
            return []

    def generate_content(self, prompt: str) -> Any:
        \"\"\"Unified generation for Gemini.\"\"\"
        return self.model.generate_content(prompt)

    def validate_connection(self) -> bool:
        try:
            res = self.model.generate_content("Say 'OK'")
            return "ok" in res.text.lower()
        except: return False

    def estimate_cost(self) -> float:
        return 0.0

    def _parse_json_response(self, response: Any, candidates: List[Dict]) -> List[Dict]:
        import json
        import re
        text = response.text if hasattr(response, 'text') else str(response)
        try:
            text = re.sub(r'```json\s*|\s*```', '', text)
            data = json.loads(text)
            ranked = data.get('ranked', data) if isinstance(data, dict) else data
            
            id_map = {c['id']: c for c in candidates}
            final = []
            if isinstance(ranked, list):
                for item in ranked:
                    if item.get('id') in id_map:
                        c = id_map[item['id']].copy()
                        c['score'] = item.get('score', 0)
                        c['reason'] = item.get('reason', '')
                        final.append(c)
            if not final: return candidates
            final.sort(key=lambda x: x['score'], reverse=True)
            return final
        except: return candidates

    def _build_semantic_prompt(self, transcript_text: str, config: Dict) -> str:
        return f\"\"\"Analyze transcript. Find viral clips.
TRANSCRIPT:
{transcript_text[:100000]}
Return JSON list of {{start, end, score, reason, transcript}}.
\"\"\"

    def _parse_semantic_response(self, text: str) -> List[Dict]:
        import json
        import re
        try:
            text = re.sub(r'```json\s*|\s*```', '', text)
            return json.loads(text)
        except: return []

"""

# Replace the Gemini class content
content = content[:start_idx] + new_gemini_class + "\n\n" + content[end_idx:]

file_path.write_text(content, encoding="utf-8")
print("✅ Successfully patched llm_provider.py")
