"""Unit tests for SVC-007 PORT-001 LLM adapters & HTTP clients (SEC-006, INT-001)."""

from __future__ import annotations

import json
from typing import Any, cast

import httpx
import pytest
from jobgers_shared.core_ports import DictSecretStore
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7

from services.outreach.adapters.http_clients import HttpProfileClient, HttpTrackerClient
from services.outreach.adapters.llm_provider import (
    FakeOutreachLLM,
    HttpOutreachLLM,
    build_llm_provider,
    minimize_input_for_cloud,
)
from services.outreach.application.config import OutreachSettings
from services.outreach.ports.clients import load_prompt_bundle


def _sample_input_data() -> dict[str, Any]:
    return {
        "company": "PhonePe",
        "role_title": "Senior Backend Engineer",
        "contact_name": "Rohan Kulkarni",
        "contact_title": "Engineering Manager",
        "guidance": None,
        "master_bullets": [
            {
                "id": "01950000-0000-7000-8000-000000000101",
                "org_or_title": "Flipkart",
                "content_text": "Led a 6-engineer squad delivering UPI flows for 14M daily orders.",
                "skills_tags": ["python", "upi"],
            }
        ],
    }


def _valid_output_payload() -> dict[str, Any]:
    return {
        "draft_message": (
            "Hi Rohan Kulkarni, I applied for Senior Backend Engineer at PhonePe "
            "after leading UPI flows for 14M daily orders."
        ),
        "cited_bullet_ids": ["01950000-0000-7000-8000-000000000101"],
    }


@pytest.mark.parametrize(
    ("provider", "model", "expected_url", "expected_header", "expected_cost"),
    [
        (
            "gemini",
            "gemini-2.5-flash",
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
            ("x-goog-api-key", "secret-gemini-key"),
            0.002,
        ),
        (
            "openai",
            "gpt-4o-mini",
            "https://api.openai.com/v1/chat/completions",
            ("authorization", "Bearer secret-openai-key"),
            0.002,
        ),
        (
            "anthropic",
            "claude-sonnet-4",
            "https://api.anthropic.com/v1/messages",
            ("x-api-key", "secret-anthropic-key"),
            0.002,
        ),
        (
            "ollama",
            "llama3.1:8b",
            "http://127.0.0.1:11434/api/chat",
            ("content-type", "application/json"),
            0.0,
        ),
    ],
)
async def test_INT001_http_outreach_llm_providers_and_cost(
    provider: str,
    model: str,
    expected_url: str,
    expected_header: tuple[str, str],
    expected_cost: float,
) -> None:
    """PORT-001, INT-001: HttpOutreachLLM formats requests and parses costs across 4 providers."""
    captured: list[tuple[httpx.Request, dict[str, Any]]] = []
    output_json = _valid_output_payload()
    bundle = load_prompt_bundle("draft_outreach")

    def _handler(request: httpx.Request) -> httpx.Response:
        body = cast(dict[str, Any], json.loads(request.content.decode("utf-8")))
        captured.append((request, body))
        if provider == "gemini":
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": json.dumps(output_json)}]}}],
                    "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 1000},
                },
            )
        if provider == "openai":
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps(output_json)}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 1000},
                },
            )
        if provider == "anthropic":
            return httpx.Response(
                200,
                json={
                    "content": [{"type": "tool_use", "input": output_json}],
                    "usage": {"input_tokens": 1000, "output_tokens": 1000},
                },
            )
        return httpx.Response(
            200,
            json={
                "message": {"content": json.dumps(output_json)},
                "prompt_eval_count": 1000,
                "eval_count": 1000,
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    adapter = HttpOutreachLLM(
        provider=provider,
        model=model,
        api_key=f"secret-{provider}-key" if provider != "ollama" else "",
        client=client,
    )
    result = await adapter.generate_structured(
        "draft_outreach",
        bundle.output_schema,
        _sample_input_data(),
    )

    assert len(captured) == 1
    req, sent_body = captured[0]
    assert str(req.url) == expected_url
    header_name, header_val = expected_header
    assert req.headers.get(header_name) == header_val
    if provider == "gemini":
        resp_schema = sent_body["generationConfig"]["responseSchema"]
        assert "$schema" not in resp_schema
        assert "additionalProperties" not in resp_schema
    elif provider == "anthropic":
        assert req.headers.get("anthropic-version") == "2023-06-01"
        assert sent_body["tool_choice"] == {"type": "tool", "name": "submit_structured_output"}
    elif provider == "ollama":
        assert sent_body["stream"] is False
        assert "format" in sent_body

    assert result.provider == provider
    assert result.model == model
    assert result.data == output_json
    assert result.prompt_tokens == 1000
    assert result.completion_tokens == 1000
    assert result.cost_usd == pytest.approx(expected_cost)


async def test_INT001_http_outreach_llm_schema_retry_and_hard_failure() -> None:
    """PORT-001: 1st schema mismatch triggers corrective retry; 2nd mismatch raises 502."""
    bundle = load_prompt_bundle("draft_outreach")
    sent_bodies: list[dict[str, Any]] = []
    attempt_counter = 0

    def _retry_succeeds(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_counter
        attempt_counter += 1
        sent_bodies.append(cast(dict[str, Any], json.loads(request.content.decode("utf-8"))))
        content = (
            json.dumps({"draft_message": "too short", "cited_bullet_ids": []})
            if attempt_counter == 1
            else json.dumps(_valid_output_payload())
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 40},
            },
        )

    adapter_ok = HttpOutreachLLM(
        provider="openai",
        model="gpt-4o-mini",
        api_key="sk-test",
        client=httpx.AsyncClient(transport=httpx.MockTransport(_retry_succeeds)),
    )
    res = await adapter_ok.generate_structured(
        "draft_outreach",
        bundle.output_schema,
        _sample_input_data(),
    )
    assert attempt_counter == 2
    assert "CORRECTION REQUIRED:" in sent_bodies[1]["messages"][0]["content"]
    assert res.data == _valid_output_payload()

    def _always_invalid(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps({"draft_message": "short"})}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 10},
            },
        )

    adapter_fail = HttpOutreachLLM(
        provider="openai",
        model="gpt-4o-mini",
        api_key="sk-test",
        client=httpx.AsyncClient(transport=httpx.MockTransport(_always_invalid)),
    )
    with pytest.raises(DomainError) as exc_invalid:
        await adapter_fail.generate_structured(
            "draft_outreach",
            bundle.output_schema,
            _sample_input_data(),
        )
    assert exc_invalid.value.code == "LLM_OUTPUT_INVALID"
    assert exc_invalid.value.status_code == 502


async def test_INT001_http_outreach_llm_config_and_unavailable_errors() -> None:
    """PORT-001, SEC-003: Config errors return 500 LLM_CONFIG_ERROR; 5xx/timeout return 503."""
    bundle = load_prompt_bundle("draft_outreach")

    with pytest.raises(DomainError) as exc_provider:
        HttpOutreachLLM(provider="invalid-provider", model="x")
    assert exc_provider.value.code == "LLM_CONFIG_ERROR"
    assert exc_provider.value.status_code == 500

    with pytest.raises(DomainError) as exc_remote_ollama:
        HttpOutreachLLM(
            provider="ollama",
            model="llama3.1:8b",
            ollama_base_url="https://remote-ollama.example.com",
        )
    assert exc_remote_ollama.value.code == "LLM_CONFIG_ERROR"
    assert exc_remote_ollama.value.status_code == 500

    missing_key = HttpOutreachLLM(provider="openai", model="gpt-4o-mini", api_key="")
    with pytest.raises(DomainError) as exc_no_key:
        await missing_key.generate_structured(
            "draft_outreach",
            bundle.output_schema,
            _sample_input_data(),
        )
    assert exc_no_key.value.code == "LLM_CONFIG_ERROR"
    assert exc_no_key.value.status_code == 500

    missing_model = HttpOutreachLLM(provider="ollama", model="")
    with pytest.raises(DomainError) as exc_no_model:
        await missing_model.generate_structured(
            "draft_outreach",
            bundle.output_schema,
            _sample_input_data(),
        )
    assert exc_no_model.value.code == "LLM_CONFIG_ERROR"
    assert exc_no_model.value.status_code == 500

    adapter_502 = HttpOutreachLLM(
        provider="openai",
        model="gpt-4o-mini",
        api_key="sk-test",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: httpx.Response(502, text="bad gateway"))
        ),
    )
    with pytest.raises(DomainError) as exc_502:
        await adapter_502.generate_structured(
            "draft_outreach",
            bundle.output_schema,
            _sample_input_data(),
        )
    assert exc_502.value.code == "LLM_UNAVAILABLE"
    assert exc_502.value.status_code == 503

    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    adapter_timeout = HttpOutreachLLM(
        provider="openai",
        model="gpt-4o-mini",
        api_key="sk-test",
        client=httpx.AsyncClient(transport=httpx.MockTransport(_timeout_handler)),
    )
    with pytest.raises(DomainError) as exc_timeout:
        await adapter_timeout.generate_structured(
            "draft_outreach",
            bundle.output_schema,
            _sample_input_data(),
        )
    assert exc_timeout.value.code == "LLM_UNAVAILABLE"
    assert exc_timeout.value.status_code == 503


def test_SEC006_minimize_input_and_build_llm_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """SEC-006, PORT-001: Cloud minimization strips PII; build_llm_provider resolves secrets."""
    raw = {
        "company": "PhonePe",
        "role_title": "Backend Engineer",
        "phone": "+91-9876543210",
        "address": "Indiranagar, Bengaluru",
        "headers": {"Authorization": "secret"},
        "full_email_body": "Private body",
        "nested": [{"mobile": "9999999999", "street_address": "12 MG Road", "ok": "keep"}],
    }
    minimized = minimize_input_for_cloud(raw)
    assert minimized["company"] == "PhonePe"
    assert minimized["role_title"] == "Backend Engineer"
    assert "phone" not in minimized
    assert "address" not in minimized
    assert "headers" not in minimized
    assert "full_email_body" not in minimized
    assert minimized["nested"] == [{"ok": "keep"}]

    monkeypatch.setenv("AI_PROVIDER", "fake")
    monkeypatch.setenv("AI_MODEL", "deterministic-v1")
    fake_llm = build_llm_provider(OutreachSettings())
    assert isinstance(fake_llm, FakeOutreachLLM)

    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_MODEL", "gpt-4o-mini")
    cloud_llm = build_llm_provider(
        OutreachSettings(),
        secret_store=DictSecretStore({"OPENAI_API_KEY": "sk-from-secret-store"}),
    )
    assert isinstance(cloud_llm, HttpOutreachLLM)
    assert cloud_llm.provider_name == "openai"

    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.setenv("AI_MODEL", "llama3.1:8b")
    local_llm = build_llm_provider(OutreachSettings())
    assert isinstance(local_llm, HttpOutreachLLM)
    assert local_llm.provider_name == "ollama"


@pytest.mark.parametrize(
    "response_factory",
    [
        lambda: httpx.Response(200, text="<html>not valid json</html>"),
        lambda: httpx.Response(200, json=["unexpected", "list"]),
    ],
    ids=["invalid_json", "non_object_json"],
)
async def test_INT000_http_clients_reject_malformed_200_json(
    response_factory: Any,
) -> None:
    """API-001, API-009: Malformed 200 JSON from SVC-001/SVC-004 maps cleanly to 503."""
    transport = httpx.MockTransport(lambda _request: response_factory())
    async with httpx.AsyncClient(transport=transport) as http_client:
        profile_client = HttpProfileClient(
            base_url="http://127.0.0.1:8001",
            session_secret="test-secret",
            client=http_client,
        )
        with pytest.raises(DomainError) as exc_profile:
            await profile_client.get_master_bullets()
        assert exc_profile.value.code == "PROFILE_SERVICE_UNAVAILABLE"
        assert exc_profile.value.status_code == 503

        tracker_client = HttpTrackerClient(
            base_url="http://127.0.0.1:8004",
            session_secret="test-secret",
            client=http_client,
        )
        with pytest.raises(DomainError) as exc_tracker:
            await tracker_client.get_application(new_uuid7())
        assert exc_tracker.value.code == "TRACKER_SERVICE_UNAVAILABLE"
        assert exc_tracker.value.status_code == 503
