"""Health and readiness API endpoints."""

from collections.abc import Awaitable, Callable

import httpx
import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.api.schemas import DependencyStatus, HealthResponse, ReadinessResponse
from app.config import Settings, get_settings

router = APIRouter(tags=["health"])


def get_app_settings(request: Request) -> Settings:
    """Resolve settings stored on app.state with cached fallback."""
    state_settings = getattr(request.app.state, "settings", None)
    if isinstance(state_settings, Settings):
        return state_settings
    return get_settings()


async def check_postgres(settings: Settings) -> DependencyStatus:
    """Verify PostgreSQL connectivity using the analytics role URL."""
    engine = create_async_engine(settings.analytics_database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return DependencyStatus(ok=True, detail="reachable")
    except Exception as exc:
        return DependencyStatus(ok=False, detail=str(exc))
    finally:
        await engine.dispose()


async def check_redis(settings: Settings) -> DependencyStatus:
    """Verify Redis connectivity with PING."""
    client = aioredis.from_url(settings.redis_url, socket_connect_timeout=2.0)
    try:
        pong = await client.ping()
        return DependencyStatus(ok=bool(pong), detail="pong" if pong else "no pong")
    except Exception as exc:
        return DependencyStatus(ok=False, detail=str(exc))
    finally:
        await client.aclose()


async def check_chroma(settings: Settings) -> DependencyStatus:
    """Verify ChromaDB availability in HTTP or persistent mode."""
    if settings.chroma_mode == "persistent":
        return DependencyStatus(ok=True, detail=f"persistent:{settings.chroma_persist_dir}")

    heartbeat_url = f"http://{settings.chroma_host}:{settings.chroma_port}/api/v2/heartbeat"
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(heartbeat_url)
            resp.raise_for_status()
        return DependencyStatus(ok=True, detail="reachable")
    except Exception as exc:
        return DependencyStatus(ok=False, detail=str(exc))


ProbeFn = Callable[[Settings], Awaitable[DependencyStatus]]


@router.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    """Return fast process liveness status."""
    return HealthResponse(status="ok", environment=settings.app_env)


@router.get("/ready", response_model=ReadinessResponse)
async def ready(
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> ReadinessResponse:
    """Check readiness across PostgreSQL, Redis, and ChromaDB."""
    probes: dict[str, ProbeFn] = {
        "postgres": check_postgres,
        "redis": check_redis,
        "chroma": check_chroma,
    }
    results = {name: await probe(settings) for name, probe in probes.items()}
    all_ok = all(item.ok for item in results.values())
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if all_ok else "degraded",
        dependencies=results,
    )
