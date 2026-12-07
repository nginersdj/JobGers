"""Local Ollama REST adapter implementing PORT-001 (`LLMProvider`, 127.0.0.1:11434)."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

import httpx
from jobgers_shared.errors import DomainError

from services.pack.adapters.llm import (
    parse_json_object,
    post_json_with_retry,
    render_prompt_text,
    validate_output_against_schema,
)
from services.pack.ports.llm_provider import ProviderCapabilities, StructuredResult

_DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
_LOCAL_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})


class OllamaLocalAdapter:
    """Direct `httpx` REST adapter for local Ollama (`$0.00`, zero outbound data transfer)."""

    provider_name: str = "ollama"

    def __init__(
        self,
        *,
        model: str = "",
        base_url: str = _DEFAULT_OLLAMA_BASE_URL,
        timeout_seconds: float = 90.0,
        max_retries: int = 3,
        client: httpx.AsyncClient | None = None,
        prompts_dir: Path | str | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
        capabilities: ProviderCapabilities | None = None,
    ) -> None:
        parsed = urlparse(base_url.strip())
        if parsed.scheme not in {"http", "https"} or (parsed.hostname or "") not in _LOCAL_HOSTS:
            raise DomainError(
                "LLM_CONFIG_ERROR",
                f"OllamaLocalAdapter must target localhost/127.0.0.1, got '{base_url}'.",
                status_code=500,
            )
        self._model = model.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._client = client
        self._prompts_dir = prompts_dir
        self._sleep_fn = sleep_fn
        self._capabilities = capabilities or ProviderCapabilities(
            max_context_tokens=32_768,
            supports_json_schema=True,
            cost_per_1k_input_usd=0.0,
            cost_per_1k_output_usd=0.0,
            requests_per_minute=120,
        )

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Declare local Ollama capabilities ($0 cost)."""
        return self._capabilities

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        """Call local Ollama `/api/chat` with structured JSON format and 1x schema retry."""
        effective_model = (model_override if model_override is not None else self._model).strip()
        if not effective_model:
            raise DomainError(
                "LLM_CONFIG_ERROR",
                "AI_MODEL must be configured for OllamaLocalAdapter.",
                status_code=500,
            )

        url = f"{self._base_url}/api/chat"
        headers = {"Content-Type": "application/json"}
        correction: str | None = None

        for attempt in range(2):
            prompt_text = render_prompt_text(
                task,
                schema,
                input_data,
                prompts_dir=self._prompts_dir,
                correction_feedback=correction,
            )
            payload: dict[str, Any] = {
                "model": effective_model,
                "messages": [{"role": "user", "content": prompt_text}],
                "format": dict(schema),
                "stream": False,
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
                msg = cast(Mapping[str, Any], raw_resp["message"])
                raw_content = msg["content"]
                parsed_data = (
                    cast(dict[str, Any], raw_content)
                    if isinstance(raw_content, dict)
                    else parse_json_object(str(raw_content))
                )
                validation_errors = validate_output_against_schema(parsed_data, schema)
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                validation_errors = [f"Malformed Ollama response JSON: {exc}"]

            if not validation_errors and parsed_data is not None:
                prompt_tokens = int(raw_resp.get("prompt_eval_count") or 0)
                completion_tokens = int(raw_resp.get("eval_count") or 0)
                return StructuredResult(
                    provider=self.provider_name,
                    model=effective_model,
                    data=parsed_data,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    cost_usd=0.0,
                )

            error_summary = "; ".join(validation_errors)
            if attempt == 0:
                correction = error_summary
                continue
            raise DomainError(
                "LLM_OUTPUT_INVALID",
                f"Ollama output failed schema validation: {error_summary}",
                status_code=502,
            )

        raise AssertionError("unreachable")  # pragma: no cover
