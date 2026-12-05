"""User/session-isolated conversational memory backed by Redis."""

import json
from typing import Any

import redis.asyncio as aioredis

from app.observability.logging import get_logger

logger = get_logger(__name__)


def session_messages_key(user_id: str, session_id: str) -> str:
    """Build an isolated Redis key for user session turns."""
    return f"ai2bi:user:{user_id}:session:{session_id}:messages"


def session_summary_key(user_id: str, session_id: str) -> str:
    """Build an isolated Redis key for user session summary."""
    return f"ai2bi:user:{user_id}:session:{session_id}:summary"


class RedisSessionStore:
    """Persists semantic conversation turns in Redis with TTL and key isolation."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        ttl_seconds: int = 86400,
        max_turns: int = 20,
    ) -> None:
        self.redis = redis_client
        self.ttl_seconds = ttl_seconds
        self.max_turns = max_turns

    async def get_context(self, user_id: str, session_id: str) -> list[dict[str, Any]]:
        """Load recent semantic turns for (user_id, session_id)."""
        key = session_messages_key(user_id, session_id)
        try:
            raw = await self.redis.get(key)
            if not raw:
                return []
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except Exception as exc:
            logger.warning("redis_session_read_failed", key=key, error=str(exc))
            return []

    async def append_turn(
        self,
        user_id: str,
        session_id: str,
        turn: dict[str, Any],
    ) -> None:
        """Append a semantic turn and refresh session TTL."""
        key = session_messages_key(user_id, session_id)
        try:
            turns = await self.get_context(user_id, session_id)
            turns.append(turn)
            trimmed = turns[-self.max_turns :]
            await self.redis.set(key, json.dumps(trimmed), ex=self.ttl_seconds)
        except Exception as exc:
            logger.warning("redis_session_write_failed", key=key, error=str(exc))

    async def clear_session(self, user_id: str, session_id: str) -> None:
        """Delete session messages and summary keys."""
        try:
            await self.redis.delete(
                session_messages_key(user_id, session_id),
                session_summary_key(user_id, session_id),
            )
        except Exception as exc:
            logger.warning("redis_session_delete_failed", session_id=session_id, error=str(exc))


class InMemorySessionStore:
    """In-memory session store for tests and Redis-free local usage."""

    def __init__(self, max_turns: int = 20) -> None:
        self.max_turns = max_turns
        self._store: dict[str, list[dict[str, Any]]] = {}

    async def get_context(self, user_id: str, session_id: str) -> list[dict[str, Any]]:
        key = session_messages_key(user_id, session_id)
        return list(self._store.get(key, []))

    async def append_turn(
        self,
        user_id: str,
        session_id: str,
        turn: dict[str, Any],
    ) -> None:
        key = session_messages_key(user_id, session_id)
        turns = self._store.setdefault(key, [])
        turns.append(turn)
        self._store[key] = turns[-self.max_turns :]

    async def clear_session(self, user_id: str, session_id: str) -> None:
        self._store.pop(session_messages_key(user_id, session_id), None)
        self._store.pop(session_summary_key(user_id, session_id), None)
