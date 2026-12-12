from typing import Any, Literal
from pydantic import BaseModel, Field


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMRequest(BaseModel):
    messages: list[LLMMessage]

    provider: str | None = None
    model: str | None = None

    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=1024, gt=0, le=8192)
    response_format: Literal["text", "json_object"] = "text"


class LLMResponse(BaseModel):
    provider: str
    model: str
    content: str

    # Token usage
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None

    # Performance metrics
    latency_ms: float | None = None
    retry_count: int = 0
    fallback_used: bool = False


class StructuredLLMRequest(BaseModel):
    messages: list[LLMMessage]
    json_schema: dict[str, Any]

    provider: str | None = None
    model: str | None = None

    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=2048, gt=0, le=8192)
    max_repair_attempts: int = Field(default=1, ge=0, le=3)


class StructuredLLMResponse(BaseModel):
    data: dict[str, Any] | list[Any]
    llm: LLMResponse
