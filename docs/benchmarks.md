# TimeCapsule Benchmarks

All numbers below were measured directly by executing [`scripts/benchmark.py`](../scripts/benchmark.py) on the development host (Windows 11, Python 3.11.5, SQLite WAL mode; PostgreSQL throughput in Docker/production will differ based on network/disk IOPS).

## Reproduce Locally

```bash
python scripts/benchmark.py
```

## Measured Results

| Benchmark | Workload | Measured Output |
|---|---|---|
| **SDK Instrumentation Overhead** | 200 POST requests (`capture_request_body=True`, `capture_response_body=True`, async exporter) | Baseline avg: `2.052 ms` • Instrumented avg: `4.162 ms` • Overhead: **`+2.110 ms`** (P95: `5.717 ms`) |
| **Trace Ingestion Throughput** | 100 multi-span traces persisted transactionally (`Trace` + 3 `Span` rows + `Service` upsert) | Total: `0.848 s` • Throughput: **`117.91 traces/sec`** |
| **Replay Engine Duration** | 25 deterministic replays against `checkout-service` ASGI app (`normal` profile) | Avg: **`5.045 ms`** • P95: `5.537 ms` |
| **Dashboard Query Latency** | 20 iterations of `get_dashboard_metrics()` + paginated `list_traces()` over 100 traces | Avg: **`18.868 ms`** • Max: `44.843 ms` |
| **Concurrent Replay Workers** | 20 replay jobs claimed & executed across 4 concurrent worker loops | Total: `0.629 s` • Throughput: **`31.82 jobs/sec`** • Distribution: `[5, 5, 5, 5]` (zero duplicate claims) |
