"""Async Redis client factory."""

import redis.asyncio as aioredis

from app.config import Settings


def build_redis_client(settings: Settings) -> aioredis.Redis:
    """Create an async Redis client with decode_responses enabled."""
    return aioredis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=2.0,
    )
