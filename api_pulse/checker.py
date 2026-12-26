"""Async HTTP endpoint checker with bounded concurrency, retries, and JSON key checks."""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

from api_pulse.config import CheckTarget


@dataclass(frozen=True)
class CheckResult:
    name: str
    url: str
    status: str  # "ok" | "degraded" | "fail"
    http_status: int | None
    latency_ms: float
    attempts: int
    missing_keys: tuple[str, ...]
    error: str | None
    checked_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _has_dot_path(payload: Any, path: str) -> bool:
    """Return True if a dotted key path (e.g. 'status.description') exists in JSON."""
    current = payload
    for segment in path.split("."):
        if isinstance(current, dict) and segment in current:
            current = current[segment]
        elif isinstance(current, list) and segment.isdigit():
            idx = int(segment)
            if 0 <= idx < len(current):
                current = current[idx]
            else:
                return False
        else:
            return False
    return True


def _missing_required_keys(response: httpx.Response, required_keys: tuple[str, ...]) -> tuple[tuple[str, ...], str | None]:
    if not required_keys:
        return (), None
    try:
        payload = response.json()
    except ValueError:
        return required_keys, "Response body is not valid JSON."
    missing = tuple(path for path in required_keys if not _has_dot_path(payload, path))
    return missing, None


async def check_single_target(
    client: httpx.AsyncClient,
    target: CheckTarget,
) -> CheckResult:
    """Check one target with exponential backoff on transient failures."""
    attempts = 0
    max_attempts = target.retries + 1
    checked_at = datetime.now(timezone.utc).isoformat()
    last_error: str | None = None

    for attempt in range(max_attempts):
        attempts = attempt + 1
        start = time.perf_counter()
        try:
            response = await client.request(
                method=target.method,
                url=target.url,
                timeout=target.timeout_seconds,
            )
            latency_ms = round((time.perf_counter() - start) * 1000, 1)
        except httpx.RequestError as exc:
            latency_ms = round((time.perf_counter() - start) * 1000, 1)
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < max_attempts - 1:
                await asyncio.sleep(0.25 * (2 ** attempt))
                continue
            return CheckResult(
                name=target.name,
                url=target.url,
                status="fail",
                http_status=None,
                latency_ms=latency_ms,
                attempts=attempts,
                missing_keys=target.required_keys,
                error=last_error,
                checked_at=checked_at,
            )

        # Retry transient 5xx responses, but never waste retries on 4xx client errors.
        if response.status_code >= 500 and attempt < max_attempts - 1:
            last_error = f"HTTP {response.status_code}"
            await asyncio.sleep(0.25 * (2 ** attempt))
            continue

        if response.status_code != target.expected_status:
            return CheckResult(
                name=target.name,
                url=target.url,
                status="fail",
                http_status=response.status_code,
                latency_ms=latency_ms,
                attempts=attempts,
                missing_keys=(),
                error=f"Expected HTTP {target.expected_status}, got {response.status_code}.",
                checked_at=checked_at,
            )

        missing_keys, json_error = _missing_required_keys(response, target.required_keys)
        if json_error or missing_keys:
            return CheckResult(
                name=target.name,
                url=target.url,
                status="fail",
                http_status=response.status_code,
                latency_ms=latency_ms,
                attempts=attempts,
                missing_keys=missing_keys,
                error=json_error or f"Missing required JSON keys: {', '.join(missing_keys)}",
                checked_at=checked_at,
            )

        status = "degraded" if latency_ms > target.max_latency_ms else "ok"
        error = f"Latency {latency_ms}ms exceeded budget {target.max_latency_ms}ms." if status == "degraded" else None
        return CheckResult(
            name=target.name,
            url=target.url,
            status=status,
            http_status=response.status_code,
            latency_ms=latency_ms,
            attempts=attempts,
            missing_keys=(),
            error=error,
            checked_at=checked_at,
        )

    return CheckResult(
        name=target.name,
        url=target.url,
        status="fail",
        http_status=None,
        latency_ms=0.0,
        attempts=attempts,
        missing_keys=(),
        error=last_error or "Unknown failure.",
        checked_at=checked_at,
    )


async def run_all_checks(
    targets: list[CheckTarget],
    max_concurrency: int = 5,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[CheckResult]:
    """Run all endpoint checks concurrently with a semaphore cap."""
    semaphore = asyncio.Semaphore(max(1, max_concurrency))
    headers = {"User-Agent": "api-pulse/1.0"}

    async with httpx.AsyncClient(headers=headers, transport=transport) as client:
        async def bounded_check(target: CheckTarget) -> CheckResult:
            async with semaphore:
                return await check_single_target(client, target)

        return await asyncio.gather(*(bounded_check(t) for t in targets))
