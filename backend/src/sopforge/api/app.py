"""Run with `sopforge serve` or `uvicorn sopforge.api.app:create_app --factory`."""

from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from sopforge import __version__
from sopforge.config import Settings
from sopforge.domain.errors import (
    BudgetExceededError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
    StepExecutionError,
    TemplateRenderError,
    WorkflowValidationError,
)
from sopforge.executors import LLMProvider

from .deps import Services, service_lifespan
from .routes import analytics, approvals, blueprints, runs
from .schemas import HealthResponse


def _error_handler(status: int):
    async def handle(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=status)

    return handle


def _mount_frontend(app: FastAPI, root: Path) -> None:
    root = root.resolve()

    def safe_path(path: str) -> Path:
        if any(char in path for char in ("\\", ":", "\x00")) or ".." in path.split("/"):
            raise HTTPException(404)
        try:
            target = (root / path).resolve()
        except (ValueError, OSError, RuntimeError) as exc:
            raise HTTPException(404) from exc
        if not target.is_relative_to(root):
            raise HTTPException(404)
        return target

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path.partition("/")[0] == "api" or path.startswith("/"):
            raise HTTPException(404)
        target = safe_path(path)
        if not target.is_file():
            target = safe_path("index.html")
        if not target.is_file():
            raise HTTPException(404)
        return FileResponse(target, headers={"X-Content-Type-Options": "nosniff"})


def create_app(
    settings: Settings | None = None,
    *,
    llm_provider: LLMProvider | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
    static_dir: str | Path | None = None,
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(
        title="SOPForge",
        version=__version__,
        lifespan=service_lifespan(settings, llm_provider, http_transport),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE", "HEAD"],
        allow_headers=["Content-Type"],
        expose_headers=["Content-Disposition"],
    )
    for error, status in {
        ResourceNotFoundError: 404,
        WorkflowValidationError: 422,  # Also covers CycleDetectedError.
        TemplateRenderError: 422,
        InvalidStateTransitionError: 409,
        BudgetExceededError: 402,
        StepExecutionError: 400,
    }.items():
        app.add_exception_handler(error, _error_handler(status))

    @app.get("/api/health", tags=["health"])
    def health(services: Services) -> HealthResponse:
        with services.storage.db.lock:
            counts = services.storage.db.connection.execute(
                """SELECT (SELECT COUNT(*) FROM workflows) AS workflows,
                          (SELECT COUNT(*) FROM approval_tickets
                           WHERE status = 'pending') AS pending"""
            ).fetchone()
        return HealthResponse(
            version=__version__,
            llm_provider=services.settings.llm_provider,
            workflow_count=counts["workflows"],
            pending_approvals=counts["pending"],
        )

    for module in (blueprints, runs, approvals, analytics):
        app.include_router(module.router, prefix="/api")
    if static_dir is not None and Path(static_dir).is_dir():
        _mount_frontend(app, Path(static_dir))
    return app
