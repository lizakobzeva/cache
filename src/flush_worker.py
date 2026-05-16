"""Background flusher for Write-Back dirty entries."""

from __future__ import annotations

import logging
import os
import threading
import time

from src import cache_client, db
from src.metrics import metrics

logger = logging.getLogger(__name__)

FLUSH_INTERVAL_SEC = float(os.getenv("FLUSH_INTERVAL_SEC", "2"))
FLUSH_BATCH_SIZE = int(os.getenv("FLUSH_BATCH_SIZE", "50"))


def flush_once() -> int:
    batch = cache_client.pop_dirty_batch(FLUSH_BATCH_SIZE)
    if not batch:
        return 0
    for key, value in batch:
        db.db_set(key, value)
        cache_client.clear_dirty(key)
        metrics.inc_flushed_writes()
    logger.info("Flushed %d dirty keys to DB", len(batch))
    return len(batch)


def _loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            flushed = flush_once()
            metrics.set_pending_writes(
                cache_client.get_redis().scard(cache_client.DIRTY_SET)
            )
            if flushed:
                logger.info("Pending writes after flush: %s", metrics.pending_writes)
        except Exception:
            logger.exception("Flush worker error")
        stop.wait(FLUSH_INTERVAL_SEC)


def start_flush_worker() -> threading.Event:
    stop = threading.Event()
    thread = threading.Thread(target=_loop, args=(stop,), daemon=True, name="flush-worker")
    thread.start()
    return stop
