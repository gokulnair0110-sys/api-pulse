"""Tests for API Pulse config validation, async checking, retries, storage, and CLI."""

import asyncio
import json

import httpx
import pytest

from api_pulse.checker import run_all_checks
from api_pulse.cli import main
from api_pulse.config import CheckTarget, load_targets
from api_pulse.reporter import format_table, send_webhook_alert
from api_pulse.storage import fetch_summary, save_results


def test_load_targets_validates_config(tmp_path):
    cfg = tmp_path / "checks.json"
    cfg.write_text(
        json.dumps([{"name": "Demo", "url": "https://example.com/health", "required_keys": ["status.ok"]}]),
        encoding="utf-8",
    )
    targets = load_targets(cfg)
    assert len(targets) == 1
    assert targets[0].required_keys == ("status.ok",)

    bad_cfg = tmp_path / "bad.json"
    bad_cfg.write_text(json.dumps([{"name": "Bad", "url": "ftp://invalid"}]), encoding="utf-8")
    with pytest.raises(ValueError):
        load_targets(bad_cfg)


def test_run_all_checks_handles_ok_schema_failure_and_5xx_retry():
    flaky_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal flaky_attempts
        if request.url.path == "/ok":
            return httpx.Response(200, json={"status": {"description": "All Systems Operational"}})
        if request.url.path == "/flaky":
            flaky_attempts += 1
            if flaky_attempts == 1:
                return httpx.Response(503, text="restarting")
            return httpx.Response(200, json={"alive": True})
        if request.url.path == "/schema-drift":
            return httpx.Response(200, json={"different_shape": True})
        return httpx.Response(404)

    targets = [
        CheckTarget(name="OK API", url="https://test.local/ok", required_keys=("status.description",)),
        CheckTarget(name="Flaky API", url="https://test.local/flaky", required_keys=("alive",), retries=2),
        CheckTarget(name="Drift API", url="https://test.local/schema-drift", required_keys=("expected.field",)),
    ]

    results = asyncio.run(run_all_checks(targets, transport=httpx.MockTransport(handler)))
    by_name = {r.name: r for r in results}

    assert by_name["OK API"].status == "ok"
    assert by_name["Flaky API"].status == "ok"
    assert by_name["Flaky API"].attempts == 2
    assert by_name["Drift API"].status == "fail"
    assert by_name["Drift API"].missing_keys == ("expected.field",)
    assert "DRIFT API" in format_table(results).upper()


def test_storage_and_cli_history(tmp_path, capsys):
    db_file = tmp_path / "pulse.db"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    targets = [CheckTarget(name="Health", url="https://test.local/health", required_keys=("ok",))]
    results = asyncio.run(run_all_checks(targets, transport=httpx.MockTransport(handler)))
    save_results(db_file, results)

    summary = fetch_summary(db_file)
    assert len(summary) == 1
    assert summary[0]["uptime_pct"] == 100.0

    exit_code = main(["history", "--db", str(db_file), "--format", "json"])
    assert exit_code == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured[0]["name"] == "Health"


def test_webhook_alert_posts_payload_on_failure():
    captured_payloads = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(204)

    target = CheckTarget(name="Broken", url="https://test.local/broken")
    failing = asyncio.run(
        run_all_checks(
            [target],
            transport=httpx.MockTransport(lambda req: httpx.Response(404)),
        )
    )
    sent = asyncio.run(
        send_webhook_alert(
            "https://discord.com/api/webhooks/123/abc",
            failing,
            transport=httpx.MockTransport(handler),
        )
    )
    assert sent is True
    assert captured_payloads
    assert "content" in captured_payloads[0]
    assert "Broken" in captured_payloads[0]["content"]
