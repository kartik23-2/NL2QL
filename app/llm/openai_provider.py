"""OpenAI-compatible provider supporting Groq, Gemini, OpenRouter, and OpenAI."""

from openai import AsyncOpenAI
from pydantic import BaseModel
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.llm.base import (
    LLMOutputValidationError,
    LLMProviderError,
    build_schema_system_prompt,
    parse_structured_output,
)


class OpenAICompatibleProvider:
    """Structured output provider using any OpenAI-compatible Chat Completions endpoint."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 0,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self.model = model
        self.client = client or AsyncOpenAI(
            api_key=api_key or "not-needed",
            base_url=base_url,
            timeout=timeout_seconds,
            max_retries=max_retries,
        )

    async def structured_generate[T: BaseModel](
        self,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[T],
    ) -> T:
        """Generate structured JSON via OpenAI-compatible chat completions."""
        enriched_system = build_schema_system_prompt(system_prompt, output_schema)
        async for attempt in AsyncRetrying(
            retry=retry_if_exception_type(LLMOutputValidationError),
            stop=stop_after_attempt(2),
            wait=wait_exponential(min=0.2, max=1.0),
            reraise=True,
        ):
            with attempt:
                try:
                    response = await self.client.chat.completions.create(
                        model=self.model,
                        temperature=0.0,
                        response_format={"type": "json_object"},
                        messages=[
                            {"role": "system", "content": enriched_system},
                            {"role": "user", "content": user_prompt},
                        ],
                    )
                except Exception as exc:
                    raise LLMProviderError(f"OpenAI-compatible request failed: {exc}") from exc

                content = response.choices[0].message.content or ""
                return parse_structured_output(content, output_schema)
        raise LLMProviderError("OpenAI-compatible request exhausted retries")
