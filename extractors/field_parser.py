import re
from dataclasses import dataclass
from typing import Dict, Iterable, Optional


@dataclass
class ExtractionResult:
    text: str
    source: str
    used_ocr: bool = False


EMPTY_FIELDS = {
    "numero_nota": "",
    "serie": "",
    "codigo_verificacao": "",
    "data_emissao": "",
    "competencia": "",
    "prestador_razao_social": "",
    "prestador_cnpj": "",
    "prestador_inscricao_municipal": "",
    "prestador_endereco": "",
    "prestador_municipio": "",
    "prestador_uf": "",
    "tomador_razao_social": "",
    "tomador_cpf_cnpj": "",
    "tomador_inscricao_municipal": "",
    "tomador_endereco": "",
    "tomador_municipio": "",
    "tomador_uf": "",
    "descricao_servico": "",
    "codigo_servico": "",
    "item_lista_servico": "",
    "cnae": "",
    "municipio_incidencia": "",
    "local_prestacao": "",
    "valor_bruto": "",
    "base_calculo": "",
    "aliquota_iss": "",
    "valor_iss": "",
    "valor_liquido": "",
    "desconto_incondicionado": "",
    "desconto_condicionado": "",
    "valor_inss": "",
    "valor_ir": "",
    "valor_csll": "",
    "valor_cofins": "",
    "valor_pis": "",
    "valor_cpp": "",
    "outras_retencoes": "",
    "iss_retido": "",
    "natureza_operacao": "",
    "regime_especial_tributacao": "",
    "optante_simples_nacional": "",
    "observacoes": "",
    "chave_unica": "",
    "nome_arquivo_pdf": "",
    "layout_identificado": "",
    "origem_texto": "",
}


def empty_record() -> Dict[str, str]:
    return dict(EMPTY_FIELDS)


def first_match(text: str, patterns: Iterable[str], flags: int = re.IGNORECASE) -> str:
    for pattern in patterns:
        match = re.search(pattern, text, flags)
        if match:
            return (match.group(1) or "").strip()
    return ""


def section_between(text: str, start: str, end_options: Iterable[str]) -> str:
    start_match = re.search(start, text, re.IGNORECASE)
    if not start_match:
        return ""
    fragment = text[start_match.end() :]
    end_indexes = []
    for end in end_options:
        end_match = re.search(end, fragment, re.IGNORECASE)
        if end_match:
            end_indexes.append(end_match.start())
    if end_indexes:
        fragment = fragment[: min(end_indexes)]
    return fragment.strip()


def extract_money(text: str, labels: Iterable[str]) -> str:
    escaped = "|".join(re.escape(label) for label in labels)
    pattern = rf"(?:{escaped})\s*[:\-]?\s*R?\$?\s*([\d\.]+,\d{{2}}|\d+,\d{{2}}|\d+\.\d{{2}}|\d+)"
    return first_match(text, [pattern])


def extract_document(text: str, label: str) -> str:
    patterns = [
        rf"{re.escape(label)}\s*[:\-]?\s*([\d\.\-/]+)",
    ]
    return first_match(text, patterns)


def line_after_label(text: str, label: str) -> str:
    pattern = rf"{re.escape(label)}\s*[:\-]?\s*(.+)"
    return first_match(text, [pattern])


def first_or_default(value: Optional[str]) -> str:
    return (value or "").strip()
