"""PORT-001 model-agnostic LLM adapters, data minimizer (SEC-006), fallback, and factory."""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import httpx
from jobgers_shared.core_ports import DotEnvSecretStore, SecretStore
from jobgers_shared.errors import DomainError
from jobgers_shared.logging import get_logger

from services.pack.ports.llm_provider import (
    LLMProvider,
    ProviderCapabilities,
    StructuredResult,
    load_prompt_bundle,
)

if TYPE_CHECKING:
    from services.pack.application.config import PackSettings

_logger = get_logger("services.pack.adapters.llm")

CLOUD_SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {
        "phone",
        "phone_number",
        "mobile",
        "street_address",
        "address",
        "home_address",
        "email_headers",
        "raw_headers",
        "headers",
        "full_email_body",
    }
)


def _minimize_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        mapping = cast(Mapping[Any, Any], value)
        cleaned: dict[Any, Any] = {}
        for k, v in mapping.items():
            if isinstance(k, str) and k.strip().lower() in CLOUD_SENSITIVE_FIELDS:
                continue
            cleaned[k] = _minimize_value(v)
        return cleaned
    if isinstance(value, list):
        return [_minimize_value(item) for item in cast(list[Any], value)]
    if isinstance(value, tuple):
        return [_minimize_value(item) for item in cast(tuple[Any, ...], value)]
    return copy.deepcopy(value)


def minimize_input_for_cloud(input_data: Mapping[str, Any]) -> dict[str, Any]:
    """Strip PII/sensitive fields before outbound cloud LLM requests (SEC-006)."""
    return cast(dict[str, Any], _minimize_value(input_data))


def _matches_json_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_output_against_schema(
    data: Any,
    schema: Mapping[str, Any],
    path: str = "$",
) -> list[str]:
    """Validate structured LLM output against a JSON Schema using pure Python."""
    errors: list[str] = []

    raw_type = schema.get("type")
    if isinstance(raw_type, str):
        if not _matches_json_type(data, raw_type):
            errors.append(f"{path}: expected {raw_type}, got {type(data).__name__}")
            return errors
    elif isinstance(raw_type, list):
        allowed_types = [str(t) for t in cast(list[Any], raw_type)]
        if not any(_matches_json_type(data, t) for t in allowed_types):
            errors.append(f"{path}: expected one of {allowed_types}, got {type(data).__name__}")
            return errors

    if "enum" in schema:
        allowed_vals = cast(list[Any], schema["enum"])
        if data not in allowed_vals:
            errors.append(f"{path}: value {data!r} not in enum {allowed_vals!r}")

    if isinstance(data, dict):
        obj = cast(dict[str, Any], data)
        required = schema.get("required")
        if isinstance(required, list):
            for req_key in cast(list[Any], required):
                if str(req_key) not in obj:
                    errors.append(f"{path}.{req_key}: missing required field")

        props = schema.get("properties")
        prop_map: Mapping[str, Any] = (
            cast(Mapping[str, Any], props) if isinstance(props, Mapping) else {}
        )
        if schema.get("additionalProperties") is False and prop_map:
            for key in obj:
                if key not in prop_map:
                    errors.append(f"{path}.{key}: unexpected additional property")

        for key, subschema in prop_map.items():
            if key in obj and isinstance(subschema, Mapping):
                errors.extend(
                    validate_output_against_schema(
                        obj[key],
                        cast(Mapping[str, Any], subschema),
                        f"{path}.{key}",
                    )
                )

    elif isinstance(data, list):
        items_list = cast(list[Any], data)
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and len(items_list) < min_items:
            errors.append(f"{path}: expected at least {min_items} items, got {len(items_list)}")
        max_items = schema.get("maxItems")
        if isinstance(max_items, int) and len(items_list) > max_items:
            errors.append(f"{path}: expected at most {max_items} items, got {len(items_list)}")
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            sub = cast(Mapping[str, Any], item_schema)
            for idx, item in enumerate(items_list):
                errors.extend(validate_output_against_schema(item, sub, f"{path}[{idx}]"))

    elif isinstance(data, str):
        min_len = schema.get("minLength")
        if isinstance(min_len, int) and len(data) < min_len:
            errors.append(f"{path}: string length {len(data)} < minLength {min_len}")
        max_len = schema.get("maxLength")
        if isinstance(max_len, int) and len(data) > max_len:
            errors.append(f"{path}: string length {len(data)} > maxLength {max_len}")

    elif isinstance(data, (int, float)) and not isinstance(data, bool):
        minimum = schema.get("minimum")
        if isinstance(minimum, (int, float)) and data < minimum:
            errors.append(f"{path}: value {data} < minimum {minimum}")
        maximum = schema.get("maximum")
        if isinstance(maximum, (int, float)) and data > maximum:
            errors.append(f"{path}: value {data} > maximum {maximum}")

    return errors


def parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object string (stripping optional markdown code fences)."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object, got {type(parsed).__name__}")
    return cast(dict[str, Any], parsed)


def compute_cost_usd(
    capabilities: ProviderCapabilities,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Compute USD cost from token counts and declared provider pricing."""
    input_cost = (max(0, prompt_tokens) / 1000.0) * capabilities.cost_per_1k_input_usd
    output_cost = (max(0, completion_tokens) / 1000.0) * capabilities.cost_per_1k_output_usd
    return round(input_cost + output_cost, 8)


def render_prompt_text(
    task: str,
    schema: Mapping[str, Any],
    input_data: Mapping[str, Any],
    *,
    prompts_dir: Path | str | None = None,
    correction_feedback: str | None = None,
) -> str:
    """Render a versioned prompt template if present, else a structured JSON prompt."""
    try:
        bundle = load_prompt_bundle(task, prompts_dir)
        base_prompt = bundle.render(input_data)
    except DomainError:
        base_prompt = (
            f"Task: {task}\n"
            f"Input JSON:\n{json.dumps(dict(input_data), ensure_ascii=False)}\n"
            f"Output JSON Schema:\n{json.dumps(dict(schema), ensure_ascii=False)}"
        )

    if correction_feedback:
        return (
            f"{base_prompt}\n\n"
            "CORRECTION REQUIRED: Your previous response was invalid.\n"
            f"{correction_feedback}\n"
            "Return ONLY a single valid JSON object matching the required output schema."
        )
    return base_prompt


def _parse_retry_after(header_val: str | None, default_delay: float, cap: float) -> float:
    if not header_val:
        return min(default_delay, cap)
    try:
        parsed = float(header_val.strip())
    except ValueError:
        return min(default_delay, cap)
    return max(0.0, min(parsed, cap))


async def post_json_with_retry(
    *,
    provider: str,
    url: str,
    headers: Mapping[str, str],
    payload: Mapping[str, Any],
    client: httpx.AsyncClient | None,
    timeout_seconds: float,
    max_retries: int,
    sleep_fn: Callable[[float], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Execute an async POST JSON request with 429 Retry-After and exponential backoff."""
    wait_fn = sleep_fn or asyncio.sleep

    async def _run(active_client: httpx.AsyncClient) -> dict[str, Any]:
        for attempt in range(max_retries + 1):
            try:
                response = await active_client.post(
                    url,
                    headers=dict(headers),
                    json=dict(payload),
                    timeout=timeout_seconds,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt < max_retries:
                    await wait_fn(0.2 * (2**attempt))
                    continue
                raise DomainError(
                    "LLM_UNAVAILABLE",
                    f"LLM provider '{provider}' unreachable or timed out.",
                    status_code=503,
                ) from exc

            if 200 <= response.status_code < 300:
                try:
                    data = response.json()
                except Exception as exc:
                    raise DomainError(
                        "LLM_OUTPUT_INVALID",
                        f"LLM provider '{provider}' returned non-JSON HTTP response.",
                        status_code=502,
                    ) from exc
                if not isinstance(data, dict):
                    raise DomainError(
                        "LLM_OUTPUT_INVALID",
                        f"LLM provider '{provider}' returned unexpected JSON payload.",
                        status_code=502,
                    )
                return cast(dict[str, Any], data)

            if response.status_code == 429 or response.status_code >= 500:
                if attempt < max_retries:
                    base_delay = 0.2 * (2**attempt)
                    delay = (
                        _parse_retry_after(
                            response.headers.get("Retry-After"),
                            base_delay,
                            timeout_seconds,
                        )
                        if response.status_code == 429
                        else min(base_delay, timeout_seconds)
                    )
                    await wait_fn(delay)
                    continue
                raise DomainError(
                    "LLM_UNAVAILABLE",
                    f"LLM provider '{provider}' failed with HTTP {response.status_code}.",
                    status_code=503,
                )

            raise DomainError(
                "LLM_UNAVAILABLE",
                f"LLM provider '{provider}' rejected request with HTTP {response.status_code}.",
                status_code=503,
            )

        raise DomainError(
            "LLM_UNAVAILABLE",
            f"LLM provider '{provider}' exhausted retries.",
            status_code=503,
        )

    if client is not None:
        return await _run(client)
    async with httpx.AsyncClient(timeout=timeout_seconds) as owned_client:
        return await _run(owned_client)


from services.pack.adapters.llm.anthropic_adapter import AnthropicAdapter  # noqa: E402
from services.pack.adapters.llm.fake_llm import DeterministicFakeLLM  # noqa: E402
from services.pack.adapters.llm.gemini_adapter import GeminiAdapter  # noqa: E402
from services.pack.adapters.llm.ollama_adapter import OllamaLocalAdapter  # noqa: E402
from services.pack.adapters.llm.openai_adapter import OpenAIAdapter  # noqa: E402


class FallbackLLMProvider:
    """Wraps a primary `LLMProvider` with an optional `AI_FALLBACK_PROVIDER` (EC-001)."""

    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        self._primary = primary
        self._fallback = fallback

    @property
    def provider_name(self) -> str:
        """Return primary provider name for budget accounting."""
        return str(getattr(self._primary, "provider_name", "unknown"))

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Expose primary provider capabilities."""
        return self._primary.capabilities

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        """Attempt primary provider; fall back on `LLM_UNAVAILABLE`."""
        try:
            return await self._primary.generate_structured(
                task,
                schema,
                input_data,
                model_override=model_override,
            )
        except DomainError as exc:
            if exc.code != "LLM_UNAVAILABLE":
                raise
            _logger.warning(
                "llm_primary_unavailable_invoking_fallback",
                task=task,
                reason=exc.code,
            )
            return await self._fallback.generate_structured(
                task,
                schema,
                input_data,
                model_override=model_override,
            )


def _resolve_api_key(
    provider_key: str,
    settings: PackSettings,
    secret_store: SecretStore,
) -> str:
    provider_env_keys = {
        "gemini": ("AI_API_KEY", "GEMINI_API_KEY"),
        "openai": ("AI_API_KEY", "OPENAI_API_KEY"),
        "anthropic": ("AI_API_KEY", "ANTHROPIC_API_KEY"),
    }
    for env_key in provider_env_keys.get(provider_key, ("AI_API_KEY",)):
        secret = secret_store.get_secret(env_key)
        if secret and secret.strip():
            return secret.strip()
    return (settings.ai_api_key or "").strip()


def _instantiate_single_provider(
    provider_key: str,
    model_name: str,
    settings: PackSettings,
    *,
    secret_store: SecretStore,
    client: httpx.AsyncClient | None = None,
) -> LLMProvider:
    prompts_dir = Path(settings.prompts_dir) if settings.prompts_dir else None
    key = provider_key.strip().lower()

    if key == "fake":
        return DeterministicFakeLLM(model=model_name or "deterministic-v1")
    if key == "ollama":
        return OllamaLocalAdapter(
            model=model_name,
            base_url=settings.ollama_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            client=client,
            prompts_dir=prompts_dir,
        )
    if key == "gemini":
        return GeminiAdapter(
            api_key=_resolve_api_key("gemini", settings, secret_store),
            model=model_name,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            client=client,
            prompts_dir=prompts_dir,
        )
    if key == "openai":
        return OpenAIAdapter(
            api_key=_resolve_api_key("openai", settings, secret_store),
            model=model_name,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            client=client,
            prompts_dir=prompts_dir,
        )
    if key == "anthropic":
        return AnthropicAdapter(
            api_key=_resolve_api_key("anthropic", settings, secret_store),
            model=model_name,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            client=client,
            prompts_dir=prompts_dir,
        )

    raise DomainError(
        "LLM_CONFIG_ERROR",
        f"Unsupported AI_PROVIDER '{provider_key}'.",
        status_code=500,
    )


def build_llm_provider(
    settings: PackSettings,
    *,
    secret_store: SecretStore | None = None,
    client: httpx.AsyncClient | None = None,
    task: str | None = None,
) -> LLMProvider:
    """Build config-driven `PORT-001` LLMProvider with optional fallback chain."""
    resolved_secrets: SecretStore = secret_store or DotEnvSecretStore(Path(".env"))
    provider_key, model_name = settings.resolve_task_provider_and_model(task)

    primary = _instantiate_single_provider(
        provider_key,
        model_name,
        settings,
        secret_store=resolved_secrets,
        client=client,
    )

    fallback_key = (settings.ai_fallback_provider or "").strip().lower()
    if fallback_key and fallback_key != provider_key:
        fallback_model = (settings.ai_fallback_model or settings.ai_model).strip()
        fallback = _instantiate_single_provider(
            fallback_key,
            fallback_model,
            settings,
            secret_store=resolved_secrets,
            client=client,
        )
        return FallbackLLMProvider(primary, fallback)

    return primary


__all__ = [
    "CLOUD_SENSITIVE_FIELDS",
    "AnthropicAdapter",
    "DeterministicFakeLLM",
    "FallbackLLMProvider",
    "GeminiAdapter",
    "OllamaLocalAdapter",
    "OpenAIAdapter",
    "build_llm_provider",
    "compute_cost_usd",
    "minimize_input_for_cloud",
    "parse_json_object",
    "post_json_with_retry",
    "render_prompt_text",
    "validate_output_against_schema",
]
