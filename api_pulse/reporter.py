"""Formatting and optional webhook alerting for API Pulse results."""

from __future__ import annotations

import json
import logging

import httpx

from api_pulse.checker import CheckResult

logger = logging.getLogger(__name__)


def format_table(results: list[CheckResult]) -> str:
    """Render check results as a readable plain-text table."""
    header = f"{'ENDPOINT':<24} {'STATUS':<10} {'HTTP':<6} {'LATENCY':<10} {'TRIES':<6} NOTE"
    divider = "-" * len(header)
    lines = [header, divider]
    for r in results:
        http_str = str(r.http_status) if r.http_status is not None else "-"
        note = r.error or "OK"
        lines.append(
            f"{r.name[:23]:<24} {r.status.upper():<10} {http_str:<6} {r.latency_ms:>7.1f}ms  {r.attempts:<6} {note}"
        )
    return "\n".join(lines)


def format_json(results: list[CheckResult]) -> str:
    return json.dumps([r.to_dict() for r in results], indent=2)


async def send_webhook_alert(
    webhook_url: str,
    failing: list[CheckResult],
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Send a Slack/Discord/generic webhook alert when checks fail or degrade."""
    if not webhook_url or not failing:
        return False

    summary_lines = [
        f"- {r.name} [{r.status.upper()}]: {r.error or 'check failed'}"
        for r in failing
    ]
    message = "API Pulse alert:\n" + "\n".join(summary_lines)
    # Discord expects "content"; Slack and generic hooks expect "text".
    payload = {"content": message} if "discord.com/api/webhooks" in webhook_url else {"text": message}

    try:
        async with httpx.AsyncClient(timeout=8.0, transport=transport) as client:
            response = await client.post(webhook_url, json=payload)
            response.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        logger.warning("Failed to deliver webhook alert: %s", exc)
        return False
