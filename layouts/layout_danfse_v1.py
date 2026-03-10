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


def _extract_city_uf(raw):
    token = (raw or "").strip()
    match = re.search(r"(.+)-([A-Z]{2})$", token)
    if not match:
        return "", ""
    return match.group(1).strip(), match.group(2).strip()


class DanfseV1Layout(BaseLayout):
    name = "danfse_v1"

    KEYWORDS = [
        "danfsev1.0",
        "documentoauxiliardanfs-e",
        "chavedeacessodanfs-e",
    ]

    @classmethod
    def detect(cls, text: str) -> bool:
        lowered = text.lower().replace(" ", "")
        return any(keyword in lowered for keyword in cls.KEYWORDS)

    @classmethod
    def extract(cls, text: str):
        data = empty_record()

        note_line = re.search(
            r"N[úu]merodaNFS-e\s+Compet[êe]nciadaNFS-e\s+DataeHoradaemiss[aã]odaNFS-e\s*([0-9]+)\s+([0-9]{2}/[0-9]{2}/[0-9]{4})\s+([0-9]{2}/[0-9]{2}/[0-9]{4})",
            text,
            re.IGNORECASE,
        )
        if note_line:
            data["numero_nota"] = note_line.group(1)
            data["competencia"] = note_line.group(2)
            data["data_emissao"] = note_line.group(3)

        dps_line = re.search(
            r"N[úu]merodaDPS\s+S[ée]riedaDPS\s+DataeHoradaemiss[aã]odaDPS\s*([0-9]+)\s+([0-9A-Za-z]+)",
            text,
            re.IGNORECASE,
        )
        if dps_line:
            data["serie"] = (dps_line.group(2) or "").strip()

        data["chave_unica"] = _first(text, [r"ChavedeAcessodaNFS-e\s*([0-9]{30,})"])

        prestador = _section(text, r"EMITENTEDANFS-e", r"TOMADORDOSERVI[ÇC]O")
        data["prestador_cnpj"] = _first(prestador, [r"PrestadordoServi[çc]o\s+([\d\.\-/]+)"])
        data["prestador_inscricao_municipal"] = _first(prestador, [r"PrestadordoServi[çc]o\s+[\d\.\-/]+\s+([\w\.-]+)"])
        data["prestador_razao_social"] = _first(prestador, [r"Nome/NomeEmpresarial\s+E-mail\s*\n\s*(.+?)\s+\S+@\S+"])

        endereco_prest = _first(prestador, [r"Endere[çc]o\s+Munic[íi]pio\s+CEP\s*\n\s*(.+)"])
        if endereco_prest:
            city_uf = re.search(r"\s+([A-Za-zÀ-ÿ\s]+-[A-Z]{2})\s+\d{5}-\d{3}", endereco_prest)
            if city_uf:
                data["prestador_endereco"] = endereco_prest[: city_uf.start()].strip(" ,")
                city, uf = _extract_city_uf(city_uf.group(1))
                data["prestador_municipio"] = city
                data["prestador_uf"] = uf
            else:
                data["prestador_endereco"] = endereco_prest

        tomador = _section(text, r"TOMADORDOSERVI[ÇC]O", r"INTERMEDI[ÁA]RIODOSERVI[ÇC]ON[ÃA]OIDENTIFICADONANFS-e")
        data["tomador_cpf_cnpj"] = _first(tomador, [r"\n\s*([\d\.\-/]{11,20})\s+\-?\s+\-?"])
        data["tomador_razao_social"] = _first(tomador, [r"Nome/NomeEmpresarial\s+E-mail\s*\n\s*(.+?)\s+\S+@\S+"])

        endereco_tomador = _first(tomador, [r"Endere[çc]o\s+Munic[íi]pio\s+CEP\s*\n\s*(.+)"])
        if endereco_tomador:
            city_uf = re.search(r"\s+([A-Za-zÀ-ÿ\s]+-[A-Z]{2})\s+\d{5}-\d{3}", endereco_tomador)
            if city_uf:
                data["tomador_endereco"] = endereco_tomador[: city_uf.start()].strip(" ,")
                city, uf = _extract_city_uf(city_uf.group(1))
                data["tomador_municipio"] = city
                data["tomador_uf"] = uf
            else:
                data["tomador_endereco"] = endereco_tomador

        data["descricao_servico"] = _section(text, r"Descri[çc][ãa]odoServi[çc]o", r"TRIBUTA[ÇC][ÃA]OMUNICIPAL")

        data["item_lista_servico"] = _first(text, [r"C[óo]digodeTributa[çc][ãa]oNacional.*?\n\s*([0-9]{2}\.[0-9]{2}\.[0-9]{2})"])
        data["codigo_servico"] = data["item_lista_servico"]

        data["local_prestacao"] = _first(text, [r"C[óo]digodeTributa[çc][ãa]oMunicipal\s+LocaldaPresta[çc][ãa]o\s+Pa[íi]sdaPresta[çc][ãa]o\s*\n\s*[^\n]*\s+-\s+([A-Za-zÀ-ÿ\s]+-[A-Z]{2})"])

        data["natureza_operacao"] = _first(text, [r"Tributa[çc][ãa]odoISSQN.*?\n\s*([^\n]+?)\s+-\s+[A-Za-zÀ-ÿ\s]+-[A-Z]{2}"])
        data["municipio_incidencia"] = _first(text, [r"Tributa[çc][ãa]odoISSQN.*?\n\s*[^\n]*\s+-\s+([A-Za-zÀ-ÿ\s]+-[A-Z]{2})"])
        data["regime_especial_tributacao"] = _first(text, [r"Tributa[çc][ãa]odoISSQN.*?\n\s*[^\n]+\s+[A-Za-zÀ-ÿ\s]+-[A-Z]{2}\s+([^\n]+)"])

        data["valor_bruto"] = _first(text, [r"ValordoServi[çc]o\s+DescontoIncondicionado.*?\n\s*R\$\s*([\d\.,]+)"])
        data["base_calculo"] = _first(text, [r"BCISSQN\s+Al[íi]quotaAplicada\s+Reten[çc][ãa]odoISSQN\s+ISSQNApurado\s*\n\s*R\$\s*([\d\.,]+)"])
        data["aliquota_iss"] = _first(text, [r"BCISSQN\s+Al[íi]quotaAplicada\s+Reten[çc][ãa]odoISSQN\s+ISSQNApurado\s*\n\s*R\$\s*[\d\.,]+\s+([\d\.,]+%)"])
        data["iss_retido"] = _first(text, [r"BCISSQN\s+Al[íi]quotaAplicada\s+Reten[çc][ãa]odoISSQN\s+ISSQNApurado\s*\n\s*R\$\s*[\d\.,]+\s+[\d\.,]+%\s+([^\s]+)"])
        data["valor_iss"] = _first(text, [r"BCISSQN\s+Al[íi]quotaAplicada\s+Reten[çc][ãa]odoISSQN\s+ISSQNApurado\s*\n\s*R\$\s*[\d\.,]+\s+[\d\.,]+%\s+[^\s]+\s+R\$\s*([\d\.,]+)"])

        data["valor_ir"] = _first(text, [r"IRRF\s+Contribui[çc][ãa]oPrevidenci[áa]ria-Retida.*?\n\s*([\d\.,\-]+)"])
        data["valor_pis"] = _first(text, [r"PIS-D[ée]bitoApura[çc][ãa]oPr[óo]pria\s+COFINS-D[ée]bitoApura[çc][ãa]oPr[óo]pria\s*\n\s*([\d\.,\-]+)"])
        data["valor_cofins"] = _first(text, [r"PIS-D[ée]bitoApura[çc][ãa]oPr[óo]pria\s+COFINS-D[ée]bitoApura[çc][ãa]oPr[óo]pria\s*\n\s*[\d\.,\-]+\s+([\d\.,\-]+)"])

        optante_line = _first(text, [r"SimplesNacionalnaDatadeCompet[êe]ncia\s+RegimedeApura[çc][ãa]oTribut[áa]riapeloSN\s*\n\s*([^\n]+)"])
        opt_norm = optante_line.lower().replace(" ", "")
        if "naooptante" in opt_norm or "nãooptante" in opt_norm:
            data["optante_simples_nacional"] = "Nao"
        elif optante_line:
            data["optante_simples_nacional"] = "Sim"

        return data
