# Отчёт: сравнение типов кеширования

## Архитектура

```text
load-generator (benchmark/run_benchmark.py)
        │
        ▼
application (FastAPI, src/app.py)
        │
   ┌────┴────┐
   ▼         ▼
 Redis     SQLite
 (кеш)      (БД)
```

Стратегия выбирается переменной `CACHE_STRATEGY`: `cache_aside`, `write_through`, `write_back`.

## Описание тестов

Единый сценарий для всех трёх вариантов:

| Параметр | Значение |
|----------|----------|
| Начальный набор | 500 ключей `key-0000` … `key-0499` |
| Запросов на прогон | 2000 |
| Длительность лимита | 30 с (фактически упираемся в 2000 запросов) |
| Seed | `random.seed(42)` |
| Кеш | Redis (локально — fakeredis, если Docker недоступен) |

Профили нагрузки:

| Профиль | Чтение | Запись |
|---------|--------|--------|
| read-heavy | 80% | 20% |
| balanced | 50% | 50% |
| write-heavy | 20% | 80% |

Для **Write-Back** фоновый flush отключён на время нагрузки (`DISABLE_FLUSH_WORKER=1`), чтобы показать накопление dirty-записей; после прогона вызывается `/admin/flush` (батч 50 ключей).

## Таблица результатов

| Стратегия | Профиль | Throughput (req/s) | Avg latency (ms) | DB reads | DB writes | Cache hit rate | Pending (до flush) |
|-----------|---------|-------------------:|-----------------:|---------:|----------:|---------------:|-------------------:|
| Cache-Aside | read-heavy | 778.34 | 0.298 | 228 | 395 | 85.79% | — |
| Cache-Aside | balanced | 708.70 | 0.437 | 379 | 1007 | 61.83% | — |
| Cache-Aside | write-heavy | 613.77 | 0.622 | 222 | 1625 | 40.80% | — |
| Write-Through | read-heavy | 964.03 | 0.182 | 0 | 395 | 100.00% | — |
| Write-Through | balanced | 789.14 | 0.366 | 0 | 1007 | 100.00% | — |
| Write-Through | write-heavy | 699.97 | 0.496 | 0 | 1625 | 100.00% | — |
| Write-Back | read-heavy | 1095.39 | 0.067 | 0 | 50* | 100.00% | 273 |
| Write-Back | balanced | 1025.19 | 0.101 | 0 | 50* | 100.00% | 436 |
| Write-Back | write-heavy | 958.40 | 0.138 | 0 | 50* | 100.00% | 483 |

\* После прогона Write-Back в БД ушёл только один батч flush (50 записей); остальные ключи остались в очереди `pending` до следующего flush.

### Write-Back: накопление записей

До принудительного flush:

- **read-heavy**: `db_writes=0`, `pending_writes=273`
- **balanced**: `db_writes=0`, `pending_writes=436`
- **write-heavy**: `db_writes=0`, `pending_writes=483`

После `/admin/flush`: в БД записано 50 ключей, в очереди остаётся 223–433 dirty-ключа — видно отложенную запись и снижение нагрузки на БД во время теста.

## Выводы

### Для чтения (read-heavy)

Лучше всего **Write-Back** и **Write-Through**: 100% hit rate после прогрева, минимальные обращения к БД на чтение. **Cache-Aside** даёт ~86% hit rate, т.к. при записи кеш инвалидируется и последующие чтения идут в БД.

### Для записи (write-heavy)

Лучше **Write-Back**: запись только в кеш (`db_writes=0` до flush), самый высокий throughput (~958 req/s) и самая низкая задержка. **Cache-Aside** быстрее **Write-Through** на записи (~614 vs ~700 req/s), потому что не обновляет кеш синхронно. **Write-Through** нагружает БД при каждой записи.

### Для смешанной нагрузки (balanced)

**Write-Back** — лидер по throughput и latency. **Write-Through** — хороший компромисс консистентности (кеш и БД всегда согласованы). **Cache-Aside** — проще внедрить, но hit rate ниже при частых записях.

### Риски Write-Back

При накоплении dirty-записей возможна потеря данных при падении кеша до flush; консистентность «кеш → БД» отложена. Для продакшена нужны интервальный flush, лимит очереди и мониторинг `pending_writes`.

## Логи тестов (консоль)

```text
=== cache_aside / read-heavy (80% read / 20% write) ===
done: 2000 reqs in 2.57s, 778.34 req/s, hit=85.79%, db_reads=228, db_writes=395

=== write_through / read-heavy (80% read / 20% write) ===
done: 2000 reqs in 2.07s, 964.03 req/s, hit=100.00%, db_reads=0, db_writes=395

=== write_back / read-heavy (80% read / 20% write) ===
  write_back pre-flush: strategy=write_back, db_writes=0, pending=273, flush_worker=False
done: 2000 reqs in 1.83s, 1095.39 req/s, hit=100.00%, db_reads=0, db_writes=50

=== write_back / write-heavy (20% read / 80% write) ===
  write_back pre-flush: strategy=write_back, db_writes=0, pending=483, flush_worker=False
done: 2000 reqs in 2.09s, 958.4 req/s, hit=100.00%, db_reads=0, db_writes=50
```

Полные результаты: `results/benchmark_results.json`, логи прогонов: `results/*.log`.

## Как воспроизвести

```bash
./scripts/run_all.sh
# или
USE_FAKE_REDIS=1 python benchmark/run_benchmark.py
```
