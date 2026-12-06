"""RFC 9562 UUIDv7 identifier generator with deterministic test hook."""

from __future__ import annotations

import secrets
import threading
import time
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar

_id_generator_override: ContextVar[Callable[[], str] | None] = ContextVar(
    "jobgers_id_generator_override",
    default=None,
)

_lock = threading.Lock()
_last_ms = -1
_last_seq = 0


def _generate_uuid7() -> str:
    """Generate a 36-character lowercase hyphenated RFC 9562 UUIDv7 string."""
    global _last_ms, _last_seq

    with _lock:
        now_ms = time.time_ns() // 1_000_000
        if now_ms <= _last_ms:
            now_ms = _last_ms
            _last_seq += 1
            if _last_seq > 0xFFF:
                _last_ms += 1
                now_ms = _last_ms
                _last_seq = secrets.randbits(8)
        else:
            _last_ms = now_ms
            _last_seq = secrets.randbits(10)

        seq = _last_seq

    rand_b = secrets.randbits(62)
    value = ((now_ms & 0xFFFFFFFFFFFF) << 80) | (0x7 << 76) | (seq << 64) | (0b10 << 62) | rand_b
    return str(uuid.UUID(int=value))


def new_uuid7() -> str:
    """Return a time-ordered UUIDv7 string, honoring any active test override."""
    override = _id_generator_override.get()
    if override is not None:
        return override()
    return _generate_uuid7()


@contextmanager
def override_id_generator(fn: Callable[[], str] | None) -> Generator[None]:
    """Temporarily override `new_uuid7()` for deterministic tests."""
    token = _id_generator_override.set(fn)
    try:
        yield
    finally:
        _id_generator_override.reset(token)
