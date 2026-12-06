"""Jobgers shared infrastructure primitives and core port protocols/adapters."""

from __future__ import annotations

from jobgers_shared.core_ports import (
    Clock,
    DictSecretStore,
    DotEnvSecretStore,
    FrozenClock,
    LocalFsStorage,
    SecretStore,
    Storage,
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
    SENSITIVE_KEY_PATTERNS,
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
    EventBus,
    InMemoryEventBus,
    LocalHttpOutboxAdapter,
    OutboxEvent,
)

__all__ = [
    "EXEMPT_PATHS",
    "SENSITIVE_KEY_PATTERNS",
    "Clock",
    "DictSecretStore",
    "DomainError",
    "DotEnvSecretStore",
    "EventBus",
    "FrozenClock",
    "InMemoryEventBus",
    "JobgersSecurityMiddleware",
    "LocalFsStorage",
    "LocalHttpOutboxAdapter",
    "OutboxEvent",
    "ProblemDetails",
    "SecretStore",
    "Storage",
    "SystemClock",
    "TempStorage",
    "configure_cors",
    "configure_logging",
    "domain_error_to_problem",
    "get_logger",
    "install_security_middleware",
    "new_uuid7",
    "override_id_generator",
    "register_error_handlers",
    "scrub_sensitive_fields",
]
