"""Gemini REST adapter implementing PORT-001 (`LLMProvider`, INT-001, SEC-006)."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any, cast

import httpx
from jobgers_shared.errors import DomainError

from services.pack.adapters.llm import (
    compute_cost_usd,
    minimize_input_for_cloud,
    parse_json_object,
    post_json_with_retry,
    render_prompt_text,
    validate_output_against_schema,
)
from services.pack.ports.llm_provider import ProviderCapabilities, StructuredResult

_DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com"


def _gemini_clean_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Strip JSON Schema keywords unsupported by Gemini responseSchema."""
    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key in {"$schema", "title", "additionalProperties"}:
            continue
        if key == "type" and isinstance(value, list):
            non_null = [t for t in cast(list[Any], value) if t != "null"]
            cleaned["type"] = non_null[0] if non_null else "string"
            if "null" in value:
                cleaned["nullable"] = True
            continue
        if key == "properties" and isinstance(value, Mapping):
            cleaned[key] = {
                pk: _gemini_clean_schema(cast(Mapping[str, Any], pv))
                for pk, pv in cast(Mapping[str, Any], value).items()
                if isinstance(pv, Mapping)
            }
        elif isinstance(value, Mapping):
            cleaned[key] = _gemini_clean_schema(cast(Mapping[str, Any], value))
        else:
            cleaned[key] = value
    return cleaned


class GeminiAdapter:
    """Direct `httpx` REST adapter for Google Gemini `generateContent`."""

    provider_name: str = "gemini"

    def __init__(
        self,
        *,
        api_key: str = "",
        model: str = "",
        base_url: str = _DEFAULT_GEMINI_BASE_URL,
        timeout_seconds: float = 90.0,
        max_retries: int = 3,
        client: httpx.AsyncClient | None = None,
        prompts_dir: Path | str | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
        capabilities: ProviderCapabilities | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._model = model.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._client = client
        self._prompts_dir = prompts_dir
        self._sleep_fn = sleep_fn
        self._capabilities = capabilities or ProviderCapabilities(
            max_context_tokens=1_000_000,
            supports_json_schema=True,
            cost_per_1k_input_usd=0.00015,
            cost_per_1k_output_usd=0.0006,
            requests_per_minute=60,
        )

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Declare Gemini capabilities."""
        return self._capabilities

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        """Call Gemini REST endpoint with SEC-006 minimization and 1x schema retry."""
        effective_model = (model_override if model_override is not None else self._model).strip()
        if not effective_model:
            raise DomainError(
                "LLM_CONFIG_ERROR",
                "AI_MODEL must be configured for GeminiAdapter.",
                status_code=500,
            )
        if not self._api_key and self._client is None:
            raise DomainError(
                "LLM_CONFIG_ERROR",
                "AI_API_KEY must be configured for GeminiAdapter.",
                status_code=500,
            )

        minimized = minimize_input_for_cloud(input_data)
        url = f"{self._base_url}/v1beta/models/{effective_model}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        cleaned_schema = _gemini_clean_schema(schema)
        correction: str | None = None

        for attempt in range(2):
            prompt_text = render_prompt_text(
                task,
                schema,
                minimized,
                prompts_dir=self._prompts_dir,
                correction_feedback=correction,
            )
            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": cleaned_schema,
                },
            }
            raw_resp = await post_json_with_retry(
                provider=self.provider_name,
                url=url,
                headers=headers,
                payload=payload,
                client=self._client,
                timeout_seconds=self._timeout_seconds,
                max_retries=self._max_retries,
                sleep_fn=self._sleep_fn,
            )

            validation_errors: list[str]
            parsed_data: dict[str, Any] | None = None
            try:
                candidates = cast(list[Any], raw_resp["candidates"])
                first_cand = cast(Mapping[str, Any], candidates[0])
                content = cast(Mapping[str, Any], first_cand["content"])
                parts = cast(list[Any], content["parts"])
                first_part = cast(Mapping[str, Any], parts[0])
                raw_text = str(first_part["text"])
                parsed_data = parse_json_object(raw_text)
                validation_errors = validate_output_against_schema(parsed_data, schema)
            except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
                validation_errors = [f"Malformed Gemini response JSON: {exc}"]

            if not validation_errors and parsed_data is not None:
                usage = cast(Mapping[str, Any], raw_resp.get("usageMetadata") or {})
                prompt_tokens = int(usage.get("promptTokenCount") or 0)
                completion_tokens = int(usage.get("candidatesTokenCount") or 0)
                return StructuredResult(
                    provider=self.provider_name,
                    model=effective_model,
                    data=parsed_data,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    cost_usd=compute_cost_usd(
                        self._capabilities,
                        prompt_tokens,
                        completion_tokens,
                    ),
                )

            error_summary = "; ".join(validation_errors)
            if attempt == 0:
                correction = error_summary
                continue
            raise DomainError(
                "LLM_OUTPUT_INVALID",
                f"Gemini output failed schema validation: {error_summary}",
                status_code=502,
            )

        raise AssertionError("unreachable")  # pragma: no cover
