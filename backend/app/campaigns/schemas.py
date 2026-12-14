from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.agents.schemas.target import Target


class CampaignCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    target: Target


class CampaignResponse(BaseModel):
    id: str
    name: str
    target: dict[str, Any]
    status: str
    current_stage: str
    retry_count: int = 0
    created_at: datetime | str
    updated_at: datetime | str
    error: str | None = None


class CampaignApprovalRequest(BaseModel):
    approved: bool
    feedback: str | None = None
