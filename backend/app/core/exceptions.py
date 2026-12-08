import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

_STATUS_TO_CODE: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "BAD_REQUEST",
    status.HTTP_401_UNAUTHORIZED: "UNAUTHENTICATED",
    status.HTTP_403_FORBIDDEN: "FORBIDDEN",
    status.HTTP_404_NOT_FOUND: "NOT_FOUND",
    status.HTTP_409_CONFLICT: "CONFLICT",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "VALIDATION_ERROR",
    status.HTTP_429_TOO_MANY_REQUESTS: "RATE_LIMITED",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "INTERNAL_ERROR",
    status.HTTP_503_SERVICE_UNAVAILABLE: "MODEL_UNAVAILABLE",
}


class AppError(Exception):
    """Base application error serialized to the API_CONTRACT.md §1.2 error envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


class BadRequestError(AppError):
    def __init__(self, message: str = "Malformed request.") -> None:
        super().__init__(status.HTTP_400_BAD_REQUEST, "BAD_REQUEST", message)


class UnauthenticatedError(AppError):
    def __init__(self, message: str = "Authentication required.") -> None:
        super().__init__(status.HTTP_401_UNAUTHORIZED, "UNAUTHENTICATED", message)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Insufficient permissions.") -> None:
        super().__init__(status.HTTP_403_FORBIDDEN, "FORBIDDEN", message)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__(status.HTTP_404_NOT_FOUND, "NOT_FOUND", message)


class ConflictError(AppError):
    def __init__(self, message: str = "Request conflicts with current resource state.") -> None:
        super().__init__(status.HTTP_409_CONFLICT, "CONFLICT", message)


class RateLimitedError(AppError):
    def __init__(self, message: str = "Daily rate limit exceeded.") -> None:
        super().__init__(status.HTTP_429_TOO_MANY_REQUESTS, "RATE_LIMITED", message)


class ModelUnavailableError(AppError):
    def __init__(self, message: str = "ML model is currently unavailable.") -> None:
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE, "MODEL_UNAVAILABLE", message)


class InternalServerError(AppError):
    def __init__(self, message: str = "An unexpected internal error occurred.") -> None:
        super().__init__(status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", message)


def build_error_payload(
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Construct the standard error envelope; omit details unless VALIDATION_ERROR."""
    error_body: dict[str, Any] = {
        "code": code,
        "message": message,
    }
    if code == "VALIDATION_ERROR" and details is not None:
        error_body["details"] = details
    return {"error": error_body}


def _format_field_loc(loc: tuple[Any, ...]) -> str:
    parts = [str(part) for part in loc if part not in ("body", "query", "path", "header")]
    return ".".join(parts) if parts else "request"


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers matching API_CONTRACT.md §1.2."""

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        # Malformed JSON request bodies map to 400 BAD_REQUEST per API_CONTRACT.md §1.2.
        if any(err.get("type") == "json_invalid" for err in errors):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=build_error_payload("BAD_REQUEST", "Malformed JSON request body."),
            )

        # Query/path parameter failures map to 400 BAD_REQUEST per API_CONTRACT.md §1.2 & §3.6.
        is_query_only = bool(errors) and all(
            len(err.get("loc", ())) > 0 and err["loc"][0] in ("query", "path")
            for err in errors
        )
        if is_query_only:
            first = errors[0]
            field = _format_field_loc(tuple(first.get("loc", ())))
            msg = first.get("msg", "Invalid query parameter.")
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content=build_error_payload("BAD_REQUEST", f"Invalid parameter '{field}': {msg}"),
            )

        details = [
            {
                "field": _format_field_loc(tuple(err.get("loc", ()))),
                "message": str(err.get("msg", "Invalid value.")),
            }
            for err in errors
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=build_error_payload(
                "VALIDATION_ERROR",
                "Request validation failed.",
                details=details,
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = _STATUS_TO_CODE.get(exc.status_code, "BAD_REQUEST" if exc.status_code < 500 else "INTERNAL_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(code, message),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=build_error_payload(
                "INTERNAL_ERROR",
                "An unexpected internal error occurred.",
            ),
        )
