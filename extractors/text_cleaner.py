import re


def normalize_whitespace(text: str) -> str:
    text = text.replace("\r", "\n")
    text = re.sub(r"[\t\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ ]{2,}", " ", text)
    return text.strip()


def normalize_for_detection(text: str) -> str:
    compact = normalize_whitespace(text)
    compact = re.sub(r"\s+", " ", compact)
    return compact.lower().strip()


def is_text_insufficient(text: str, min_chars: int = 80, min_words: int = 15) -> bool:
    clean = normalize_whitespace(text)
    if len(clean) < min_chars:
        return True
    words = re.findall(r"\b\w+\b", clean)
    return len(words) < min_words
