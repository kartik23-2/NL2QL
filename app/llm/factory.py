"""Factory and fallback wrapper for hybrid free-cost LLM providers."""

import time
from typing import TypeVar

from pydantic import BaseModel

from app.config import Settings
from app.llm.base import LLMProvider, LLMProviderError
from app.llm.ollama_provider import LocalLLMProvider
from app.llm.openai_provider import OpenAICompatibleProvider
from app.observability.logging import get_logger

T = TypeVar("T", bound=BaseModel)
logger = get_logger(__name__)


class FallbackLLMProvider:
    """Tries primary LLM provider and falls back to secondary with cooldown."""

    def __init__(
        self,
        primary: LLMProvider,
        fallback: LLMProvider | None = None,
        cooldown_seconds: float = 60.0,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.cooldown_seconds = cooldown_seconds
        self._cooldown_until: float = 0.0

    async def structured_generate(
        self,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[T],
    ) -> T:
        """Generate structured output using primary provider or fallback."""
        now = time.monotonic()
        if self.fallback is not None and now < self._cooldown_until:
            return await self.fallback.structured_generate(
                system_prompt,
                user_prompt,
                output_schema,
            )

        try:
            return await self.primary.structured_generate(system_prompt, user_prompt, output_schema)
        except LLMProviderError as primary_exc:
            if self.fallback is None:
                raise
            self._cooldown_until = time.monotonic() + self.cooldown_seconds
            logger.warning(
                "llm_primary_failed_falling_back",
                error=str(primary_exc),
                fallback_type=type(self.fallback).__name__,
                cooldown_seconds=self.cooldown_seconds,
            )
            return await self.fallback.structured_generate(
                system_prompt,
                user_prompt,
                output_schema,
            )


def build_llm_provider(settings: Settings) -> LLMProvider:
    """Build hybrid free-cost LLM provider from runtime settings."""
    ollama_provider = LocalLLMProvider(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        timeout_seconds=max(settings.llm_timeout_seconds, 90.0),
    )

    if settings.llm_provider == "ollama" or not settings.llm_api_key.strip():
        return ollama_provider

    cloud_provider = OpenAICompatibleProvider(
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=0 if settings.ollama_enabled else 2,
    )
    fallback = ollama_provider if settings.ollama_enabled else None
    return FallbackLLMProvider(primary=cloud_provider, fallback=fallback)
