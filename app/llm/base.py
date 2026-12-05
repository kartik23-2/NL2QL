"""Protocol and structured-output parsing helpers for LLM providers."""

import json
import re
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


class LLMProviderError(RuntimeError):
    """Raised when an LLM backend fails to generate a response."""


class LLMOutputValidationError(LLMProviderError):
    """Raised when model output cannot be parsed into the target Pydantic schema."""


class LLMProvider(Protocol):
    """Provider-agnostic interface for structured LLM generation."""

    async def structured_generate(
        self,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[T],
    ) -> T:
        """Generate a validated Pydantic model instance from prompts."""
        ...


def build_schema_system_prompt(system_prompt: str, output_schema: type[BaseModel]) -> str:
    """Append compact JSON schema instructions for free/local models."""
    schema_json = json.dumps(output_schema.model_json_schema(), separators=(",", ":"))
    return (
        f"{system_prompt.strip()}\n\n"
        "Respond ONLY with a valid JSON object matching this JSON Schema:\n"
        f"{schema_json}"
    )


def parse_structured_output[T: BaseModel](raw_text: str, output_schema: type[T]) -> T:
    """Extract JSON from raw or code-fenced LLM output and validate via Pydantic."""
    text = raw_text.strip()
    fence_match = _CODE_FENCE_RE.search(text)
    if fence_match:
        text = fence_match.group(1).strip()
    elif not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]

    try:
        return output_schema.model_validate_json(text)
    except ValidationError as exc:
        raise LLMOutputValidationError(
            f"Output failed schema validation for {output_schema.__name__}: {exc}"
        ) from exc
