"""Safe read-only query recall cache keyed by normalized question and user."""

import hashlib
import json
from typing import Any

import redis.asyncio as aioredis

from app.observability.logging import get_logger

logger = get_logger(__name__)


def build_query_hash(
    user_id: str,
    normalized_question: str,
    kpis: list[str] | None = None,
    schema_version: str = "retailpulse-v1",
) -> str:
    """Compute a deterministic hash for safe read-only query caching."""
    payload = {
        "user": user_id,
        "question": " ".join(normalized_question.lower().split()),
        "kpis": sorted(kpis or []),
        "schema_version": schema_version,
    }
    encoded = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def query_cache_key(user_id: str, query_hash: str) -> str:
    """Build Redis key for cached query results."""
    return f"ai2bi:user:{user_id}:query:{query_hash}"


class RedisQueryCache:
    """Caches safe read-only BI responses in Redis with TTL."""

    def __init__(self, redis_client: aioredis.Redis, ttl_seconds: int = 900) -> None:
        self.redis = redis_client
        self.ttl_seconds = ttl_seconds

    async def get(self, user_id: str, normalized_question: str) -> dict[str, Any] | None:
        """Retrieve a cached completed BI response if available."""
        q_hash = build_query_hash(user_id, normalized_question)
        key = query_cache_key(user_id, q_hash)
        try:
            raw = await self.redis.get(key)
            if not raw:
                return None
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except Exception as exc:
            logger.warning("redis_cache_read_failed", key=key, error=str(exc))
            return None

    async def set(
        self,
        user_id: str,
        normalized_question: str,
        payload: dict[str, Any],
    ) -> None:
        """Store a completed read-only BI response with TTL."""
        q_hash = build_query_hash(user_id, normalized_question)
        key = query_cache_key(user_id, q_hash)
        try:
            await self.redis.set(key, json.dumps(payload), ex=self.ttl_seconds)
        except Exception as exc:
            logger.warning("redis_cache_write_failed", key=key, error=str(exc))
