# Сравнение типов кеширования

Практика: три варианта одной системы (key-value API) с разными стратегиями кеширования.

| Стратегия | Чтение | Запись |
|-----------|--------|--------|
| **Cache-Aside** | Кеш → при промахе БД → положить в кеш | Сразу в БД, инвалидация кеша |
| **Write-Through** | Кеш → при промахе БД → положить в кеш | Одновременно в кеш и БД |
| **Write-Back** | Кеш → при промахе БД → положить в кеш | Сначала в кеш, в БД — фоновый flush |

## Стек

- **application** — FastAPI (`src/app.py`)
- **cache** — Redis
- **БД** — SQLite
- **load-generator** — `benchmark/run_benchmark.py`

## Запуск

```bash
docker compose up -d redis
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# один вариант
CACHE_STRATEGY=cache_aside uvicorn src.app:app --reload

# все тесты
./scripts/run_all.sh
```

Переменная `CACHE_STRATEGY`: `cache_aside`, `write_through`, `write_back`.

## Единый тест

- 500 ключей в начальном наборе
- 2000 запросов или 30 секунд (что наступит раньше)
- профили: `read-heavy` (80/20), `balanced` (50/50), `write-heavy` (20/80)

Результаты: `results/benchmark_results.json`, логи: `results/*.log`.

Подробный отчёт: [REPORT.md](REPORT.md).
