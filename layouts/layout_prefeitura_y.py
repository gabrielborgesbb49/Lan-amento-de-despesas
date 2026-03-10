from layouts.generico import GenericLayout


class PrefeituraYLayout(GenericLayout):
    name = "prefeitura_y"

    KEYWORDS = [
        "prefeitura do rio",
        "nota carioca",
        "secretaria municipal de fazenda",
    ]

    @classmethod
    def detect(cls, text: str) -> bool:
        lowered = text.lower()
        return any(keyword in lowered for keyword in cls.KEYWORDS)

    @classmethod
    def extract(cls, text: str):
        data = super().extract(text)
        return data
