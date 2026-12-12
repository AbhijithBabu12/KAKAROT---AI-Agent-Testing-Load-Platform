import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.exceptions import LLMStructuredOutputError

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(
    r"^\s*```(?:json)?\s*(.*?)\s*```\s*$",
    re.DOTALL | re.IGNORECASE,
)


def build_schema_instruction(schema: dict[str, Any]) -> str:
    """Build a concise system instruction enforcing JSON output for a schema."""
    schema_json = json.dumps(schema, separators=(",", ":"))
    return (
        "Respond ONLY with valid JSON that conforms to the following JSON Schema. "
        "Do not include markdown code fences, explanations, or extra text.\n"
        f"JSON Schema: {schema_json}"
    )


def extract_json_value(raw_text: str) -> Any:
    """Extract and decode the first valid JSON value from raw LLM output."""
    if not raw_text or not raw_text.strip():
        raise LLMStructuredOutputError("LLM returned empty response for structured output")

    text = raw_text.strip()
    fence_match = _CODE_FENCE_RE.match(text)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char in "{[":
            try:
                value, _ = decoder.raw_decode(text, idx=index)
                return value
            except json.JSONDecodeError:
                continue

    raise LLMStructuredOutputError(
        f"Could not extract valid JSON from LLM response: {text[:200]}"
    )


def validate_json_against_model(raw_text: str, model_cls: type[T]) -> T:
    """Parse raw LLM text into JSON and validate it against a Pydantic model."""
    parsed = extract_json_value(raw_text)
    try:
        return model_cls.model_validate(parsed)
    except ValidationError as exc:
        raise LLMStructuredOutputError(
            f"JSON output failed {model_cls.__name__} validation: {exc}"
        ) from exc
