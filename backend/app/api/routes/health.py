
from fastapi import APIRouter

from app.core.config import settings

router = APIRouter()


@router.get("/health")
async def health_check():
    if (settings.SUPABASE_URL or "").strip() or (settings.SUPABASE_JWT_SECRET or "").strip():
        auth_mode = "supabase"
    elif (settings.APP_API_KEY or "").strip():
        auth_mode = "api_key"
    else:
        auth_mode = "open"

    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "auth_mode": auth_mode,
    }
