from fastapi import APIRouter, Depends, HTTPException, Request

from app.campaigns.schemas import (
    CampaignCreate,
    CampaignApprovalRequest,
)
from app.campaigns.service import CampaignService


router = APIRouter()


def get_campaign_service(request: Request) -> CampaignService:

    return CampaignService(
        repository=request.app.state.campaign_repository,
        graph=request.app.state.campaign_graph,
    )


@router.post("", status_code=201)
async def create_campaign(
    payload: CampaignCreate,
    service: CampaignService = Depends(get_campaign_service),
):

    return await service.create_campaign(
        name=payload.name,
        target=payload.target,
    )


@router.get("")
async def list_campaigns(
    service: CampaignService = Depends(get_campaign_service),
):

    return await service.list_campaigns()


@router.get("/{campaign_id}")
async def get_campaign(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
):

    campaign = await service.get_campaign(campaign_id)

    if campaign is None:
        raise HTTPException(
            status_code=404,
            detail="Campaign not found.",
        )

    return campaign


@router.post("/{campaign_id}/discover")
async def start_discovery(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
):

    try:

        result = await service.start_discovery(campaign_id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Campaign not found.",
            )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )


@router.post("/{campaign_id}/approve")
async def approve_campaign(
    campaign_id: str,
    payload: CampaignApprovalRequest,
    service: CampaignService = Depends(get_campaign_service),
):

    try:

        result = await service.approve_campaign(
            campaign_id=campaign_id,
            approved=payload.approved,
            feedback=payload.feedback,
        )

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Campaign not found.",
            )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )