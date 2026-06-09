"""SEO Metadata Generator for YouTube Shorts"""
import json
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class SEOGenerator:
    def __init__(self, llm_provider):
        """
        Args:
            llm_provider: Instance of LLMProvider (Groq, Gemini, Local, etc)
        """
        self.provider = llm_provider

    def generate(self, transcript_text: str, context: str = "") -> Dict[str, Any]:
        """
        Generate SEO metadata from transcript.
        
        Returns:
            dict: {
                "title": "Viral Title #shorts",
                "description": "Engaging description...",
                "tags": ["tag1", "tag2"]
            }
        """
        if not transcript_text:
            return {}

        prompt = f"""
        You are a YouTube Shorts viral growth expert.
        Generate HIGHLY ENGAGING metadata for a short video based on this transcript:
        
        TRANSCRIPT:
        "{transcript_text[:1500]}"
        
        CONTEXT: {context}
        
        Requirements:
        1. TITLE: < 60 chars, MUST be clickbait/curiosity inducing. Include #shorts.
        2. DESCRIPTION: 2-3 sentences summary + Call to Action. Include 3 relevant hashtags.
        3. TAGS: 5-8 relevant comma-separated tags.
        
        OUTPUT FORMAT (JSON ONLY):
        {{
            "title": "...",
            "description": "...",
            "tags": ["..."]
        }}
        """
        
        try:
            # Reuse provider's generate method if available, or call API directly
            # Assuming provider has a generic 'chat' or 'generate' method
            # If not, we might need to adapt based on provider type.
            # Checking LLMProvider interface...
            
            # Most providers in bmad have `_generate` or similar, but interface varies.
            # LocalProvider mocks it. Groq/Gemini have specific implementations for `get_ranked_moments`.
            # We need a generic generation method.
            
            if hasattr(self.provider, "generate_text"):
                response = self.provider.generate_text(prompt)
            elif hasattr(self.provider, "chat"):
                 response = self.provider.chat([{"role": "user", "content": prompt}])
            else:
                # Fallback implementation if provider doesn't support generic text gen
                # We can try to use the client directly if exposed
                if hasattr(self.provider, "client"):
                    # Quick adapter for Groq/OpenAI style
                    if "Groq" in self.provider.__class__.__name__:
                         chat_completion = self.provider.client.chat.completions.create(
                            messages=[{"role": "user", "content": prompt}],
                            model=self.provider.model, 
                            response_format={"type": "json_object"}
                         )
                         response = chat_completion.choices[0].message.content
                    elif "Gemini" in self.provider.__class__.__name__:
                         # Gemini implementation
                         resp = self.provider.model.generate_content(prompt)
                         response = resp.text
                    else:
                        return {"error": "Provider does not support text generation"}
                elif hasattr(self.provider, "generate_content"):
                    # Generic provider support (like GeminiCliProvider)
                    response = self.provider.generate_content(prompt)
                    if hasattr(response, 'text'): response = response.text
                    if not isinstance(response, str): response = str(response)
                else:
                     return {"error": "Provider interface incompatible"}
            
            # Parse JSON
            try:
                # Clean markdown code blocks if any
                clean_json = response.replace("```json", "").replace("```", "").strip()
                data = json.loads(clean_json)
                return data
            except json.JSONDecodeError:
                logger.warning(f"Failed to parse SEO JSON: {response[:100]}...")
                return {"title": "Error Generating Title #shorts", "description": response[:200], "tags": []}
                
        except Exception as e:
            logger.error(f"SEO Generation failed: {e}")
            return {}
