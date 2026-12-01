from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1.auth import router as auth_router
from app.api.v1.companies import router as companies_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.dedup import router as dedup_router
from app.api.v1.exports import router as exports_router
from app.api.v1.imports import router as imports_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.settings import router as settings_router
from app.api.v1.webhooks import router as webhooks_router
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging
from app.db.seed import seed_defaults
from app.db.session import get_engine, get_session_factory

setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    try:
        session_factory = get_session_factory()
        with session_factory() as db:
            db.execute(text("SELECT 1"))
            seed_defaults(db)
        logger.info("LeadForge API started in %s mode", settings.app_env)
    except Exception as exc:
        logger.warning("Startup DB seed skipped or failed: %s", exc)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="LeadForge B2B lead import, normalization, enrichment, and intelligence API",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            db_status = "ok"
        except Exception:
            db_status = "error"
        return {"status": "ok" if db_status == "ok" else "degraded", "database": db_status}

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(dashboard_router, prefix="/api/v1")
    app.include_router(imports_router, prefix="/api/v1")
    app.include_router(companies_router, prefix="/api/v1")
    app.include_router(dedup_router, prefix="/api/v1")
    app.include_router(jobs_router, prefix="/api/v1")
    app.include_router(exports_router, prefix="/api/v1")
    app.include_router(settings_router, prefix="/api/v1")
    app.include_router(webhooks_router, prefix="/api/v1")
    return app


app = create_app()
