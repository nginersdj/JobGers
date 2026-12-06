"""Domain error hierarchy and RFC 7807 ProblemDetails FastAPI handlers."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from jobgers_shared.logging import get_logger

_logger = get_logger("jobgers_shared.errors")


class DomainError(Exception):
    """Typed domain/application error mapped centrally to RFC 7807 ProblemDetails."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class ProblemDetails(BaseModel):
    """RFC 7807 problem+json response schema."""

    type: str
    title: str
    status: int
    detail: str
    error_code: str
    correlation_id: str | None = None
    details: dict[str, Any] | None = None


def _http_title(status_code: int, fallback: str) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return fallback


def domain_error_to_problem(
    exc: DomainError,
    correlation_id: str | None = None,
) -> ProblemDetails:
    """Convert a `DomainError` into an RFC 7807 `ProblemDetails` model."""
    return ProblemDetails(
        type=f"urn:jobgers:error:{exc.code}",
        title=_http_title(exc.status_code, exc.code),
        status=exc.status_code,
        detail=exc.message,
        error_code=exc.code,
        correlation_id=correlation_id,
        details=exc.details,
    )


def _extract_correlation_id(request: Request) -> str | None:
    state_cid = getattr(request.state, "correlation_id", None)
    if isinstance(state_cid, str) and state_cid:
        return state_cid
    header_cid = request.headers.get("X-Correlation-ID")
    return header_cid if header_cid else None


def _problem_response(problem: ProblemDetails) -> JSONResponse:
    return JSONResponse(
        status_code=problem.status,
        content=problem.model_dump(mode="json"),
        media_type="application/problem+json",
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register DomainError, validation, and fallback 500 RFC 7807 handlers."""

    async def handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, DomainError)
        cid = _extract_correlation_id(request)
        return _problem_response(domain_error_to_problem(exc, correlation_id=cid))

    async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RequestValidationError)
        cid = _extract_correlation_id(request)
        encoded_errors = jsonable_encoder(
            exc.errors(),
            custom_encoder={BaseException: str},
        )
        problem = ProblemDetails(
            type="urn:jobgers:error:VALIDATION_ERROR",
            title="Unprocessable Entity",
            status=422,
            detail="Request validation failed.",
            error_code="VALIDATION_ERROR",
            correlation_id=cid,
            details={"errors": encoded_errors},
        )
        return _problem_response(problem)

    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        cid = _extract_correlation_id(request)
        _logger.error(
            "unhandled_exception",
            exc_type=type(exc).__name__,
            path=request.url.path,
            correlation_id=cid,
        )
        problem = ProblemDetails(
            type="urn:jobgers:error:INTERNAL_ERROR",
            title="Internal Server Error",
            status=500,
            detail="An unexpected internal error occurred.",
            error_code="INTERNAL_ERROR",
            correlation_id=cid,
            details=None,
        )
        return _problem_response(problem)

    app.add_exception_handler(DomainError, handle_domain_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
