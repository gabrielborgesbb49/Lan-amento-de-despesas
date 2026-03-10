from abc import ABC, abstractmethod
from typing import Dict


class BaseLayout(ABC):
    name = "base"

    @classmethod
    @abstractmethod
    def detect(cls, text: str) -> bool:
        raise NotImplementedError

    @classmethod
    @abstractmethod
    def extract(cls, text: str) -> Dict[str, str]:
        raise NotImplementedError
