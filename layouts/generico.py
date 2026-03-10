import re

from extractors.field_parser import (
    empty_record,
    extract_document,
    extract_money,
    first_match,
    line_after_label,
    section_between,
)
from layouts.base import BaseLayout


class GenericLayout(BaseLayout):
    name = "generico"

    @classmethod
    def detect(cls, text: str) -> bool:
        return True

    @classmethod
    def extract(cls, text: str):
        data = empty_record()

        data["numero_nota"] = first_match(
            text,
            [
                r"(?:numero|n\.?\s*da\s*nota|nota\s*fiscal)\s*[:\-#]?\s*(\d+)",
                r"nfs-e\s*(?:n[ºo°]\s*)?(\d{3,})",
            ],
        )
        data["serie"] = first_match(text, [r"serie\s*[:\-]?\s*([\w\-]+)"])
        data["codigo_verificacao"] = first_match(
            text,
            [
                r"codigo\s+de\s+verificacao\s*[:\-]?\s*([\w\-]+)",
                r"verificacao\s*[:\-]?\s*([\w\-]+)",
                r"cod\.?\s*verifica[çc][ãa]o\s*[:\-]?\s*([\w\-]+)",
            ],
        )
        data["data_emissao"] = first_match(
            text,
            [r"data\s+de\s+emissao\s*[:\-]?\s*(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})"],
        )
        data["competencia"] = first_match(
            text,
            [r"competencia\s*[:\-]?\s*(\d{1,2}[\/\-]\d{2,4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})"],
        )

        data["prestador_razao_social"] = first_match(
            text,
            [r"prestador(?:\s+de\s+servicos?)?\s*[:\-]?\s*(.+)", r"razao\s+social\s+prestador\s*[:\-]?\s*(.+)"],
        )
        data["prestador_cnpj"] = first_match(
            text,
            [r"cnpj\s+(?:do\s+)?prestador\s*[:\-]?\s*([\d\.\-/]+)", r"prestador[\s\S]{0,120}?cnpj\s*[:\-]?\s*([\d\.\-/]+)"],
        )
        data["prestador_inscricao_municipal"] = first_match(
            text,
            [r"inscricao\s+municipal\s+(?:do\s+)?prestador\s*[:\-]?\s*([\w\-\.\/]+)"],
        )
        data["prestador_endereco"] = line_after_label(text, "Endereco do Prestador")
        data["prestador_municipio"] = first_match(text, [r"municipio\s+do\s+prestador\s*[:\-]?\s*([A-Za-z\s]+)"])
        data["prestador_uf"] = first_match(text, [r"uf\s+do\s+prestador\s*[:\-]?\s*([A-Z]{2})"])

        data["tomador_razao_social"] = first_match(
            text,
            [r"tomador(?:\s+de\s+servicos?)?\s*[:\-]?\s*(.+)", r"razao\s+social\s+tomador\s*[:\-]?\s*(.+)"],
        )
        data["tomador_cpf_cnpj"] = first_match(
            text,
            [r"(?:cpf|cnpj)\s+(?:do\s+)?tomador\s*[:\-]?\s*([\d\.\-/]+)", r"tomador[\s\S]{0,120}?(?:cpf|cnpj)\s*[:\-]?\s*([\d\.\-/]+)"],
        )
        data["tomador_inscricao_municipal"] = first_match(
            text,
            [r"inscricao\s+municipal\s+(?:do\s+)?tomador\s*[:\-]?\s*([\w\-\.\/]+)"],
        )
        data["tomador_endereco"] = line_after_label(text, "Endereco do Tomador")
        data["tomador_municipio"] = first_match(text, [r"municipio\s+do\s+tomador\s*[:\-]?\s*([A-Za-z\s]+)"])
        data["tomador_uf"] = first_match(text, [r"uf\s+do\s+tomador\s*[:\-]?\s*([A-Z]{2})"])

        desc = section_between(text, r"descricao\s+dos?\s+servicos?", [r"valor\s+total", r"valores", r"iss", r"informacoes\s+adicionais"])
        data["descricao_servico"] = re.sub(r"\s+", " ", desc)
        data["codigo_servico"] = first_match(text, [r"codigo\s+do\s+servico\s*[:\-]?\s*([\w\-\.]+)"])
        data["item_lista_servico"] = first_match(
            text,
            [
                r"item\s+da\s+lista\s+de\s+servico\s*[:\-]?\s*([\w\-\.]+)",
                r"item\s+da\s+lista\s*[:\-]?\s*([\w\-\.]+)",
            ],
        )
        data["cnae"] = first_match(text, [r"cnae\s*[:\-]?\s*([\w\-\.]+)"])
        data["municipio_incidencia"] = first_match(text, [r"municipio\s+de\s+incidencia\s*[:\-]?\s*(.+)"])
        data["local_prestacao"] = first_match(text, [r"local\s+da\s+prestacao\s*[:\-]?\s*(.+)"])

        data["valor_bruto"] = extract_money(text, ["valor bruto", "valor total da nota", "valor dos servicos"])
        data["base_calculo"] = extract_money(text, ["base de calculo"])
        data["aliquota_iss"] = first_match(text, [r"aliquota\s+iss\s*[:\-]?\s*([\d\.,]+%?)"])
        data["valor_iss"] = extract_money(text, ["valor iss", "iss"])
        data["valor_liquido"] = extract_money(text, ["valor liquido", "valor liquido da nota"])
        data["desconto_incondicionado"] = extract_money(text, ["desconto incondicionado"])
        data["desconto_condicionado"] = extract_money(text, ["desconto condicionado"])
        data["valor_inss"] = extract_money(text, ["inss"])
        data["valor_ir"] = extract_money(text, ["ir", "irrf"])
        data["valor_csll"] = extract_money(text, ["csll"])
        data["valor_cofins"] = extract_money(text, ["cofins"])
        data["valor_pis"] = extract_money(text, ["pis"])
        data["valor_cpp"] = extract_money(text, ["cpp"])
        data["outras_retencoes"] = extract_money(text, ["outras retencoes", "outras retencoes federais"])
        data["iss_retido"] = first_match(text, [r"iss\s+retido\s*[:\-]?\s*(sim|nao|s|n)"])

        data["natureza_operacao"] = first_match(text, [r"natureza\s+da\s+operacao\s*[:\-]?\s*(.+)"])
        data["regime_especial_tributacao"] = first_match(text, [r"regime\s+especial\s+de\s+tributacao\s*[:\-]?\s*(.+)"])
        data["optante_simples_nacional"] = first_match(text, [r"optante\s+simples\s+nacional\s*[:\-]?\s*(sim|nao|s|n)"])
        data["observacoes"] = first_match(text, [r"observacoes?\s*[:\-]?\s*([\s\S]+)$"])
        data["chave_unica"] = first_match(text, [r"chave\s+(?:unica|de\s+acesso)\s*[:\-]?\s*([\w\-]+)"])

        # fallbacks genericos por label isolado
        data["prestador_cnpj"] = data["prestador_cnpj"] or extract_document(text, "CNPJ")

        return data
