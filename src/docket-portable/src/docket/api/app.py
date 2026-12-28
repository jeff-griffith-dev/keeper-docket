"""FastAPI application factory for Docket — Portable Stack."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import FastAPI

from docket.api import minutes, resources, series, users
from docket.config import Settings, load_settings
from docket.db import create_docket_engine, init_and_seed
from docket.exceptions import register_exception_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings if settings is not None else load_settings()
    engine = create_docket_engine(cfg.database_url)
    session_factory = init_and_seed(engine, cfg)

    app = FastAPI(
        title="Docket API (Portable Stack)",
        version="0.1.0",
        description="Structured meeting commitment store — Python / FastAPI / SQLAlchemy 2.0 implementation of docs/01-spec/docket-openapi.yaml.",
    )
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory

    register_exception_handlers(app)

    app.include_router(users.router)
    app.include_router(series.router)
    app.include_router(minutes.router)
    app.include_router(resources.router)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {
            "status": "healthy",
            "service": "docket-portable",
            "stack": "portable",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return app
