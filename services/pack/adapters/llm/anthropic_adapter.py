"""Anthropic REST adapter implementing PORT-001 (`LLMProvider`, INT-001, SEC-006)."""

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

_DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com"


class AnthropicAdapter:
    """Direct `httpx` REST adapter for Anthropic Messages API (`tool_use` JSON mode)."""

    provider_name: str = "anthropic"

    def __init__(
        self,
        *,
        api_key: str = "",
        model: str = "",
        base_url: str = _DEFAULT_ANTHROPIC_BASE_URL,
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
            max_context_tokens=200_000,
            supports_json_schema=True,
            cost_per_1k_input_usd=0.0008,
            cost_per_1k_output_usd=0.004,
            requests_per_minute=50,
        )

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Declare Anthropic capabilities."""
        return self._capabilities

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        """Call Anthropic Messages REST endpoint with SEC-006 minimization and 1x retry."""
        effective_model = (model_override if model_override is not None else self._model).strip()
        if not effective_model:
            raise DomainError(
                "LLM_CONFIG_ERROR",
                "AI_MODEL must be configured for AnthropicAdapter.",
                status_code=500,
            )
        if not self._api_key and self._client is None:
            raise DomainError(
                "LLM_CONFIG_ERROR",
                "AI_API_KEY must be configured for AnthropicAdapter.",
                status_code=500,
            )

        minimized = minimize_input_for_cloud(input_data)
        url = f"{self._base_url}/v1/messages"
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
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
                "model": effective_model,
                "max_tokens": 4096,
                "tools": [
                    {
                        "name": "submit_structured_output",
                        "description": f"Submit structured JSON output for task {task}.",
                        "input_schema": dict(schema),
                    }
                ],
                "tool_choice": {"type": "tool", "name": "submit_structured_output"},
                "messages": [{"role": "user", "content": prompt_text}],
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
                content_blocks = cast(list[Any], raw_resp["content"])
                for block in content_blocks:
                    if not isinstance(block, Mapping):
                        continue
                    b = cast(Mapping[str, Any], block)
                    if b.get("type") == "tool_use" and isinstance(b.get("input"), dict):
                        parsed_data = cast(dict[str, Any], b["input"])
                        break
                if parsed_data is None:
                    for block in content_blocks:
                        if isinstance(block, Mapping):
                            b = cast(Mapping[str, Any], block)
                            if b.get("type") == "text":
                                parsed_data = parse_json_object(str(b.get("text") or ""))
                                break
                if parsed_data is None:
                    raise ValueError("No tool_use or JSON text content block in response.")
                validation_errors = validate_output_against_schema(parsed_data, schema)
            except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
                validation_errors = [f"Malformed Anthropic response JSON: {exc}"]

            if not validation_errors and parsed_data is not None:
                usage = cast(Mapping[str, Any], raw_resp.get("usage") or {})
                prompt_tokens = int(usage.get("input_tokens") or 0)
                completion_tokens = int(usage.get("output_tokens") or 0)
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
                f"Anthropic output failed schema validation: {error_summary}",
                status_code=502,
            )

        raise AssertionError("unreachable")  # pragma: no cover
