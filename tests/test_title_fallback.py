def generate_title_logic(transcript_text, seo_enabled=True, mock_groq_fail=False):
    """
    Replicates the exact logic in telegram_service.py for title generation,
    but without logging calls to avoid thread contention in test output.
    """
    title = ""
    # message_caption = "Original Message Caption (Summary)"
    
    # 1. Groq / SEO Generation Sim
    if seo_enabled:
        try:
            if mock_groq_fail:
                raise Exception("Simulated Groq API Failure")
            title = "" # Simulate empty return
            if not title:
                raise ValueError("Empty title from SEO generator")
        except Exception as e:
            pass # Catch silently for test
            
    # 2. Fallback Logic (The Code I Added)
    if not title:
        # 1. Try to use Transcript (First sentence/phrase)
        if transcript_text and len(transcript_text) > 5:
            clean_text = transcript_text.replace('\n', ' ').strip()
            # simple truncation to ~60 chars or first punctuation
            fallback_title = clean_text[:60]
            if '.' in fallback_title:
                fallback_title = fallback_title.split('.')[0]
        else:
            # 2. Generic Fallback
            fallback_title = "Viral Video Moment"
        
        title = f"{fallback_title} #shorts"
    
    return title

print("TEST_1_transcript='This is a funny moment. Hahaha.'")
print(f"RESULT_1='{generate_title_logic('This is a funny moment. Hahaha.', mock_groq_fail=True)}'")

print("TEST_2_transcript=''")
print(f"RESULT_2='{generate_title_logic('', mock_groq_fail=True)}'")

print("TEST_3_transcript='Hi'")
print(f"RESULT_3='{generate_title_logic('Hi', mock_groq_fail=True)}'")
