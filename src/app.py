"""FastAPI application exposing a single key-value API."""

from __future__ import annotations

import logging
import os
import time

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from src import cache_client, db
from src.flush_worker import start_flush_worker
from src.metrics import metrics
from src.strategies import STRATEGIES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

def _strategy_name() -> str:
    name = os.getenv("CACHE_STRATEGY", "cache_aside")
    if name not in STRATEGIES:
        raise RuntimeError(f"Unknown CACHE_STRATEGY={name}")
    return name


def _strategy():
    return STRATEGIES[_strategy_name()]()


app = FastAPI(title="Cache Demo")
_flush_stop = None


class ItemPayload(BaseModel):
    value: str


@app.on_event("startup")
def startup() -> None:
    global _flush_stop
    db.init_db()
    cache_client.get_redis().ping()
    logger.info("Started with strategy=%s", _strategy_name())
    if _strategy_name() == "write_back" and os.getenv("DISABLE_FLUSH_WORKER", "").lower() not in (
        "1",
        "true",
        "yes",
    ):
        _flush_stop = start_flush_worker()


@app.on_event("shutdown")
def shutdown() -> None:
    if _flush_stop is not None:
        _flush_stop.set()


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "strategy": _strategy_name(),
        "flush_worker": _strategy_name() == "write_back"
        and os.getenv("DISABLE_FLUSH_WORKER", "").lower() not in ("1", "true", "yes"),
    }


@app.get("/items/{key}")
def get_item(key: str) -> dict:
    start = time.perf_counter()
    value = _strategy().get(key)
    metrics.record_latency((time.perf_counter() - start) * 1000)
    if value is None:
        raise HTTPException(status_code=404, detail="not found")
    return {"key": key, "value": value}


@app.put("/items/{key}")
def put_item(key: str, body: ItemPayload) -> dict:
    start = time.perf_counter()
    _strategy().set(key, body.value)
    metrics.record_latency((time.perf_counter() - start) * 1000)
    return {"key": key, "value": body.value}


@app.post("/admin/reset")
def reset() -> dict:
    db.db_clear()
    cache_client.cache_flush_all()
    metrics.reset()
    return {"status": "reset"}


@app.post("/admin/seed")
def seed(payload: dict[str, str]) -> dict:
    db.db_seed(payload)
    for key, value in payload.items():
        cache_client.cache_set(key, value)
    return {"seeded": len(payload)}


@app.get("/metrics")
def get_metrics() -> dict:
    snap = metrics.snapshot()
    snap["strategy"] = _strategy_name()
    return snap


@app.post("/admin/flush")
def force_flush() -> dict:
    if _strategy_name() != "write_back":
        return {"flushed": 0, "note": "only for write_back"}
    from src.flush_worker import flush_once

    count = flush_once()
    return {"flushed": count, "pending_writes": metrics.pending_writes}
