"""Thread-safe counters for benchmark metrics."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class Metrics:
    db_reads: int = 0
    db_writes: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    pending_writes: int = 0
    flushed_writes: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record_latency(self, ms: float) -> None:
        with self._lock:
            self.latencies_ms.append(ms)

    def inc_db_read(self, n: int = 1) -> None:
        with self._lock:
            self.db_reads += n

    def inc_db_write(self, n: int = 1) -> None:
        with self._lock:
            self.db_writes += n

    def inc_cache_hit(self, n: int = 1) -> None:
        with self._lock:
            self.cache_hits += n

    def inc_cache_miss(self, n: int = 1) -> None:
        with self._lock:
            self.cache_misses += n

    def set_pending_writes(self, n: int) -> None:
        with self._lock:
            self.pending_writes = n

    def inc_flushed_writes(self, n: int = 1) -> None:
        with self._lock:
            self.flushed_writes += n

    def reset(self) -> None:
        with self._lock:
            self.db_reads = 0
            self.db_writes = 0
            self.cache_hits = 0
            self.cache_misses = 0
            self.pending_writes = 0
            self.flushed_writes = 0
            self.latencies_ms.clear()

    def snapshot(self) -> dict:
        with self._lock:
            total_cache = self.cache_hits + self.cache_misses
            hit_rate = self.cache_hits / total_cache if total_cache else 0.0
            lat = self.latencies_ms
            avg_latency = sum(lat) / len(lat) if lat else 0.0
            return {
                "db_reads": self.db_reads,
                "db_writes": self.db_writes,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "cache_hit_rate": round(hit_rate, 4),
                "avg_latency_ms": round(avg_latency, 3),
                "pending_writes": self.pending_writes,
                "flushed_writes": self.flushed_writes,
                "request_count": len(lat),
            }


metrics = Metrics()
