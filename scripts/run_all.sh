#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if docker info >/dev/null 2>&1; then
  echo "Starting Redis..."
  docker compose up -d redis
  echo "Waiting for Redis..."
  until docker compose exec -T redis redis-cli ping | grep -q PONG; do
    sleep 1
  done
else
  echo "Docker unavailable — using in-memory Redis (fakeredis)"
  export USE_FAKE_REDIS=1
fi

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install -q -r requirements.txt

echo "Running unified benchmark..."
python benchmark/run_benchmark.py

echo "Done. See results/ and REPORT.md"
