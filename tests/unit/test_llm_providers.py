"""Unit tests for hybrid free LLM providers and structured JSON parsing."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import BaseModel

from app.config import Settings
from app.llm.base import LLMOutputValidationError, LLMProviderError, parse_structured_output
from app.llm.factory import FallbackLLMProvider, build_llm_provider
from app.llm.ollama_provider import LocalLLMProvider
from app.llm.openai_provider import OpenAICompatibleProvider


class SampleDecision(BaseModel):
    """Minimal Pydantic schema for testing structured outputs."""

    intent: str
    confidence: float


def test_parse_structured_output_handles_code_fence() -> None:
    """Code-fenced JSON responses are extracted and validated."""
    raw = 'Here is the JSON:\n```json\n{"intent": "analytics", "confidence": 0.95}\n```'
    parsed = parse_structured_output(raw, SampleDecision)
    assert parsed.intent == "analytics"
    assert parsed.confidence == 0.95


def test_parse_structured_output_rejects_invalid_schema() -> None:
    """Missing required fields raise LLMOutputValidationError."""
    with pytest.raises(LLMOutputValidationError):
        parse_structured_output('{"intent": "analytics"}', SampleDecision)


async def test_openai_compatible_provider_parses_response() -> None:
    """OpenAICompatibleProvider returns validated Pydantic objects."""
    fake_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content='{"intent": "analytics", "confidence": 0.9}')
            )
        ]
    )
    mock_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=AsyncMock(return_value=fake_resp))
        )
    )
    provider = OpenAICompatibleProvider(
        api_key="test-key",
        model="llama-3.3-70b-versatile",
        base_url="https://api.groq.com/openai/v1",
        client=mock_client,  # type: ignore[arg-type]
    )
    result = await provider.structured_generate("sys", "user", SampleDecision)
    assert result == SampleDecision(intent="analytics", confidence=0.9)


async def test_ollama_provider_calls_api_chat_with_schema() -> None:
    """LocalLLMProvider sends JSON schema format and parses Ollama response."""
    captured: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={"message": {"content": '{"intent": "analytics", "confidence": 0.88}'}},
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = LocalLLMProvider(
            model="qwen2.5-coder:3b",
            base_url="http://localhost:11434/v1",
            client=client,
        )
        result = await provider.structured_generate("sys", "user", SampleDecision)

    assert result == SampleDecision(intent="analytics", confidence=0.88)
    assert captured["url"] == "http://localhost:11434/api/chat"
    assert isinstance(captured["body"], dict)
    assert "format" in captured["body"]


async def test_fallback_provider_switches_to_local_on_primary_error() -> None:
    """FallbackLLMProvider recovers using secondary and respects cooldown."""

    class BrokenPrimary:
        def __init__(self) -> None:
            self.calls = 0

        async def structured_generate(self, system_prompt, user_prompt, output_schema):
            self.calls += 1
            raise LLMProviderError("rate limit 429")

    class HealthyFallback:
        async def structured_generate(self, system_prompt, user_prompt, output_schema):
            return output_schema.model_validate({"intent": "analytics", "confidence": 0.8})

    primary = BrokenPrimary()
    wrapper = FallbackLLMProvider(
        primary=primary,
        fallback=HealthyFallback(),
        cooldown_seconds=30.0,
    )
    r1 = await wrapper.structured_generate("sys", "user", SampleDecision)
    r2 = await wrapper.structured_generate("sys", "user", SampleDecision)
    assert r1.intent == "analytics"
    assert r2.intent == "analytics"
    assert primary.calls == 1


def test_build_llm_provider_defaults_to_ollama_without_api_key() -> None:
    """Without an API key, build_llm_provider selects local Ollama directly."""
    provider = build_llm_provider(Settings(llm_api_key=""))
    assert isinstance(provider, LocalLLMProvider)

    hybrid = build_llm_provider(Settings(llm_api_key="gsk_demo", ollama_enabled=True))
    assert isinstance(hybrid, FallbackLLMProvider)
