from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.api.dependencies import AuthenticatedUser, get_current_user
from app.campaigns.schemas import (
    CampaignApprovalRequest,
    CampaignCreate,
)
from app.campaigns.repository import CampaignConflictError
from app.campaigns.service import CampaignService
from app.core.config import settings

router = APIRouter()


def _owner_scope(user: AuthenticatedUser) -> str | None:
    return None if user.is_admin else user.user_id


def get_campaign_service(request: Request) -> CampaignService:
    locks = getattr(request.app.state, "campaign_locks", None)
    if locks is None:
        locks = {}
        request.app.state.campaign_locks = locks

    return CampaignService(
        repository=request.app.state.campaign_repository,
        graph=request.app.state.campaign_graph,
        task_manager=request.app.state.campaign_task_manager,
        discovery_timeout_seconds=settings.CAMPAIGN_DISCOVERY_TIMEOUT_SECONDS,
        campaign_locks=locks,
        execution_enabled=getattr(
            request.app.state,
            "campaign_execution_enabled",
            False,
        ),
    )


@router.post("", status_code=201)
async def create_campaign(
    payload: CampaignCreate,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    return await service.create_campaign(
        name=payload.name,
        target=payload.target,
        test_accounts=payload.test_accounts,
        owner_id=_owner_scope(current_user),
    )


@router.get("")
async def list_campaigns(
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    return await service.list_campaigns(owner_id=_owner_scope(current_user))


@router.get("/{campaign_id}")
async def get_campaign(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    campaign = await service.get_campaign(
        campaign_id,
        owner_id=_owner_scope(current_user),
    )
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return campaign


@router.delete("/{campaign_id}")
async def delete_campaign(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        result = await service.delete_campaign(
            campaign_id,
            owner_id=_owner_scope(current_user),
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if result is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return result


@router.get("/{campaign_id}/plan")
async def get_campaign_plan(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    plan = await service.get_campaign_plan(
        campaign_id,
        owner_id=_owner_scope(current_user),
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return plan


@router.get("/{campaign_id}/results")
async def get_campaign_results(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    results = await service.get_campaign_results(
        campaign_id,
        owner_id=_owner_scope(current_user),
    )
    if results is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return results


@router.get("/{campaign_id}/report")
async def get_campaign_report(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    report = await service.get_campaign_report(
        campaign_id,
        owner_id=_owner_scope(current_user),
    )
    if report is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return report


@router.post("/{campaign_id}/discover", status_code=202)
async def start_discovery(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        result = await service.start_discovery(
            campaign_id,
            owner_id=_owner_scope(current_user),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if result is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return result


@router.post("/{campaign_id}/retry", status_code=202)
async def retry_campaign(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        result = await service.retry_campaign(
            campaign_id,
            owner_id=_owner_scope(current_user),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if result is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return result


@router.post("/{campaign_id}/cancel")
async def cancel_campaign(
    campaign_id: str,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        result = await service.cancel_campaign(
            campaign_id,
            owner_id=_owner_scope(current_user),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if result is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return result


@router.post("/{campaign_id}/approve")
async def approve_campaign(
    campaign_id: str,
    payload: CampaignApprovalRequest,
    service: CampaignService = Depends(get_campaign_service),
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    try:
        result = await service.approve_campaign(
            campaign_id=campaign_id,
            approved=payload.approved,
            feedback=payload.feedback,
            owner_id=_owner_scope(current_user),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if result is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")

    if result.get("status") == "executing":
        return JSONResponse(
            status_code=202,
            content=jsonable_encoder(result),
        )
    return result
