"""Structured JSON logging with automated PII and secret scrubbing (SEC-002)."""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping, MutableMapping
from typing import Any, TextIO, cast

import structlog

REDACTED = "[REDACTED]"

SENSITIVE_KEY_PATTERNS: tuple[str, ...] = (
    "api_key",
    "password",
    "token",
    "secret",
    "authorization",
    "email_body",
    "resume_text",
    "cover_letter_text",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(pattern in lowered for pattern in SENSITIVE_KEY_PATTERNS)


def _scrub_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        mapping = cast(Mapping[Any, Any], value)
        scrubbed: dict[Any, Any] = {}
        for k, v in mapping.items():
            if isinstance(k, str) and _is_sensitive_key(k):
                scrubbed[k] = REDACTED
            else:
                scrubbed[k] = _scrub_value(v)
        return scrubbed
    if isinstance(value, list):
        items = cast(list[Any], value)
        return [_scrub_value(item) for item in items]
    if isinstance(value, tuple):
        items_t = cast(tuple[Any, ...], value)
        return tuple(_scrub_value(item) for item in items_t)
    return value


def scrub_sensitive_fields(
    logger: Any,
    method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Recursively redact sensitive keys in `structlog` event dictionaries."""
    del logger, method_name
    for key in list(event_dict.keys()):
        if _is_sensitive_key(key):
            event_dict[key] = REDACTED
        else:
            event_dict[key] = _scrub_value(event_dict[key])
    return event_dict


def _make_service_injector(service_name: str) -> structlog.types.Processor:
    def inject_service(
        logger: Any,
        method_name: str,
        event_dict: MutableMapping[str, Any],
    ) -> MutableMapping[str, Any]:
        del logger, method_name
        event_dict.setdefault("service", service_name)
        return event_dict

    return inject_service


def configure_logging(
    service_name: str,
    level: str = "INFO",
    stream: TextIO | None = None,
) -> None:
    """Configure `structlog` JSON logging with UTC timestamps and PII scrubbing."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    target_stream = stream if stream is not None else sys.stdout

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            _make_service_injector(service_name),
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            scrub_sensitive_fields,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(file=target_stream),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str | None = None) -> Any:
    """Return a bound `structlog` logger."""
    if name is not None:
        return structlog.get_logger(name)
    return structlog.get_logger()
