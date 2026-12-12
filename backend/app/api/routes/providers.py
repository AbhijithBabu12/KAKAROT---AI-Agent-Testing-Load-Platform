from fastapi import APIRouter, Depends

from app.api.dependencies import get_llm_gateway
from app.llm.gateway import LLMGateway

router = APIRouter()


@router.get("/health")
async def get_provider_health(
    gateway: LLMGateway = Depends(get_llm_gateway),
):
    return {
        "providers": await gateway.get_provider_health()
    }


@router.get("/metrics")
async def get_provider_metrics(
    gateway: LLMGateway = Depends(get_llm_gateway),
):
    return {
        "providers": await gateway.metrics.get_all_metrics()
    }


@router.get("/requests/metrics")
async def get_request_metrics(
    gateway: LLMGateway = Depends(get_llm_gateway),
):
    return await gateway.request_metrics.get_metrics()


@router.get("/observability")
async def get_observability(
    gateway: LLMGateway = Depends(get_llm_gateway),
):
    health = await gateway.get_provider_health()
    provider_metrics = await gateway.metrics.get_all_metrics()
    request_metrics = await gateway.request_metrics.get_metrics()

    return {
        "health": health,
        "provider_metrics": provider_metrics,
        "request_metrics": request_metrics,
    }
