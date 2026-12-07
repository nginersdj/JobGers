"""Reusable PORT-001 (`LLMProvider`) contract & adapter test suite (PH-07)."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping
from typing import Any

import httpx
import pytest
from jobgers_shared.core_ports import DictSecretStore
from jobgers_shared.errors import DomainError
from jobgers_shared.logging import configure_logging

from services.pack.adapters.llm import (
    FallbackLLMProvider,
    build_llm_provider,
    minimize_input_for_cloud,
)
from services.pack.adapters.llm.anthropic_adapter import AnthropicAdapter
from services.pack.adapters.llm.fake_llm import DeterministicFakeLLM
from services.pack.adapters.llm.gemini_adapter import GeminiAdapter
from services.pack.adapters.llm.ollama_adapter import OllamaLocalAdapter
from services.pack.adapters.llm.openai_adapter import OpenAIAdapter
from services.pack.application.config import PackSettings
from services.pack.ports.llm_provider import (
    LLMProvider,
    ProviderCapabilities,
    StructuredResult,
    load_prompt_bundle,
)

_TEST_API_KEY = "sk-test-secret-llm-key-999"
_CONFIGURED_MODEL = "configured-model-v1"
_OVERRIDE_MODEL = "override-model-v2"

_SAMPLE_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["tailored_bullets", "recommended_skills"],
    "additionalProperties": False,
    "properties": {
        "tailored_bullets": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source_bullet_id", "tailored_text"],
                "properties": {
                    "source_bullet_id": {"type": "string", "minLength": 1},
                    "tailored_text": {"type": "string", "minLength": 1},
                    "section_type": {"type": "string"},
                    "org_or_title": {"type": "string"},
                    "date_range": {"type": ["string", "null"]},
                },
            },
        },
        "recommended_skills": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
        },
    },
}

_VALID_STRUCTURED_DATA: dict[str, Any] = {
    "tailored_bullets": [
        {
            "source_bullet_id": "01950000-0000-7000-8000-000000000101",
            "tailored_text": (
                "Led a 6-engineer checkout reliability squad delivering UPI intent flows."
            ),
        }
    ],
    "recommended_skills": ["python", "leadership"],
}


class _RecordedSleeper:
    """Instant async sleep double recording every backoff delay (zero real sleeps)."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def _provider_response_json(provider: str, payload: dict[str, Any] | str) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    if provider == "gemini":
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": text}],
                    }
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 120,
                "candidatesTokenCount": 45,
            },
        }
    if provider == "openai":
        return {
            "choices": [
                {
                    "message": {
                        "content": text,
                    }
                }
            ],
            "usage": {
                "prompt_tokens": 120,
                "completion_tokens": 45,
            },
        }
    if provider == "anthropic":
        if isinstance(payload, dict):
            return {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_01",
                        "name": "submit_structured_output",
                        "input": payload,
                    }
                ],
                "usage": {
                    "input_tokens": 120,
                    "output_tokens": 45,
                },
            }
        return {
            "content": [
                {
                    "type": "text",
                    "text": text,
                }
            ],
            "usage": {
                "input_tokens": 120,
                "output_tokens": 45,
            },
        }
    if provider == "ollama":
        return {
            "message": {
                "role": "assistant",
                "content": text,
            },
            "prompt_eval_count": 120,
            "eval_count": 45,
        }
    raise ValueError(f"Unsupported provider in test helper: {provider}")


def _make_success_transport(
    provider: str,
    *,
    recorded_requests: list[httpx.Request] | None = None,
    payload: dict[str, Any] | None = None,
) -> httpx.MockTransport:
    response_body = _provider_response_json(provider, payload or _VALID_STRUCTURED_DATA)

    def _handler(request: httpx.Request) -> httpx.Response:
        if recorded_requests is not None:
            recorded_requests.append(request)
        return httpx.Response(200, json=response_body)

    return httpx.MockTransport(_handler)


def _build_adapter(
    provider: str,
    *,
    transport: httpx.MockTransport | None = None,
    sleep_fn: Callable[[float], Any] | None = None,
    model: str = _CONFIGURED_MODEL,
) -> LLMProvider:
    sleeper = sleep_fn or _RecordedSleeper()
    if provider == "fake":
        return DeterministicFakeLLM(model=model)
    mock_transport = transport or _make_success_transport(provider)
    async_client = httpx.AsyncClient(transport=mock_transport)
    if provider == "gemini":
        return GeminiAdapter(
            api_key=_TEST_API_KEY,
            model=model,
            client=async_client,
            sleep_fn=sleeper,
        )
    if provider == "openai":
        return OpenAIAdapter(
            api_key=_TEST_API_KEY,
            model=model,
            client=async_client,
            sleep_fn=sleeper,
        )
    if provider == "anthropic":
        return AnthropicAdapter(
            api_key=_TEST_API_KEY,
            model=model,
            client=async_client,
            sleep_fn=sleeper,
        )
    if provider == "ollama":
        return OllamaLocalAdapter(
            model=model,
            base_url="http://127.0.0.1:11434",
            client=async_client,
            sleep_fn=sleeper,
        )
    raise ValueError(f"Unknown provider: {provider}")


_ALL_PROVIDERS = ("fake", "gemini", "openai", "anthropic", "ollama")
_HTTP_PROVIDERS = ("gemini", "openai", "anthropic", "ollama")
_CLOUD_PROVIDERS = ("gemini", "openai", "anthropic")


@pytest.fixture(params=_ALL_PROVIDERS)
def port001_provider_name(request: pytest.FixtureRequest) -> str:
    return str(request.param)


def _sample_input() -> dict[str, Any]:
    return {
        "job_title": "Senior Backend Engineer",
        "company": "Razorpay",
        "job_description": "Lead distributed Python and Kafka services in Bengaluru.",
        "phone": "+91-9876543210",
        "street_address": "42 MG Road, Indiranagar, Bengaluru 560038",
        "master_bullets": [
            {
                "id": "01950000-0000-7000-8000-000000000101",
                "org_or_title": "Senior Software Engineer, Flipkart",
                "content_text": (
                    "Led a 6-engineer checkout reliability squad delivering UPI intent flows."
                ),
                "skills_tags": ["python", "leadership"],
            }
        ],
    }


# ---------------------------------------------------------------------------
# PORT-001 Shared Contract Suite (Fake + All 4 Concrete Adapters)
# ---------------------------------------------------------------------------


def test_PORT001_capabilities_declared_on_all_providers(port001_provider_name: str) -> None:
    provider = _build_adapter(port001_provider_name)
    caps = provider.capabilities
    assert isinstance(caps, ProviderCapabilities)
    assert caps.max_context_tokens > 0
    assert isinstance(caps.supports_json_schema, bool)
    assert caps.cost_per_1k_input_usd >= 0.0
    assert caps.cost_per_1k_output_usd >= 0.0
    assert caps.requests_per_minute > 0

    if port001_provider_name in {"fake", "ollama"}:
        assert caps.cost_per_1k_input_usd == 0.0
        assert caps.cost_per_1k_output_usd == 0.0


async def test_PORT001_generate_structured_returns_valid_result(
    port001_provider_name: str,
) -> None:
    provider = _build_adapter(port001_provider_name)
    result = await provider.generate_structured(
        task="tailor_resume",
        schema=_SAMPLE_OUTPUT_SCHEMA,
        input_data=_sample_input(),
    )
    assert isinstance(result, StructuredResult)
    assert result.provider.strip() != ""
    assert result.model == _CONFIGURED_MODEL
    assert isinstance(result.data, dict)
    assert len(result.data["tailored_bullets"]) >= 1
    assert isinstance(result.data["recommended_skills"], list)
    assert result.prompt_tokens >= 0
    assert result.completion_tokens >= 0
    assert result.cost_usd >= 0.0
    if port001_provider_name in {"fake", "ollama"}:
        assert result.cost_usd == 0.0


@pytest.mark.parametrize("provider_name", _ALL_PROVIDERS)
async def test_DEC012_zero_hardcoded_model_names_and_honors_override(
    provider_name: str,
) -> None:
    recorded_requests: list[httpx.Request] = []
    transport = (
        _make_success_transport(provider_name, recorded_requests=recorded_requests)
        if provider_name in _HTTP_PROVIDERS
        else None
    )
    adapter = _build_adapter(
        provider_name,
        model=_CONFIGURED_MODEL,
        transport=transport,
    )

    result = await adapter.generate_structured(
        task="tailor_resume",
        schema=_SAMPLE_OUTPUT_SCHEMA,
        input_data=_sample_input(),
        model_override=_OVERRIDE_MODEL,
    )

    assert result.model == _OVERRIDE_MODEL
    if provider_name in _HTTP_PROVIDERS:
        assert len(recorded_requests) == 1
        req = recorded_requests[0]
        raw_wire = f"{req.url!s}\n{req.content.decode('utf-8', errors='ignore')}"
        assert _OVERRIDE_MODEL in raw_wire
        if provider_name == "ollama":
            assert req.url.host == "127.0.0.1"
            assert req.url.port == 11434


@pytest.mark.parametrize("provider_name", _HTTP_PROVIDERS)
async def test_PORT001_schema_mismatch_retries_once_then_raises_llm_output_invalid(
    provider_name: str,
) -> None:
    # Case 1: Attempt 1 returns schema-invalid JSON, attempt 2 recovers with valid JSON.
    recovery_attempts = 0
    recorded_bodies: list[str] = []

    def _recover_handler(request: httpx.Request) -> httpx.Response:
        nonlocal recovery_attempts
        recovery_attempts += 1
        recorded_bodies.append(request.content.decode("utf-8", errors="ignore"))
        if recovery_attempts == 1:
            invalid_payload: dict[str, Any] = {"unexpected_key": "missing required fields"}
            return httpx.Response(200, json=_provider_response_json(provider_name, invalid_payload))
        return httpx.Response(
            200,
            json=_provider_response_json(provider_name, _VALID_STRUCTURED_DATA),
        )

    recovering_adapter = _build_adapter(
        provider_name,
        transport=httpx.MockTransport(_recover_handler),
    )
    recovered = await recovering_adapter.generate_structured(
        task="tailor_resume",
        schema=_SAMPLE_OUTPUT_SCHEMA,
        input_data=_sample_input(),
    )
    assert recovery_attempts == 2
    assert recovered.data == _VALID_STRUCTURED_DATA
    assert "CORRECTION REQUIRED" in recorded_bodies[1]

    # Case 2: Both attempts fail schema validation -> DomainError("LLM_OUTPUT_INVALID").
    bad_attempts = 0

    def _always_invalid_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal bad_attempts
        bad_attempts += 1
        return httpx.Response(
            200,
            json=_provider_response_json(provider_name, "not valid json {{"),
        )

    failing_adapter = _build_adapter(
        provider_name,
        transport=httpx.MockTransport(_always_invalid_handler),
    )
    with pytest.raises(DomainError) as exc_info:
        await failing_adapter.generate_structured(
            task="tailor_resume",
            schema=_SAMPLE_OUTPUT_SCHEMA,
            input_data=_sample_input(),
        )
    assert exc_info.value.code == "LLM_OUTPUT_INVALID"
    assert bad_attempts == 2


@pytest.mark.parametrize("provider_name", _HTTP_PROVIDERS)
async def test_INT001_respects_429_retry_after_and_redacts_api_keys(
    provider_name: str,
) -> None:
    log_stream = io.StringIO()
    configure_logging("port001-contract-test", stream=log_stream)

    attempts = 0
    sleeper = _RecordedSleeper()

    def _rate_limit_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "2"},
                json={"error": {"message": f"Rate limit hit for key {_TEST_API_KEY}"}},
            )
        return httpx.Response(
            200,
            json=_provider_response_json(provider_name, _VALID_STRUCTURED_DATA),
        )

    adapter = _build_adapter(
        provider_name,
        transport=httpx.MockTransport(_rate_limit_handler),
        sleep_fn=sleeper,
    )
    result = await adapter.generate_structured(
        task="tailor_resume",
        schema=_SAMPLE_OUTPUT_SCHEMA,
        input_data=_sample_input(),
    )

    assert attempts == 2
    assert sleeper.delays == [pytest.approx(2.0)]
    assert result.data == _VALID_STRUCTURED_DATA
    assert _TEST_API_KEY not in log_stream.getvalue()


@pytest.mark.parametrize("provider_name", _CLOUD_PROVIDERS)
async def test_SEC006_cloud_adapters_minimize_pii_before_outbound_call(
    provider_name: str,
) -> None:
    recorded_requests: list[httpx.Request] = []
    adapter = _build_adapter(
        provider_name,
        transport=_make_success_transport(provider_name, recorded_requests=recorded_requests),
    )
    await adapter.generate_structured(
        task="tailor_resume",
        schema=_SAMPLE_OUTPUT_SCHEMA,
        input_data=_sample_input(),
    )
    assert len(recorded_requests) == 1
    wire_body = recorded_requests[0].content.decode("utf-8", errors="ignore")
    assert "+91-9876543210" not in wire_body
    assert "42 MG Road" not in wire_body
    assert "Indiranagar" not in wire_body


def test_SEC006_cloud_data_minimization_strips_pii_fields() -> None:
    raw_input: Mapping[str, Any] = {
        "full_name": "Aarav Sharma",
        "email": "aarav.sharma@example.in",
        "phone": "+91-9876543210",
        "street_address": "42 MG Road, Indiranagar, Bengaluru 560038",
        "address": "42 MG Road, Bengaluru",
        "home_address": "Indiranagar",
        "email_headers": {"From": "hr@example.com"},
        "job_title": "Senior Backend Engineer",
        "job_description": "Build scalable Python microservices.",
        "master_bullets": [
            {
                "id": "01950000-0000-7000-8000-000000000101",
                "org_or_title": "Senior Software Engineer, Flipkart",
                "content_text": "Led a 6-engineer checkout squad.",
                "skills_tags": ["python", "leadership"],
                "phone": "+91-9876543210",
                "street_address": "Hidden Street",
            }
        ],
    }

    minimized = minimize_input_for_cloud(raw_input)
    serialized = json.dumps(minimized)

    assert "+91-9876543210" not in serialized
    assert "42 MG Road" not in serialized
    assert "Hidden Street" not in serialized
    assert "phone" not in minimized
    assert "street_address" not in minimized
    assert "address" not in minimized
    assert "home_address" not in minimized
    assert "email_headers" not in minimized
    assert "job_description" in minimized
    assert "master_bullets" in minimized
    assert minimized["master_bullets"][0]["id"] == "01950000-0000-7000-8000-000000000101"


async def test_EC001_fallback_chain_and_config_factory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("AI_MODEL", _CONFIGURED_MODEL)
    monkeypatch.setenv("AI_FALLBACK_PROVIDER", "fake")
    monkeypatch.setenv("AI_TASK_CLASSIFY_EMAIL_PROVIDER", "ollama")
    monkeypatch.setenv("AI_TASK_CLASSIFY_EMAIL_MODEL", "llama-local-v1")

    settings = PackSettings()

    def _failing_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "upstream unavailable"})

    provider = build_llm_provider(
        settings,
        secret_store=DictSecretStore({"AI_API_KEY": _TEST_API_KEY}),
        client=httpx.AsyncClient(transport=httpx.MockTransport(_failing_handler)),
    )
    assert isinstance(provider, FallbackLLMProvider)

    fast_fallback = FallbackLLMProvider(
        primary=GeminiAdapter(
            api_key=_TEST_API_KEY,
            model=_CONFIGURED_MODEL,
            max_retries=0,
            client=httpx.AsyncClient(transport=httpx.MockTransport(_failing_handler)),
            sleep_fn=_RecordedSleeper(),
        ),
        fallback=DeterministicFakeLLM(model="fallback-fake-v1"),
    )
    result = await fast_fallback.generate_structured(
        task="tailor_resume",
        schema=_SAMPLE_OUTPUT_SCHEMA,
        input_data=_sample_input(),
    )
    assert result.provider == "fake"
    assert result.model == "fallback-fake-v1"

    monkeypatch.delenv("AI_FALLBACK_PROVIDER", raising=False)
    no_fallback_settings = PackSettings()
    task_provider = build_llm_provider(
        no_fallback_settings,
        secret_store=DictSecretStore({}),
        task="classify_email",
    )
    assert isinstance(task_provider, OllamaLocalAdapter)


@pytest.mark.parametrize(
    "task_name",
    [
        "tailor_resume",
        "draft_cover_letter",
        "extract_skills",
        "classify_email",
        "draft_outreach",
    ],
)
def test_DEC012_prompt_bundles_exist_with_schemas(task_name: str) -> None:
    bundle = load_prompt_bundle(task_name)
    assert bundle.task == task_name
    assert bundle.template_text.strip() != ""
    assert isinstance(bundle.input_schema, dict)
    assert isinstance(bundle.output_schema, dict)
    assert bundle.output_schema.get("type") == "object"
