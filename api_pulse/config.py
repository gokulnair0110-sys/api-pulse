"""Configuration loader and validator for API Pulse endpoint checks."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class CheckTarget:
    name: str
    url: str
    method: str = "GET"
    expected_status: int = 200
    max_latency_ms: float = 2000.0
    required_keys: tuple[str, ...] = field(default_factory=tuple)
    timeout_seconds: float = 8.0
    retries: int = 2


def load_targets(config_path: Path) -> list[CheckTarget]:
    """Read and validate endpoint targets from a JSON config file."""
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("Config file must contain a non-empty JSON array of checks.")

    targets: list[CheckTarget] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"Check #{index + 1} must be a JSON object.")
        name = str(item.get("name", "")).strip()
        url = str(item.get("url", "")).strip()
        if not name or not url.startswith(("http://", "https://")):
            raise ValueError(f"Check #{index + 1} requires a non-empty 'name' and an http(s) 'url'.")

        method = str(item.get("method", "GET")).upper()
        if method not in {"GET", "HEAD", "POST"}:
            raise ValueError(f"Check '{name}' has unsupported HTTP method '{method}'.")

        keys = item.get("required_keys", [])
        if not isinstance(keys, list) or not all(isinstance(k, str) and k.strip() for k in keys):
            raise ValueError(f"Check '{name}' field 'required_keys' must be a list of strings.")

        targets.append(
            CheckTarget(
                name=name,
                url=url,
                method=method,
                expected_status=int(item.get("expected_status", 200)),
                max_latency_ms=float(item.get("max_latency_ms", 2000.0)),
                required_keys=tuple(k.strip() for k in keys),
                timeout_seconds=float(item.get("timeout_seconds", 8.0)),
                retries=max(0, int(item.get("retries", 2))),
            )
        )
    return targets
