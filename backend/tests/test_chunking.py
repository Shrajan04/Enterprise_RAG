from services.document_processor import chunk_text

def test_chunk_text_splits_long_text():
    chunks = chunk_text("hello world. " * 500)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)

def test_chunk_text_empty():
    assert chunk_text("") == []