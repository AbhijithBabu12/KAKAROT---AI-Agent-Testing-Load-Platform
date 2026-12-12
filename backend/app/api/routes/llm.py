from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_llm_gateway
from app.llm.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
    LLMStructuredOutputError,
)
from app.llm.gateway import LLMGateway
from app.schemas.llm import (
    LLMRequest,
    LLMResponse,
    StructuredLLMRequest,
    StructuredLLMResponse,
)

router = APIRouter()


def _map_gateway_error(exc: LLMProviderError) -> HTTPException:
    if isinstance(exc, LLMRateLimitError):
        return HTTPException(status_code=429, detail=exc.message)
    if isinstance(exc, LLMConfigurationError):
        return HTTPException(status_code=503, detail=exc.message)
    if isinstance(exc, (LLMAuthenticationError, LLMStructuredOutputError, LLMProviderError)):
        return HTTPException(status_code=502, detail=exc.message)
    return HTTPException(status_code=502, detail=str(exc))


@router.post("/generate", response_model=LLMResponse)
async def generate_text(
    payload: LLMRequest,
    gateway: LLMGateway = Depends(get_llm_gateway),
):
    try:
        return await gateway.generate(payload)
    except LLMProviderError as exc:
        raise _map_gateway_error(exc)


@router.post("/generate-structured", response_model=StructuredLLMResponse)
async def generate_structured(
    payload: StructuredLLMRequest,
    gateway: LLMGateway = Depends(get_llm_gateway),
):
    request = LLMRequest(
        messages=payload.messages,
        provider=payload.provider,
        model=payload.model,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
        response_format="json_object",
    )
    try:
        data, llm_response = await gateway.generate_structured_json(
            request=request,
            json_schema=payload.json_schema,
            max_repair_attempts=payload.max_repair_attempts,
        )
        return StructuredLLMResponse(data=data, llm=llm_response)
    except LLMProviderError as exc:
        raise _map_gateway_error(exc)
