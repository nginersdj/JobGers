"""AI quality & truthfulness `/evals` pytest suite (PH-08: BR-001, BR-006, MET-003/004)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

import evals.run_evals as run_evals_module
from evals.run_evals import EvalReport, run_evaluation
from services.pack.adapters.llm.ollama_adapter import OllamaLocalAdapter

_DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
_MASTER_RESUME_PATH = _DATASETS_DIR / "master_resume_18_bullets.json"
_GOLDEN_JDS_PATH = _DATASETS_DIR / "golden_india_jds_20.json"
_GOLDEN_EMAILS_PATH = _DATASETS_DIR / "golden_emails_25.json"


def _load_records(path: Path) -> list[dict[str, Any]]:
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return [cast(dict[str, Any], item) for item in cast(list[Any], raw)]
    if isinstance(raw, dict):
        for value in cast(dict[str, Any], raw).values():
            if isinstance(value, list):
                return [cast(dict[str, Any], item) for item in cast(list[Any], value)]
    raise AssertionError(f"Expected JSON array or dict-wrapped array in {path}")


def test_evals_datasets_match_required_counts_and_ambiguous_cases() -> None:
    master_bullets = _load_records(_MASTER_RESUME_PATH)
    golden_jds = _load_records(_GOLDEN_JDS_PATH)
    golden_emails = _load_records(_GOLDEN_EMAILS_PATH)

    assert len(master_bullets) == 18
    assert len(golden_jds) == 20
    assert len(golden_emails) == 25

    emails_blob = json.dumps(golden_emails).lower()
    assert "zepto" in emails_blob
    assert "swiggy" in emails_blob


def test_evals_resolve_llm_provider_routes_ollama_to_ollama_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AI_FALLBACK_PROVIDER", raising=False)
    monkeypatch.delenv("AI_MODEL", raising=False)
    llm, provider_name, _model_name = run_evals_module._resolve_llm_provider(  # pyright: ignore[reportPrivateUsage]
        "ollama", None
    )
    assert provider_name == "ollama"
    assert isinstance(llm, OllamaLocalAdapter)


async def test_BR001_BR006_MET003_MET004_evals_suite_passes_thresholds() -> None:
    report: EvalReport = await run_evaluation(provider="fake")

    assert report.passed is True
    assert report.br001_truthfulness_rate == 1.0
    assert report.schema_validity_rate >= 0.95
    assert report.email_accuracy_rate >= 0.90
    assert report.false_auto_update_rate == 0.0
