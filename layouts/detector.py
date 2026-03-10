from typing import Type

from layouts.base import BaseLayout
from layouts.generico import GenericLayout
from layouts.layout_danfse_v1 import DanfseV1Layout
from layouts.layout_prefeitura_x import PrefeituraXLayout
from layouts.layout_prefeitura_y import PrefeituraYLayout

REGISTERED_LAYOUTS = [PrefeituraXLayout, DanfseV1Layout, PrefeituraYLayout]


def detect_layout(text: str) -> Type[BaseLayout]:
    for layout_cls in REGISTERED_LAYOUTS:
        if layout_cls.detect(text):
            return layout_cls
    return GenericLayout
