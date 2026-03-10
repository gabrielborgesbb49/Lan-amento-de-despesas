import re
from datetime import datetime
from decimal import Decimal, InvalidOperation


BOOLEAN_MAP = {
    "s": "Sim",
    "sim": "Sim",
    "y": "Sim",
    "yes": "Sim",
    "n": "Nao",
    "nao": "Nao",
    "no": "Nao",
}

DATE_PATTERNS = [
    "%d/%m/%Y",
    "%d/%m/%y",
    "%d-%m-%Y",
    "%d-%m-%y",
    "%Y-%m-%d",
]

VALUE_FIELDS = {
    "valor_bruto",
    "base_calculo",
    "aliquota_iss",
    "valor_iss",
    "valor_liquido",
    "desconto_incondicionado",
    "desconto_condicionado",
    "valor_inss",
    "valor_ir",
    "valor_csll",
    "valor_cofins",
    "valor_pis",
    "valor_cpp",
    "outras_retencoes",
}

DATE_FIELDS = {"data_emissao", "competencia"}
DOCUMENT_FIELDS = {"prestador_cnpj", "tomador_cpf_cnpj"}
BOOLEAN_FIELDS = {"iss_retido", "optante_simples_nacional"}


def normalize_record(record: dict) -> dict:
    normalized = dict(record)

    for field in DATE_FIELDS:
        normalized[field] = normalize_date(normalized.get(field, ""))

    for field in DOCUMENT_FIELDS:
        normalized[field] = normalize_document(normalized.get(field, ""))

    for field in VALUE_FIELDS:
        as_percent = field == "aliquota_iss"
        normalized[field] = normalize_decimal(normalized.get(field, ""), as_percent=as_percent)

    for field in BOOLEAN_FIELDS:
        normalized[field] = normalize_boolean(normalized.get(field, ""))

    for key, value in normalized.items():
        if isinstance(value, str):
            normalized[key] = re.sub(r"\s+", " ", value).strip()

    return normalized


def normalize_date(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""

    if re.fullmatch(r"\d{2}/\d{4}", value):
        return value

    if re.fullmatch(r"\d{2}-\d{4}", value):
        return value.replace("-", "/")

    for fmt in DATE_PATTERNS:
        try:
            dt = datetime.strptime(value, fmt)
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            continue

    return value


def normalize_document(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 14:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return value.strip() if value else ""


def normalize_decimal(value: str, as_percent: bool = False) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""

    raw = raw.replace("R$", "").replace("%", "").strip()
    raw = raw.replace(".", "").replace(",", ".") if "," in raw else raw
    raw = re.sub(r"[^\d\.-]", "", raw)

    if not raw:
        return ""

    try:
        dec = Decimal(raw)
    except InvalidOperation:
        return value

    if as_percent:
        return f"{dec:.4f}"
    return f"{dec:.2f}"


def normalize_boolean(value: str) -> str:
    token = (value or "").strip().lower()
    return BOOLEAN_MAP.get(token, value.strip() if value else "")
