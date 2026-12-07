"""AI quality evaluation harness enforcing Tech PRD §17.1 gates (BR-001, schema, email)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from jobgers_shared.errors import DomainError

from services.pack.adapters.llm import build_llm_provider, validate_output_against_schema
from services.pack.adapters.llm.fake_llm import DeterministicFakeLLM
from services.pack.application.config import PackSettings
from services.pack.domain.entities import MasterBullet, TailoredBullet
from services.pack.domain.truthfulness import verify_tailored_pack
from services.pack.ports.llm_provider import LLMProvider, load_prompt_bundle

_DATASETS_DIR = Path(__file__).resolve().parent / "datasets"

THRESHOLD_BR001_TRUTHFULNESS = 1.0
THRESHOLD_SCHEMA_VALIDITY = 0.95
THRESHOLD_EMAIL_ACCURACY = 0.90
THRESHOLD_FALSE_AUTO_UPDATE = 0.0
AUTO_UPDATE_CONFIDENCE_MIN = 0.85


@dataclass(frozen=True, slots=True)
class EvalReport:
    """Structured results and §17.1 pass/fail verdict from `/evals`."""

    provider: str
    model: str
    total_jds: int
    total_emails: int
    br001_truthfulness_rate: float
    schema_validity_rate: float
    email_accuracy_rate: float
    false_auto_update_rate: float
    truthful_jds: int
    schema_checks_passed: int
    schema_checks_total: int
    emails_accurate: int
    ambiguous_email_count: int
    false_auto_updates: int
    passed: bool
    failures: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize evaluation report for structured CLI logging."""
        return {
            "provider": self.provider,
            "model": self.model,
            "total_jds": self.total_jds,
            "total_emails": self.total_emails,
            "br001_truthfulness_rate": round(self.br001_truthfulness_rate, 4),
            "schema_validity_rate": round(self.schema_validity_rate, 4),
            "email_accuracy_rate": round(self.email_accuracy_rate, 4),
            "false_auto_update_rate": round(self.false_auto_update_rate, 4),
            "truthful_jds": self.truthful_jds,
            "schema_checks_passed": self.schema_checks_passed,
            "schema_checks_total": self.schema_checks_total,
            "emails_accurate": self.emails_accurate,
            "ambiguous_email_count": self.ambiguous_email_count,
            "false_auto_updates": self.false_auto_updates,
            "passed": self.passed,
            "failures": list(self.failures),
        }


def _load_json(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return cast(dict[str, Any], raw)


def _load_master_resume(
    datasets_dir: Path,
) -> tuple[dict[str, Any], list[MasterBullet], list[dict[str, Any]], list[str]]:
    payload = _load_json(datasets_dir / "master_resume_18_bullets.json")
    profile = cast(dict[str, Any], payload["profile"])
    raw_bullets = cast(list[dict[str, Any]], payload["bullets"])

    master_bullets: list[MasterBullet] = []
    master_skills_set: set[str] = set()
    for item in raw_bullets:
        tags = [str(tag).strip() for tag in cast(list[Any], item.get("skills_tags") or [])]
        master_skills_set.update(t for t in tags if t)
        master_bullets.append(
            MasterBullet(
                id=str(item["id"]),
                profile_id=str(item["profile_id"]),
                section_type=str(item.get("section_type") or "experience"),
                org_or_title=str(item["org_or_title"]),
                date_range=(
                    str(item["date_range"]) if item.get("date_range") is not None else None
                ),
                content_text=str(item["content_text"]),
                skills_tags=tuple(tags),
                sort_order=int(item.get("sort_order", 0)),
            )
        )
    return profile, master_bullets, raw_bullets, sorted(master_skills_set)


def _parse_tailored_bullets(raw: Any) -> list[TailoredBullet]:
    if not isinstance(raw, list):
        return []
    parsed: list[TailoredBullet] = []
    for item in cast(list[Any], raw):
        if not isinstance(item, Mapping):
            continue
        m = cast(Mapping[str, Any], item)
        parsed.append(
            TailoredBullet(
                source_bullet_id=str(m.get("source_bullet_id") or "").strip(),
                tailored_text=str(m.get("tailored_text") or "").strip(),
                section_type=str(m.get("section_type") or "experience"),
                org_or_title=str(m.get("org_or_title") or ""),
                date_range=(str(m["date_range"]) if m.get("date_range") is not None else None),
            )
        )
    return parsed


def _parse_str_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in cast(list[Any], raw) if str(item).strip()]


def _resolve_llm_provider(provider: str, model: str | None) -> tuple[LLMProvider, str, str]:
    normalized_provider = provider.strip().lower() or "fake"
    resolved_model = (model or "").strip()
    if normalized_provider == "fake":
        effective_model = resolved_model or "deterministic-v1"
        return DeterministicFakeLLM(model=effective_model), "fake", effective_model

    overrides: dict[str, str] = {"AI_PROVIDER": normalized_provider}
    if resolved_model:
        overrides["AI_MODEL"] = resolved_model
    settings = PackSettings.model_validate(overrides)
    return (
        build_llm_provider(settings),
        normalized_provider,
        resolved_model or settings.ai_model or "default",
    )


async def _invoke_checked(
    llm: LLMProvider,
    task: str,
    schema: Mapping[str, Any],
    input_data: Mapping[str, Any],
    model_override: str | None,
) -> tuple[dict[str, Any] | None, bool, str | None]:
    try:
        res = await llm.generate_structured(
            task,
            schema,
            input_data,
            model_override=model_override,
        )
    except DomainError as exc:
        return None, False, f"{task} failed ({exc.code}): {exc.message}"

    errors = validate_output_against_schema(res.data, schema)
    if errors:
        return res.data, False, f"{task} schema errors: {'; '.join(errors)}"
    return res.data, True, None


async def run_evaluation(
    provider: str = "fake",
    model: str | None = None,
    *,
    datasets_dir: Path | None = None,
) -> EvalReport:
    """Run all 20 golden JDs and 25 test emails against `PORT-001` and check §17.1 gates."""
    resolved_datasets = datasets_dir or _DATASETS_DIR
    profile, master_bullets, bullet_dicts, master_skills = _load_master_resume(resolved_datasets)
    jds_payload = _load_json(resolved_datasets / "golden_india_jds_20.json")
    emails_payload = _load_json(resolved_datasets / "golden_emails_25.json")

    jds = cast(list[dict[str, Any]], jds_payload["jds"])
    emails = cast(list[dict[str, Any]], emails_payload["emails"])

    llm, provider_name, model_name = _resolve_llm_provider(provider, model)

    tailor_bundle = load_prompt_bundle("tailor_resume")
    cover_bundle = load_prompt_bundle("draft_cover_letter")
    skills_bundle = load_prompt_bundle("extract_skills")
    email_bundle = load_prompt_bundle("classify_email")

    schema_checks_total = 0
    schema_checks_passed = 0
    truthful_jds = 0
    detail_failures: list[str] = []

    for jd in jds:
        jd_id = str(jd["id"])
        job_title = str(jd["job_title"])
        company = str(jd["company"])
        job_description = str(jd["job_description"])

        tailor_input: dict[str, Any] = {
            "job_title": job_title,
            "company": company,
            "job_description": job_description,
            "master_bullets": bullet_dicts,
            "candidate_name": profile["full_name"],
            "target_titles": profile.get("target_titles", []),
            "guidance": None,
            "truthfulness_feedback": None,
        }
        cover_input: dict[str, Any] = {
            "job_title": job_title,
            "company": company,
            "job_description": job_description,
            "master_bullets": bullet_dicts,
            "candidate_name": profile["full_name"],
            "guidance": None,
            "truthfulness_feedback": None,
        }
        skills_input: dict[str, Any] = {
            "job_title": job_title,
            "job_description": job_description,
            "master_skills": master_skills,
            "master_bullets": bullet_dicts,
        }

        tailor_data, tailor_ok, tailor_err = await _invoke_checked(
            llm, "tailor_resume", tailor_bundle.output_schema, tailor_input, model
        )
        cover_data, cover_ok, cover_err = await _invoke_checked(
            llm, "draft_cover_letter", cover_bundle.output_schema, cover_input, model
        )
        skills_data, skills_ok, skills_err = await _invoke_checked(
            llm, "extract_skills", skills_bundle.output_schema, skills_input, model
        )

        schema_checks_total += 3
        schema_checks_passed += int(tailor_ok) + int(cover_ok) + int(skills_ok)
        for err in (tailor_err, cover_err, skills_err):
            if err:
                detail_failures.append(f"{jd_id}: {err}")

        if tailor_data is None or cover_data is None or skills_data is None:
            continue

        tailored_bullets = _parse_tailored_bullets(tailor_data.get("tailored_bullets"))
        combined_skills: list[str] = list(
            dict.fromkeys(
                _parse_str_list(tailor_data.get("recommended_skills"))
                + _parse_str_list(skills_data.get("recommended_skills"))
            )
        )
        cited_ids = _parse_str_list(cover_data.get("cited_bullet_ids"))

        audit = verify_tailored_pack(
            master_bullets,
            tailored_bullets,
            combined_skills,
            cited_cover_letter_bullet_ids=cited_ids,
        )
        if audit.passed:
            truthful_jds += 1
        else:
            violation_summary = "; ".join(v.detail for v in audit.violations)
            detail_failures.append(f"{jd_id}: BR-001 violation ({violation_summary})")

    emails_accurate = 0
    ambiguous_email_count = 0
    false_auto_updates = 0

    for email in emails:
        email_id = str(email["id"])
        is_ambiguous = bool(email.get("is_ambiguous", False))
        if is_ambiguous:
            ambiguous_email_count += 1

        email_input: dict[str, Any] = {
            "sender": str(email["sender"]),
            "subject": str(email["subject"]),
            "snippet": str(email["snippet"]),
            "tracked_applications": cast(
                Sequence[Mapping[str, Any]], email["tracked_applications"]
            ),
        }
        email_data, email_ok, email_err = await _invoke_checked(
            llm, "classify_email", email_bundle.output_schema, email_input, model
        )
        schema_checks_total += 1
        schema_checks_passed += int(email_ok)
        if email_err:
            detail_failures.append(f"{email_id}: {email_err}")
        if email_data is None:
            continue

        detected_status = email_data.get("detected_status")
        matched_app_id = email_data.get("matched_application_id")
        raw_conf = email_data.get("confidence_score")
        confidence = float(raw_conf) if isinstance(raw_conf, (int, float)) else 0.0

        expected_status = email.get("expected_status")
        expected_app_id = email.get("expected_matched_application_id")

        if is_ambiguous:
            auto_updated = matched_app_id is not None and confidence >= AUTO_UPDATE_CONFIDENCE_MIN
            if auto_updated:
                false_auto_updates += 1
                detail_failures.append(
                    f"{email_id}: false auto-update on ambiguous email "
                    f"(matched={matched_app_id}, confidence={confidence})"
                )
            elif detected_status == expected_status and matched_app_id is None:
                emails_accurate += 1
            else:
                detail_failures.append(
                    f"{email_id}: ambiguous classification mismatch "
                    f"(got status={detected_status}, matched={matched_app_id})"
                )
        else:
            if detected_status == expected_status and matched_app_id == expected_app_id:
                emails_accurate += 1
            else:
                detail_failures.append(
                    f"{email_id}: expected ({expected_status}, {expected_app_id}), "
                    f"got ({detected_status}, {matched_app_id})"
                )

    total_jds = len(jds)
    total_emails = len(emails)
    br001_rate = (truthful_jds / total_jds) if total_jds else 0.0
    schema_rate = (schema_checks_passed / schema_checks_total) if schema_checks_total else 0.0
    email_rate = (emails_accurate / total_emails) if total_emails else 0.0
    false_auto_rate = (false_auto_updates / ambiguous_email_count) if ambiguous_email_count else 0.0

    threshold_failures: list[str] = []
    if br001_rate < THRESHOLD_BR001_TRUTHFULNESS:
        threshold_failures.append(
            f"br001_truthfulness_rate={br001_rate:.4f} < {THRESHOLD_BR001_TRUTHFULNESS:.2f}"
        )
    if schema_rate < THRESHOLD_SCHEMA_VALIDITY:
        threshold_failures.append(
            f"schema_validity_rate={schema_rate:.4f} < {THRESHOLD_SCHEMA_VALIDITY:.2f}"
        )
    if email_rate < THRESHOLD_EMAIL_ACCURACY:
        threshold_failures.append(
            f"email_accuracy_rate={email_rate:.4f} < {THRESHOLD_EMAIL_ACCURACY:.2f}"
        )
    if false_auto_rate > THRESHOLD_FALSE_AUTO_UPDATE:
        threshold_failures.append(
            f"false_auto_update_rate={false_auto_rate:.4f} > {THRESHOLD_FALSE_AUTO_UPDATE:.2f}"
        )

    all_failures = tuple(threshold_failures + detail_failures)
    passed = len(threshold_failures) == 0

    return EvalReport(
        provider=provider_name,
        model=model_name,
        total_jds=total_jds,
        total_emails=total_emails,
        br001_truthfulness_rate=br001_rate,
        schema_validity_rate=schema_rate,
        email_accuracy_rate=email_rate,
        false_auto_update_rate=false_auto_rate,
        truthful_jds=truthful_jds,
        schema_checks_passed=schema_checks_passed,
        schema_checks_total=schema_checks_total,
        emails_accurate=emails_accurate,
        ambiguous_email_count=ambiguous_email_count,
        false_auto_updates=false_auto_updates,
        passed=passed,
        failures=all_failures,
    )


def run_evaluation_sync(
    provider: str = "fake",
    model: str | None = None,
    *,
    datasets_dir: Path | None = None,
) -> EvalReport:
    """Synchronous wrapper around `run_evaluation()`."""
    return asyncio.run(run_evaluation(provider=provider, model=model, datasets_dir=datasets_dir))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Jobgers AI quality evaluations against Tech PRD §17.1 thresholds.",
    )
    parser.add_argument(
        "--provider",
        choices=("fake", "gemini", "openai", "anthropic", "ollama"),
        default="fake",
        help="PORT-001 LLM provider to evaluate (default: fake).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional model override for the selected provider.",
    )
    parser.add_argument(
        "--fail-on-threshold",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Exit with non-zero code if §17.1 thresholds are not met (default: true).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `/evals/run_evals.py`."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    report = run_evaluation_sync(provider=args.provider, model=args.model)
    print(json.dumps(report.to_dict(), indent=2))
    if args.fail_on_threshold and not report.passed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
