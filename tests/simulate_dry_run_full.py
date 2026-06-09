import sys
import os
import logging
import time

# Add project root to path
sys.path.append('d:/BMAD')

# Mock Logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("TestSimulation")

# Mock Deps
from modules.seo_generator import SEOGenerator
from modules.legacy.llm_provider import GroqProvider

# Mock Config (matches app_config.yaml structure)
config = {
    "youtube": {
        "seo_generation": {"enabled": True}, 
        "privacy_status": "public"
    }
}

def simulate_upload_worker(job_dir, clip_idx, message_caption):
    print("\n--- 🎬 STARTING UPLOAD SIMULATION ---")
    print(f"Job Dir: {job_dir}")
    print(f"Caption Context: {message_caption}")

    # 1. Load Transcript (Mock)
    transcript_text = "This is a transcript about viral marketing strategies. Key takeaway is consistency."
    print(f"Loaded Transcript: {transcript_text[:50]}...")

    # 2. Generate Title
    seo_enabled = config.get("youtube", {}).get("seo_generation", {}).get("enabled", True)
    
    # Default description & tags
    description = "Viral moment from podcast! #shorts #viral"
    
    if seo_enabled:
        try:
            logger.info("Generating title with Groq...")
            # We will try real provider if key exists, else mock
            if os.environ.get("GROQ_API_KEY"):
                provider = GroqProvider()
                seo_gen = SEOGenerator(provider)
                context_info = f"Summary: {message_caption}"
                metadata = seo_gen.generate(transcript_text, context=context_info)
                title = metadata.get('title')
            else:
                raise Exception("No API Key (Simulated)")
                
            if not title: raise ValueError("Empty title")
            logger.info(f"Groq title: {title}")
            
        except Exception as e:
            logger.warning(f"Groq title generation failed: {e}. Using smart fallback.")
            fallback_title = message_caption.split('\n')[0][:90]
            title = f"{fallback_title} #shorts"
    else:
        logger.info("SEO disabled, using fallback")
        fallback_title = message_caption.split('\n')[0][:90]
        title = f"{fallback_title} #shorts"

    # 3. Simulate Upload (The Fix)
    print("\n---------------------------------------------------")
    logger.info(f"🧪 DRY RUN: Skipping actual upload.")
    logger.info(f"   Title: {title}")
    logger.info(f"   Desc:  {description}")
    print("---------------------------------------------------")
    
    time.sleep(1)
    return {
        'success': True,
        'video_id': 'TEST_VIDEO_ID',
        'url': 'https://youtube.com/shorts/TEST_VIDEO_ID'
    }

if __name__ == "__main__":
    # Test Data
    caption = "Strategies for Viral Growth in 2026\nLearn how to grow fast!"
    result = simulate_upload_worker("d:/BMAD/runtime/jobs/test_job", 1, caption)
    
    if result['success'] and result['video_id'] == 'TEST_VIDEO_ID':
        print("\n✅ SIMULATION SUCCESS: Upload skipped, Mock ID returned.")
    else:
        print("\n❌ SIMULATION FAILED")
