"""Error envelope shared by every endpoint.

All failures return the same shape so that callers (and the acceptance tests)
can look up a JSON field path without guessing::

    {
      "error": {"code": "...", "message": "...", "details": [...], "context": {...}},
      "field_paths": ["$.tiers[0].rate_bp"]
    }
"""
from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(Exception):
    """Application level error carrying a stable machine code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: list[dict[str, Any]] | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        self.context = context or {}

    def body(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }
        if self.context:
            payload["error"]["context"] = self.context
        paths = [d["path"] for d in self.details if isinstance(d.get("path"), str)]
        if paths:
            payload["field_paths"] = paths
        return payload


def validation_error(
    message: str,
    details: list[dict[str, Any]],
    *,
    code: str = "RULE_ITEM_VALIDATION_FAILED",
) -> ApiError:
    return ApiError(422, code, message, details=details)


def conflict(
    code: str,
    message: str,
    *,
    context: dict[str, Any] | None = None,
    details: list[dict[str, Any]] | None = None,
) -> ApiError:
    return ApiError(409, code, message, details=details, context=context)


def not_found(code: str, message: str) -> ApiError:
    return ApiError(404, code, message)


def forbidden(code: str, message: str, *, context: dict[str, Any] | None = None) -> ApiError:
    return ApiError(403, code, message, context=context)


def unauthorized(message: str = "missing or unknown credentials") -> ApiError:
    return ApiError(401, "IAM_UNAUTHENTICATED", message)


def json_pointer_to_path(loc: tuple[Any, ...]) -> str:
    """Turn a pydantic/FastAPI loc tuple into a JSONPath-like field path."""
    parts = [p for p in loc if p not in ("body", "query", "path", "header")]
    out = "$"
    for part in parts:
        if isinstance(part, int):
            out += f"[{part}]"
        elif isinstance(part, str) and part.isidentifier():
            out += f".{part}"
        else:
            out += f"[{part!r}]"
    return out


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=jsonable_encoder(exc.body()))


async def request_validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = []
    for err in exc.errors():
        details.append(
            {
                "path": json_pointer_to_path(tuple(err.get("loc", ()))),
                "message": err.get("msg", "invalid value"),
                "kind": "request_schema",
            }
        )
    details.sort(key=lambda d: d["path"])
    payload = {
        "error": {
            "code": "REQUEST_VALIDATION_FAILED",
            "message": "request body or query parameters failed validation",
            "details": details,
        },
        "field_paths": [d["path"] for d in details],
    }
    return JSONResponse(status_code=422, content=jsonable_encoder(payload))
