"""State machine SM-003 (`ApplicationPack.status`) transition validator."""

from __future__ import annotations

from jobgers_shared.errors import DomainError

from services.pack.domain.entities import PackStatus

ALLOWED_PACK_TRANSITIONS: dict[PackStatus, frozenset[PackStatus]] = {
    "Drafting": frozenset({"Ready", "Failed"}),
    "Ready": frozenset({"Edited", "Exported"}),
    "Edited": frozenset({"Edited", "Exported"}),
    "Exported": frozenset({"Edited", "Exported"}),
    "Failed": frozenset({"Drafting"}),
}


def validate_pack_transition(current: PackStatus, target: PackStatus) -> None:
    """Validate `SM-003` transition or raise `409 INVALID_PACK_TRANSITION`."""
    allowed = ALLOWED_PACK_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise DomainError(
            "INVALID_PACK_TRANSITION",
            f"Cannot transition ApplicationPack from {current} to {target}.",
            status_code=409,
        )
