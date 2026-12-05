"""FastAPI application entrypoint for AI2BI."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_health import router as health_router
from app.config import Settings, get_settings
from app.observability.logging import configure_logging, get_logger


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize structured logging and startup lifecycle hooks."""
    settings: Settings = app.state.settings
    configure_logging(settings.log_level)
    logger = get_logger(__name__)
    logger.info("ai2bi_startup", app_env=settings.app_env, llm_provider=settings.llm_provider)
    yield
    logger.info("ai2bi_shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_settings = settings or get_settings()
    app = FastAPI(
        title="AI2BI Conversational BI Engine",
        version="0.1.0",
        description=(
            "Safe NL2SQL analytics API with KPI RAG, SQLGlot AST validation, and Redis memory."
        ),
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    return app


app = create_app()
