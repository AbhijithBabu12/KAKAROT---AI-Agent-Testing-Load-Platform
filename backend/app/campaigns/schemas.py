from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.agents.schemas.target import Target


class TestAccountInput(BaseModel):
    """Direct test-account credentials submitted at campaign creation (stored securely, never echoed)."""

    role: str = Field(min_length=1, max_length=60)
    username: str | None = Field(default=None, max_length=200)
    password: str | None = Field(default=None, max_length=200)
    token: str | None = Field(default=None, max_length=2000)


class CampaignCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    target: Target
    test_accounts: list[TestAccountInput] = Field(default_factory=list)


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
