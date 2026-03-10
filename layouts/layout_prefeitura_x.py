import re

from extractors.field_parser import empty_record
from layouts.base import BaseLayout


def _first(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            return (match.group(1) or "").strip()
    return ""


def _section(text, start_pattern, end_pattern):
    match = re.search(start_pattern + r"(.*?)" + end_pattern, text, re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""


def _section_any(text, start_patterns, end_patterns):
    start_match = None
    for start_pattern in start_patterns:
        start_match = re.search(start_pattern, text, re.IGNORECASE | re.DOTALL)
        if start_match:
            break
    if not start_match:
        return ""

    fragment = text[start_match.end() :]
    end_positions = []
    for end_pattern in end_patterns:
        end_match = re.search(end_pattern, fragment, re.IGNORECASE | re.DOTALL)
        if end_match:
            end_positions.append(end_match.start())

    if end_positions:
        fragment = fragment[: min(end_positions)]
    return fragment.strip()


def _normalize_competencia(raw):
    token = (raw or "").strip()
    if re.fullmatch(r"\d{6}", token):
        return f"{token[:2]}/{token[2:]}"
    return token


def _extract_tax_row(text):
    row = _first(
        text,
        [
            r"INSS\s*\(R\$\).*?PIS/PASEP\s*\(R\$\).*?\n\s*([^\n]+)",
            r"INSS\s*\(R\$\).*?IPI\s*\(R\$\).*?\n\s*([^\n]+)",
        ],
    )
    if not row:
        return {}

    values = re.findall(r"\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|\-|\*", row)
    if len(values) < 5:
        return {}

    return {
        "valor_inss": values[0],
        "valor_ir": values[1],
        "valor_csll": values[2],
        "valor_cofins": values[3],
        "valor_pis": values[4],
    }


def _extract_base_aliquota_iss(text):
    row = _first(
        text,
        [
            r"Valor Total das Dedu[çc][õo]es\s*\(R\$\).*?Base de C[áa]lculo\s*\(R\$\).*?\n\s*([^\n]+)",
        ],
    )
    if not row:
        return {}

    # Exemplo esperado: 0,00 7.553,04 2,90% 219,03 0,00
    nums = re.findall(r"\d{1,3}(?:\.\d{3})*,\d{2}%?|\d+,\d{2}%?|\*|\-", row)
    if len(nums) < 4:
        return {}

    return {
        "base_calculo": nums[1] if len(nums) > 1 else "",
        "aliquota_iss": nums[2] if len(nums) > 2 else "",
        "valor_iss": nums[3] if len(nums) > 3 else "",
        "desconto_incondicionado": nums[0] if len(nums) > 0 else "",
    }


class PrefeituraXLayout(BaseLayout):
    name = "prefeitura_x"

    KEYWORDS = [
        "prefeitura do município de são paulo",
        "prefeitura do municipio de sao paulo",
        "secretaria municipal da fazenda",
        "nota fiscal eletrônica de serviços - nfs-e",
        "nota fiscal eletronica de servicos - nfs-e",
    ]

    @classmethod
    def detect(cls, text: str) -> bool:
        lowered = text.lower()
        if any(keyword in lowered for keyword in cls.KEYWORDS):
            return True

        structural_tokens = [
            re.search(r"prestador\s+de\s+servi", lowered),
            re.search(r"tomador\s+de\s+servi", lowered),
            re.search(r"(discrimina[çc][ãa]o|descri[çc][ãa]o)\s+de\s+servi", lowered),
            re.search(r"(c[óo]digo\s+de\s+verifica[çc][ãa]o|n[úu]mero\s+da\s+nota|nfs-e)", lowered),
        ]
        return all(structural_tokens)

    @classmethod
    def extract(cls, text: str):
        data = empty_record()

        data["numero_nota"] = _first(
            text,
            [
                r"N[úu]mero da Nota\s*[\r\n]+(?:[^\n]*\n){0,3}\s*([0-9]{4,})",
                r"N[úu]mero da Nota\s*([0-9]{4,})",
                r"NFS-e\s*(?:N[ºo°]\s*)?([0-9]{4,})",
            ],
        )
        data["data_emissao"] = _first(
            text,
            [
                r"Data e Hora de Emiss[ãa]o\s*([0-9]{2}/[0-9]{2}/[0-9]{4})",
                r"Data de Emiss[ãa]o\s*[:\-]?\s*([0-9]{2}/[0-9]{2}/[0-9]{4})",
            ],
        )
        data["codigo_verificacao"] = _first(
            text,
            [
                r"C[óo]digo de Verifica[çc][ãa]o\s*(?:RPS[^\n]*\s)?([A-Z0-9]{4,}-[A-Z0-9]{4,})",
                r"C[óo]digo de Verifica[çc][ãa]o\s*([A-Z0-9\-]{6,})",
            ],
        )

        rps_match = re.search(r"RPS\s*N[ºo]\s*([0-9]+)\s*S[ée]rie\s*([A-Za-z0-9]+)", text, re.IGNORECASE)
        if rps_match:
            data["serie"] = (rps_match.group(2) or "").strip()

        data["competencia"] = _normalize_competencia(
            _first(
                text,
                [
                    r"compet[eê]ncia\s*([0-9]{2}/[0-9]{4}|[0-9]{6})",
                    r"REFERENTE:\s*([A-Za-z]+)",
                ],
            )
        )

        data["chave_unica"] = _first(text, [r"\b(\d{8}u\d{14}i\d{14})\b"])

        prestador = _section_any(
            text,
            [r"PRESTADOR DE SERVI[ÇC]OS", r"DADOS DO PRESTADOR", r"PRESTADOR"],
            [r"TOMADOR DE SERVI[ÇC]OS", r"DADOS DO TOMADOR", r"TOMADOR", r"DISCRIMINA[ÇC][ÃA]O DE SERVI[ÇC]OS"],
        )
        data["prestador_cnpj"] = _first(prestador, [r"CPF/CNPJ:\s*([\d\.\-/]+)"])
        data["prestador_inscricao_municipal"] = _first(prestador, [r"Inscri[çc][ãa]o Municipal:\s*([\d\.\-/]+)"])
        data["prestador_razao_social"] = _first(prestador, [r"Nome/Raz[ãa]o Social:\s*(.+)"])
        data["prestador_endereco"] = _first(prestador, [r"Endere[çc]o:\s*(.+)"])
        data["prestador_municipio"] = _first(prestador, [r"Munic[íi]pio:\s*(.+?)\s+UF:"])
        data["prestador_uf"] = _first(prestador, [r"UF:\s*([A-Z]{2})"])

        tomador = _section_any(
            text,
            [r"TOMADOR DE SERVI[ÇC]OS", r"DADOS DO TOMADOR", r"TOMADOR"],
            [
                r"INTERMEDI[ÁA]RIO DE SERVI[ÇC]OS",
                r"DISCRIMINA[ÇC][ÃA]O DE SERVI[ÇC]OS",
                r"DESCRI[ÇC][ÃA]O DOS SERVI[ÇC]OS",
                r"C[ÓO]DIGO DO SERVI[ÇC]O",
                r"VALOR TOTAL DO SERVI[ÇC]O",
            ],
        )
        data["tomador_cpf_cnpj"] = _first(tomador, [r"CPF/CNPJ:\s*([\d\.\-/]+)"])
        data["tomador_inscricao_municipal"] = _first(tomador, [r"Inscri[çc][ãa]o Municipal:\s*([\d\.\-/]+)"])
        data["tomador_razao_social"] = _first(tomador, [r"Nome/Raz[ãa]o Social:\s*(.+)"])
        data["tomador_endereco"] = _first(tomador, [r"Endere[çc]o:\s*(.+)"])
        data["tomador_municipio"] = _first(tomador, [r"Munic[íi]pio:\s*(.+?)\s+UF:"])
        data["tomador_uf"] = _first(tomador, [r"UF:\s*([A-Z]{2})"])

        data["descricao_servico"] = _section_any(
            text,
            [r"DISCRIMINA[ÇC][ÃA]O DE SERVI[ÇC]OS", r"DESCRI[ÇC][ÃA]O DOS SERVI[ÇC]OS"],
            [r"VALOR TOTAL DO SERVI[ÇC]O", r"C[ÓO]DIGO DO SERVI[ÇC]O", r"ISS", r"OUTRAS INFORMA[ÇC][ÕO]ES"],
        )
        data["codigo_servico"] = _first(
            text,
            [
                r"C[óo]digo do Servi[çc]o\s*\n\s*([0-9]{3,6})",
                r"C[óo]digo do Servi[çc]o\s*[:\-]?\s*([0-9]{3,6})",
            ],
        )
        data["item_lista_servico"] = data["codigo_servico"]

        data["valor_bruto"] = _first(text, [r"VALOR TOTAL DO SERVI[ÇC]O\s*=\s*R\$\s*([\d\.\,]+)"])

        taxes = _extract_tax_row(text)
        data.update(taxes)

        calc = _extract_base_aliquota_iss(text)
        for key, val in calc.items():
            if val and val != "*":
                data[key] = val

        if not data["valor_iss"]:
            data["valor_iss"] = _first(text, [r"RETENCAO\s*-\s*ISS\s*[\d\.,]+%\s*R\$\s*([\d\.,]+)"])
        if not data["aliquota_iss"]:
            data["aliquota_iss"] = _first(text, [r"RETENCAO\s*-\s*ISS\s*([\d\.,]+%)"])
        if not data["base_calculo"]:
            data["base_calculo"] = _first(text, [r"RETENCAO\s*-\s*ISS\s*[\d\.,]+%\s*R\$\s*[\d\.,]+\s*BASE CAL\s*R\$\s*([\d\.,]+)"])

        data["municipio_incidencia"] = _first(text, [r"Munic[íi]pio de Presta[çc][ãa]o do Servi[çc]o.*?\n\s*([^\n]+)"])
        data["local_prestacao"] = data["municipio_incidencia"]
        if data["local_prestacao"] in {"-", ""}:
            data["local_prestacao"] = data["tomador_municipio"]

        if re.search(r"ser[aá]\s+RETIDO", text, re.IGNORECASE) or re.search(r"RETENCAO\s*-\s*ISS", text, re.IGNORECASE):
            data["iss_retido"] = "Sim"
        else:
            data["iss_retido"] = "Nao"

        data["regime_especial_tributacao"] = _first(text, [r"Documento emitido por\s*(ME ou EPP optante pelo Simples Nacional)"])
        data["optante_simples_nacional"] = "Sim" if re.search(r"optante pelo Simples Nacional", text, re.IGNORECASE) else "Nao"
        data["observacoes"] = _first(text, [r"OUTRAS INFORMA[ÇC][ÕO]ES\s*([\s\S]+)$"])

        return data
