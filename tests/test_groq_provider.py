import os
import pytest
from modules.legacy.llm_provider import GroqProvider
from dotenv import load_dotenv, find_dotenv

# Ensure env is loaded before tests
load_dotenv(find_dotenv(usecwd=True))

def test_groq_connection():
    """Test Groq API connection works."""
    provider = GroqProvider()
    assert provider.validate_connection() == True

def test_groq_ranking():
    """Test Groq can rank 15 candidates."""
    provider = GroqProvider()
    candidates = [
        {"id": i, "timestamp": i*60, "transcript": f"This is candidate number {i} which has some interesting content about validation."}
        for i in range(15)
    ]
    config = {"moment_selection": {"provider": "groq"}}
    
    result = provider.get_ranked_moments(candidates, config)
    assert len(result) == 15
    # Check if sorted DESC by score (result[0] >= result[-1])
    # Note: Groq might return same scores, so >= is safer than >
    assert result[0]['score'] >= result[-1]['score']
    assert all('reason' in r for r in result)

def test_groq_cost():
    """Test Groq reports $0 cost."""
    provider = GroqProvider()
    cost = provider.estimate_cost()
    assert cost == 0.0
