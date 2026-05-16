from __future__ import annotations

from abc import ABC, abstractmethod


class CacheStrategy(ABC):
    @abstractmethod
    def get(self, key: str) -> str | None:
        ...

    @abstractmethod
    def set(self, key: str, value: str) -> None:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...
