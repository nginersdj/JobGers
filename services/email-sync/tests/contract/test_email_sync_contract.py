"""Contract tests for SVC-005 API-011..012, EVT-003/004/006/007, isolation, and EmailSyncFake."""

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
from fastapi import FastAPI, Header, HTTPException, Query
from jobgers_shared.core_ports import DictSecretStore, FrozenClock
from jobgers_shared.ids import new_uuid7
from jobgers_shared.outbox import InMemoryEventBus
from services.email_sync.adapters.email.fake_inbox import FakeReadOnlyInbox
from services.email_sync.adapters.http_tracker_client import HttpTrackerClient
from services.email_sync.application.config import EmailSyncSettings
from services.email_sync.domain.entities import (
    EVENT_EMAIL_AMBIGUOUS_FLAGGED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_INTEGRATION_ISSUE,
    TrackedApplicationCandidate,
)
from services.email_sync.ports.email_reader import EmailReader
from services.email_sync.ports.tracker_client import TrackerClient

from contracts.fakes.email_sync_fake import (
    EmailSyncFake,
    IncomingEmailInput,
    InMemoryEmailSyncClient,
)
from contracts.fakes.tracker_fake import TrackerFake
from contracts.ports.protocols import EmailSnippet

REPO_ROOT = Path(__file__).resolve().parents[4]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi" / "svc-005-email-sync.yaml"
EVENTS_DIR = REPO_ROOT / "contracts" / "events"
EML_FIXTURES_DIR = REPO_ROOT / "services" / "email-sync" / "tests" / "fixtures" / "eml"
SESSION_SECRET = "contract-test-session-secret-ph10"
FROZEN_NOW = datetime(2026, 4, 21, 12, 0, 0, tzinfo=UTC)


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
        for key, prop_schema in props.items():
            if key in instance_dict:
                _assert_matches_schema(instance_dict[key], prop_schema, components)
        return

    if schema_type == "array":
        assert isinstance(instance, list)
        item_schema = cast(dict[str, Any], schema.get("items", {}))
        for item in cast(list[Any], instance):
            _assert_matches_schema(item, item_schema, components)
        return

    if schema_type == "string":
        assert isinstance(instance, str)
        if "enum" in schema:
            assert instance in cast(list[str], schema["enum"])
        if schema.get("format") == "uuid":
            _assert_uuid(instance)
        elif schema.get("format") == "date-time":
            _assert_iso_datetime(instance)
        if "maxLength" in schema:
            assert len(instance) <= int(schema["maxLength"])
        return

    if schema_type == "integer":
        assert isinstance(instance, int) and not isinstance(instance, bool)
        if "minimum" in schema:
            assert instance >= int(schema["minimum"])
        return

    if schema_type == "number":
        assert isinstance(instance, (int, float)) and not isinstance(instance, bool)
        if "minimum" in schema:
            assert instance >= float(schema["minimum"])
        if "maximum" in schema:
            assert instance <= float(schema["maximum"])
        return

    if schema_type == "boolean":
        assert isinstance(instance, bool)


def _assert_problem_details(
    response: httpx.Response,
    expected_code: str,
    spec: dict[str, Any],
) -> None:
    assert "application/problem+json" in response.headers.get("content-type", "")
    body = response.json()
    _assert_matches_schema(
        body,
        cast(dict[str, Any], spec["components"]["schemas"]["ProblemDetails"]),
        cast(dict[str, Any], spec["components"]),
    )
    assert body["status"] == response.status_code
    assert body["error_code"] == expected_code


class _StubTrackerClient:
    def __init__(self, tracker: TrackerFake | None = None) -> None:
        self.tracker = tracker or TrackerFake()

    async def list_active_applications(
        self,
        *,
        correlation_id: str | None = None,
    ) -> list[TrackedApplicationCandidate]:
        del correlation_id
        return [
            TrackedApplicationCandidate(
                id=app.id,
                company=app.company,
                role_title=app.role_title,
                status=app.status,
            )
            for app in self.tracker.list_applications(limit=100).items
            if app.status not in {"Offer", "Rejected", "Withdrawn"}
        ]


def _headers(*, correlation_id: str | None = None) -> dict[str, str]:
    hdrs = {"X-Jobgers-Session": SESSION_SECRET}
    if correlation_id is not None:
        hdrs["X-Correlation-ID"] = correlation_id
    return hdrs


def _build_contract_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    clock: FrozenClock | None = None,
    tracker_client: TrackerClient | None = None,
    email_reader: EmailReader | None = None,
    event_bus: InMemoryEventBus | None = None,
) -> tuple[FastAPI, FrozenClock, InMemoryEventBus]:
    db_path = tmp_path / "contract_email_sync.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("EMAIL_SYNC_DB_PATH", str(db_path))
    monkeypatch.setenv("EMAIL_ADAPTER", "fake")
    monkeypatch.setenv("EMAIL_LOOKBACK_DAYS", "30")
    monkeypatch.setenv("EMAIL_CONFIDENCE_THRESHOLD", "0.85")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    from services.email_sync.api.main import create_app

    resolved_clock = clock or FrozenClock(FROZEN_NOW)
    resolved_bus = event_bus or InMemoryEventBus()
    app = create_app(
        EmailSyncSettings(),
        clock=resolved_clock,
        secret_store=DictSecretStore({}),
        tracker_client=tracker_client or _StubTrackerClient(),
        email_reader=email_reader or FakeReadOnlyInbox.from_eml_directory(EML_FIXTURES_DIR),
        event_bus=resolved_bus,
        auto_create_tables=True,
    )
    return app, resolved_clock, resolved_bus


# ---------------------------------------------------------------------------
# OpenAPI Parity & Query Parameter Contract
# ---------------------------------------------------------------------------


def test_API011_API012_openapi_paths_and_methods_match_spec(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-011, API-012: Live FastAPI OpenAPI matches contracts/openapi/svc-005-email-sync.yaml."""
    spec = _load_openapi_spec()
    app, _clock, _bus = _build_contract_app(tmp_path, monkeypatch)
    live_openapi = app.openapi()

    spec_paths = cast(dict[str, dict[str, Any]], spec["paths"])
    live_paths_normalized: dict[str, dict[str, Any]] = {
        _normalize_path_params(path): methods
        for path, methods in cast(dict[str, dict[str, Any]], live_openapi["paths"]).items()
    }

    http_methods = {"get", "post", "put", "patch", "delete"}
    for path, path_item in spec_paths.items():
        norm = _normalize_path_params(path)
        assert norm in live_paths_normalized, f"Missing OpenAPI path {path}"
        for method in path_item:
            if method.lower() in http_methods:
                assert method.lower() in live_paths_normalized[norm], (
                    f"Missing method {method.upper()} on {path}"
                )

    ambig_params = {
        p["name"] for p in live_paths_normalized["/v1/email/ambiguous"]["get"].get("parameters", [])
    }
    assert {"limit", "cursor"}.issubset(ambig_params)

    assert "/metrics" in live_paths_normalized
    assert "get" in live_paths_normalized["/metrics"]
    assert "/internal/events" in live_paths_normalized
    assert "post" in live_paths_normalized["/internal/events"]


# ---------------------------------------------------------------------------
# SEC-001 Session Enforcement, /healthz, /readyz, /metrics (MET-004)
# ---------------------------------------------------------------------------


async def test_SEC001_health_metrics_and_session_enforcement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-001, MET-004: Public health probes, 403 FORBIDDEN_SESSION, and Prometheus metrics."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])
    app, _clock, _bus = _build_contract_app(tmp_path, monkeypatch)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8005",
        ) as client,
    ):
        health = await client.get("/healthz")
        assert health.status_code == 200
        _assert_matches_schema(health.json(), schemas["HealthResponse"], components)
        _assert_uuid(health.headers["X-Correlation-ID"])

        ready = await client.get("/readyz")
        assert ready.status_code == 200
        _assert_matches_schema(ready.json(), schemas["HealthResponse"], components)

        cid = new_uuid7()
        protected: list[tuple[str, str, dict[str, Any] | None]] = [
            ("GET", "/v1/email/connection", None),
            (
                "PUT",
                "/v1/email/connection",
                {
                    "adapter_type": "imap",
                    "email_address": "me@example.com",
                    "imap_host": "imap.gmail.com",
                },
            ),
            ("DELETE", "/v1/email/connection", None),
            ("POST", "/v1/email/check", None),
            ("GET", "/v1/email/ambiguous", None),
            (
                "POST",
                f"/v1/email/ambiguous/{new_uuid7()}/resolve",
                {"action": "dismiss"},
            ),
            (
                "POST",
                "/internal/events",
                {
                    "event_id": new_uuid7(),
                    "correlation_id": cid,
                    "requested_at": "2026-04-21T12:00:00Z",
                },
            ),
            ("GET", "/metrics", None),
        ]
        for method, path, body in protected:
            missing = await client.request(
                method,
                path,
                headers={"X-Correlation-ID": cid},
                json=body,
            )
            assert missing.status_code == 403, f"Expected 403 for {method} {path}"
            assert missing.headers["X-Correlation-ID"] == cid
            _assert_problem_details(missing, "FORBIDDEN_SESSION", spec)

            wrong = await client.request(
                method,
                path,
                headers={"X-Jobgers-Session": "wrong-secret", "X-Correlation-ID": cid},
                json=body,
            )
            assert wrong.status_code == 403
            _assert_problem_details(wrong, "FORBIDDEN_SESSION", spec)

        metrics = await client.get("/metrics", headers=_headers(correlation_id=cid))
        assert metrics.status_code == 200
        metrics_text = metrics.text
        assert "jobgers_email_sync_requests_total" in metrics_text
        assert "jobgers_email_sync_auto_matched_total" in metrics_text
        assert "jobgers_email_sync_ambiguous_flagged_total" in metrics_text
        assert "jobgers_email_sync_ignored_total" in metrics_text
        assert "jobgers_email_sync_auth_expired_total" in metrics_text


# ---------------------------------------------------------------------------
# HTTP Schemas, Error Envelopes (401/404/409/422/503) & EVT-003/004/006/007
# ---------------------------------------------------------------------------


async def test_API011_API012_schemas_errors_and_events_match_contracts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-011..012, EVT-003/004/006/007: OpenAPI DTOs, error envelopes, & Event JSON Schemas."""
    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])
    evt003_schema = _load_event_schema("evt-003-email-status-detected.schema.json")
    evt004_schema = _load_event_schema("evt-004-email-ambiguous-flagged.schema.json")
    evt006_schema = _load_event_schema("evt-006-integration-issue.schema.json")
    evt007_schema = _load_event_schema("evt-007-data-clear-requested.schema.json")

    tracker = TrackerFake()
    tracker.create_application(company="Acme India", role_title="Senior Engineer")
    zepto_be = tracker.create_application(company="Zepto", role_title="Backend Engineer")
    tracker.create_application(company="Zepto", role_title="Data Engineer")

    inbox = FakeReadOnlyInbox.from_eml_directory(EML_FIXTURES_DIR)
    inbox.add_snippet(
        EmailSnippet(
            provider_message_id="<zepto-ambiguous-extra@zeptonow.com>",
            sender="careers@zeptonow.com",
            subject="Your Zepto application update",
            received_at=FROZEN_NOW - timedelta(hours=1),
            snippet="Our Zepto team is reviewing your application.",
        )
    )
    bus = InMemoryEventBus()
    app, _clock, _bus = _build_contract_app(
        tmp_path,
        monkeypatch,
        tracker_client=_StubTrackerClient(tracker),
        email_reader=inbox,
        event_bus=bus,
    )
    cid = new_uuid7()
    hdrs = _headers(correlation_id=cid)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8005",
        ) as client,
    ):
        # 1. GET /v1/email/connection before setup -> 200 Disconnected
        initial_conn = await client.get("/v1/email/connection", headers=hdrs)
        assert initial_conn.status_code == 200
        _assert_matches_schema(initial_conn.json(), schemas["EmailConnection"], components)
        assert initial_conn.json()["status"] == "Disconnected"

        # 2. POST /v1/email/check before setup -> 503 EMAIL_PROVIDER_UNREACHABLE
        unconfigured_check = await client.post("/v1/email/check", headers=hdrs)
        assert unconfigured_check.status_code == 503
        _assert_problem_details(unconfigured_check, "EMAIL_PROVIDER_UNREACHABLE", spec)

        # 3. PUT /v1/email/connection invalid email -> 422 VALIDATION_ERROR
        bad_put = await client.put(
            "/v1/email/connection",
            headers=hdrs,
            json={"adapter_type": "imap", "email_address": "not-an-email"},
        )
        assert bad_put.status_code == 422
        _assert_problem_details(bad_put, "VALIDATION_ERROR", spec)

        # 4. PUT /v1/email/connection valid -> 200 Connected
        ok_put = await client.put(
            "/v1/email/connection",
            headers=hdrs,
            json={
                "adapter_type": "imap",
                "email_address": "candidate@example.com",
                "imap_host": "imap.gmail.com",
            },
        )
        assert ok_put.status_code == 200
        _assert_matches_schema(ok_put.json(), schemas["EmailConnection"], components)
        assert ok_put.json()["status"] == "Connected"

        # 5. POST /v1/email/check -> 200 EmailCheckSummary + EVT-003 & EVT-004 schema checks
        check_resp = await client.post("/v1/email/check", headers=hdrs)
        assert check_resp.status_code == 200
        _assert_matches_schema(check_resp.json(), schemas["EmailCheckSummary"], components)
        assert check_resp.json() == {"auto_updated": 1, "ambiguous_flagged": 2, "ignored": 2}

        evt003_auto = [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]
        evt004_list = [e for e in bus.published if e.event_type == EVENT_EMAIL_AMBIGUOUS_FLAGGED]
        assert len(evt003_auto) == 1
        _assert_matches_schema(evt003_auto[0].payload, evt003_schema)
        assert len(evt004_list) == 2
        for evt in evt004_list:
            _assert_matches_schema(evt.payload, evt004_schema)

        # 6. GET /v1/email/ambiguous paginated (limit=1 -> 2 pages)
        page1 = await client.get("/v1/email/ambiguous", headers=hdrs, params={"limit": 1})
        assert page1.status_code == 200
        _assert_matches_schema(page1.json(), schemas["AmbiguousEmailListResponse"], components)
        assert len(page1.json()["items"]) == 1
        assert page1.json()["next_cursor"] is not None

        page2 = await client.get(
            "/v1/email/ambiguous",
            headers=hdrs,
            params={"limit": 1, "cursor": page1.json()["next_cursor"]},
        )
        assert page2.status_code == 200
        _assert_matches_schema(page2.json(), schemas["AmbiguousEmailListResponse"], components)
        assert len(page2.json()["items"]) == 1
        assert page2.json()["next_cursor"] is None

        ambig_id = page1.json()["items"][0]["id"]

        # 7. POST /v1/email/ambiguous/{id}/resolve error envelopes: 422, 200, 409, 404
        missing_app_id = await client.post(
            f"/v1/email/ambiguous/{ambig_id}/resolve",
            headers=hdrs,
            json={"action": "assign"},
        )
        assert missing_app_id.status_code == 422
        _assert_problem_details(missing_app_id, "APPLICATION_ID_REQUIRED", spec)

        resolved_ok = await client.post(
            f"/v1/email/ambiguous/{ambig_id}/resolve",
            headers=hdrs,
            json={"action": "assign", "tracked_application_id": zepto_be.id},
        )
        assert resolved_ok.status_code == 200
        _assert_matches_schema(resolved_ok.json(), schemas["EmailScanEvent"], components)
        assert resolved_ok.json()["match_status"] == "ManuallyAssigned"

        evt003_all = [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]
        assert len(evt003_all) == 2
        assert evt003_all[1].payload["manual"] is True
        _assert_matches_schema(evt003_all[1].payload, evt003_schema)

        already_resolved = await client.post(
            f"/v1/email/ambiguous/{ambig_id}/resolve",
            headers=hdrs,
            json={"action": "dismiss"},
        )
        assert already_resolved.status_code == 409
        _assert_problem_details(already_resolved, "INVALID_EMAIL_REVIEW_TRANSITION", spec)

        unknown_id = await client.post(
            f"/v1/email/ambiguous/{new_uuid7()}/resolve",
            headers=hdrs,
            json={"action": "dismiss"},
        )
        assert unknown_id.status_code == 404
        _assert_problem_details(unknown_id, "EMAIL_EVENT_NOT_FOUND", spec)

        # 8. Auth expired -> 401 EMAIL_AUTH_EXPIRED + EVT-006 schema validation
        inbox.simulate_auth_expired = True
        expired_check = await client.post("/v1/email/check", headers=hdrs)
        assert expired_check.status_code == 401
        _assert_problem_details(expired_check, "EMAIL_AUTH_EXPIRED", spec)

        evt006_list = [e for e in bus.published if e.event_type == EVENT_INTEGRATION_ISSUE]
        assert len(evt006_list) == 1
        _assert_matches_schema(evt006_list[0].payload, evt006_schema)

        # 9. DELETE /v1/email/connection -> 200 Disconnected
        del_resp = await client.delete("/v1/email/connection", headers=hdrs)
        assert del_resp.status_code == 200
        _assert_matches_schema(del_resp.json(), schemas["EmailConnection"], components)
        assert del_resp.json()["status"] == "Disconnected"

        # 10. EVT-007 additive v1 compatibility validated against evt-007 schema
        evt007_payload = {
            "event_id": new_uuid7(),
            "correlation_id": cid,
            "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "additive_v1_field": "compatible",
        }
        _assert_matches_schema(evt007_payload, evt007_schema)
        wipe_resp = await client.post("/internal/events", headers=hdrs, json=evt007_payload)
        assert wipe_resp.status_code == 200
        assert wipe_resp.json()["status"] == "wiped"


# ---------------------------------------------------------------------------
# Isolation Proof via TrackerFake (API-009) & FakeReadOnlyInbox (PORT-003)
# ---------------------------------------------------------------------------


async def test_SVC005_isolation_with_tracker_fake_http_and_fake_inbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tech PRD §17.3 Isolation Proof: SVC-005 runs with TrackerFake (API-009) over HTTP."""
    tracker_fake = TrackerFake()
    acme = tracker_fake.create_application(company="Acme India", role_title="Senior Engineer")
    tracker_fake.create_application(company="Zepto", role_title="Backend Engineer")
    tracker_fake.create_application(company="Zepto", role_title="Data Engineer")
    # Terminal Offer application should be ignored as an active candidate
    offer_app = tracker_fake.create_application(company="Razorpay", role_title="Staff Engineer")
    tracker_fake.update_application(offer_app.id, status="Offer")

    tracker_asgi = FastAPI()

    @tracker_asgi.get("/v1/applications")
    async def _fake_list_applications(
        limit: int = Query(default=50),
        cursor: str | None = Query(default=None),
        x_jobgers_session: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if x_jobgers_session != SESSION_SECRET:
            raise HTTPException(status_code=403, detail="FORBIDDEN_SESSION")
        return tracker_fake.list_applications(limit=limit, cursor=cursor).model_dump(mode="json")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=tracker_asgi),
        base_url="http://127.0.0.1:8004",
    ) as tracker_http:
        http_tracker_client = HttpTrackerClient(
            base_url="http://127.0.0.1:8004",
            session_secret=SESSION_SECRET,
            client=tracker_http,
        )
        bus = InMemoryEventBus()
        app, _clock, _bus = _build_contract_app(
            tmp_path,
            monkeypatch,
            tracker_client=http_tracker_client,
            email_reader=FakeReadOnlyInbox.from_eml_directory(EML_FIXTURES_DIR),
            event_bus=bus,
        )
        hdrs = _headers(correlation_id=new_uuid7())

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://127.0.0.1:8005",
            ) as email_client,
        ):
            assert (
                await email_client.put(
                    "/v1/email/connection",
                    headers=hdrs,
                    json={
                        "adapter_type": "imap",
                        "email_address": "candidate@example.com",
                        "imap_host": "imap.gmail.com",
                    },
                )
            ).status_code == 200

            scan = await email_client.post("/v1/email/check", headers=hdrs)
            assert scan.status_code == 200
            # Acme auto-updated, Zepto flagged ambiguous, Razorpay (Offer terminal) & Promo ignored
            assert scan.json() == {"auto_updated": 1, "ambiguous_flagged": 1, "ignored": 2}

            evt003 = [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]
            assert len(evt003) == 1
            assert evt003[0].payload["tracked_application_id"] == acme.id
            assert evt003[0].payload["new_status"] == "Interview"


# ---------------------------------------------------------------------------
# EmailSyncFake / InMemoryEmailSyncClient Contract Parity
# ---------------------------------------------------------------------------


def test_API011_API012_email_sync_fake_matches_openapi_and_state_machines() -> None:
    """API-011, API-012, BR-006, SM-005, SM-006: EmailSyncFake contract parity."""
    assert InMemoryEmailSyncClient is EmailSyncFake

    spec = _load_openapi_spec()
    components = cast(dict[str, Any], spec["components"])
    schemas = cast(dict[str, dict[str, Any]], components["schemas"])

    fake = InMemoryEmailSyncClient()
    disconnected = fake.get_connection()
    assert disconnected.status == "Disconnected"
    _assert_matches_schema(
        disconnected.model_dump(mode="json"),
        schemas["EmailConnection"],
        components,
    )

    with pytest.raises(Exception) as unconf_exc:
        fake.check_emails()
    assert getattr(unconf_exc.value, "code", None) == "EMAIL_PROVIDER_UNREACHABLE"
    assert getattr(unconf_exc.value, "status_code", None) == 503

    conn = fake.put_connection(
        adapter_type="imap",
        email_address="candidate@example.com",
        imap_host="imap.gmail.com",
    )
    assert conn.status == "Connected"
    _assert_matches_schema(conn.model_dump(mode="json"), schemas["EmailConnection"], components)

    acme_id = new_uuid7()
    zepto_1 = new_uuid7()
    zepto_2 = new_uuid7()
    summary = fake.check_emails(
        incoming_messages=[
            IncomingEmailInput(
                provider_message_id="<acme-1@acmeindia.in>",
                sender="talent@acmeindia.in",
                subject="Interview Invitation: Acme India — Senior Engineer",
                received_at="2026-04-21T09:00:00Z",
                snippet="Invite you to schedule technical interview.",
                detected_status="Interview",
                confidence_score=0.95,
                candidate_company="Acme India",
                candidate_app_ids=[acme_id],
            ),
            IncomingEmailInput(
                provider_message_id="<zepto-1@zeptonow.com>",
                sender="careers@zeptonow.com",
                subject="Update on your Zepto application",
                received_at="2026-04-21T10:00:00Z",
                snippet="Reviewing your Zepto application.",
                detected_status="UnderReview",
                confidence_score=0.45,
                candidate_company="Zepto",
                candidate_app_ids=[zepto_1, zepto_2],
            ),
            IncomingEmailInput(
                provider_message_id="<promo-1@example.com>",
                sender="news@example.com",
                subject="Weekly Tech Deals",
                received_at="2026-04-21T11:00:00Z",
                snippet="50% off cloud tools.",
            ),
        ]
    )
    _assert_matches_schema(
        summary.model_dump(mode="json"),
        schemas["EmailCheckSummary"],
        components,
    )
    assert summary.auto_updated == 1
    assert summary.ambiguous_flagged == 1
    assert summary.ignored == 1

    ambig_page = fake.list_ambiguous()
    _assert_matches_schema(
        ambig_page.model_dump(mode="json"),
        schemas["AmbiguousEmailListResponse"],
        components,
    )
    assert len(ambig_page.items) == 1

    zepto_evt = ambig_page.items[0]
    with pytest.raises(Exception) as req_exc:
        fake.resolve_ambiguous(zepto_evt.id, action="assign")
    assert getattr(req_exc.value, "code", None) == "APPLICATION_ID_REQUIRED"
    assert getattr(req_exc.value, "status_code", None) == 422

    resolved = fake.resolve_ambiguous(
        zepto_evt.id,
        action="assign",
        tracked_application_id=zepto_1,
    )
    _assert_matches_schema(
        resolved.model_dump(mode="json"),
        schemas["EmailScanEvent"],
        components,
    )
    assert resolved.match_status == "ManuallyAssigned"

    with pytest.raises(Exception) as conflict_exc:
        fake.resolve_ambiguous(zepto_evt.id, action="dismiss")
    assert getattr(conflict_exc.value, "code", None) == "INVALID_EMAIL_REVIEW_TRANSITION"
    assert getattr(conflict_exc.value, "status_code", None) == 409

    with pytest.raises(Exception) as missing_exc:
        fake.resolve_ambiguous(new_uuid7(), action="dismiss")
    assert getattr(missing_exc.value, "code", None) == "EMAIL_EVENT_NOT_FOUND"
    assert getattr(missing_exc.value, "status_code", None) == 404

    fake.mark_connection_expired()
    with pytest.raises(Exception) as expired_exc:
        fake.check_emails()
    assert getattr(expired_exc.value, "code", None) == "EMAIL_AUTH_EXPIRED"
    assert getattr(expired_exc.value, "status_code", None) == 401

    after_delete = fake.delete_connection()
    assert after_delete.status == "Disconnected"
    _assert_matches_schema(
        after_delete.model_dump(mode="json"),
        schemas["EmailConnection"],
        components,
    )

    fake.clear_data()
    assert fake.get_connection().status == "Disconnected"
    assert fake.list_ambiguous().items == []
