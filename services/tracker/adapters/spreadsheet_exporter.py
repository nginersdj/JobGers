"""Spreadsheet exporter adapter for `.xlsx` (openpyxl 3.1.5) and `.csv` (stdlib)."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from datetime import UTC, datetime

from jobgers_shared.errors import DomainError
from openpyxl import Workbook  # type: ignore[import-untyped]

from services.tracker.domain.entities import TrackedApplication

_EXPORT_HEADERS: tuple[str, ...] = (
    "id",
    "company",
    "role_title",
    "status",
    "applied_at",
    "last_status_change_at",
    "job_url",
    "application_pack_id",
    "job_listing_id",
    "notes",
)


def _format_iso_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _row_values(app: TrackedApplication) -> list[str]:
    return [
        app.id,
        app.company,
        app.role_title,
        app.status,
        _format_iso_utc(app.applied_at),
        _format_iso_utc(app.last_status_change_at),
        app.job_url or "",
        app.application_pack_id or "",
        app.job_listing_id or "",
        app.notes or "",
    ]


class OpenPyxlSpreadsheetExporter:
    """Implements `SpreadsheetExporter` using `openpyxl 3.1.5` for `.xlsx` and stdlib `csv`."""

    def export(self, applications: Sequence[TrackedApplication], fmt: str) -> bytes:
        """Serialize `applications` into `.xlsx` or `.csv` bytes."""
        normalized = fmt.strip().lower()
        if normalized == "xlsx":
            return self._export_xlsx(applications)
        if normalized == "csv":
            return self._export_csv(applications)
        raise DomainError(
            "UNSUPPORTED_FORMAT",
            f"Unsupported export format '{fmt}'; expected 'xlsx' or 'csv'.",
            status_code=400,
        )

    def _export_xlsx(self, applications: Sequence[TrackedApplication]) -> bytes:
        workbook = Workbook()
        sheet = workbook.active
        if sheet is None:
            sheet = workbook.create_sheet(title="Applications")
        else:
            sheet.title = "Applications"

        sheet.append(list(_EXPORT_HEADERS))
        for app in applications:
            sheet.append(_row_values(app))

        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    def _export_csv(self, applications: Sequence[TrackedApplication]) -> bytes:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(_EXPORT_HEADERS)
        for app in applications:
            writer.writerow(_row_values(app))
        return buffer.getvalue().encode("utf-8")
