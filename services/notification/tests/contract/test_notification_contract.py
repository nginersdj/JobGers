"""Contract tests for SVC-006 API-013 OpenAPI, EVT-001/003..007 schemas, and NotificationFake."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import yaml
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7

from contracts.fakes.notification_fake import InMemoryNotificationClient, NotificationFake
from services.notification.api.main import create_app
from services.notification.application.config import NotificationSettings

REPO_ROOT = Path(__file__).resolve().parents[4]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi" / "svc-006-notification.yaml"
EVENTS_DIR = REPO_ROOT / "contracts" / "events"
SESSION_SECRET = "contract-test-session-secret-ph04"
FROZEN_NOW = datetime(2026, 3, 20, 12, 0, 0, tzinfo=UTC)


def _load_openapi_spec() -> dict[str, Any]:
    with OPENAPI_PATH.open("r", encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh)
    assert isinstance(loaded, dict)
    return cast(dict[str, Any], loaded)


def _load_event_schema(filename: str) -> dict[str, Any]:
    with (EVENTS_DIR / filename).open("r", encoding="utf-8") as fh:
        loaded = json.load(fh)
    assert isinstance(loaded, dict)
    return cast(dict[str, Any], loaded)


def _normalize_path_params(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{param}", path)


def _assert_uuid(value: Any) -> None:
    assert isinstance(value, str)
    uuid.UUID(value)


def _assert_iso_datetime(value: Any) -> None:
    assert isinstance(value, str)
    datetime.fromisoformat(value.replace("Z", "+00:00"))


def _assert_matches_schema(
    instance: Any,
    schema: dict[str, Any],
    components: dict[str, Any] | None = None,
) -> None:
    if "$ref" in schema:
        assert components is not None
        ref = str(schema["$ref"])
        name = ref.rsplit("/", 1)[-1]
        schemas = cast(dict[str, Any], components["schemas"])
        _assert_matches_schema(instance, cast(dict[str, Any], schemas[name]), components)
        return

    raw_type: Any = schema.get("type")
    if isinstance(raw_type, list):
        raw_types = [str(item) for item in cast(list[Any], raw_type)]
        if instance is None and "null" in raw_types:
            return
        non_null = [t for t in raw_types if t != "null"]
        assert len(non_null) == 1
        schema_type = non_null[0]
    else:
        schema_type = str(raw_type) if raw_type is not None else ""

    if schema_type == "object":
        assert isinstance(instance, dict)
        instance_dict = cast(dict[str, Any], instance)
        for req_key in cast(list[str], schema.get("required", [])):
            assert req_key in instance_dict, f"Missing required key {req_key}"
        props = cast(dict[str, dict[str, Any]], schema.get("properties", {}))
        if schema.get("additionalProperties") is False:
            extra_keys = set(instance_dict) - set(props)
            assert not extra_keys, f"Unexpected additionalProperties: {extra_keys}"
        for prop_name, prop_schema in props.items():
            if prop_name in instance_dict:
                _assert_matches_schema(instance_dict[prop_name], prop_schema, components)
    elif schema_type == "array":
        assert isinstance(instance, list)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            typed_item_schema = cast(dict[str, Any], item_schema)
            for item in cast(list[Any], instance):
                _assert_matches_schema(item, typed_item_schema, components)
    elif schema_type == "string":
        assert isinstance(instance, str)
        if "enum" in schema:
            assert instance in cast(list[str], schema["enum"])
        if schema.get("format") == "uuid":
            _assert_uuid(instance)
        elif schema.get("format") == "date-time":
            _assert_iso_datetime(instance)
        if "minLength" in schema:
            assert len(instance) >= int(schema["minLength"])
        if "maxLength" in schema:
            assert len(instance) <= int(schema["maxLength"])
    elif schema_type == "integer":
        assert isinstance(instance, int) and not isinstance(instance, bool)
        if "minimum" in schema:
            assert instance >= int(schema["minimum"])
    elif schema_type == "boolean":
        assert isinstance(instance, bool)


def _create_contract_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> FastAPI:
    monkeypatch.setenv("NOTIFICATION_DB_PATH", str(tmp_path / "contract_notification.db"))
    monkeypatch.setenv("NOTIFICATION_RETENTION_DAYS", "90")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("JOBGERS_LOG_LEVEL", "INFO")
    settings = NotificationSettings()
    return create_app(settings, clock=FrozenClock(FROZEN_NOW))


def test_openapi_paths_and_methods_match_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAPI: FastAPI routes cover every path and method in svc-006-notification.yaml."""
    spec = _load_openapi_spec()
    app = _create_contract_app(tmp_path, monkeypatch)
    live_openapi = app.openapi()

    spec_paths = cast(dict[str, dict[str, Any]], spec["paths"])
    live_paths_normalized = {
        _normalize_path_params(path): methods
        for path, methods in cast(dict[str, dict[str, Any]], live_openapi["paths"]).items()
    }
    for path, methods in spec_paths.items():
        norm_path = _normalize_path_params(path)
        assert norm_path in live_paths_normalized, f"Missing OpenAPI path: {path}"
        for method in methods:
            assert method in live_paths_normalized[norm_path], (
                f"Missing HTTP method {method.upper()} for {path}"
            )

    assert "/internal/events" in live_paths_normalized
    assert "post" in live_paths_normalized["/internal/events"]
    assert "/metrics" in live_paths_normalized
    assert "get" in live_paths_normalized["/metrics"]


async def test_API013_endpoints_security_and_metrics_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-013 & SEC-001: Verifies health exemptions, 403 FORBIDDEN_SESSION, and /metrics."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    app = _create_contract_app(tmp_path, monkeypatch)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8006",
        ) as client,
    ):
        # 1. /healthz and /readyz accessible without X-Jobgers-Session
        health = await client.get("/healthz")
        assert health.status_code == 200
        _assert_matches_schema(health.json(), schemas["HealthResponse"], components)
        _assert_uuid(health.headers["X-Correlation-ID"])

        ready = await client.get("/readyz")
        assert ready.status_code == 200
        _assert_matches_schema(ready.json(), schemas["HealthResponse"], components)

        # 2. SEC-001: 403 FORBIDDEN_SESSION when X-Jobgers-Session is missing or invalid
        custom_cid = new_uuid7()
        protected_calls = [
            ("GET", "/v1/notifications", None),
            ("POST", "/v1/notifications/read-all", None),
            ("PATCH", f"/v1/notifications/{new_uuid7()}/dismiss", None),
            (
                "POST",
                "/internal/events",
                {
                    "event_id": new_uuid7(),
                    "correlation_id": custom_cid,
                    "requested_at": "2026-03-20T12:00:00Z",
                },
            ),
            ("GET", "/metrics", None),
        ]
        for method, path, body in protected_calls:
            missing_resp = await client.request(
                method,
                path,
                headers={"X-Correlation-ID": custom_cid},
                json=body,
            )
            assert missing_resp.status_code == 403, f"Expected 403 for {method} {path}"
            assert missing_resp.headers["content-type"].startswith("application/problem+json")
            assert missing_resp.headers["X-Correlation-ID"] == custom_cid
            missing_json = missing_resp.json()
            assert missing_json["error_code"] == "FORBIDDEN_SESSION"
            _assert_matches_schema(missing_json, schemas["ProblemDetails"], components)

            wrong_resp = await client.request(
                method,
                path,
                headers={"X-Jobgers-Session": "wrong-secret", "X-Correlation-ID": custom_cid},
                json=body,
            )
            assert wrong_resp.status_code == 403, (
                f"Expected 403 on wrong secret for {method} {path}"
            )
            assert wrong_resp.json()["error_code"] == "FORBIDDEN_SESSION"

        auth_headers = {"X-Jobgers-Session": SESSION_SECRET, "X-Correlation-ID": custom_cid}

        # 3. Seed one notification and verify API-013 list, read-all, dismiss, and 404
        ingest = await client.post(
            "/internal/events",
            headers=auth_headers,
            json={
                "event_id": new_uuid7(),
                "event_type": "discovery.fetch_completed.v1",
                "correlation_id": custom_cid,
                "occurred_at": "2026-03-20T12:00:00Z",
                "payload": {
                    "run_id": new_uuid7(),
                    "new_unique_count": 21,
                    "below_target_20": False,
                    "failed_sources": [],
                },
            },
        )
        assert ingest.status_code == 200
        notif_id = ingest.json()["notification_id"]

        list_resp = await client.get("/v1/notifications", headers=auth_headers)
        assert list_resp.status_code == 200
        assert list_resp.headers["X-Correlation-ID"] == custom_cid
        _assert_matches_schema(list_resp.json(), schemas["NotificationListResponse"], components)

        read_all_resp = await client.post("/v1/notifications/read-all", headers=auth_headers)
        assert read_all_resp.status_code == 200
        _assert_matches_schema(read_all_resp.json(), schemas["ReadAllResponse"], components)

        dismiss_resp = await client.patch(
            f"/v1/notifications/{notif_id}/dismiss",
            headers=auth_headers,
        )
        assert dismiss_resp.status_code == 200
        _assert_matches_schema(dismiss_resp.json(), schemas["Notification"], components)

        not_found_resp = await client.patch(
            f"/v1/notifications/{new_uuid7()}/dismiss",
            headers=auth_headers,
        )
        assert not_found_resp.status_code == 404
        assert not_found_resp.headers["content-type"].startswith("application/problem+json")
        assert not_found_resp.json()["error_code"] == "NOTIFICATION_NOT_FOUND"
        _assert_matches_schema(not_found_resp.json(), schemas["ProblemDetails"], components)

        # 4. Invalid /internal/events envelope returns 422 ProblemDetails
        bad_env = await client.post(
            "/internal/events",
            headers=auth_headers,
            json={"event_id": new_uuid7()},
        )
        assert bad_env.status_code == 422
        assert bad_env.json()["error_code"] == "INVALID_EVENT_ENVELOPE"
        _assert_matches_schema(bad_env.json(), schemas["ProblemDetails"], components)

        # 5. /metrics returns Prometheus text exposition
        metrics_resp = await client.get("/metrics", headers=auth_headers)
        assert metrics_resp.status_code == 200
        assert "jobgers_notification_requests_total" in metrics_resp.text


async def test_EVT001_to_EVT007_event_schemas_and_v1_additive_compatibility(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EVT-001, EVT-003..EVT-007: Validates event JSON Schemas with v1.(N-1) additive fields."""
    app = _create_contract_app(tmp_path, monkeypatch)
    auth_headers = {"X-Jobgers-Session": SESSION_SECRET}

    event_cases: list[tuple[str, str, dict[str, Any], str]] = [
        (
            "evt-001-fetch-completed.schema.json",
            "discovery.fetch_completed.v1",
            {
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "run_id": new_uuid7(),
                "new_unique_count": 25,
                "below_target_20": False,
                "failed_sources": ["Instahyre"],
                "extra_future_field": "v1.next-compatible",
            },
            "created",
        ),
        (
            "evt-003-email-status-detected.schema.json",
            "email.status_detected.v1",
            {
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "tracked_application_id": new_uuid7(),
                "new_status": "Interview",
                "email_date": "2026-03-20T11:30:00Z",
                "subject": "Next steps with Razorpay",
                "snippet": "Let us schedule your system design round.",
                "manual": False,
                "extra_future_field": "v1.next-compatible",
            },
            "created",
        ),
        (
            "evt-004-email-ambiguous-flagged.schema.json",
            "email.ambiguous_flagged.v1",
            {
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "email_event_id": new_uuid7(),
                "sender": "talent@zepto.com",
                "subject": "Your Zepto application",
                "candidate_company": "Zepto",
                "candidate_app_ids": [new_uuid7(), new_uuid7()],
                "extra_future_field": "v1.next-compatible",
            },
            "created",
        ),
        (
            "evt-005-silent-followup-due.schema.json",
            "tracker.silent_followup_due.v1",
            {
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "tracked_application_id": new_uuid7(),
                "company": "Swiggy",
                "role_title": "Principal Engineer",
                "days_silent": 14,
                "extra_future_field": "v1.next-compatible",
            },
            "created",
        ),
        (
            "evt-006-integration-issue.schema.json",
            "system.integration_issue.v1",
            {
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "component": "discovery-service",
                "target_name": "LinkedIn Jobs",
                "reason": "Rate limited (HTTP 429)",
                "action_route": "/settings/sources",
                "extra_future_field": "v1.next-compatible",
            },
            "created",
        ),
        (
            "evt-007-data-clear-requested.schema.json",
            "workspace.data_clear_requested.v1",
            {
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "requested_at": "2026-03-20T12:00:00Z",
                "extra_future_field": "v1.next-compatible",
            },
            "wiped",
        ),
    ]

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8006",
        ) as client,
    ):
        for schema_file, expected_event_type, payload, expected_status in event_cases:
            schema = _load_event_schema(schema_file)
            assert schema["title"] == expected_event_type
            assert schema.get("additionalProperties") is True
            _assert_matches_schema(payload, schema)

            resp = await client.post(
                "/internal/events",
                headers=auth_headers,
                json={
                    "event_id": payload["event_id"],
                    "event_type": expected_event_type,
                    "correlation_id": payload["correlation_id"],
                    "occurred_at": "2026-03-20T12:00:00Z",
                    "payload": payload,
                },
            )
            assert resp.status_code == 200, f"Failed for {expected_event_type}: {resp.text}"
            assert resp.json()["status"] == expected_status

        # Also verify flat EVT-007 payload (SVC-001 HttpDataClearFanout) with additive field
        flat_evt007 = {
            "event_id": new_uuid7(),
            "correlation_id": new_uuid7(),
            "requested_at": "2026-03-20T12:01:00Z",
            "extra_future_field": "v1.next-compatible",
        }
        _assert_matches_schema(
            flat_evt007,
            _load_event_schema("evt-007-data-clear-requested.schema.json"),
        )
        flat_resp = await client.post("/internal/events", headers=auth_headers, json=flat_evt007)
        assert flat_resp.status_code == 200
        assert flat_resp.json()["status"] == "wiped"


def test_notification_fake_and_in_memory_client_contract_parity() -> None:
    """NotificationFake / InMemoryNotificationClient matches API-013 and COM-001..COM-005."""
    assert InMemoryNotificationClient is NotificationFake

    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    fake = InMemoryNotificationClient()

    # COM-001 create + duplicate + same-run suppression
    c1 = fake.ingest_event(
        event_id=new_uuid7(),
        event_type="discovery.fetch_completed.v1",
        correlation_id="corr-1",
        payload={
            "run_id": "run-1",
            "new_unique_count": 18,
            "below_target_20": True,
            "failed_sources": ["Lever"],
        },
        now=FROZEN_NOW,
    )
    assert c1["status"] == "created"
    c1_dup = fake.ingest_event(
        event_id=c1["event_id"],
        event_type="discovery.fetch_completed.v1",
        correlation_id="corr-1",
        payload={"run_id": "run-1", "new_unique_count": 18},
        now=FROZEN_NOW,
    )
    assert c1_dup["status"] == "duplicate"

    # COM-002 batching
    c2a = fake.ingest_event(
        event_id=new_uuid7(),
        event_type="email.status_detected.v1",
        correlation_id="email-run-1",
        payload={
            "tracked_application_id": new_uuid7(),
            "new_status": "Interview",
            "subject": "Interview invite",
        },
        now=FROZEN_NOW + timedelta(seconds=1),
    )
    c2b = fake.ingest_event(
        event_id=new_uuid7(),
        event_type="email.status_detected.v1",
        correlation_id="email-run-1",
        payload={
            "tracked_application_id": new_uuid7(),
            "new_status": "Offer",
            "subject": "Offer letter",
        },
        now=FROZEN_NOW + timedelta(seconds=2),
    )
    assert c2a["status"] == "created"
    assert c2b["status"] == "batched"
    assert c2b["notification_id"] == c2a["notification_id"]

    # COM-005 14-day cap
    app_id = new_uuid7()
    c5a = fake.ingest_event(
        event_id=new_uuid7(),
        event_type="tracker.silent_followup_due.v1",
        correlation_id="corr-5a",
        payload={
            "tracked_application_id": app_id,
            "company": "Flipkart",
            "role_title": "SDE-3",
            "days_silent": 14,
        },
        now=FROZEN_NOW + timedelta(seconds=3),
    )
    c5b = fake.ingest_event(
        event_id=new_uuid7(),
        event_type="tracker.silent_followup_due.v1",
        correlation_id="corr-5b",
        payload={
            "tracked_application_id": app_id,
            "company": "Flipkart",
            "role_title": "SDE-3",
            "days_silent": 20,
        },
        now=FROZEN_NOW + timedelta(days=6),
    )
    assert c5a["status"] == "created"
    assert c5b["status"] == "suppressed"

    # API-013 list_notifications validates against OpenAPI schema
    listed = fake.list_notifications()
    _assert_matches_schema(
        listed.model_dump(mode="json"),
        schemas["NotificationListResponse"],
        components,
    )
    assert listed.unread_count == 3

    # mark_all_read & dismiss_notification
    assert fake.mark_all_read() == 3
    dismissed = fake.dismiss_notification(str(c1["notification_id"]))
    _assert_matches_schema(
        dismissed.model_dump(mode="json"),
        schemas["Notification"],
        components,
    )
    assert dismissed.is_dismissed is True

    with pytest.raises(DomainError) as err:
        fake.dismiss_notification(new_uuid7())
    assert err.value.code == "NOTIFICATION_NOT_FOUND"
    assert err.value.status_code == 404

    # EVT-007 wipe via ingest_event
    wiped = fake.ingest_event(
        event_id=new_uuid7(),
        event_type="workspace.data_clear_requested.v1",
        correlation_id="corr-wipe",
        payload={"requested_at": "2026-03-20T12:10:00Z"},
        now=FROZEN_NOW + timedelta(minutes=10),
    )
    assert wiped["status"] == "wiped"
    assert fake.list_notifications().items == []
