def create_chunks(text: str, chunk_size: int = 1000, overlap: int = 150) -> list[str]:
    """Split text into ~chunk_size character chunks with overlap.

    Chunks end at a paragraph, sentence or word boundary when one is close to
    the limit, so sentences are not cut in half, and consecutive chunks share
    ``overlap`` characters so context spanning a boundary is not lost.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    overlap = max(0, min(overlap, chunk_size // 2))

    text = (text or "").strip()
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            window = text[start:end]
            for separator in ("\n\n", ". ", "\n", " "):
                cut = window.rfind(separator)
                if cut >= chunk_size // 2:
                    end = start + cut + len(separator)
                    break
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks
