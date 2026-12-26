"""Command-line interface for API Pulse."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from api_pulse.checker import run_all_checks
from api_pulse.config import load_targets
from api_pulse.reporter import format_json, format_table, send_webhook_alert
from api_pulse.storage import fetch_summary, save_results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="api-pulse",
        description="Concurrent REST API health, latency, and JSON schema monitor.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check_cmd = sub.add_parser("check", help="Run configured API health checks.")
    check_cmd.add_argument(
        "--config",
        type=Path,
        default=Path("checks.example.json"),
        help="Path to JSON check configuration.",
    )
    check_cmd.add_argument(
        "--db",
        type=Path,
        default=Path("data/pulse.db"),
        help="SQLite database file for run history.",
    )
    check_cmd.add_argument(
        "--format",
        choices=("table", "json"),
        default="table",
        help="Output format.",
    )
    check_cmd.add_argument(
        "--concurrency",
        type=int,
        default=5,
        help="Maximum concurrent HTTP requests.",
    )
    check_cmd.add_argument(
        "--webhook",
        type=str,
        default=os.getenv("WEBHOOK_URL", ""),
        help="Optional Slack/Discord webhook URL for failure alerts.",
    )
    check_cmd.add_argument(
        "--no-save",
        action="store_true",
        help="Do not persist results to SQLite.",
    )

    history_cmd = sub.add_parser("history", help="Show uptime and latency summary from SQLite.")
    history_cmd.add_argument("--db", type=Path, default=Path("data/pulse.db"))
    history_cmd.add_argument("--format", choices=("table", "json"), default="table")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "history":
        rows = fetch_summary(args.db)
        if args.format == "json":
            print(json.dumps(rows, indent=2))
        elif not rows:
            print("No check history recorded yet.")
        else:
            header = f"{'ENDPOINT':<24} {'RUNS':<8} {'UPTIME':<10} {'AVG LATENCY':<14} LAST CHECK"
            print(header)
            print("-" * len(header))
            for r in rows:
                print(
                    f"{r['name'][:23]:<24} {r['total_runs']:<8} {r['uptime_pct']:>6.1f}%   "
                    f"{r['avg_latency_ms']:>8.1f}ms     {r['last_checked_at']}"
                )
        return 0

    targets = load_targets(args.config)
    results = asyncio.run(run_all_checks(targets, max_concurrency=args.concurrency))

    if not args.no_save:
        save_results(args.db, results)

    print(format_json(results) if args.format == "json" else format_table(results))

    issues = [r for r in results if r.status != "ok"]
    if issues and args.webhook:
        asyncio.run(send_webhook_alert(args.webhook, issues))

    # Non-zero exit code lets CI pipelines or cron jobs detect degraded APIs.
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
