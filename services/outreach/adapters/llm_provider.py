"""PORT-001 LLMProvider adapters (FakeOutreachLLM, HttpOutreachLLM) & factory."""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlparse

import httpx
from jobgers_shared.core_ports import DotEnvSecretStore, SecretStore
from jobgers_shared.errors import DomainError

from services.outreach.ports.clients import (
    LLMProvider,
    ProviderCapabilities,
    StructuredResult,
    load_prompt_bundle,
)

if TYPE_CHECKING:
    from services.outreach.application.config import OutreachSettings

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
_LOCAL_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_CLOUD_CAPS = ProviderCapabilities(
    max_context_tokens=128_000,
    supports_json_schema=True,
    cost_per_1k_input_usd=0.0005,
    cost_per_1k_output_usd=0.0015,
    requests_per_minute=60,
)
_LOCAL_CAPS = ProviderCapabilities(
    max_context_tokens=32_768,
    supports_json_schema=True,
    cost_per_1k_input_usd=0.0,
    cost_per_1k_output_usd=0.0,
    requests_per_minute=120,
)


def minimize_input_for_cloud(input_data: Mapping[str, Any]) -> dict[str, Any]:
    """Strip PII/sensitive fields before outbound cloud LLM calls (SEC-006)."""

    def _clean(val: Any) -> Any:
        if isinstance(val, Mapping):
            return {
                k: _clean(v)
                for k, v in cast(Mapping[Any, Any], val).items()
                if not (isinstance(k, str) and k.strip().lower() in CLOUD_SENSITIVE_FIELDS)
            }
        if isinstance(val, (list, tuple)):
            return [_clean(i) for i in cast(list[Any] | tuple[Any, ...], val)]
        return copy.deepcopy(val)

    return cast(dict[str, Any], _clean(input_data))


def _is_type(val: Any, expected: str) -> bool:
    if expected in {"integer", "number"}:
        ok = isinstance(val, int) if expected == "integer" else isinstance(val, (int, float))
        return ok and not isinstance(val, bool)
    return {
        "object": isinstance(val, dict),
        "array": isinstance(val, list),
        "string": isinstance(val, str),
        "boolean": isinstance(val, bool),
        "null": val is None,
    }.get(expected, True)


def validate_output_against_schema(
    data: Any, schema: Mapping[str, Any], path: str = "$"
) -> list[str]:
    """Validate structured LLM output against a JSON Schema subset."""
    errors: list[str] = []
    rt = schema.get("type")
    allowed = [rt] if isinstance(rt, str) else cast(list[Any], rt or [])
    if allowed and not any(_is_type(data, str(t)) for t in allowed):
        return [f"{path}: expected {rt}, got {type(data).__name__}"]
    if isinstance(data, dict):
        obj = cast(dict[str, Any], data)
        errors.extend(
            f"{path}.{r}: missing"
            for r in cast(list[Any], schema.get("required") or [])
            if str(r) not in obj
        )
        props = schema.get("properties")
        pmap: Mapping[str, Any] = (
            cast(Mapping[str, Any], props) if isinstance(props, Mapping) else {}
        )
        if schema.get("additionalProperties") is False and pmap:
            errors.extend(f"{path}.{k}: unexpected" for k in obj if k not in pmap)
        for k, sub in pmap.items():
            if k in obj and isinstance(sub, Mapping):
                errors.extend(
                    validate_output_against_schema(
                        obj[k], cast(Mapping[str, Any], sub), f"{path}.{k}"
                    )
                )
    elif isinstance(data, list):
        items = cast(list[Any], data)
        if isinstance(mi := schema.get("minItems"), int) and len(items) < mi:
            errors.append(f"{path}: < {mi} items")
        if isinstance(item_s := schema.get("items"), Mapping):
            sub_s = cast(Mapping[str, Any], item_s)
            for idx, item in enumerate(items):
                errors.extend(validate_output_against_schema(item, sub_s, f"{path}[{idx}]"))
    elif isinstance(data, str):
        if isinstance(mn := schema.get("minLength"), int) and len(data) < mn:
            errors.append(f"{path}: length < {mn}")
        if isinstance(mx := schema.get("maxLength"), int) and len(data) > mx:
            errors.append(f"{path}: length > {mx}")
    return errors


def _parse_json_object(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return cast(dict[str, Any], raw)
    cleaned = str(raw).strip()
    if cleaned.startswith("```"):
        cleaned = "\n".join(
            ln for ln in cleaned.splitlines() if not ln.strip().startswith("```")
        ).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("LLM response is not a JSON object.")
    return cast(dict[str, Any], parsed)


class FakeOutreachLLM:
    """Deterministic offline PORT-001 LLMProvider for outreach drafting (BR-001, BR-007)."""

    provider_name: str = "fake"

    def __init__(
        self,
        *,
        model: str = "deterministic-v1",
        response_override: Mapping[str, Any] | None = None,
        raise_error: Exception | None = None,
    ) -> None:
        self._model = model
        self._override = dict(response_override) if response_override is not None else None
        self._raise_error = raise_error

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Declare deterministic fake capabilities ($0 cost)."""
        return _LOCAL_CAPS

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        """Generate a truthful 4-sentence cold outreach draft from master bullets."""
        del task
        if self._raise_error is not None:
            raise self._raise_error
        model = (model_override or self._model).strip() or "deterministic-v1"
        if self._override is not None:
            data = copy.deepcopy(self._override)
        else:
            company = str(input_data.get("company") or "your team")
            role = str(input_data.get("role_title") or "the role")
            contact = str(input_data.get("contact_name") or "Hiring Manager")
            raw = input_data.get("master_bullets")
            bullets = (
                [cast(dict[str, Any], b) for b in cast(list[Any], raw) if isinstance(b, Mapping)][
                    :2
                ]
                if isinstance(raw, list)
                else []
            )
            cited = [str(b.get("id")) for b in bullets if b.get("id")]
            hi = " ".join(str(b.get("content_text") or "").strip() for b in bullets)
            msg = (
                f"Hi {contact}, I recently applied for the {role} opening at {company}. "
                f"In my prior work, {hi or 'my engineering work'} This aligns closely with your "
                f"team's goals for {role}. I would welcome a brief conversation if there is a fit."
            )
            data = {"draft_message": msg[:2000], "cited_bullet_ids": cited}
        if errs := validate_output_against_schema(data, schema):
            raise DomainError("LLM_OUTPUT_INVALID", f"Fake LLM invalid: {'; '.join(errs)}", 502)
        return StructuredResult(
            provider=self.provider_name,
            model=model,
            data=data,
            prompt_tokens=80,
            completion_tokens=60,
            cost_usd=0.0,
        )


def _gemini_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in schema.items():
        if k in {"$schema", "title", "additionalProperties"}:
            continue
        if k == "properties" and isinstance(v, Mapping):
            props = cast(Mapping[str, Any], v)
            out[k] = {
                pk: _gemini_schema(cast(Mapping[str, Any], pv))
                for pk, pv in props.items()
                if isinstance(pv, Mapping)
            }
        else:
            out[k] = _gemini_schema(cast(Mapping[str, Any], v)) if isinstance(v, Mapping) else v
    return out


@dataclass(frozen=True, slots=True)
class _ProviderCfg:
    is_local: bool
    capabilities: ProviderCapabilities
    usage_root: str | None
    in_key: str
    out_key: str


_PROVIDER_CFGS: dict[str, _ProviderCfg] = {
    "gemini": _ProviderCfg(
        False, _CLOUD_CAPS, "usageMetadata", "promptTokenCount", "candidatesTokenCount"
    ),
    "openai": _ProviderCfg(False, _CLOUD_CAPS, "usage", "prompt_tokens", "completion_tokens"),
    "anthropic": _ProviderCfg(False, _CLOUD_CAPS, "usage", "input_tokens", "output_tokens"),
    "ollama": _ProviderCfg(True, _LOCAL_CAPS, None, "prompt_eval_count", "eval_count"),
}


class HttpOutreachLLM:
    """Direct `httpx` REST adapter supporting gemini, openai, anthropic, and local ollama."""

    def __init__(
        self,
        *,
        provider: str,
        model: str,
        api_key: str = "",
        ollama_base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 90.0,
        prompts_dir: Path | str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.provider_name = provider.strip().lower()
        cfg = _PROVIDER_CFGS.get(self.provider_name)
        if cfg is None:
            raise DomainError("LLM_CONFIG_ERROR", f"Unsupported AI_PROVIDER '{provider}'.", 500)
        self._cfg, self._model, self._api_key = cfg, model.strip(), api_key.strip()
        self._ollama_base_url = ollama_base_url.strip().rstrip("/")
        self._timeout, self._prompts_dir, self._client = timeout_seconds, prompts_dir, client
        if cfg.is_local:
            parsed = urlparse(self._ollama_base_url)
            if (
                parsed.scheme not in {"http", "https"}
                or (parsed.hostname or "") not in _LOCAL_HOSTS
            ):
                raise DomainError(
                    "LLM_CONFIG_ERROR",
                    f"Ollama must target localhost, got '{ollama_base_url}'.",
                    500,
                )

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Declare provider capabilities."""
        return self._cfg.capabilities

    def _build_request(
        self, task: str, model: str, schema: Mapping[str, Any], prompt: str
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        hdr = {"Content-Type": "application/json"}
        msgs = [{"role": "user", "content": prompt}]
        if self.provider_name == "gemini":
            return (
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"x-goog-api-key": self._api_key, **hdr},
                {
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "responseSchema": _gemini_schema(schema),
                    },
                },
            )
        if self.provider_name == "openai":
            rf = {
                "type": "json_schema",
                "json_schema": {"name": task, "schema": dict(schema), "strict": False},
            }
            return (
                "https://api.openai.com/v1/chat/completions",
                {"Authorization": f"Bearer {self._api_key}", **hdr},
                {"model": model, "messages": msgs, "response_format": rf},
            )
        if self.provider_name == "anthropic":
            tool = {
                "name": "submit_structured_output",
                "description": task,
                "input_schema": dict(schema),
            }
            return (
                "https://api.anthropic.com/v1/messages",
                {"x-api-key": self._api_key, "anthropic-version": "2023-06-01", **hdr},
                {
                    "model": model,
                    "max_tokens": 1024,
                    "tools": [tool],
                    "tool_choice": {"type": "tool", "name": "submit_structured_output"},
                    "messages": msgs,
                },
            )
        return (
            f"{self._ollama_base_url}/api/chat",
            hdr,
            {"model": model, "messages": msgs, "format": dict(schema), "stream": False},
        )

    def _extract(self, raw: Mapping[str, Any]) -> tuple[dict[str, Any], int, int]:
        def _dig(*keys: str | int) -> Any:
            cur: Any = raw
            for k in keys:
                cur = cur[k]
            return cur

        if self.provider_name == "gemini":
            parsed = _parse_json_object(_dig("candidates", 0, "content", "parts", 0, "text"))
        elif self.provider_name == "openai":
            parsed = _parse_json_object(_dig("choices", 0, "message", "content"))
        elif self.provider_name == "anthropic":
            parsed = None
            for block in cast(list[Any], raw["content"]):
                if isinstance(block, Mapping):
                    b = cast(Mapping[str, Any], block)
                    if b.get("type") == "tool_use" and isinstance(b.get("input"), dict):
                        parsed = cast(dict[str, Any], b["input"])
                        break
                    if b.get("type") == "text":
                        parsed = _parse_json_object(b.get("text") or "")
                        break
            if parsed is None:
                raise ValueError("Missing Anthropic structured output block.")
        else:
            parsed = _parse_json_object(_dig("message", "content"))
        usage = (
            cast(Mapping[str, Any], raw.get(self._cfg.usage_root) or {})
            if self._cfg.usage_root
            else raw
        )
        return parsed, int(usage.get(self._cfg.in_key) or 0), int(usage.get(self._cfg.out_key) or 0)

    async def _post_json(
        self, url: str, headers: Mapping[str, str], payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        try:
            if self._client is not None:
                resp = await self._client.post(
                    url, headers=dict(headers), json=dict(payload), timeout=self._timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as owned:
                    resp = await owned.post(url, headers=dict(headers), json=dict(payload))
        except httpx.HTTPError as exc:
            raise DomainError(
                "LLM_UNAVAILABLE", f"LLM '{self.provider_name}' unreachable.", 503
            ) from exc
        if not (200 <= resp.status_code < 300):
            raise DomainError(
                "LLM_UNAVAILABLE", f"LLM '{self.provider_name}' HTTP {resp.status_code}.", 503
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise DomainError(
                "LLM_OUTPUT_INVALID", f"LLM '{self.provider_name}' invalid JSON.", 502
            ) from exc
        if not isinstance(data, dict):
            raise DomainError(
                "LLM_OUTPUT_INVALID", f"LLM '{self.provider_name}' non-object JSON.", 502
            )
        return cast(dict[str, Any], data)

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        """Call configured LLM endpoint with SEC-006 minimization and 1x schema retry."""
        model = (model_override if model_override is not None else self._model).strip()
        if not model:
            raise DomainError(
                "LLM_CONFIG_ERROR", f"AI_MODEL required for '{self.provider_name}'.", 500
            )
        if not self._cfg.is_local and not self._api_key and self._client is None:
            raise DomainError(
                "LLM_CONFIG_ERROR", f"AI_API_KEY required for '{self.provider_name}'.", 500
            )
        prepared = dict(input_data) if self._cfg.is_local else minimize_input_for_cloud(input_data)
        correction: str | None = None
        for attempt in range(2):
            try:
                prompt = load_prompt_bundle(task, self._prompts_dir).render(prepared)
            except DomainError:
                prompt = (
                    f"Task: {task}\nInput: {json.dumps(prepared)}\n"
                    f"Schema: {json.dumps(dict(schema))}"
                )
            if correction:
                prompt = f"{prompt}\n\nCORRECTION REQUIRED: {correction}\nReturn ONLY valid JSON."
            url, headers, payload = self._build_request(task, model, schema, prompt)
            raw_resp = await self._post_json(url, headers, payload)
            try:
                parsed, p_tok, c_tok = self._extract(raw_resp)
                errors = validate_output_against_schema(parsed, schema)
            except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
                parsed, p_tok, c_tok, errors = (
                    {},
                    0,
                    0,
                    [f"Malformed {self.provider_name} JSON: {exc}"],
                )
            if not errors:
                caps = self._cfg.capabilities
                cost = round(
                    (max(0, p_tok) / 1000.0) * caps.cost_per_1k_input_usd
                    + (max(0, c_tok) / 1000.0) * caps.cost_per_1k_output_usd,
                    8,
                )
                return StructuredResult(
                    provider=self.provider_name,
                    model=model,
                    data=parsed,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    cost_usd=cost,
                )
            if attempt == 0:
                correction = "; ".join(errors)
                continue
            raise DomainError(
                "LLM_OUTPUT_INVALID", f"{self.provider_name} invalid: {'; '.join(errors)}", 502
            )
        raise AssertionError("unreachable")  # pragma: no cover


def build_llm_provider(
    settings: OutreachSettings,
    *,
    secret_store: SecretStore | None = None,
    client: httpx.AsyncClient | None = None,
) -> LLMProvider:
    """Build config-driven `PORT-001` LLMProvider from `OutreachSettings`."""
    provider_key = settings.ai_provider.strip().lower()
    if provider_key == "fake":
        return FakeOutreachLLM(model=settings.ai_model or "deterministic-v1")
    secrets: SecretStore = secret_store or DotEnvSecretStore(Path(".env"))
    api_key = next(
        (
            s.strip()
            for k in ("AI_API_KEY", f"{provider_key.upper()}_API_KEY")
            if (s := secrets.get_secret(k)) and s.strip()
        ),
        (settings.ai_api_key or "").strip(),
    )
    return HttpOutreachLLM(
        provider=provider_key,
        model=settings.ai_model,
        api_key=api_key,
        ollama_base_url=settings.ollama_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        prompts_dir=Path(settings.prompts_dir) if settings.prompts_dir else None,
        client=client,
    )
