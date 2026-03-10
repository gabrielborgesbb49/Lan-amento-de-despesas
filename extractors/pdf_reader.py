from pathlib import Path

import fitz
import pdfplumber

from extractors.field_parser import ExtractionResult


def read_pdf_native(file_path: str) -> ExtractionResult:
    text = _read_with_pdfplumber(file_path)
    if text.strip():
        return ExtractionResult(text=text, source="pdfplumber")

    text = _read_with_pymupdf(file_path)
    return ExtractionResult(text=text, source="pymupdf")


def _read_with_pdfplumber(file_path: str) -> str:
    content = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            content.append(page.extract_text() or "")
    return "\n".join(content)


def _read_with_pymupdf(file_path: str) -> str:
    content = []
    document = fitz.open(file_path)
    try:
        for page in document:
            content.append(page.get_text("text") or "")
    finally:
        document.close()
    return "\n".join(content)


def render_pdf_to_images(file_path: str, dpi: int = 220):
    zoom = dpi / 72
    matrix = fitz.Matrix(zoom, zoom)
    document = fitz.open(file_path)
    try:
        for idx, page in enumerate(document):
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            yield idx, pix
    finally:
        document.close()
