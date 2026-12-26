# API Pulse

[![CI](https://github.com/gokulnair0110-sys/api-pulse/actions/workflows/ci.yml/badge.svg)](https://github.com/gokulnair0110-sys/api-pulse/actions/workflows/ci.yml)

A lightweight, **async Python CLI** that monitors REST APIs concurrently for HTTP status, latency budgets, and **JSON schema drift** (missing nested keys even when the endpoint returns `200 OK`). Logs history to **SQLite**, sends optional **Slack/Discord webhook alerts**, and returns CI-friendly exit codes (`0` healthy, `1` degraded/failed).

## Architecture

```mermaid
flowchart LR
    CFG["checks.json"] --> CLI["CLI (argparse)"]
    CLI --> CHK["Async Checker\n(httpx + Semaphore + Backoff)"]
    CHK --> DB["SQLite History\n(Uptime & Latency)"]
    CHK --> OUT["Table / JSON Output\n& Exit Code 0/1"]
    CHK --> WH["Optional Slack / Discord\nWebhook Alert"]
```

## Features

- **Bounded Concurrency** — Uses `asyncio.gather` with `asyncio.Semaphore` so checking many endpoints stays fast without overwhelming targets.
- **Smart Retries** — Exponential backoff for network errors and `5xx` outages; fails fast on `4xx` client errors.
- **JSON Dot-Path Assertions** — Verifies required keys like `status.description` or `items.0.id` to catch breaking payload changes early.
- **Latency Budgets** — Flags slow endpoints as `DEGRADED` even when HTTP status is `200`.
- **SQLite Uptime Tracking** — `history` subcommand aggregates run counts, uptime %, and average latency per endpoint.
- **Webhook Alerting** — Posts failure summaries to Slack, Discord, or generic webhooks when `--webhook` or `WEBHOOK_URL` is configured.
- **CI/CD Friendly** — Exits `0` when all checks pass, `1` if any fail or degrade.

## Quick Start

```bash
git clone https://github.com/gokulnair0110-sys/api-pulse.git
cd api-pulse
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# Run live checks against public APIs
python -m api_pulse.cli check --config checks.example.json

# View aggregated uptime history
python -m api_pulse.cli history
```

### Sample Output

```text
ENDPOINT                 STATUS     HTTP   LATENCY    TRIES  NOTE
-----------------------------------------------------------------
GitHub Status            OK         200      248.3ms  1      OK
JSONPlaceholder Post     OK         200      184.7ms  1      OK
HTTPBin JSON             OK         200      412.1ms  1      OK
```

### Optional Webhook Alert

```bash
python -m api_pulse.cli check --config checks.example.json --webhook "https://discord.com/api/webhooks/..."
```

## Running Tests

```bash
python -m pytest -v
```
