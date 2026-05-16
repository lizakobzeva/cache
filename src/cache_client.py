"""Redis cache client."""

from __future__ import annotations

import os

import redis

from src.metrics import metrics

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
DIRTY_SET = "writeback:dirty"
PENDING_PREFIX = "writeback:pending:"

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        use_fake = os.getenv("USE_FAKE_REDIS", "").lower() in ("1", "true", "yes")
        if use_fake:
            import fakeredis

            _client = fakeredis.FakeRedis(decode_responses=True)
        else:
            client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
            try:
                client.ping()
                _client = client
            except redis.ConnectionError:
                import fakeredis

                _client = fakeredis.FakeRedis(decode_responses=True)
    return _client


def cache_get(key: str) -> str | None:
    value = get_redis().get(f"item:{key}")
    if value is not None:
        metrics.inc_cache_hit()
    else:
        metrics.inc_cache_miss()
    return value


def cache_set(key: str, value: str, ttl: int | None = None) -> None:
    r = get_redis()
    full_key = f"item:{key}"
    if ttl:
        r.setex(full_key, ttl, value)
    else:
        r.set(full_key, value)


def cache_delete(key: str) -> None:
    get_redis().delete(f"item:{key}")


def cache_flush_all() -> None:
    get_redis().flushdb()


def mark_dirty(key: str, value: str) -> None:
    r = get_redis()
    r.set(f"{PENDING_PREFIX}{key}", value)
    r.sadd(DIRTY_SET, key)
    metrics.set_pending_writes(r.scard(DIRTY_SET))


def pop_dirty_batch(limit: int = 50) -> list[tuple[str, str]]:
    r = get_redis()
    keys = list(r.srandmember(DIRTY_SET, limit) or [])
    batch: list[tuple[str, str]] = []
    for key in keys:
        value = r.get(f"{PENDING_PREFIX}{key}")
        if value is None:
            r.srem(DIRTY_SET, key)
            continue
        batch.append((key, value))
    return batch


def clear_dirty(key: str) -> None:
    r = get_redis()
    r.delete(f"{PENDING_PREFIX}{key}")
    r.srem(DIRTY_SET, key)
    metrics.set_pending_writes(r.scard(DIRTY_SET))
