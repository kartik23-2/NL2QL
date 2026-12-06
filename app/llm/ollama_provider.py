"""Local Ollama provider for $0 offline structured generation."""

import httpx
from pydantic import BaseModel
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.llm.base import (
    LLMOutputValidationError,
    LLMProviderError,
    build_schema_system_prompt,
    parse_structured_output,
)


def _normalize_ollama_root(base_url: str) -> str:
    """Convert an OpenAI-style /v1 URL to Ollama's native root URL."""
    cleaned = base_url.rstrip("/")
    if cleaned.endswith("/v1"):
        return cleaned[:-3]
    return cleaned


class LocalLLMProvider:
    """Structured output provider backed by local Ollama (/api/chat)."""

    def __init__(
        self,
        model: str = "qwen2.5-coder:3b",
        base_url: str = "http://localhost:11434",
        timeout_seconds: float = 45.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self.root_url = _normalize_ollama_root(base_url)
        self.timeout_seconds = timeout_seconds
        self._external_client = client

    async def structured_generate[T: BaseModel](
        self,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[T],
    ) -> T:
        """Call Ollama native /api/chat with JSON schema format enforcement."""
        enriched_system = build_schema_system_prompt(system_prompt, output_schema)
        payload = {
            "model": self.model,
            "stream": False,
            "keep_alive": "10m",
            "format": output_schema.model_json_schema(),
            "options": {
                "temperature": 0,
                "num_ctx": 4096,
                "num_predict": 800,
                "repeat_penalty": 1.15,
            },
            "messages": [
                {"role": "system", "content": enriched_system},
                {"role": "user", "content": user_prompt},
            ],
        }
        async for attempt in AsyncRetrying(
            retry=retry_if_exception_type(LLMOutputValidationError),
            stop=stop_after_attempt(2),
            wait=wait_exponential(min=0.2, max=1.0),
            reraise=True,
        ):
            with attempt:
                try:
                    if self._external_client is not None:
                        response = await self._external_client.post(
                            f"{self.root_url}/api/chat",
                            json=payload,
                        )
                    else:
                        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                            response = await client.post(
                                f"{self.root_url}/api/chat",
                                json=payload,
                            )
                    response.raise_for_status()
                    data = response.json()
                except Exception as exc:
                    raise LLMProviderError(
                        f"Ollama request failed ({type(exc).__name__}): {exc}"
                    ) from exc

                content = str(data.get("message", {}).get("content", ""))
                return parse_structured_output(content, output_schema)
        raise LLMProviderError("Ollama request exhausted retries")
