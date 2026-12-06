"""Unit tests for `jobgers_shared` primitives (SEC-001, SEC-002, DEC-007, DEC-018, DEC-019)."""

from __future__ import annotations

import io
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from jobgers_shared.core_ports import (
    DictSecretStore,
    DotEnvSecretStore,
    FrozenClock,
    LocalFsStorage,
    SystemClock,
    TempStorage,
)
from jobgers_shared.errors import (
    DomainError,
    ProblemDetails,
    domain_error_to_problem,
    register_error_handlers,
)
from jobgers_shared.ids import new_uuid7, override_id_generator
from jobgers_shared.logging import (
    REDACTED,
    configure_logging,
    get_logger,
    scrub_sensitive_fields,
)
from jobgers_shared.middleware import (
    EXEMPT_PATHS,
    JobgersSecurityMiddleware,
    configure_cors,
    install_security_middleware,
)
from jobgers_shared.outbox import (
    InMemoryEventBus,
    LocalHttpOutboxAdapter,
    OutboxEvent,
)

# ---------------------------------------------------------------------------
# DEC-007: UUIDv7 generation and deterministic test override
# ---------------------------------------------------------------------------


def test_DEC007_new_uuid7_format_version_and_monotonic_ordering() -> None:
    generated = [new_uuid7() for _ in range(100)]
    assert len(set(generated)) == 100
    for item in generated:
        assert len(item) == 36
        parsed = uuid.UUID(item)
        assert parsed.version == 7
        assert parsed.variant == uuid.RFC_4122
    assert generated == sorted(generated)


def test_DEC007_override_id_generator_restores_on_exit_and_exception() -> None:
    counter = iter(["01950000-0000-7000-8000-000000000001", "01950000-0000-7000-8000-000000000002"])
    with override_id_generator(lambda: next(counter)):
        assert new_uuid7() == "01950000-0000-7000-8000-000000000001"
        assert new_uuid7() == "01950000-0000-7000-8000-000000000002"

    restored = uuid.UUID(new_uuid7())
    assert restored.version == 7

    with pytest.raises(RuntimeError), override_id_generator(lambda: "fixed-id"):
        assert new_uuid7() == "fixed-id"
        raise RuntimeError("boom")

    assert uuid.UUID(new_uuid7()).version == 7


# ---------------------------------------------------------------------------
# DEC-018: DomainError & RFC 7807 ProblemDetails error mapping
# ---------------------------------------------------------------------------


def test_DEC018_domain_error_to_problem_fields_and_fallback_title() -> None:
    err = DomainError(
        code="JOB_NOT_FOUND",
        message="Job listing was not found.",
        status_code=404,
        details={"job_id": "abc"},
    )
    problem = domain_error_to_problem(err, correlation_id="corr-404")
    assert isinstance(problem, ProblemDetails)
    assert problem.type == "urn:jobgers:error:JOB_NOT_FOUND"
    assert problem.title == "Not Found"
    assert problem.status == 404
    assert problem.detail == "Job listing was not found."
    assert problem.error_code == "JOB_NOT_FOUND"
    assert problem.correlation_id == "corr-404"
    assert problem.details == {"job_id": "abc"}

    custom = domain_error_to_problem(DomainError("WEIRD_CODE", "Odd status", status_code=599))
    assert custom.title == "WEIRD_CODE"
    assert custom.correlation_id is None


def _make_client(app: FastAPI, *, raise_server_exceptions: bool = True) -> httpx.Client:
    return cast(
        httpx.Client,
        TestClient(app, raise_server_exceptions=raise_server_exceptions),
    )


def test_DEC018_register_error_handlers_maps_domain_validation_and_500() -> None:
    class SamplePayload(BaseModel):
        count: int

    app = FastAPI()
    register_error_handlers(app)

    @app.get("/domain-err")
    async def raise_domain() -> dict[str, str]:
        raise DomainError("INVALID_LISTING_TRANSITION", "Cannot skip Applied", status_code=409)

    @app.post("/validate")
    async def validate_body(payload: SamplePayload) -> dict[str, int]:
        return {"count": payload.count}

    @app.get("/crash")
    async def crash() -> dict[str, str]:
        raise RuntimeError("db password=supersecret_999 connection lost")

    client = _make_client(app, raise_server_exceptions=False)

    res_domain = client.get("/domain-err", headers={"X-Correlation-ID": "cid-409"})
    assert res_domain.status_code == 409
    assert res_domain.headers["content-type"].startswith("application/problem+json")
    body_domain = res_domain.json()
    assert body_domain["error_code"] == "INVALID_LISTING_TRANSITION"
    assert body_domain["correlation_id"] == "cid-409"
    assert body_domain["detail"] == "Cannot skip Applied"

    res_val = client.post("/validate", json={"count": "not-an-int"})
    assert res_val.status_code == 422
    body_val = res_val.json()
    assert body_val["error_code"] == "VALIDATION_ERROR"
    assert body_val["status"] == 422
    assert "errors" in body_val["details"]

    res_500 = client.get("/crash", headers={"X-Correlation-ID": "cid-500"})
    assert res_500.status_code == 500
    body_500 = res_500.json()
    assert body_500["error_code"] == "INTERNAL_ERROR"
    assert body_500["correlation_id"] == "cid-500"
    assert "supersecret_999" not in res_500.text
    assert "Traceback" not in res_500.text


# ---------------------------------------------------------------------------
# SEC-002 & DEC-019: structlog JSON logging & PII/secret scrubbing
# ---------------------------------------------------------------------------


def test_SEC002_scrub_sensitive_fields_worked_example_and_nested() -> None:
    stream = io.StringIO()
    configure_logging("profile-service", level="INFO", stream=stream)
    logger = get_logger("tests.sec002")

    logger.info(
        "user_action",
        company="Razorpay",
        api_key="sk-live-secret-123",
        password="my-imap-app-password",
        token="oauth-tok-xyz",
        secret="session-secret-abc",
        authorization="Bearer top-secret-jwt",
        email_body="Dear candidate, please attend interview.",
        resume_text="Aarav Sharma full confidential resume text",
        cover_letter_text="Dear hiring manager confidential letter",
        nested={
            "apify_api_key": "apify_12345",
            "safe_note": "Bengaluru",
            "items": [{"imap_password": "hidden"}, {"role": "Senior Engineer"}],
            "pair": ("ok", {"user_token": "tok-2"}),
        },
    )

    raw_output = stream.getvalue().strip()
    record = json.loads(raw_output)
    assert record["service"] == "profile-service"
    assert record["event"] == "user_action"
    assert record["company"] == "Razorpay"
    for sensitive_key in (
        "api_key",
        "password",
        "token",
        "secret",
        "authorization",
        "email_body",
        "resume_text",
        "cover_letter_text",
    ):
        assert record[sensitive_key] == REDACTED

    assert record["nested"]["apify_api_key"] == REDACTED
    assert record["nested"]["safe_note"] == "Bengaluru"
    assert record["nested"]["items"][0]["imap_password"] == REDACTED
    assert record["nested"]["items"][1]["role"] == "Senior Engineer"
    assert record["nested"]["pair"][1]["user_token"] == REDACTED

    for raw_secret in (
        "sk-live-secret-123",
        "my-imap-app-password",
        "oauth-tok-xyz",
        "session-secret-abc",
        "Bearer top-secret-jwt",
        "Dear candidate, please attend interview.",
        "Aarav Sharma full confidential resume text",
        "Dear hiring manager confidential letter",
        "apify_12345",
        "hidden",
        "tok-2",
    ):
        assert raw_secret not in raw_output


def test_SEC002_scrub_sensitive_fields_processor_direct() -> None:
    payload: dict[str, Any] = {
        "event": "direct",
        "api_key": "abc",
        "safe": "visible",
    }
    scrubbed = scrub_sensitive_fields(None, "info", payload)
    assert scrubbed["api_key"] == REDACTED
    assert scrubbed["safe"] == "visible"


def test_DEC019_configure_logging_level_filtering_and_contextvars() -> None:
    stream = io.StringIO()
    configure_logging("pack-service", level="WARNING", stream=stream)
    logger = get_logger()
    structlog.contextvars.bind_contextvars(correlation_id="corr-log-1")
    try:
        logger.info("ignored_info")
        logger.warning("kept_warning", job_id="j-1")
    finally:
        structlog.contextvars.unbind_contextvars("correlation_id")

    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["level"] == "warning"
    assert parsed["event"] == "kept_warning"
    assert parsed["service"] == "pack-service"
    assert parsed["correlation_id"] == "corr-log-1"
    assert "timestamp" in parsed


# ---------------------------------------------------------------------------
# SEC-001 & DEC-019: Security middleware, CORS & X-Correlation-ID propagation
# ---------------------------------------------------------------------------


def _build_secured_app(
    session_secret: str = "local-launch-secret",
    log_stream: io.StringIO | None = None,
) -> FastAPI:
    if log_stream is not None:
        configure_logging("test-svc", level="INFO", stream=log_stream)
    app = FastAPI()
    install_security_middleware(app, session_secret=session_secret)
    register_error_handlers(app)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/v1/profile")
    async def profile() -> dict[str, str]:
        get_logger("route").info("profile_fetched")
        return {"name": "Aarav"}

    return app


def test_SEC001_exempt_paths_and_session_enforcement() -> None:
    assert "/healthz" in EXEMPT_PATHS
    assert "/readyz" in EXEMPT_PATHS

    app = _build_secured_app("secret-123")
    client = _make_client(app)

    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200

    missing = client.get("/v1/profile")
    assert missing.status_code == 403
    assert missing.json()["error_code"] == "FORBIDDEN_SESSION"
    assert missing.headers["X-Correlation-ID"] == missing.json()["correlation_id"]

    wrong = client.get("/v1/profile", headers={"X-Jobgers-Session": "wrong"})
    assert wrong.status_code == 403
    assert wrong.json()["error_code"] == "FORBIDDEN_SESSION"

    valid = client.get("/v1/profile", headers={"X-Jobgers-Session": "secret-123"})
    assert valid.status_code == 200
    assert valid.json() == {"name": "Aarav"}


def test_SEC001_cors_allows_localhost_3000_and_rejects_external_origin() -> None:
    app = _build_secured_app("secret-123")
    client = _make_client(app)

    preflight_ok = client.options(
        "/v1/profile",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Jobgers-Session",
        },
    )
    assert preflight_ok.status_code == 200
    assert preflight_ok.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"

    disallowed = client.get(
        "/healthz",
        headers={"Origin": "https://evil.example.com"},
    )
    assert disallowed.status_code == 200
    assert disallowed.headers.get("access-control-allow-origin") is None

    standalone_app = FastAPI()
    configure_cors(standalone_app)
    standalone_app.add_middleware(JobgersSecurityMiddleware, session_secret="s", exempt_paths=["/"])

    @standalone_app.get("/")
    async def root() -> dict[str, bool]:
        return {"ok": True}

    assert _make_client(standalone_app).get("/").status_code == 200


def test_DEC019_correlation_id_propagated_to_headers_and_logs() -> None:
    stream = io.StringIO()
    app = _build_secured_app("secret-123", log_stream=stream)
    client = _make_client(app)

    res_explicit = client.get(
        "/v1/profile",
        headers={
            "X-Jobgers-Session": "secret-123",
            "X-Correlation-ID": "corr-explicit-42",
        },
    )
    assert res_explicit.status_code == 200
    assert res_explicit.headers["X-Correlation-ID"] == "corr-explicit-42"

    res_generated = client.get(
        "/v1/profile",
        headers={"X-Jobgers-Session": "secret-123"},
    )
    assert res_generated.status_code == 200
    generated_cid = res_generated.headers["X-Correlation-ID"]
    assert uuid.UUID(generated_cid)

    logged = [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]
    assert logged[0]["correlation_id"] == "corr-explicit-42"
    assert logged[1]["correlation_id"] == generated_cid


# ---------------------------------------------------------------------------
# PORT-006 & PORT-007: Quick primitive sanity coverage in unit suite
# ---------------------------------------------------------------------------


async def test_PORT006_outbox_headers_retry_and_dead_letter() -> None:
    attempts = 0
    sleep_calls: list[float] = []

    async def instant_sleep(delay: float) -> None:
        sleep_calls.append(delay)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert request.headers["X-Jobgers-Session"] == "sess-1"
        assert request.headers["X-Correlation-ID"] == "corr-1"
        assert request.headers["Event-ID"] == "evt-1"
        if attempts == 1:
            return httpx.Response(503)
        return httpx.Response(202)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = LocalHttpOutboxAdapter(
            routes={"discovery.job_approved.v1": ["http://127.0.0.1:8003/internal/events"]},
            session_secret="sess-1",
            client=client,
            max_attempts_per_dispatch=3,
            dead_letter_threshold=5,
            sleep_fn=instant_sleep,
        )
        event = OutboxEvent(
            event_id="evt-1",
            event_type="discovery.job_approved.v1",
            correlation_id="corr-1",
            occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
            payload={"job_listing_id": "job-1"},
        )
        await adapter.publish(event)
        assert len(adapter.pending) == 1
        delivered = await adapter.dispatch_pending()
        assert delivered == 1
        assert attempts == 2
        assert len(sleep_calls) == 1
        assert adapter.dead_letter == []

    bus = InMemoryEventBus()
    await bus.publish(event)
    assert len(bus.pending) == 1
    assert await bus.dispatch_pending() == 1
    assert len(bus.dispatched) == 1


def test_PORT007_primitives_clock_storage_and_secret_store(tmp_path: Path) -> None:
    clock = FrozenClock(datetime(2026, 1, 1, 10, 0, tzinfo=UTC))
    assert clock.advance(hours=2) == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert clock.set(datetime(2026, 2, 1, 0, 0)) == datetime(2026, 2, 1, 0, 0, tzinfo=UTC)
    assert SystemClock().now_utc().tzinfo == UTC

    storage = LocalFsStorage(tmp_path / "blobs", max_bytes=16)
    rel = storage.save_blob("nested/test.txt", b"hello")
    assert rel == "nested/test.txt"
    assert storage.read_blob(rel) == b"hello"
    assert storage.delete_blob(rel) is True
    assert storage.delete_blob(rel) is False

    temp_storage = TempStorage()
    try:
        temp_storage.save_blob("a.bin", b"123")
        assert temp_storage.delete_all() == 1
    finally:
        temp_storage.cleanup()

    assert DictSecretStore({"K": "V"}).get_secret("K") == "V"
    assert DotEnvSecretStore(None).get_secret("DEFINITELY_MISSING_JOBGERS_KEY") is None
