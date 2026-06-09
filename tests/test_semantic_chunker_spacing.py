from modules.semantic_chunker import SemanticChunker


def test_finalize_chunk_joins_tokens_with_spaces_when_needed():
    c = SemanticChunker()
    chunks = []
    words = [
        {"word": "Halo", "start": 0.0, "end": 0.2},
        {"word": "guys", "start": 0.2, "end": 0.4},
        {"word": "!", "start": 0.4, "end": 0.5},
    ]
    c._finalize_chunk(chunks, words)
    assert chunks[0]["text"].startswith("Halo guys")


def test_finalize_chunk_preserves_whisper_leading_space_tokens():
    c = SemanticChunker()
    chunks = []
    words = [
        {"word": "Halo", "start": 0.0, "end": 0.2},
        {"word": " guys", "start": 0.2, "end": 0.4},
        {"word": "!", "start": 0.4, "end": 0.5},
    ]
    c._finalize_chunk(chunks, words)
    assert chunks[0]["text"] == "Halo guys !" or chunks[0]["text"].startswith("Halo guys")
