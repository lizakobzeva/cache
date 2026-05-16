"""Lazy Loading / Cache-Aside: read via cache, write directly to DB."""

from __future__ import annotations

from src import cache_client, db
from src.strategies.base import CacheStrategy


class CacheAsideStrategy(CacheStrategy):
    name = "cache_aside"

    def get(self, key: str) -> str | None:
        cached = cache_client.cache_get(key)
        if cached is not None:
            return cached
        value = db.db_get(key)
        if value is not None:
            cache_client.cache_set(key, value)
        return value

    def set(self, key: str, value: str) -> None:
        db.db_set(key, value)
        cache_client.cache_delete(key)
