
from fastapi import APIRouter

from app.core.config import settings

router = APIRouter()


@router.get("/health")
async def health_check():

    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "environment": settings.APP_ENV
    }
