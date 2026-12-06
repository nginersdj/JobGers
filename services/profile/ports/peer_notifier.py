"""Peer notification port protocol for EVT-007 synchronous workspace data clear."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class FanoutOutcome:
    """Result of fanning out EVT-007 to peer Jobgers microservices."""

    cleared_services: tuple[str, ...]
    failed_services: dict[str, str]


class DataClearFanout(Protocol):
    """Port for synchronous EVT-007 HTTP fan-out across peer services."""

    async def broadcast_data_clear(
        self,
        event_id: str,
        correlation_id: str,
        requested_at: datetime,
    ) -> FanoutOutcome: ...
