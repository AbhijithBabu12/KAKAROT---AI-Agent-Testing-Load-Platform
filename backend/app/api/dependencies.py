from fastapi import HTTPException, Request

from app.llm.gateway import LLMGateway


def get_llm_gateway(request: Request) -> LLMGateway:
    """FastAPI dependency returning the initialized LLMGateway or raising 503."""
    gateway = getattr(request.app.state, "llm_gateway", None)
    if gateway is None:
        raise HTTPException(
            status_code=503,
            detail="LLM Gateway is not initialized",
        )
    return gateway
