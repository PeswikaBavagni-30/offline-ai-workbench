import os

SUPPORTED_EXTENSIONS = (".pdf", ".txt", ".md")


def extract_text(path: str) -> str:
    """Extract plain text from a PDF, .txt or .md file."""
    extension = os.path.splitext(path)[1].lower()
    if extension == ".pdf":
        import fitz  # PyMuPDF

        with fitz.open(path) as document:
            return "\n".join(page.get_text() for page in document)
    if extension in (".txt", ".md"):
        with open(path, "r", encoding="utf-8", errors="replace") as file:
            return file.read()
    raise ValueError(
        f"Unsupported file type '{extension}'. Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
    )
