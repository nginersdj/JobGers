"""Local security middleware: X-Jobgers-Session, X-Correlation-ID, and localhost CORS."""

from __future__ import annotations

import hmac
import uuid
from collections.abc import Iterable, Sequence

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp

from jobgers_shared.errors import ProblemDetails

EXEMPT_PATHS: frozenset[str] = frozenset({"/healthz", "/readyz"})


class JobgersSecurityMiddleware(BaseHTTPMiddleware):
    """Validate `X-Jobgers-Session` and propagate `X-Correlation-ID`."""

    def __init__(
        self,
        app: ASGIApp,
        session_secret: str,
        exempt_paths: Iterable[str] | None = None,
    ) -> None:
        super().__init__(app)
        self._session_secret = session_secret
        self._exempt_paths: frozenset[str] = (
            frozenset(exempt_paths) if exempt_paths is not None else EXEMPT_PATHS
        )

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        request.state.correlation_id = correlation_id
        structlog.contextvars.bind_contextvars(correlation_id=correlation_id)

        try:
            if request.method != "OPTIONS" and request.url.path not in self._exempt_paths:
                provided = request.headers.get("X-Jobgers-Session")
                if (
                    not provided
                    or not self._session_secret
                    or not hmac.compare_digest(provided, self._session_secret)
                ):
                    problem = ProblemDetails(
                        type="urn:jobgers:error:FORBIDDEN_SESSION",
                        title="Forbidden",
                        status=403,
                        detail="Missing or invalid X-Jobgers-Session header.",
                        error_code="FORBIDDEN_SESSION",
                        correlation_id=correlation_id,
                    )
                    return JSONResponse(
                        status_code=403,
                        content=problem.model_dump(mode="json"),
                        media_type="application/problem+json",
                        headers={"X-Correlation-ID": correlation_id},
                    )

            response = await call_next(request)
            response.headers["X-Correlation-ID"] = correlation_id
            return response
        finally:
            structlog.contextvars.unbind_contextvars("correlation_id")


def configure_cors(
    app: FastAPI,
    allowed_origins: Sequence[str] = ("http://127.0.0.1:3000",),
) -> None:
    """Attach strict localhost CORS policy to the FastAPI application."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-Jobgers-Session",
            "X-Correlation-ID",
            "Idempotency-Key",
        ],
        expose_headers=["X-Correlation-ID"],
    )


def install_security_middleware(
    app: FastAPI,
    session_secret: str,
    allowed_origins: Sequence[str] = ("http://127.0.0.1:3000",),
) -> None:
    """Install session, correlation ID, and CORS middleware in proper outer-to-inner order."""
    app.add_middleware(JobgersSecurityMiddleware, session_secret=session_secret)
    configure_cors(app, allowed_origins=allowed_origins)
