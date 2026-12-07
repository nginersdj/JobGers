"""PORT-001 LLMProvider protocol, re-exports, and versioned prompt bundle loader."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import jinja2
from jobgers_shared.errors import DomainError

from contracts.ports.protocols import LLMProvider, ProviderCapabilities, StructuredResult

_DEFAULT_PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"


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
        env = jinja2.Environment(autoescape=False)
        template = env.from_string(self.template_text)
        return template.render(**dict(context))


def load_prompt_bundle(
    task: str,
    prompts_dir: Path | str | None = None,
    *,
    version: str = "v1",
) -> PromptBundle:
    """Load `v1.md`, `input.schema.json`, and `output.schema.json` for `task`."""
    base_dir = Path(prompts_dir) if prompts_dir is not None else _DEFAULT_PROMPTS_DIR
    task_dir = base_dir / task
    prompt_path = task_dir / f"{version}.md"
    input_schema_path = task_dir / "input.schema.json"
    output_schema_path = task_dir / "output.schema.json"

    for required_path in (prompt_path, input_schema_path, output_schema_path):
        if not required_path.is_file():
            raise DomainError(
                "PROMPT_NOT_FOUND",
                f"Missing prompt artifact for task '{task}': {required_path.name}",
                status_code=500,
            )

    template_text = prompt_path.read_text(encoding="utf-8")
    input_schema = cast(dict[str, Any], json.loads(input_schema_path.read_text(encoding="utf-8")))
    output_schema = cast(dict[str, Any], json.loads(output_schema_path.read_text(encoding="utf-8")))
    return PromptBundle(
        task=task,
        version=version,
        template_text=template_text,
        input_schema=input_schema,
        output_schema=output_schema,
    )


__all__ = [
    "LLMProvider",
    "PromptBundle",
    "ProviderCapabilities",
    "StructuredResult",
    "load_prompt_bundle",
]
