from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str
    provider: str
    position: int


class SearchProvider(ABC):
    provider_key: str

    @abstractmethod
    def search(self, query: str, count: int = 8, country: str | None = None) -> list[SearchHit]:
        raise NotImplementedError
