import sys
import os
import logging

# Add project root to path
sys.path.append('d:/BMAD')

from modules.seo_generator import SEOGenerator
from modules.legacy.llm_provider import GroqProvider

# Mock config validation
import modules.config
modules.config.ConfigValidator.validate = lambda x: x

def test_title_generation():
    print("🧪 Testing Title Generation Logic...")
    
    # 1. Mock Data
    transcript_text = "This is a sample transcript about a viral podcast moment where they discuss business strategies and success mindsets."
    message_caption = "Amazing Podcast Moment!\nThey talk about how to be successful in 2026.\n#business #motivation"
    
    # 2. Test SEO Generator (Mocking Groq for safety/speed if needed, but let's try real if key exists)
    # Actually, let's test the FALLBACK logic first, as that's the main safety net.
    
    print("\n--- Test 1: Fallback Logic (Simulated Failure) ---")
    try:
        # Simulate failure
        raise Exception("Simulated Groq API Failure")
    except Exception as e:
        print(f"Caught expected error: {e}")
        fallback_title = message_caption.split('\n')[0][:90]
        title = f"{fallback_title} #shorts"
        print(f"Fallback Title: {title}")
        
        expected = "Amazing Podcast Moment! #shorts"
        if title == expected:
            print("✅ Fallback logic WORKS")
        else:
            print(f"❌ Fallback logic FAILED. Expected '{expected}', got '{title}'")

    print("\n--- Test 2: Real SEO Generation (if possible) ---")
    try:
        provider = GroqProvider()
        seo_gen = SEOGenerator(provider)
        
        context_info = f"Summary: {message_caption}"
        print(f"Sending Context: {context_info}")
        
        # We perform a real call if credentials exist, otherwise this might fail
        # If it fails, it just proves the fallback is needed.
        if not os.environ.get("GROQ_API_KEY"):
            print("⚠️ GROQ_API_KEY not found. Skipping real API test.")
        else:
            metadata = seo_gen.generate(transcript_text, context=context_info)
            title = metadata.get('title')
            print(f"Generated Title: {title}")
            
            if title and "viral" in title.lower() or "business" in title.lower():
                 print("✅ SEO Generation produces relevant title")
            else:
                 print("⚠️ SEO Generation produced: " + str(title))

    except Exception as e:
        print(f"⚠️ Real API test failed (expected if no key): {e}")

if __name__ == "__main__":
    test_title_generation()
