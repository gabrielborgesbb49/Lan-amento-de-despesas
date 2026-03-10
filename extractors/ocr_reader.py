import io
import logging

import pytesseract
from PIL import Image

from extractors.pdf_reader import render_pdf_to_images

LOGGER = logging.getLogger(__name__)


def read_pdf_with_ocr(file_path: str, lang: str = "por") -> str:
    pages_text = []
    for page_num, pix in render_pdf_to_images(file_path):
        image = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(image, lang=lang)
        if text:
            pages_text.append(text)
        LOGGER.debug("OCR page %s complete for %s", page_num + 1, file_path)
    return "\n".join(pages_text)
