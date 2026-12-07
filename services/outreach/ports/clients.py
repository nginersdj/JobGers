"""Upstream client protocols (SVC-001, SVC-004), PORT-001 re-exports, and prompt loader."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, cast

import jinja2
from jobgers_shared.errors import DomainError

from contracts.ports.protocols import LLMProvider, ProviderCapabilities, StructuredResult
from services.outreach.domain.entities import (
    HiringManagerContact,
    MasterBulletSnapshot,
    TrackedApplicationSnapshot,
)

_DEFAULT_PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"


class ProfileClient(Protocol):
    """Sync HTTP port to SVC-001 (`API-001`) for master resume bullets."""

    async def get_master_bullets(
        self, correlation_id: str | None = None
    ) -> list[MasterBulletSnapshot]: ...


class TrackerClient(Protocol):
    """Sync HTTP port to SVC-004 (`API-009`) for application lookup & manual outreach logging."""

    async def get_application(
        self, tracked_application_id: str, correlation_id: str | None = None
    ) -> TrackedApplicationSnapshot | None: ...

    async def log_manual_outreach_sent(
        self,
        tracked_application_id: str,
        sent_at: datetime,
        contacts: Sequence[HiringManagerContact],
        existing_notes: str | None = None,
        correlation_id: str | None = None,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class PromptBundle:
    """Versioned Jinja2 prompt template and input/output JSON Schemas for an AI task."""

    task: str
    version: str
    template_text: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]

    def render(self, context: Mapping[str, Any]) -> str:
        """Render the Markdown prompt template using Jinja2."""
        return (
            jinja2.Environment(autoescape=False)
            .from_string(self.template_text)
            .render(**dict(context))
        )


def load_prompt_bundle(
    task: str, prompts_dir: Path | str | None = None, *, version: str = "v1"
) -> PromptBundle:
    """Load `v1.md`, `input.schema.json`, and `output.schema.json` for `task`."""
    task_dir = (Path(prompts_dir) if prompts_dir is not None else _DEFAULT_PROMPTS_DIR) / task
    p_path = task_dir / f"{version}.md"
    in_path, out_path = task_dir / "input.schema.json", task_dir / "output.schema.json"
    for req in (p_path, in_path, out_path):
        if not req.is_file():
            raise DomainError("PROMPT_NOT_FOUND", f"Missing prompt artifact: {req.name}", 500)
    return PromptBundle(
        task=task,
        version=version,
        template_text=p_path.read_text(encoding="utf-8"),
        input_schema=cast(dict[str, Any], json.loads(in_path.read_text(encoding="utf-8"))),
        output_schema=cast(dict[str, Any], json.loads(out_path.read_text(encoding="utf-8"))),
    )


__all__ = [
    "LLMProvider",
    "ProfileClient",
    "PromptBundle",
    "ProviderCapabilities",
    "StructuredResult",
    "TrackerClient",
    "load_prompt_bundle",
]
