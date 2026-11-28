"""Application factory."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import commission
from app.core.config import Settings
from app.core.errors import ApiError, api_error_handler, request_validation_handler
from app.db.session import configure

STATIC_DIR = Path(__file__).resolve().parent / "static"

API_VERSION = "0.1.0"

DESCRIPTION = """
Commission rule-set configuration for the membership-space platform.

* a rule set is either group-wide (scope=group) or bound to one site (scope=site)
* each rule set owns a list of versions; only one version may be a draft or wait
  for approval at any moment
* rule rows can only be changed while their version is a draft; every other
  status answers 409
* a rule body is validated against app/schemas/commission-rule-item.schema.json
  and a failure returns the JSON field paths that failed
* authorisation comes from S2-IAM (stubbed here, see README)

Amounts are integer cents; rates are integer basis points (1 bp = 0.01%).
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    configure(settings)

    app = FastAPI(
        title="Membership Space Platform - Commission Rule Sets",
        version=API_VERSION,
        description=DESCRIPTION,
        docs_url=None,
        openapi_url="/openapi.json",
    )
    app.state.settings = settings
    app.include_router(commission.router)
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    # Swagger UI is served from app/static/swagger (vendored, see the NOTICE in
    # that directory) so the documentation page also renders on a host without
    # outbound internet access.
    @app.get("/docs", include_in_schema=False)
    def swagger_ui() -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url=app.openapi_url or "/openapi.json",
            title=app.title + " - API documentation",
            swagger_js_url="/static/swagger/swagger-ui-bundle.js",
            swagger_css_url="/static/swagger/swagger-ui.css",
            swagger_favicon_url="/static/favicon.svg",
        )

    @app.get("/healthz", tags=["ops"], summary="liveness probe")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": API_VERSION})

    return app


app = create_app()
