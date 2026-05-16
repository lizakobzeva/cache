#!/usr/bin/env python3
"""Unified load generator for all three caching strategies."""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "results"
SEED_SIZE = 500
REQUESTS = 2000
DURATION_SEC = 30
STRATEGY_PORTS = {
    "cache_aside": 8001,
    "write_through": 8002,
    "write_back": 8003,
}

PROFILES = {
    "read-heavy": {"read_ratio": 0.8, "label": "80% read / 20% write"},
    "balanced": {"read_ratio": 0.5, "label": "50% read / 50% write"},
    "write-heavy": {"read_ratio": 0.2, "label": "20% read / 80% write"},
}

STRATEGIES = ["cache_aside", "write_through", "write_back"]


@dataclass
class RunResult:
    strategy: str
    profile: str
    throughput_rps: float
    avg_latency_ms: float
    db_reads: int
    db_writes: int
    cache_hit_rate: float
    pending_writes: int
    flushed_writes: int
    pre_flush_db_writes: int | None
    pre_flush_pending_writes: int | None
    total_requests: int
    duration_sec: float


def seed_keys() -> list[str]:
    return [f"key-{i:04d}" for i in range(SEED_SIZE)]


def wait_for_health(client: httpx.Client, timeout: float = 30) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = client.get("/health")
            if r.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    raise RuntimeError("Application did not become healthy in time")


def prepare_data(client: httpx.Client) -> None:
    payload = {k: f"value-{i}" for i, k in enumerate(seed_keys())}
    client.post("/admin/seed", json=payload)


def run_load(client: httpx.Client, read_ratio: float, duration_sec: int, total_requests: int) -> int:
    keys = seed_keys()
    random.seed(42)
    sent = 0
    deadline = time.time() + duration_sec
    while time.time() < deadline and sent < total_requests:
        key = random.choice(keys)
        if random.random() < read_ratio:
            client.get(f"/items/{key}")
        else:
            client.put(f"/items/{key}", json={"value": f"updated-{sent}"})
        sent += 1
    return sent


def kill_port(port: int) -> None:
    subprocess.run(
        ["sh", "-c", f"lsof -ti:{port} | xargs kill -9 2>/dev/null || true"],
        check=False,
    )


def start_app(strategy: str, port: int) -> subprocess.Popen:
    kill_port(port)
    env = {
        **os.environ,
        "CACHE_STRATEGY": strategy,
        "PYTHONPATH": str(ROOT),
    }
    if strategy == "write_back":
        env["DISABLE_FLUSH_WORKER"] = "1"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "src.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc


def benchmark_strategy(strategy: str, profile: str, read_ratio: float) -> RunResult:
    port = STRATEGY_PORTS[strategy]
    proc = start_app(strategy, port)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10.0) as client:
            wait_for_health(client)
            client.post("/admin/reset")
            prepare_data(client)

            start = time.perf_counter()
            sent = run_load(client, read_ratio, DURATION_SEC, REQUESTS)
            elapsed = time.perf_counter() - start

            pre_flush: dict | None = None
            if strategy == "write_back":
                health = client.get("/health").json()
                pre_flush = client.get("/metrics").json()
                print(
                    f"  write_back pre-flush: strategy={health['strategy']}, "
                    f"db_writes={pre_flush['db_writes']}, pending={pre_flush['pending_writes']}, "
                    f"flush_worker={health['flush_worker']}"
                )
                client.post("/admin/flush")

            metrics = client.get("/metrics").json()
            if pre_flush is not None:
                metrics["pre_flush_db_writes"] = pre_flush["db_writes"]
                metrics["pre_flush_pending_writes"] = pre_flush["pending_writes"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    log_path = RESULTS_DIR / f"{strategy}_{profile}.log"
    log_path.write_text(
        f"strategy={strategy} profile={profile}\n"
        f"requests={sent} duration={elapsed:.2f}s\n"
        f"metrics={json.dumps(metrics, ensure_ascii=False)}\n",
        encoding="utf-8",
    )

    throughput = sent / elapsed if elapsed else 0

    return RunResult(
        strategy=strategy,
        profile=profile,
        throughput_rps=round(throughput, 2),
        avg_latency_ms=metrics["avg_latency_ms"],
        db_reads=metrics["db_reads"],
        db_writes=metrics["db_writes"],
        cache_hit_rate=metrics["cache_hit_rate"],
        pending_writes=metrics.get("pending_writes", 0),
        flushed_writes=metrics.get("flushed_writes", 0),
        pre_flush_db_writes=metrics.get("pre_flush_db_writes"),
        pre_flush_pending_writes=metrics.get("pre_flush_pending_writes"),
        total_requests=sent,
        duration_sec=round(elapsed, 2),
    )


def print_table(results: list[RunResult]) -> None:
    header = (
        f"{'Strategy':<14} {'Profile':<12} {'RPS':>8} {'Avg ms':>8} "
        f"{'DB r':>6} {'DB w':>6} {'Hit%':>7} {'Pending':>8} {'Flushed':>8}"
    )
    print(header)
    print("-" * len(header))
    for r in results:
        print(
            f"{r.strategy:<14} {r.profile:<12} {r.throughput_rps:>8.2f} {r.avg_latency_ms:>8.3f} "
            f"{r.db_reads:>6} {r.db_writes:>6} {r.cache_hit_rate:>7.2%} "
            f"{r.pending_writes:>8} {r.flushed_writes:>8}"
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", choices=STRATEGIES + ["all"], default="all")
    parser.add_argument("--profile", choices=list(PROFILES) + ["all"], default="all")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    strategies = STRATEGIES if args.strategy == "all" else [args.strategy]
    profiles = list(PROFILES) if args.profile == "all" else [args.profile]

    results: list[RunResult] = []
    for strategy in strategies:
        for profile in profiles:
            read_ratio = PROFILES[profile]["read_ratio"]
            print(f"\n=== {strategy} / {profile} ({PROFILES[profile]['label']}) ===")
            result = benchmark_strategy(strategy, profile, read_ratio)
            results.append(result)
            print(
                f"done: {result.total_requests} reqs in {result.duration_sec}s, "
                f"{result.throughput_rps} req/s, hit={result.cache_hit_rate:.2%}, "
                f"db_reads={result.db_reads}, db_writes={result.db_writes}"
            )

    out_file = RESULTS_DIR / "benchmark_results.json"
    out_file.write_text(
        json.dumps([r.__dict__ for r in results], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print("\n=== SUMMARY ===")
    print_table(results)
    print(f"\nSaved: {out_file}")


if __name__ == "__main__":
    main()
