# API Pulse — Interview Walkthrough Guide

## 30-Second Pitch

> "I built **API Pulse**, an async Python CLI monitor that checks REST APIs concurrently using `httpx` and `asyncio`. Beyond HTTP status codes, it validates required nested JSON keys to catch silent schema drift, enforces latency budgets, retries transient `5xx` errors with exponential backoff, stores run history in SQLite, and triggers Slack/Discord webhook alerts with CI-ready exit codes."

## Common Interview Questions

1. **Why `asyncio` + `httpx.AsyncClient` instead of threads or sequential `requests`?**
   - API health checks are I/O-bound (waiting on network sockets). With `asyncio` and a shared `AsyncClient` connection pool, waiting time overlaps on a single thread with minimal overhead, and `asyncio.Semaphore` caps concurrency so we don't accidentally hammer target servers.

2. **Why retry `5xx` and network errors, but NOT `4xx`?**
   - `5xx` and timeouts are often transient server blips that recover in milliseconds. `404`/`401`/`400` are deterministic client/config errors — retrying them wastes time and alert latency.

3. **What problem do dotted `required_keys` solve?**
   - Many API bugs still return HTTP `200 OK` with an empty or renamed field. Checking `status.description` detects silent contract/schema drift immediately.

4. **How would you extend this?**
   - Add per-check custom headers via env-var references (never plaintext secrets in config), response-time percentile tracking (`p95`/`p99`), and scheduled runs via GitHub Actions cron or Docker + systemd timer.
