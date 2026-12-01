# ================================================================
# File: document_processor.py
#
# Purpose:
# Handles processing of uploaded documents for the RAG pipeline.
#
# Responsibilities:
# - Extract text from PDF documents.
# - Clean and prepare extracted text.
# - Later, split text into chunks.
# - Prepare documents for embedding and vector storage.
#
# This separates document-processing logic from API route logic.
# ================================================================


import base64
import os
import pymupdf
from langchain_core.messages import HumanMessage
from langchain_text_splitters import RecursiveCharacterTextSplitter

from services.llm_service import llm

# A page with fewer characters than this is treated as "scanned".
MIN_TEXT_CHARS = 30
# Render scale: 2.0 = 144 dpi. Good balance of OCR quality vs size.
OCR_ZOOM = 2.0


def ocr_page_image(png_bytes: bytes) -> str:
    """Send one page image to Gemini and return the text it reads."""
    b64 = base64.b64encode(png_bytes).decode("utf-8")
    message = HumanMessage(content=[
        {
            "type": "text",
            "text": (
                "Transcribe all text on this page exactly as written. "
                "Keep tables as simple rows. If there is a chart or diagram, "
                "add one line starting with 'Figure:' describing it. "
                "Return only the content, no commentary."
            ),
        },
        {"type": "image_url", "image_url": f"data:image/png;base64,{b64}"},
    ])
    try:
        content = llm.invoke([message]).content
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        return content.strip()
    except Exception as e:
        print(f"OCR failed for a page: {e}")
        return ""


def extract_text_from_pdf(file_path: str) -> str:
    text = ""
    with pymupdf.open(file_path) as document:
        for page in document:
            page_text = page.get_text()
            if len(page_text.strip()) < MIN_TEXT_CHARS:
                pix = page.get_pixmap(matrix=pymupdf.Matrix(OCR_ZOOM, OCR_ZOOM))
                page_text = ocr_page_image(pix.tobytes("png"))
            text += page_text + "\n"
    return text

def chunk_text(text: str) -> list[str]:
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200
    )

    chunks = text_splitter.split_text(text)

    return chunks


IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
TEXT_EXTS = {".txt", ".md"}
PDF_EXTS = {".pdf"}
ALLOWED_EXTS = IMAGE_EXTS | TEXT_EXTS | PDF_EXTS


def extract_text(file_path: str) -> str:
    """Pick the right reader based on the file extension."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext in PDF_EXTS:
        return extract_text_from_pdf(file_path)
    if ext in TEXT_EXTS:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    if ext in IMAGE_EXTS:
        with open(file_path, "rb") as f:
            return ocr_page_image(f.read())
    raise ValueError(f"Unsupported file type: {ext}")