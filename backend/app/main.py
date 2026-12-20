from contextlib import asynccontextmanager
import logging
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agents.core.graph import build_kakarot_graph
from app.api.dependencies import get_current_user
from app.api.routes import campaigns, health, llm, providers
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository
from app.campaigns.service import CampaignService
from app.campaigns.task_manager import CampaignTaskManager
from app.core.config import settings
from app.core.logging_config import setup_logging
from app.core.middleware import RequestIDMiddleware
from app.llm.gateway import LLMGateway
from app.llm.providers.cloudflare import CloudflareProvider
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.groq import GroqProvider
from app.llm.providers.openrouter import OpenRouterProvider
from app.llm.retry import RetryManager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.LLM_REQUEST_TIMEOUT_SECONDS)
    )

    try:
        # -----------------------------------------
        # 1. Initialize LLM Providers
        # -----------------------------------------
        llm_providers = {}

        if settings.GROQ_API_KEY:
            llm_providers["groq"] = GroqProvider(
                api_key=settings.GROQ_API_KEY,
                model=settings.GROQ_MODEL,
                client=http_client,
            )

        if settings.OPENROUTER_API_KEY:
            llm_providers["openrouter"] = OpenRouterProvider(
                api_key=settings.OPENROUTER_API_KEY,
                model=settings.OPENROUTER_MODEL,
                client=http_client,
            )

        if (
            settings.CLOUDFLARE_ACCOUNT_ID
            and settings.CLOUDFLARE_API_TOKEN
        ):
            llm_providers["cloudflare"] = CloudflareProvider(
                account_id=settings.CLOUDFLARE_ACCOUNT_ID,
                api_token=settings.CLOUDFLARE_API_TOKEN,
                model=settings.CLOUDFLARE_MODEL,
                client=http_client,
            )

        if settings.GOOGLE_AI_STUDIO_API_KEY:
            llm_providers["gemini"] = GeminiProvider(
                api_key=settings.GOOGLE_AI_STUDIO_API_KEY,
                model=settings.GOOGLE_GEMINI_MODEL,
                client=http_client,
            )

        # -----------------------------------------
        # 2. Initialize LLM Gateway
        # -----------------------------------------
        fallback_providers = [
            name.strip()
            for name in settings.LLM_FALLBACK_PROVIDERS.split(",")
            if name.strip()
        ]

        retry_manager = RetryManager(
            max_retries=settings.LLM_MAX_RETRIES,
            initial_delay=settings.LLM_RETRY_INITIAL_DELAY,
            max_delay=settings.LLM_RETRY_MAX_DELAY,
            jitter=settings.LLM_RETRY_JITTER,
        )

        app.state.llm_gateway = LLMGateway(
            providers=llm_providers,
            default_provider=settings.DEFAULT_LLM_PROVIDER,
            fallback_providers=fallback_providers,
            retry_manager=retry_manager,
            failure_threshold=settings.LLM_CIRCUIT_FAILURE_THRESHOLD,
            cooldown_seconds=settings.LLM_CIRCUIT_COOLDOWN_SECONDS,
        )

        logger.info(
            "LLM Gateway initialized | Providers: %s",
            list(app.state.llm_gateway.providers.keys()),
        )

        # -----------------------------------------
        # 3. Initialize Campaign Database
        # -----------------------------------------
        database_path = Path(settings.DATABASE_PATH)
        campaign_database = CampaignDatabase(str(database_path))
        await campaign_database.initialize()

        app.state.campaign_repository = CampaignRepository(str(database_path))
        app.state.campaign_task_manager = CampaignTaskManager()
        app.state.campaign_locks = {}

        logger.info(
            "Campaign database initialized: %s",
            database_path,
        )

        # -----------------------------------------
        # 4. Initialize LangGraph Checkpointer
        # -----------------------------------------
        async with AsyncSqliteSaver.from_conn_string(
            str(database_path)
        ) as checkpointer:
            # -----------------------------------------
            # 5. Build Campaign Graph & Recover Stale Runs
            # -----------------------------------------
            app.state.campaign_execution_enabled = True
            app.state.campaign_graph = build_kakarot_graph(
                checkpointer=checkpointer,
                llm_gateway=app.state.llm_gateway,
                execution_enabled=True,
            )

            startup_service = CampaignService(
                repository=app.state.campaign_repository,
                graph=app.state.campaign_graph,
                task_manager=app.state.campaign_task_manager,
                discovery_timeout_seconds=settings.CAMPAIGN_DISCOVERY_TIMEOUT_SECONDS,
                campaign_locks=app.state.campaign_locks,
                execution_enabled=True,
            )
            await startup_service.recover_interrupted_campaigns(
                auto_resume=settings.CAMPAIGN_AUTO_RECOVER_ON_STARTUP
            )

            logger.info("LangGraph checkpointer initialized")
            logger.info("Campaign graph initialized")

            # Application runs here
            yield

    finally:
        if hasattr(app.state, "campaign_task_manager"):
            await app.state.campaign_task_manager.shutdown()

        await http_client.aclose()

        logger.info("Kakarot application resources closed")


# -----------------------------------------
# FastAPI Application
# -----------------------------------------

setup_logging()

app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "AI-powered autonomous application "
        "testing and load simulation platform."
    ),
    version="0.1.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)

cors_origins = [
    origin.strip()
    for origin in settings.CORS_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestIDMiddleware)

# -----------------------------------------
# API Routers
# -----------------------------------------

app.include_router(
    health.router,
    prefix="/api/v1",
    tags=["Health"],
)

app.include_router(
    llm.router,
    prefix="/api/v1/llm",
    tags=["LLM"],
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    providers.router,
    prefix="/api/v1/llm/providers",
    tags=["LLM Providers"],
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    campaigns.router,
    prefix="/api/v1/campaigns",
    tags=["Campaigns"],
    dependencies=[Depends(get_current_user)],
)


# -----------------------------------------
# Root Endpoint
# -----------------------------------------

@app.get("/")
async def root():
    return {
        "message": "Welcome to Kakarot",
        "description": "AI Agent Testing & Load Platform",
        "version": "0.1.0",
    }


@app.get("/health", include_in_schema=False)
async def root_health_check():
    """Compatibility health probe; the versioned API route remains canonical."""
    return await health.health_check()
